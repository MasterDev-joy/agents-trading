import os

import pytest

from execution.paper_trader import PaperTrader
from execution.state_manager import RACINE

FICHIER_TEST = 'state_test.json'
CHEMIN_TEST = os.path.join(RACINE, FICHIER_TEST)

SL_PCT = 0.051
TP_PCT = 0.097


def _supprimer_fichier_test():
    if os.path.exists(CHEMIN_TEST):
        os.remove(CHEMIN_TEST)


@pytest.fixture
def trader():
    """Trader isolé : fichier d'état dédié, jamais le vrai state.json."""
    _supprimer_fichier_test()
    t = PaperTrader(
        mode='swing',
        capital_initial=10000.0,
        sl_pct=SL_PCT,
        tp_pct=TP_PCT,
        state_file=FICHIER_TEST,
    )
    yield t
    _supprimer_fichier_test()  # nettoyage même si le test échoue


def test_fichier_etat_isole(trader):
    """Garde-fou : le test ne doit jamais travailler sur l'état de production."""
    assert os.path.basename(trader.state.state_file) == FICHIER_TEST
    assert trader.state.state_file != os.path.join(RACINE, 'state.json')


def test_scenario_complet(trader):
    """ACHAT -> TAKE-PROFIT, ACHAT -> STOP-LOSS, ACHAT -> signal VENTE."""

    print("\n" + "=" * 70)
    print("🧪 TEST COMPLET DU PAPER TRADER")
    print("=" * 70)

    capital_depart = trader.state.get_capital()
    assert capital_depart == pytest.approx(10000.0)

    # ------------------------------------------------------------
    # SCÉNARIO 1 : ACHAT à 60 000 puis TAKE-PROFIT
    # ------------------------------------------------------------
    print("\n📈 SCÉNARIO 1 : ACHAT à $60,000 puis TAKE-PROFIT")
    result = trader.executer_signal('ACHAT', 60000.0, force=55.0)
    assert result['action'] == 'ACHAT'
    assert result['stop_loss'] == pytest.approx(60000.0 * (1 - SL_PCT))
    assert result['take_profit'] == pytest.approx(60000.0 * (1 + TP_PCT))
    assert trader.state.has_open_position()

    # Frais d'entrée : 0,1 % de 9 500 $ = 9,50 $
    assert trader.state.get_capital() == pytest.approx(10000.0 - 9500.0 - 9.5)

    trader.afficher_etat()

    # Prix intermédiaire : la position doit être maintenue
    result = trader.executer_signal('NEUTRE', 62000.0)
    assert result['action'] == 'HOLD'

    # TP touché
    result = trader.executer_signal('NEUTRE', 65820.0)
    assert result['action'] == 'VENTE'
    assert result['type'] == 'TAKE-PROFIT'
    assert result['profit'] > 0
    assert not trader.state.has_open_position()
    print(f"   Profit : ${result['profit']:,.2f} ({result['rendement']:+.2f}%)")

    # ------------------------------------------------------------
    # SCÉNARIO 2 : ACHAT à 62 000 puis STOP-LOSS
    # ------------------------------------------------------------
    print("\n📉 SCÉNARIO 2 : ACHAT à $62,000 puis STOP-LOSS")
    result = trader.executer_signal('ACHAT', 62000.0, force=50.0)
    assert result['action'] == 'ACHAT'

    sl = result['stop_loss']
    result = trader.executer_signal('NEUTRE', sl)
    assert result['action'] == 'VENTE'
    assert result['type'] == 'STOP-LOSS'
    assert result['profit'] < 0
    assert not trader.state.has_open_position()
    print(f"   Perte : ${result['profit']:,.2f} ({result['rendement']:+.2f}%)")

    # ------------------------------------------------------------
    # SCÉNARIO 3 : ACHAT à 63 000 puis signal VENTE
    # ------------------------------------------------------------
    print("\n📊 SCÉNARIO 3 : ACHAT à $63,000 puis signal VENTE à $64,500")
    result = trader.executer_signal('ACHAT', 63000.0, force=45.0)
    assert result['action'] == 'ACHAT'

    result = trader.executer_signal('VENTE', 64500.0)
    assert result['action'] == 'VENTE'
    assert result['type'] == 'SIGNAL'
    assert result['profit'] > 0
    print(f"   Profit : ${result['profit']:,.2f} ({result['rendement']:+.2f}%)")

    # ------------------------------------------------------------
    # ÉTAT FINAL
    # ------------------------------------------------------------
    trader.afficher_etat()
    trades = trader.state.get_trades()

    print(f"\n📜 HISTORIQUE DES {len(trades)} TRADES :")
    for trade in trades:
        emoji = "✅" if trade['profit'] > 0 else "❌"
        print(f"   {emoji} Trade #{trade['id']} ({trade['side']}) : "
              f"${trade['profit']:+,.2f} ({trade['rendement_pct']:+.2f}%) "
              f"- {trade['raison_sortie']}")

    assert len(trades) == 3
    assert [t['raison_sortie'] for t in trades] == ['TAKE-PROFIT', 'STOP-LOSS', 'SIGNAL']
    assert trades[0]['profit'] > 0 and trades[1]['profit'] < 0 and trades[2]['profit'] > 0
    assert not trader.state.has_open_position()

    # Cohérence comptable : sans position, équité == cash
    assert trader.state.get_equity() == pytest.approx(trader.state.get_capital())

    # Le cash final doit être exactement capital initial + somme des profits nets
    somme_profits = sum(t['profit'] for t in trades)
    assert trader.state.get_capital() == pytest.approx(capital_depart + somme_profits)

    # Les stats doivent refléter l'historique
    stats = trader.state.get_stats()
    assert stats['total_trades'] == 3
    assert stats['trades_gagnants'] == 2
    assert stats['trades_perdants'] == 1

    print("\n✅ TEST TERMINÉ")


def test_pas_de_short_par_defaut(trader):
    """Binance spot : un signal VENTE sans position ne doit rien ouvrir."""
    result = trader.executer_signal('VENTE', 60000.0)
    assert result['action'] == 'WAIT'
    assert not trader.state.has_open_position()
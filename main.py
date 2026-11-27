import time
import datetime
import traceback
import ccxt
import pandas as pd

from config.settings import (
    SYMBOL, SYMBOL_NEWS, TIMEFRAME, NB_BOUGIES_LIVE, CAPITAL_INITIAL,
    SL_PCT, TP_PCT, FRAIS_PCT, ALLOW_SHORT, INTERVALLE_CHECK_SEC,
    DELAI_APRES_CLOTURE_SEC, STATE_FILE
)

# Import de nos modules
from analysis.technical import calculer_indicateurs, analyser_signal
from analysis.sentiment import recuperer_actualites_crypto, analyser_sentiment, integrer_sentiment_signal
from monitoring.discord_bot import envoyer_alerte_discord
from execution.paper_trader import PaperTrader

# Une seule instance d'exchange pour tout le programme
exchange = ccxt.binance({'options': {'defaultType': 'spot'}, 'enableRateLimit': True})

# Capital initial de 10 000 $, SL 5.1%, TP 9.7%
paper_trader = PaperTrader(
    mode='swing', capital_initial=CAPITAL_INITIAL,
    sl_pct=SL_PCT, tp_pct=TP_PCT,
    allow_short=ALLOW_SHORT, frais_pct=FRAIS_PCT,
    state_file=STATE_FILE
)

def maintenant() -> str:
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

def prochaine_cloture() -> float:
    """Timestamp (epoch) de la prochaine clôture horaire + petite marge."""
    return (int(time.time() // 3600) + 1) * 3600 + DELAI_APRES_CLOTURE_SEC

def analyser_marche() -> dict:
    """Analyse complète sur bougies CLÔTURÉES uniquement. Lève une exception si les données échouent."""
    print(f"\n{'=' * 60}\n🔍 ANALYSE DU MARCHÉ - {maintenant()}\n{'=' * 60}")
    # 1. Récupération des données techniques
    ohlcv = exchange.fetch_ohlcv(SYMBOL, timeframe=TIMEFRAME, limit=NB_BOUGIES_LIVE)
    df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df = df.iloc[:-1].reset_index(drop=True)  # retire la bougie en cours (non clôturée)

    if len(df) < 210:
        raise ValueError(f"Seulement {len(df)} bougies : la SMA_200 serait incalculable")
    
    print("📊 Récupération des données techniques...")
    analyse_tech = analyser_signal(calculer_indicateurs(df))
    print(f"   ✅ Prix (clôture) : ${analyse_tech['prix']:,.2f} | tendance : {analyse_tech['tendance']}")
    print(f"   ✅ Signal technique : {analyse_tech['signal']} (force: {analyse_tech['force']})")

    # 2. Actualités + sentiment (liste vide => sentiment neutre, pas de fausses news)
    print("🧠 Analyse du sentiment...")
    try:
        titres = recuperer_actualites_crypto(SYMBOL_NEWS, limit=5)
    except Exception as e:
        print(f"   ⚠️ Erreur actualités : {e}")
        titres = []
    
    if titres:
        analyse_sent = analyser_sentiment(titres)
        print(f"   ✅ {len(titres)} actualités trouvées")
    else:
        analyse_sent = {"score": 0.0, "raison": "Pas d'actualités", "confiance": 0.0}
    # 4. Combinaison des analyses
    print(f"   ✅ Sentiment : {analyse_sent['score']:.2f} (confiance {analyse_sent['confiance']:.2f})")
    print("🎯 Combinaison des analyses...")
    signal_final = integrer_sentiment_signal(analyse_tech, analyse_sent)
    signal_final['prix'] = analyse_tech['prix']
    if signal_final['veto']:
        print(f"   🛑 {signal_final['veto']}")
    print(f"   ✅ Signal final : {signal_final['signal']} (force: {signal_final['force']})")
    return signal_final

def notifier(res: dict, prix: float):
    """Alerte Discord uniquement quand un ordre est exécuté."""
    if res['action'] not in ('ACHAT', 'VENTE'):
        return
    print(f"🚨 ORDRE EXÉCUTÉ : {res['action']} ({res.get('type', 'SIGNAL')})")

    if 'profit' in res:
        emoji = "✅" if res['profit'] > 0 else "❌"
        msg = (f"{emoji} **POSITION FERMÉE**\n"
               f"Type : {res['type']}\n"
               f"Prix : ${prix:,.2f}\n"
               f"Profit/Perte : **${res['profit']:+,.2f}** ({res.get('rendement', 0):+.2f}%)")
    else:
        side = res.get('side', 'LONG')
        emoji = "🟢" if side == 'LONG' else "🔴"
        msg = (f"{emoji} **NOUVELLE POSITION {side}**\n"
               f"Prix d'entrée : ${prix:,.2f}\n"
               f"Quantité : {res.get('quantite', 0):.6f}\n"
               f"Stop-Loss : ${res.get('stop_loss', 0):,.2f}\n"
               f"Take-Profit : ${res.get('take_profit', 0):,.2f}\n"
               f"Force du signal : {res.get('force', 0)}")
    envoyer_alerte_discord(msg)

def boucle_principale():
    print("🤖 AGENT TRADING DÉMARRÉ (MODE PAPER TRADING)")
    print(f"📊 {SYMBOL} | analyse à chaque clôture {TIMEFRAME} | SL/TP vérifiés toutes les {INTERVALLE_CHECK_SEC}s")
    print(f"↕️ Shorts : {'activés' if ALLOW_SHORT else 'désactivés'} | frais : {FRAIS_PCT * 100:.2f}%")
    print("💡 Ctrl+C pour arrêter\n")

    paper_trader.afficher_etat()

    envoyer_alerte_discord(
        f"🤖 **Agent Trading Démarré (Paper Trading)**\n"
        f"📊 Surveillance de **{SYMBOL}**\n"
        f"💰 Équité : ${paper_trader.state.get_equity():,.2f}\n"
        f"⏰ {maintenant()}"
    )

    prochaine_analyse = 0.0  # 0 => analyse immédiate au démarrage
    dernier_prix = None
    erreurs_consecutives = 0

    try:
        while True:
            try:
                prix = exchange.fetch_ticker(SYMBOL)['last']
                dernier_prix = prix

                if time.time() >= prochaine_analyse:
                    # Nouvelle bougie clôturée : analyse complète puis décision
                    resultat = analyser_marche()
                    res = paper_trader.executer_signal(resultat['signal'], prix, resultat['force'])
                    prochaine_analyse = prochaine_cloture()

                    if res['action'] == 'HOLD':
                        print(f"😴 Position maintenue (flottant : ${res['profit_flottant']:+,.2f})")
                    elif res['action'] in ('WAIT', 'SKIP', 'ERROR'):
                        print(f"😴 {res['action']} ({res.get('type')})")
                else:
                    # Entre deux bougies : on surveille seulement SL/TP
                    res = paper_trader.executer_signal('NEUTRE', prix)

                notifier(res, prix)
                erreurs_consecutives = 0

            except Exception as e:
                erreurs_consecutives += 1
                print(f"❌ Erreur dans le cycle ({erreurs_consecutives}) : {e}")
                traceback.print_exc()
                # Une alerte au premier échec, puis toutes les 30 erreurs (~30 min)
                if erreurs_consecutives == 1 or erreurs_consecutives % 30 == 0:
                    envoyer_alerte_discord(f"⚠️ **Erreur agent** ({erreurs_consecutives}x) : {str(e)[:500]}")

            time.sleep(INTERVALLE_CHECK_SEC)

    except KeyboardInterrupt:
        print("\n🛑 Arrêt demandé par l'utilisateur")
        stats = paper_trader.state.get_stats(dernier_prix)
        paper_trader.afficher_etat(dernier_prix)
        envoyer_alerte_discord(
            f"🛑 **Agent Trading Arrêté**\n"
            f"🏦 Équité finale : ${stats['equity']:,.2f}\n"
            f"📈 Rendement total : {stats['rendement_pct']:+.2f}%\n"
            f"⏰ {maintenant()}"
        )
        print("✅ Agent arrêté proprement, état sauvegardé.")


if __name__ == "__main__":
    boucle_principale()
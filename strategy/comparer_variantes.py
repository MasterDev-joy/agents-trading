"""
Compare BASE et les variantes sur la période de DÉVELOPPEMENT uniquement (figée par DEV_FIN).

- Fenêtre commune : toutes les variantes sont évaluées sur les mêmes dates
  (après l'échauffement le plus long, celui du 4h).
- Coûts : frais seuls, puis frais + slippage. La décision se prend avec le slippage.
- SL/TP : valeurs de settings.py, NON réglées.
- Le moteur strategy/simulation.py n'est pas modifié.

Règle de sélection (fixée à l'avance) : une variante est éligible si, avec slippage,
elle a au moins CRIT_MIN_TRADES trades ET un profit factor > 1. La retenue est
l'éligible au profit factor le plus élevé. Si aucune n'est éligible : on s'arrête,
rien ne passe en validation.
"""
from collections import Counter

import numpy as np

from config.settings import (
    SYMBOL, FRAIS_PCT, SLIPPAGE_PCT, CAPITAL_INITIAL, ALLOW_SHORT, SL_PCT, TP_PCT,
    DEV_FIN, DEV_MOIS, CRIT_MIN_TRADES,
)
from data.loader import charger_bougies
from analysis.technical import calculer_indicateurs, generer_signaux
from strategy.simulation import simulate
from strategy.variantes import VARIANTES, appliquer, premier_index_valide


def t_stat(trades: list) -> float:
    """Moyenne des rendements par trade / son erreur standard. |t| < 2 : indiscernable de zéro."""
    x = np.array([t['rendement_pct'] for t in trades], dtype=float)
    if len(x) < 2 or x.std(ddof=1) == 0:
        return 0.0
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))))


def pf_txt(x: float) -> str:
    return "inf" if x == float('inf') else f"{x:.2f}"


def sorties_txt(trades: list) -> str:
    c = Counter(t['raison'] for t in trades)
    return " ".join(f"{k}:{c[k]}" for k in ('SIGNAL', 'SL', 'TP', 'FIN') if c[k])


def preparer_timeframe(tf: str):
    print(f"\n⏳ Préparation {tf} (indicateurs + signaux de base)...")
    df = charger_bougies(SYMBOL, tf, DEV_MOIS, fin=DEV_FIN)
    df_ind = calculer_indicateurs(df)
    base = generer_signaux(df_ind)
    return df, df_ind, base


def decouper(df, signaux: list, debut_ts):
    k = int(df['timestamp'].searchsorted(debut_ts))
    return df.iloc[k:].reset_index(drop=True), signaux[k:]


def lancer(df, signaux, frais: float) -> dict:
    return simulate(df, signaux, SL_PCT, TP_PCT, frais=frais,
                    capital_initial=CAPITAL_INITIAL, allow_short=ALLOW_SHORT)


def main():
    timeframes = sorted({v.timeframe for v in VARIANTES})
    donnees = {tf: preparer_timeframe(tf) for tf in timeframes}

    # Fenêtre commune : après l'échauffement le plus long
    debut_ts = max(d['timestamp'].iloc[premier_index_valide(base)]
                   for d, _, base in donnees.values())

    # Référence : achat-conservation sur la même fenêtre
    df_ref = donnees[VARIANTES[0].timeframe][0]
    closes = df_ref[df_ref['timestamp'] >= debut_ts]['close'].to_numpy(dtype=float)
    bh = (closes[-1] / closes[0] - 1) * 100
    pic = np.maximum.accumulate(closes)
    bh_dd = ((closes - pic) / pic).min() * 100

    fin_ts = df_ref['timestamp'].iloc[-1]
    print(f"\nFenêtre commune : {debut_ts} → {fin_ts}")
    print(f"Coûts : frais {FRAIS_PCT * 100:.2f} % + slippage {SLIPPAGE_PCT * 100:.2f} % par côté "
          f"| SL {SL_PCT * 100:.1f} % | TP {TP_PCT * 100:.1f} % (non réglés)")
    print(f"Achat-conservation : {bh:+.1f} % (drawdown {bh_dd:.1f} %)")

    resultats = []
    for v in VARIANTES:
        df, df_ind, base = donnees[v.timeframe]
        signaux = appliquer(df_ind, base, v)
        df_s, sig_s = decouper(df, signaux, debut_ts)
        r_frais = lancer(df_s, sig_s, FRAIS_PCT)
        r_slip = lancer(df_s, sig_s, FRAIS_PCT + SLIPPAGE_PCT)
        resultats.append((v, r_frais, r_slip))

    print("\n" + "=" * 100)
    print(f"{'Variante':<17} {'Trades':>6} {'Rend.frais':>11} {'Rend.+slip':>11} "
          f"{'PF':>5} {'t':>5} {'Win%':>5} {'DD%':>6}  Sorties")
    print("-" * 100)
    for v, r0, r1 in resultats:
        print(f"{v.nom:<17} {r1['nb_trades']:>6} {r0['rendement_pct']:>+10.1f}% "
              f"{r1['rendement_pct']:>+10.1f}% {pf_txt(r1['profit_factor']):>5} "
              f"{t_stat(r1['trades']):>5.1f} {r1['win_rate']:>5.1f} {r1['drawdown_max']:>6.1f}  "
              f"{sorties_txt(r1['trades'])}")
    print("=" * 100)
    print("PF, t, Win%, DD% et Sorties : avec slippage. |t| < 2 : indiscernable d'un résultat nul.")
    print("V3 (4h) a moins de trades : son t et son PF sont plus bruités.")

    eligibles = [(v, r1) for v, _, r1 in resultats
                 if r1['nb_trades'] >= CRIT_MIN_TRADES and r1['profit_factor'] > 1.0]
    print()
    if not eligibles:
        print("❌ Aucune variante n'est rentable après frais et slippage (≥ "
              f"{CRIT_MIN_TRADES} trades, PF > 1).")
        print("   Rien ne passe en validation : on revoit l'idée, pas les réglages.")
        return
    retenue, r = max(eligibles, key=lambda x: x[1]['profit_factor'])
    print(f"✅ Variante retenue pour la validation verrouillée : {retenue.nom} "
          f"(PF {pf_txt(r['profit_factor'])} avec slippage)")
    print(f"   {retenue.description}")
    print(f"⚠️ Choisie parmi {len(VARIANTES)} candidates sur les mêmes données : son résultat est "
          "optimiste par construction. Seule la validation verrouillée compte.")


if __name__ == "__main__":
    main()
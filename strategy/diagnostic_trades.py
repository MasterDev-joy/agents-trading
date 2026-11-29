import numpy as np

from config.settings import SL_PCT, TP_PCT, FRAIS_PCT, CAPITAL_INITIAL, ALLOW_SHORT
from strategy.optimizer import recuperer_donnees
from strategy.simulation import simulate
from analysis.technical import calculer_indicateurs, generer_signaux


def pf_txt(x: float) -> str:
    return "∞" if x == float('inf') else f"{x:.2f}"


def lancer(df, signaux, sl, tp):
    return simulate(df, signaux, sl, tp, frais=FRAIS_PCT,
                    capital_initial=CAPITAL_INITIAL, allow_short=ALLOW_SHORT)


def main():
    df = recuperer_donnees(mois=36)
    signaux = generer_signaux(calculer_indicateurs(df))

    # Échauffement exclu : tant que la SMA_200 n'existe pas, aucun filtre ne s'applique
    debut = next(i for i, s in enumerate(signaux) if s and s['tendance'] != 'INCONNUE')
    df = df.iloc[debut:].reset_index(drop=True)
    signaux = signaux[debut:]
    print(f"\nPériode simulée : {df['timestamp'].min()} → {df['timestamp'].max()} "
          f"({len(df)} bougies, échauffement exclu)")

    # ------------------------------------------------------------
    # 1. Simulation avec les SL/TP actuels de settings.py
    # ------------------------------------------------------------
    r = lancer(df, signaux, SL_PCT, TP_PCT)
    print(f"\n=== Stratégie (SL {SL_PCT * 100:.1f}% | TP {TP_PCT * 100:.1f}%) ===")
    print(f"Rendement      : {r['rendement_pct']:+.2f}%")
    print(f"Trades         : {r['nb_trades']}")
    print(f"Win rate       : {r['win_rate']:.1f}%")
    print(f"Profit factor  : {pf_txt(r['profit_factor'])}")
    print(f"Drawdown max   : {r['drawdown_max']:.1f}%")

    # ------------------------------------------------------------
    # 2. Raisons de sortie
    # ------------------------------------------------------------
    par_raison = {}
    for t in r['trades']:
        par_raison.setdefault(t['raison'], []).append(t['rendement_pct'])
    print("\nRaisons de sortie :")
    for raison, vals in sorted(par_raison.items(), key=lambda kv: -len(kv[1])):
        print(f"   {raison:<7} {len(vals):3d} trades | rendement moyen {np.mean(vals):+.2f}%")

    # ------------------------------------------------------------
    # 3. Benchmark : achat-conservation sur la même période (hors frais)
    # ------------------------------------------------------------
    closes = df['close'].to_numpy(dtype=float)
    bh = (closes[-1] / closes[0] - 1) * 100
    pic = np.maximum.accumulate(closes)
    bh_dd = ((closes - pic) / pic).min() * 100
    print(f"\n=== Achat-conservation (même période) ===")
    print(f"Rendement      : {bh:+.2f}%")
    print(f"Drawdown max   : {bh_dd:.1f}%")

    # ------------------------------------------------------------
    # 4. Robustesse : SL et TP variés de ±20 %
    # ------------------------------------------------------------
    print("\n=== Sensibilité à SL/TP (±20 %) ===")
    for fs in (0.8, 1.0, 1.2):
        for ft in (0.8, 1.0, 1.2):
            rr = lancer(df, signaux, SL_PCT * fs, TP_PCT * ft)
            print(f"   SL {SL_PCT * fs * 100:4.1f}% | TP {TP_PCT * ft * 100:4.1f}% -> "
                  f"{rr['rendement_pct']:+7.2f}% | trades {rr['nb_trades']:3d} | "
                  f"PF {pf_txt(rr['profit_factor'])}")

    print("\n⚠️ Résultats sur l'ensemble de la période avec des paramètres non validés : "
          "descriptifs uniquement, pas une preuve de rentabilité.")


if __name__ == "__main__":
    main()
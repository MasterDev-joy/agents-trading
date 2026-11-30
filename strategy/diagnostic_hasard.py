"""
La règle d'entrée de BASE fait-elle mieux que le HASARD ? (avant coûts)

Même sortie que BASE (signaux de VENTE + SL/TP), mêmes bougies éligibles (tendance
haussière, comme le filtre de BASE), mais instants d'entrée tirés au hasard, avec à peu
près le même nombre de trades. Si l'entrée n'apporte aucune information, le résultat de
BASE tombe au milieu de celui des tirages aléatoires.

Statistique comparée : rendement moyen par trade AVANT frais (frais = 0), pour isoler la
valeur d'information de l'entrée. Les coûts sont comparés ensuite, séparément.

Période : développement (DEV_FIN), échauffement exclu. Aucune donnée de validation.
"""
import numpy as np

from config.settings import (
    SYMBOL, TIMEFRAME, FRAIS_PCT, SLIPPAGE_PCT, CAPITAL_INITIAL, ALLOW_SHORT,
    SL_PCT, TP_PCT, DEV_FIN, DEV_MOIS,
)
from data.loader import charger_bougies
from analysis.technical import calculer_indicateurs, generer_signaux
from strategy.simulation import simulate
from strategy.variantes import premier_index_valide
from strategy.comparer_variantes import t_stat

N_TIRAGES = 300
GRAINE = 12345


def sim(df, signaux, frais: float) -> dict:
    return simulate(df, signaux, SL_PCT, TP_PCT, frais=frais,
                    capital_initial=CAPITAL_INITIAL, allow_short=ALLOW_SHORT)


def moyenne(trades: list) -> float:
    return float(np.mean([t['rendement_pct'] for t in trades])) if trades else 0.0


def signaux_aleatoires(base: list, eligible, vente, p: float, rng) -> list:
    """Sorties de BASE conservées ; entrées tirées au hasard (probabilité p par bougie éligible)."""
    achat = eligible & ~vente & (rng.random(len(base)) < p)
    return [{'signal': 'VENTE' if vente[i] else ('ACHAT' if achat[i] else 'NEUTRE')}
            for i in range(len(base))]


def calibrer_p(df, base, eligible, vente, cible: int) -> float:
    """Cherche la probabilité d'entrée qui donne à peu près `cible` trades."""
    bas, haut = 1e-4, 0.5
    for _ in range(10):
        p = (bas * haut) ** 0.5
        r = sim(df, signaux_aleatoires(base, eligible, vente, p, np.random.default_rng(GRAINE)), 0.0)
        if r['nb_trades'] < cible:
            bas = p
        else:
            haut = p
    return (bas * haut) ** 0.5


def analyser(df, base: list, n_tirages: int = N_TIRAGES) -> dict:
    eligible = np.array([bool(s) and s['tendance'] in ('HAUSSIERE', 'HAUSSIERE_FORTE')
                         for s in base])
    vente = np.array([bool(s) and s['signal'] == 'VENTE' for s in base])

    r_brut = sim(df, base, 0.0)
    r_net = sim(df, base, FRAIS_PCT + SLIPPAGE_PCT)
    brut_moy = moyenne(r_brut['trades'])

    p = calibrer_p(df, base, eligible, vente, r_brut['nb_trades'])
    moyennes, nombres = [], []
    for k in range(n_tirages):
        rng = np.random.default_rng(GRAINE + 1 + k)
        r = sim(df, signaux_aleatoires(base, eligible, vente, p, rng), 0.0)
        if r['nb_trades'] >= 2:
            moyennes.append(moyenne(r['trades']))
            nombres.append(r['nb_trades'])
    moyennes = np.array(moyennes)

    gains = [t['rendement_pct'] for t in r_net['trades'] if t['rendement_pct'] > 0]
    pertes = [-t['rendement_pct'] for t in r_net['trades'] if t['rendement_pct'] <= 0]
    return {
        'nb_trades': r_brut['nb_trades'],
        'win_brut': r_brut['win_rate'],
        'win_net': r_net['win_rate'],
        'brut_moy': brut_moy,
        't_brut': t_stat(r_brut['trades']),
        'net_moy': moyenne(r_net['trades']),
        'gain_moyen': float(np.mean(gains)) if gains else 0.0,
        'perte_moyenne': float(np.mean(pertes)) if pertes else 0.0,
        'cout_aller_retour': 2 * (FRAIS_PCT + SLIPPAGE_PCT) * 100,
        'p_entree': p,
        'nul_p5': float(np.percentile(moyennes, 5)),
        'nul_med': float(np.median(moyennes)),
        'nul_p95': float(np.percentile(moyennes, 95)),
        'nul_trades_med': float(np.median(nombres)),
        'n_valides': len(moyennes),
        'p_valeur': float((np.sum(moyennes >= brut_moy) + 1) / (len(moyennes) + 1)),
    }


def afficher(a: dict):
    print("\n" + "=" * 70)
    print(f"BASE : {a['nb_trades']} trades")
    print(f"  Trades gagnants      : {a['win_brut']:.1f} % avant frais | {a['win_net']:.1f} % après frais+slippage")
    print(f"  Gain moyen / perte moyenne (après coûts) : +{a['gain_moyen']:.2f} % / -{a['perte_moyenne']:.2f} % "
          f"(rapport {a['gain_moyen'] / a['perte_moyenne']:.2f})" if a['perte_moyenne'] else "")
    print(f"  Rendement moyen par trade : {a['brut_moy']:+.3f} % avant coûts (t = {a['t_brut']:.1f}) "
          f"| {a['net_moy']:+.3f} % après coûts")
    print(f"  Coût aller-retour         : {a['cout_aller_retour']:.2f} %")
    print("-" * 70)
    print(f"Tirages aléatoires ({a['n_valides']}), ~{a['nul_trades_med']:.0f} trades chacun, avant coûts :")
    print(f"  rendement moyen par trade : médiane {a['nul_med']:+.3f} % "
          f"| 5e-95e percentile [{a['nul_p5']:+.3f} ; {a['nul_p95']:+.3f}] %")
    print(f"  p-valeur (part des tirages au moins aussi bons que BASE) : {a['p_valeur']:.3f}")
    print("=" * 70)
    if a['p_valeur'] < 0.05:
        print("➡️ L'entrée de BASE fait mieux que le hasard avant coûts.")
        if a['brut_moy'] > a['cout_aller_retour']:
            print("   Et son gain brut moyen couvre le coût aller-retour.")
        else:
            print(f"   Mais son gain brut moyen ({a['brut_moy']:.2f} %) ne couvre pas le coût "
                  f"aller-retour ({a['cout_aller_retour']:.2f} %).")
    else:
        print("➡️ L'entrée de BASE est indiscernable d'entrées tirées au hasard dans une tendance haussière.")
    print("(Un seul test sur une seule période : indicatif, pas une preuve.)")


def main():
    df = charger_bougies(SYMBOL, TIMEFRAME, DEV_MOIS, fin=DEV_FIN)
    base = generer_signaux(calculer_indicateurs(df))
    debut = premier_index_valide(base)
    df, base = df.iloc[debut:].reset_index(drop=True), base[debut:]
    print(f"\nPériode : {df['timestamp'].min()} → {df['timestamp'].max()} "
          f"({len(df)} bougies, échauffement exclu)")
    print(f"⏳ {N_TIRAGES} tirages aléatoires...")
    afficher(analyser(df, base))


if __name__ == "__main__":
    main()
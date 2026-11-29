import sys
import ccxt
import optuna
import pandas as pd
from data.loader import charger_bougies
from datetime import datetime, timedelta

# Chemin vers les modules
from config.settings import SYMBOL, TIMEFRAME, FRAIS_PCT, ALLOW_SHORT, CAPITAL_INITIAL
from analysis.technical import calculer_indicateurs, generer_signaux
from strategy.simulation import simulate

MIN_TRADES = 10          # en dessous, le résultat n'est pas significatif
PART_TRAIN = 0.7

def recuperer_donnees(symbole=SYMBOL, mois=6, timeframe=TIMEFRAME):
    return charger_bougies(symbole, timeframe, mois)

def afficher(titre, r):
    pf = "∞" if r['profit_factor'] == float('inf') else f"{r['profit_factor']:.2f}"
    print(f"{titre:<14} rendement {r['rendement_pct']:+7.2f}% | trades {r['nb_trades']:3d} | "
          f"win {r['win_rate']:5.1f}% | PF {pf} | drawdown {r['drawdown_max']:.1f}%")

if __name__ == "__main__":
    df = recuperer_donnees()

    # Indicateurs et signaux calculés UNE SEULE FOIS (ils ne dépendent pas de SL/TP)
    print("🧮 Calcul des signaux (une seule fois)...")
    signaux = generer_signaux(calculer_indicateurs(df))

    coupure = int(len(df) * PART_TRAIN)
    df_train, sig_train = df.iloc[:coupure].reset_index(drop=True), signaux[:coupure]
    df_test, sig_test = df.iloc[coupure:].reset_index(drop=True), signaux[coupure:]

    def objectif(trial):
        sl = trial.suggest_float('sl_pct', 0.01, 0.08)
        tp = trial.suggest_float('tp_pct', 0.01, 0.15)
        r = simulate(df_train, sig_train, sl, tp, frais=FRAIS_PCT,
                capital_initial=CAPITAL_INITIAL, allow_short=ALLOW_SHORT)
        if r['nb_trades'] < MIN_TRADES:
            return -100.0
        return r['rendement_pct']  # vrai rendement, même négatif

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.create_study(direction='maximize',
                                sampler=optuna.samplers.TPESampler(seed=42))
    study.optimize(objectif, n_trials=100, show_progress_bar=True)

    sl, tp = study.best_params['sl_pct'], study.best_params['tp_pct']
    print("\n" + "=" * 70)
    print(f"🏆 Meilleurs paramètres : SL = {sl * 100:.1f}% | TP = {tp * 100:.1f}%")
    print("=" * 70)
    afficher("Train (70%)", simulate(df_train, sig_train, sl, tp, FRAIS_PCT, CAPITAL_INITIAL, ALLOW_SHORT))
    r_test = simulate(df_test, sig_test, sl, tp, FRAIS_PCT, CAPITAL_INITIAL, ALLOW_SHORT)
    afficher("Test (30%)", r_test)
    print("=" * 70)

    if r_test['nb_trades'] < MIN_TRADES or r_test['rendement_pct'] <= 0:
        print("⚠️ Pas rentable (ou trop peu de trades) hors-échantillon : NE PAS passer en réel.")
    else:
        print("✅ Résultat positif hors-échantillon.")
    print(f"\n💡 Copie SL_PCT={sl:.3f} et TP_PCT={tp:.3f} dans config/settings.py (une seule fois).")
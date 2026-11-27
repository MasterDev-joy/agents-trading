import sys
import ccxt
import optuna
import pandas as pd
from datetime import datetime, timedelta

# Chemin vers les modules
from config.settings import SYMBOL, TIMEFRAME, FRAIS_PCT, ALLOW_SHORT, CAPITAL_INITIAL
from analysis.technical import calculer_indicateurs, generer_signaux
from strategy.simulation import simuler

MIN_TRADES = 10          # en dessous, le résultat n'est pas significatif
PART_TRAIN = 0.7

def recuperer_donnees(symbole=SYMBOL, mois=12, timeframe=TIMEFRAME):
    """Récupère les données pour l'optimisation en SWING TRADING (1h)"""
    print(f"📥 Chargement des données {symbole} en timeframe {timeframe}...")
    
    # ⭐ Force le marché Spot pour éviter l'erreur 'dapi.binance.com'
    exchange = ccxt.binance({
        'options': {
            'defaultType': 'spot'
        },
        'urls': {
            'api': {
                'public': 'https://api1.binance.com/api/v3',
                'private': 'https://api1.binance.com/api/v3',
            }
        },
        'timeout': 10000
    })
    # On force le chargement uniquement des marchés spot
    exchange.load_markets()
    
    depuis = int((datetime.now() - timedelta(days=mois*30)).timestamp() * 1000)
    
    bougies = []
    while True:
        try:
            lot = exchange.fetch_ohlcv(symbole, timeframe=timeframe, since=depuis, limit=1000)
            if not lot: 
                break
            bougies.extend(lot)
            depuis = lot[-1][0] + 1
            if len(lot) < 1000: 
                break
        except Exception as e:
            print(f"❌ Erreur lors de la récupération : {e}")
            break
        
    df = pd.DataFrame(bougies, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df = df.iloc[:-1].reset_index(drop=True)  # bougie en cours exclue
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

    attendu = mois * 30 * 24 * 0.9
    if timeframe == '1h' and len(df) < attendu:
        raise RuntimeError(f"Seulement {len(df)} bougies (attendu ≥ {attendu:.0f}) : données incomplètes")

    print(f"✅ {len(df)} bougies chargées ({df['timestamp'].min()} → {df['timestamp'].max()})")
    return df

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
        r = simuler(df_train, sig_train, sl, tp, frais=FRAIS_PCT,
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
    afficher("Train (70%)", simuler(df_train, sig_train, sl, tp, FRAIS_PCT, CAPITAL_INITIAL, ALLOW_SHORT))
    r_test = simuler(df_test, sig_test, sl, tp, FRAIS_PCT, CAPITAL_INITIAL, ALLOW_SHORT)
    afficher("Test (30%)", r_test)
    print("=" * 70)

    if r_test['nb_trades'] < MIN_TRADES or r_test['rendement_pct'] <= 0:
        print("⚠️ Pas rentable (ou trop peu de trades) hors-échantillon : NE PAS passer en réel.")
    else:
        print("✅ Résultat positif hors-échantillon.")
    print(f"\n💡 Copie SL_PCT={sl:.3f} et TP_PCT={tp:.3f} dans config/settings.py (une seule fois).")
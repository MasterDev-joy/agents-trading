# Source unique de vérité : live, backtest et optimizer lisent TOUS ce fichier.
# Si tu changes une valeur ici, relance l'optimizer pour la revalider.

SYMBOL = "BTC/USDT"          # Spot Binance (BTC/USD n'existe pas en spot)
SYMBOL_NEWS = "BTC"
TIMEFRAME = "1h"
NB_BOUGIES_LIVE = 300        # > 200 obligatoire pour que la SMA_200 existe

CAPITAL_INITIAL = 10000.0
FRAIS_PCT = 0.001            # 0.1 % par ordre (entrée ET sortie)

# ⚠️ Placeholders : à REMPLACER par le résultat de strategy/optimizer.py
# (relancé avec la logique corrigée, validé sur la période test).
SL_PCT = 0.051
TP_PCT = 0.097

ALLOW_SHORT = False          # Spot Binance = pas de short. Le backtest est long only.
SEUIL_VETO_SENTIMENT = 30    # Le sentiment peut seulement BLOQUER un achat (points -100..100)

INTERVALLE_CHECK_SEC = 60    # Vérification SL/TP toutes les 60 s
DELAI_APRES_CLOTURE_SEC = 10 # Marge après la clôture de la bougie horaire

STATE_FILE = "state.json"
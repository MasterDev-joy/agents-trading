import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ccxt
import pandas as pd
from analysis.technical import calculer_indicateurs, analyser_signal

# Récupérer les données en 4h (swing trading)
exchange = ccxt.binance()
ohlcv = exchange.fetch_ohlcv('BTC/USD', timeframe='4h', limit=250)
df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

# Calculer les indicateurs
df_ind = calculer_indicateurs(df)

# Analyser le signal
analyse = analyser_signal(df_ind)

# Afficher les résultats
dernier = df_ind.iloc[-1]

print("=" * 70)
print("📊 ANALYSE AVEC FILTRE DE TENDANCE SMA_50")
print("=" * 70)
print(f"💰 Prix actuel : ${analyse['prix']:,.2f}")
print(f"\n📈 MOYENNES MOBILES :")
print(f"   SMA_50 : ${dernier['SMA_50']:,.2f}")
print(f"   SMA_200 : ${dernier['SMA_200']:,.2f}")
print(f"   Position vs SMA_50 : {dernier['position_vs_SMA50']:+.2f}%")
print(f"\n🧭 TENDANCE DE FOND : {analyse['tendance']}")
print(f"\n🎯 SIGNAL FINAL : {analyse['signal']}")
print(f"   Force : {analyse['force']}")
print(f"\n💡 RAISONS :")
for raison in analyse['raisons']:
    print(f"   • {raison}")
print("=" * 70)
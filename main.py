import sys
import os
import time
import datetime
import ccxt
import pandas as pd

# Import de nos modules
from analysis.technical import calculer_indicateurs, analyser_signal
from analysis.sentiment import recuperer_actualites_crypto, analyser_sentiment, integrer_sentiment_signal
from monitoring.discord_bot import envoyer_alerte_discord, formater_alerte
from execution.paper_trader import PaperTrader  # 🆕 NOUVEAU

# Configuration
SYMBOL = "BTC/USDT"  # Changé en USDT pour cohérence avec l'exécution réelle future
TIMEFRAME = "1h"
INTERVAL_MINUTES = 60  # Analyse toutes les 60 minutes
SEUIL_ALERTE = 40  # Alerte uniquement si force >= 40 ou <= -40

# 🆕 Initialisation du Paper Trader (Mode Swing validé)
# Capital initial de 10 000 $, SL 5.1%, TP 9.7%
paper_trader = PaperTrader(mode='swing', capital_initial=10000.0, sl_pct=0.051, tp_pct=0.097)

def analyser_marche() -> dict:
    """
    Effectue une analyse complète du marché (technique + sentiment).
    Retourne un dictionnaire avec tous les résultats.
    """
    print(f"\n{'='*60}")
    print(f"🔍 ANALYSE DU MARCHÉ - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}")
    
    # 1. Récupération des données techniques
    print("📊 Récupération des données techniques...")
    try:
        # Force le marché Spot pour éviter les erreurs dapi
        exchange = ccxt.binance({'options': {'defaultType': 'spot'}})
        ohlcv = exchange.fetch_ohlcv(SYMBOL, timeframe=TIMEFRAME, limit=100)
        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df_ind = calculer_indicateurs(df)
        analyse_tech = analyser_signal(df_ind)
        print(f"   ✅ Prix actuel : ${analyse_tech['prix']:,.2f}")
        print(f"   ✅ Signal technique : {analyse_tech['signal']} (force: {analyse_tech['force']})")
    except Exception as e:
        print(f"   ❌ Erreur récupération données : {e}")
        return None
    
    # 2. Récupération des actualités
    print("📰 Récupération des actualités...")
    try:
        titres = recuperer_actualites_crypto("BTC", limit=5)
        print(f"   ✅ {len(titres)} actualités trouvées")
    except Exception as e:
        print(f"   ⚠️ Erreur actualités : {e}")
        titres = []
    
    # 3. Analyse du sentiment
    print("🧠 Analyse du sentiment...")
    try:
        if titres:
            analyse_sent = analyser_sentiment(titres)
            print(f"   ✅ Score sentiment : {analyse_sent['score']:.2f} (confiance: {analyse_sent['confiance']:.2f})")
        else:
            analyse_sent = {"score": 0.0, "raison": "Pas d'actualités", "confiance": 0.0}
    except Exception as e:
        print(f"   ⚠️ Erreur analyse sentiment : {e}")
        analyse_sent = {"score": 0.0, "raison": f"Erreur: {e}", "confiance": 0.0}
    
    # 4. Combinaison des analyses
    print("🎯 Combinaison des analyses...")
    signal_final = integrer_sentiment_signal(analyse_tech, analyse_sent)
    
    # Ajout du prix pour le formatage Discord et l'exécution
    signal_final['prix'] = analyse_tech['prix']
    signal_final['signal_technique'] = analyse_tech['signal']
    
    print(f"   ✅ Signal final : {signal_final['signal']} (force: {signal_final['force']})")
    print(f"{'='*60}\n")
    
    return signal_final


def boucle_principale():
    """
    Boucle principale de l'agent trading avec Paper Trading en temps réel.
    """
    print("🤖 AGENT TRADING DÉMARRÉ (MODE PAPER TRADING)")
    print(f"📊 Symbole : {SYMBOL}")
    print(f"⏱️ Intervalle : {INTERVAL_MINUTES} minutes")
    print(f"🎯 Seuil d'alerte : {SEUIL_ALERTE}")
    print(f"💡 Appuyez sur Ctrl+C pour arrêter\n")
    
    # Affichage de l'état initial
    paper_trader.afficher_etat()
    
    # Envoi d'un message de démarrage sur Discord
    message_start = f"""
🤖 **Agent Trading Démarré (Paper Trading)**
📊 Surveillance de **{SYMBOL}** activée
⏱️ Analyse toutes les **{INTERVAL_MINUTES} minutes**
💰 Capital initial : $10,000.00
⏰ Démarré à : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    envoyer_alerte_discord(message_start.strip())
    
    try:
        while True:
            # 1. Analyse du marché
            resultat_analyse = analyser_marche()
            
            if resultat_analyse is None:
                print("⚠️ Analyse échouée, on attend le prochain cycle\n")
            else:
                prix_actuel = resultat_analyse['prix']
                signal = resultat_analyse['signal']
                force = resultat_analyse['force']
                
                # 2. Exécution via le Paper Trader
                # Le Paper Trader vérifie d'abord si un SL/TP est touché, 
                # puis évalue le signal s'il n'y a pas de position.
                resultat_execution = paper_trader.executer_signal(
                    signal=signal, 
                    prix_actuel=prix_actuel, 
                    force=force
                )
                
                action = resultat_execution['action']
                
                # 3. Envoyer une alerte Discord SEULEMENT si une action a été prise
                if action in ['ACHAT', 'VENTE']:
                    print(f"🚨 ACTION EXÉCUTÉE : {action} ({resultat_execution.get('type', 'SIGNAL')})")
                    
                    # Formater un message d'alerte spécifique à l'exécution
                    if 'profit' in resultat_execution:
                        emoji = "✅" if resultat_execution['profit'] > 0 else "❌"
                        msg_exec = f"{emoji} **TRADE EXÉCUTÉ**\n"
                        msg_exec += f"Type : {resultat_execution['type']}\n"
                        msg_exec += f"Prix : ${prix_actuel:,.2f}\n"
                        msg_exec += f"Profit/Perte : **${resultat_execution['profit']:+,.2f}** ({resultat_execution.get('rendement', 0):+.2f}%)\n"
                    else:
                        msg_exec = f"🟢 **NOUVELLE POSITION OUVERTE**\n"
                        msg_exec += f"Side : {resultat_execution.get('side', 'LONG')}\n"
                        msg_exec += f"Prix d'entrée : ${prix_actuel:,.2f}\n"
                        msg_exec += f"Quantité : {resultat_execution.get('quantite', 0):.6f}\n"
                        msg_exec += f"Stop-Loss : ${resultat_execution.get('stop_loss', 0):,.2f}\n"
                        msg_exec += f"Take-Profit : ${resultat_execution.get('take_profit', 0):,.2f}\n"
                        msg_exec += f"Force du signal : {force}"
                    
                    envoyer_alerte_discord(msg_exec.strip())
                
                elif action == 'HOLD':
                    profit_flottant = resultat_execution.get('profit_flottant', 0)
                    print(f"😴 Position maintenue (Profit flottant : ${profit_flottant:+,.2f})")
                else:
                    print(f"😴 En attente (Action: {action}, Force: {force})")
            
            # 4. Attente avant le prochain cycle
            print(f"\n💤 Prochaine analyse dans {INTERVAL_MINUTES} minutes...")
            
            # Pour les tests, vous pouvez réduire ce temps. 
            # En production, laissez : time.sleep(INTERVAL_MINUTES * 60)
            # Pour ce test rapide, on attend 10 secondes au lieu de 60 minutes :
            time.sleep(10)  # ⚠️ CHANGEZ EN `time.sleep(INTERVAL_MINUTES * 60)` POUR LA PRODUCTION
            
    except KeyboardInterrupt:
        print("\n\n🛑 Arrêt de l'agent trading demandé par l'utilisateur")
        
        # Afficher l'état final avant de quitter
        paper_trader.afficher_etat()
        
        message_stop = f"""
🛑 **Agent Trading Arrêté**
💰 Capital final : ${paper_trader.state.get_capital():,.2f}
📈 Rendement total : {paper_trader.state.get_stats()['rendement_pct']:+.2f}%
⏰ Arrêté à : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}'
"""
        envoyer_alerte_discord(message_stop.strip())
        print("✅ Agent arrêté proprement et état sauvegardé.")


if __name__ == "__main__":
    boucle_principale()
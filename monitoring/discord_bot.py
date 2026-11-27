import os
import requests
from dotenv import load_dotenv
from datetime import datetime

load_dotenv() # Charge le fichier .env

def envoyer_alerte_discord(message: str) -> bool:
    """Envoie une alerte formatée sur Discord."""
    # Récupère la variable d'environnement, avec une valeur par défaut vide pour la sécurité
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
    if not webhook_url or "http" not in webhook_url:
        print("⚠️ Erreur: DISCORD_WEBHOOK_URL non configuré dans .env")
        return False
    
    payload = {
        "content": message[:2000],
        "username": "Agent Trading Bot",
        "avatar_url": "https://cdn-icons-png.flaticon.com/512/4712/4712109.png" # Icône robot
    }
    
    try:
        response = requests.post(webhook_url, json=payload, timeout=10)
        if response.status_code in [200, 204]:
            print("✅ Alerte Discord envoyée avec succès !")
            return True
        else:
            print(f"❌ Erreur Discord : {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Erreur réseau Discord : {e}")
        return False

def formater_alerte(analyse_complete: dict, symbole: str = "BTC/USD") -> str:
    signal = analyse_complete['signal']
    force = analyse_complete['force']
    prix = analyse_complete.get('prix', 0)
    sent = analyse_complete.get('details_sentiment', {})
    
    emoji = "🟢" if signal == "ACHAT" else "🔴" if signal == "VENTE" else "⚪"
    
    # Formatage Markdown Discord
    message = f"""
{emoji} **ALERTE TRADING - {symbole}**

💰 **Prix actuel :** ${prix:,.2f}

📊 **Signal :** {signal}
💪 **Force :** {force}

📈 **Analyse Technique :** Force de {analyse_complete.get('force_technique', 0)}
📰 **Sentiment :** Score de {sent.get('score', 0):.2f}
   _"{sent.get('raison', 'N/A')}"_

⏰ **Heure :** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    return message.strip()
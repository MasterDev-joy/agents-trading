import os
import requests
import json
import xml.etree.ElementTree as ET
from dotenv import load_dotenv
from langchain_ollama import ChatOllama

from config.settings import SEUIL_VETO_SENTIMENT

load_dotenv()

def recuperer_actualites_crypto(symbole="BTC", limit=5):
    """
    Récupère les actualités avec un système de fallback en cascade.
    Si une source échoue, la suivante est essayée automatiquement.
    """

    api_key = os.getenv("CRYPTOPANIC_API_KEY")
    
     # --- Essai 1 : CryptoPanic ---
    if api_key:
        try:
            url = (f"https://cryptopanic.com/api/v1/posts/"
                   f"?auth_token={api_key}&currencies={symbole}&kind=news")
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                titres = [it['title'] for it in response.json().get('results', [])[:limit]]
                if titres:
                    print(f"   ✅ {len(titres)} actualités via CryptoPanic")
                    return titres
            else:
                print(f"   ⚠️ CryptoPanic a échoué (HTTP {response.status_code})")
        except Exception as e:
            print(f"   ⚠️ Erreur réseau CryptoPanic : {e}")
    else:
        print("   ⚠️ CRYPTOPANIC_API_KEY absente de .env, source ignorée")

    # --- Essai 2 : CoinDesk RSS ---
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        r = requests.get("https://www.coindesk.com/arc/outboundfeeds/rss/", timeout=10, headers=headers)
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            titres = []
            for item in root.findall('.//item')[:limit]:
                t = item.find('title')
                if t is not None and t.text:
                    titres.append(t.text)
            if titres:
                print(f"   ✅ {len(titres)} actualités via CoinDesk RSS")
                return titres
        else:
            print(f"   ⚠️ CoinDesk RSS a échoué (HTTP {r.status_code})")
    except Exception as e:
        print(f"   ⚠️ Erreur CoinDesk RSS : {e}")

    print("   ❌ Aucune source d'actualités disponible : sentiment neutralisé")
    return []

def _borner(valeur, bas, haut, defaut):
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        return defaut
    if v != v:  # NaN
        return defaut
    return max(bas, min(haut, v))

def analyser_sentiment(titres: list[str]) -> dict:
    """
    Analyse le sentiment des titres avec Ollama.
    Retourne un score de -1 (très baissier) à +1 (très haussier).
    """
    llm = ChatOllama(model="qwen2.5:1.5b", temperature=0.1)
    
    titres_texte = "\n".join([f"- {titre}" for titre in titres])
    
    prompt = f"""Tu es un analyste financier expert en crypto-monnaies.
Analyse ces actualités récentes et donne un score de sentiment.

Actualités:
{titres_texte}

Réponds UNIQUEMENT avec ce format JSON valide (rien d'autre) :
{{
    "score": 0.0,
    "raison": "explication en 1 phrase",
    "confiance": 0.0
}}

Le score doit être entre -1.0 (très baissier) et +1.0 (très haussier).
La confiance doit être entre 0.0 et 1.0."""
    
    try:
        texte = llm.invoke(prompt).content.strip()
        start, end = texte.find('{'), texte.rfind('}') + 1
        
        if start == -1 or end == 0:
            raise ValueError("Aucun JSON trouvé dans la réponse de l'IA")
            
        resultat = json.loads(texte[start:end])
        
        return {
            "score": _borner(resultat.get('score'), -1.0, 1.0, 0.0),
            "raison": str(resultat.get('raison', 'N/A')),
            "confiance": _borner(resultat.get('confiance'), 0.0, 1.0, 0.0),
        }
        
    except Exception as e:
        print(f"   ⚠️ Erreur lors de l'analyse IA : {e}")
        return {"score": 0.0, "raison": f"Erreur d'analyse: {e}", "confiance": 0.0}

def integrer_sentiment_signal(analyse_technique: dict, analyse_sentiment: dict) -> dict:
    """
    Le signal reste le signal TECHNIQUE (le seul qui ait pu être backtesté).
    Le sentiment agit uniquement comme VETO sur les entrées : il peut bloquer
    un ACHAT si les news sont nettement négatives. Il ne bloque jamais une sortie.
    """
    force_technique = analyse_technique['force']
    signal_technique = analyse_technique['signal']
    force_sentiment = analyse_sentiment['score'] * 100 * analyse_sentiment['confiance']

    signal = signal_technique
    veto = None
    if signal == 'ACHAT' and force_sentiment <= -SEUIL_VETO_SENTIMENT:
        signal = 'NEUTRE'
        veto = f"ACHAT bloqué par sentiment négatif ({force_sentiment:.0f})"

    return {
        'signal': signal,
        'force': force_technique,
        'signal_technique': signal_technique,
        'force_technique': force_technique,
        'force_sentiment': round(force_sentiment, 2),
        'veto': veto,
        'details_sentiment': analyse_sentiment
    }
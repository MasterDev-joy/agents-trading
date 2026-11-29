"""
Chargeur de bougies Binance spot : robuste aux coupures réseau.

- Interroge directement l'API publique (pas de load_markets).
- Plusieurs hôtes en rotation + relances avec attente croissante.
- Cache CSV écrit après chaque lot : un téléchargement interrompu reprend
  où il s'est arrêté, et un seul cache sert toutes les durées demandées.
- Seules les bougies CLÔTURÉES sont conservées.
- `fin` permet de FIGER la fenêtre : mêmes paramètres = mêmes bougies,
  même si le cache s'agrandit entre deux exécutions.
"""
import os
import time

import numpy as np
import pandas as pd
import requests

from config.settings import SYMBOL, TIMEFRAME

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER_CACHE = os.path.join(RACINE, 'data', 'cache')

HOTES = [
    "https://api.binance.com",
    "https://api1.binance.com",
    "https://api2.binance.com",
    "https://api3.binance.com",
    "https://api4.binance.com",
    "https://data-api.binance.vision",
]

PAS_MS = {
    '1m': 60_000, '5m': 300_000, '15m': 900_000,
    '1h': 3_600_000, '4h': 14_400_000, '1d': 86_400_000,
}
COLONNES = ['timestamp', 'open', 'high', 'low', 'close', 'volume']
TOLERANCE_TROUS = 0.02   # au-delà de 2 % de bougies manquantes : on refuse


# ------------------------------------------------------------
# Cache
# ------------------------------------------------------------
def _chemin_cache(symbole: str, timeframe: str) -> str:
    nom = symbole.replace('/', '') + f"_{timeframe}.csv"
    return os.path.join(DOSSIER_CACHE, nom)


def _lire_cache(chemin: str) -> pd.DataFrame:
    if not os.path.exists(chemin):
        return pd.DataFrame(columns=COLONNES)
    try:
        df = pd.read_csv(chemin)
        if list(df.columns) != COLONNES:
            raise ValueError("colonnes inattendues")
        return df.astype({'timestamp': 'int64'})
    except Exception as e:
        print(f"   ⚠️ Cache illisible ({e}) : il sera retéléchargé")
        return pd.DataFrame(columns=COLONNES)


def _ecrire_cache(df: pd.DataFrame, chemin: str):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + '.tmp'
    df.to_csv(tmp, index=False)
    os.replace(tmp, chemin)  # écriture atomique


def _fusionner(base: pd.DataFrame, nouveau: pd.DataFrame) -> pd.DataFrame:
    df = nouveau if base.empty else pd.concat([base, nouveau], ignore_index=True)
    df = (df.drop_duplicates('timestamp', keep='last')
            .sort_values('timestamp')
            .reset_index(drop=True))
    return df.astype({'timestamp': 'int64'})


# ------------------------------------------------------------
# Réseau
# ------------------------------------------------------------
def _attente_retry_after(r) -> int:
    """Retry-After peut être absent, non entier ou une date HTTP : on reste prudent."""
    try:
        return max(1, min(int(r.headers.get('Retry-After', 30)), 120))
    except (TypeError, ValueError):
        return 30


def _requete_klines(symbole_api: str, timeframe: str, depuis_ms: int,
                    tentatives: int = 8) -> list:
    params = {'symbol': symbole_api, 'interval': timeframe,
              'startTime': depuis_ms, 'limit': 1000}
    erreur = "aucune tentative"
    for essai in range(tentatives):
        hote = HOTES[essai % len(HOTES)]
        try:
            r = requests.get(f"{hote}/api/v3/klines", params=params, timeout=(10, 30))
            if r.status_code == 200:
                donnees = r.json()
                if isinstance(donnees, list):
                    return donnees
                erreur = f"réponse inattendue sur {hote}"
            else:
                erreur = f"HTTP {r.status_code} sur {hote}"
                if r.status_code in (418, 429):  # limite de débit : on respecte l'attente
                    time.sleep(_attente_retry_after(r))
        except (requests.RequestException, ValueError) as e:  # ValueError : JSON invalide
            erreur = f"{type(e).__name__} sur {hote}"

        pause = min(2 ** essai, 30)
        print(f"   ⚠️ {erreur} (essai {essai + 1}/{tentatives}), nouvel essai dans {pause}s")
        time.sleep(pause)

    raise RuntimeError(f"Échec réseau après {tentatives} essais ({erreur})")


def _telecharger(symbole_api: str, timeframe: str, depuis_ms: int,
                 base: pd.DataFrame, chemin: str) -> pd.DataFrame:
    pas = PAS_MS[timeframe]
    maintenant_ms = int(time.time() * 1000)
    df = base

    # Une bougie qui démarre à `depuis` est clôturée si depuis + pas <= maintenant
    while depuis_ms + pas <= maintenant_ms:
        lot = _requete_klines(symbole_api, timeframe, depuis_ms)
        if not lot:
            break

        fermees = [k for k in lot if int(k[6]) < maintenant_ms]  # k[6] = heure de clôture
        if fermees:
            nouveau = pd.DataFrame(
                [[int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])]
                 for k in fermees],
                columns=COLONNES,
            )
            df = _fusionner(df, nouveau)
            _ecrire_cache(df, chemin)  # sauvegarde incrémentale
            dernier = pd.to_datetime(int(fermees[-1][0]), unit='ms')
            print(f"   📥 {len(df)} bougies en cache (jusqu'au {dernier})")

        depuis_ms = int(lot[-1][0]) + pas
        if len(lot) < 1000:
            break
    return df


# ------------------------------------------------------------
# Validation
# ------------------------------------------------------------
def _valider(df: pd.DataFrame, timeframe: str):
    pas = PAS_MS[timeframe]
    if len(df) < 2:
        raise RuntimeError("Pas assez de bougies après chargement")
    ecarts = np.diff(df['timestamp'].to_numpy(dtype='int64'))
    if (ecarts < pas).any():
        raise RuntimeError("Horodatages non réguliers (bougies en double ou désordonnées)")
    manquantes = int(((ecarts // pas) - 1)[ecarts > pas].sum())
    part = manquantes / (len(df) + manquantes)
    if manquantes:
        print(f"   ⚠️ {manquantes} bougies manquantes ({part * 100:.2f} %)")
    if part > TOLERANCE_TROUS:
        raise RuntimeError(f"Trop de trous dans les données ({part * 100:.1f} %)")


# ------------------------------------------------------------
# Interface publique
# ------------------------------------------------------------
def charger_bougies(symbole: str = SYMBOL, timeframe: str = TIMEFRAME,
                    mois: int = 6, rafraichir: bool = False,
                    fin: str = None) -> pd.DataFrame:
    """
    Retourne un DataFrame [timestamp (datetime UTC), open, high, low, close, volume]
    de bougies clôturées, sur `mois` mois calendaires.

    fin : date limite UTC, ex. "2026-11-28 17:00". Fige la fenêtre : mêmes paramètres,
          mêmes bougies, même si le cache s'agrandit. Sans `fin`, la fenêtre se termine
          à la dernière bougie clôturée. Si le cache couvre déjà la fenêtre, aucun accès
          réseau n'est fait.
    """
    if timeframe not in PAS_MS:
        raise ValueError(f"Timeframe non géré : {timeframe}")

    pas = PAS_MS[timeframe]
    symbole_api = symbole.replace('/', '')

    maintenant = pd.Timestamp.now(tz='UTC')
    ancre = min(pd.Timestamp(fin, tz='UTC'), maintenant) if fin else maintenant
    ancre_ms = int(ancre.timestamp() * 1000)
    derniere_ouverture = (ancre_ms // pas - 1) * pas   # dernière bougie clôturée avant l'ancre
    debut_voulu = int((ancre - pd.DateOffset(months=mois)).timestamp() * 1000)
    debut_voulu -= debut_voulu % pas

    chemin = _chemin_cache(symbole, timeframe)
    existant = pd.DataFrame(columns=COLONNES) if rafraichir else _lire_cache(chemin)

    couvre_debut = (not existant.empty
                    and int(existant['timestamp'].min()) <= debut_voulu + pas)
    couvre_fin = (not existant.empty
                  and int(existant['timestamp'].max()) >= derniere_ouverture)

    print(f"📥 Chargement {symbole} {timeframe} sur {mois} mois "
          f"(jusqu'au {pd.to_datetime(derniere_ouverture + pas, unit='ms')})...")

    if couvre_debut and couvre_fin:
        print(f"   💾 Cache suffisant ({len(existant)} bougies), aucun accès réseau")
        df = existant
    else:
        if couvre_debut:
            depuis, base = int(existant['timestamp'].max()) + pas, existant
            print(f"   💾 Cache trouvé ({len(existant)} bougies), mise à jour incrémentale")
        else:
            depuis, base = debut_voulu, pd.DataFrame(columns=COLONNES)
            print("   🆕 Téléchargement complet")
        try:
            df = _telecharger(symbole_api, timeframe, depuis, base, chemin)
        except RuntimeError as e:
            print(f"❌ {e}")
            print("   Relance la commande : le téléchargement reprendra où il s'est arrêté.")
            raise

    df = df[(df['timestamp'] >= debut_voulu)
            & (df['timestamp'] <= derniere_ouverture)].reset_index(drop=True)
    if df.empty:
        raise RuntimeError("Aucune bougie sur la période demandée")
    if int(df['timestamp'].iloc[0]) > debut_voulu + pas:
        print("   ⚠️ L'historique disponible est plus court que la durée demandée")
    _valider(df, timeframe)

    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
    print(f"✅ {len(df)} bougies ({df['timestamp'].min()} → {df['timestamp'].max()})")
    return df


if __name__ == "__main__":
    # Pré-chargement du cache : python -m data.loader
    df = charger_bougies(mois=36)
    fin_fige = df['timestamp'].max() + pd.Timedelta(milliseconds=PAS_MS[TIMEFRAME])
    print(f"\n💡 Pour figer cette fenêtre dans une analyse : fin=\"{fin_fige:%Y-%m-%d %H:%M}\"")
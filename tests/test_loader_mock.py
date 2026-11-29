"""
Tests du chargeur de données avec un FAUX serveur Binance (aucun accès réseau).
Le cache est redirigé vers un dossier temporaire : le vrai data/cache/ n'est jamais touché.
"""
import time

import pandas as pd
import pytest
import requests

from data import loader

PAS = 3_600_000
ORIGINE = int(pd.Timestamp('2020-01-01', tz='UTC').timestamp() * 1000)

appels = []      # startTime de chaque requête effectuée
scenario = []    # réponses scriptées consommées d'abord (sinon : serveur normal)


class Resp:
    def __init__(self, status=200, payload=None, headers=None, json_ko=False):
        self.status_code = status
        self.payload = payload
        self.headers = headers or {}
        self.json_ko = json_ko

    def json(self):
        if self.json_ko:
            raise requests.exceptions.JSONDecodeError("html", "<html>", 0)
        return self.payload


def serveur(start, limit=1000):
    now_ms = int(time.time() * 1000)
    bougie_en_cours = (now_ms // PAS) * PAS   # non clôturée : le chargeur doit l'exclure
    t = max(start, ORIGINE)
    t = ((t + PAS - 1) // PAS) * PAS
    out = []
    while t <= bougie_en_cours and len(out) < limit:
        out.append([t, "1", "2", "0.5", "1.5", "10", t + PAS - 1])
        t += PAS
    return out


def faux_get(url, params=None, timeout=None):
    appels.append(params['startTime'])
    action = scenario.pop(0) if scenario else "ok"
    if action == "reseau":
        raise requests.ConnectionError("coupure")
    if action == "html":
        return Resp(200, json_ko=True)
    if action == "dict":
        return Resp(200, payload={"msg": "proxy"})
    if action == "429_date":
        return Resp(429, headers={'Retry-After': 'Wed, 21 Oct 2026 07:28:00 GMT'})
    return Resp(200, payload=serveur(params['startTime']))


@pytest.fixture(autouse=True)
def environnement(monkeypatch, tmp_path):
    monkeypatch.setattr(loader, 'DOSSIER_CACHE', str(tmp_path / 'cache'))
    monkeypatch.setattr(requests, 'get', faux_get)
    monkeypatch.setattr(loader.time, 'sleep', lambda s: None)
    appels.clear()
    scenario.clear()


def chemin():
    return loader._chemin_cache("BTC/USDT", "1h")


def assert_contigu(df):
    """Bougies horaires consécutives, quelle que soit la résolution datetime de pandas."""
    assert (df['timestamp'].diff().dropna() == pd.Timedelta(hours=1)).all()


def test_chargement_complet_sans_bougie_en_cours():
    df = loader.charger_bougies(mois=2)
    assert len(appels) >= 2
    maintenant_ms = int(time.time() * 1000)
    dernier = int(df['timestamp'].iloc[-1].timestamp() * 1000)
    assert dernier + PAS - 1 < maintenant_ms
    assert dernier == (maintenant_ms // PAS - 1) * PAS
    assert df['timestamp'].is_monotonic_increasing and df['timestamp'].is_unique


def test_deuxieme_appel_sans_reseau():
    loader.charger_bougies(mois=2)
    appels.clear()
    loader.charger_bougies(mois=2)
    assert appels == []


def test_coupure_puis_reprise_donne_un_cache_contigu():
    scenario.extend(["ok", "ok"] + ["reseau"] * 8)   # 2 lots OK puis coupure complète
    with pytest.raises(RuntimeError):
        loader.charger_bougies(mois=6)
    partiel = loader._lire_cache(chemin())
    assert len(partiel) == 2000
    loader._valider(partiel, '1h')                    # contigu : aucun trou interne
    appels.clear()
    df = loader.charger_bougies(mois=6)
    assert appels[0] == int(partiel['timestamp'].max()) + PAS   # repart de la fin du cache
    assert_contigu(df)


def test_cache_court_puis_fenetre_plus_longue():
    loader.charger_bougies(mois=1)
    df = loader.charger_bougies(mois=3)
    assert len(df) > 2000
    assert_contigu(df)


def test_fin_figee_sans_reseau():
    loader.charger_bougies(mois=3)
    appels.clear()
    fin = (pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=10)).floor('h').strftime('%Y-%m-%d %H:%M')
    a = loader.charger_bougies(mois=1, fin=fin)
    b = loader.charger_bougies(mois=1, fin=fin)
    assert appels == []
    assert a.equals(b)
    assert a['timestamp'].iloc[-1] + pd.Timedelta(hours=1) == pd.Timestamp(fin)


def test_reponses_invalides_sont_retentees():
    scenario.extend(["html", "dict", "429_date"])     # 3 échecs puis succès
    df = loader.charger_bougies(mois=1)
    assert len(df) > 600


def test_mois_calendaires():
    df = loader.charger_bougies(mois=3, fin="2026-11-28 17:00")
    assert df['timestamp'].iloc[0] == pd.Timestamp("2026-08-28 17:00")
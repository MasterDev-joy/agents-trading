"""Sources de données publiques Binance : archives mensuelles et API (spécification 16.2).

Aucune clé n'est nécessaire. Le téléchargement passe par un objet Downloader injectable :
les tests utilisent un faux téléchargeur, le réel utilise requests sur votre PC.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from typing import Any, Protocol

import requests

from agent_trading.common.errors import DataError, TransientError
from agent_trading.data.parsing import FileRejectedError

ARCHIVE_BASE = "https://data.binance.vision/data/spot/monthly/klines"
API_BASE = "https://data-api.binance.vision"
KLINES_LIMIT = 1000
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
# Un fichier d'archive inexistant peut être signalé par 404 ou par 403 (hébergement de fichiers
# statiques). Les deux sont traités comme « absent » ; un blocage réel se voit au bilan d'import
# (aucun fichier téléchargé) et à la validation (historique insuffisant).
_ABSENT_STATUSES = frozenset({403, 404})


class Downloader(Protocol):
    """Télécharge une adresse. Retourne None si le fichier est absent (404 ou 403)."""

    def get(self, url: str) -> bytes | None: ...


class RequestsDownloader:
    """Téléchargeur réel : délai d'attente, nouvelles tentatives espacées."""

    def __init__(self, *, timeout_seconds: float = 30.0, retries: int = 3) -> None:
        self._timeout = timeout_seconds
        self._retries = retries
        self._session = requests.Session()

    def get(self, url: str) -> bytes | None:
        last_error: Exception | None = None
        for attempt in range(self._retries):
            try:
                response = self._session.get(url, timeout=self._timeout)
            except requests.RequestException as error:
                last_error = error
            else:
                if response.status_code in _ABSENT_STATUSES:
                    return None
                if response.status_code == 200:
                    return response.content
                last_error = DataError(f"HTTP {response.status_code} pour {url}")
            time.sleep(2**attempt)  # 1 s, 2 s, 4 s
        raise TransientError(f"téléchargement impossible : {url} ({last_error})")


def archive_name(symbol: str, year: int, month: int) -> str:
    """Nom du fichier d'archive mensuelle de bougies journalières."""
    return f"{symbol}-1d-{year:04d}-{month:02d}.zip"


def archive_url(symbol: str, year: int, month: int) -> str:
    return f"{ARCHIVE_BASE}/{symbol}/1d/{archive_name(symbol, year, month)}"


def checksum_url(symbol: str, year: int, month: int) -> str:
    return archive_url(symbol, year, month) + ".CHECKSUM"


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parse_checksum(text: str) -> str:
    """Lit un fichier de somme de contrôle « <sha256>  <nom> » et retourne le hachage."""
    tokens = text.strip().split()
    if not tokens or not _SHA256.match(tokens[0]):
        raise FileRejectedError("fichier de somme de contrôle illisible")
    return tokens[0].lower()


def read_zip_csv(content: bytes) -> str:
    """Extrait l'unique CSV d'une archive ; toute autre forme rejette le fichier."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if len(members) != 1:
                raise FileRejectedError(f"archive invalide : {len(members)} fichier(s) CSV")
            return archive.read(members[0]).decode("utf-8")
    except (zipfile.BadZipFile, UnicodeDecodeError, OSError) as error:
        raise FileRejectedError(f"archive corrompue : {error}") from error


class ApiClient:
    """Lecture de l'API publique (heure du serveur, bougies journalières)."""

    def __init__(self, downloader: Downloader, base_url: str = API_BASE) -> None:
        self._downloader = downloader
        self._base = base_url

    def _json(self, url: str) -> Any:
        content = self._downloader.get(url)
        if content is None:
            raise DataError(f"réponse introuvable : {url}")
        try:
            return json.loads(content)
        except json.JSONDecodeError as error:
            raise FileRejectedError(f"réponse API illisible : {url}") from error

    def server_time_ms(self) -> int:
        payload = self._json(f"{self._base}/api/v3/time")
        if not isinstance(payload, dict) or not isinstance(payload.get("serverTime"), int):
            raise FileRejectedError("heure du serveur invalide")
        return int(payload["serverTime"])

    def klines(self, symbol: str, start_ms: int) -> list[list[Any]]:
        url = (
            f"{self._base}/api/v3/klines?symbol={symbol}&interval=1d"
            f"&startTime={start_ms}&limit={KLINES_LIMIT}"
        )
        payload = self._json(url)
        if not isinstance(payload, list):
            raise FileRejectedError("réponse de bougies invalide")
        return payload

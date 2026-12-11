"""Sources : adresses, archives, sommes de contrôle, téléchargeur, API (spécification 16.2)."""

import io
import json
import zipfile
from typing import Any

import pytest
import requests

from agent_trading.common.errors import DataError, TransientError
from agent_trading.data import sources
from agent_trading.data.parsing import FileRejectedError
from agent_trading.data.sources import (
    ApiClient,
    RequestsDownloader,
    archive_name,
    archive_url,
    checksum_url,
    parse_checksum,
    read_zip_csv,
    sha256_hex,
)
from data_helpers import make_zip


def test_archive_urls() -> None:
    assert archive_name("BTCUSDT", 2024, 1) == "BTCUSDT-1d-2024-01.zip"
    assert archive_url("BTCUSDT", 2024, 1) == (
        "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2024-01.zip"
    )
    assert checksum_url("ETHUSDT", 2025, 12).endswith("ETHUSDT-1d-2025-12.zip.CHECKSUM")


def test_read_zip_csv() -> None:
    assert read_zip_csv(make_zip("a.csv", "1,2,3\n")) == "1,2,3\n"


def test_zip_with_no_or_several_csv_is_rejected() -> None:
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("notes.txt", "rien")
    with pytest.raises(FileRejectedError, match="0 fichier"):
        read_zip_csv(empty.getvalue())
    double = io.BytesIO()
    with zipfile.ZipFile(double, "w") as archive:
        archive.writestr("a.csv", "1")
        archive.writestr("b.csv", "2")
    with pytest.raises(FileRejectedError, match="2 fichier"):
        read_zip_csv(double.getvalue())


def test_corrupted_zip_and_bad_encoding_are_rejected() -> None:
    with pytest.raises(FileRejectedError, match="corrompue"):
        read_zip_csv(b"ceci n'est pas une archive")
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("a.csv", b"\xff\xfe\xfa")
    with pytest.raises(FileRejectedError, match="corrompue"):
        read_zip_csv(bad.getvalue())


def test_parse_checksum() -> None:
    digest = sha256_hex(b"x")
    assert parse_checksum(f"{digest}  fichier.zip\n") == digest
    assert parse_checksum(digest.upper()) == digest
    with pytest.raises(FileRejectedError):
        parse_checksum("pas un hachage")
    with pytest.raises(FileRejectedError):
        parse_checksum("")


class _Response:
    def __init__(self, status: int, content: bytes = b"") -> None:
        self.status_code = status
        self.content = content


class _Session:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    def get(self, url: str, timeout: float) -> _Response:
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _downloader(monkeypatch: pytest.MonkeyPatch, outcomes: list[Any]) -> RequestsDownloader:
    monkeypatch.setattr(sources.time, "sleep", lambda _seconds: None)
    downloader = RequestsDownloader(retries=3)
    downloader._session = _Session(outcomes)  # type: ignore[assignment]  # noqa: SLF001
    return downloader


def test_downloader_returns_content_or_none_on_404(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _downloader(monkeypatch, [_Response(200, b"ok")]).get("u") == b"ok"
    assert _downloader(monkeypatch, [_Response(404)]).get("u") is None


def test_downloader_treats_403_like_a_missing_file(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _downloader(monkeypatch, [_Response(403)]).get("u") is None


def test_downloader_retries_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    downloader = _downloader(
        monkeypatch, [requests.ConnectionError("réseau"), _Response(500), _Response(200, b"ok")]
    )
    assert downloader.get("u") == b"ok"


def test_downloader_gives_up_with_a_transient_error(monkeypatch: pytest.MonkeyPatch) -> None:
    downloader = _downloader(monkeypatch, [_Response(500)] * 3)
    with pytest.raises(TransientError, match="téléchargement impossible"):
        downloader.get("u")


class _Fixed:
    def __init__(self, payload: bytes | None) -> None:
        self.payload = payload

    def get(self, url: str) -> bytes | None:
        return self.payload


def test_api_client_parses_time_and_klines() -> None:
    assert ApiClient(_Fixed(json.dumps({"serverTime": 5}).encode())).server_time_ms() == 5
    assert ApiClient(_Fixed(b"[]")).klines("BTCUSDT", 0) == []


@pytest.mark.parametrize("payload", [b"{}", b'{"serverTime": "5"}', b"pas du json"])
def test_api_client_rejects_bad_time_responses(payload: bytes) -> None:
    with pytest.raises((FileRejectedError, DataError)):
        ApiClient(_Fixed(payload)).server_time_ms()


def test_api_client_rejects_non_list_klines_and_missing_responses() -> None:
    with pytest.raises(FileRejectedError, match="invalide"):
        ApiClient(_Fixed(b'{"a": 1}')).klines("BTCUSDT", 0)
    with pytest.raises(DataError, match="introuvable"):
        ApiClient(_Fixed(None)).klines("BTCUSDT", 0)

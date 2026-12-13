"""Commande « exchange-info » : lecture des filtres réels, avec faux téléchargeur (P0)."""

import io
import json
from pathlib import Path

from agent_trading.cli import main
from exchange_helpers import exchange_info_payload


class _Fake:
    def __init__(self, payload: dict | None) -> None:  # type: ignore[type-arg]
        self.payload = payload
        self.urls: list[str] = []

    def get(self, url: str) -> bytes | None:
        self.urls.append(url)
        return None if self.payload is None else json.dumps(self.payload).encode()


def _run(tmp_path: Path, fake: _Fake, symbols: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["exchange-info", "--symbols", *symbols, "--out", str(tmp_path / "info")],
        stdout=out,
        stderr=err,
        downloader=fake,
    )
    return code, out.getvalue(), err.getvalue()


def test_prints_the_filters_and_saves_the_original_response(tmp_path: Path) -> None:
    fake = _Fake(exchange_info_payload())
    code, out, _ = _run(tmp_path, fake, ["BTCUSDT"])
    assert code == 0
    assert "https://data-api.binance.vision/api/v3/exchangeInfo?symbol=BTCUSDT" in fake.urls
    assert "pas de prix (tickSize)        : 0.01000000" in out
    assert "valeur minimale d'ordre       : 5.00000000" in out
    assert "ordre STOP_LOSS autorisé      : oui" in out
    saved = json.loads((tmp_path / "info" / "BTCUSDT.json").read_text(encoding="utf-8"))
    assert saved["symbols"][0]["symbol"] == "BTCUSDT"


def test_warns_when_stop_loss_is_not_allowed(tmp_path: Path) -> None:
    payload = exchange_info_payload()
    payload["symbols"][0]["orderTypes"] = ["LIMIT", "MARKET"]
    code, out, _ = _run(tmp_path, _Fake(payload), ["BTCUSDT"])
    assert code == 0 and "ordre STOP_LOSS autorisé      : NON" in out


def test_missing_response_and_unknown_symbol_are_reported(tmp_path: Path) -> None:
    code, _, err = _run(tmp_path, _Fake(None), ["BTCUSDT"])
    assert code == 2 and "introuvable" in err
    code, _, err = _run(tmp_path, _Fake(exchange_info_payload()), ["ETHUSDT"])
    assert code == 2 and "absente" in err

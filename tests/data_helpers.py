"""Données synthétiques et faux téléchargeur pour les tests du module de données.

Aucune donnée réelle, aucun réseau : bougies générées de façon déterministe (graine fixe).
Les lignes imitent le format des archives Binance : 12 champs, horodatages en ms ou µs.
"""

from __future__ import annotations

import hashlib
import io
import json
import random
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from agent_trading.common.clock import to_epoch_ms
from agent_trading.common.types import DAY_MS
from agent_trading.data.sources import API_BASE, archive_name, archive_url, checksum_url

CENTS = Decimal("0.01")


def day_ms(day: date) -> int:
    return to_epoch_ms(datetime(day.year, day.month, day.day, tzinfo=UTC))


def _fmt(value: Decimal) -> str:
    return f"{value:.8f}"


def make_rows(
    start: date, days: int, *, seed: int = 1, microseconds: bool = False, base: int = 100
) -> list[list[str]]:
    """Génère `days` bougies journalières cohérentes (variation inférieure à 3 % par jour)."""
    rng = random.Random(seed)
    rows: list[list[str]] = []
    previous_close = Decimal(base)
    for offset in range(days):
        open_ms = day_ms(start + timedelta(days=offset))
        open_ = previous_close
        close = max(Decimal(10), open_ + Decimal(rng.randint(-200, 200)) * open_ / Decimal(10000))
        close = close.quantize(CENTS)
        high = max(open_, close) + Decimal(rng.randint(0, 100)) / 100
        low = max(Decimal(1), min(open_, close) - Decimal(rng.randint(0, 100)) / 100)
        volume = Decimal(rng.randint(100, 1000))
        scale = 1000 if microseconds else 1
        rows.append(
            [
                str(open_ms * scale),
                _fmt(open_),
                _fmt(high),
                _fmt(low),
                _fmt(close),
                _fmt(volume),
                str((open_ms + DAY_MS - 1) * scale),
                _fmt((volume * close).quantize(CENTS)),
                str(rng.randint(100, 500)),
                _fmt(volume / 2),
                _fmt((volume * close / 2).quantize(CENTS)),
                "0",
            ]
        )
        previous_close = close
    return rows


def rows_to_csv(rows: list[list[str]], *, header: bool = False) -> str:
    lines = []
    if header:
        lines.append(
            "open_time,open,high,low,close,volume,close_time,quote_volume,count,tb,tq,ignore"
        )
    lines += [",".join(row) for row in rows]
    return "\n".join(lines) + "\n"


def make_zip(csv_name: str, csv_text: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(csv_name, csv_text)
    return buffer.getvalue()


def month_zip_bytes(symbol: str, year: int, month: int, rows: list[list[str]]) -> bytes:
    name = archive_name(symbol, year, month)
    return make_zip(name.replace(".zip", ".csv"), rows_to_csv(rows))


def split_by_month(rows: list[list[str]]) -> dict[tuple[int, int], list[list[str]]]:
    months: dict[tuple[int, int], list[list[str]]] = {}
    for row in rows:
        moment = datetime.fromtimestamp(int(row[0][:13]) / 1000, UTC)
        months.setdefault((moment.year, moment.month), []).append(row)
    return months


class FakeBinance:
    """Faux téléchargeur : archives mensuelles, sommes de contrôle, heure serveur et bougies API."""

    def __init__(self, server_time_ms: int) -> None:
        self.files: dict[str, bytes] = {}
        self.api_rows: dict[str, list[list[str]]] = {}
        self.server_time_ms = server_time_ms
        self.requested: list[str] = []

    def add_archives(
        self,
        symbol: str,
        rows: list[list[str]],
        *,
        until_month: tuple[int, int] | None = None,
        with_checksum: bool = True,
    ) -> None:
        for (year, month), month_rows in split_by_month(rows).items():
            if until_month is not None and (year, month) > until_month:
                continue
            content = month_zip_bytes(symbol, year, month, month_rows)
            self.files[archive_url(symbol, year, month)] = content
            if with_checksum:
                digest = hashlib.sha256(content).hexdigest()
                text = f"{digest}  {archive_name(symbol, year, month)}\n"
                self.files[checksum_url(symbol, year, month)] = text.encode()

    def get(self, url: str) -> bytes | None:
        self.requested.append(url)
        if url == f"{API_BASE}/api/v3/time":
            return json.dumps({"serverTime": self.server_time_ms}).encode()
        if url.startswith(f"{API_BASE}/api/v3/klines"):
            query = parse_qs(urlparse(url).query)
            symbol, start = query["symbol"][0], int(query["startTime"][0])
            rows = [r for r in self.api_rows.get(symbol, []) if int(r[0]) >= start]
            payload = [
                [int(r[0]), *r[1:6], int(r[6]), r[7], int(r[8]), r[9], r[10], r[11]] for r in rows
            ]
            return json.dumps(payload[: int(query["limit"][0])]).encode()
        return self.files.get(url)


def make_candles(symbol: str, start: date, days: int, *, seed: int = 1):  # noqa: ANN201
    """Bougies synthétiques déjà analysées (même chemin que l'import réel)."""
    from agent_trading.data.parsing import parse_csv

    csv_text = rows_to_csv(make_rows(start, days, seed=seed))
    return parse_csv(symbol, csv_text, source="archive", batch_id="archive:test").candles


# --- scénario complet : import synthétique de bout en bout -----------------------------------

from dataclasses import dataclass, field, replace  # noqa: E402
from pathlib import Path  # noqa: E402

from agent_trading.common.clock import ManualClock  # noqa: E402
from agent_trading.common.config import DataParams, load_config  # noqa: E402
from agent_trading.data.importer import Importer, SymbolImport  # noqa: E402
from agent_trading.data.sources import ApiClient  # noqa: E402
from agent_trading.data.store import MarketStore  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CONFIG = REPO_ROOT / "config" / "strategy.toml"
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
FIRST_DAY = date(2024, 1, 1)
LAST_API_DAY = date(2026, 12, 12)  # jour en cours à NOW : bougie non finalisée


def data_params(*generalization: str) -> DataParams:
    base = load_config(SHIPPED_CONFIG).settings.data
    return replace(base, generalization_symbols=tuple(generalization) or ("SOLUSDT",))


@dataclass
class Scenario:
    store: MarketStore
    importer: Importer
    api: ApiClient
    clock: ManualClock
    fake: FakeBinance
    params: DataParams
    raw_dir: Path
    rows: dict[str, list[list[str]]] = field(default_factory=dict)
    results: dict[str, SymbolImport] = field(default_factory=dict)

    def import_all(self) -> None:
        for symbol in self.rows:
            self.results[symbol] = self.importer.import_symbol(
                symbol, since=(FIRST_DAY.year, FIRST_DAY.month), api=self.api
            )


def build_scenario(
    tmp_path: Path,
    symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT", "SOLUSDT"),
    *,
    run: bool = True,
) -> Scenario:
    clock = ManualClock(NOW)
    fake = FakeBinance(server_time_ms=to_epoch_ms(NOW))
    days = (LAST_API_DAY - FIRST_DAY).days + 1
    rows: dict[str, list[list[str]]] = {}
    for index, symbol in enumerate(symbols, start=1):
        rows[symbol] = make_rows(FIRST_DAY, days, seed=index, base=100 * index)
        fake.add_archives(symbol, rows[symbol], until_month=(2026, 11))
        overlap_start = day_ms(date(2026, 11, 25))
        fake.api_rows[symbol] = [r for r in rows[symbol] if int(r[0]) >= overlap_start]
    store = MarketStore(tmp_path / "market.sqlite")
    params = data_params()
    importer = Importer(store, tmp_path / "raw", clock, params, downloader=fake)
    scenario = Scenario(
        store, importer, ApiClient(fake), clock, fake, params, tmp_path / "raw", rows
    )
    if run:
        scenario.import_all()
    return scenario

"""Import des bougies : archives mensuelles puis API, avec archives brutes conservées.

Chaque fichier ou réponse est un lot atomique (tout ou rien). Les fichiers originaux sont
conservés tels quels dans le dossier brut : une reconstruction hors ligne redonne la même
empreinte de jeu de données (spécification 16.3, 16.7 et 16.9).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_trading.common.clock import Clock, to_epoch_ms
from agent_trading.common.config import DataParams
from agent_trading.common.errors import DataConflictError
from agent_trading.common.types import DAY_MS, ONE_DAY, SOURCE_API, SOURCE_ARCHIVE
from agent_trading.data.findings import Finding, Severity
from agent_trading.data.parsing import (
    FileRejectedError,
    ParsedFile,
    parse_api_rows,
    parse_csv,
)
from agent_trading.data.sources import (
    KLINES_LIMIT,
    ApiClient,
    Downloader,
    archive_name,
    archive_url,
    checksum_url,
    parse_checksum,
    read_zip_csv,
    sha256_hex,
)
from agent_trading.data.store import MarketStore

STATUS_IMPORTED = "importe"
STATUS_REJECTED = "rejete"
STATUS_CONFLICT = "conflit"
FIRST_ARCHIVE_MONTH = (2017, 8)  # premiers marchés BTC et ETH sur Binance
API_OVERLAP_DAYS = 2  # recoupement archive / API (16.4)


@dataclass(slots=True)
class SymbolImport:
    """Bilan d'import d'un symbole."""

    symbol: str
    files_imported: int = 0
    files_rejected: int = 0
    months_missing: list[str] = field(default_factory=list)
    rows_ok: int = 0
    rows_rejected: int = 0
    api_rows: int = 0
    divergences: int = 0
    suspended: bool = False


def _months(first: tuple[int, int], now: datetime) -> list[tuple[int, int]]:
    """Mois complets, du premier mois jusqu'au mois précédant le mois courant (UTC)."""
    last = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    result: list[tuple[int, int]] = []
    year, month = first
    while (year, month) <= last:
        result.append((year, month))
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)
    return result


class Importer:
    """Orchestre l'import d'un symbole ; sans téléchargeur, fonctionne hors ligne."""

    def __init__(
        self,
        store: MarketStore,
        raw_dir: Path,
        clock: Clock,
        params: DataParams,
        *,
        downloader: Downloader | None = None,
    ) -> None:
        self._store = store
        self._raw = raw_dir
        self._clock = clock
        self._params = params
        self._downloader = downloader

    # --- archives mensuelles ----------------------------------------------------------------

    def _load(self, path: Path, url: str) -> bytes | None:
        """Lit le fichier brut local s'il existe, sinon le télécharge et le conserve tel quel."""
        if path.is_file():
            return path.read_bytes()
        if self._downloader is None:
            return None
        content = self._downloader.get(url)
        if content is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return content

    def import_archives(
        self, symbol: str, result: SymbolImport, *, since: tuple[int, int] = FIRST_ARCHIVE_MONTH
    ) -> None:
        started = False
        self._store.clear_symbol_findings(symbol)
        for year, month in _months(since, self._clock.now()):
            name = archive_name(symbol, year, month)
            path = self._raw / symbol / name
            content = self._load(path, archive_url(symbol, year, month))
            if content is None:
                if started:
                    result.months_missing.append(f"{year:04d}-{month:02d}")
                    self._store.record_findings(
                        [
                            Finding(
                                Severity.ALERT,
                                "archive_absente",
                                f"archive absente : {name}",
                                symbol,
                            )
                        ]
                    )
                continue
            started = True
            batch_id = f"{SOURCE_ARCHIVE}:{name}"
            self._store.clear_batch(batch_id)
            if not self._verify_checksum(symbol, batch_id, path, content, year, month):
                self._reject(symbol, batch_id, name, content, "somme de contrôle invalide", result)
                continue
            try:
                parsed = parse_csv(
                    symbol, read_zip_csv(content), source=SOURCE_ARCHIVE, batch_id=batch_id
                )
            except FileRejectedError as error:
                self._reject(symbol, batch_id, name, content, str(error), result)
                continue
            if not self._store_batch(
                symbol, batch_id, name, content, parsed, SOURCE_ARCHIVE, result
            ):
                return  # symbole suspendu : on arrête l'import de ses archives

    def _verify_checksum(
        self, symbol: str, batch_id: str, path: Path, content: bytes, year: int, month: int
    ) -> bool:
        sum_path = path.with_name(path.name + ".CHECKSUM")
        raw = self._load(sum_path, checksum_url(symbol, year, month))
        if raw is None:
            self._store.record_findings(
                [
                    Finding(
                        Severity.INFO,
                        "checksum_absent",
                        f"pas de somme de contrôle pour {path.name}",
                        symbol,
                        batch_id,
                    )
                ]
            )
            return True
        try:
            expected = parse_checksum(raw.decode("utf-8", errors="replace"))
        except FileRejectedError:
            return False
        return expected == sha256_hex(content)

    def _reject(
        self,
        symbol: str,
        batch_id: str,
        name: str,
        content: bytes,
        reason: str,
        result: SymbolImport,
    ) -> None:
        with self._store.transaction():
            self._store.record_batch(
                batch_id=batch_id,
                source=SOURCE_ARCHIVE if batch_id.startswith(SOURCE_ARCHIVE) else SOURCE_API,
                symbol=symbol,
                name=name,
                content_sha256=sha256_hex(content),
                first_open=None,
                last_open=None,
                rows_total=0,
                rows_ok=0,
                rows_rejected=0,
                status=STATUS_REJECTED,
                imported_at=self._clock.now(),
            )
            self._store.record_findings(
                [
                    Finding(
                        Severity.FILE_REJECTED,
                        "fichier_rejete",
                        f"{name} : {reason}",
                        symbol,
                        batch_id,
                    )
                ]
            )
        result.files_rejected += 1

    def _store_batch(  # noqa: PLR0913
        self,
        symbol: str,
        batch_id: str,
        name: str,
        content: bytes,
        parsed: ParsedFile,
        source: str,
        result: SymbolImport,
    ) -> bool:
        """Enregistre un lot atomiquement. Retourne False si un conflit suspend le symbole."""
        candles = parsed.candles
        try:
            with self._store.transaction():
                self._store.record_batch(
                    batch_id=batch_id,
                    source=source,
                    symbol=symbol,
                    name=name,
                    content_sha256=sha256_hex(content),
                    first_open=min((c.open_time for c in candles), default=None),
                    last_open=max((c.open_time for c in candles), default=None),
                    rows_total=parsed.rows_total,
                    rows_ok=len(candles),
                    rows_rejected=len(parsed.rejected),
                    status=STATUS_IMPORTED,
                    imported_at=self._clock.now(),
                )
                self._store.record_rejected(batch_id, parsed.rejected)
                self._store.record_findings(parsed.findings)
                inserted = self._store.insert_candles(candles)
                if inserted.divergences:
                    self._store.record_findings(
                        [
                            Finding(
                                Severity.ALERT,
                                "recoupement_divergent",
                                f"archive et API divergent le {d.open_time.date()} "
                                "(archive retenue)",
                                symbol,
                                batch_id,
                            )
                            for d in inserted.divergences
                        ]
                    )
        except DataConflictError as error:
            with self._store.transaction():
                self._store.record_batch(
                    batch_id=batch_id,
                    source=source,
                    symbol=symbol,
                    name=name,
                    content_sha256=sha256_hex(content),
                    first_open=None,
                    last_open=None,
                    rows_total=parsed.rows_total,
                    rows_ok=0,
                    rows_rejected=len(parsed.rejected),
                    status=STATUS_CONFLICT,
                    imported_at=self._clock.now(),
                )
                self._store.record_findings(
                    [Finding(Severity.CRITICAL, "doublon_divergent", str(error), symbol, batch_id)]
                )
            result.suspended = True
            return False
        result.files_imported += 1
        result.rows_ok += len(candles)
        result.rows_rejected += len(parsed.rejected)
        result.divergences += len(inserted.divergences)
        return True

    # --- API : jours récents ---------------------------------------------------------------

    def fill_recent(self, symbol: str, api: ApiClient, result: SymbolImport) -> None:
        server_ms = api.server_time_ms()
        last = self._store.last_final_open(symbol)
        start = (
            (last - ONE_DAY * API_OVERLAP_DAYS)
            if last
            else datetime(FIRST_ARCHIVE_MONTH[0], FIRST_ARCHIVE_MONTH[1], 1, tzinfo=UTC)
        )
        start_ms = to_epoch_ms(start)
        while start_ms <= server_ms and not result.suspended:
            rows = api.klines(symbol, start_ms)
            if not rows:
                break
            payload = {
                "symbol": symbol,
                "interval": "1d",
                "request_start_ms": start_ms,
                "server_time_ms": server_ms,
                "rows": rows,
            }
            name = f"api-1d-{start_ms}-{server_ms}.json"
            content = json.dumps(payload, sort_keys=True).encode("utf-8")
            path = self._raw / symbol / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            self._process_api_payload(symbol, name, content, payload, result)
            last_open_ms = int(rows[-1][0])
            if len(rows) < KLINES_LIMIT:
                break
            start_ms = last_open_ms + DAY_MS

    def replay_api_files(self, symbol: str, result: SymbolImport) -> None:
        """Hors ligne : rejoue les réponses API déjà conservées, dans l'ordre de l'heure serveur."""
        files = sorted((self._raw / symbol).glob("api-1d-*.json"), key=self._api_sort_key)
        for path in files:
            if result.suspended:
                return
            content = path.read_bytes()
            try:
                payload = json.loads(content)
            except json.JSONDecodeError:
                self._store.clear_batch(f"{SOURCE_API}:{symbol}:{path.stem}")
                self._reject(
                    symbol,
                    f"{SOURCE_API}:{symbol}:{path.stem}",
                    path.name,
                    content,
                    "JSON illisible",
                    result,
                )
                continue
            self._process_api_payload(symbol, path.name, content, payload, result)

    @staticmethod
    def _api_sort_key(path: Path) -> tuple[int, int]:
        parts = path.stem.split("-")  # api-1d-<start>-<server>
        return int(parts[3]), int(parts[2])

    def _process_api_payload(
        self, symbol: str, name: str, content: bytes, payload: dict[str, Any], result: SymbolImport
    ) -> None:
        batch_id = f"{SOURCE_API}:{symbol}:{Path(name).stem}"
        self._store.clear_batch(batch_id)
        try:
            server_ms = int(payload["server_time_ms"])
            parsed = parse_api_rows(symbol, payload["rows"], source=SOURCE_API, batch_id=batch_id)
        except (KeyError, TypeError, ValueError, FileRejectedError) as error:
            self._reject(symbol, batch_id, name, content, f"réponse API invalide ({error})", result)
            return
        margin_ms = self._params.finalization_delay_min_minutes * 60_000
        final_candles = []
        for candle in parsed.candles:
            final = to_epoch_ms(candle.close_time) + 1 + margin_ms <= server_ms
            final_candles.append(replace(candle, is_final=final))
            if not final:
                parsed.findings.append(
                    Finding(
                        Severity.INFO,
                        "non_finalisee",
                        f"bougie du {candle.open_time.date()} non finalisée : jamais servie",
                        symbol,
                        batch_id,
                    )
                )
        parsed.candles[:] = final_candles
        if self._store_batch(symbol, batch_id, name, content, parsed, SOURCE_API, result):
            result.api_rows += len(final_candles)

    # --- un symbole entier -------------------------------------------------------------------

    def import_symbol(
        self,
        symbol: str,
        *,
        since: tuple[int, int] = FIRST_ARCHIVE_MONTH,
        api: ApiClient | None = None,
    ) -> SymbolImport:
        """Archives, puis API en ligne ; hors ligne, rejoue les réponses API conservées."""
        result = SymbolImport(symbol=symbol)
        self.import_archives(symbol, result, since=since)
        if result.suspended:
            return result
        if api is not None:
            self.fill_recent(symbol, api, result)
        else:
            self.replay_api_files(symbol, result)
        return result


__all__ = ["Importer", "SymbolImport"]

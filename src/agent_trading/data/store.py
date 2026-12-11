"""Base SQLite des bougies, lots, constats et scellement (spécification 16.3 et 16.6).

Prix et volumes sont stockés en texte (Decimal exact). Les imports sont atomiques : une
transaction par lot, tout ou rien. Les corrections ne modifient jamais : un conflit
lève une erreur et annule le lot.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from agent_trading.common.clock import ensure_utc, from_epoch_ms, to_epoch_ms
from agent_trading.common.errors import DataConflictError
from agent_trading.common.types import SOURCE_API, SOURCE_ARCHIVE, Candle
from agent_trading.data.findings import Finding, RejectedRow

_SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL,
    interval TEXT NOT NULL,
    open_time_ms INTEGER NOT NULL,
    open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL, close TEXT NOT NULL,
    volume TEXT NOT NULL,
    close_time_ms INTEGER NOT NULL,
    quote_volume TEXT NOT NULL,
    trade_count INTEGER NOT NULL,
    source TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    is_final INTEGER NOT NULL,
    PRIMARY KEY (symbol, interval, open_time_ms)
);
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    first_open_ms INTEGER,
    last_open_ms INTEGER,
    rows_total INTEGER NOT NULL,
    rows_ok INTEGER NOT NULL,
    rows_rejected INTEGER NOT NULL,
    status TEXT NOT NULL,
    imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejected_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    line_number INTEGER NOT NULL,
    raw TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT,
    symbol TEXT NOT NULL,
    severity TEXT NOT NULL,
    code TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_versions (
    version TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    symbols TEXT NOT NULL,
    coverage TEXT NOT NULL,
    validated INTEGER NOT NULL,
    report_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seal (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    holdout_start_ms INTEGER NOT NULL,
    sealed_at TEXT NOT NULL,
    dataset_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seal_access_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    access_number INTEGER NOT NULL,
    accessed_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    dataset_version TEXT NOT NULL
);
"""

_COLUMNS = (
    "symbol, interval, open_time_ms, open, high, low, close, volume, close_time_ms, "
    "quote_volume, trade_count, source, batch_id, is_final"
)


@dataclass(frozen=True, slots=True)
class Divergence:
    """Écart entre archive et API sur la même bougie : l'archive prime (16.4)."""

    symbol: str
    open_time: datetime
    kept_source: str


@dataclass(slots=True)
class InsertResult:
    """Bilan d'une insertion de bougies."""

    inserted: int = 0
    identical: int = 0
    finalized: int = 0
    divergences: list[Divergence] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Seal:
    """Frontière du jeu final scellé : figée à la date du scellement."""

    holdout_start: datetime
    sealed_at: datetime
    dataset_version: str


@dataclass(frozen=True, slots=True)
class DatasetVersion:
    """Version d'un jeu de données : empreinte, couverture, validation et rapport."""

    version: str
    created_at: datetime
    symbols: tuple[str, ...]
    coverage: dict[str, int]
    validated: bool
    report: dict[str, Any]


def _canonical(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _row_to_candle(row: sqlite3.Row) -> Candle:
    return Candle(
        symbol=row["symbol"],
        interval=row["interval"],
        open_time=from_epoch_ms(row["open_time_ms"]),
        open=Decimal(row["open"]),
        high=Decimal(row["high"]),
        low=Decimal(row["low"]),
        close=Decimal(row["close"]),
        volume=Decimal(row["volume"]),
        close_time=from_epoch_ms(row["close_time_ms"]),
        quote_volume=Decimal(row["quote_volume"]),
        trade_count=row["trade_count"],
        source=row["source"],
        batch_id=row["batch_id"],
        is_final=bool(row["is_final"]),
    )


def _same_values(left: Candle, right: Candle) -> bool:
    return (
        left.open == right.open
        and left.high == right.high
        and left.low == right.low
        and left.close == right.close
        and left.volume == right.volume
        and left.close_time == right.close_time
        and left.quote_volume == right.quote_volume
        and left.trade_count == right.trade_count
    )


def _candle_params(candle: Candle) -> tuple[Any, ...]:
    return (
        candle.symbol,
        candle.interval,
        to_epoch_ms(candle.open_time),
        str(candle.open),
        str(candle.high),
        str(candle.low),
        str(candle.close),
        str(candle.volume),
        to_epoch_ms(candle.close_time),
        str(candle.quote_volume),
        candle.trade_count,
        candle.source,
        candle.batch_id,
        int(candle.is_final),
    )


class MarketStore:
    """Accès à la base SQLite des données de marché."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._depth = 0
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Transaction tout ou rien ; une transaction imbriquée rejoint la transaction en cours."""
        if self._depth:
            yield
            return
        self._conn.execute("BEGIN")
        self._depth = 1
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")
        finally:
            self._depth = 0

    # --- bougies -----------------------------------------------------------------------

    def insert_candles(self, candles: Sequence[Candle]) -> InsertResult:
        """Insère des bougies ; identiques ignorées ; divergence de sources : archive prime ;
        divergence de même source : conflit (DataConflictError, le lot entier est annulé)."""
        result = InsertResult()
        with self.transaction():
            for candle in candles:
                key = (candle.symbol, candle.interval, to_epoch_ms(candle.open_time))
                row = self._conn.execute(
                    f"SELECT {_COLUMNS} FROM candles "  # noqa: S608 (colonnes constantes)
                    "WHERE symbol = ? AND interval = ? AND open_time_ms = ?",
                    key,
                ).fetchone()
                if row is None:
                    self._write(candle, replace=False)
                    result.inserted += 1
                    continue
                existing = _row_to_candle(row)
                if not existing.is_final:
                    self._write(candle, replace=True)
                    result.finalized += int(candle.is_final)
                    continue
                if not candle.is_final or _same_values(existing, candle):
                    result.identical += 1
                    continue
                if existing.source == candle.source:
                    raise DataConflictError(
                        f"doublon divergent pour {candle.symbol} le {candle.open_time.date()} "
                        f"(source {candle.source}, lots {existing.batch_id} et {candle.batch_id})"
                    )
                if candle.source == SOURCE_ARCHIVE:  # l'archive remplace l'API
                    self._write(candle, replace=True)
                result.divergences.append(
                    Divergence(candle.symbol, candle.open_time, kept_source=SOURCE_ARCHIVE)
                )
        return result

    def _write(self, candle: Candle, *, replace: bool) -> None:
        verb = "INSERT OR REPLACE" if replace else "INSERT"
        self._conn.execute(
            f"{verb} INTO candles ({_COLUMNS}) VALUES ({','.join('?' * 14)})",  # noqa: S608
            _candle_params(candle),
        )

    def candles(
        self,
        symbol: str,
        *,
        interval: str = "1d",
        start: datetime | None = None,
        end: datetime | None = None,
        final_only: bool = True,
    ) -> list[Candle]:
        """Bougies d'un symbole, triées ; début inclus, fin exclue (sur l'ouverture)."""
        clauses = ["symbol = ?", "interval = ?"]
        params: list[Any] = [symbol, interval]
        if start is not None:
            clauses.append("open_time_ms >= ?")
            params.append(to_epoch_ms(start))
        if end is not None:
            clauses.append("open_time_ms < ?")
            params.append(to_epoch_ms(end))
        if final_only:
            clauses.append("is_final = 1")
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM candles WHERE {' AND '.join(clauses)} "  # noqa: S608
            "ORDER BY open_time_ms",
            params,
        ).fetchall()
        return [_row_to_candle(row) for row in rows]

    def symbols(self) -> list[str]:
        rows = self._conn.execute("SELECT DISTINCT symbol FROM candles ORDER BY symbol").fetchall()
        return [row["symbol"] for row in rows]

    def last_final_open(self, symbol: str) -> datetime | None:
        row = self._conn.execute(
            "SELECT MAX(open_time_ms) AS last FROM candles WHERE symbol = ? AND is_final = 1",
            (symbol,),
        ).fetchone()
        return None if row["last"] is None else from_epoch_ms(row["last"])

    # --- lots, lignes rejetées, constats --------------------------------------------------

    def record_batch(  # noqa: PLR0913 (une ligne de la table batches)
        self,
        *,
        batch_id: str,
        source: str,
        symbol: str,
        name: str,
        content_sha256: str,
        first_open: datetime | None,
        last_open: datetime | None,
        rows_total: int,
        rows_ok: int,
        rows_rejected: int,
        status: str,
        imported_at: datetime,
    ) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                batch_id,
                source,
                symbol,
                name,
                content_sha256,
                None if first_open is None else to_epoch_ms(first_open),
                None if last_open is None else to_epoch_ms(last_open),
                rows_total,
                rows_ok,
                rows_rejected,
                status,
                ensure_utc(imported_at).isoformat(),
            ),
        )

    def clear_batch(self, batch_id: str) -> None:
        """Efface lignes rejetées et constats d'un lot avant de le réimporter (pas de doublons)."""
        self._conn.execute("DELETE FROM rejected_rows WHERE batch_id = ?", (batch_id,))
        self._conn.execute("DELETE FROM findings WHERE batch_id = ?", (batch_id,))

    def clear_symbol_findings(self, symbol: str) -> None:
        """Efface les constats d'un symbole qui ne dépendent d'aucun lot (archives absentes)."""
        self._conn.execute("DELETE FROM findings WHERE symbol = ? AND batch_id IS NULL", (symbol,))

    def record_rejected(self, batch_id: str, rows: Sequence[RejectedRow]) -> None:
        self._conn.executemany(
            "INSERT INTO rejected_rows (batch_id, line_number, raw, reason) VALUES (?,?,?,?)",
            [(batch_id, row.line_number, row.raw, row.reason) for row in rows],
        )

    def record_findings(self, findings: Sequence[Finding]) -> None:
        self._conn.executemany(
            "INSERT INTO findings (batch_id, symbol, severity, code, message) VALUES (?,?,?,?,?)",
            [(f.batch_id, f.symbol, f.severity.value, f.code, f.message) for f in findings],
        )

    def batches(self, symbol: str | None = None) -> list[sqlite3.Row]:
        if symbol is None:
            return self._conn.execute("SELECT * FROM batches ORDER BY batch_id").fetchall()
        return self._conn.execute(
            "SELECT * FROM batches WHERE symbol = ? ORDER BY batch_id", (symbol,)
        ).fetchall()

    def findings(self, symbol: str | None = None) -> list[sqlite3.Row]:
        if symbol is None:
            return self._conn.execute("SELECT * FROM findings ORDER BY id").fetchall()
        return self._conn.execute(
            "SELECT * FROM findings WHERE symbol = ? ORDER BY id", (symbol,)
        ).fetchall()

    def rejected_row_count(self, symbol: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM rejected_rows r JOIN batches b ON b.batch_id = r.batch_id "
            "WHERE b.symbol = ?",
            (symbol,),
        ).fetchone()
        return int(row["n"])

    # --- empreinte et versions de jeu de données -------------------------------------------

    def fingerprint(self, coverage: dict[str, int]) -> str:
        """Empreinte du contenu final de chaque symbole jusqu'à sa couverture (16.3).

        Indépendante de la source et du lot : un rechargement depuis les archives brutes
        redonne la même empreinte.
        """
        digest = hashlib.sha256()
        for symbol in sorted(coverage):
            digest.update(f"#{symbol}\n".encode())
            end = from_epoch_ms(coverage[symbol] + 1)
            for candle in self.candles(symbol, end=end):
                line = "|".join(
                    (
                        str(to_epoch_ms(candle.open_time)),
                        _canonical(candle.open),
                        _canonical(candle.high),
                        _canonical(candle.low),
                        _canonical(candle.close),
                        _canonical(candle.volume),
                        str(to_epoch_ms(candle.close_time)),
                        _canonical(candle.quote_volume),
                        str(candle.trade_count),
                    )
                )
                digest.update(line.encode() + b"\n")
        return digest.hexdigest()

    def coverage(self, symbols: Sequence[str]) -> dict[str, int]:
        """Dernière ouverture finalisée de chaque symbole (millisecondes epoch)."""
        result: dict[str, int] = {}
        for symbol in symbols:
            last = self.last_final_open(symbol)
            if last is not None:
                result[symbol] = to_epoch_ms(last)
        return result

    def save_dataset_version(self, version: DatasetVersion) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO dataset_versions VALUES (?,?,?,?,?,?)",
            (
                version.version,
                ensure_utc(version.created_at).isoformat(),
                json.dumps(list(version.symbols)),
                json.dumps(version.coverage, sort_keys=True),
                int(version.validated),
                json.dumps(version.report, sort_keys=True, ensure_ascii=False),
            ),
        )

    def get_dataset_version(self, version: str) -> DatasetVersion | None:
        row = self._conn.execute(
            "SELECT * FROM dataset_versions WHERE version = ?", (version,)
        ).fetchone()
        return None if row is None else self._version_from_row(row)

    def dataset_versions(self) -> list[DatasetVersion]:
        rows = self._conn.execute("SELECT * FROM dataset_versions ORDER BY created_at").fetchall()
        return [self._version_from_row(row) for row in rows]

    @staticmethod
    def _version_from_row(row: sqlite3.Row) -> DatasetVersion:
        return DatasetVersion(
            version=row["version"],
            created_at=datetime.fromisoformat(row["created_at"]),
            symbols=tuple(json.loads(row["symbols"])),
            coverage={key: int(value) for key, value in json.loads(row["coverage"]).items()},
            validated=bool(row["validated"]),
            report=json.loads(row["report_json"]),
        )

    # --- scellement du jeu final -------------------------------------------------------------

    def get_seal(self) -> Seal | None:
        row = self._conn.execute("SELECT * FROM seal WHERE id = 1").fetchone()
        if row is None:
            return None
        return Seal(
            holdout_start=from_epoch_ms(row["holdout_start_ms"]),
            sealed_at=datetime.fromisoformat(row["sealed_at"]),
            dataset_version=row["dataset_version"],
        )

    def create_seal_if_absent(
        self, holdout_start: datetime, sealed_at: datetime, dataset_version: str
    ) -> Seal:
        """Crée le scellement une seule fois : la frontière ne bouge plus ensuite."""
        existing = self.get_seal()
        if existing is not None:
            return existing
        self._conn.execute(
            "INSERT INTO seal VALUES (1, ?, ?, ?)",
            (to_epoch_ms(holdout_start), ensure_utc(sealed_at).isoformat(), dataset_version),
        )
        seal = self.get_seal()
        assert seal is not None  # noqa: S101
        return seal

    def log_holdout_access(self, reason: str, dataset_version: str, at: datetime) -> int:
        """Journalise un accès explicite au jeu final et retourne son numéro d'ordre."""
        number = self.holdout_access_count() + 1
        self._conn.execute(
            "INSERT INTO seal_access_log (access_number, accessed_at, reason, dataset_version) "
            "VALUES (?,?,?,?)",
            (number, ensure_utc(at).isoformat(), reason, dataset_version),
        )
        return number

    def holdout_access_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS n FROM seal_access_log").fetchone()
        return int(row["n"])

    def holdout_access_log(self) -> list[sqlite3.Row]:
        return self._conn.execute("SELECT * FROM seal_access_log ORDER BY id").fetchall()


__all__ = [
    "SOURCE_API",
    "DatasetVersion",
    "Divergence",
    "InsertResult",
    "MarketStore",
    "Seal",
]

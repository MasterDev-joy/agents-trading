"""Lecture des bougies : archives CSV et réponses de l'API (spécification 16.4).

Contrôles de ce module : structure (fichier rejeté), unité du temps, types, cohérence
OHLC, alignement 00:00 UTC (lignes rejetées). Rien n'est jamais corrigé en silence.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from agent_trading.common.clock import from_epoch_ms
from agent_trading.common.errors import DataError
from agent_trading.common.money import to_decimal
from agent_trading.common.types import DAY_MS, Candle
from agent_trading.data.findings import Finding, RejectedRow, Severity

EXPECTED_FIELDS = 12
MILLISECOND_DIGITS = 13
MICROSECOND_DIGITS = 16


class FileRejectedError(DataError):
    """Fichier ou réponse rejeté en entier (structure invalide, vide, corrompu)."""


class RowRejectedError(ValueError):
    """Ligne rejetée : porte un code de motif (types, ohlc, alignement, unite_temps)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(slots=True)
class ParsedFile:
    """Résultat de la lecture d'un fichier ou d'une réponse."""

    candles: list[Candle] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    header_present: bool = False
    unit_normalized_rows: int = 0

    @property
    def rows_total(self) -> int:
        return len(self.candles) + len(self.rejected)


def _epoch_ms(text: str) -> tuple[int, bool]:
    """Normalise par ordre de grandeur : 13 chiffres = millisecondes, 16 = microsecondes."""
    if not text.isdigit():
        raise RowRejectedError("types", f"horodatage non numérique : {text!r}")
    if len(text) == MILLISECOND_DIGITS:
        return int(text), False
    if len(text) == MICROSECOND_DIGITS:
        return int(text) // 1000, True
    raise RowRejectedError("unite_temps", f"horodatage de {len(text)} chiffres non reconnu")


def _decimal(text: str, name: str) -> Decimal:
    try:
        return to_decimal(text.strip())
    except (ValueError, TypeError) as error:
        raise RowRejectedError("types", f"{name} invalide : {text!r}") from error


def parse_fields(
    symbol: str, fields: Sequence[str], *, source: str, batch_id: str
) -> tuple[Candle, bool]:
    """Transforme les 12 champs d'une ligne en bougie. Retourne (bougie, unité normalisée)."""
    open_ms, open_converted = _epoch_ms(fields[0].strip())
    close_ms, close_converted = _epoch_ms(fields[6].strip())
    open_, high, low, close = (
        _decimal(fields[i], n) for i, n in enumerate(("open", "high", "low", "close"), 1)
    )
    volume = _decimal(fields[5], "volume")
    quote_volume = _decimal(fields[7], "quote_volume")
    trades_text = fields[8].strip()
    if not trades_text.isdigit():
        raise RowRejectedError("types", f"nombre de trades invalide : {trades_text!r}")
    if min(open_, high, low, close) <= 0:
        raise RowRejectedError("types", "prix nul ou négatif")
    if volume < 0 or quote_volume < 0:
        raise RowRejectedError("types", "volume négatif")
    if not (low <= open_ <= high and low <= close <= high):
        raise RowRejectedError("ohlc", "incohérence OHLC (bas <= ouverture, clôture <= haut)")
    if open_ms % DAY_MS != 0:
        raise RowRejectedError("alignement", "ouverture non alignée sur 00:00 UTC")
    if close_ms != open_ms + DAY_MS - 1:
        raise RowRejectedError("alignement", "clôture différente de ouverture + 1 jour - 1 ms")
    candle = Candle(
        symbol=symbol,
        open_time=from_epoch_ms(open_ms),
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        close_time=from_epoch_ms(close_ms),
        quote_volume=quote_volume,
        trade_count=int(trades_text),
        source=source,
        batch_id=batch_id,
    )
    return candle, open_converted or close_converted


def _consume_row(
    parsed: ParsedFile,
    symbol: str,
    fields: Sequence[str],
    line: int,
    raw: str,
    *,
    source: str,
    batch_id: str,
) -> None:
    try:
        candle, converted = parse_fields(symbol, fields, source=source, batch_id=batch_id)
    except RowRejectedError as error:
        parsed.rejected.append(RejectedRow(line, raw, f"{error.code}: {error}"))
        severity = Severity.ROW_REJECTED
        code = error.code
        message = f"ligne {line} rejetée : {error}"
        parsed.findings.append(Finding(severity, code, message, symbol, batch_id))
        return
    parsed.candles.append(candle)
    if converted:
        parsed.unit_normalized_rows += 1


def parse_csv(symbol: str, text: str, *, source: str, batch_id: str) -> ParsedFile:
    """Lit un CSV d'archive : en-tête facultatif, 12 champs par ligne."""
    parsed = ParsedFile()
    first_data_seen = False
    for fields in csv.reader(io.StringIO(text)):
        line = len(parsed.candles) + len(parsed.rejected) + int(parsed.header_present) + 1
        if not fields or all(not item.strip() for item in fields):
            continue
        if not first_data_seen:
            first_data_seen = True
            if not fields[0].strip().isdigit():
                parsed.header_present = True
                continue
        if len(fields) != EXPECTED_FIELDS:
            raise FileRejectedError(
                f"structure invalide : {len(fields)} champs à la ligne {line} "
                f"(attendu {EXPECTED_FIELDS})"
            )
        _consume_row(
            parsed, symbol, fields, line, ",".join(fields), source=source, batch_id=batch_id
        )
    if parsed.rows_total == 0:
        raise FileRejectedError("fichier vide : aucune ligne de données")
    if parsed.unit_normalized_rows:
        parsed.findings.append(
            Finding(
                Severity.INFO,
                "unite_temps_normalisee",
                f"{parsed.unit_normalized_rows} ligne(s) en microsecondes normalisée(s)",
                symbol,
                batch_id,
            )
        )
    return parsed


def parse_api_rows(
    symbol: str, rows: Sequence[Sequence[Any]], *, source: str, batch_id: str
) -> ParsedFile:
    """Lit une réponse de bougies de l'API (liste de listes de 12 éléments)."""
    parsed = ParsedFile()
    for index, row in enumerate(rows, start=1):
        if len(row) != EXPECTED_FIELDS:
            raise FileRejectedError(
                f"réponse invalide : {len(row)} éléments à la ligne {index} "
                f"(attendu {EXPECTED_FIELDS})"
            )
        fields = [str(item) for item in row]
        _consume_row(
            parsed, symbol, fields, index, ",".join(fields), source=source, batch_id=batch_id
        )
    if parsed.rows_total == 0:
        raise FileRejectedError("réponse vide : aucune bougie")
    return parsed

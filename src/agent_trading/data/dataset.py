"""Validation d'un jeu de données : version, rapport qualité et scellement (16.4 à 16.9).

Un jeu de données est VALIDÉ si tous les symboles tradés (BTC, ETH) passent les contrôles
bloquants. Un actif de généralisation qui échoue est déclaré inutilisable, sans invalider
le jeu. À la première validation, la frontière du jeu final (24 derniers mois) est figée.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from agent_trading.common.clock import Clock
from agent_trading.common.config import DataParams
from agent_trading.data.findings import Finding, Severity
from agent_trading.data.importer import STATUS_CONFLICT, STATUS_REJECTED
from agent_trading.data.quality import (
    ROLE_GENERALIZATION,
    ROLE_TRADING,
    STATUS_OK,
    SymbolQuality,
    assess_symbol,
)
from agent_trading.data.store import DatasetVersion, MarketStore


def subtract_months(day: date, months: int) -> date:
    """Recule d'un nombre de mois calendaires ; le jour est ramené à la fin du mois si besoin."""
    index = day.year * 12 + (day.month - 1) - months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True, slots=True)
class DatasetReport:
    """Rapport de validation d'une version de jeu de données."""

    version: str
    validated: bool
    created_at: datetime
    symbols: tuple[SymbolQuality, ...]
    holdout_start: date | None
    holdout_access_count: int


def _prior_findings(store: MarketStore, symbol: str) -> list[Finding]:
    return [
        Finding(Severity(row["severity"]), row["code"], row["message"], symbol, row["batch_id"])
        for row in store.findings(symbol)
    ]


def _batch_count(store: MarketStore, symbol: str, status: str) -> int:
    return sum(1 for batch in store.batches(symbol) if batch["status"] == status)


def validate_dataset(store: MarketStore, params: DataParams, clock: Clock) -> DatasetReport:
    """Évalue chaque symbole, calcule la version (empreinte), fige le scellement et enregistre."""
    now = clock.now()
    roles = [(s, ROLE_TRADING) for s in params.trading_symbols]
    roles += [(s, ROLE_GENERALIZATION) for s in params.generalization_symbols]
    qualities: list[SymbolQuality] = []
    for symbol, role in roles:
        trading = role == ROLE_TRADING
        quality, _ = assess_symbol(
            symbol,
            role,
            store.candles(symbol),
            max_gaps=params.max_gaps_trading if trading else params.max_gaps_generalization,
            variation_threshold=(
                params.variation_alert_trading if trading else params.variation_alert_generalization
            ),
            warmup_days=params.warmup_days,
            rejected_rows=store.rejected_row_count(symbol),
            file_rejections=_batch_count(store, symbol, STATUS_REJECTED),
            suspended=_batch_count(store, symbol, STATUS_CONFLICT) > 0,
            prior_findings=_prior_findings(store, symbol),
        )
        qualities.append(quality)

    validated = all(q.status == STATUS_OK for q in qualities if q.role == ROLE_TRADING)
    usable = [q.symbol for q in qualities if q.status == STATUS_OK]
    coverage = store.coverage(usable)
    version = store.fingerprint(coverage)

    holdout_start: date | None = None
    if validated:
        reference = next(q for q in qualities if q.symbol == params.trading_symbols[0])
        assert reference.last_date is not None  # noqa: S101 (validé implique des bougies)
        boundary = subtract_months(reference.last_date + timedelta(days=1), params.holdout_months)
        seal = store.create_seal_if_absent(
            datetime(boundary.year, boundary.month, boundary.day, tzinfo=UTC), now, version
        )
        holdout_start = seal.holdout_start.date()
    else:
        existing = store.get_seal()
        holdout_start = None if existing is None else existing.holdout_start.date()

    report = DatasetReport(
        version=version,
        validated=validated,
        created_at=now,
        symbols=tuple(qualities),
        holdout_start=holdout_start,
        holdout_access_count=store.holdout_access_count(),
    )
    store.save_dataset_version(
        DatasetVersion(
            version=version,
            created_at=now,
            symbols=tuple(usable),
            coverage=coverage,
            validated=validated,
            report=report_to_dict(report),
        )
    )
    return report


def _quality_to_dict(quality: SymbolQuality) -> dict[str, Any]:
    return {
        "symbol": quality.symbol,
        "role": quality.role,
        "first_date": None if quality.first_date is None else quality.first_date.isoformat(),
        "last_date": None if quality.last_date is None else quality.last_date.isoformat(),
        "expected_days": quality.expected_days,
        "received_days": quality.received_days,
        "gap_runs": [{"start": g.start.isoformat(), "length": g.length} for g in quality.gap_runs],
        "rejected_rows": quality.rejected_rows,
        "alerts": quality.alerts,
        "criticals": quality.criticals,
        "file_rejections": quality.file_rejections,
        "suspended": quality.suspended,
        "first_decision_date": (
            None if quality.first_decision_date is None else quality.first_decision_date.isoformat()
        ),
        "status": quality.status,
        "blocking_reasons": list(quality.blocking_reasons),
        "alert_details": list(quality.alert_details),
    }


def report_to_dict(report: DatasetReport) -> dict[str, Any]:
    """Forme sérialisable du rapport (stockée avec la version)."""
    return {
        "version": report.version,
        "validated": report.validated,
        "created_at": report.created_at.isoformat(),
        "holdout_start": None if report.holdout_start is None else report.holdout_start.isoformat(),
        "holdout_access_count": report.holdout_access_count,
        "symbols": [_quality_to_dict(q) for q in report.symbols],
    }


def render_report(data: dict[str, Any]) -> str:
    """Rapport qualité lisible, un bloc par symbole (spécification 16.9)."""
    lines = [
        "RAPPORT QUALITÉ DU JEU DE DONNÉES",
        f"Version (empreinte) : {data['version']}",
        f"Validée             : {'oui' if data['validated'] else 'NON'}",
        f"Créée le            : {data['created_at']}",
    ]
    if data["holdout_start"]:
        lines.append(
            f"Jeu final scellé dès : {data['holdout_start']} "
            f"(accès journalisés : {data['holdout_access_count']})"
        )
    else:
        lines.append("Jeu final           : pas encore scellé")
    for symbol in data["symbols"]:
        gaps = ", ".join(f"{g['start']} (+{g['length']} j)" for g in symbol["gap_runs"]) or "aucun"
        lines += [
            "",
            f"{symbol['symbol']}  [{symbol['role']}]  statut : {symbol['status']}",
            f"  première / dernière bougie : {symbol['first_date']} / {symbol['last_date']}",
            f"  jours attendus / reçus     : {symbol['expected_days']} / {symbol['received_days']}",
            f"  trous                      : {gaps}",
            f"  lignes rejetées            : {symbol['rejected_rows']}",
            f"  alertes / critiques        : {symbol['alerts']} / {symbol['criticals']}",
            f"  première décision possible : {symbol['first_decision_date']}",
        ]
        for reason in symbol["blocking_reasons"]:
            lines.append(f"  BLOQUANT : {reason}")
        for detail in symbol.get("alert_details", [])[:10]:
            lines.append(f"  alerte : {detail}")
    return "\n".join(lines)


__all__ = [
    "DatasetReport",
    "render_report",
    "report_to_dict",
    "subtract_months",
    "validate_dataset",
]

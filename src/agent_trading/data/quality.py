"""Contrôles qualité de série et évaluation d'un symbole (spécification 16.4 et 16.5).

Fonctions pures : elles reçoivent des bougies finalisées et rendent des constats.
Règle des trous : aucune interpolation, jamais. BTC et ETH : zéro trou toléré.
Autres actifs : jusqu'à 2 jours isolés (chaque trou fait un jour).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise

from agent_trading.common.types import ONE_DAY, Candle
from agent_trading.data.findings import Finding, Severity

ROLE_TRADING = "trading"
ROLE_GENERALIZATION = "generalization"
STATUS_OK = "ok"
STATUS_UNUSABLE = "inutilisable"
STATUS_INVALID = "invalide"


@dataclass(frozen=True, slots=True)
class GapRun:
    """Suite de jours manquants consécutifs."""

    start: date
    length: int


def find_gaps(open_times: Sequence[datetime]) -> list[GapRun]:
    """Trouve les jours manquants entre la première et la dernière bougie (triées)."""
    runs: list[GapRun] = []
    for previous, current in pairwise(open_times):
        missing = (current - previous) // ONE_DAY - 1
        if missing > 0:
            runs.append(GapRun(start=(previous + ONE_DAY).date(), length=missing))
    return runs


def gaps_acceptable(runs: Sequence[GapRun], max_gaps: int) -> bool:
    """Tolérance : au plus max_gaps trous, chacun d'un seul jour (« jours isolés »)."""
    return len(runs) <= max_gaps and all(run.length == 1 for run in runs)


def find_aberrations(candles: Sequence[Candle], threshold: Decimal) -> list[Finding]:
    """Alertes : variation de clôture à clôture strictement supérieure au seuil, volume nul."""
    findings: list[Finding] = []
    for candle in candles:
        if candle.volume == 0:
            day = candle.open_time.date()
            findings.append(
                Finding(Severity.ALERT, "volume_nul", f"volume nul le {day}", candle.symbol)
            )
    for previous, current in pairwise(candles):
        if current.open_time - previous.open_time != ONE_DAY:
            continue  # variation sur plusieurs jours : déjà signalée comme trou
        if abs(current.close - previous.close) > threshold * previous.close:
            change = (current.close / previous.close - 1) * 100
            findings.append(
                Finding(
                    Severity.ALERT,
                    "aberration_variation",
                    f"variation de {change:.1f} % le {current.open_time.date()} "
                    f"(seuil {threshold * 100:.0f} %)",
                    current.symbol,
                )
            )
    return findings


@dataclass(frozen=True, slots=True)
class SymbolQuality:
    """Rapport qualité d'un symbole (spécification 16.9)."""

    symbol: str
    role: str
    first_date: date | None
    last_date: date | None
    expected_days: int
    received_days: int
    gap_runs: tuple[GapRun, ...]
    rejected_rows: int
    alerts: int
    criticals: int
    file_rejections: int
    suspended: bool
    first_decision_date: date | None
    status: str
    blocking_reasons: tuple[str, ...]
    alert_details: tuple[str, ...]


def assess_symbol(  # noqa: PLR0913 (rapport complet : chaque entrée vient d'une source distincte)
    symbol: str,
    role: str,
    candles: Sequence[Candle],
    *,
    max_gaps: int,
    variation_threshold: Decimal,
    warmup_days: int,
    rejected_rows: int,
    file_rejections: int,
    suspended: bool,
    prior_findings: Sequence[Finding] = (),
) -> tuple[SymbolQuality, list[Finding]]:
    """Évalue un symbole : trous, aberrations, chauffe ; décide s'il est bloquant."""
    findings: list[Finding] = []
    ordered = sorted(candles, key=lambda candle: candle.open_time)
    runs: list[GapRun] = []
    first_date = last_date = None
    expected = received = len(ordered)
    if ordered:
        first_date, last_date = ordered[0].open_time.date(), ordered[-1].open_time.date()
        expected = (last_date - first_date).days + 1
        runs = find_gaps([candle.open_time for candle in ordered])
        for run in runs:
            findings.append(
                Finding(
                    Severity.CRITICAL if role == ROLE_TRADING else Severity.ALERT,
                    "trou",
                    f"{run.length} jour(s) manquant(s) à partir du {run.start}",
                    symbol,
                )
            )
        findings.extend(find_aberrations(ordered, variation_threshold))

    blocking: list[str] = []
    if suspended:
        blocking.append("import suspendu (doublon divergent)")
    if file_rejections:
        blocking.append(f"{file_rejections} fichier(s) rejeté(s)")
    if not gaps_acceptable(runs, max_gaps):
        blocking.append("trous au-delà de la tolérance")
    if received < warmup_days:
        blocking.append(f"historique insuffisant ({received} jours, chauffe de {warmup_days})")
        findings.append(Finding(Severity.CRITICAL, "historique_insuffisant", blocking[-1], symbol))

    first_decision = None
    if first_date is not None and received >= warmup_days:
        first_decision = first_date + timedelta(days=warmup_days - 1)
        findings.append(
            Finding(
                Severity.INFO,
                "chauffe",
                f"première décision possible le {first_decision}",
                symbol,
            )
        )

    all_findings = [*prior_findings, *findings]
    status = STATUS_OK
    if blocking:
        status = STATUS_INVALID if role == ROLE_TRADING else STATUS_UNUSABLE
    quality = SymbolQuality(
        symbol=symbol,
        role=role,
        first_date=first_date,
        last_date=last_date,
        expected_days=expected,
        received_days=received,
        gap_runs=tuple(runs),
        rejected_rows=rejected_rows,
        alerts=sum(f.severity is Severity.ALERT for f in all_findings),
        criticals=sum(f.severity is Severity.CRITICAL for f in all_findings),
        file_rejections=file_rejections,
        suspended=suspended,
        first_decision_date=first_decision,
        status=status,
        blocking_reasons=tuple(blocking),
        alert_details=tuple(
            f"{f.code} : {f.message}"
            for f in all_findings
            if f.severity in (Severity.ALERT, Severity.CRITICAL)
        ),
    )
    return quality, findings

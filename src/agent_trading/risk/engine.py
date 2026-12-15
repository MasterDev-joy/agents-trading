"""Risk engine : verdict sur une entrée, règles R1 à R11 (spécification 18.1 et 18.2).

Fonction pure : verdict = f(signal, état du risque, état du système, contexte). Aucun effet de
bord, entièrement rejouable. TOUTES les règles sont évaluées (diagnostic complet) ; la
première règle bloquante donne le motif. Les entrées sont soumises au veto ; les sorties et
protections ne sont JAMAIS bloquées : le risk engine ne peut pas empêcher de réduire le risque.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from agent_trading.common.config import RiskParams
from agent_trading.common.trading_rules import SymbolInfo
from agent_trading.common.types import Side
from agent_trading.risk.sizing import SizingResult, size_entry
from agent_trading.risk.states import RiskState, SystemMode, SystemState
from agent_trading.strategy.signals import Signal, SignalKind


class AutonomyMode(StrEnum):
    """Mode d'autonomie des entrées (grille d'autonomie progressive, section 9.6)."""

    APPROVAL = "approval"  # approbation humaine obligatoire
    VETO = "veto"  # annoncée, exécutée après la fenêtre sauf annulation
    AUTO = "auto"  # automatique


class Verdict(StrEnum):
    """Verdict du risk engine."""

    REFUSED = "refuse"
    HUMAN_APPROVAL_REQUIRED = "validation_humaine_requise"
    VETO_WINDOW = "fenetre_de_veto"
    APPROVED_AUTOMATIC = "approuve_automatique"


@dataclass(frozen=True, slots=True)
class RuleResult:
    """Résultat d'une règle avec la valeur mesurée et le seuil (journalisable)."""

    rule: str
    name: str
    passed: bool
    measured: str
    threshold: str


@dataclass(frozen=True, slots=True)
class OrderIntent:
    """Intention d'ordre produite par le dimensionnement (entité OrderIntent, section 5)."""

    symbol: str
    side: Side
    quantity: Decimal
    reference_price: Decimal
    stop_reference: Decimal
    stop_distance: Decimal
    stop_quantity: Decimal
    notional: Decimal
    risk_amount: Decimal
    signal_day: date


@dataclass(frozen=True, slots=True)
class RiskContext:
    """Tout ce que le risk engine doit savoir en dehors du signal et des états."""

    now: datetime
    equity: Decimal  # capital à la clôture : USDT + valeur des positions
    usdt_free: Decimal
    open_position_symbol: str | None
    pending_entry: bool
    symbol_info: SymbolInfo
    dataset_validated: bool
    candle_final: bool
    config_fingerprint: str
    validated_config_fingerprint: str
    execution_price: Decimal | None = None  # connu à l'approbation ou à l'exécution
    request_price: Decimal | None = None  # prix de marché à l'émission de la demande


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """Verdict, intention d'ordre éventuelle et détail de toutes les règles."""

    verdict: Verdict
    rules: tuple[RuleResult, ...]
    intent: OrderIntent | None = None

    @property
    def blocking(self) -> RuleResult | None:
        """Première règle bloquante dans l'ordre R1 à R11."""
        return next((rule for rule in self.rules if not rule.passed), None)


class RiskEngine:
    """Évalue les entrées selon les règles R1 à R11."""

    def __init__(
        self,
        params: RiskParams,
        *,
        fee_rate: Decimal,
        market_slippage: Decimal,
        autonomy: AutonomyMode = AutonomyMode.APPROVAL,
    ) -> None:
        self._params = params
        self._fee_rate = fee_rate
        self._slippage = market_slippage
        self._autonomy = autonomy

    def evaluate_entry(
        self, signal: Signal, risk: RiskState, system: SystemState, context: RiskContext
    ) -> RiskDecision:
        if signal.kind is not SignalKind.ENTRY or signal.stop_distance is None:
            raise ValueError("le risk engine n'évalue que des signaux d'entrée")
        params = self._params
        equity = context.equity
        peak = max(risk.peak, equity)
        floor = risk.initial_capital * params.cumulative_floor_fraction
        drawdown = Decimal(0) if peak <= 0 else 1 - equity / peak
        sizing = size_entry(
            equity=equity,
            reference_price=signal.features.close,
            stop_distance=signal.stop_distance,
            info=context.symbol_info,
            risk=params,
            fee_rate=self._fee_rate,
        )
        pending = "ordre en cours" if context.pending_entry else "aucune"
        rules = [
            RuleResult("R1", "mode du système", system.mode is SystemMode.ACTIVE,
                       system.mode.value, SystemMode.ACTIVE.value),
            RuleResult("R2", "plafond cumulatif", equity >= floor, str(equity), f">= {floor}"),
            RuleResult("R3", "disjoncteur", drawdown < params.circuit_breaker_drawdown,
                       f"{drawdown * 100:.2f} %", f"< {params.circuit_breaker_drawdown * 100} %"),
            self._pause_rule(risk, context),
            RuleResult("R5", "position unique",
                       context.open_position_symbol is None and not context.pending_entry,
                       context.open_position_symbol or pending,
                       "aucune position ni ordre d'entrée"),
            self._data_rule(signal, context),
            RuleResult("R7", "dimensionnement et stop plaçable", sizing.ok, sizing.reason,
                       "taille valide, stop plaçable"),
            self._drift_rule(signal, context),
            self._balance_rule(sizing, context),
            RuleResult("R10", "configuration inchangée",
                       context.config_fingerprint == context.validated_config_fingerprint,
                       context.config_fingerprint[:12], context.validated_config_fingerprint[:12]),
            RuleResult("R11", "mode d'autonomie", True, self._autonomy.value, "approval/veto/auto"),
        ]  # fmt: skip
        if any(not rule.passed for rule in rules):
            return RiskDecision(Verdict.REFUSED, tuple(rules))
        intent = OrderIntent(
            symbol=signal.symbol,
            side=Side.BUY,
            quantity=sizing.quantity,
            reference_price=signal.features.close,
            stop_reference=sizing.stop_reference,
            stop_distance=signal.stop_distance,
            stop_quantity=sizing.stop_quantity,
            notional=sizing.notional,
            risk_amount=sizing.risk_amount,
            signal_day=signal.day,
        )
        return RiskDecision(self._verdict_for_autonomy(), tuple(rules), intent)

    def _verdict_for_autonomy(self) -> Verdict:
        return {
            AutonomyMode.APPROVAL: Verdict.HUMAN_APPROVAL_REQUIRED,
            AutonomyMode.VETO: Verdict.VETO_WINDOW,
            AutonomyMode.AUTO: Verdict.APPROVED_AUTOMATIC,
        }[self._autonomy]

    @staticmethod
    def _pause_rule(risk: RiskState, context: RiskContext) -> RuleResult:
        active = risk.pause_until is not None and context.now < risk.pause_until
        measured = f"pause jusqu'au {risk.pause_until}" if active else "aucune pause"
        return RuleResult("R4", "pause après pertes", not active, measured, "pas de pause active")

    @staticmethod
    def _data_rule(signal: Signal, context: RiskContext) -> RuleResult:
        missing = signal.features.missing_for_entry()
        problems = []
        if not context.dataset_validated:
            problems.append("jeu de données non validé")
        if not context.candle_final:
            problems.append("bougie non finalisée")
        if missing:
            problems.append(f"fenêtre incomplète ({', '.join(missing)})")
        return RuleResult(
            "R6", "qualité des données", not problems, "; ".join(problems) or "données valides",
            "jeu validé, fenêtres complètes, bougie finalisée",
        )  # fmt: skip

    def _drift_rule(self, signal: Signal, context: RiskContext) -> RuleResult:
        price = context.execution_price
        if price is None:
            return RuleResult("R8", "dérive de prix", True, "non évaluée (prix inconnu)", "-")
        problems = []
        if signal.chase_limit is not None and price > signal.chase_limit:
            problems.append(f"anti-poursuite : {price} > {signal.chase_limit}")
        if context.request_price is not None and context.request_price > 0:
            drift = abs(price - context.request_price) / context.request_price
            if drift > self._params.approval_drift_tolerance:
                problems.append(f"dérive de {drift * 100:.2f} % depuis la demande")
        threshold = f"<= {signal.chase_limit} et <= {self._params.approval_drift_tolerance * 100} %"
        return RuleResult(
            "R8", "dérive de prix", not problems, "; ".join(problems) or str(price), threshold
        )

    def _balance_rule(self, sizing: SizingResult, context: RiskContext) -> RuleResult:
        if not sizing.ok:
            return RuleResult(
                "R9", "solde suffisant", True, "non évaluée (taille indisponible)", "-"
            )
        required = sizing.notional * (1 + self._slippage)
        return RuleResult("R9", "solde suffisant", context.usdt_free >= required,
                          str(context.usdt_free), f">= {required}")  # fmt: skip


def check_protective_order(quantity: Decimal, held_quantity: Decimal) -> RiskDecision:
    """Sorties et protections : toujours approuvées tant qu'elles ne dépassent pas la position.

    Indépendantes du mode du système, du disjoncteur, de la pause et du plafond cumulatif.
    """
    ok = 0 < quantity <= held_quantity
    rule = RuleResult(
        "P1", "protection : quantité détenue", ok, str(quantity), f"0 < quantité <= {held_quantity}"
    )
    verdict = Verdict.APPROVED_AUTOMATIC if ok else Verdict.REFUSED
    return RiskDecision(verdict, (rule,))

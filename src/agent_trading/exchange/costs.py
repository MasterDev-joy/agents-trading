"""Coûts d'exécution simulés (spécification 18.3, 18.8 et 19.7)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from agent_trading.common.config import CostParams


@dataclass(frozen=True, slots=True)
class ExecutionCosts:
    """Frais et glissements : base ou scénario de stress (valeurs multipliées)."""

    fee_rate: Decimal
    market_slippage: Decimal
    stop_slippage: Decimal

    @classmethod
    def from_params(cls, params: CostParams, *, stress: bool = False) -> ExecutionCosts:
        factor = params.stress_multiplier if stress else Decimal(1)
        return cls(
            fee_rate=params.fee_rate * factor,
            market_slippage=params.market_slippage * factor,
            stop_slippage=params.stop_slippage * factor,
        )

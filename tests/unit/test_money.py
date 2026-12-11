"""Décimal exact et frontière des indicateurs (spécification 20.4 et 17.7)."""

import math
from decimal import Decimal

import pytest

from agent_trading.common.money import (
    indicator_to_decimal,
    quantize_down,
    to_decimal,
    to_float,
)


def test_to_decimal_accepts_exact_inputs() -> None:
    assert to_decimal("0.03") == Decimal("0.03")
    assert to_decimal(5) == Decimal(5)
    assert to_decimal(Decimal("1.5")) == Decimal("1.5")


@pytest.mark.parametrize("bad", [0.1, True, False])
def test_to_decimal_rejects_floats_and_bools(bad: object) -> None:
    with pytest.raises(TypeError):
        to_decimal(bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", ["abc", "", "NaN", "Infinity", "-Infinity"])
def test_to_decimal_rejects_invalid_text(bad: str) -> None:
    with pytest.raises(ValueError):
        to_decimal(bad)


def test_quantize_down_rounds_to_step_without_rounding_up() -> None:
    assert quantize_down(Decimal("0.0060999"), Decimal("0.0001")) == Decimal("0.0060")
    assert quantize_down(Decimal("0.0001"), Decimal("0.0001")) == Decimal("0.0001")
    assert quantize_down(Decimal("0.00009999"), Decimal("0.0001")) == Decimal("0")


def test_quantize_down_validates_inputs() -> None:
    with pytest.raises(ValueError, match="pas"):
        quantize_down(Decimal("1"), Decimal("0"))
    with pytest.raises(ValueError, match="positive"):
        quantize_down(Decimal("-1"), Decimal("0.1"))


def test_indicator_to_decimal_is_rounded_to_eight_places() -> None:
    assert indicator_to_decimal(0.1 + 0.2) == Decimal("0.30000000")
    assert indicator_to_decimal(1 / 3) == Decimal("0.33333333")
    assert indicator_to_decimal(2000.0) == Decimal("2000.00000000")


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_indicator_to_decimal_rejects_non_finite(bad: float) -> None:
    with pytest.raises(ValueError, match="non fini"):
        indicator_to_decimal(bad)


def test_to_float_is_explicit() -> None:
    assert to_float(Decimal("1.5")) == 1.5

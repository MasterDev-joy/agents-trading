"""Garde d'environnement : aucun défaut, confirmation explicite du réel (spécification 20.5)."""

import pytest

from agent_trading.common.environment import (
    CONFIRM_LIVE_VALUE,
    CONFIRM_LIVE_VAR,
    ENV_VAR,
    Environment,
    resolve_environment,
)
from agent_trading.common.errors import EnvironmentGuardError


def test_missing_environment_is_refused() -> None:
    with pytest.raises(EnvironmentGuardError, match="non déclaré"):
        resolve_environment({})
    with pytest.raises(EnvironmentGuardError, match="non déclaré"):
        resolve_environment({ENV_VAR: "   "})


def test_unknown_environment_is_refused() -> None:
    with pytest.raises(EnvironmentGuardError, match="inconnu"):
        resolve_environment({ENV_VAR: "PRODUCTION"})


@pytest.mark.parametrize("name", ["BACKTEST", "TESTNET", "PAPER"])
def test_safe_environments_need_no_confirmation(name: str) -> None:
    assert resolve_environment({ENV_VAR: name}) is Environment(name)


def test_value_is_case_insensitive() -> None:
    assert resolve_environment({ENV_VAR: "paper"}) is Environment.PAPER


def test_live_requires_explicit_confirmation() -> None:
    with pytest.raises(EnvironmentGuardError, match="LIVE"):
        resolve_environment({ENV_VAR: "LIVE"})
    with pytest.raises(EnvironmentGuardError, match="LIVE"):
        resolve_environment({ENV_VAR: "LIVE", CONFIRM_LIVE_VAR: "yes"})
    live = resolve_environment({ENV_VAR: "LIVE", CONFIRM_LIVE_VAR: CONFIRM_LIVE_VALUE})
    assert live is Environment.LIVE


def test_labels() -> None:
    assert Environment.BACKTEST.label == "[BACKTEST]"
    assert Environment.TESTNET.label == "[TESTNET]"
    assert Environment.PAPER.label == "[PAPER]"
    assert Environment.LIVE.label == "[RÉEL]"

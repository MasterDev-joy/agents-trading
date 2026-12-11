"""Hiérarchie d'erreurs (spécification 7.4)."""

from agent_trading.common import errors


def test_hierarchy() -> None:
    assert issubclass(errors.ConfigError, errors.FatalError)
    assert issubclass(errors.EnvironmentGuardError, errors.FatalError)
    for kind in (
        errors.TransientError,
        errors.BusinessError,
        errors.AmbiguousError,
        errors.FatalError,
    ):
        assert issubclass(kind, errors.AgentTradingError)


def test_classes_are_distinct() -> None:
    assert not issubclass(errors.TransientError, errors.FatalError)
    assert not issubclass(errors.BusinessError, errors.AmbiguousError)

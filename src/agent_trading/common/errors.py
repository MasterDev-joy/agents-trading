"""Hiérarchie d'erreurs du projet (spécification 7.4 et 20.4)."""

from __future__ import annotations


class AgentTradingError(Exception):
    """Erreur de base de toutes les erreurs du projet."""


class TransientError(AgentTradingError):
    """Erreur passagère (délai réseau, limite de débit) : nouvelle tentative espacée."""


class BusinessError(AgentTradingError):
    """Rejet métier (filtre, solde) : journaliser, sauter le trade, ne jamais forcer."""


class AmbiguousError(AgentTradingError):
    """Résultat incertain (réponse perdue après envoi) : réconcilier avant toute action."""


class FatalError(AgentTradingError):
    """Erreur fatale : arrêt du système et alerte critique."""


class ConfigError(FatalError):
    """Configuration absente, invalide ou dangereuse."""


class EnvironmentGuardError(FatalError):
    """Environnement d'exécution non déclaré ou non confirmé."""

"""Erreurs typées d'exchange, comme sur Binance (spécification 18.7 et 7.4).

Rejets métier (BusinessError) : on journalise, on saute le trade, on ne force jamais.
Erreurs passagères (TransientError) : nouvelle tentative espacée.
Erreur ambiguë (AmbiguousError) : réponse perdue après envoi, réconcilier avant d'agir.
"""

from __future__ import annotations

from agent_trading.common.errors import AmbiguousError, BusinessError, TransientError


class FilterError(BusinessError):
    """Filtre de la paire violé (pas de quantité, de prix, valeur minimale...)."""

    def __init__(self, filter_name: str, message: str) -> None:
        super().__init__(f"{filter_name} : {message}")
        self.filter_name = filter_name


class InsufficientBalanceError(BusinessError):
    """Solde libre insuffisant."""


class StopWouldTriggerError(BusinessError):
    """Stop qui se déclencherait immédiatement : refusé par l'exchange (17.3)."""


class DuplicateClientOrderIdError(BusinessError):
    """Identifiant d'ordre client déjà utilisé (idempotence)."""


class OrderNotFoundError(BusinessError):
    """Ordre inconnu."""


class OrderNotCancelableError(BusinessError):
    """Ordre déjà exécuté, annulé ou expiré."""


class UnsupportedOrderTypeError(BusinessError):
    """Type d'ordre non autorisé sur cette paire."""


class NoReferencePriceError(BusinessError):
    """Aucun prix de référence connu pour la paire."""


class RateLimitError(TransientError):
    """Limite de débit atteinte."""


class MaintenanceError(TransientError):
    """Exchange en maintenance."""


class RequestTimeoutError(TransientError):
    """Délai dépassé AVANT exécution : l'ordre n'est pas parti."""


class ResponseLostError(AmbiguousError):
    """Délai dépassé APRÈS envoi : ordre peut-être exécuté. Réconcilier par identifiant client."""

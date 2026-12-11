"""Masquage des secrets dans les logs (spécification 20.5 et 20.6).

Toute valeur enregistrée est remplacée par « *** » dans les textes journalisés.
Les clés de dictionnaire qui ressemblent à des secrets (token, secret, mot de passe,
clé d'API, signature) voient leur valeur masquée quel que soit son contenu.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping
from typing import Any

MASK = "***"
MIN_SECRET_LENGTH = 8

_SENSITIVE_KEY = re.compile(r"(secret|token|passw|api[_-]?key|signature|authorization)", re.I)
_lock = threading.Lock()
_registered: set[str] = set()


def register_secret_value(value: str) -> None:
    """Enregistre une valeur à masquer dans tous les textes journalisés."""
    if len(value) < MIN_SECRET_LENGTH:
        raise ValueError(f"secret trop court (minimum {MIN_SECRET_LENGTH} caractères)")
    with _lock:
        _registered.add(value)


def clear_registered_secrets() -> None:
    """Vide le registre (réservé aux tests)."""
    with _lock:
        _registered.clear()


def redact_text(text: str) -> str:
    """Remplace toute valeur secrète enregistrée par le masque."""
    with _lock:
        values = sorted(_registered, key=len, reverse=True)
    for value in values:
        text = text.replace(value, MASK)
    return text


def redact_value(value: Any) -> Any:
    """Masque récursivement les textes, les listes et les dictionnaires."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return redact_mapping(value)
    if isinstance(value, list | tuple):
        return [redact_value(item) for item in value]
    return value


def redact_mapping(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Copie le dictionnaire en masquant les clés sensibles et les valeurs secrètes."""
    result: dict[str, Any] = {}
    for key, value in mapping.items():
        result[key] = MASK if _SENSITIVE_KEY.search(str(key)) else redact_value(value)
    return result

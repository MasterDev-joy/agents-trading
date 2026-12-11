"""Secrets : jamais dans le dépôt, jamais dans les logs (spécification 20.5).

Un Secret n'affiche jamais sa valeur (repr et str masqués) et s'enregistre
automatiquement dans le masquage des logs dès sa création.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

from agent_trading.common.errors import ConfigError
from agent_trading.common.redaction import MASK, register_secret_value

_KEY_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*$")


class Secret:
    """Valeur sensible : ne s'affiche jamais, se lit seulement par reveal()."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        register_secret_value(value)
        self._value = value

    def reveal(self) -> str:
        """Retourne la valeur en clair. À utiliser uniquement au moment de l'appel réseau."""
        return self._value

    def __repr__(self) -> str:
        return f"Secret({MASK})"

    __str__ = __repr__


def secret_from_environment(name: str, environ: Mapping[str, str] | None = None) -> Secret:
    """Lit un secret depuis les variables d'environnement."""
    source = os.environ if environ is None else environ
    value = source.get(name, "")
    if not value:
        raise ConfigError(f"secret absent : variable {name} non définie")
    return Secret(value)


def load_secrets_file(path: Path, *, repo_root: Path | None = None) -> dict[str, Secret]:
    """Charge un fichier CLE=VALEUR situé HORS du dépôt.

    Refuse un fichier à l'intérieur du dépôt et, sous Linux ou macOS, un fichier lisible
    par d'autres utilisateurs. Sous Windows, restreindre l'accès au fichier à votre
    compte dans ses propriétés de sécurité (voir le README).
    """
    resolved = path.resolve()
    if repo_root is not None and resolved.is_relative_to(repo_root.resolve()):
        raise ConfigError("le fichier de secrets ne doit pas se trouver dans le dépôt")
    if not resolved.is_file():
        raise ConfigError(f"fichier de secrets introuvable : {resolved}")
    if os.name == "posix" and resolved.stat().st_mode & 0o077:
        raise ConfigError("permissions trop larges sur le fichier de secrets (chmod 600)")

    secrets: dict[str, Secret] = {}
    for number, raw in enumerate(resolved.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("\"'")
        if not separator or not _KEY_PATTERN.match(key):
            raise ConfigError(f"ligne {number} invalide dans le fichier de secrets")
        if not value:
            raise ConfigError(f"valeur vide pour {key} dans le fichier de secrets")
        if key in secrets:
            raise ConfigError(f"clé en double dans le fichier de secrets : {key}")
        secrets[key] = Secret(value)
    return secrets

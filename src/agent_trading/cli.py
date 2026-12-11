"""Points d'entrée en ligne de commande, minces et sans logique métier (spécification 20.4)."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TextIO

from agent_trading import __version__
from agent_trading.common.config import load_config
from agent_trading.common.environment import resolve_environment
from agent_trading.common.errors import AgentTradingError

DEFAULT_CONFIG = Path("config") / "strategy.toml"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-trading", description="Système de trading agent-trading"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version", help="affiche la version")
    fingerprint = commands.add_parser(
        "config-fingerprint", help="valide la configuration et affiche son empreinte"
    )
    fingerprint.add_argument("path", nargs="?", type=Path, default=DEFAULT_CONFIG)
    commands.add_parser("show-env", help="affiche l'environnement déclaré (garde du réel incluse)")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Exécute une commande ; retourne 0 en cas de succès, 2 en cas d'erreur du projet."""
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    source_environ = os.environ if environ is None else environ
    args = build_parser().parse_args(argv)
    try:
        if args.command == "version":
            print(__version__, file=out)
        elif args.command == "config-fingerprint":
            snapshot = load_config(args.path)
            print(f"configuration valide : {snapshot.source}", file=out)
            print(f"empreinte : {snapshot.fingerprint}", file=out)
        elif args.command == "show-env":
            environment = resolve_environment(source_environ)
            print(f"environnement : {environment.label}", file=out)
    except AgentTradingError as error:
        print(f"erreur : {error}", file=err)
        return 2
    return 0

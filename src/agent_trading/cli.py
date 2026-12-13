"""Points d'entrée en ligne de commande, minces et sans logique métier (spécification 20.4)."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import TextIO

from agent_trading import __version__
from agent_trading.common.clock import Clock, SystemClock
from agent_trading.common.config import load_config
from agent_trading.common.environment import resolve_environment
from agent_trading.common.errors import AgentTradingError
from agent_trading.data import commands as data_commands
from agent_trading.data.sources import Downloader, RequestsDownloader
from agent_trading.data.store import MarketStore
from agent_trading.exchange_info_cli import DEFAULT_DIR as DEFAULT_INFO_DIR
from agent_trading.exchange_info_cli import run_exchange_info
from agent_trading.signals_cli import run_signals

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

    data = commands.add_parser("data", help="module de données (jalon J1)")
    data.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    data.add_argument("--db", type=Path, default=data_commands.DEFAULT_DB)
    data.add_argument("--raw", type=Path, default=data_commands.DEFAULT_RAW)
    actions = data.add_subparsers(dest="data_command", required=True)
    importing = actions.add_parser("import", help="importe archives puis API (réseau)")
    importing.add_argument("--symbols", nargs="+")
    importing.add_argument("--since", help="premier mois AAAA-MM (défaut : 2017-08)")
    importing.add_argument("--offline", action="store_true", help="reconstruit depuis data/raw")
    actions.add_parser("validate", help="valide le jeu de données et affiche le rapport")
    actions.add_parser("report", help="affiche le dernier rapport qualité")
    findings = actions.add_parser("findings", help="liste les constats enregistrés à l'import")
    findings.add_argument("--symbol")
    findings.add_argument("--all", action="store_true", help="inclut les informations")
    show = actions.add_parser("show", help="affiche la bougie d'un jour (jeu final refusé)")
    show.add_argument("symbol")
    show.add_argument("day", type=date.fromisoformat)

    info = commands.add_parser("exchange-info", help="filtres réels des paires (réseau, sans clé)")
    info.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    info.add_argument("--out", type=Path, default=DEFAULT_INFO_DIR)

    signals = commands.add_parser("signals", help="indicateurs et signal d'un jour (J2)")
    signals.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    signals.add_argument("--db", type=Path, default=data_commands.DEFAULT_DB)
    signals.add_argument("--day", type=date.fromisoformat, required=True)
    return parser


def _run_signals(args: argparse.Namespace, out: TextIO, *, clock: Clock) -> int:
    config = load_config(args.config)
    store = MarketStore(args.db)
    try:
        run_signals(config, store, args.day, clock, out)
    finally:
        store.close()
    return 0


def _run_data(
    args: argparse.Namespace, out: TextIO, *, downloader: Downloader | None, clock: Clock
) -> int:
    config = load_config(args.config)
    store = MarketStore(args.db)
    try:
        if args.data_command == "import":
            online = None if args.offline else (downloader or RequestsDownloader())
            data_commands.run_import(
                config,
                store,
                args.raw,
                clock,
                out,
                downloader=online,
                symbols=args.symbols,
                since=data_commands.parse_since(args.since),
            )
        elif args.data_command == "validate":
            return 0 if data_commands.run_validate(config, store, clock, out) else 1
        elif args.data_command == "report":
            return 0 if data_commands.run_report(store, out) else 1
        elif args.data_command == "show":
            data_commands.run_show(store, args.symbol, args.day, clock, out)
        elif args.data_command == "findings":
            data_commands.run_findings(store, args.symbol, args.all, out)
    finally:
        store.close()
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    downloader: Downloader | None = None,
    clock: Clock | None = None,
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
        elif args.command == "exchange-info":
            run_exchange_info(args.symbols, downloader or RequestsDownloader(), args.out, out)
        elif args.command == "signals":
            return _run_signals(args, out, clock=clock or SystemClock())
        elif args.command == "data":
            return _run_data(args, out, downloader=downloader, clock=clock or SystemClock())
    except (AgentTradingError, ValueError) as error:
        print(f"erreur : {error}", file=err)
        return 2
    return 0

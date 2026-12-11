"""Garde-fous communs à tous les tests (spécification 20.7).

- Aucun test ne touche le réseau, sauf marqueur explicite « network ».
- Aucun test ne lit l'heure réelle : la logique reçoit une horloge (voir test_layers.py).
"""

from __future__ import annotations

import socket

import pytest


@pytest.fixture(autouse=True)
def _no_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("network"):
        return

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("accès réseau interdit dans les tests sans le marqueur « network »")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)

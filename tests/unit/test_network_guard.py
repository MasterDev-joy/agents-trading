"""Le garde-fou réseau fonctionne (spécification 20.7)."""

import socket

import pytest


def test_network_is_blocked_by_default() -> None:
    with socket.socket() as sock, pytest.raises(RuntimeError, match="réseau interdit"):
        sock.connect(("127.0.0.1", 9))

"""Accès aux données publiques Binance, lancé à la main : pytest -m network."""

import pytest
import requests

PUBLIC_TIME_URL = "https://data-api.binance.vision/api/v3/time"


@pytest.mark.network
def test_public_server_time_is_reachable() -> None:
    response = requests.get(PUBLIC_TIME_URL, timeout=10)
    assert response.status_code == 200
    assert "serverTime" in response.json()

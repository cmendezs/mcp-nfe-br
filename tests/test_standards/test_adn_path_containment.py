"""The NFS-e access key must not redirect the request to another endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from mcp_einvoicing_core.exceptions import UnsafePathError

from mcp_nfe_br.standards import adn_client
from mcp_nfe_br.standards.adn_client import ADNClient

KEY = "NFS" + "1" * 50


@pytest.fixture()
def http(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock(get=AsyncMock(), post=AsyncMock())
    monkeypatch.setattr(ADNClient, "_get_client", AsyncMock(return_value=mock))
    monkeypatch.setattr(adn_client, "_parse_adn_xml_response", lambda _c: {})
    return mock


def _client() -> ADNClient:
    client = ADNClient.__new__(ADNClient)
    client._base_url = "https://adn.example"
    return client


@pytest.mark.parametrize(
    "bad", ["../../admin", KEY + "/../x", KEY + "?x", KEY + "#", KEY + "\n", ""]
)
async def test_unsafe_key_sends_nothing(bad: str, http: MagicMock) -> None:
    with pytest.raises(UnsafePathError, match="chNFSe"):
        await _client().consult_nfse(bad)
    with pytest.raises(UnsafePathError, match="chNFSe"):
        await _client().cancel_nfse(bad, "motivo")
    http.get.assert_not_awaited()
    http.post.assert_not_awaited()


async def test_valid_key_is_sent(http: MagicMock) -> None:
    await _client().consult_nfse(KEY)
    http.get.assert_awaited_once_with(f"https://adn.example/api/v1/nfse/{KEY}")

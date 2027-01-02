"""NFS-e transmission is not provided (no verified API)."""

import importlib.util
import sys
from pathlib import Path

import pytest

from mcp_nfe_br import server
from mcp_nfe_br.tools import nfse


async def test_network_tools_are_not_registered() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from gen_tool_reference import _find_fastmcp

    names = {tool.name for tool in await _find_fastmcp(server).list_tools()}

    assert "br__generate_nfse" in names
    assert not {n for n in names if "nfse" in n} - {
        "br__generate_nfse",
        "br__validate_nfse_xml",
        "br__sign_nfse",
    }


@pytest.mark.parametrize("module", ["adn_client", "govbr_auth"])
def test_network_modules_are_removed(module: str) -> None:
    assert importlib.util.find_spec(f"mcp_nfe_br.standards.{module}") is None
    assert not hasattr(nfse, "br__submit_nfse")

"""A confirmation token only executes the tool call it was issued for."""

from __future__ import annotations

import base64
import inspect
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from mcp_einvoicing_core.confirmation import ConfirmationGate, ConfirmationStore

from mcp_nfe_br.tools.cte import br__cancel_cte, br__correct_cte, br__submit_cte
from mcp_nfe_br.tools.nfse import br__cancel_nfse, br__submit_nfse
from mcp_nfe_br.tools.sefaz import br__distribute_dfe, br__submit_nfe

_XML = '<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><infNFe Id="NFe1"/></NFe>'
_OTHER_XML = '<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><infNFe Id="NFe2"/></NFe>'
_OTHER_XML_B64 = base64.b64encode(_OTHER_XML.encode()).decode()
_CH = "35260711222333000181570010000000011212199180"
_OTHER_CH = "35260711222333000181570010000000021212199180"
_CORRECTION = {"grupo_alterado": "ide", "campo_alterado": "xObs", "valor_alterado": "A"}

_CERT = {"cert_path": "/certs/a.p12", "cert_password": "test-password-a"}
_CERT_CHANGES = [{"cert_path": "/certs/b.p12"}, {"cert_password": "test-password-b"}]
_ENDPOINT = {"endpoint_override": "https://a.example.test/ws"}
_ENVIRONMENT_CHANGES = [{"tp_amb": "1"}, {"endpoint_override": "https://b.example.test/ws"}]
_XML_CHANGES = [{"xml_content": _OTHER_XML}, {"xml_content": None, "xml_base64": _OTHER_XML_B64}]
_OAUTH = {"client_id": "client-a", "client_secret": "test-secret-a", "scope": "openid"}
_OAUTH_CHANGES = [{"client_id": "client-b"}, {"client_secret": "test-secret-b"}, {"scope": "x"}]
_EVENT = {
    "ch_cte": _CH,
    "c_orgao": "43",
    "cnpj": "11222333000181",
    "dh_evento": "2026-07-01T12:00:00-03:00",
    "tp_amb": "2",
    **_CERT,
    **_ENDPOINT,
}
_EVENT_CHANGES = [
    {"ch_cte": _OTHER_CH},
    {"c_orgao": "35"},
    {"cnpj": "99999999999999"},
    {"dh_evento": "2026-07-02T12:00:00-03:00"},
    *_CERT_CHANGES,
    *_ENVIRONMENT_CHANGES,
]

# tool -> (confirmed arguments, alterations that must each require a new confirmation)
_CASES: dict[Callable[..., Any], tuple[dict[str, Any], list[dict[str, Any]]]] = {
    br__submit_nfe: (
        {
            "c_uf": "43",
            "id_lote": "1",
            "xml_content": _XML,
            "xml_base64": None,
            "tp_amb": "2",
            **_CERT,
            **_ENDPOINT,
        },
        [
            {"c_uf": "35"},
            {"id_lote": "2"},
            *_XML_CHANGES,
            *_CERT_CHANGES,
            *_ENVIRONMENT_CHANGES,
        ],
    ),
    br__distribute_dfe: (
        {
            "c_uf_autor": "35",
            "document_id": "99999999999999",
            "document_id_type": "CNPJ",
            "tp_amb": "2",
            "ult_nsu": "000000000000001",
            "nsu": None,
            "ch_nfe": None,
            **_CERT,
            **_ENDPOINT,
        },
        [
            {"c_uf_autor": "43"},
            {"document_id": "11111111111111"},
            {"document_id_type": "CPF"},
            {"ult_nsu": "000000000000002"},
            {"ult_nsu": None, "nsu": "000000000000001"},
            {"ult_nsu": None, "ch_nfe": _CH},
            *_CERT_CHANGES,
            *_ENVIRONMENT_CHANGES,
        ],
    ),
    br__submit_cte: (
        {
            "c_uf": "43",
            "xml_content": _XML,
            "xml_base64": None,
            "tp_amb": "2",
            **_CERT,
            **_ENDPOINT,
        },
        [{"c_uf": "35"}, *_XML_CHANGES, *_CERT_CHANGES, *_ENVIRONMENT_CHANGES],
    ),
    br__cancel_cte: (
        {**_EVENT, "n_prot": "143260000000001", "x_just": "Erro de emissao do documento"},
        [*_EVENT_CHANGES, {"n_prot": "143260000000002"}, {"x_just": "Outra justificativa"}],
    ),
    br__correct_cte: (
        {**_EVENT, "correcoes": [_CORRECTION]},
        [*_EVENT_CHANGES, {"correcoes": [{**_CORRECTION, "valor_alterado": "B"}]}],
    ),
    br__submit_nfse: (
        {"xml_content": _XML, "xml_base64": None, "tp_amb": "2", **_OAUTH, **_ENDPOINT},
        [*_XML_CHANGES, *_OAUTH_CHANGES, *_ENVIRONMENT_CHANGES],
    ),
    br__cancel_nfse: (
        {"ch_nfse": "NFS" + "1" * 50, "motivo": "Erro", "tp_amb": "2", **_OAUTH, **_ENDPOINT},
        [
            {"ch_nfse": "NFS" + "2" * 50},
            {"motivo": "Outro"},
            *_OAUTH_CHANGES,
            *_ENVIRONMENT_CHANGES,
        ],
    ),
}

_BACKEND_METHODS = ("autorizar_nfe", "distribuir_dfe", "autorizar_cte", "enviar_evento")
_ADN_METHODS = ("submit_dps", "cancel_nfse")


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Fresh gate, and every outbound client replaced by one shared mock."""
    monkeypatch.setattr("mcp_einvoicing_core.confirmation._HITL_DISABLED", False)
    monkeypatch.setattr(ConfirmationGate, "_default", ConfirmationGate(ConfirmationStore()))
    client = MagicMock()
    for method in (*_BACKEND_METHODS, *_ADN_METHODS):
        setattr(client, method, AsyncMock(return_value={"ok": True}))
    for target in ("sefaz.SefazClient", "cte.SefazCTeClient", "nfse.ADNClient"):
        monkeypatch.setattr(f"mcp_nfe_br.tools.{target}", MagicMock(return_value=client))
    for target in (
        "cte.build_cte_event_signer",
        "cte.build_cancelamento_event_xml",
        "cte.build_correcao_event_xml",
        "nfse.build_govbr_oauth",
    ):
        monkeypatch.setattr(f"mcp_nfe_br.tools.{target}", MagicMock())
    return client


def _awaited(backend: MagicMock) -> int:
    return sum(getattr(backend, m).await_count for m in (*_BACKEND_METHODS, *_ADN_METHODS))


@pytest.mark.parametrize("tool", list(_CASES), ids=lambda t: t.__name__)
async def test_token_rejected_when_any_argument_changes(tool, backend: MagicMock) -> None:
    args, changes = _CASES[tool]
    # A new tool argument must be altered here, and added to the handler's payload.
    altered_names = {name for change in changes for name in change}
    assert altered_names == set(inspect.signature(tool).parameters) - {"confirmation_token"}

    token = (await tool(**args))["token"]

    for change in changes:
        response = await tool(**{**args, **change}, confirmation_token=token)
        assert response.get("status") == "awaiting_confirmation", change
        assert response["token"] != token, change
    assert _awaited(backend) == 0

    assert await tool(**args, confirmation_token=token) == {"ok": True}
    assert _awaited(backend) == 1


@pytest.mark.parametrize(
    ("issuer", "other"),
    [
        (br__submit_nfe, br__submit_cte),
        (br__submit_cte, br__submit_nfse),
        (br__cancel_nfse, br__cancel_cte),
    ],
    ids=lambda t: t.__name__,
)
async def test_token_rejected_for_another_tool(issuer, other, backend: MagicMock) -> None:
    token = (await issuer(**_CASES[issuer][0]))["token"]

    response = await other(**_CASES[other][0], confirmation_token=token)

    assert response["status"] == "awaiting_confirmation"
    assert _awaited(backend) == 0

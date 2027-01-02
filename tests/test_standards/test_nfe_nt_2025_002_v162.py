"""NT 2025.002 v1.62 / PL_010i_v1.03 fields and rules, and NT 2026.007 v1.12 N01-10."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mcp_nfe_br.models.invoice import (
    BRGrupoCBS,
    BRGrupoIBSCBS,
    BRGrupoIBSCBSTot,
    BRGrupoIBSMun,
    BRGrupoIBSUF,
    BRGrupoRedBC,
    BRIdentProd,
    BRInvoice,
    TipoAmbiente,
    TipoOperacao,
)
from mcp_nfe_br.standards.nfe_generator import NFeGenerator
from mcp_nfe_br.validators.nfe_xsd import NFeXSDValidator
from tests.conftest import make_emitente, make_line, make_nfce, make_nfe

_CPF = "11144477735"
_CNPJ = "11444777000161"
_AFTER = "2027-05-03T10:00:00-03:00"


def _ibscbs(**overrides: object) -> BRGrupoIBSCBS:
    data: dict[str, object] = {
        "cst": "000",
        "c_class_trib": "000001",
        "v_bc": "100.00",
        "ibs_uf": BRGrupoIBSUF(p_ibs_uf="0.05", v_ibs_uf="0.05"),
        "ibs_mun": BRGrupoIBSMun(p_ibs_mun="0.05", v_ibs_mun="0.05"),
        "v_ibs": "0.10",
        "cbs": BRGrupoCBS(p_cbs="10.40", v_cbs="10.40"),
    }
    data.update(overrides)
    return BRGrupoIBSCBS.model_validate(data)


def _valid(invoice: BRInvoice) -> str:
    xml = NFeGenerator().generate(invoice)
    result = NFeXSDValidator().validate(xml)
    assert result.valid, result.errors
    return xml


def _dest(**overrides: object) -> dict[str, object]:
    return {"cpf": _CPF, "x_nome": "Cliente Teste", "ind_ie_dest": "9", **overrides}


def test_new_fields_validate_against_schema() -> None:
    invoice = make_nfe(
        tipo_operacao=TipoOperacao.ENTRADA,
        emitente=make_emitente(cpf_adicional=_CPF, ind_op_cn="4"),
        destinatario=_dest(c_cib_obra="123456789012", cnpj_adicional=_CNPJ),
        lines=[
            make_line(
                ind_bem_movel_usado="2",
                ident_prod=BRIdentProd(
                    tp_ident_prod="04", c_ident_prod=["490154203237518"], ind_automotor="0"
                ),
                ibs_cbs=_ibscbs(
                    g_red_bc=BRGrupoRedBC(v_red_bc_ibs="10.00", v_red_bc_cbs="10.00"),
                    cbs=BRGrupoCBS(p_cbs="10.40", v_cbs="9.36", ind_transicao_408=True),
                ),
                v_item="109.46",
            )
        ],
        v_nf_tot="109.46",
    )
    xml = _valid(invoice)
    for tag in (
        "<CPFAdicional>",
        "<cIndOpCN>4</cIndOpCN>",
        "<cCIBObra>",
        "<CNPJAdicional>",
        "<indBemMovelUsado>2</indBemMovelUsado>",
        "<tpIdentProd>04</tpIdentProd>",
        "<vRedBCCBS>10.00</vRedBCCBS>",
        "<indTransicao408>1</indTransicao408>",
        "<vItem>109.46</vItem>",
    ):
        assert tag in xml


@pytest.mark.parametrize(
    ("rule", "overrides"),
    [
        ("C25-10", {"emitente": make_emitente(cnpj_adicional=_CNPJ)}),
        ("C26-20", {"emitente": make_emitente(ind_op_cn="4")}),
        (
            "C27-10",
            {
                "emitente": make_emitente(ind_op_cn="1"),
                "tipo_operacao": TipoOperacao.ENTRADA,
            },
        ),
        ("E22-10", {"destinatario": _dest(cpf_adicional=_CPF)}),
        (
            "UB16a-20",
            {"lines": [make_line(ind_bem_movel_usado="2", ibs_cbs=_ibscbs(), v_item="100.00")]},
        ),
        (
            "UB16a-30",
            {
                "lines": [
                    make_line(
                        ind_bem_movel_usado="2",
                        ibs_cbs=_ibscbs(g_red_bc=BRGrupoRedBC()),
                        v_item="100.00",
                    )
                ]
            },
        ),
        (
            "UB16b-10",
            {
                "lines": [
                    make_line(
                        ind_bem_movel_usado="3",
                        ibs_cbs=_ibscbs(g_red_bc=BRGrupoRedBC(v_red_bc_ibs="100.01")),
                        v_item="100.00",
                    )
                ]
            },
        ),
        (
            "UB56a-20",
            {
                "fin_nfe": "4",
                "lines": [
                    make_line(
                        ibs_cbs=_ibscbs(
                            cbs=BRGrupoCBS(p_cbs="0", v_cbs="0", ind_transicao_408=True)
                        ),
                        v_item="100.00",
                    )
                ],
            },
        ),
        ("VB01-05", {"lines": [make_line(ibs_cbs=_ibscbs())]}),
        ("W60-05", {"ibscbs_tot": BRGrupoIBSCBSTot(v_bc_ibscbs="100.00")}),
        ("W60-10", {"lines": [make_line(v_item="100.00")], "v_nf_tot": "99.00"}),
        (
            "UB12-05",
            {"fin_nfe": "3", "lines": [make_line(ibs_cbs=_ibscbs(), v_item="100.00")]},
        ),
    ],
)
def test_rules_apply_after_their_date(rule: str, overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match=rule):
        make_nfe(dh_emi=_AFTER, **overrides)
    make_nfe(dh_emi="2027-01-15T10:00:00-03:00", **overrides)


def test_red_bc_without_used_good_is_rejected_since_december_2026() -> None:
    line = make_line(ibs_cbs=_ibscbs(g_red_bc=BRGrupoRedBC(v_red_bc_ibs="1.00")))
    make_nfe(lines=[line], dh_emi="2026-12-01T10:00:00-03:00")
    with pytest.raises(ValidationError, match="UB16a-10"):
        make_nfe(lines=[line], dh_emi="2026-12-14T10:00:00-03:00")


@pytest.mark.parametrize(
    ("ambiente", "date", "rejected"),
    [
        (TipoAmbiente.HOMOLOGACAO, "2027-02-21", False),
        (TipoAmbiente.HOMOLOGACAO, "2027-02-22", True),
        (TipoAmbiente.PRODUCAO, "2027-03-21", False),
        (TipoAmbiente.PRODUCAO, "2027-03-22", True),
    ],
)
def test_march_2027_dates_per_environment(
    ambiente: TipoAmbiente, date: str, rejected: bool
) -> None:
    overrides = {
        "tp_amb": ambiente,
        "dh_emi": f"{date}T10:00:00-03:00",
        "destinatario": _dest(cpf_adicional=_CPF),
    }
    if rejected:
        with pytest.raises(ValidationError, match="E22-10"):
            make_nfe(**overrides)
    else:
        make_nfe(**overrides)


def test_ub12_05_is_not_enforced_in_production() -> None:
    make_nfe(
        tp_amb=TipoAmbiente.PRODUCAO,
        dh_emi=_AFTER,
        fin_nfe="3",
        lines=[make_line(ibs_cbs=_ibscbs(), v_item="100.00")],
    )


def test_used_good_indicator_rejected_on_nfce() -> None:
    line = make_line(icms_cst="102", icms_rate=None, icms_amount=None, ind_bem_movel_usado="1")
    with pytest.raises(ValidationError, match="I17c-10"):
        make_nfce(lines=[line], dh_emi=_AFTER)


@pytest.mark.parametrize("field", ["cpf_adicional", "cnpj_adicional"])
def test_additional_document_is_checked(field: str) -> None:
    with pytest.raises(ValidationError, match="inválido"):
        make_emitente(**{field: "00000000000000"})


def test_icms_allowed_on_import_by_ibs_cbs_only_emitter() -> None:
    invoice = make_nfe(
        tipo_operacao=TipoOperacao.ENTRADA,
        emitente=make_emitente(ie=None),
        lines=[make_line(cfop="3102", ibs_cbs=_ibscbs())],
    )
    assert "<ICMS00>" in _valid(invoice)

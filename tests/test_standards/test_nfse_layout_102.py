"""NFS-e layout 1.02 (NT 009 v1.02) and the layout 1.01 fallback."""

from __future__ import annotations

import pytest

from mcp_nfe_br.standards.nfse_generator import NFSeGenerator
from mcp_nfe_br.tools.nfse import br__generate_nfse
from mcp_nfe_br.validators.nfse_xsd import NFSeXSDValidator
from tests.conftest import make_nfse, make_nfse_endereco, make_nfse_prestador

DEST = {"cpf": "11144477735", "x_nome": "Destinatario", "end": make_nfse_endereco()}
IBSCBS = {"cst": "000", "c_class_trib": "000001", "c_ind_op": "030101"}


def _valid(xml: str, versao: str) -> None:
    result = NFSeXSDValidator().validate(xml)
    assert result.valid is True, result.errors
    assert f"v{versao}" in str(result.metadata["schema_version"])


def test_default_layout_is_102() -> None:
    xml = NFSeGenerator().generate(make_nfse())

    assert 'versao="1.02"' in xml
    assert "<tpEmit>1</tpEmit><finNFSe>0</finNFSe><cLocEmi>" in xml
    assert "<indDest>0</indDest><serv>" in xml
    _valid(xml, "1.02")


def test_layout_101_is_still_generated() -> None:
    xml = NFSeGenerator().generate(make_nfse(versao="1.01"))

    assert 'versao="1.01"' in xml
    assert "finNFSe" not in xml and "indDest" not in xml
    _valid(xml, "1.01")


def test_dest_and_ibscbs_validate() -> None:
    ibscbs = IBSCBS | {
        "ind_final": "1",
        "tp_oper": "2",
        "ref_nfse": ["1" * 50],
        "tp_ente_gov": "4",
        "cst_reg": "000",
        "c_class_trib_reg": "000001",
        "p_dif_uf": "1",
        "p_dif_mun": "2",
        "p_dif_cbs": "3",
    }
    xml = NFSeGenerator().generate(make_nfse(dest=DEST, ibscbs=ibscbs))

    assert "<indDest>1</indDest><dest><CPF>" in xml
    assert "<IBSCBS><indFinal>1</indFinal>" in xml
    _valid(xml, "1.02")


def test_minimal_ibscbs_omits_the_optional_subgroup() -> None:
    xml = NFSeGenerator().generate(make_nfse(ibscbs=IBSCBS))

    assert "<gIBSCBS>" not in xml
    _valid(xml, "1.02")


def test_nbs_position_depends_on_layout() -> None:
    serv = make_nfse().serv.model_dump()
    serv["c_serv"]["c_nbs"] = "101010100"
    for versao in ("1.01", "1.02"):
        _valid(NFSeGenerator().generate(make_nfse(serv=serv, versao=versao)), versao)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"ibscbs": IBSCBS | {"tp_ente_gov": "1"}}, "E0903"),
        ({"ibscbs": IBSCBS | {"tp_oper": "3"}}, "E0905"),
        ({"ibscbs": IBSCBS, "d_compet": "2025-12-31"}, "E0850"),
        ({"ibscbs": IBSCBS, "versao": "1.01"}, "1.02"),
        ({"dest": DEST, "versao": "1.01"}, "1.02"),
        ({"ibscbs": {"v_bc": "1.00"}}, "cst"),
    ],
)
def test_rules_are_rejected(overrides: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        make_nfse(**overrides)


def test_dps_id_type_code() -> None:
    """Anexo I, rule E0004: 1 = CPF, 2 = CNPJ."""
    cnpj = NFSeGenerator().generate(make_nfse())
    cpf = NFSeGenerator().generate(
        make_nfse(prest=make_nfse_prestador(cnpj=None, cpf="11144477735"))
    )

    assert 'Id="DPS35503082' + "11222333000181" in cnpj
    assert 'Id="DPS35503081' + "00011144477735" in cpf


def test_alphanumeric_cnpj_validates_in_102() -> None:
    xml = NFSeGenerator().generate(make_nfse(prest=make_nfse_prestador(cnpj="12ABC34501DE35")))

    _valid(xml, "1.02")


def test_generation_warnings_are_current() -> None:
    result = br__generate_nfse(make_nfse().model_dump(mode="json"))
    text = " ".join(result["warnings"])  # type: ignore[arg-type]

    assert "IBSCBS" in text
    assert "BR-NFSE" not in text and "v1.01" not in text

"""Imposto Seletivo (`IS`, `TIS`) emitted by the generator must validate against the schema."""

from __future__ import annotations

from mcp_nfe_br.models.invoice import BRGrupoImpostoSeletivo
from mcp_nfe_br.standards.nfe_generator import NFeGenerator
from mcp_nfe_br.validators.nfe_xsd import NFeXSDValidator
from tests.conftest import make_line, make_nfe


def test_imposto_seletivo_validates() -> None:
    line = make_line(
        imposto_seletivo=BRGrupoImpostoSeletivo(
            cst_is="000",
            c_class_trib_is="000001",
            v_bc_is="100.00",
            p_is="1.00",
            p_is_espec="0.50",
            u_trib="UN",
            q_trib="1.0000",
            v_is="1.50",
        )
    )
    xml = NFeGenerator().generate(make_nfe(lines=[line]))
    result = NFeXSDValidator().validate(xml)
    assert result.valid, result.errors

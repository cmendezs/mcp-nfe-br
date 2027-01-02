"""NF-e / NFC-e (modelo 55/65, schema 4.00) XML generator.

Assembles an **unsigned** `<NFe><infNFe>…</infNFe></NFe>` document from a
`BRInvoice`. Field order within each group (`ide`, `emit`, `dest`, `det`,
`total`, `transp`, `pag`) follows `schemas/nfe/leiauteNFe_v4.00.xsd`
(PL_010i_v1.03) `[Verified locally]`.

ICP-Brasil XML-DSig signing is a later phase — no `<Signature>` element is
emitted. The seam is the returned XML string: a signer would parse it,
insert `<Signature>` as the last child of `<infNFe>`, and re-serialize.

Tax-code coverage (v0.3.0):

- ICMS (regime normal): CST "00" (`ICMS00`), "10" (`ICMS10`, com ST),
  "20" (`ICMS20`, redução de BC), "30" (`ICMS30`, isenta/NT com ST),
  "40"/"41"/"50" (`ICMS40`, isenta/não tributada/suspensão), "51"
  (`ICMS51`, diferimento — emitted with only `orig`/`CST`, all other
  fields `minOccurs="0"` per schema), "60" (`ICMS60`, ICMS cobrado
  anteriormente por ST), "70" (`ICMS70`, redução de BC com ST), "90"
  (`ICMS90`, outras — vBC/vICMS and ST sub-groups emitted only when the
  corresponding model fields are set).
- ICMS (Simples Nacional): CSOSN "101" (`ICMSSN101`, com crédito), "102"/
  "103"/"300" (`ICMSSN102`), "201" (`ICMSSN201`, ST com crédito), "202"/
  "203" (`ICMSSN202`, ST sem crédito), "500" (`ICMSSN500`, ICMS cobrado
  anteriormente por ST), "900" (`ICMSSN900`, outras).
- Other ICMS CST/CSOSN codes raise `DocumentGenerationError`
  `[NEED: extend ICMS group coverage further]`. FCP (`vBCFCP`/`pFCP`/
  `vFCP`/`*FCPST`) and desoneração (`vICMSDeson`/`motDesICMS`) sub-groups
  are `[NEED: not modeled]` across all ICMS variants.
- ICMS ST defaults: `modBCST` defaults to "4" (MVA) `[Unverified]` when
  `icms_mod_bc_st` is not set.
- PIS/COFINS: CST "01"/"02" (`*Aliq`) or "04"-"09" (`*NT`). The group is
  omitted entirely when `pis_cst`/`cofins_cst` is `None` (both are
  `minOccurs="0"` in the schema).
- IPI: CST "00"/"49"/"50"/"99" (`IPITrib`, `cEnq` placeholder "999") or
  any other code (`IPINT`). `cEnq="999"` = "Outros / Tributação normal
  IPI" per MOC 7.0 Tabela 8-6 (Código de Enquadramento Legal do IPI)
  `[Verified locally]` — a generic, schema-valid placeholder, but the
  correct product-specific `cEnq` from the TIPI table is `[NEED: per-NCM
  cEnq lookup]`. Omitted when `ipi_cst` is `None` (`minOccurs="0"`).

IBS/CBS/Imposto Seletivo (NT 2025.002-RTC): Grupo UB (`imposto_seletivo`,
`ibs_cbs`) and Grupo W03 (`ibscbs_tot`) fields are modeled on
`BRInvoiceLine` / `BRInvoice` but are not yet emitted by this generator
— tracked as BR-TL-3.
"""

from __future__ import annotations

import secrets
from decimal import ROUND_HALF_UP, Decimal

from mcp_einvoicing_core import BaseDocumentGenerator, DocumentGenerationError, InvoiceDocument
from mcp_einvoicing_core.xml_utils import format_amount, format_quantity, xml_element, xml_optional

from mcp_nfe_br.models.invoice import (
    BREndereco,
    BRGrupoIBSCBSTot,
    BRGrupoRedBC,
    BRGrupoTribSN,
    BRIdentProd,
    BRInvoice,
    BRInvoiceLine,
)
from mcp_nfe_br.models.monofasia import (
    BRGrupoIBSCBSMono,
    BRGrupoMonoTot,
    MonoLeaf,
)
from mcp_nfe_br.utils.access_key import build_access_key

_NAMESPACE = "http://www.portalfiscal.inf.br/nfe"
_VERSAO = "4.00"

# Tax-code coverage tables (see module docstring).
_ICMS_CST_NORMAL = {"00"}
_ICMS_CST_TRIB_ST = {"10"}
_ICMS_CST_REDUCAO_BC = {"20"}
_ICMS_CST_ISENTA_ST = {"30"}
_ICMS_CST_ISENTA_NT_SUSPENSAO = {"40", "41", "50"}
_ICMS_CST_DIFERIMENTO = {"51"}
_ICMS_CST_ST_ANTERIOR = {"60"}
_ICMS_CST_REDUCAO_BC_ST = {"70"}
_ICMS_CST_OUTRAS = {"90"}
_ICMS_CSOSN_CREDITO = {"101"}
_ICMS_CSOSN_SIMPLES = {"102", "103", "300"}
_ICMS_CSOSN_ST_CREDITO = {"201"}
_ICMS_CSOSN_ST_SEM_CREDITO = {"202", "203"}
_ICMS_CSOSN_ST_ANTERIOR = {"500"}
_ICMS_CSOSN_OUTRAS = {"900"}
_PIS_COFINS_ALIQ = {"01", "02"}
_PIS_COFINS_NT = {"04", "05", "06", "07", "08", "09"}
_IPI_TRIBUTADO = {"00", "49", "50", "99"}


def _d2(value: str | Decimal) -> str:
    """Format a monetary value to TDec_1302 (2 decimal places).

    `ANEXO I - Leiaute e Regra de Validação - NF-e e NFC-e.pdf` footnote
    (*4) only requires rounding to 2 decimal places with a +/- R$0.01
    validation tolerance; it does not mandate a specific rounding mode
    `[Verified locally]`. `ROUND_HALF_UP` is passed explicitly so this
    stays correct under SEFAZ's tolerance even if core's default changes.
    """
    return format_amount(Decimal(str(value)), 2, rounding_mode=ROUND_HALF_UP)


def _qty(value: str | Decimal) -> str:
    """Format a quantity to TDec_1110v (strip trailing zeros, up to 4 dp)."""
    return format_quantity(Decimal(str(value)), 4)


def _unit_price(value: str | Decimal) -> str:
    """Format a unit price to TDec_1110v (strip trailing zeros, up to 10 dp)."""
    return format_quantity(Decimal(str(value)), 10)


def _percent(value: str | Decimal) -> str:
    """Format a percentage to TDec_0302a04 (2-4 decimal places).

    Same rounding-mode rationale as `_d2`.
    """
    return format_amount(Decimal(str(value)), 4, rounding_mode=ROUND_HALF_UP)


def _endereco_block(tag: str, end: BREndereco, *, include_fone: bool = True) -> str:
    parts = [
        xml_element("xLgr", end.x_lgr),
        xml_element("nro", end.nro),
        xml_optional("xCpl", end.x_cpl),
        xml_element("xBairro", end.x_bairro),
        xml_element("cMun", end.c_mun),
        xml_element("xMun", end.x_mun),
        xml_element("UF", end.uf),
        xml_element("CEP", end.cep),
        xml_element("cPais", "1058"),
        xml_element("xPais", "Brasil"),
    ]
    if include_fone:
        parts.append(xml_optional("fone", end.fone))
    return xml_element(tag, "".join(p for p in parts if p), unsafe=True)


def _identificacao_adicional(cpf: str | None, cnpj: str | None) -> str:
    if not cpf and not cnpj:
        return ""
    inner = xml_optional("CPFAdicional", cpf) + xml_optional("CNPJAdicional", cnpj)
    return xml_element("gIdentificacaoAdicional", inner, unsafe=True)


def _emit_block(invoice: BRInvoice) -> str:
    emit = invoice.emitente
    doc_block = xml_element("CNPJ", emit.cnpj) if emit.cnpj else xml_element("CPF", emit.cpf or "")
    parts = [
        doc_block,
        xml_element("xNome", emit.x_nome),
        xml_optional("xFant", emit.x_fant),
        _endereco_block("enderEmit", emit.ender_emit),
        xml_optional("IE", emit.ie),
        xml_optional("IEST", emit.ie_st),
        xml_optional("IM", emit.im),
        xml_element("CRT", emit.crt.value),
        xml_optional("tpRegimeIBSCBS", emit.tp_regime_ibscbs),
        xml_optional("ISUFEmit", emit.isuf_emit),
        _identificacao_adicional(emit.cpf_adicional, emit.cnpj_adicional),
        xml_element("gContranotaPR", xml_element("cIndOpCN", emit.ind_op_cn), unsafe=True)
        if emit.ind_op_cn
        else "",
    ]
    return xml_element("emit", "".join(p for p in parts if p), unsafe=True)


def _dest_block(invoice: BRInvoice) -> str:
    dest = invoice.destinatario
    if dest is None:
        return ""
    doc_block = ""
    if dest.cnpj:
        doc_block = xml_element("CNPJ", dest.cnpj)
    elif dest.cpf:
        doc_block = xml_element("CPF", dest.cpf)

    parts = [
        doc_block,
        xml_optional("xNome", dest.x_nome),
        _endereco_block("enderDest", dest.ender_dest, include_fone=True) if dest.ender_dest else "",
        xml_element("indIEDest", dest.ind_ie_dest),
        xml_optional("IE", dest.ie),
        xml_optional("email", dest.email),
        xml_optional("cCIBObra", dest.c_cib_obra),
        _identificacao_adicional(dest.cpf_adicional, dest.cnpj_adicional),
    ]
    return xml_element("dest", "".join(p for p in parts if p), unsafe=True)


def _icms_st_extra(line: BRInvoiceLine) -> str:
    """ST sub-group (modBCST..vICMSST) shared by ICMS10/30/70/90 and CSOSN 201/202/900."""
    return "".join(
        [
            xml_element("modBCST", line.icms_mod_bc_st or "4"),
            xml_optional("pMVAST", _percent(line.icms_p_mva_st) if line.icms_p_mva_st else None),
            xml_optional(
                "pRedBCST", _percent(line.icms_p_red_bc_st) if line.icms_p_red_bc_st else None
            ),
            xml_element("vBCST", _d2(line.icms_v_bc_st or "0")),
            xml_element("pICMSST", _percent(line.icms_p_icms_st or "0")),
            xml_element("vICMSST", _d2(line.icms_v_icms_st or "0")),
        ]
    )


def _icms_st_anterior_extra(line: BRInvoiceLine) -> str:
    """Optional 'ICMS cobrado anteriormente por ST' sub-group for ICMS60/ICMSSN500."""
    if line.icms_v_bc_st_ret is None and line.icms_v_icms_st_ret is None:
        return ""
    return "".join(
        [
            xml_element("vBCSTRet", _d2(line.icms_v_bc_st_ret or "0")),
            xml_element("pST", _percent(line.icms_p_st or "0")),
            xml_optional(
                "vICMSSubstituto",
                _d2(line.icms_v_icms_subst) if line.icms_v_icms_subst else None,
            ),
            xml_element("vICMSSTRet", _d2(line.icms_v_icms_st_ret or "0")),
        ]
    )


def _icms_outras_extra(line: BRInvoiceLine, v_prod: Decimal) -> str:
    """Optional vBC/pICMS/vICMS + ST + crédito-SN sub-groups shared by ICMS90/ICMSSN900."""
    parts = []
    if line.icms_rate is not None or line.icms_amount is not None:
        parts += [
            xml_element("modBC", line.icms_mod_bc or "3"),
            xml_element("vBC", _d2(v_prod)),
            xml_optional("pRedBC", _percent(line.icms_p_red_bc) if line.icms_p_red_bc else None),
            xml_element("pICMS", _percent(line.icms_rate or "0")),
            xml_element("vICMS", _d2(line.icms_amount or "0")),
        ]
    if line.icms_v_bc_st is not None or line.icms_v_icms_st is not None:
        parts.append(_icms_st_extra(line))
    if line.icms_p_cred_sn is not None or line.icms_v_cred_icms_sn is not None:
        parts += [
            xml_element("pCredSN", _percent(line.icms_p_cred_sn or "0")),
            xml_element("vCredICMSSN", _d2(line.icms_v_cred_icms_sn or "0")),
        ]
    return "".join(parts)


def _icms_block(line: BRInvoiceLine) -> str:
    cst = line.icms_cst
    v_prod = Decimal(line.v_prod)
    orig = xml_element("orig", line.icms_orig)

    if cst in _ICMS_CST_NORMAL:
        inner = "".join(
            [
                orig,
                xml_element("CST", cst),
                xml_element("modBC", line.icms_mod_bc or "3"),
                xml_element("vBC", _d2(v_prod)),
                xml_element("pICMS", _percent(line.icms_rate or "0")),
                xml_element("vICMS", _d2(line.icms_amount or "0")),
            ]
        )
        return xml_element("ICMS", xml_element("ICMS00", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_TRIB_ST:
        inner = "".join(
            [
                orig,
                xml_element("CST", cst),
                xml_element("modBC", line.icms_mod_bc or "3"),
                xml_element("vBC", _d2(v_prod)),
                xml_element("pICMS", _percent(line.icms_rate or "0")),
                xml_element("vICMS", _d2(line.icms_amount or "0")),
                _icms_st_extra(line),
            ]
        )
        return xml_element("ICMS", xml_element("ICMS10", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_REDUCAO_BC:
        inner = "".join(
            [
                orig,
                xml_element("CST", cst),
                xml_element("modBC", line.icms_mod_bc or "3"),
                xml_element("pRedBC", _percent(line.icms_p_red_bc or "0")),
                xml_element("vBC", _d2(v_prod)),
                xml_element("pICMS", _percent(line.icms_rate or "0")),
                xml_element("vICMS", _d2(line.icms_amount or "0")),
            ]
        )
        return xml_element("ICMS", xml_element("ICMS20", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_ISENTA_ST:
        inner = "".join([orig, xml_element("CST", cst), _icms_st_extra(line)])
        return xml_element("ICMS", xml_element("ICMS30", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_ISENTA_NT_SUSPENSAO:
        inner = "".join([orig, xml_element("CST", cst)])
        return xml_element("ICMS", xml_element("ICMS40", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_DIFERIMENTO:
        # All fields beyond orig/CST are minOccurs="0" for ICMS51; the
        # diferimento details are left to the contributor (`vBC`, `pICMS`,
        # `vICMSOp`, `pDif`, `vICMSDif`) `[NEED: not modeled]`.
        inner = "".join([orig, xml_element("CST", cst)])
        return xml_element("ICMS", xml_element("ICMS51", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_ST_ANTERIOR:
        inner = "".join([orig, xml_element("CST", cst), _icms_st_anterior_extra(line)])
        return xml_element("ICMS", xml_element("ICMS60", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_REDUCAO_BC_ST:
        inner = "".join(
            [
                orig,
                xml_element("CST", cst),
                xml_element("modBC", line.icms_mod_bc or "3"),
                xml_element("pRedBC", _percent(line.icms_p_red_bc or "0")),
                xml_element("vBC", _d2(v_prod)),
                xml_element("pICMS", _percent(line.icms_rate or "0")),
                xml_element("vICMS", _d2(line.icms_amount or "0")),
                _icms_st_extra(line),
            ]
        )
        return xml_element("ICMS", xml_element("ICMS70", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CST_OUTRAS:
        inner = "".join([orig, xml_element("CST", cst), _icms_outras_extra(line, v_prod)])
        return xml_element("ICMS", xml_element("ICMS90", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CSOSN_CREDITO:
        inner = "".join(
            [
                orig,
                xml_element("CSOSN", cst),
                xml_element("pCredSN", _percent(line.icms_p_cred_sn or "0")),
                xml_element("vCredICMSSN", _d2(line.icms_v_cred_icms_sn or "0")),
            ]
        )
        return xml_element("ICMS", xml_element("ICMSSN101", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CSOSN_SIMPLES:
        inner = "".join([orig, xml_element("CSOSN", cst)])
        return xml_element("ICMS", xml_element("ICMSSN102", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CSOSN_ST_CREDITO:
        inner = "".join(
            [
                orig,
                xml_element("CSOSN", cst),
                _icms_st_extra(line),
                xml_element("pCredSN", _percent(line.icms_p_cred_sn or "0")),
                xml_element("vCredICMSSN", _d2(line.icms_v_cred_icms_sn or "0")),
            ]
        )
        return xml_element("ICMS", xml_element("ICMSSN201", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CSOSN_ST_SEM_CREDITO:
        inner = "".join([orig, xml_element("CSOSN", cst), _icms_st_extra(line)])
        return xml_element("ICMS", xml_element("ICMSSN202", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CSOSN_ST_ANTERIOR:
        inner = "".join([orig, xml_element("CSOSN", cst), _icms_st_anterior_extra(line)])
        return xml_element("ICMS", xml_element("ICMSSN500", inner, unsafe=True), unsafe=True)
    if cst in _ICMS_CSOSN_OUTRAS:
        inner = "".join([orig, xml_element("CSOSN", cst), _icms_outras_extra(line, v_prod)])
        return xml_element("ICMS", xml_element("ICMSSN900", inner, unsafe=True), unsafe=True)

    _supported_cst = sorted(
        _ICMS_CST_NORMAL
        | _ICMS_CST_TRIB_ST
        | _ICMS_CST_REDUCAO_BC
        | _ICMS_CST_ISENTA_ST
        | _ICMS_CST_ISENTA_NT_SUSPENSAO
        | _ICMS_CST_DIFERIMENTO
        | _ICMS_CST_ST_ANTERIOR
        | _ICMS_CST_REDUCAO_BC_ST
        | _ICMS_CST_OUTRAS
    )
    _supported_csosn = sorted(
        _ICMS_CSOSN_CREDITO
        | _ICMS_CSOSN_SIMPLES
        | _ICMS_CSOSN_ST_CREDITO
        | _ICMS_CSOSN_ST_SEM_CREDITO
        | _ICMS_CSOSN_ST_ANTERIOR
        | _ICMS_CSOSN_OUTRAS
    )
    raise DocumentGenerationError(
        f"Código de situação tributária do ICMS não suportado: {cst!r} "
        f"(item {line.c_prod}). CST suportados: {_supported_cst}. "
        f"CSOSN suportados: {_supported_csosn}."
    )


def _pis_cofins_block(tag: str, cst: str | None, amount: str | None, v_prod: Decimal) -> str:
    if cst is None:
        return ""
    aliq_tag = f"{tag}Aliq"
    nt_tag = f"{tag}NT"
    rate_tag = "pPIS" if tag == "PIS" else "pCOFINS"
    value_tag = "vPIS" if tag == "PIS" else "vCOFINS"

    if cst in _PIS_COFINS_ALIQ:
        amt = Decimal(amount or "0")
        rate = (amt / v_prod * Decimal("100")) if v_prod else Decimal("0")
        inner = "".join(
            [
                xml_element("CST", cst),
                xml_element("vBC", _d2(v_prod)),
                xml_element(rate_tag, _percent(rate)),
                xml_element(value_tag, _d2(amt)),
            ]
        )
        return xml_element(tag, xml_element(aliq_tag, inner, unsafe=True), unsafe=True)
    if cst in _PIS_COFINS_NT:
        inner = xml_element("CST", cst)
        return xml_element(tag, xml_element(nt_tag, inner, unsafe=True), unsafe=True)
    raise DocumentGenerationError(
        f"Código de situação tributária do {tag} não suportado na Fase 1: {cst!r}. "
        f"Suportados: {sorted(_PIS_COFINS_ALIQ)} ({aliq_tag}) ou "
        f"{sorted(_PIS_COFINS_NT)} ({nt_tag})."
    )


def _ipi_block(line: BRInvoiceLine) -> str:
    cst = line.ipi_cst
    if cst is None:
        return ""
    if cst in _IPI_TRIBUTADO:
        v_prod = Decimal(line.v_prod)
        amt = Decimal(line.ipi_amount or "0")
        rate = (amt / v_prod * Decimal("100")) if v_prod else Decimal("0")
        ipi_inner = "".join(
            [
                xml_element("CST", cst),
                xml_element("vBC", _d2(v_prod)),
                xml_element("pIPI", _percent(rate)),
                xml_element("vIPI", _d2(amt)),
            ]
        )
        variant = xml_element("IPITrib", ipi_inner, unsafe=True)
    else:
        variant = xml_element("IPINT", xml_element("CST", cst), unsafe=True)

    inner = xml_element("cEnq", "999") + variant
    return xml_element("IPI", inner, unsafe=True)


def _imposto_seletivo_block(line: BRInvoiceLine) -> str:
    """Emit <IS> (Imposto Seletivo, Grupo UB subgrupo IS, UB01-UB11).

    Returns "" when `line.imposto_seletivo` is None. Element names and order follow
    `TIS` in `DFeTiposBasicos_v1.00.xsd` (PL_010i_v1.03); completeness is checked by
    `NFeXSDValidator`. NT 2026.013 reshapes this group and is not implemented.
    """
    is_ = line.imposto_seletivo
    if is_ is None:
        return ""
    parts = [
        xml_optional("CSTIS", is_.cst_is),
        xml_optional("cClassTribIS", is_.c_class_trib_is),
        xml_optional("vBCIS", _d2(is_.v_bc_is) if is_.v_bc_is else None),
        xml_optional("pIS", _percent(is_.p_is) if is_.p_is else None),
        xml_optional("adRemIS", _percent(is_.p_is_espec) if is_.p_is_espec else None),
        xml_optional("uTrib", is_.u_trib),
        xml_optional("qTrib", _q4(is_.q_trib) if is_.q_trib else None),
        xml_optional("vIS", _d2(is_.v_is) if is_.v_is else None),
    ]
    return xml_element("IS", "".join(p for p in parts if p), unsafe=True)


def _red_bc_xml(red: BRGrupoRedBC | None) -> str:
    if red is None:
        return ""
    inner = xml_optional(
        "vRedBCIBS", _d2(red.v_red_bc_ibs) if red.v_red_bc_ibs else None
    ) + xml_optional("vRedBCCBS", _d2(red.v_red_bc_cbs) if red.v_red_bc_cbs else None)
    return xml_element("gRedBC", inner, unsafe=True)


def _ident_prod_xml(ident: BRIdentProd | None) -> str:
    if ident is None:
        return ""
    inner = (
        xml_optional("tpIdentProd", ident.tp_ident_prod)
        + "".join(xml_element("cIdentProd", code) for code in ident.c_ident_prod)
        + xml_optional("indAutomotor", ident.ind_automotor)
    )
    return xml_element("identProd", inner, unsafe=True)


def _ibs_cbs_block(line: BRInvoiceLine) -> str:
    """Emit <IBSCBS> (IBS e CBS, Grupo UB subgrupo IBSCBS, UB12-UB67).

    Returns "" when `line.ibs_cbs` is None.
    Raises `DocumentGenerationError` when a subgroup is present but its
    mandatory value field is absent (partial population guard).

    `[Verified locally]` element names and order against `TTribNFe`/`TCIBS_NFe` in
    `DFeTiposBasicos_v1.00.xsd` (PL_010h_v1.03): `CST`, `cClassTrib`, `indDoacao?`,
    then the `gIBSCBS` wrapper (`vBC`, `gIBSUF`, `gIBSMun`, `vIBS`, `gCBS`), then
    `gTribSN?` as a sibling of the wrapper. Completeness of the wrapper's mandatory
    children is checked by `NFeXSDValidator`, not here.
    """
    g = line.ibs_cbs
    if g is None:
        return ""

    if g.ibs_uf is not None and g.ibs_uf.v_ibs_uf is None:
        raise DocumentGenerationError("BR-TL-3: gIBSUF subgroup present but vIBSUF is missing")
    if g.ibs_mun is not None and g.ibs_mun.v_ibs_mun is None:
        raise DocumentGenerationError("BR-TL-3: gIBSMun subgroup present but vIBSMun is missing")
    if g.cbs is not None and g.cbs.v_cbs is None:
        raise DocumentGenerationError("BR-TL-3: gCBS subgroup present but vCBS is missing")

    ibs_uf_xml = ""
    if g.ibs_uf is not None:
        ibs_uf_inner = "".join(
            [
                xml_optional("pIBSUF", _percent(g.ibs_uf.p_ibs_uf) if g.ibs_uf.p_ibs_uf else None),
                xml_optional("vIBSUF", _d2(g.ibs_uf.v_ibs_uf) if g.ibs_uf.v_ibs_uf else None),
            ]
        )
        ibs_uf_xml = xml_element("gIBSUF", ibs_uf_inner, unsafe=True)

    ibs_mun_xml = ""
    if g.ibs_mun is not None:
        ibs_mun_inner = "".join(
            [
                xml_optional(
                    "pIBSMun", _percent(g.ibs_mun.p_ibs_mun) if g.ibs_mun.p_ibs_mun else None
                ),
                xml_optional("vIBSMun", _d2(g.ibs_mun.v_ibs_mun) if g.ibs_mun.v_ibs_mun else None),
            ]
        )
        ibs_mun_xml = xml_element("gIBSMun", ibs_mun_inner, unsafe=True)

    cbs_xml = ""
    if g.cbs is not None:
        cbs_inner = "".join(
            [
                xml_optional("pCBS", _percent(g.cbs.p_cbs) if g.cbs.p_cbs else None),
                xml_optional("indTransicao408", "1" if g.cbs.ind_transicao_408 else None),
                xml_optional("vCBS", _d2(g.cbs.v_cbs) if g.cbs.v_cbs else None),
            ]
        )
        cbs_xml = xml_element("gCBS", cbs_inner, unsafe=True)

    g_ibscbs_mono_xml = _ibscbs_mono_xml(g.g_ibscbs_mono) if g.g_ibscbs_mono is not None else ""
    g_ibscbs_inner = "".join(
        [
            xml_optional("vBC", _d2(g.v_bc) if g.v_bc else None),
            _red_bc_xml(g.g_red_bc),
            ibs_uf_xml,
            ibs_mun_xml,
            xml_optional("vIBS", _d2(g.v_ibs) if g.v_ibs else None),
            cbs_xml,
        ]
    )
    parts = [
        xml_optional("CST", g.cst),
        xml_optional("cClassTrib", g.c_class_trib),
        xml_optional("indDoacao", g.ind_doacao),
        xml_element("gIBSCBS", g_ibscbs_inner, unsafe=True) if g_ibscbs_inner else "",
        g_ibscbs_mono_xml,
        _trib_sn_xml(g.g_trib_sn),
    ]
    return xml_element("IBSCBS", "".join(p for p in parts if p), unsafe=True)


def _q4(value: str | Decimal) -> str:
    """Format a quantity to TDec1104RTC: exactly 4 decimals when fractional."""
    return format_amount(Decimal(str(value)), 4, rounding_mode=ROUND_HALF_UP)


_MONO_FORMATS = {"q": _q4, "pct": _percent, "d2": _d2}


def _mono_leaf_xml(tag: str, leaf: MonoLeaf) -> str:
    """Serialize a monofásico leaf group in the order of its `XML_FIELDS` table."""
    inner = "".join(
        xml_element(xml_tag, _MONO_FORMATS[fmt](getattr(leaf, attr)))
        for attr, xml_tag, fmt in leaf.XML_FIELDS
    )
    return xml_element(tag, inner, unsafe=True)


def _mono_side_xml(tag: str, group: object | None) -> str:
    """`g{IBS,CBS}Mono{AdRem,AdValorem}`: padrão, retenção, retido, biocombustível."""
    if group is None:
        return ""
    parts = [
        ("g_mono_padrao", "gMonoPadrao"),
        ("g_mono_reten", "gMonoReten"),
        ("g_mono_ret", "gMonoRet"),
        ("g_bio_diferenca", "gpBioDiferenca"),
    ]
    inner = "".join(
        _mono_leaf_xml(xml_tag, leaf)
        for attr, xml_tag in parts
        if (leaf := getattr(group, attr)) is not None
    )
    return xml_element(tag, inner, unsafe=True)


def _ibscbs_mono_xml(mono: BRGrupoIBSCBSMono) -> str:
    """`gIBSCBSMono` (`TMonofasia`): IBS choice, CBS choice, then the two item totals.

    `[Verified locally]` element order against PL_010h_v1.03 `TMonofasia`.
    """
    inner = "".join(
        [
            _mono_side_xml("gIBSMonoAdRem", mono.g_ibs_mono_ad_rem),
            _mono_side_xml("gIBSMonoAdValorem", mono.g_ibs_mono_ad_valorem),
            _mono_side_xml("gCBSMonoAdRem", mono.g_cbs_mono_ad_rem),
            _mono_side_xml("gCBSMonoAdValorem", mono.g_cbs_mono_ad_valorem),
            xml_element("vTotIBSMonoItem", _d2(mono.v_tot_ibs_mono_item)),
            xml_element("vTotCBSMonoItem", _d2(mono.v_tot_cbs_mono_item)),
        ]
    )
    return xml_element("gIBSCBSMono", inner, unsafe=True)


def _mono_tot_xml(tot: BRGrupoMonoTot | None) -> str:
    return "" if tot is None else _mono_leaf_xml("gMono", tot)


def _trib_sn_xml(sn: BRGrupoTribSN | None) -> str:
    """`gTribSN` (UB115a, `TTribSN`): `gIBSSN? -> gCBSSN`. `[Verified locally]` element order
    against `DFeTiposBasicos_v1.00.xsd` from PL_010h_v1.03."""
    if sn is None:
        return ""
    ibs = ""
    if sn.g_ibssn is not None:
        ibs = xml_element(
            "gIBSSN",
            xml_element("pIBSSN", _percent(sn.g_ibssn.p_ibssn))
            + xml_element("vIBSSN", _d2(sn.g_ibssn.v_ibssn)),
            unsafe=True,
        )
    cbs = xml_element(
        "gCBSSN",
        xml_element("pCBSSN", _percent(sn.g_cbssn.p_cbssn))
        + xml_element("vCBSSN", _d2(sn.g_cbssn.v_cbssn)),
        unsafe=True,
    )
    return xml_element("gTribSN", ibs + cbs, unsafe=True)


def _ibscbs_tot_xml(tot: BRGrupoIBSCBSTot) -> str:
    """Serialize <IBSCBSTot> (Grupo W03, W34-W56b, `TIBSCBSMonoTot`).

    `[Verified locally]` against `DFeTiposBasicos_v1.00.xsd` (PL_010h_v1.03). The group
    is a direct child of `<total>`, a sibling of `<ICMSTot>`, never nested inside it.
    """
    ibs_xml = ""
    if tot.ibs is not None:
        ibs = tot.ibs
        ibs_uf_xml = ""
        if ibs.ibs_uf is not None:
            ibs_uf_xml = xml_element(
                "gIBSUF",
                "".join(
                    [
                        xml_optional("vDif", _d2(ibs.ibs_uf.v_dif) if ibs.ibs_uf.v_dif else None),
                        xml_optional(
                            "vDevTrib",
                            _d2(ibs.ibs_uf.v_dev_trib) if ibs.ibs_uf.v_dev_trib else None,
                        ),
                        xml_optional(
                            "vIBSUF", _d2(ibs.ibs_uf.v_ibs_uf) if ibs.ibs_uf.v_ibs_uf else None
                        ),
                    ]
                ),
                unsafe=True,
            )
        ibs_mun_xml = ""
        if ibs.ibs_mun is not None:
            ibs_mun_xml = xml_element(
                "gIBSMun",
                "".join(
                    [
                        xml_optional("vDif", _d2(ibs.ibs_mun.v_dif) if ibs.ibs_mun.v_dif else None),
                        xml_optional(
                            "vDevTrib",
                            _d2(ibs.ibs_mun.v_dev_trib) if ibs.ibs_mun.v_dev_trib else None,
                        ),
                        xml_optional(
                            "vIBSMun", _d2(ibs.ibs_mun.v_ibs_mun) if ibs.ibs_mun.v_ibs_mun else None
                        ),
                    ]
                ),
                unsafe=True,
            )
        ibs_inner = "".join(
            [
                ibs_uf_xml,
                ibs_mun_xml,
                xml_optional("vIBS", _d2(ibs.v_ibs) if ibs.v_ibs else None),
                xml_optional("vCredPres", _d2(ibs.v_cred_pres) if ibs.v_cred_pres else None),
                xml_optional(
                    "vCredPresCondSus",
                    _d2(ibs.v_cred_pres_cond_sus) if ibs.v_cred_pres_cond_sus else None,
                ),
            ]
        )
        ibs_xml = xml_element("gIBS", ibs_inner, unsafe=True)

    cbs_xml = ""
    if tot.cbs is not None:
        cbs = tot.cbs
        cbs_inner = "".join(
            [
                xml_optional("vDif", _d2(cbs.v_dif) if cbs.v_dif else None),
                xml_optional("vDevTrib", _d2(cbs.v_dev_trib) if cbs.v_dev_trib else None),
                xml_optional("vCBS", _d2(cbs.v_cbs) if cbs.v_cbs else None),
                xml_optional("vCredPres", _d2(cbs.v_cred_pres) if cbs.v_cred_pres else None),
                xml_optional(
                    "vCredPresCondSus",
                    _d2(cbs.v_cred_pres_cond_sus) if cbs.v_cred_pres_cond_sus else None,
                ),
            ]
        )
        cbs_xml = xml_element("gCBS", cbs_inner, unsafe=True)

    inner = "".join(
        [
            xml_optional("vBCIBSCBS", _d2(tot.v_bc_ibscbs) if tot.v_bc_ibscbs else None),
            ibs_xml,
            cbs_xml,
            _mono_tot_xml(tot.g_mono),
            _trib_sn_tot_xml(tot),
        ]
    )
    return xml_element("IBSCBSTot", inner, unsafe=True)


def _trib_sn_tot_xml(tot: BRGrupoIBSCBSTot) -> str:
    if tot.g_trib_sn is None:
        return ""
    return xml_element(
        "gTribSN",
        xml_element("vIBSSN", _d2(tot.g_trib_sn.v_ibssn))
        + xml_element("vCBSSN", _d2(tot.g_trib_sn.v_cbssn)),
        unsafe=True,
    )


def _det_block(line: BRInvoiceLine, n_item: int, *, omit_icms: bool = False) -> str:
    prod_parts = [
        xml_element("cProd", line.c_prod),
        xml_element("cEAN", line.c_ean),
        xml_element("xProd", line.description),
        xml_element("NCM", line.ncm),
        xml_optional("CEST", line.cest),
        xml_element("CFOP", line.cfop),
        xml_element("uCom", line.u_com),
        xml_element("qCom", _qty(line.q_com)),
        xml_element("vUnCom", _unit_price(line.v_un_com)),
        xml_element("vProd", _d2(line.v_prod)),
        xml_optional("vUnComLiq", _unit_price(line.v_un_com_liq) if line.v_un_com_liq else None),
        xml_optional("vProdLiq", _d2(line.v_prod_liq) if line.v_prod_liq else None),
        xml_element("cEANTrib", line.c_ean_trib),
        xml_element("uTrib", line.u_trib),
        xml_element("qTrib", _qty(line.q_trib)),
        xml_element("vUnTrib", _unit_price(line.v_un_trib)),
        xml_element("indTot", line.ind_tot),
        xml_optional("indBemMovelUsado", line.ind_bem_movel_usado),
        xml_optional("cAtivSN", line.c_ativ_sn),
        _ident_prod_xml(line.ident_prod),
    ]
    prod = xml_element("prod", "".join(prod_parts), unsafe=True)

    v_prod = Decimal(line.v_prod)
    imposto_parts = [
        "" if omit_icms else _icms_block(line),
        _ipi_block(line),
        _pis_cofins_block("PIS", line.pis_cst, line.pis_amount, v_prod),
        _pis_cofins_block("COFINS", line.cofins_cst, line.cofins_amount, v_prod),
        _imposto_seletivo_block(line),
        _ibs_cbs_block(line),
    ]
    imposto = xml_element("imposto", "".join(p for p in imposto_parts if p), unsafe=True)

    v_item = xml_optional("vItem", _d2(line.v_item) if line.v_item else None)
    return xml_element("det", prod + imposto + v_item, attrs={"nItem": str(n_item)}, unsafe=True)


# ICMS variants whose group always carries a vBC/vICMS pair (CST 90 / CSOSN 900
# only carry it when icms_rate/icms_amount are set, handled separately below).
_ICMS_CST_COM_BC = (
    _ICMS_CST_NORMAL | _ICMS_CST_TRIB_ST | _ICMS_CST_REDUCAO_BC | _ICMS_CST_REDUCAO_BC_ST
)
_ICMS_OUTRAS_COM_BC_OPCIONAL = _ICMS_CST_OUTRAS | _ICMS_CSOSN_OUTRAS


def _icms_tot_block(invoice: BRInvoice) -> str:
    v_prod = sum((Decimal(line.v_prod) for line in invoice.lines), Decimal("0"))
    v_bc = sum(
        (
            Decimal(line.v_prod)
            for line in invoice.lines
            if line.icms_cst in _ICMS_CST_COM_BC
            or (
                line.icms_cst in _ICMS_OUTRAS_COM_BC_OPCIONAL
                and (line.icms_rate is not None or line.icms_amount is not None)
            )
        ),
        Decimal("0"),
    )
    v_icms = sum(
        (Decimal(line.icms_amount or "0") for line in invoice.lines if line.icms_amount),
        Decimal("0"),
    )
    v_bc_st = sum(
        (Decimal(line.icms_v_bc_st or "0") for line in invoice.lines if line.icms_v_bc_st),
        Decimal("0"),
    )
    v_st = sum(
        (Decimal(line.icms_v_icms_st or "0") for line in invoice.lines if line.icms_v_icms_st),
        Decimal("0"),
    )
    v_ipi = sum(
        (Decimal(line.ipi_amount or "0") for line in invoice.lines if line.ipi_amount),
        Decimal("0"),
    )
    v_pis = sum(
        (Decimal(line.pis_amount or "0") for line in invoice.lines if line.pis_amount),
        Decimal("0"),
    )
    v_cofins = sum(
        (Decimal(line.cofins_amount or "0") for line in invoice.lines if line.cofins_amount),
        Decimal("0"),
    )
    v_nf = v_prod + v_ipi

    fields = {
        "vBC": v_bc,
        "vICMS": v_icms,
        "vICMSDeson": Decimal("0"),
        "vFCP": Decimal("0"),
        "vBCST": v_bc_st,
        "vST": v_st,
        "vFCPST": Decimal("0"),
        "vFCPSTRet": Decimal("0"),
        "vProd": v_prod,
        "vFrete": Decimal("0"),
        "vSeg": Decimal("0"),
        "vDesc": Decimal("0"),
        "vII": Decimal("0"),
        "vIPI": v_ipi,
        "vIPIDevol": Decimal("0"),
        "vPIS": v_pis,
        "vCOFINS": v_cofins,
        "vOutro": Decimal("0"),
        "vNF": v_nf,
    }
    icms_tot_inner = "".join(xml_element(tag, _d2(val)) for tag, val in fields.items())
    v_prod_liq_tot = xml_optional(
        "vProdLiqTot", _d2(invoice.v_prod_liq_tot) if invoice.v_prod_liq_tot else None
    )
    # `total` child order per PL_010h_v1.03: vProdLiqTot, ICMSTot, ISSQNtot, retTrib,
    # ISTot, IBSCBSTot, vNFTot. `ISTot`/`IBSCBSTot`/`vNFTot` are siblings of `ICMSTot`.
    is_tot = (
        xml_element("ISTot", xml_element("vIS", _d2(invoice.v_is_tot)), unsafe=True)
        if invoice.v_is_tot is not None
        else ""
    )
    ibscbs_tot = _ibscbs_tot_xml(invoice.ibscbs_tot) if invoice.ibscbs_tot is not None else ""
    v_nf_tot = xml_optional("vNFTot", _d2(invoice.v_nf_tot) if invoice.v_nf_tot else None)
    return xml_element(
        "total",
        v_prod_liq_tot
        + xml_element("ICMSTot", icms_tot_inner, unsafe=True)
        + is_tot
        + ibscbs_tot
        + v_nf_tot,
        unsafe=True,
    )


def _transp_block(invoice: BRInvoice) -> str:
    return xml_element("transp", xml_element("modFrete", invoice.mod_frete), unsafe=True)


# tPag codes that require CNPJPag per PL_010d (credit, debit, PIX, transferência,
# voucher, and related electronic payment methods).
_TPAG_REQUIRES_CNPJ: frozenset[str] = frozenset(
    {"03", "04", "10", "11", "12", "13", "15", "16", "17", "18"}
)


def _pag_block(invoice: BRInvoice) -> str:
    det_pags = []
    for pag in invoice.pagamentos:
        if pag.t_pag in _TPAG_REQUIRES_CNPJ and pag.cnpj_pag is None:
            raise DocumentGenerationError(f"BR-TL-1: cnpj_pag is required when tPag={pag.t_pag}")
        parts = [
            xml_optional("indPag", pag.ind_pag),
            xml_element("tPag", pag.t_pag),
            xml_optional("xPag", pag.x_pag),
            xml_element("vPag", _d2(pag.v_pag)),
            xml_optional("dPag", pag.d_pag),
            xml_optional("CNPJPag", pag.cnpj_pag),
            xml_optional("UFPag", pag.uf_pag),
        ]
        det_pags.append(xml_element("detPag", "".join(p for p in parts if p), unsafe=True))

    return xml_element("pag", "".join(det_pags), unsafe=True)


def _pgto_vinc_block(invoice: BRInvoice) -> str:
    """`gPgtoVinc` (YC01, NT 2026.006): `gPgto[nPag, idTransacao]` x 1-99, each
    `tpMeioPgto -> CNPJReceb -> CNPJBasePSP`. Sits after `pag` in `infNFe`."""
    if not invoice.g_pgto_vinc:
        return ""
    items = "".join(
        xml_element(
            "gPgto",
            xml_element("tpMeioPgto", p.tp_meio_pgto)
            + xml_element("CNPJReceb", p.cnpj_receb)
            + xml_element("CNPJBasePSP", p.cnpj_base_psp),
            attrs={"nPag": str(n), "idTransacao": p.id_transacao},
            unsafe=True,
        )
        for n, p in enumerate(invoice.g_pgto_vinc, start=1)
    )
    return xml_element("gPgtoVinc", items, unsafe=True)


def _ide_block(invoice: BRInvoice, *, cnf: str, cdv: str) -> str:
    parts = [
        xml_element("cUF", invoice.c_uf),
        xml_element("cNF", cnf),
        xml_element("natOp", invoice.natureza_operacao),
        xml_element("mod", invoice.modelo.value),
        xml_element("serie", invoice.serie),
        xml_element("nNF", invoice.nnf),
        xml_element("dhEmi", invoice.dh_emi),
        xml_element("tpNF", invoice.tipo_operacao.value),
        xml_element("idDest", invoice.id_dest),
        xml_element("cMunFG", invoice.c_mun_fg),
        xml_element("tpImp", invoice.tp_imp),
        xml_element("tpEmis", invoice.tp_emis),
        xml_element("cDV", cdv),
        xml_element("tpAmb", invoice.tp_amb.value),
        xml_element("finNFe", invoice.fin_nfe),
        xml_element("indFinal", invoice.ind_final),
        xml_element("indPres", invoice.ind_pres),
        xml_optional("cIndOp", invoice.c_ind_op),
        xml_element("procEmi", invoice.proc_emi),
        xml_element("verProc", invoice.ver_proc),
    ]
    return xml_element("ide", "".join(parts), unsafe=True)


class NFeGenerator(BaseDocumentGenerator[InvoiceDocument]):
    """Generates unsigned NF-e/NFC-e (modelo 55/65, schema 4.00) XML."""

    def get_format_name(self) -> str:
        return "NF-e/NFC-e 4.00"

    def get_country_code(self) -> str:
        return "BR"

    def get_namespace(self) -> str:
        return _NAMESPACE

    def generate(self, document: InvoiceDocument) -> str:
        if not isinstance(document, BRInvoice):
            raise DocumentGenerationError(
                f"NFeGenerator requer um BRInvoice, recebido {type(document).__name__}."
            )
        invoice = document

        if not invoice.lines:
            raise DocumentGenerationError("A NF-e/NFC-e requer ao menos um item (Grupo det/prod).")

        cnf = invoice.c_nf or f"{secrets.randbelow(10**8):08d}"
        cnpj_for_key = invoice.emitente.cnpj or (invoice.emitente.cpf or "").zfill(14)
        access_key = build_access_key(
            cuf=invoice.c_uf,
            dh_emi=invoice.dh_emi,
            cnpj=cnpj_for_key,
            modelo=invoice.modelo.value,
            serie=invoice.serie,
            nnf=invoice.nnf,
            tp_emis=invoice.tp_emis,
            cnf=cnf,
        )
        if invoice.chave_acesso is not None and invoice.chave_acesso != access_key:
            raise DocumentGenerationError(
                "A chave de acesso informada não corresponde aos dados do documento: "
                f"esperado {access_key!r}, recebido {invoice.chave_acesso!r}."
            )
        cdv = access_key[-1]

        ide = _ide_block(invoice, cnf=cnf, cdv=cdv)
        emit = _emit_block(invoice)
        dest = _dest_block(invoice)
        dets = "".join(
            _det_block(
                line,
                n_item,
                omit_icms=line.icms_cst is None
                and invoice.emitente.is_contribuinte_exclusivo_ibs_cbs,
            )
            for n_item, line in enumerate(invoice.lines, start=1)
        )
        total = _icms_tot_block(invoice)
        transp = _transp_block(invoice)
        pag = _pag_block(invoice)

        inf_nfe_body = ide + emit + dest + dets + total + transp + pag + _pgto_vinc_block(invoice)
        inf_nfe = xml_element(
            "infNFe",
            inf_nfe_body,
            attrs={"Id": f"NFe{access_key}", "versao": _VERSAO},
            unsafe=True,
        )
        return f'<?xml version="1.0" encoding="UTF-8"?><NFe xmlns="{_NAMESPACE}">{inf_nfe}</NFe>'

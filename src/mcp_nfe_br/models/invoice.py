"""Brazilian invoice models — extend mcp-einvoicing-core InvoiceDocument.

NF-e (modelo 55) and NFC-e (modelo 65) share a single XSD schema family
(`http://www.portalfiscal.inf.br/nfe`, schema 4.00) and are distinguished
only by the `mod` field. Both predate and are structurally unrelated to
EN 16931 (CEN TC 434) — `mcp-nfe-br` therefore follows the non-EN16931
pathway: `BRInvoice` extends `InvoiceDocument`, not `EN16931Invoice`.

See the package's own compliance reference for the verified field-level
reference (decimal types, CNPJ/CPF formats, access-key structure, schema versions).

Field-level structure (groups `ide`, `emit`, `dest`, `det`, `total`,
`transp`, `pag`) follows `schemas/nfe/leiauteNFe_v4.00.xsd` (PL_010i_v1.03).

IBS/CBS/Imposto Seletivo (Grupo UB/W03) item and total groups are optional.
The monofásico group (`gIBSCBSMono`) and its `gMono` totals are modeled in
`mcp_nfe_br.models.monofasia`. Validation rules with a future activation date
apply from `dhEmi` onwards according to `tpAmb` (NT 2025.002 v1.62). Rule
UB12-10 (IBS/CBS group mandatory) has no production date in v1.62 and is not
enforced.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from enum import StrEnum

from mcp_einvoicing_core import InvoiceLineItem
from mcp_einvoicing_core.models import InvoiceDocument
from pydantic import BaseModel, Field, field_validator, model_validator

from mcp_nfe_br.models.monofasia import BRGrupoIBSCBSMono, BRGrupoMonoTot
from mcp_nfe_br.utils.document_ids import validate_cnpj, validate_cpf


def _decimal_or_none(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


# Production and homologação (test) activation dates of validation rules, ISO dates.
# Source: NT 2025.002-RTC v1.62, "Histórico de Alterações / Cronograma" and the notes of each rule.
_RULES_DEC_2026 = ("2026-12-14", "2026-12-07")
_RULES_MAR_2027 = ("2027-03-22", "2027-02-22")
_RULES_APR_2027 = ("2027-04-26", "2027-03-29")


class NFeModelo(StrEnum):
    """Document model code (`mod` field). Source: leiauteNFe_v4.00.xsd, TMod."""

    NFE = "55"
    NFCE = "65"


class TipoOperacao(StrEnum):
    """Operation direction (`tpNF` field): 0 = entrada, 1 = saída."""

    ENTRADA = "0"
    SAIDA = "1"


class TipoAmbiente(StrEnum):
    """Identificação do Ambiente (`tpAmb`): 1 = produção, 2 = homologação."""

    PRODUCAO = "1"
    HOMOLOGACAO = "2"


class RegimeTributario(StrEnum):
    """Código de Regime Tributário (`CRT`): 1=Simples Nacional, 2=Simples
    Nacional - excesso de sublimite de receita bruta, 3=Regime Normal."""

    SIMPLES_NACIONAL = "1"
    SIMPLES_NACIONAL_EXCESSO = "2"
    REGIME_NORMAL = "3"


class BREndereco(BaseModel):
    """Endereço (Grupo `enderEmit` / `enderDest`), `TEnderEmi`/`TEndereco`.

    `c_mun` is the IBGE municipality code (`TCodMunIBGE`, 7 digits).
    Country is implicitly Brasil (cPais=1058 / xPais=BRASIL), set by the
    generator — not modeled here.
    """

    x_lgr: str = Field(..., description="Logradouro")
    nro: str = Field(..., description="Número")
    x_cpl: str | None = Field(default=None, description="Complemento")
    x_bairro: str = Field(..., description="Bairro")
    c_mun: str = Field(..., min_length=7, max_length=7, description="Código IBGE do município")
    x_mun: str = Field(..., description="Nome do município")
    uf: str = Field(..., min_length=2, max_length=2, description="Sigla da UF")
    cep: str = Field(..., description="CEP")
    fone: str | None = Field(default=None, description="Telefone")


class BREmitente(BaseModel):
    """Emitente (Grupo `emit`).

    Exactly one of `cnpj` / `cpf` must be provided.
    """

    cnpj: str | None = Field(default=None, description="CNPJ do emitente")
    cpf: str | None = Field(default=None, description="CPF do emitente")
    x_nome: str = Field(..., description="Razão social ou nome do emitente")
    x_fant: str | None = Field(default=None, description="Nome fantasia")
    ender_emit: BREndereco = Field(..., description="Endereço do emitente")
    ie: str | None = Field(
        default=None,
        description=(
            "Inscrição Estadual do emitente (C17, 0-1). Não informar para contribuinte "
            "exclusivo do IBS/CBS (não contribuinte do ICMS): a ausência de `emit/IE` é o que "
            "o caracteriza, sujeito à verificação no CCC pela SEFAZ. [Verified locally — "
            "NFe_NT2026.007_v1.11 §2 e §4.1, produção 2026-11-16]"
        ),
    )
    ie_st: str | None = Field(default=None, description="IE do Substituto Tributário")
    im: str | None = Field(default=None, description="Inscrição Municipal")
    crt: RegimeTributario = Field(..., description="Código de Regime Tributário")
    isuf_emit: str | None = Field(
        default=None,
        min_length=8,
        max_length=9,
        description=(
            "Inscrição do emitente na Suframa (ISUFEmit). New in schema package "
            "010e_v.1.02 [Verified locally — PL_010e_v1.02, leiauteNFe_v4.00.xsd]"
        ),
    )
    tp_regime_ibscbs: str | None = Field(
        default=None,
        pattern=r"^[1-4]$",
        description=(
            "Tipo de Regime de Apuração do IBS e da CBS (C21a, NT 2026.005): 1=Simples Nacional "
            "(CRT 1 ou 2) com opção pelo regime regular; 2=Regime Normal (CRT 3) com opção "
            "pendente pelo CRT 1, sem regime regular; 3=Regime Normal com opção pendente pelo "
            "CRT 2, sem regime regular; 4=Regime Normal com opção pendente pelo Simples "
            "Nacional, com regime regular. Não informar nas demais situações. "
            "[Verified locally — NFe_NT_2026.005_v1.00_RTC_SimplesNacional.pdf]"
        ),
    )

    cpf_adicional: str | None = Field(
        default=None,
        description="CPF adicional do emitente identificado por CNPJ (C24, NT 2025.002 v1.62)",
    )
    cnpj_adicional: str | None = Field(
        default=None,
        description="CNPJ adicional do emitente identificado por CPF (C25, NT 2025.002 v1.62)",
    )
    ind_op_cn: str | None = Field(
        default=None,
        pattern=r"^[1-5]$",
        description=(
            "Tipo de operação da contranota de produtor rural (gContranotaPR/cIndOpCN, C27, "
            "NT 2025.002 v1.62). Os valores 1, 2 e 3 exigem NFref, que este pacote não gera."
        ),
    )

    @field_validator("cpf_adicional")
    @classmethod
    def check_cpf_adicional(cls, v: str | None) -> str | None:
        if v is not None and not validate_cpf(v):
            raise ValueError(f"C24-20: CPF adicional do emitente inválido: {v!r}")
        return v

    @field_validator("cnpj_adicional")
    @classmethod
    def check_cnpj_adicional(cls, v: str | None) -> str | None:
        if v is not None and not validate_cnpj(v):
            raise ValueError(f"C25-20: CNPJ adicional do emitente inválido: {v!r}")
        return v

    @model_validator(mode="after")
    def check_single_documento_adicional(self) -> BREmitente:
        """`gIdentificacaoAdicional` is a choice (`TIdentificacaoAdicional`)."""
        if self.cpf_adicional and self.cnpj_adicional:
            raise ValueError("gIdentificacaoAdicional: informar cpf_adicional ou cnpj_adicional.")
        return self

    @model_validator(mode="after")
    def check_tp_regime_ibscbs_vs_crt(self) -> BREmitente:
        """NT 2026.005 §2.1: CRT 1/2 only allows `tpRegimeIBSCBS=1`; CRT 3 only
        allows 2, 3 or 4. `[Unverified: the NT text gives these as filling
        guidance; the numbered NF-e validation rule and its cStat were not in
        the supplied pages, so no rule ID is cited]`."""
        if self.tp_regime_ibscbs is None:
            return self
        if self.crt in (
            RegimeTributario.SIMPLES_NACIONAL,
            RegimeTributario.SIMPLES_NACIONAL_EXCESSO,
        ):
            if self.tp_regime_ibscbs != "1":
                raise ValueError(
                    "emit/tpRegimeIBSCBS deve ser '1' para emitente optante pelo Simples Nacional "
                    "(CRT 1 ou 2) — NT 2026.005 §2.1."
                )
        elif self.tp_regime_ibscbs not in ("2", "3", "4"):
            raise ValueError(
                "emit/tpRegimeIBSCBS deve ser '2', '3' ou '4' para emitente do Regime Normal "
                "(CRT 3) — NT 2026.005 §2.1."
            )
        return self

    @property
    def is_contribuinte_exclusivo_ibs_cbs(self) -> bool:
        """True when `emit/IE` is not informed (NT 2026.007 §2: identified by the absence of
        the IE; the CNPJ situation and the CCC lookup are checked by the SEFAZ, not here)."""
        return not self.ie

    @model_validator(mode="after")
    def check_one_document(self) -> BREmitente:
        if bool(self.cnpj) == bool(self.cpf):
            raise ValueError("Emitente deve informar exatamente um de CNPJ ou CPF.")
        return self

    @field_validator("cnpj")
    @classmethod
    def check_cnpj(cls, v: str | None) -> str | None:
        if v is not None and not validate_cnpj(v):
            raise ValueError(f"CNPJ do emitente inválido: {v!r}")
        return v

    @field_validator("cpf")
    @classmethod
    def check_cpf(cls, v: str | None) -> str | None:
        if v is not None and not validate_cpf(v):
            raise ValueError(f"CPF do emitente inválido: {v!r}")
        return v


class BRDestinatario(BaseModel):
    """Destinatário (Grupo `dest`). Optional at the schema level (`dest`
    has `minOccurs="0"`), but emitted whenever provided.
    """

    cnpj: str | None = Field(default=None, description="CNPJ do destinatário")
    cpf: str | None = Field(default=None, description="CPF do destinatário")
    x_nome: str | None = Field(default=None, description="Razão social ou nome do destinatário")
    ender_dest: BREndereco | None = Field(default=None, description="Endereço do destinatário")
    ind_ie_dest: str = Field(
        ...,
        description="Indicador da IE do destinatário: 1=contribuinte ICMS, 2=isento, 9=não contribuinte",
    )
    ie: str | None = Field(default=None, description="Inscrição Estadual do destinatário")
    email: str | None = Field(default=None, description="E-mail do destinatário")
    c_cib_obra: str | None = Field(
        default=None,
        min_length=12,
        max_length=12,
        description="CNO ou código CIB da obra (cCIBObra, E20, NT 2025.002 v1.62)",
    )
    cpf_adicional: str | None = Field(
        default=None,
        description="CPF adicional do destinatário identificado por CNPJ (E22)",
    )
    cnpj_adicional: str | None = Field(
        default=None,
        description="CNPJ adicional do destinatário identificado por CPF (E23)",
    )

    @field_validator("cpf_adicional")
    @classmethod
    def check_cpf_adicional(cls, v: str | None) -> str | None:
        if v is not None and not validate_cpf(v):
            raise ValueError(f"E22-20: CPF adicional do destinatário inválido: {v!r}")
        return v

    @field_validator("cnpj_adicional")
    @classmethod
    def check_cnpj_adicional(cls, v: str | None) -> str | None:
        if v is not None and not validate_cnpj(v):
            raise ValueError(f"E23-20: CNPJ adicional do destinatário inválido: {v!r}")
        return v

    @model_validator(mode="after")
    def check_single_documento_adicional(self) -> BRDestinatario:
        """`gIdentificacaoAdicional` is a choice (`TIdentificacaoAdicional`)."""
        if self.cpf_adicional and self.cnpj_adicional:
            raise ValueError("gIdentificacaoAdicional: informar cpf_adicional ou cnpj_adicional.")
        return self

    @field_validator("cnpj")
    @classmethod
    def check_cnpj(cls, v: str | None) -> str | None:
        if v is not None and not validate_cnpj(v):
            raise ValueError(f"CNPJ do destinatário inválido: {v!r}")
        return v

    @field_validator("cpf")
    @classmethod
    def check_cpf(cls, v: str | None) -> str | None:
        if v is not None and not validate_cpf(v):
            raise ValueError(f"CPF do destinatário inválido: {v!r}")
        return v


class BRPagamento(BaseModel):
    """Detalhamento da forma de pagamento (Grupo `detPag`).

    `cnpj_pag` / `uf_pag` default to the emitente's CNPJ/UF in the generator
    when not provided — `[Unverified]`: NT 2025.002-RTC appears to make these
    mandatory in PL_010d; re-verify against MOC 7.0 before relying on the
    default for production submissions.
    """

    ind_pag: str | None = Field(
        default=None, description="Indicador da forma de pagamento: 0=à vista, 1=a prazo"
    )
    t_pag: str = Field(..., description="Forma de pagamento (tPag, tabela SEFAZ)")
    x_pag: str | None = Field(default=None, description="Descrição do meio de pagamento")
    v_pag: str = Field(..., description="Valor do pagamento")
    d_pag: str | None = Field(default=None, description="Data do pagamento (YYYY-MM-DD)")
    cnpj_pag: str | None = Field(default=None, description="CNPJ da credenciadora/transacional")
    uf_pag: str | None = Field(default=None, description="UF do pagamento")


class BRGrupoImpostoSeletivo(BaseModel):
    """Imposto Seletivo (Grupo UB, subgrupo IS — UB01-UB11), item-level.

    `[Verified locally]` field set against
    ``NT_2025.002_v1.50_RTC_NF-e_IBS_CBS_IS.pdf`` (table "Grupo UB", #324.01-324.11).
    Rule UB12-10 (IBS/CBS group mandatory) has no production date in NT
    2025.002 v1.62 and is not enforced.
    """

    cst_is: str | None = Field(
        default=None, description="Código de Situação Tributária do Imposto Seletivo (UB02)"
    )
    c_class_trib_is: str | None = Field(
        default=None, description="Código de Classificação Tributária do Imposto Seletivo (UB03)"
    )
    v_bc_is: str | None = Field(
        default=None, description="Valor da Base de Cálculo do Imposto Seletivo (UB05)"
    )
    p_is: str | None = Field(default=None, description="Alíquota do Imposto Seletivo, % (UB06)")
    p_is_espec: str | None = Field(
        default=None,
        description="Alíquota específica por unidade de medida, adRemIS (UB07)",
    )
    u_trib: str | None = Field(
        default=None, min_length=1, max_length=6, description="Unidade tributável do IS (UB09)"
    )
    q_trib: str | None = Field(default=None, description="Quantidade tributável do IS (UB10)")
    v_is: str | None = Field(default=None, description="Valor do Imposto Seletivo (UB11)")


class BRGrupoIBSUF(BaseModel):
    """IBS de competência da UF (Grupo UB, subgrupo gIBSUF — UB17-UB35).

    Only the rate/value pair is modeled; `gDif` (diferimento), `gDevTrib`
    (devolução de tributos) and `gRed` (redução de alíquota) subgroups are
    `[NEED: not modeled — out of scope for v0.3.0, see br.md "Known gaps"]`.
    """

    p_ibs_uf: str | None = Field(
        default=None, description="Alíquota do IBS de competência da UF, % (UB18)"
    )
    v_ibs_uf: str | None = Field(
        default=None, description="Valor do IBS de competência da UF (UB35)"
    )


class BRGrupoIBSMun(BaseModel):
    """IBS de competência do Município (Grupo UB, subgrupo gIBSMun — UB36-UB54).

    Only the rate/value pair is modeled; `gDif`, `gDevTrib` and `gRed`
    subgroups are `[NEED: not modeled — out of scope for v0.3.0, see br.md
    "Known gaps"]`.
    """

    p_ibs_mun: str | None = Field(
        default=None, description="Alíquota do IBS de competência do Município, % (UB37)"
    )
    v_ibs_mun: str | None = Field(
        default=None, description="Valor do IBS de competência do Município (UB54)"
    )


class BRGrupoCBS(BaseModel):
    """CBS (Grupo UB, subgrupo gCBS — UB55-UB67).

    Only the rate/value pair is modeled; `gDif`, `gDevTrib`, `gRed` and
    `gALCZFMCBS` subgroups are `[NEED: not modeled — out of scope for v0.3.0,
    see br.md "Known gaps"]`.
    """

    p_cbs: str | None = Field(default=None, description="Alíquota da CBS, % (UB56)")
    ind_transicao_408: bool = Field(
        default=False,
        description=(
            "Fornecimento na situação do art. 408 da LC 214/2025, tributado por PIS e COFINS "
            "(indTransicao408, UB56a)"
        ),
    )
    v_cbs: str | None = Field(default=None, description="Valor da CBS (UB67)")


class BRGrupoRedBC(BaseModel):
    """Redução da base de cálculo do IBS e CBS (`gRedBC`, UB16a, NT 2025.002 v1.62),
    for sales and resales of used capital goods (`indBemMovelUsado` 2 or 3)."""

    v_red_bc_ibs: str | None = Field(default=None, description="vRedBCIBS (UB16b)")
    v_red_bc_cbs: str | None = Field(default=None, description="vRedBCCBS (UB16c)")


class BRIdentProd(BaseModel):
    """Identificação do produto (`prod/identProd`, LC01, NT 2025.002 v1.62)."""

    tp_ident_prod: str | None = Field(
        default=None,
        pattern=r"^(01|02|03|04|05|90|91|99)$",
        description="Tipo da identificação: 04=IMEI (obrigatório para NCM 85171300), etc.",
    )
    c_ident_prod: list[str] = Field(
        default_factory=list, max_length=500, description="Códigos de identificação (LC03)"
    )
    ind_automotor: str | None = Field(
        default=None, pattern=r"^[01]$", description="Veículo automotor: 0=não, 1=sim (LC04)"
    )


class BRGrupoIBSCBS(BaseModel):
    """IBS/CBS (Grupo UB, subgrupo IBSCBS — UB12-UB67), item-level.

    `[Verified locally]` field set against
    ``NT_2025.002_v1.50_RTC_NF-e_IBS_CBS_IS.pdf`` (table "Grupo UB", #324.12-324.67).
    The `gTribRegular`, `gCompraGov`, `gMonoAdValorem`/monofásico, and
    `gEstornoCred` subgroups are `[NEED: not modeled — out of scope for
    v0.3.0, see br.md "Known gaps"]`.
    """

    cst: str | None = Field(
        default=None, description="Código de Situação Tributária do IBS e CBS (UB13)"
    )
    c_class_trib: str | None = Field(
        default=None, description="Código de Classificação Tributária do IBS e CBS (UB14)"
    )
    ind_doacao: str | None = Field(
        default=None,
        description="Indicador de natureza de operação de doação: '1' quando doação (UB14a)",
    )
    v_bc: str | None = Field(default=None, description="Base de cálculo do IBS e CBS (UB16)")
    g_red_bc: BRGrupoRedBC | None = Field(
        default=None, description="Redução da base de cálculo (gRedBC, UB16a)"
    )
    ibs_uf: BRGrupoIBSUF | None = Field(
        default=None, description="Grupo de informações do IBS para a UF (UB17)"
    )
    ibs_mun: BRGrupoIBSMun | None = Field(
        default=None, description="Grupo de informações do IBS para o município (UB36)"
    )
    v_ibs: str | None = Field(
        default=None,
        description="Valor do IBS, soma de vIBSUF e vIBSMun (UB54a)",
    )
    cbs: BRGrupoCBS | None = Field(default=None, description="Grupo de informações da CBS (UB55)")
    g_ibscbs_mono: BRGrupoIBSCBSMono | None = Field(
        default=None,
        description=(
            "IBS/CBS monofásico (`gIBSCBSMono`, `TMonofasia`, NT 2025.002 v1.50). Alternativo "
            "ao grupo `gIBSCBS` (vBC, IBS, CBS) no XSD: não informar os dois."
        ),
    )
    g_trib_sn: BRGrupoTribSN | None = Field(
        default=None,
        description="Composição do IBS e da CBS para o Simples Nacional (UB115a, NT 2026.005)",
    )

    @model_validator(mode="after")
    def check_mono_excludes_gibscbs(self) -> BRGrupoIBSCBS:
        """`gIBSCBS` and `gIBSCBSMono` are alternatives in the `TTribNFe` choice."""
        if self.g_ibscbs_mono is not None and any(
            v is not None
            for v in (self.v_bc, self.g_red_bc, self.ibs_uf, self.ibs_mun, self.v_ibs, self.cbs)
        ):
            raise ValueError(
                "gIBSCBSMono é alternativo ao grupo gIBSCBS: não informar v_bc, g_red_bc, ibs_uf, "
                "ibs_mun, v_ibs ou cbs junto com g_ibscbs_mono."
            )
        return self


class BRGrupoIBSSN(BaseModel):
    """IBS do Simples Nacional (Grupo UB, subgrupo gIBSSN — UB115b-UB115d, NT 2026.005)."""

    p_ibssn: str = Field(..., description="Alíquota efetiva do IBS para os optantes (UB115c)")
    v_ibssn: str = Field(..., description="Valor do IBS para os optantes do Simples (UB115d)")


class BRGrupoCBSSN(BaseModel):
    """CBS do Simples Nacional (Grupo UB, subgrupo gCBSSN — UB115e-UB115g, NT 2026.005)."""

    p_cbssn: str = Field(..., description="Alíquota efetiva da CBS para os optantes (UB115f)")
    v_cbssn: str = Field(..., description="Valor da CBS para os optantes do Simples (UB115g)")


class BRGrupoTribSN(BaseModel):
    """Composição do IBS e da CBS para o Simples Nacional (gTribSN, UB115a, NT 2026.005).

    `gIBSSN` is optional (0-1) and `gCBSSN` mandatory (1-1) per the NT layout table;
    `[Verified locally]` — NFe_NT_2026.005_v1.00_RTC_SimplesNacional.pdf and
    `DFeTiposBasicos_v1.00.xsd` (`TTribSN`) from PL_010h_v1.03."""

    g_ibssn: BRGrupoIBSSN | None = Field(default=None, description="Grupo gIBSSN (UB115b)")
    g_cbssn: BRGrupoCBSSN = Field(..., description="Grupo gCBSSN (UB115e)")


class BRGrupoTribSNTot(BaseModel):
    """Totais do IBS e da CBS para o Simples Nacional (W03, gTribSN — W59h-W59j, NT 2026.005)."""

    v_ibssn: str = Field(..., description="Valor total do IBS para os optantes do Simples (W59i)")
    v_cbssn: str = Field(..., description="Valor total da CBS para os optantes do Simples (W59j)")


class BRPgtoVinc(BaseModel):
    """Pagamento previsto vinculado ao DF-e (Grupo YC, gPgto — YC02-YC07, NT 2026.006).

    `nPag` is assigned by the generator from list order (1-based); the XSD rejects
    duplicate `nPag` and `idTransacao`. `[Verified locally]` —
    NFe_NT_2026.006_v1.01_RTC_VinculacaoPagamento.pdf, `TPgtoVinc` in PL_010h_v1.03."""

    id_transacao: str = Field(
        ..., min_length=2, max_length=35, description="Identificador da transação financeira (YC04)"
    )
    tp_meio_pgto: str = Field(
        ...,
        pattern=r"^[0-9]{2}$",
        description="Código do meio de pagamento (YC05); Tabela Nacional de Meios de Pagamento",
    )
    cnpj_receb: str = Field(
        ..., pattern=r"^[A-Z0-9]{12}[0-9]{2}$", description="CNPJ do recebedor (YC06)"
    )
    cnpj_base_psp: str = Field(
        ..., pattern=r"^[A-Z0-9]{8}$", description="CNPJ base da instituição de pagamento (YC07)"
    )


class BRGrupoIBSUFTot(BaseModel):
    """Totais do IBS da UF (Grupo W03, subgrupo gIBSUF — W37-W41), document-level."""

    v_dif: str | None = Field(
        default=None, description="Valor total do diferimento do IBS UF (W38)"
    )
    v_dev_trib: str | None = Field(
        default=None, description="Valor total de devolução de tributos do IBS UF (W39)"
    )
    v_ibs_uf: str | None = Field(default=None, description="Valor total do IBS da UF (W41)")


class BRGrupoIBSMunTot(BaseModel):
    """Totais do IBS do Município (Grupo W03, subgrupo gIBSMun — W42-W46), document-level."""

    v_dif: str | None = Field(
        default=None, description="Valor total do diferimento do IBS Municipal (W43)"
    )
    v_dev_trib: str | None = Field(
        default=None, description="Valor total de devolução de tributos do IBS Municipal (W44)"
    )
    v_ibs_mun: str | None = Field(default=None, description="Valor total do IBS do Município (W46)")


class BRGrupoIBSTot(BaseModel):
    """Totais do IBS (Grupo W03, subgrupo gIBS — W36-W49), document-level.

    `gMono` (monofasia) and `gEstornoCred` totals subgroups are `[NEED: not
    modeled — out of scope for v0.3.0, see br.md "Known gaps"]`.
    """

    ibs_uf: BRGrupoIBSUFTot | None = Field(
        default=None, description="Grupo total do IBS da UF (W37)"
    )
    ibs_mun: BRGrupoIBSMunTot | None = Field(
        default=None, description="Grupo total do IBS do Município (W42)"
    )
    v_ibs: str | None = Field(default=None, description="Valor total do IBS (W47)")
    v_cred_pres: str | None = Field(
        default=None, description="Valor total do crédito presumido do IBS (W48)"
    )
    v_cred_pres_cond_sus: str | None = Field(
        default=None,
        description="Valor total do crédito presumido do IBS em condição suspensiva (W49)",
    )


class BRGrupoCBSTot(BaseModel):
    """Totais da CBS (Grupo W03, subgrupo gCBS — W50-W56b), document-level."""

    v_dif: str | None = Field(default=None, description="Valor total do diferimento da CBS (W53)")
    v_dev_trib: str | None = Field(
        default=None, description="Valor total de devolução de tributos da CBS (W54)"
    )
    v_cbs: str | None = Field(default=None, description="Valor total da CBS (W56)")
    v_cred_pres: str | None = Field(
        default=None, description="Valor total do crédito presumido da CBS (W56a)"
    )
    v_cred_pres_cond_sus: str | None = Field(
        default=None,
        description="Valor total do crédito presumido da CBS em condição suspensiva (W56b)",
    )


class BRGrupoIBSCBSTot(BaseModel):
    """Totais da NF-e com IBS e CBS (Grupo W03, subgrupo IBSCBSTot — W34-W49), document-level.

    `[Verified locally]` field set against
    ``NT_2025.002_v1.50_RTC_NF-e_IBS_CBS_IS.pdf`` (table "Grupo W03", #355.4-355.19).
    """

    v_bc_ibscbs: str | None = Field(
        default=None, description="Valor total da BC do IBS e da CBS (W35)"
    )
    ibs: BRGrupoIBSTot | None = Field(default=None, description="Grupo total do IBS (W36)")
    cbs: BRGrupoCBSTot | None = Field(default=None, description="Grupo total da CBS (W50)")
    g_mono: BRGrupoMonoTot | None = Field(
        default=None, description="Totais do IBS/CBS monofásico (gMono, NT 2025.002 v1.50)"
    )
    g_trib_sn: BRGrupoTribSNTot | None = Field(
        default=None, description="Totais do IBS/CBS do Simples Nacional (W59h, NT 2026.005)"
    )


class BRInvoiceLine(InvoiceLineItem):
    """NF-e/NFC-e invoice line (Grupo I — Produtos e Serviços).

    Brazil has no single VAT; ``vat_rate``/``vat_exemption_code`` from
    ``InvoiceLineItem`` are not used. ICMS, IPI, PIS, and COFINS are modeled
    as separate per-line tax fields. The IBS/CBS/Imposto Seletivo fields
    introduced by NT 2025.002-RTC (Grupo UB) are `[NEED: not yet modeled —
    field-level detail pending, see br.md "Known gaps"]`.
    """

    c_prod: str = Field(..., description="Código do produto/serviço")
    c_ean: str = Field(default="SEM GTIN", description="GTIN/EAN do produto, ou 'SEM GTIN'")
    c_ean_trib: str = Field(default="SEM GTIN", description="GTIN/EAN tributável, ou 'SEM GTIN'")
    ncm: str = Field(
        ..., min_length=8, max_length=8, description="Código NCM (Nomenclatura Comum do Mercosul)"
    )
    cest: str | None = Field(
        default=None,
        min_length=7,
        max_length=7,
        description=(
            "Código Especificador da Substituição Tributária. "
            "[Unverified — mandatory status in PL_010d not yet confirmed against MOC 7.0]"
        ),
    )
    cfop: str = Field(
        ..., min_length=4, max_length=4, description="Código Fiscal de Operações e Prestações"
    )
    u_com: str = Field(..., description="Unidade comercial")
    q_com: str = Field(..., description="Quantidade comercial")
    v_un_com: str = Field(..., description="Valor unitário de comercialização")
    v_prod: str = Field(..., description="Valor total bruto do produto")
    u_trib: str = Field(..., description="Unidade tributável")
    q_trib: str = Field(..., description="Quantidade tributável")
    v_un_trib: str = Field(..., description="Valor unitário de tributação")
    ind_tot: str = Field(
        default="1", description="Indica se o valor do item entra no total da NF-e: 0=não, 1=sim"
    )
    v_un_com_liq: str | None = Field(
        default=None,
        description=(
            "Valor líquido unitário, sem tributos (I11b vUnComLiq, NT 2026.008). Informar "
            "junto com `v_prod_liq` (sequência I11a). [Verified locally — "
            "NFe_NT_2026.008_v1.01_RTC_ValorLiquido.pdf]"
        ),
    )
    v_prod_liq: str | None = Field(
        default=None,
        description="Valor líquido do produto ou serviço, sem tributos (I11c vProdLiq, NT 2026.008)",
    )
    c_ativ_sn: str | None = Field(
        default=None,
        pattern=r"^(01|02|03|04|90)$",
        description=(
            "Código de atividade do Simples Nacional (I17d cAtivSN, NT 2026.005): 01, 02, 03, "
            "04 ou 90. Somente para optante do Simples Nacional ou com opção pendente."
        ),
    )

    ind_bem_movel_usado: str | None = Field(
        default=None,
        pattern=r"^[123]$",
        description=(
            "Bem móvel usado (I17c): 1=aquisição/revenda de bem móvel usado, 2=venda de bens de "
            "capital usados, 3=revenda de bens de capital"
        ),
    )
    ident_prod: BRIdentProd | None = Field(
        default=None, description="Identificação do produto (identProd, LC01)"
    )
    v_item: str | None = Field(
        default=None,
        description="Valor total do item (det/vItem, VB01), a sua parte no total da nota",
    )

    icms_orig: str = Field(
        default="0", description="Origem da mercadoria (Torig): 0=nacional, 1-8=estrangeira/outros"
    )
    icms_cst: str | None = Field(
        default=None,
        description=(
            "Código de Situação Tributária do ICMS (CST, regime normal) ou "
            "Código de Situação da Operação no Simples Nacional (CSOSN). "
            "v0.3.0 supports CST '00'/'10'/'20'/'30'/'40'/'41'/'50'/'51'/'60'/'70'/'90' "
            "and CSOSN '101'/'102'/'103'/'201'/'202'/'203'/'300'/'500'/'900'; other "
            "codes raise DocumentGenerationError [NEED: extend coverage]."
        ),
    )
    icms_rate: str | None = Field(default=None, description="Alíquota do ICMS (%)")
    icms_amount: str | None = Field(default=None, description="Valor do ICMS")
    icms_mod_bc: str | None = Field(
        default=None,
        description=(
            "Modalidade de determinação da BC do ICMS (modBC): 0=MVA, 1=Pauta, "
            "2=Preço Tabelado, 3=Valor da Operação. Padrão '3' quando omitido."
        ),
    )
    icms_p_red_bc: str | None = Field(
        default=None,
        description="Percentual de redução da BC do ICMS (pRedBC) — CST 20/51/70.",
    )
    icms_mod_bc_st: str | None = Field(
        default=None,
        description=(
            "Modalidade de determinação da BC do ICMS ST (modBCST): 0=Preço "
            "tabelado, 1-3=Lista, 4=MVA, 5=Pauta, 6=Valor da operação. "
            "Padrão '4' (MVA) quando omitido `[Unverified]`."
        ),
    )
    icms_p_mva_st: str | None = Field(
        default=None,
        description="Percentual da Margem de Valor Agregado do ICMS ST (pMVAST).",
    )
    icms_p_red_bc_st: str | None = Field(
        default=None,
        description="Percentual de redução da BC do ICMS ST (pRedBCST).",
    )
    icms_v_bc_st: str | None = Field(default=None, description="Valor da BC do ICMS ST (vBCST).")
    icms_p_icms_st: str | None = Field(default=None, description="Alíquota do ICMS ST (pICMSST).")
    icms_v_icms_st: str | None = Field(default=None, description="Valor do ICMS ST (vICMSST).")
    icms_v_bc_st_ret: str | None = Field(
        default=None,
        description=(
            "Valor da BC do ICMS ST retido anteriormente (vBCSTRet) — CST 60 / CSOSN 500."
        ),
    )
    icms_p_st: str | None = Field(
        default=None,
        description=("Alíquota suportada pelo consumidor final (pST) — CST 60 / CSOSN 500."),
    )
    icms_v_icms_subst: str | None = Field(
        default=None,
        description=(
            "Valor do ICMS próprio do substituto cobrado em operação anterior "
            "(vICMSSubstituto) — CST 60 / CSOSN 500."
        ),
    )
    icms_v_icms_st_ret: str | None = Field(
        default=None,
        description=("Valor do ICMS ST retido anteriormente (vICMSSTRet) — CST 60 / CSOSN 500."),
    )
    icms_p_cred_sn: str | None = Field(
        default=None,
        description=(
            "Alíquota aplicável de cálculo do crédito do Simples Nacional "
            "(pCredSN) — CSOSN 101/201."
        ),
    )
    icms_v_cred_icms_sn: str | None = Field(
        default=None,
        description=("Valor do crédito do ICMS do Simples Nacional (vCredICMSSN) — CSOSN 101/201."),
    )
    ipi_cst: str | None = Field(default=None, description="Código de Situação Tributária do IPI")
    ipi_rate: str | None = Field(default=None, description="Alíquota do IPI (%)")
    ipi_amount: str | None = Field(default=None, description="Valor do IPI")
    pis_cst: str | None = Field(default=None, description="Código de Situação Tributária do PIS")
    pis_amount: str | None = Field(default=None, description="Valor do PIS")
    cofins_cst: str | None = Field(
        default=None, description="Código de Situação Tributária do COFINS"
    )
    cofins_amount: str | None = Field(default=None, description="Valor do COFINS")

    imposto_seletivo: BRGrupoImpostoSeletivo | None = Field(
        default=None, description="Informações do Imposto Seletivo (Grupo UB, subgrupo IS)"
    )
    ibs_cbs: BRGrupoIBSCBS | None = Field(
        default=None,
        description="Informações do IBS e da CBS (Grupo UB, subgrupo IBSCBS)",
    )


class BRInvoice(InvoiceDocument):
    """NF-e / NFC-e document (Grupo B — Identificação da Nota Fiscal eletrônica).

    Extends ``InvoiceDocument`` with the fields required by the NF-e/NFC-e
    schema 4.00 that have no EN 16931 equivalent: document model (55/65),
    series, access key, operation nature/direction, and the `ide`/`emit`/
    `dest`/`total`/`transp`/`pag` groups.
    """

    modelo: NFeModelo = Field(
        ..., description="Modelo do documento fiscal: 55 (NF-e) ou 65 (NFC-e)"
    )
    serie: str = Field(..., max_length=3, description="Série do documento fiscal")
    nnf: str = Field(..., description="Número do documento fiscal (nNF)")
    chave_acesso: str | None = Field(
        default=None,
        min_length=44,
        max_length=44,
        description=(
            "Chave de acesso (44 caracteres). Sob PL_010d (NT 2026.004, "
            "vigente a partir de 2026-07-01) o segmento do CNPJ torna-se "
            "alfanumérico — ver br.md. Se informada, é verificada (não "
            "confiada) contra os dados do documento."
        ),
    )

    @field_validator("chave_acesso", mode="after")
    @classmethod
    def check_chave_acesso_format(cls, v: str | None) -> str | None:
        import re

        if v is None:
            return v
        # PL_010d structure: 6 digits (cUF+AAMM) + 14 alphanumeric uppercase (CNPJ) +
        # 24 digits (mod+serie+nNF+tpEmis+cNF+cDV).
        # [Unverified — element names per NT 2026.004 v1.01; verify before 2026-07-01 cutover]
        chave_re = re.compile(r"^[0-9]{6}[0-9A-Z]{14}[0-9]{24}$")
        if not chave_re.match(v):
            raise ValueError(
                f"Chave de acesso fora do formato PL_010d (6 dígitos + 14 CNPJ alfanumérico "
                f"+ 24 dígitos): {v!r}"
            )
        return v

    natureza_operacao: str = Field(..., description="Natureza da Operação")
    tipo_operacao: TipoOperacao = Field(..., description="Tipo de Operação: 0=entrada, 1=saída")
    protocolo_autorizacao: str | None = Field(
        default=None, description="Protocolo de autorização de uso retornado pela SEFAZ"
    )

    # Grupo ide
    c_uf: str = Field(..., min_length=2, max_length=2, description="Código IBGE da UF do emitente")
    c_nf: str | None = Field(
        default=None,
        min_length=8,
        max_length=8,
        description="Código numérico aleatório (cNF). Gerado automaticamente se omitido.",
    )
    dh_emi: str = Field(..., description="Data e hora de emissão, com fuso horário (ISO 8601)")
    id_dest: str = Field(
        ..., description="Identificador de local de destino: 1=interna, 2=interestadual, 3=exterior"
    )
    c_mun_fg: str = Field(
        ..., min_length=7, max_length=7, description="Código IBGE do município do fato gerador"
    )
    tp_imp: str = Field(
        default="1",
        description=(
            "Formato de impressão do DANFE (tpImp): 0=sem DANFE, 1=retrato, 2=paisagem, "
            "3=simplificado, 4=NFC-e, 5=NFC-e em mensagem eletrônica, "
            "6=DANFE Simplificado Tipo 2 (NT 2026.002 v1.00)"
        ),
    )
    tp_emis: str = Field(
        default="1",
        description=(
            "Forma de emissão (tpEmis): 1=normal; 9=contingência off-line da NFC-e e da "
            "NF-e com DANFE Simplificado Tipo 2 (redefinido por NT 2026.002 v1.00)"
        ),
    )
    tp_amb: TipoAmbiente = Field(
        ..., description="Identificação do Ambiente: 1=produção, 2=homologação"
    )
    fin_nfe: str = Field(default="1", description="Finalidade de emissão: 1=normal")
    ind_final: str = Field(..., description="Indica operação com consumidor final: 0=não, 1=sim")
    ind_pres: str = Field(
        ...,
        description=(
            "Indicador de presença do comprador no estabelecimento; 4=operações não "
            "presenciais com NFC-e e NF-e com DANFE Simplificado Tipo 2, com entrega "
            "(redefinido por NT 2026.002 v1.00)"
        ),
    )
    c_ind_op: str | None = Field(
        default=None,
        min_length=6,
        max_length=6,
        description=(
            "Código indicador do local da operação de fornecimento (cIndOp), IBGE "
            "municipality code. New in schema package 010e_v.1.02 "
            "[Verified locally — PL_010e_v1.02, leiauteNFe_v4.00.xsd]"
        ),
    )
    proc_emi: str = Field(
        default="0", description="Processo de emissão: 0=aplicativo do contribuinte"
    )
    ver_proc: str = Field(default="mcp-nfe-br", description="Versão do processo de emissão")

    # Grupo emit / dest
    emitente: BREmitente = Field(..., description="Dados do emitente (Grupo emit)")
    destinatario: BRDestinatario | None = Field(
        default=None, description="Dados do destinatário (Grupo dest)"
    )

    # Grupo transp / pag
    mod_frete: str = Field(default="9", description="Modalidade do frete (modFrete): 9=sem frete")
    pagamentos: list[BRPagamento] = Field(
        ..., min_length=1, description="Formas de pagamento (Grupo pag/detPag)"
    )

    lines: list[BRInvoiceLine] = Field(default_factory=list, min_length=1)  # type: ignore[assignment]

    # Grupo W03 — Total da NF-e com IBS / CBS / IS (NT 2025.002-RTC)
    v_is_tot: str | None = Field(
        default=None, description="Total do Imposto Seletivo, soma dos vIS dos itens (W33)"
    )
    ibscbs_tot: BRGrupoIBSCBSTot | None = Field(
        default=None, description="Totais da NF-e com IBS e CBS (W34)"
    )
    v_prod_liq_tot: str | None = Field(
        default=None,
        description=(
            "Valor total líquido dos produtos ou serviços, sem tributos (W01a vProdLiqTot, "
            "NT 2026.008): soma dos `v_prod_liq` dos itens."
        ),
    )
    g_pgto_vinc: list[BRPgtoVinc] = Field(
        default_factory=list,
        max_length=99,
        description=(
            "Vinculação com a transação de pagamento do DF-e (Grupo YC gPgtoVinc, NT 2026.006, "
            "split payment). Informar quando a transação de pagamento foi iniciada antes da "
            "emissão do DF-e."
        ),
    )
    v_nf_tot: str | None = Field(
        default=None,
        description=(
            "Valor total da NF-e considerando os impostos por fora IBS, CBS e "
            "IS (W60). Regras W60-05 e W60-10 (NT 2025.002 v1.62) verificadas a partir "
            "de 2027-04-26 (produção) e 2027-03-29 (homologação)."
        ),
    )

    @model_validator(mode="after")
    def check_modelo_requirements(self) -> BRInvoice:
        if self.modelo == NFeModelo.NFCE and not self.pagamentos:
            raise ValueError("NFC-e (modelo 65) requer ao menos um elemento <detPag>.")
        return self

    @model_validator(mode="after")
    def check_contribuinte_exclusivo_ibs_cbs(self) -> BRInvoice:
        """NT 2026.007 v1.11: stateless rules for an emitter without `emit/IE`
        (contribuinte exclusivo do IBS/CBS). `[Verified locally —
        NFe_NT2026.007_v1.11 - Emissão NF-e sem IE.pdf]`:

        - C17-42 (cStat 156): NFC-e (modelo 65) is forbidden (the NT lifts it from 2033);
        - C17-43 (157): the emitter must be identified by CNPJ;
        - C18-50 (158): `emit/IEST` is forbidden;
        - N01-10 (161): no ICMS group, except `finNFe=4` (devolução) and, since NT 2026.007
          v1.12 (production 2027-01-18), imports (CFOP starting with "3");
        - UB12-11 (162): every item must carry the IBS/CBS group.

        Not checked here (stateful or table-driven, SEFAZ-side): CCC/LCC-RFB lookups
        (1C17-02/04, 12C02-*), the CFOP table with `indExcIBSCBS` (I08-191), and the
        `tpNFCredito=03` exception, since `tpNFCredito` is not modeled."""
        emit = self.emitente
        if not emit.is_contribuinte_exclusivo_ibs_cbs:
            return self
        if self.modelo == NFeModelo.NFCE:
            raise ValueError(
                "C17-42: NFC-e (modelo 65) não pode ser emitida por contribuinte exclusivo do "
                "IBS/CBS (emit/IE não informada)."
            )
        if not emit.cnpj:
            raise ValueError(
                "C17-43: obrigatório informar o CNPJ do emitente para contribuinte exclusivo do "
                "IBS/CBS (emit/IE não informada)."
            )
        if emit.ie_st:
            raise ValueError(
                "C18-50: proibido informar a IEST para contribuinte exclusivo do IBS/CBS."
            )
        for n, line in enumerate(self.lines, start=1):
            if line.ibs_cbs is None:
                raise ValueError(
                    f"UB12-11: grupo IBS/CBS obrigatório para contribuinte exclusivo do IBS/CBS "
                    f"(item {n})."
                )
            if self.fin_nfe != "4" and not line.cfop.startswith("3") and line.icms_cst is not None:
                raise ValueError(
                    f"N01-10: proibido informar ICMS para contribuinte exclusivo do IBS/CBS "
                    f"(item {n}), exceto finNFe=4 ou importação (CFOP 3.xxx)."
                )
        return self

    @model_validator(mode="after")
    def check_valor_liquido(self) -> BRInvoice:
        """NT 2026.008: `vUnComLiq`/`vProdLiq` come as a pair (I11a); I11c-20 (cStat 1279)
        `vProdLiq = vUnComLiq x qCom` within 0.01 when `finNFe=1`; W01a-10 (1282)
        `vProdLiqTot` required when any item has `vProdLiq`; W01a-20 (1283) equals the sum."""
        liq_items = [ln for ln in self.lines if ln.v_prod_liq is not None]
        for ln in self.lines:
            if (ln.v_prod_liq is None) != (ln.v_un_com_liq is None):
                raise ValueError(
                    "vUnComLiq e vProdLiq devem ser informados em conjunto (I11a) — NT 2026.008."
                )
        try:
            if self.fin_nfe == "1":
                for ln in liq_items:
                    expected = Decimal(ln.v_un_com_liq or "0") * Decimal(ln.q_com)
                    if abs(Decimal(ln.v_prod_liq or "0") - expected) > Decimal("0.01"):
                        raise ValueError(
                            "vProdLiq difere de vUnComLiq x qCom (tolerância 0,01) — "
                            "NT 2026.008 I11c-20 (cStat 1279)."
                        )
            if liq_items and self.v_prod_liq_tot is None:
                raise ValueError(
                    "vProdLiqTot não informado, mas há item com vProdLiq — NT 2026.008 W01a-10 "
                    "(cStat 1282)."
                )
            if self.v_prod_liq_tot is not None and liq_items:
                total = sum((Decimal(ln.v_prod_liq or "0") for ln in liq_items), Decimal("0"))
                if Decimal(self.v_prod_liq_tot) != total:
                    raise ValueError(
                        f"vProdLiqTot ({self.v_prod_liq_tot}) difere do somatório dos itens "
                        f"({total}) — NT 2026.008 W01a-20 (cStat 1283)."
                    )
        except InvalidOperation:
            return self
        return self

    @model_validator(mode="after")
    def check_trib_sn_totals(self) -> BRInvoice:
        """NT 2026.005 W59h-10/20 (cStat 1275/1276), W59i-10 (1277), W59j-10 (1284):
        `total/IBSCBSTot/gTribSN` is informed exactly when at least one item carries
        `gTribSN`, and its `vIBSSN`/`vCBSSN` equal the sums over the items."""
        sn_items = [
            ln.ibs_cbs.g_trib_sn for ln in self.lines if ln.ibs_cbs and ln.ibs_cbs.g_trib_sn
        ]
        tot = self.ibscbs_tot.g_trib_sn if self.ibscbs_tot else None
        if sn_items and tot is None:
            raise ValueError(
                "Grupo de totais gTribSN não informado, mas há item com gTribSN — "
                "NT 2026.005 W59h-10 (cStat 1275)."
            )
        if tot is not None and not sn_items:
            raise ValueError(
                "Grupo de totais gTribSN informado indevidamente: nenhum item possui gTribSN — "
                "NT 2026.005 W59h-20 (cStat 1276)."
            )
        if tot is None:
            return self
        try:
            v_ibs = sum((Decimal(g.g_ibssn.v_ibssn) for g in sn_items if g.g_ibssn), Decimal("0"))
            v_cbs = sum((Decimal(g.g_cbssn.v_cbssn) for g in sn_items), Decimal("0"))
            if Decimal(tot.v_ibssn) != v_ibs:
                raise ValueError(
                    f"Total do IBS do Simples Nacional ({tot.v_ibssn}) difere da soma dos itens "
                    f"({v_ibs}) — NT 2026.005 W59i-10 (cStat 1277)."
                )
            if Decimal(tot.v_cbssn) != v_cbs:
                raise ValueError(
                    f"Total da CBS do Simples Nacional ({tot.v_cbssn}) difere da soma dos itens "
                    f"({v_cbs}) — NT 2026.005 W59j-10 (cStat 1284)."
                )
        except InvalidOperation:
            return self
        return self

    def _rules_active(self, dates: tuple[str, str]) -> bool:
        """True when rules with these (production, homologação) dates apply to `dh_emi`."""
        producao, homologacao = dates
        start = producao if self.tp_amb == TipoAmbiente.PRODUCAO else homologacao
        return self.dh_emi[:10] >= start

    @model_validator(mode="after")
    def check_rules_identificacao_2027(self) -> BRInvoice:
        """NT 2025.002 v1.62 rules of 22/03/2027: C24-10, C25-10, C26-10, C26-20, C27-10,
        E22-10, E23-10. C27-20 needs the referenced NF-e and is not checked."""
        if not self._rules_active(_RULES_MAR_2027):
            return self
        emit, dest = self.emitente, self.destinatario
        if emit.cpf and emit.cpf_adicional:
            raise ValueError("C24-10: CPF adicional informado para emitente identificado por CPF.")
        if emit.cnpj and emit.cnpj_adicional:
            raise ValueError(
                "C25-10: CNPJ adicional informado para emitente identificado por CNPJ."
            )
        if dest and dest.cpf and dest.cpf_adicional:
            raise ValueError(
                "E22-10: CPF adicional informado para destinatário identificado por CPF."
            )
        if dest and dest.cnpj and dest.cnpj_adicional:
            raise ValueError(
                "E23-10: CNPJ adicional informado para destinatário identificado por CNPJ."
            )
        if emit.ind_op_cn is not None:
            if self.modelo == NFeModelo.NFCE:
                raise ValueError("C26-10: gContranotaPR não é permitido na NFC-e.")
            if self.tipo_operacao != TipoOperacao.ENTRADA or self.fin_nfe != "1":
                raise ValueError("C26-20: gContranotaPR exige tpNF=0 e finNFe=1.")
            if emit.ind_op_cn in ("1", "2", "3"):
                raise ValueError(
                    "C27-10: cIndOpCN 1, 2 ou 3 exige NF-e referenciada (NFref), que este pacote "
                    "não gera."
                )
        return self

    @model_validator(mode="after")
    def check_rules_bem_usado(self) -> BRInvoice:
        """UB16a-10 (14/12/2026); UB16a-20, UB16a-30, UB16b-10, UB16c-10 (22/03/2027);
        I17c-10 (26/04/2027), NT 2025.002 v1.62."""
        for n, line in enumerate(self.lines, start=1):
            used = line.ind_bem_movel_usado
            if (
                used is not None
                and self.modelo == NFeModelo.NFCE
                and self._rules_active(_RULES_APR_2027)
            ):
                raise ValueError(f"I17c-10: indBemMovelUsado não permitido na NFC-e (item {n}).")
            group = line.ibs_cbs
            if group is None:
                continue
            red = group.g_red_bc
            if red is not None and used not in ("2", "3") and self._rules_active(_RULES_DEC_2026):
                raise ValueError(f"UB16a-10: gRedBC exige indBemMovelUsado 2 ou 3 (item {n}).")
            if not self._rules_active(_RULES_MAR_2027):
                continue
            has_gibscbs = group.v_bc is not None
            if used in ("2", "3") and has_gibscbs and red is None:
                raise ValueError(f"UB16a-20: gRedBC não informado (item {n}).")
            if red is None:
                continue
            if red.v_red_bc_ibs is None and red.v_red_bc_cbs is None:
                raise ValueError(f"UB16a-30: gRedBC sem vRedBCIBS nem vRedBCCBS (item {n}).")
            v_bc = _decimal_or_none(group.v_bc)
            for rule, value in (("UB16b-10", red.v_red_bc_ibs), ("UB16c-10", red.v_red_bc_cbs)):
                reduction = _decimal_or_none(value)
                if v_bc is not None and reduction is not None and reduction > v_bc:
                    raise ValueError(f"{rule}: redução maior que vBC (item {n}).")
        return self

    @model_validator(mode="after")
    def check_rules_transicao_408(self) -> BRInvoice:
        """UB56a-10 and UB56a-20 (22/03/2027), NT 2025.002 v1.62."""
        if not self._rules_active(_RULES_MAR_2027):
            return self
        for n, line in enumerate(self.lines, start=1):
            cbs = line.ibs_cbs.cbs if line.ibs_cbs else None
            if cbs is None or not cbs.ind_transicao_408:
                continue
            if self.modelo == NFeModelo.NFCE:
                raise ValueError(f"UB56a-10: indTransicao408 não permitido na NFC-e (item {n}).")
            if self.fin_nfe not in ("1", "2"):
                raise ValueError(f"UB56a-20: indTransicao408 exige finNFe 1 ou 2 (item {n}).")
        return self

    @model_validator(mode="after")
    def check_rules_totais_item(self) -> BRInvoice:
        """VB01-05, W60-05, W60-10 (production 26/04/2027, homologação 29/03/2027) and
        UB12-05 (homologação 29/03/2027 only: production is "implementação futura")."""
        if not self._rules_active(_RULES_APR_2027):
            return self
        if (
            self.tp_amb == TipoAmbiente.HOMOLOGACAO
            and self.fin_nfe == "3"
            and any(line.ibs_cbs is not None for line in self.lines)
        ):
            raise ValueError("UB12-05: grupo IBSCBS não permitido em NF-e de ajuste (finNFe=3).")
        for n, line in enumerate(self.lines, start=1):
            if line.ibs_cbs is not None and line.ibs_cbs.v_bc is not None and line.v_item is None:
                raise ValueError(f"VB01-05: vItem obrigatório quando há gIBSCBS (item {n}).")
        if self.ibscbs_tot is not None and self.v_nf_tot is None:
            raise ValueError("W60-05: vNFTot obrigatório quando há IBSCBSTot.")
        total = _decimal_or_none(self.v_nf_tot)
        items = [_decimal_or_none(line.v_item) for line in self.lines]
        if total is not None and all(item is not None for item in items):
            if total != sum((item for item in items if item is not None), Decimal("0")):
                raise ValueError("W60-10: vNFTot difere da soma de vItem dos itens.")
        return self

    @model_validator(mode="after")
    def check_g_pgto_vinc_unique(self) -> BRInvoice:
        """NT 2026.006 YC04-20: `idTransacao` must not repeat (enforced by the XSD)."""
        ids = [p.id_transacao for p in self.g_pgto_vinc]
        if len(ids) != len(set(ids)):
            raise ValueError("idTransacao duplicado em gPgtoVinc — NT 2026.006 YC04-20.")
        return self

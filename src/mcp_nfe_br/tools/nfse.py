"""NFS-e Nacional (ADN) generation, validation, and signing tools.

Transmission, consultation, and cancellation are not provided.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp_einvoicing_core.exceptions import EInvoicingError
from mcp_einvoicing_core.xml_utils import resolve_xml_input

from mcp_nfe_br.models.nfse import NFSeDocument
from mcp_nfe_br.standards.nfse_generator import NFSeGenerator
from mcp_nfe_br.standards.nfse_signer import build_nfse_signer
from mcp_nfe_br.validators.nfse_xsd import NFSeXSDValidator


def br__generate_nfse(
    dps: Annotated[
        dict[str, Any],
        "DPS data matching the NFSeDocument schema (NFS-e Nacional, layout 1.02 or 1.01)",
    ],
) -> dict[str, object]:
    """Gerar um DPS não assinado para NFS-e Nacional, leiaute 1.02 (padrão) ou 1.01.

    O DPS (Declaração de Prestação de Serviços) gerado não contém
    ``<Signature>`` — assine-o com ``br__sign_nfse``. Este pacote não
    transmite o DPS.

    Returns a dict with:
    - ``xml``: the generated unsigned DPS XML string
    - ``dps_id``: the 45-character DPS Id (``infDPS Id`` attribute)
    - ``warnings``: list of non-fatal notices
    """
    try:
        document = NFSeDocument.model_validate(dps)
    except Exception as exc:
        return {"error": f"Erro na validação do modelo NFSeDocument: {exc}"}

    try:
        xml_string = NFSeGenerator().generate(document)
    except Exception as exc:
        return {"error": str(exc)}

    dps_id = xml_string.split('Id="DPS', 1)[1].split('"', 1)[0]
    dps_id = "DPS" + dps_id

    warnings: list[str] = [
        "DPS não assinado — use br__sign_nfse com um certificado ICP-Brasil A1.",
        "Este pacote não transmite o DPS: envie-o por outro meio.",
        (
            "[Unverified] O algoritmo de assinatura da NFS-e Nacional não foi verificado: "
            "br__sign_nfse usa RSA-SHA1. Confirme no manual oficial antes de usar em produção."
        ),
    ]

    if document.versao == "1.01":
        warnings.append(
            "Leiaute 1.01: o manual do ADN v3.0 (2026-12-14) informa operação paralela "
            "das versões 1.01 e 1.02, sem data de encerramento."
        )
    elif document.ibscbs is None:
        warnings.append(
            "DPS sem grupo IBSCBS: o Anexo I exige o IBS/CBS quando há tributação "
            "(para optantes do Simples Nacional, a partir de 2027)."
        )

    return {"xml": xml_string, "dps_id": dps_id, "warnings": warnings}


def br__validate_nfse_xml(
    xml_content: Annotated[
        str | None, "XML DPS ou NFSe como string. Informe xml_content ou xml_base64."
    ] = None,
    xml_base64: Annotated[str | None, "XML DPS ou NFSe codificado em base64."] = None,
) -> dict[str, object]:
    """Validar um DPS ou NFSe contra o XSD do leiaute indicado em ``versao``.

    Seleciona o schema pelo elemento raiz e pelo atributo ``versao``:
    - ``<DPS>`` → ``DPS_v1.02.xsd`` ou ``DPS_v1.01.xsd`` (``<Signature>`` opcional)
    - ``<NFSe>`` → ``NFSe_v1.02.xsd`` ou ``NFSe_v1.01.xsd`` (``<Signature>`` obrigatória)

    Returns a dict with ``valid``, ``errors``, ``warnings``, and ``schema_version``.
    """
    try:
        xml_bytes = resolve_xml_input(xml_content, xml_base64)
    except (ValueError, EInvoicingError) as exc:
        return {"valid": False, "errors": [str(exc)]}

    return NFSeXSDValidator().validate(xml_bytes).to_dict()


def br__sign_nfse(
    cert_path: Annotated[str, "Caminho local para o certificado ICP-Brasil A1 (.p12/.pfx)"],
    xml_content: Annotated[
        str | None,
        "DPS não assinado (saída de br__generate_nfse). Informe xml_content ou xml_base64.",
    ] = None,
    xml_base64: Annotated[str | None, "DPS não assinado codificado em base64."] = None,
    cert_password: Annotated[str | None, "Senha do certificado A1, se houver"] = None,
) -> dict[str, object]:
    """Aplicar assinatura XML-DSig ICP-Brasil ao DPS da NFS-e Nacional.

    Assina o elemento ``<infDPS>`` com enveloped ``Signature`` adicionada
    como último filho de ``<DPS>``, usando
    ``mcp_nfe_br.standards.nfse_signer.build_nfse_signer``.

    Algoritmo: RSA-SHA1 (padrão XMLDSigSigner).
    `[Unverified para NFS-e Nacional — confirme no manual ADN antes de usar em produção.]`

    Somente certificados A1 (PKCS#12 em arquivo) são suportados.
    A3 (hardware token/HSM) não é suportado.

    Returns a dict with ``xml`` (the signed DPS) or ``error``.
    """
    try:
        xml_bytes = resolve_xml_input(xml_content, xml_base64)
    except (ValueError, EInvoicingError) as exc:
        return {"error": str(exc)}

    signer = build_nfse_signer(cert_path, cert_password)
    try:
        signed_xml = signer.sign(xml_bytes)
    except (ImportError, ValueError, OSError) as exc:
        return {"error": str(exc)}

    return {"xml": signed_xml.decode("utf-8")}

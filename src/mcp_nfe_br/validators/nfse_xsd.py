"""XSD validation for NFS-e Nacional (ADN) DPS and NFSe documents.

Layouts 1.02 (NT 009, XSD package 2026-12-08) and 1.01 (2026-02-09) are bundled
under ``mcp_nfe_br/schemas/nfse/``:

- ``DPS_v1.0x.xsd``: the Declaração de Prestação de Serviços submitted by the
  contributor. ``<Signature>`` is optional, so unsigned and signed DPS validate.
- ``NFSe_v1.0x.xsd``: the NFS-e returned after processing. ``<Signature>`` is
  mandatory.

The schema is selected from the root element name and its ``versao`` attribute.
A missing or unknown ``versao`` is checked against layout 1.02.

Namespace: ``http://www.sped.fazenda.gov.br/nfse``
"""

from __future__ import annotations

import importlib.resources

from lxml import etree
from mcp_einvoicing_core import BaseDocumentValidator, DocumentValidationResult
from mcp_einvoicing_core.xml_utils import safe_fromstring, safe_parser

_SCHEMA_PACKAGE = "mcp_nfe_br.schemas.nfse"
_DEFAULT_VERSION = "1.02"
_PACKAGE_DATES = {"1.02": "2026-12-08", "1.01": "2026-02-09"}


def _schema_label(root: str, versao: str) -> str:
    return f"NFS-e Nacional {root} v{versao} (ADN, {_PACKAGE_DATES[versao]})"


_NFSE_NAMESPACE = "http://www.sped.fazenda.gov.br/nfse"
_ROOT_TAG_DPS = f"{{{_NFSE_NAMESPACE}}}DPS"
_ROOT_TAG_NFSE = f"{{{_NFSE_NAMESPACE}}}NFSe"


def _load_schema(schema_file: str) -> etree.XMLSchema:
    schema_dir = importlib.resources.files(_SCHEMA_PACKAGE)
    schema_path = schema_dir / schema_file
    with importlib.resources.as_file(schema_path) as path:
        return etree.XMLSchema(etree.parse(str(path), safe_parser(load_dtd=True)))


class NFSeXSDValidator(BaseDocumentValidator):
    """Validates NFS-e Nacional DPS or NFSe XML against the bundled XSDs.

    Selects the schema from the root element (``DPS`` or ``NFSe``) and its
    ``versao`` attribute (``1.02`` or ``1.01``).
    """

    def __init__(self) -> None:
        self._schemas: dict[tuple[str, str], etree.XMLSchema] = {}

    def _schema(self, root: str, versao: str) -> etree.XMLSchema:
        if (root, versao) not in self._schemas:
            self._schemas[root, versao] = _load_schema(f"{root}_v{versao}.xsd")
        return self._schemas[root, versao]

    def get_schema_version(self) -> str:
        return _schema_label("DPS", _DEFAULT_VERSION)

    def get_schema_path(self) -> str | None:
        schema_dir = importlib.resources.files(_SCHEMA_PACKAGE)
        return str(schema_dir / f"DPS_v{_DEFAULT_VERSION}.xsd")

    def validate(self, document_content: str | bytes) -> DocumentValidationResult:
        if isinstance(document_content, str):
            document_content = document_content.encode("utf-8")

        try:
            doc = safe_fromstring(document_content)
        except etree.XMLSyntaxError as exc:
            return DocumentValidationResult(
                valid=False,
                errors=[f"XML malformado: {exc}"],
                metadata={"schema_version": self.get_schema_version()},
            )
        except ValueError as exc:
            return DocumentValidationResult(
                valid=False,
                errors=[str(exc)],
                metadata={"schema_version": self.get_schema_version()},
            )

        root_tag = doc.tag
        if root_tag == _ROOT_TAG_DPS:
            root = "DPS"
        elif root_tag == _ROOT_TAG_NFSE:
            root = "NFSe"
        else:
            return DocumentValidationResult(
                valid=False,
                errors=[
                    f"Elemento raiz inesperado: {root_tag!r}. "
                    f"Esperado '{_ROOT_TAG_DPS}' (DPS) ou '{_ROOT_TAG_NFSE}' (NFSe)."
                ],
                metadata={"schema_version": self.get_schema_version()},
            )

        versao = doc.get("versao", "")
        if versao not in _PACKAGE_DATES:
            versao = _DEFAULT_VERSION
        schema = self._schema(root, versao)
        schema_version = _schema_label(root, versao)

        if schema.validate(doc):
            return DocumentValidationResult(
                valid=True,
                metadata={"schema_version": schema_version},
            )

        errors = [str(err) for err in schema.error_log]
        return DocumentValidationResult(
            valid=False,
            errors=errors,
            metadata={"schema_version": schema_version},
        )

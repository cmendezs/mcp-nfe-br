# mcp-nfe-br 🇧🇷

[English](README.md) | [Portugues (Brasil)](README.pt-BR.md)

<!-- mcp-name: io.github.cmendezs/mcp-nfe-br -->

[![PyPI version](https://badge.fury.io/py/mcp-nfe-br.svg)](https://badge.fury.io/py/mcp-nfe-br)
[![Python](https://img.shields.io/pypi/pyversions/mcp-nfe-br.svg)](https://pypi.org/project/mcp-nfe-br/)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)

---

## Introdução

`mcp-nfe-br` é um servidor [MCP (Model Context Protocol)](https://modelcontextprotocol.io) que fornece ferramentas para a emissão e validação de documentos fiscais eletrônicos brasileiros: **NF-e (modelo 55)**, **NFC-e (modelo 65)**, **NFS-e Nacional** (ADN) e **CT-e (modelo 57)**. Este servidor faz parte da família `mcp-einvoicing-*` / `mcp-*-*`, construída sobre [`mcp-einvoicing-core`](https://github.com/cmendezs/mcp-einvoicing-core), que fornece o modelo de dados base, utilitários HTTP/OAuth2, e a infraestrutura comum de servidores MCP.

**Status atual (v0.15.0):** geração, assinatura ICP-Brasil, validação XSD e submissão gated à SEFAZ estão implementadas para NF-e/NFC-e (modelo 55/65, schema 4.00), além da geração, assinatura e validação de NFS-e Nacional (leiautes 1.02 e 1.01). A transmissão de NFS-e não é oferecida. NF-e/NFC-e agora também cobre o delta do schema `010e_v.1.02` (DANFE Simplificado Tipo 2 — `tpImp=6`, `cIndOp`, `ISUFEmit`, e o grupo de mensagens de alerta na resposta da SEFAZ) e `emit/IE` opcional para contribuintes exclusivos de IBS/CBS (NT 2026.007). O schema de NF-e embutido é o `PL_010i_v1.03` (NT 2025.002 v1.62). A cobertura de **CT-e (modelo 57)** — geração, assinatura, validação e submissão de eventos SEFAZ (cancelamento, Carta de Correção) — começou na v0.6.0. O escopo v1 é intencionalmente restrito: **apenas modal rodoviário**, **apenas ICMS CST 00**, e **nenhuma tabela de endpoints de webservice CT-e embutida/verificada** (toda chamada SEFAZ CT-e exige `endpoint_override` explícito). Veja a seção "Ferramentas CT-e (modelo 57)" abaixo para a referência completa em nível de campo. Desde a v0.11.0, NF-e/NFC-e também suporta `vUnComLiq`/`vProdLiq`/`vProdLiqTot`, `emit/tpRegimeIBSCBS`, `cAtivSN`, `gTribSN` e `gPgtoVinc` (NT 2026.005, 2026.006 e 2026.008).

## Instalação

### Requisitos

- Python ≥ 3.11
- [`mcp-einvoicing-core`](https://github.com/cmendezs/mcp-einvoicing-core) (instalado automaticamente como dependência)

### Usando `uv` (recomendado)

```bash
uv add mcp-nfe-br
```

### Usando `pip`

```bash
pip install mcp-nfe-br
```

### A partir do código-fonte

```bash
git clone https://github.com/cmendezs/mcp-nfe-br.git
cd mcp-nfe-br
uv sync --all-extras
```

## Configuração

Este servidor não requer credenciais para funcionar. As variáveis de ambiente abaixo são
alternâncias opcionais de segurança/log:

### Variáveis de ambiente

| Variável | Descrição | Padrão |
|---|---|---|
| `BR_READ_ONLY` | Defina como `1` para desativar as ferramentas de escrita SEFAZ (`br__submit_nfe`, `br__distribute_dfe`). Modo seguro para exploração. O ambiente SEFAZ (produção/homologação) é selecionado por chamada via o argumento `tp_amb`. | — |
| `BR_CTE_READ_ONLY` | Defina como `1` para desativar as ferramentas de escrita CT-e (`br__submit_cte`, `br__cancel_cte`, `br__correct_cte`). Mantida distinta de `BR_READ_ONLY` para que NF-e e CT-e possam ser controladas independentemente. | — |
| `LOG_LEVEL` | Nível de log: `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` |

## Integração com Claude Desktop

Para usar este servidor com o Claude, adicione esta configuração ao seu arquivo `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "nfe-br": {
      "command": "uvx",
      "args": ["mcp-nfe-br"]
    }
  }
}
```

Para uma instalação local de desenvolvimento:

```json
{
  "mcpServers": {
    "nfe-br": {
      "command": "uv",
      "args": ["run", "mcp-nfe-br"],
      "cwd": "/path/to/mcp-nfe-br"
    }
  }
}
```

## Integração com Cursor

O Cursor suporta servidores MCP via stdio. Adicione a configuração em:
- **Global** (todos os projetos): `~/.cursor/mcp.json`
- **Projeto** (apenas este repositório): `.cursor/mcp.json`

```json
{
  "mcpServers": {
    "nfe-br": {
      "command": "uvx",
      "args": ["mcp-nfe-br"]
    }
  }
}
```

Recarregue a janela do Cursor (`Ctrl+Shift+P` depois *Reload Window*) para aplicar as mudanças.

## Integração com Kiro

O Kiro suporta servidores MCP através de seu arquivo de configuração dedicado. Dois níveis estão disponíveis:
- **Global** (todos os projetos): `~/.kiro/settings/mcp.json`
- **Workspace** (apenas este repositório): `.kiro/settings/mcp.json`

```json
{
  "mcpServers": {
    "nfe-br": {
      "command": "uvx",
      "args": ["mcp-nfe-br"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

O arquivo é recarregado automaticamente ao salvar. Você também pode abrir a configuração pela paleta de comandos (`Cmd+Shift+P` / `Ctrl+Shift+P`) e depois *MCP*.

## Ferramentas disponíveis

### `br__validate_cpf`

Valida um CPF (Cadastro de Pessoas Físicas), número de identificação fiscal de pessoa física, conforme o algoritmo módulo 11 da Receita Federal.

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `cpf` | `string` | sim | CPF com ou sem separadores `.`/`-` |

Retorna um `TaxIdValidationResult` com `valid=True` e o valor limpo (11 dígitos) em caso de sucesso, ou `valid=False` com mensagem de erro em português.

---

### `br__validate_cnpj`

Valida um CNPJ (Cadastro Nacional da Pessoa Jurídica), número de identificação fiscal de pessoa jurídica. Aceita tanto o formato numérico tradicional (14 dígitos) quanto o formato alfanumérico introduzido pela NT 2026.004 (PL_010d), com vigência em homologação a partir de 2026-06-01 e em produção a partir de 2026-07-01.

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `cnpj` | `string` | sim | CNPJ com ou sem separadores `.`/`/`/`-` |

Retorna um `TaxIdValidationResult` com `valid=True` e o valor limpo (14 caracteres) em caso de sucesso, ou `valid=False` com mensagem de erro em português.

> ⚠️ **[Unverified]**: o algoritmo de dígito verificador para o formato alfanumérico do CNPJ foi implementado com base em fontes secundárias, pois a fonte primária ("NT Conjunta DFe 2025.001") ainda não está disponível localmente.

---

### `br__generate_nfe`

Gera um documento NF-e/NFC-e 4.00 **não assinado** (`<NFe><infNFe>…</infNFe></NFe>`) a partir de um objeto `BRInvoice`.

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `invoice` | `object` | sim | Documento `BRInvoice` (modelo 55 ou 65, grupos `ide`/`emit`/`dest`/`det`/`total`/`transp`/`pag`) |

Retorna `{"xml": ..., "chave_acesso": ..., "warnings": [...]}`. Os avisos em português lembram que o documento **não está assinado** (ICP-Brasil) e **não foi transmitido à SEFAZ**. Ambas as etapas ficam a cargo de um processo separado.

Cobertura da fase 1 para os grupos de tributos por item:

| Tributo | Códigos suportados | Comportamento |
|---|---|---|
| ICMS | CST `00` (regime normal) ou CSOSN `102` (Simples Nacional) | outros códigos geram `DocumentGenerationError` |
| PIS/COFINS | CST `01`/`02` (alíquota) ou `04`-`09` (não tributado) | grupo omitido se `pis_cst`/`cofins_cst` forem `None` |
| IPI | CST `00`/`49`/`50`/`99` (tributado) ou outro (não tributado) | grupo omitido se `ipi_cst` for `None` |

IBS/CBS (`IBSCBS` do item, incluindo `gTribSN`, e o grupo monofásico `gIBSCBSMono`), Imposto Seletivo e os grupos de totais (`ISTot`, `IBSCBSTot`) estão modelados e validados por XSD contra PL_010i_v1.03. Emitentes sem `emit/IE` (contribuinte exclusivo do IBS/CBS, NT 2026.007) são suportados e autorizados na SVRS. Os subgrupos de diferimento, devolução, redução de alíquota e Suframa ainda não estão modelados. A NT 2026.012, a NT 2026.013 e os eventos de NF-e não estão implementados.

As regras da NT 2025.002 v1.62 que não dependem de dados da SEFAZ são verificadas a partir das próprias datas, conforme `dhEmi` e `tpAmb` (produção / homologação):

| A partir de | Regras |
|---|---|
| 2026-12-14 / 2026-12-07 | UB16a-10 |
| 2027-03-22 / 2027-02-22 | C24-10, C25-10, C26-10, C26-20, C27-10, E22-10, E23-10, UB16a-20, UB16a-30, UB16b-10, UB16c-10, UB56a-10, UB56a-20 |
| 2027-04-26 / 2027-03-29 | I17c-10, VB01-05, W60-05, W60-10, UB12-05 (somente homologação) |

---

### `br__validate_nfe_xml`

Valida um XML NF-e/NFC-e 4.00 contra o XSD oficial PL_010i_v1.03 (variante local "sem assinatura", veja nota abaixo).

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `xml_content` | `string` | não* | XML como string |
| `xml_base64` | `string` | não* | XML codificado em base64 |

\* Exatamente um de `xml_content`/`xml_base64` deve ser informado.

Retorna `{"valid": bool, "errors": [...], "metadata": {"schema_version": ...}}`.

> **[Inference]**: o XSD oficial (`nfe_v4.00.xsd`/`leiauteNFe_v4.00.xsd`, PL_010i_v1.03) exige `<Signature>` como filho obrigatório de `<NFe>`. Como a fase 1 gera documentos não assinados, esta ferramenta valida contra uma cópia derivada local (`nfe_v4.00_unsigned.xsd`) onde `<Signature>` passou a ser opcional (`minOccurs="0"`). A validação de documentos **assinados** (fase futura) deve usar o XSD oficial sem modificações.

---

### `br__build_access_key`

Monta uma chave de acesso (`chNFe`, 44 caracteres) com dígito verificador módulo 11, a partir dos componentes `cUF`, `dhEmi`, CNPJ do emitente, modelo, série e número do documento.

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `c_uf` | `string` | sim | Código IBGE da UF (2 dígitos) |
| `dh_emi` | `string` | sim | Data/hora de emissão (ISO 8601) |
| `cnpj` | `string` | sim | CNPJ do emitente (numérico ou alfanumérico PL_010d) |
| `modelo` | `string` | sim | `55` (NF-e) ou `65` (NFC-e) |
| `serie` | `string` | sim | Série do documento |
| `nnf` | `string` | sim | Número do documento |
| `tp_emis` | `string` | não | Forma de emissão (padrão `"1"`) |
| `c_nf` | `string` | não | Código numérico aleatório (cNF, 8 dígitos); gerado automaticamente se omitido |

Retorna `{"chave_acesso": ..., "cnf": ...}`.

## Ferramentas NFS-e Nacional

O leiaute **1.02** (NT 009 v1.02, pacote XSD de 2026-12-08) é o padrão. O leiaute **1.01** continua disponível: o manual do ADN v3.0 (2026-12-14) informa que os dois ambientes de produção operam em paralelo e não dá data de encerramento. Os pacotes XSD 1.02 de produção e de produção restrita são idênticos.

| Ferramenta | Finalidade |
|---|---|
| `br__generate_nfse` | Gera uma DPS não assinada. Use `versao` igual a `"1.01"` para o leiaute anterior. |
| `br__validate_nfse_xml` | Valida uma DPS ou NFS-e contra o XSD do leiaute indicado no atributo `versao`. |
| `br__sign_nfse` | Assina a DPS com certificado ICP-Brasil A1. O algoritmo (RSA-SHA1) não foi verificado. |

No leiaute 1.02 o gerador emite `finNFSe=0`, `indDest` (derivado do grupo opcional `dest`) e o grupo `IBSCBS` declarado:

```json
{
  "ibscbs": {"cst": "000", "c_class_trib": "000001", "c_ind_op": "030101"}
}
```

`ibscbs` também aceita `ind_final`, `tp_oper`, `ref_nfse`, `tp_ente_gov`, `c_cred_pres`, `cst_reg` com `c_class_trib_reg`, e `p_dif_uf`, `p_dif_mun`, `p_dif_cbs`. Os códigos não são conferidos com as tabelas oficiais nem com a calculadora de tributos.

Não modelados: substituição, intermediário, pessoas no exterior, comércio exterior, obra, eventos, descontos, ajustes de base de cálculo, tributos federais, bens imóveis, bens móveis, condomínios (portanto o subitem 99.05 não pode ser declarado por completo) e notas de ajuste.

> **Sem transmissão.** Este pacote não envia, consulta nem cancela NFS-e. Os manuais oficiais descrevem uma API JSON publicada em páginas Swagger (`https://sefin.nfse.gov.br/v2/docs/index` para o leiaute 1.02), com a qual este pacote não foi alinhado. Envie a DPS assinada por outro meio.

## Ferramentas CT-e (modelo 57)

A cobertura de CT-e (Conhecimento de Transporte Eletrônico) começou na v0.6.0. **O escopo v1 é intencionalmente restrito**: apenas modal rodoviário (outros modais retornam erro), apenas ICMS CST 00 (tributação normal) e 40/41/51 (`ICMS45`), e nenhuma tabela de endpoints SEFAZ CT-e embutida/verificada — toda chamada SEFAZ abaixo exige `endpoint_override` explícito. Desde a v0.7.0, `br__generate_cte` também aceita os campos da Reforma Tributária do Consumo (IBS/CBS) introduzidos pela NT 2026.002 — `imp/IBSCBS`, `emit/ISUFEmit` e `ide/tpPagAnt`+`gPagAntecipado` — com as regras de negócio autocontidas da NT aplicadas na camada de modelo; regras que exigem consulta ao banco de dados da SEFAZ não são verificadas. Desde a v0.10.0, também são suportados `vPrest/vTPrestLiq`, `imp/vTotDFe`, `emit/tpRegimeIBSCBS` e `imp/IBSCBS/gTribSN` (NT 2026.004 v1.02 e NT 2026.005 v1.01); `ide/gMultaJuros` (NT 2026.004, com as regras autocontidas RV 1072, 1073, 1078 e 1082) e `pgtoVinc` (NT 2026.001) são suportados desde a v0.13.0; o grupo de ICMS previsto em pagamento antecipado ainda não é.

### `br__generate_cte`

Gera um documento CT-e 4.00 **não assinado** (`<CTe><infCte>…</infCte></CTe>`) a partir de um objeto `BRCTeDocument`.

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `cte` | `object` | sim | `BRCTeDocument` (modelo 57, modal rodoviário, ICMS CST 00/40/41/51) |

Retorna `{"xml": ..., "chave_acesso": ..., "warnings": [...]}`.

### `br__validate_cte_xml`

Valida um XML de CT-e 4.00 contra o XSD PL_CTe_400 embutido (seleciona automaticamente o schema não assinado ou o oficial assinado, conforme a presença de `<Signature>`).

| Parâmetro | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `xml_content` | `string` | não* | XML como string |
| `xml_base64` | `string` | não* | XML codificado em base64 |

\* Exatamente um de `xml_content`/`xml_base64` deve ser informado.

### `br__consult_cte_sefaz_status`

Consulta a disponibilidade do webservice SEFAZ CT-e (`CTeStatusServicoV4`). Somente leitura, sem confirmação.

### `br__consult_cte`

Consulta a situação de um CT-e por chave de acesso (`CTeConsultaV4`). Somente leitura, sem confirmação — consulta um documento específico já conhecido, não um lote de dados.

### `br__submit_cte`

Submete um CT-e assinado à autorização SEFAZ (`CTeRecepcaoSincV4`, síncrono). O payload é automaticamente compactado em GZip e codificado em Base64 antes do envio, conforme o MOC CT-e. Requer confirmação em duas etapas (`ConfirmationGate`) e respeita `BR_CTE_READ_ONLY`.

### `br__cancel_cte`

Solicita o cancelamento de um CT-e autorizado (evento `110111`, `CTeRecepcaoEventoV4`). `cStat=135` indica cancelamento homologado. Requer confirmação.

### `br__correct_cte`

Emite uma Carta de Correção Eletrônica (evento `110110`, `CTeRecepcaoEventoV4`). Conforme o Art. 58-B do CONVÊNIO/SINIEF 06/89, a CC-e não pode alterar valores de impostos, dados cadastrais das partes, ou a data de emissão/saída. Requer confirmação.

Ainda não implementado: `br__distribute_cte_dfe` (`CTeDistribuicaoDFe`) — a especificação embutida confirma o formato do payload da requisição, mas não o nome do método, o namespace WSDL, ou o elemento wrapper da mensagem do webservice.

## Arquitetura

```
mcp-nfe-br/
├── src/
│   └── mcp_nfe_br/
│       ├── __init__.py
│       ├── server.py              # ponto de entrada MCP e registro de ferramentas
│       ├── models/
│       │   ├── __init__.py
│       │   └── invoice.py         # BRInvoice, BRInvoiceLine, NFeModelo, TipoOperacao
│       ├── standards/
│       │   ├── __init__.py
│       │   └── nfe_generator.py   # NFeGenerator — gera NF-e/NFC-e 4.00 não assinada
│       ├── validators/
│       │   ├── __init__.py
│       │   └── nfe_xsd.py         # NFeXSDValidator — valida contra XSD PL_010i (variante sem assinatura)
│       ├── schemas/nfe/           # XSDs bundled (oficiais + variantes "_unsigned")
│       ├── tools/
│       │   ├── __init__.py
│       │   ├── validation.py      # br__validate_cpf, br__validate_cnpj
│       │   └── generation.py      # br__generate_nfe, br__validate_nfe_xml, br__build_access_key
│       └── utils/
│           ├── __init__.py
│           ├── document_ids.py    # validate_cpf, validate_cnpj
│           └── access_key.py      # build_access_key, access_key_check_digit
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   ├── test_tools/
│   │   ├── test_validation.py
│   │   └── test_generation.py
│   ├── test_standards/
│   │   └── test_nfe_generator.py
│   ├── test_validators/
│   │   └── test_nfe_xsd.py
│   └── test_utils/
│       └── test_access_key.py
├── specs/nfe/                     # material normativo (XSDs, MOC, Notas Técnicas — não publicado)
├── audit/
│   ├── audit_vs_core.py
│   └── report.json
├── .github/workflows/publish.yml
├── pyproject.toml
├── RELEASE.md
└── LICENSE
```

### Relação com `mcp-einvoicing-core`

`mcp-einvoicing-core` fornece:
- Modelos Pydantic base para faturas, partes, itens e resultados de validação (`InvoiceDocument`, `InvoiceLineItem`, `TaxIdValidationResult`)
- Infraestrutura comum de servidor MCP (`EInvoicingMCPServer`)
- Cliente HTTP/OAuth2, cache de tokens, logging estruturado, hierarquia de exceções

`mcp-nfe-br` adiciona a lógica específica do Brasil:
- `BRInvoice` (extensão de `InvoiceDocument`, pois NF-e/NFC-e não tem ascendência EN 16931)
- Campos de Grupo I (NCM, CFOP, ICMS/IPI/PIS/COFINS) em `BRInvoiceLine`
- Validação de CPF/CNPJ (incluindo o CNPJ alfanumérico da NT 2026.004)

## Neutralidade em relação a fornecedores

Este servidor implementa o padrão por conta própria: ele constrói, valida e assina o documento
localmente. Não é um cliente de nenhuma plataforma comercial de faturamento, e suas chaves de
assinatura e credenciais nunca saem da sua própria infraestrutura.

As notas fiscais vão diretamente para a SEFAZ (NF-e/NFC-e) e para o endpoint SEFAZ do CT-e com
seu próprio certificado digital; nenhum intermediário está envolvido.

## Contribuindo

Contribuições são bem-vindas. Abra uma issue para discutir mudanças significativas antes de enviar um pull request.

```bash
git clone https://github.com/cmendezs/mcp-nfe-br.git
cd mcp-nfe-br
uv sync --all-extras
uv run pytest
uv run ruff check src/mcp_nfe_br tests audit
uv run mypy src/mcp_nfe_br
```

## Outros servidores MCP de faturação eletrônica

| País | Servidor |
|---------|--------|
| 🌍 Global | [mcp-einvoicing-core](https://github.com/cmendezs/mcp-einvoicing-core) |
| 🇧🇪 Bélgica | [mcp-einvoicing-be](https://github.com/cmendezs/mcp-einvoicing-be) |
| 🇧🇷 Brasil | [mcp-nfe-br](https://github.com/cmendezs/mcp-nfe-br) |
| 🇭🇷 Croácia | [mcp-eracun-hr](https://github.com/cmendezs/mcp-eracun-hr) |
| 🇫🇷 França | [mcp-facture-electronique-fr](https://github.com/cmendezs/mcp-facture-electronique-fr) |
| 🇩🇪 Alemanha | [mcp-einvoicing-de](https://github.com/cmendezs/mcp-einvoicing-de) |
| 🇬🇷 Grécia | [mcp-mydata-gr](https://github.com/cmendezs/mcp-mydata-gr) |
| 🇮🇳 Índia | [mcp-einvoicing-in](https://github.com/cmendezs/mcp-einvoicing-in) |
| 🇮🇹 Itália | [mcp-fattura-elettronica-it](https://github.com/cmendezs/mcp-fattura-elettronica-it) |
| 🇲🇽 México | [mcp-cfdi-mx](https://github.com/cmendezs/mcp-cfdi-mx) |
| 🇴🇲 Omã | [mcp-fawtara-om](https://github.com/cmendezs/mcp-fawtara-om) |
| 🇵🇱 Polônia | [mcp-ksef-pl](https://github.com/cmendezs/mcp-ksef-pl) |
| 🇷🇴 Romênia | [mcp-efactura-ro](https://github.com/cmendezs/mcp-efactura-ro) |
| 🇸🇦 Arábia Saudita | [mcp-zatca-sa](https://github.com/cmendezs/mcp-zatca-sa) |
| 🇸🇬 Singapura | [mcp-invoicenow-sg](https://github.com/cmendezs/mcp-invoicenow-sg) |
| 🇸🇰 Eslováquia | [mcp-elektronicka-faktura-sk](https://github.com/cmendezs/mcp-elektronicka-faktura-sk) |
| 🇪🇸 Espanha | [mcp-facturacion-electronica-es](https://github.com/cmendezs/mcp-facturacion-electronica-es) |
| 🇦🇪 Emirados Árabes Unidos | [mcp-einvoicing-ae](https://github.com/cmendezs/mcp-einvoicing-ae) |

## Licença

Este projeto está licenciado sob **Apache 2.0**. Veja [LICENSE](LICENSE) para detalhes. Para o histórico completo de versões, veja [CHANGELOG.md](CHANGELOG.md).

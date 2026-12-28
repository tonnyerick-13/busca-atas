"""Conferência técnica de equivalência: leitura de PDF/ZIP, regras editáveis e pacote assistido."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from pypdf import PdfReader

from src.regras import normalizar_numero_item, normalizar_texto

CAMINHO_REGRAS_PADRAO = Path(__file__).resolve().parent.parent / "config" / "regras_comparacao.md"

STATUS_VERIFICACAO_TECNICA = [
    "Não verificada",
    "Atende",
    "Ressalvas",
    "Não atende",
    "Conferir",
]

MAX_PAGINAS_PDF = 80
MAX_ARQUIVOS_ZIP = 80
MAX_BYTES_DESCOMPACTADOS_ZIP = 40 * 1024 * 1024  # 40 MB
MAX_PROFUNDIDADE_ZIP = 2
MAX_CHARS_POR_ARQUIVO = 18000
MAX_CHARS_TOTAL_PROPOSTA = 45000

EXTENSOES_TEXTO = {".txt", ".csv", ".md"}
EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
EXTENSOES_COMPACTADAS_NAO_SUPORTADAS = {".rar", ".7z"}

TERMOS_HABILITACAO: tuple[str, ...] = (
    "cnd",
    "cndt",
    "certidao",
    "fgts",
    "crf",
    "inss",
    "trabalhist",
    "receita federal",
    "fazenda federal",
    "fazenda estadual",
    "fazenda municipal",
    "divida ativa",
    "sicaf",
    "balanco",
    "dre",
    "demonstracao contab",
    "contrato social",
    "alteracao contratual",
    "estatuto social",
    "requerimento de empresario",
    "procuracao",
    "identidade",
    "habilitacao",
    "comprovante de inscricao",
    "cartao cnpj",
    "declaracao",
    "atestado de capacidade",
    "capacidade tecnica",
    "alvara",
    "falencia",
    "concordata",
    "simples nacional",
    "junta comercial",
    "ceis",
    "cnep",
    "inidone",
    "improbidade",
    "corregedoria",
    "tcu",
    "cnj",
    "cnh",
    "titulo de eleitor",
    "comprovante de residencia",
    "dados bancarios",
)

TERMOS_PROPOSTA_CATALOGO: tuple[str, ...] = (
    "proposta",
    "catalogo",
    "ficha tecnica",
    "ficha",
    "folder",
    "datasheet",
    "data sheet",
    "especific",
    "tecnic",
    "orcamento",
    "planilha",
    "modelo",
    "manual",
    "prospecto",
    "folheto",
    "croqui",
    "desenho",
    "layout",
    "anexo",
    "readequada",
    "ajustada",
    "realinhada",
    "item",
    "produto",
    "equipamento",
    "mobiliario",
    "computador",
)

REGRAS_COMPARACAO_PADRAO = """# Regras de Conferência Técnica de Equivalência (Adesão a ARP — Lei nº 14.133/2021)

Atue como analista técnico de compras públicas de um órgão federal avaliando se o item registrado em Ata de Registro de Preços (e/ou ofertado na proposta/catálogo da empresa vencedora) equivale tecnicamente ao item desejado pela UASG aderente.

## 1. Princípios obrigatórios (blindagem contra erros)
1. **Nunca presuma atendimento por omissão:** se um requisito pedido pela UASG não estiver explicitamente comprovado nos documentos fornecidos, classifique como `CONFERIR` — jamais como `ATENDE`.
2. **Trava de identidade do item:** antes de comparar, confirme se o documento trata do **mesmo número de item**, **mesmo fornecedor/CNPJ** e **valor unitário coerente** com a ata pesquisada. Se houver divergência ou dúvida, sinalize logo no início.
3. **Detector de "proposta espelho":** se a proposta da empresa apenas copiar o texto do edital sem informar marca, modelo, fabricante ou ficha técnica verificável, emita um **alerta explícito** recomendando diligência/solicitação de catálogo do fabricante.
4. **Citação obrigatória de evidência:** toda linha da análise deve indicar o **nome do arquivo, a página e um trecho literal curto** que justifique a classificação.
5. **Diferencie Camada 1 (Ata/Edital) de Camada 2 (Proposta/Catálogo):** se houver apenas o texto da Ata, deixe claro que trata-se de **triagem preliminar** sujeita à conferência da proposta/catálogo do fornecedor.

## 2. Classificação de cada requisito da UASG
Quebre a especificação desejada pela UASG em requisitos objetivos individuais e classifique cada um em apenas uma destas 4 categorias:
- **`ATENDE`**: comprovado explicitamente na proposta/catálogo/ata.
- **`NÃO ATENDE`**: contradição direta ou especificação inferior/incompatível com o exigido.
- **`DIVERGÊNCIA A AVALIAR`**: característica superior ao pedido, variação dimensional pequena (ex.: tolerância ±5% em mobiliário) ou solução tecnicamente equivalente que exige decisão do setor demandante.
- **`CONFERIR`**: não mencionado no documento, ilegível, genérico demais ou dependente de catálogo/diligência.

## 3. Pegadinhas obrigatórias para verificar
Verifique explicitamente (quando aplicáveis ao tipo de item):
- **Unidade de medida e embalagem** (unidade vs. caixa, kit, pacote, par, metro);
- **Dimensões, peso, capacidade e tolerâncias**;
- **Material, acabamento e estrutura** (ex.: MDF vs. MDP, aço inox vs. aço carbono, espessura);
- **Alimentação elétrica** (110V / 127V / 220V / bivolt automático, frequência, potência);
- **Acessórios, insumos, instalação, montagem ou treinamento inclusos**;
- **Garantia mínima e assistência técnica** (on-site, balcão, prazo em meses);
- **Normas e certificações exigidas** (ABNT, INMETRO, ANVISA, ANATEL, etc.).

## 4. Formato obrigatório da resposta
Responda em português claro, estruturado exatamente nestas 4 seções:

1. **Veredito preliminar:** escolha exatamente um rótulo:
   - `APROVADO PARA ADESÃO` (todos os requisitos atendidos e comprovados)
   - `APROVADO COM RESSALVAS / DILIGÊNCIA` (sem incompatibilidade grave, mas há pontos `DIVERGÊNCIA A AVALIAR` ou `CONFERIR`)
   - `INCOMPATÍVEL` (há pelo menos um requisito essencial em `NÃO ATENDE`)
   - `DADOS INSUFICIENTES` (documentos não trazem especificação/marca/modelo ou o PDF está ilegível/escaneado)
2. **Identificação conferida:** item nº, marca/modelo ofertado, fornecedor, valor unitário e alerta de proposta-espelho (se aplicável).
3. **Tabela comparativa requisito a requisito:** colunas `Requisito da UASG` | `O que consta no documento` | `Classificação` | `Evidência (arquivo e pág.)`.
4. **Perguntas prontas para diligência ao fornecedor:** lista curta e objetiva apenas dos pontos marcados como `CONFERIR` ou `DIVERGÊNCIA A AVALIAR` (se houver).
""".strip()


@dataclass
class ResultadoLeituraPdf:
    """Resultado estruturado da extração textual de um PDF."""

    paginas: list[tuple[int, str]] = field(default_factory=list)
    total_paginas: int = 0
    paginas_lidas: int = 0
    truncado: bool = False
    provavelmente_escaneado: bool = False
    erro: str | None = None


@dataclass
class ArquivoInspecionado:
    """Representa um arquivo individual pronto para triagem (vindo direto ou de dentro de um ZIP)."""

    id_arquivo: str
    nome_exibicao: str
    origem_zip: str
    extensao: str
    tamanho_bytes: int
    categoria: str  # "proposta_catalogo", "habilitacao_ignorar", "outro_verificar"
    motivo_categoria: str
    selecionado_padrao: bool
    conteudo_bytes: bytes
    suporta_extracao_texto: bool
    aviso: str = ""


def carregar_regras_comparacao(caminho: Path | str | None = None) -> str:
    """Lê as regras de comparação salvas localmente ou retorna o padrão do projeto."""
    path = Path(caminho) if caminho is not None else CAMINHO_REGRAS_PADRAO
    if not path.is_file():
        return REGRAS_COMPARACAO_PADRAO
    try:
        texto = path.read_text(encoding="utf-8").strip()
    except OSError:
        return REGRAS_COMPARACAO_PADRAO
    return texto or REGRAS_COMPARACAO_PADRAO


def salvar_regras_comparacao(texto: str, caminho: Path | str | None = None) -> None:
    """Salva o arquivo de regras de comparação em UTF-8."""
    limpo = str(texto or "").strip()
    if not limpo:
        raise ValueError("As regras de comparação não podem ficar vazias.")
    path = Path(caminho) if caminho is not None else CAMINHO_REGRAS_PADRAO
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(limpo + "\n", encoding="utf-8")


def restaurar_regras_comparacao_padrao(caminho: Path | str | None = None) -> str:
    """Restaura as regras padrão de comparação técnica."""
    salvar_regras_comparacao(REGRAS_COMPARACAO_PADRAO, caminho=caminho)
    return REGRAS_COMPARACAO_PADRAO


def _limpar_artefatos_texto_pdf(texto: str) -> str:
    """Corrige artefatos comuns de codificação de PDF sem alterar quebras de linha estruturais."""
    bruto = str(texto or "")
    # Normaliza espaços especiais e remove caracteres invisíveis/controle (preservando \n e \t)
    bruto = bruto.replace("\r\n", "\n").replace("\r", "\n")
    bruto = bruto.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    bruto = bruto.replace("\u00ad", "")
    bruto = bruto.replace("\x0c", "\n")
    # Em PDFs do SEI/Word, o caractere de substituição U+FFFD entre letras/dígitos costuma ser hífen não-quebrável
    bruto = re.sub(r"(?<=\w)\ufffd(?=\w)", "-", bruto)
    bruto = bruto.replace("\ufffd", " ")
    bruto = "".join(ch for ch in bruto if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    return bruto


def _limpar_espacos_pagina(texto: str) -> str:
    texto_limpo = _limpar_artefatos_texto_pdf(texto)
    linhas = [re.sub(r"[ \t]+", " ", ln).strip() for ln in texto_limpo.splitlines()]
    compactas: list[str] = []
    vazia_anterior = False
    for ln in linhas:
        if not ln:
            if not vazia_anterior and compactas:
                compactas.append("")
            vazia_anterior = True
        else:
            compactas.append(ln)
            vazia_anterior = False
    return "\n".join(compactas).strip()


_PALAVRAS_CONTINUACAO_FIM = {
    "de", "da", "do", "das", "dos", "em", "na", "no", "nas", "nos",
    "com", "sem", "para", "por", "pelo", "pela", "pelos", "pelas",
    "a", "à", "as", "às", "o", "os", "e", "ou", "que", "como",
    "entre", "sobre", "ate", "até", "ao", "aos", "um", "uma", "seu", "sua",
}

_PADRAO_MARCADOR_PAGINA = re.compile(r"^\[Página\s+\d+\]$")
_PADRAO_BULLET = re.compile(r"^(?:[-–—•*▪●]\s*|\d{1,3}[.)]\s+|[a-zA-Z]\)\s+)")
_PADRAO_RODAPE_PAGINA = re.compile(r"^(?:\d+\s+de\s+\d+|p\s*á\s*g\s*i\s*n\s*a\s+\d+\s*\|\s*\d+)$", re.IGNORECASE)
_PADRAO_CABECALHO_CAMPO = re.compile(r"^[A-ZÀ-Ý][A-Za-zÀ-ÿ0-9 /()\-]{1,38}:(?:\s|$)")


def _deve_juntar_linhas_pdf(
    prev: str,
    prox: str,
    *,
    len_linha_orig_prev: int | None = None,
    prox_eh_antes_de_bullet: bool = False,
) -> bool:
    """Decide se duas linhas consecutivas de PDF são continuação da mesma frase/célula."""
    if not prev or not prox:
        return False
    if _PADRAO_MARCADOR_PAGINA.match(prev) or _PADRAO_MARCADOR_PAGINA.match(prox):
        return False
    if _PADRAO_RODAPE_PAGINA.match(prev) or _PADRAO_RODAPE_PAGINA.match(prox):
        return False
    if prev.lower().startswith(("http://", "https://")) or prox.lower().startswith(("http://", "https://")):
        return False
    # Novo tópico/bullet ou linha de preço/item isolada sempre começa em nova linha
    if _PADRAO_BULLET.match(prox):
        return False
    if re.match(r"^(?:R\$|ITEM\s+\d|ATA DE REGISTRO)", prox, re.IGNORECASE):
        return False
    # Evita colar título de seção (ex.: "Sistema Operacional") que precede um bullet,
    # mas permite continuar palavras curtas/unidades como "Threads de\nCPU" ou "@30\nHz".
    ultima_palavra_pre = re.sub(r"[^a-zA-ZÀ-ÿ]", "", prev.split()[-1]).lower() if prev.split() else ""
    if (
        prox_eh_antes_de_bullet
        and not prev.endswith((",", ";", "(", "[", "/", "+"))
        and ultima_palavra_pre not in _PALAVRAS_CONTINUACAO_FIM
        and not prev[-1].isdigit()
        and len(prox) >= 5
        and prox[0].isupper()
    ):
        return False

    # Se a linha anterior termina com "R$" (valor quebrado em duas linhas)
    if prev.rstrip().endswith("R$") and re.match(r"^\d", prox):
        return True

    # Se a linha anterior termina com hífen de quebra de palavra (ex.: "CJA-" + "06" ou "epóxi-" + "pó")
    if prev.endswith("-") and len(prev) >= 2 and prev[-2].isalnum() and prox[0].isalnum():
        return True

    # Linha anterior termina com vírgula, ponto e vírgula, parêntese aberto, barra ou dois-pontos com valor curto
    if prev.endswith((",", ";", "(", "[", "/", "+")):
        return True
    if prev.endswith(":") and not _PADRAO_CABECALHO_CAMPO.match(prox):
        if not prev.lower().endswith(("especificações:", "especificacoes:", "referência:", "referencia:")):
            return True

    # Próxima linha começa com minúscula, fechamento ou pontuação de continuação
    if prox[0].islower() or prox[0] in (")", "]", ",", ";", ".", "%"):
        return True

    # Linha anterior termina com preposição/artigo/conjunção (quebra clássica de coluna estreita)
    ultima_palavra = re.sub(r"[^a-zA-ZÀ-ÿ]", "", prev.split()[-1]).lower() if prev.split() else ""
    if ultima_palavra in _PALAVRAS_CONTINUACAO_FIM:
        return True

    len_base = len_linha_orig_prev if len_linha_orig_prev is not None else len(prev)

    # Duas linhas seguidas em CAIXA ALTA sem pontuação final (título quebrado em tabela estreita)
    if (
        prev.isupper()
        and prox.isupper()
        and not prev.endswith((".", "!", "?"))
        and len_base <= 48
    ):
        return True

    # Quebra de linha curta no meio de frase sem pontuação final (colunas estreitas de tabela PDF)
    if (
        not prev.endswith((".", "!", "?", ":"))
        and not _PADRAO_CABECALHO_CAMPO.match(prox)
        and len_base <= 58
    ):
        eh_subtitulo_curto = (
            len(prev) <= 28
            and not any(c in prev for c in (",", ";", ":"))
            and prev[0].isupper()
            and not prev.startswith("-")
            and len(prev.split()) <= 4
            and not prev.isdigit()
        )
        if prev.isdigit() and len(prev) <= 4:
            return True
        if not eh_subtitulo_curto:
            return True

    return False


def reformatar_texto_pdf(texto: str) -> str:
    """Recompõe quebras de linha artificiais de tabelas/colunas de PDF para leitura limpa."""
    limpo = _limpar_espacos_pagina(texto)
    if not limpo:
        return ""

    linhas_orig = limpo.splitlines()
    linhas_filtradas: list[str] = []
    for ln in linhas_orig:
        if _PADRAO_RODAPE_PAGINA.match(ln.strip()):
            continue
        ln_norm = re.sub(r"^-([A-Za-zÀ-ÿ0-9])", r"- \1", ln)
        linhas_filtradas.append(ln_norm)

    resultado: list[str] = []
    len_ult_orig = 0
    for idx, ln in enumerate(linhas_filtradas):
        if not ln:
            if resultado and resultado[-1] != "":
                resultado.append("")
            len_ult_orig = 0
            continue
        if not resultado or resultado[-1] == "":
            resultado.append(ln)
            len_ult_orig = len(ln)
            continue

        prox_seguinte = linhas_filtradas[idx + 1] if idx + 1 < len(linhas_filtradas) else ""
        prox_antes_bullet = bool(prox_seguinte and _PADRAO_BULLET.match(prox_seguinte))

        prev = resultado[-1]
        if _deve_juntar_linhas_pdf(
            prev,
            ln,
            len_linha_orig_prev=len_ult_orig,
            prox_eh_antes_de_bullet=prox_antes_bullet,
        ):
            if prev.endswith("-") and len(prev) >= 2 and prev[-2].isalnum() and ln[0].isalnum():
                resultado[-1] = prev + ln
            else:
                resultado[-1] = f"{prev} {ln}"
        else:
            resultado.append(ln)
        len_ult_orig = len(ln)

    saida: list[str] = []
    for ln in resultado:
        ln_ok = re.sub(r"[ \t]{2,}", " ", ln).strip() if ln else ""
        if not ln_ok and (not saida or saida[-1] == ""):
            continue
        saida.append(ln_ok)
    return "\n".join(saida).strip()


def extrair_texto_pdf(
    conteudo: bytes,
    *,
    max_paginas: int = MAX_PAGINAS_PDF,
) -> ResultadoLeituraPdf:
    """Extrai texto página a página de um PDF em memória, sinalizando PDFs escaneados."""
    if not conteudo:
        return ResultadoLeituraPdf(erro="Arquivo PDF vazio.")
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        if leitor.is_encrypted:
            try:
                leitor.decrypt("")
            except Exception:
                return ResultadoLeituraPdf(erro="PDF protegido por senha; não foi possível ler o texto.")

        total = len(leitor.pages)
        limite = min(total, max(1, int(max_paginas)))
        paginas: list[tuple[int, str]] = []
        total_chars = 0
        for idx in range(limite):
            try:
                bruto = leitor.pages[idx].extract_text() or ""
            except Exception:
                bruto = ""
            limpo = _limpar_espacos_pagina(bruto)
            total_chars += len(limpo)
            paginas.append((idx + 1, limpo))

        escaneado = total > 0 and total_chars < 40
        return ResultadoLeituraPdf(
            paginas=paginas,
            total_paginas=total,
            paginas_lidas=limite,
            truncado=total > limite,
            provavelmente_escaneado=escaneado,
            erro=None,
        )
    except Exception as exc:
        return ResultadoLeituraPdf(erro=f"Não foi possível ler o PDF: {exc}")


def _formatar_variantes_preco(valor_unitario: float | None) -> list[str]:
    if valor_unitario is None:
        return []
    try:
        val = float(valor_unitario)
    except (TypeError, ValueError):
        return []
    com_milhar = f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    sem_milhar = f"{val:.2f}".replace(".", ",")
    return list(dict.fromkeys([com_milhar, sem_milhar]))


def _palavras_relevantes(descricao: str) -> list[str]:
    ignoradas = {"para", "com", "sem", "tipo", "mais", "ate", "dos", "das", "por", "nao", "uma"}
    tokens = re.findall(r"[a-z0-9]{4,}", normalizar_texto(descricao))
    unicas: list[str] = []
    for t in tokens:
        if t in ignoradas or t.isdigit():
            continue
        if t not in unicas:
            unicas.append(t)
    return unicas[:8]


def _parece_numero_proximo_item(
    linha: str,
    item_atual: int,
    proxima_linha: str = "",
) -> bool:
    """Identifica o provável início do item seguinte em uma tabela de Ata/Proposta."""
    limpa = linha.strip()
    if not limpa:
        return False
    m_item = re.match(r"(?i)^item\s*(?:n[º°.]?\s*)?0*(\d{1,4})(?:\b|$)", limpa)
    if m_item:
        num = int(m_item.group(1))
        return num != item_atual and item_atual < num <= item_atual + 50

    m_linha = re.match(r"^0*(\d{1,4})(?:\s+([^\d\s].*)|\s*)$", limpa)
    if not m_linha:
        return False
    num = int(m_linha.group(1))
    resto = (m_linha.group(2) or "").strip()
    if not (item_atual < num <= item_atual + 50):
        return False
    # Evita confundir rodapé "3 de 11" ou medidas "25 mm", "30 cm", "60 Hz", "2025"
    if re.match(
        r"(?i)^(de\s+\d+|mm|cm|m\b|kg|g\b|ml|l\b|v\b|w\b|hz|gb|tb|mhz|ghz|meses|anos|horas|unidades?|folhas?|x\s*\d)",
        resto,
    ):
        return False
    # Se o número estiver sozinho na linha (ex.: quantidade "50" antes de "R$ 356,00"), checa a próxima linha
    if not resto:
        prox = proxima_linha.strip()
        if not prox:
            return False
        if re.match(r"(?i)^(r\$|[\d.,]+|und\b|unid|meses|anos|ata\s+de\s+registro|p\s*á\s*g)", prox):
            return False
    return True


def localizar_trecho_item_texto(
    paginas: list[tuple[int, str]],
    numero_item: str | int,
    *,
    descricao_referencia: str = "",
    valor_unitario: float | None = None,
    janela_chars: int = 4500,
) -> dict[str, Any]:
    """Localiza o trecho referente a um item específico nas páginas extraídas de um PDF."""
    num_limpo = normalizar_numero_item(numero_item)
    if not num_limpo.isdigit() or not paginas:
        return {
            "encontrado": False,
            "pagina_inicial": None,
            "pagina_final": None,
            "trecho": "",
            "confianca": "nao_encontrado",
        }

    num_int = int(num_limpo)
    precos = _formatar_variantes_preco(valor_unitario)
    palavras = _palavras_relevantes(descricao_referencia)

    # Concatena páginas mantendo o mapa de offsets -> página
    blocos_pagina: list[tuple[int, int, int]] = []
    partes: list[str] = []
    pos_atual = 0
    for num_pag, txt in paginas:
        cab = f"[Página {num_pag}]\n"
        corpo = f"{cab}{txt}\n\n"
        inicio = pos_atual
        fim = pos_atual + len(corpo)
        blocos_pagina.append((num_pag, inicio, fim))
        partes.append(corpo)
        pos_atual = fim
    texto_completo = "".join(partes)

    def _pagina_no_offset(offset: int) -> int:
        for num_pag, ini, fim in blocos_pagina:
            if ini <= offset < fim:
                return num_pag
        return blocos_pagina[-1][0]

    # Procura candidatos ao início do item
    padrao_candidato = re.compile(
        rf"(?im)^[ \t]*(?:item\s*(?:n[º°.]?\s*)?)?0*{num_int}(?=$|[\s\-–—.:/])"
    )
    melhor: tuple[int, int] | None = None  # (score, offset)

    for match in padrao_candidato.finditer(texto_completo):
        ini = match.start()
        fim_linha = texto_completo.find("\n", ini)
        if fim_linha == -1:
            fim_linha = len(texto_completo)
        linha = texto_completo[ini:fim_linha].strip()
        linha_norm = normalizar_texto(linha)

        # Ignora rodapé/cabeçalho do tipo "2 de 11" ou "26/03/2026" ou "26 mm"
        if re.match(rf"^0*{num_int}\s*/\s*\d+", linha):
            continue
        if re.match(rf"(?i)^0*{num_int}\s+(de\s+\d+|mm|cm|kg|ml|v\b|w\b|hz|gb|tb|meses|anos|dias|x\s*\d)", linha):
            continue
        if re.match(rf"(?i)^0*{num_int}\s*[-–—]\s*\d+", linha):
            continue

        score = 10
        if linha_norm.startswith("item "):
            score += 18
        if linha == str(num_int) or linha == f"{num_int:02d}" or linha == f"{num_int:03d}":
            score += 8
        elif re.match(rf"^0*{num_int}\s+[A-Za-zÀ-ÿ]", linha):
            score += 10

        janela = texto_completo[ini : min(len(texto_completo), ini + 3200)]
        janela_norm = normalizar_texto(janela)

        for pr in precos:
            if pr in janela:
                score += 35
                break

        palavras_batidas = sum(1 for p in palavras if p in janela_norm)
        score += min(30, palavras_batidas * 10)

        # Bônus leve se o contexto tem cabeçalho/termos de tabela de ata/proposta
        if any(termo in janela_norm for termo in ("und", "unid", "r$", "marca", "modelo", "especific")):
            score += 6

        if melhor is None or score > melhor[0]:
            melhor = (score, ini)

    if melhor is None or melhor[0] < 16:
        return {
            "encontrado": False,
            "pagina_inicial": None,
            "pagina_final": None,
            "trecho": "",
            "confianca": "nao_encontrado",
        }

    score_final, offset_ini = melhor
    trecho_bruto = texto_completo[offset_ini : min(len(texto_completo), offset_ini + janela_chars)]
    linhas_trecho = trecho_bruto.splitlines()

    linhas_selecionadas: list[str] = []
    acum_chars = 0
    for idx_ln, ln in enumerate(linhas_trecho):
        if idx_ln >= 2 and acum_chars >= 120:
            prox_ln = ""
            for j in range(idx_ln + 1, min(len(linhas_trecho), idx_ln + 4)):
                cand = linhas_trecho[j].strip()
                if cand and not re.match(r"^\[Página\s+\d+\]$", cand):
                    prox_ln = cand
                    break
            if _parece_numero_proximo_item(ln, num_int, prox_ln):
                break
            ln_norm = normalizar_texto(ln)
            if ln_norm.startswith(("valor total r$", "2.2. a listagem", "3. orgao", "3. da adesao")):
                break
        linhas_selecionadas.append(ln)
        acum_chars += len(ln) + 1

    # Remove eventuais marcadores "[Página N]" vazios que tenham ficado sobrando no final
    while linhas_selecionadas and (
        not linhas_selecionadas[-1].strip()
        or re.match(r"^\[Página\s+\d+\]$", linhas_selecionadas[-1].strip())
    ):
        linhas_selecionadas.pop()

    trecho_bruto_final = "\n".join(linhas_selecionadas).strip()
    offset_fim = offset_ini + max(0, len(trecho_bruto_final) - 1)
    pag_ini = _pagina_no_offset(offset_ini)
    pag_fim = _pagina_no_offset(offset_fim)
    trecho_final = reformatar_texto_pdf(trecho_bruto_final)

    if score_final >= 45:
        confianca = "alta"
    elif score_final >= 26:
        confianca = "media"
    else:
        confianca = "baixa"

    return {
        "encontrado": True,
        "pagina_inicial": pag_ini,
        "pagina_final": pag_fim,
        "trecho": trecho_final,
        "confianca": confianca,
    }


def _extrair_texto_docx(conteudo: bytes) -> tuple[str, str | None]:
    """Extrai texto simples de um arquivo .docx usando apenas stdlib (zipfile + ElementTree)."""
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as zf:
            if "word/document.xml" not in zf.namelist():
                return "", "Arquivo .docx sem word/document.xml."
            xml_bytes = zf.read("word/document.xml")
        raiz = ET.fromstring(xml_bytes)
        paragrafos: list[str] = []
        for elem in raiz.iter():
            if elem.tag.endswith("}p"):
                textos = [t.text for t in elem.iter() if t.tag.endswith("}t") and t.text]
                if textos:
                    paragrafos.append("".join(textos).strip())
        return "\n".join(p for p in paragrafos if p), None
    except Exception as exc:
        return "", f"Falha ao ler .docx: {exc}"


def _extrair_texto_xlsx(conteudo: bytes, *, max_linhas_aba: int = 200) -> tuple[str, str | None]:
    """Extrai texto tabular de planilhas .xlsx em modo somente leitura."""
    try:
        wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
        partes: list[str] = []
        for nome_aba in wb.sheetnames[:10]:
            ws = wb[nome_aba]
            linhas_aba: list[str] = []
            for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                if idx > max_linhas_aba:
                    linhas_aba.append(f"... [aba '{nome_aba}' truncada após {max_linhas_aba} linhas]")
                    break
                celulas = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if celulas:
                    linhas_aba.append(" | ".join(celulas))
            if linhas_aba:
                partes.append(f"[Aba: {nome_aba}]\n" + "\n".join(linhas_aba))
        wb.close()
        return "\n\n".join(partes), None
    except Exception as exc:
        return "", f"Falha ao ler planilha .xlsx: {exc}"


def classificar_arquivo_proposta(nome_arquivo: str) -> tuple[str, str, bool]:
    """Classifica um arquivo entre proposta/catálogo, habilitação (ignorar) ou outro."""
    ext = Path(nome_arquivo).suffix.lower()
    nome_norm = normalizar_texto(Path(nome_arquivo).stem).replace("_", " ").replace("-", " ")

    if ext in EXTENSOES_COMPACTADAS_NAO_SUPORTADAS:
        return (
            "outro_verificar",
            f"Formato compactado ({ext}) não pode ser aberto automaticamente; extraia no computador.",
            False,
        )

    for termo in TERMOS_HABILITACAO:
        if re.search(rf"(?<!\w){re.escape(termo)}(?!\w)", nome_norm) or (
            len(termo) >= 6 and termo in nome_norm
        ):
            # Exceção: se o nome também diz explicitamente "proposta" ou "catalogo", mantém marcado
            if any(p in nome_norm for p in ("proposta", "catalogo", "ficha tecnica", "datasheet")):
                return ("proposta_catalogo", "Nome indica proposta/catálogo", True)
            return ("habilitacao_ignorar", f"Parece documento de habilitação ('{termo}')", False)

    for termo in TERMOS_PROPOSTA_CATALOGO:
        if termo in nome_norm:
            if ext in EXTENSOES_IMAGEM:
                return ("proposta_catalogo", "Imagem de catálogo/proposta (anexar na IA)", True)
            return ("proposta_catalogo", "Nome indica proposta comercial ou catálogo técnico", True)

    if ext in {".pdf", ".docx", ".xlsx"} | EXTENSOES_TEXTO:
        return ("proposta_catalogo", "Documento legível — revisar se é proposta/catálogo", True)

    if ext in EXTENSOES_IMAGEM:
        return ("outro_verificar", "Imagem — marque se for foto/catálogo do produto", False)

    return ("outro_verificar", f"Tipo '{ext or 'sem extensão'}' sem leitura automática", False)


def _sanitizar_nome_interno_zip(caminho_zip: str) -> str | None:
    """Normaliza nome interno do ZIP bloqueando Zip Slip (.. ou caminho absoluto)."""
    limpo = str(caminho_zip or "").replace("\\", "/").strip("/")
    if not limpo:
        return None
    partes = [p for p in limpo.split("/") if p]
    if any(p in (".", "..") or ":" in p for p in partes):
        return None
    # Ignora metadados automáticos do macOS
    if partes[0] == "__MACOSX" or partes[-1].startswith("._"):
        return None
    return "/".join(partes)


def inspecionar_arquivos_enviados(
    arquivos: list[tuple[str, bytes]],
    *,
    max_arquivos: int = MAX_ARQUIVOS_ZIP,
    max_bytes_descompactados: int = MAX_BYTES_DESCOMPACTADOS_ZIP,
) -> tuple[list[ArquivoInspecionado], list[str]]:
    """Recebe lista de (nome, bytes), descompacta ZIPs com segurança e classifica cada arquivo."""
    itens: list[ArquivoInspecionado] = []
    avisos: list[str] = []
    estado = {"bytes_total": 0, "contador": 0}

    def _processar(nome: str, conteudo: bytes, origem_zip: str, profundidade: int) -> None:
        ext = Path(nome).suffix.lower()
        eh_zip = ext == ".zip" or conteudo[:4] == b"PK\x03\x04"

        # Evita confundir .docx / .xlsx (que também começam com PK\x03\x04) com .zip comum
        if eh_zip and ext not in {".docx", ".xlsx"}:
            if profundidade >= MAX_PROFUNDIDADE_ZIP:
                avisos.append(f"ZIP aninhado muito profundo ignorado: {nome}")
                return
            try:
                with zipfile.ZipFile(io.BytesIO(conteudo)) as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        nome_seguro = _sanitizar_nome_interno_zip(info.filename)
                        if not nome_seguro:
                            continue
                        if estado["contador"] >= max_arquivos:
                            avisos.append(
                                f"Limite de segurança de {max_arquivos} arquivo(s) atingido ao abrir {nome}."
                            )
                            return
                        if info.file_size > max_bytes_descompactados or (
                            estado["bytes_total"] + info.file_size > max_bytes_descompactados
                        ):
                            avisos.append(
                                f"Arquivo '{nome_seguro}' ignorado: ultrapassa o limite total de "
                                f"{max_bytes_descompactados // (1024 * 1024)} MB."
                            )
                            continue
                        try:
                            dados_internos = zf.read(info)
                        except RuntimeError:
                            avisos.append(
                                f"Não foi possível extrair '{nome_seguro}' de '{nome}' (pode estar protegido por senha)."
                            )
                            continue
                        estado["bytes_total"] += len(dados_internos)
                        nova_origem = f"{origem_zip} > {nome}" if origem_zip else nome
                        _processar(nome_seguro, dados_internos, nova_origem, profundidade + 1)
                return
            except zipfile.BadZipFile:
                avisos.append(f"Arquivo '{nome}' parece um ZIP corrompido ou inválido.")
                return

        if estado["contador"] >= max_arquivos:
            avisos.append(f"Limite de {max_arquivos} arquivo(s) atingido; '{nome}' não foi incluído.")
            return

        estado["contador"] += 1
        categoria, motivo, selecionado = classificar_arquivo_proposta(nome)
        suporta_texto = ext in {".pdf", ".docx", ".xlsx"} | EXTENSOES_TEXTO
        aviso_arq = ""
        if ext in EXTENSOES_COMPACTADAS_NAO_SUPORTADAS:
            aviso_arq = f"Formato {ext} não suportado automaticamente — extraia no computador e envie o PDF."
        elif ext in EXTENSOES_IMAGEM:
            aviso_arq = "Arquivo de imagem: será incluído no pacote .zip para análise visual na IA."

        id_unico = f"arq_{estado['contador']:03d}_{Path(nome).name}"
        itens.append(
            ArquivoInspecionado(
                id_arquivo=id_unico,
                nome_exibicao=nome,
                origem_zip=origem_zip,
                extensao=ext,
                tamanho_bytes=len(conteudo),
                categoria=categoria,
                motivo_categoria=motivo,
                selecionado_padrao=selecionado,
                conteudo_bytes=conteudo,
                suporta_extracao_texto=suporta_texto,
                aviso=aviso_arq,
            )
        )

    for nome_arq, bytes_arq in arquivos:
        _processar(str(nome_arq or "arquivo"), bytes_arq, "", 0)

    # Ordena: propostas/catálogos primeiro, depois outros, depois habilitação
    ordem_cat = {"proposta_catalogo": 0, "outro_verificar": 1, "habilitacao_ignorar": 2}
    itens.sort(key=lambda a: (ordem_cat.get(a.categoria, 9), a.nome_exibicao.lower()))
    return itens, avisos


def extrair_conteudo_arquivo(
    arquivo: ArquivoInspecionado,
    *,
    numero_item: str = "",
    descricao_referencia: str = "",
    valor_unitario: float | None = None,
    max_chars: int = MAX_CHARS_POR_ARQUIVO,
) -> dict[str, Any]:
    """Extrai o texto de um ArquivoInspecionado com foco no item quando o PDF for muito longo."""
    ext = arquivo.extensao.lower()
    if ext == ".pdf":
        res = extrair_texto_pdf(arquivo.conteudo_bytes)
        if res.erro:
            return {
                "nome": arquivo.nome_exibicao,
                "texto": "",
                "aviso": res.erro,
                "escaneado": False,
                "paginas": res.total_paginas,
            }
        if res.provavelmente_escaneado:
            return {
                "nome": arquivo.nome_exibicao,
                "texto": "",
                "aviso": (
                    f"PDF possivelmente escaneado/imagem ({res.total_paginas} pág., sem texto selecionável). "
                    "Envie este arquivo junto com o prompt no Gemini/NotebookLM para leitura visual."
                ),
                "escaneado": True,
                "paginas": res.total_paginas,
            }

        texto_integral = "\n\n".join(
            f"[Página {num_p}]\n{reformatar_texto_pdf(txt)}" for num_p, txt in res.paginas if txt
        ).strip()

        if len(texto_integral) <= max_chars:
            aviso = (
                f"Leitura limitada às primeiras {res.paginas_lidas} de {res.total_paginas} páginas."
                if res.truncado
                else ""
            )
            return {
                "nome": arquivo.nome_exibicao,
                "texto": texto_integral,
                "aviso": aviso,
                "escaneado": False,
                "paginas": res.total_paginas,
            }

        # PDF longo: tenta destacar o trecho do item + início do documento (cabeçalho/fornecedor)
        cabecalho = texto_integral[:2500]
        loc = localizar_trecho_item_texto(
            res.paginas,
            numero_item,
            descricao_referencia=descricao_referencia,
            valor_unitario=valor_unitario,
            janela_chars=max(5000, max_chars - 3500),
        )
        if loc["encontrado"]:
            texto_recortado = (
                f"[Trecho inicial do documento]\n{cabecalho}\n\n"
                f"[Trecho localizado para o Item {normalizar_numero_item(numero_item)} "
                f"(pág. {loc['pagina_inicial']}–{loc['pagina_final']})]\n{loc['trecho']}"
            )
            aviso = (
                f"PDF longo ({res.total_paginas} pág.): extraído cabeçalho + trecho do item "
                f"(pág. {loc['pagina_inicial']}–{loc['pagina_final']})."
            )
        else:
            texto_recortado = texto_integral[:max_chars] + "\n... [texto truncado pelo limite de tamanho]"
            aviso = (
                f"PDF longo ({res.total_paginas} pág.) e item {normalizar_numero_item(numero_item)} "
                "não localizado automaticamente: incluído início do arquivo; recomenda-se enviar o PDF no pacote."
            )
        return {
            "nome": arquivo.nome_exibicao,
            "texto": texto_recortado,
            "aviso": aviso,
            "escaneado": False,
            "paginas": res.total_paginas,
        }

    if ext == ".docx":
        txt, err = _extrair_texto_docx(arquivo.conteudo_bytes)
        trunc = len(txt) > max_chars
        return {
            "nome": arquivo.nome_exibicao,
            "texto": txt[:max_chars] + ("\n... [truncado]" if trunc else ""),
            "aviso": err or ("Texto truncado pelo limite de tamanho." if trunc else ""),
            "escaneado": False,
            "paginas": 0,
        }

    if ext == ".xlsx":
        txt, err = _extrair_texto_xlsx(arquivo.conteudo_bytes)
        trunc = len(txt) > max_chars
        return {
            "nome": arquivo.nome_exibicao,
            "texto": txt[:max_chars] + ("\n... [truncado]" if trunc else ""),
            "aviso": err or ("Planilha truncada pelo limite de tamanho." if trunc else ""),
            "escaneado": False,
            "paginas": 0,
        }

    if ext in EXTENSOES_TEXTO:
        txt = arquivo.conteudo_bytes.decode("utf-8", errors="replace").strip()
        trunc = len(txt) > max_chars
        return {
            "nome": arquivo.nome_exibicao,
            "texto": txt[:max_chars] + ("\n... [truncado]" if trunc else ""),
            "aviso": "Texto truncado pelo limite de tamanho." if trunc else "",
            "escaneado": False,
            "paginas": 0,
        }

    return {
        "nome": arquivo.nome_exibicao,
        "texto": "",
        "aviso": arquivo.aviso or f"Arquivo '{arquivo.nome_exibicao}' sem texto extraível; anexe o arquivo na IA.",
        "escaneado": ext in EXTENSOES_IMAGEM,
        "paginas": 0,
    }


def _fmt_moeda_simples(valor: Any) -> str:
    if valor is None:
        return "conferir"
    try:
        return f"R$ {float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "conferir"


def montar_pacote_equivalencia(
    item: dict[str, Any],
    *,
    especificacao_uasg: str,
    regras: str,
    trecho_ata: dict[str, Any] | None = None,
    arquivos_selecionados: list[ArquivoInspecionado] | None = None,
) -> dict[str, Any]:
    """Monta o prompt completo pronto para copiar/colar em IA ou usar na Etapa 2."""
    num_item = normalizar_numero_item(item.get("item")) or str(item.get("item") or "conferir")
    desc_ref = str(item.get("descricao") or "")
    val_unit = item.get("valor_unitario")
    dt_fim = item.get("data_vigencia_final")
    vig_txt = dt_fim.strftime("%d/%m/%Y") if hasattr(dt_fim, "strftime") else str(dt_fim or "conferir")

    avisos_pacote: list[str] = []
    arquivos_visuais: list[str] = []
    blocos_proposta: list[str] = []
    acum_proposta = 0

    for arq in arquivos_selecionados or []:
        ext_res = extrair_conteudo_arquivo(
            arq,
            numero_item=num_item,
            descricao_referencia=desc_ref,
            valor_unitario=val_unit,
        )
        if ext_res["aviso"]:
            avisos_pacote.append(f"{arq.nome_exibicao}: {ext_res['aviso']}")
        if ext_res["escaneado"]:
            arquivos_visuais.append(arq.nome_exibicao)
        txt = ext_res["texto"]
        if txt:
            restante = MAX_CHARS_TOTAL_PROPOSTA - acum_proposta
            if restante <= 200:
                avisos_pacote.append(
                    f"{arq.nome_exibicao}: omitido no texto do prompt por limite de tamanho (incluído no pacote .zip)."
                )
                continue
            if len(txt) > restante:
                txt = txt[:restante] + "\n... [conteúdo adicional disponível no arquivo anexo]"
                avisos_pacote.append(f"{arq.nome_exibicao}: texto recortado para manter o prompt enxuto.")
            acum_proposta += len(txt)
            blocos_proposta.append(f"### Arquivo: {arq.nome_exibicao}\n\n{txt}")

    secoes: list[str] = [
        str(regras or REGRAS_COMPARACAO_PADRAO).strip(),
        "---",
        "## DADOS OFICIAIS DO ITEM NA ATA (BUSCA ATAS / PNCP)",
        f"- **Ata:** {item.get('ata') or 'conferir'} | **Item nº:** {num_item}",
        f"- **CATMAT:** {item.get('catmat') or 'conferir'} | **PDM:** {item.get('pdm_rotulo') or 'conferir'}",
        f"- **Descrição resumida (API):** {desc_ref or 'conferir'}",
        f"- **Fornecedor vencedor:** {item.get('fornecedor_nome') or 'conferir'} (CNPJ: {item.get('fornecedor_cnpj') or 'conferir'})",
        f"- **Órgão gerenciador:** {item.get('orgao_gerenciador') or 'conferir'} (UASG {item.get('uasg') or 'conferir'}/{item.get('uf') or 'conferir'})",
        f"- **Valor unitário registrado:** {_fmt_moeda_simples(val_unit)} | **Vigência até:** {vig_txt}",
        f"- **Link oficial da ata (PNCP):** {item.get('link_ata_pncp') or 'conferir'}",
        "---",
        "## ESPECIFICAÇÃO DESEJADA PELA UASG (REFERÊNCIA PARA COMPARAÇÃO)",
        str(especificacao_uasg or "").strip() or "[Não informada — cole aqui a especificação desejada pela UASG]",
    ]

    if isinstance(trecho_ata, dict) and trecho_ata.get("trecho"):
        p_ini = trecho_ata.get("pagina_inicial")
        p_fim = trecho_ata.get("pagina_final")
        pag_info = f"pág. {p_ini}" if p_ini == p_fim else f"pág. {p_ini}–{p_fim}"
        nome_ata_pdf = trecho_ata.get("arquivo_nome") or "Ata de Registro de Preços (PNCP)"
        secoes.extend(
            [
                "---",
                f"## CAMADA 1 — TRECHO OFICIAL DA ATA DE REGISTRO DE PREÇOS ({nome_ata_pdf}, {pag_info})",
                str(trecho_ata["trecho"]).strip(),
            ]
        )

    if blocos_proposta:
        secoes.extend(
            [
                "---",
                "## CAMADA 2 — DOCUMENTOS DA PROPOSTA / CATÁLOGO DA EMPRESA",
                "\n\n".join(blocos_proposta),
            ]
        )
    elif arquivos_visuais:
        secoes.extend(
            [
                "---",
                "## CAMADA 2 — DOCUMENTOS VISUAIS DA PROPOSTA / CATÁLOGO",
                "Os seguintes arquivos são PDFs escaneados ou imagens (sem texto selecionável). "
                "Analise diretamente os arquivos anexados junto a esta mensagem: "
                + ", ".join(arquivos_visuais),
            ]
        )
    else:
        secoes.extend(
            [
                "---",
                "## CAMADA 2 — PROPOSTA / CATÁLOGO DA EMPRESA",
                "[Ainda não anexada — realize apenas triagem preliminar com base na Camada 1 e destaque o que precisa ser conferido na proposta/catálogo.]",
            ]
        )

    prompt_final = "\n\n".join(secoes).strip() + "\n"
    return {
        "prompt": prompt_final,
        "avisos": avisos_pacote,
        "arquivos_visuais": arquivos_visuais,
        "tem_camada_1": bool(isinstance(trecho_ata, dict) and trecho_ata.get("trecho")),
        "tem_camada_2": bool(blocos_proposta or arquivos_visuais),
        "total_caracteres": len(prompt_final),
    }


def gerar_zip_pacote_equivalencia(
    prompt_texto: str,
    *,
    arquivos_selecionados: list[ArquivoInspecionado] | None = None,
    ata_pdf_bytes: bytes | None = None,
    ata_pdf_nome: str = "01_Ata_PNCP.pdf",
) -> bytes:
    """Gera um .zip limpo com o prompt + apenas os arquivos selecionados (sem certidões de habilitação)."""
    buf = io.BytesIO()
    nomes_usados: set[str] = set()

    def _nome_unico(base: str) -> str:
        limpo = re.sub(r"[^A-Za-z0-9._\-\s]", "_", Path(base).name).strip(" .") or "anexo.bin"
        candidato = limpo
        seq = 2
        while candidato.lower() in nomes_usados:
            stem = Path(limpo).stem
            suf = Path(limpo).suffix
            candidato = f"{stem}_{seq}{suf}"
            seq += 1
        nomes_usados.add(candidato.lower())
        return candidato

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(_nome_unico("00_PROMPT_E_REGRAS.txt"), prompt_texto.encode("utf-8"))
        if ata_pdf_bytes:
            zf.writestr(_nome_unico(ata_pdf_nome), ata_pdf_bytes)
        for arq in arquivos_selecionados or []:
            zf.writestr(_nome_unico(arq.nome_exibicao), arq.conteudo_bytes)

    return buf.getvalue()

"""Gerador desacoplado de parecer técnico de equivalência em Word (.docx).

Não depende de Streamlit, banco de cestas nem APIs externas — pode ser
reaproveitado diretamente em outras ferramentas de análise técnica de licitações.
"""

from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

_COR_PRIMARIA = "1B365D"
_COR_SECUNDARIA = "2C5282"
_COR_TEXTO = "1F2937"
_COR_MUTED = "4B5563"
_COR_BORDA = "CBD5E1"
_COR_FUNDO_LABEL = "F3F4F6"
_COR_FUNDO_ZEBRA = "F8FAFC"
_COR_FUNDO_CODIGO = "F3F4F6"

_RGB_PRIMARIA = RGBColor(0x1B, 0x36, 0x5D)
_RGB_SECUNDARIA = RGBColor(0x2C, 0x52, 0x82)
_RGB_TEXTO = RGBColor(0x1F, 0x29, 0x37)
_RGB_MUTED = RGBColor(0x4B, 0x55, 0x63)
_RGB_BRANCO = RGBColor(0xFF, 0xFF, 0xFF)

_RE_CONTROLE_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_RE_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_RE_HR = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_RE_BULLET = re.compile(r"^(\s*)[-*•]\s+(.*)$")
_RE_NUMBERED = re.compile(r"^(\s*)(\d+[.)])\s+(.*)$")
_RE_TABELA_SEP = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$")
_RE_INLINE = re.compile(
    r"(\[[^\]]+\]\([^)]+\)|`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|\*[^*\s]\*)"
)


def _sanitizar_xml(texto: Any) -> str:
    """Remove caracteres de controle inválidos em XML para evitar erros no python-docx."""
    return _RE_CONTROLE_XML.sub("", str(texto if texto is not None else ""))


def _fmt_moeda_brl(valor: Any) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, str):
        limpo = valor.strip()
        if limpo.upper().startswith("R$"):
            return _sanitizar_xml(limpo)
        limpo_num = limpo.replace(".", "").replace(",", ".") if "," in limpo else limpo
        try:
            num = float(limpo_num)
        except ValueError:
            return _sanitizar_xml(limpo)
    else:
        try:
            num = float(valor)
        except (TypeError, ValueError):
            return _sanitizar_xml(valor)
    return f"R$ {num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_tempo_segundos(valor: Any) -> str:
    if valor is None or valor == "":
        return ""
    try:
        return f"{float(valor):.1f}s".replace(".", ",")
    except (TypeError, ValueError):
        return ""


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for antigo in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(antigo)
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_cell_margins(cell: Any, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for antigo in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(antigo)
    tc_mar = OxmlElement("w:tcMar")
    for lado, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{lado}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_table_borders(table: Any, color: str = _COR_BORDA) -> None:
    tbl_pr = table._tbl.tblPr
    for antigo in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(antigo)
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)


def _set_row_header(row: Any) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))
    tr_pr.append(OxmlElement("w:cantSplit"))


def _set_paragraph_shading(paragraph: Any, fill_hex: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_paragraph_border(
    paragraph: Any,
    *,
    bottom: tuple[str, int] | None = None,
    left: tuple[str, int] | None = None,
) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    for antigo in p_pr.findall(qn("w:pBdr")):
        p_pr.remove(antigo)
    partes: list[str] = []
    if bottom:
        cor, sz = bottom
        partes.append(f'<w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{cor}"/>')
    if left:
        cor, sz = left
        partes.append(f'<w:left w:val="single" w:sz="{sz}" w:space="8" w:color="{cor}"/>')
    if partes:
        p_pr.append(parse_xml(f'<w:pBdr {nsdecls("w")}>{"".join(partes)}</w:pBdr>'))


def _aplicar_estilo_run(
    run: Any,
    *,
    nome_fonte: str = "Calibri",
    tamanho_pt: float = 10.0,
    cor: RGBColor = _RGB_TEXTO,
    negrito: bool = False,
    italico: bool = False,
) -> None:
    run.font.name = nome_fonte
    run.font.size = Pt(tamanho_pt)
    run.font.color.rgb = cor
    run.bold = negrito
    run.italic = italico


def _adicionar_inline_markdown(
    paragraph: Any,
    texto: str,
    *,
    tamanho_pt: float = 10.0,
    cor_base: RGBColor = _RGB_TEXTO,
    negrito_base: bool = False,
    italico_base: bool = False,
    cor_codigo: RGBColor | None = _RGB_PRIMARIA,
) -> None:
    """Converte **negrito**, *itálico*, `código` e [link](url) em runs formatados do Word."""
    bruto = _sanitizar_xml(texto)
    pos = 0
    for m in _RE_INLINE.finditer(bruto):
        if m.start() > pos:
            r_pre = paragraph.add_run(bruto[pos : m.start()])
            _aplicar_estilo_run(
                r_pre,
                tamanho_pt=tamanho_pt,
                cor=cor_base,
                negrito=negrito_base,
                italico=italico_base,
            )

        token = m.group(0)
        if token.startswith("[") and "](" in token and token.endswith(")"):
            m_link = re.match(r"^\[([^\]]+)\]\(([^)]+)\)$", token)
            if m_link:
                rotulo = m_link.group(1).strip()
                url = m_link.group(2).strip()
                exib = f"{rotulo} ({url})" if url and url != rotulo else rotulo
                r = paragraph.add_run(exib)
                _aplicar_estilo_run(
                    r,
                    tamanho_pt=tamanho_pt,
                    cor=cor_base if cor_base == _RGB_BRANCO else _RGB_SECUNDARIA,
                    negrito=negrito_base,
                    italico=italico_base,
                )
            else:
                r = paragraph.add_run(token)
                _aplicar_estilo_run(
                    r,
                    tamanho_pt=tamanho_pt,
                    cor=cor_base,
                    negrito=negrito_base,
                    italico=italico_base,
                )
        elif token.startswith("`") and token.endswith("`"):
            r = paragraph.add_run(token[1:-1])
            _aplicar_estilo_run(
                r,
                nome_fonte="Consolas",
                tamanho_pt=max(tamanho_pt - 0.5, 8.0),
                cor=cor_base if cor_codigo is None else cor_codigo,
                negrito=negrito_base or (cor_codigo is not None),
                italico=italico_base,
            )
        elif (token.startswith("**") and token.endswith("**")) or (
            token.startswith("__") and token.endswith("__")
        ):
            r = paragraph.add_run(token[2:-2])
            _aplicar_estilo_run(
                r,
                tamanho_pt=tamanho_pt,
                cor=cor_base,
                negrito=True,
                italico=italico_base,
            )
        elif token.startswith("*") and token.endswith("*"):
            r = paragraph.add_run(token[1:-1])
            _aplicar_estilo_run(
                r,
                tamanho_pt=tamanho_pt,
                cor=cor_base,
                negrito=negrito_base,
                italico=True,
            )
        pos = m.end()

    if pos < len(bruto):
        r_rest = paragraph.add_run(bruto[pos:])
        _aplicar_estilo_run(
            r_rest,
            tamanho_pt=tamanho_pt,
            cor=cor_base,
            negrito=negrito_base,
            italico=italico_base,
        )


def _dividir_celulas_tabela(linha: str) -> list[str]:
    limpa = linha.strip()
    if limpa.startswith("|"):
        limpa = limpa[1:]
    if limpa.endswith("|"):
        limpa = limpa[:-1]
    return [c.strip().replace("<br>", "\n").replace("<br/>", "\n") for c in limpa.split("|")]


def _montar_linhas_metadados(metadados: dict[str, Any]) -> list[tuple[str, str]]:
    linhas: list[tuple[str, str]] = []

    ata = _sanitizar_xml(metadados.get("ata") or "").strip()
    item = _sanitizar_xml(metadados.get("item") or "").strip()
    if ata and item:
        linhas.append(("Ata / Item", f"{ata} · Item {item}"))
    elif ata:
        linhas.append(("Ata", ata))
    elif item:
        linhas.append(("Item", item))

    catmat = _sanitizar_xml(metadados.get("catmat") or "").strip()
    pdm = _sanitizar_xml(metadados.get("pdm_rotulo") or metadados.get("pdm") or "").strip()
    if catmat and pdm:
        linhas.append(("CATMAT / PDM", f"{catmat} · {pdm}"))
    elif catmat or pdm:
        linhas.append(("CATMAT / PDM", catmat or pdm))

    desc = _sanitizar_xml(metadados.get("descricao") or "").strip()
    if desc:
        linhas.append(("Descrição (API)", desc))

    forn_nome = _sanitizar_xml(metadados.get("fornecedor_nome") or "").strip()
    forn_cnpj = _sanitizar_xml(metadados.get("fornecedor_cnpj") or "").strip()
    if forn_nome and forn_cnpj:
        linhas.append(("Fornecedor vencedor", f"{forn_nome} (CNPJ: {forn_cnpj})"))
    elif forn_nome or forn_cnpj:
        linhas.append(("Fornecedor vencedor", forn_nome or f"CNPJ: {forn_cnpj}"))

    orgao = _sanitizar_xml(metadados.get("orgao_gerenciador") or "").strip()
    uasg = _sanitizar_xml(metadados.get("uasg") or "").strip()
    uf = _sanitizar_xml(metadados.get("uf") or "").strip()
    loc = ""
    if uasg and uf:
        loc = f"UASG {uasg}/{uf}"
    elif uasg:
        loc = f"UASG {uasg}"
    elif uf:
        loc = uf
    if orgao and loc:
        linhas.append(("Órgão gerenciador", f"{orgao} ({loc})"))
    elif orgao or loc:
        linhas.append(("Órgão gerenciador", orgao or loc))

    valor_fmt = _fmt_moeda_brl(metadados.get("valor_unitario"))
    if valor_fmt:
        linhas.append(("Valor unitário registrado", valor_fmt))

    status_tec = _sanitizar_xml(metadados.get("verificacao_tecnica_status") or "").strip()
    if status_tec:
        linhas.append(("Situação técnica", status_tec))

    meta_ia = metadados.get("analise_ia_meta")
    if isinstance(meta_ia, dict) and meta_ia.get("modelo_usado"):
        partes_ia = [_sanitizar_xml(meta_ia["modelo_usado"]).strip()]
        if meta_ia.get("executada_em"):
            partes_ia.append(f"executada em {_sanitizar_xml(meta_ia['executada_em']).strip()}")
        tempo_fmt = _fmt_tempo_segundos(meta_ia.get("tempo_segundos"))
        if tempo_fmt:
            partes_ia.append(f"duração: {tempo_fmt}")
        linhas.append(("Análise por IA", " · ".join(partes_ia)))

    gerado_em = _sanitizar_xml(metadados.get("gerado_em") or "").strip() or datetime.now().strftime(
        "%d/%m/%Y %H:%M"
    )
    linhas.append(("Gerado em", gerado_em))
    return linhas


def _adicionar_tabela_metadados(doc: Any, linhas_meta: list[tuple[str, str]]) -> None:
    if not linhas_meta:
        return
    tbl = doc.add_table(rows=len(linhas_meta), cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_borders(tbl, _COR_BORDA)

    larguras = (Cm(4.7), Cm(12.3))
    for i, (campo, valor) in enumerate(linhas_meta):
        row = tbl.rows[i]
        c_lbl, c_val = row.cells[0], row.cells[1]
        c_lbl.width, c_val.width = larguras
        c_lbl.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c_val.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_shading(c_lbl, _COR_FUNDO_LABEL)
        _set_cell_margins(c_lbl, top=65, bottom=65, left=100, right=100)
        _set_cell_margins(c_val, top=65, bottom=65, left=100, right=100)

        p_lbl = c_lbl.paragraphs[0]
        p_lbl.paragraph_format.space_before = Pt(0)
        p_lbl.paragraph_format.space_after = Pt(0)
        r_lbl = p_lbl.add_run(_sanitizar_xml(campo))
        _aplicar_estilo_run(r_lbl, tamanho_pt=9.0, cor=_RGB_PRIMARIA, negrito=True)

        p_val = c_val.paragraphs[0]
        p_val.paragraph_format.space_before = Pt(0)
        p_val.paragraph_format.space_after = Pt(0)
        r_val = p_val.add_run(_sanitizar_xml(valor))
        _aplicar_estilo_run(
            r_val,
            tamanho_pt=9.0,
            cor=_RGB_PRIMARIA if campo == "Situação técnica" else _RGB_TEXTO,
            negrito=(campo == "Situação técnica"),
        )


def _adicionar_tabela_markdown(doc: Any, linhas_tabela: list[str]) -> None:
    if not linhas_tabela:
        return
    cabecalho = _dividir_celulas_tabela(linhas_tabela[0])
    corpo = [_dividir_celulas_tabela(ln) for ln in linhas_tabela[2:]]
    num_cols = max([len(cabecalho)] + [len(r) for r in corpo] if corpo else [len(cabecalho)])
    if num_cols <= 0:
        return

    cabecalho = cabecalho + [""] * (num_cols - len(cabecalho))
    tbl = doc.add_table(rows=1 + len(corpo), cols=num_cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True
    _set_table_borders(tbl, _COR_BORDA)

    # Cabeçalho sombreado com repetição em quebra de página
    row_hdr = tbl.rows[0]
    _set_row_header(row_hdr)
    for j in range(num_cols):
        cell = row_hdr.cells[j]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_shading(cell, _COR_PRIMARIA)
        _set_cell_margins(cell, top=80, bottom=80, left=85, right=85)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        _adicionar_inline_markdown(
            p,
            cabecalho[j],
            tamanho_pt=8.5,
            cor_base=_RGB_BRANCO,
            negrito_base=True,
            cor_codigo=None,
        )

    for i, dados_linha in enumerate(corpo):
        row = tbl.rows[i + 1]
        linha_pad = dados_linha + [""] * (num_cols - len(dados_linha))
        usar_zebra = i % 2 == 1
        for j in range(num_cols):
            cell = row.cells[j]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            if usar_zebra:
                _set_cell_shading(cell, _COR_FUNDO_ZEBRA)
            _set_cell_margins(cell, top=65, bottom=65, left=85, right=85)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.1
            _adicionar_inline_markdown(p, linha_pad[j], tamanho_pt=8.5, cor_base=_RGB_TEXTO)

    esp = doc.add_paragraph()
    esp.paragraph_format.space_before = Pt(0)
    esp.paragraph_format.space_after = Pt(4)


def _adicionar_heading(doc: Any, texto: str, nivel: int) -> None:
    nivel_clamped = max(1, min(nivel, 4))
    tamanhos = {1: 13.0, 2: 11.5, 3: 10.5, 4: 10.0}
    cores = {1: _RGB_PRIMARIA, 2: _RGB_PRIMARIA, 3: _RGB_SECUNDARIA, 4: _RGB_SECUNDARIA}
    esp_antes = {1: 12, 2: 10, 3: 8, 4: 6}

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(esp_antes[nivel_clamped])
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    if nivel_clamped == 1:
        _set_paragraph_border(p, bottom=(_COR_PRIMARIA, 6))
    _adicionar_inline_markdown(
        p,
        texto,
        tamanho_pt=tamanhos[nivel_clamped],
        cor_base=cores[nivel_clamped],
        negrito_base=True,
        cor_codigo=cores[nivel_clamped],
    )


def _renderizar_bloco_codigo(doc: Any, linhas_codigo: list[str]) -> None:
    if not linhas_codigo:
        return
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.left_indent = Cm(0.4)
    p.paragraph_format.right_indent = Cm(0.4)
    p.paragraph_format.line_spacing = 1.05
    _set_paragraph_shading(p, _COR_FUNDO_CODIGO)
    r = p.add_run(_sanitizar_xml("\n".join(linhas_codigo)))
    _aplicar_estilo_run(r, nome_fonte="Consolas", tamanho_pt=8.5, cor=_RGB_TEXTO)


def _renderizar_markdown_no_documento(doc: Any, markdown_texto: str) -> None:
    linhas = _sanitizar_xml(markdown_texto).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    idx = 0
    total = len(linhas)

    while idx < total:
        linha = linhas[idx]
        strip = linha.strip()

        if not strip:
            idx += 1
            continue

        # Bloco de código cercado (```)
        if strip.startswith("```"):
            idx += 1
            bloco_cod: list[str] = []
            while idx < total and not linhas[idx].strip().startswith("```"):
                bloco_cod.append(linhas[idx])
                idx += 1
            if idx < total:
                idx += 1
            _renderizar_bloco_codigo(doc, bloco_cod)
            continue

        # Tabela Markdown (linha de cabeçalho + linha separadora |---|)
        if "|" in linha and idx + 1 < total and _RE_TABELA_SEP.match(linhas[idx + 1]):
            bloco_tab: list[str] = [linha, linhas[idx + 1]]
            idx += 2
            while idx < total and "|" in linhas[idx] and linhas[idx].strip():
                bloco_tab.append(linhas[idx])
                idx += 1
            _adicionar_tabela_markdown(doc, bloco_tab)
            continue

        # Linha horizontal
        if _RE_HR.match(strip):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
            _set_paragraph_border(p, bottom=(_COR_BORDA, 4))
            idx += 1
            continue

        # Título (#, ##, ###...)
        m_h = _RE_HEADING.match(strip)
        if m_h:
            _adicionar_heading(doc, m_h.group(2).strip(), len(m_h.group(1)))
            idx += 1
            continue

        # Citação (> texto)
        if strip.startswith(">"):
            trecho_cit = re.sub(r"^>\s?", "", strip)
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.7)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(3)
            _set_paragraph_border(p, left=(_COR_SECUNDARIA, 12))
            _adicionar_inline_markdown(
                p,
                trecho_cit,
                tamanho_pt=9.5,
                cor_base=_RGB_MUTED,
                italico_base=True,
                cor_codigo=_RGB_PRIMARIA,
            )
            idx += 1
            continue

        # Lista com marcador (- , * , • )
        m_b = _RE_BULLET.match(linha)
        if m_b:
            nivel_ind = min(len(m_b.group(1)) // 2, 3)
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6 + nivel_ind * 0.5)
            p.paragraph_format.first_line_indent = Cm(-0.35)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.15
            marcador = "•  " if nivel_ind == 0 else "◦  "
            r_mk = p.add_run(marcador)
            _aplicar_estilo_run(r_mk, tamanho_pt=9.5, cor=_RGB_PRIMARIA, negrito=True)
            _adicionar_inline_markdown(p, m_b.group(2).strip(), tamanho_pt=10.0)
            idx += 1
            continue

        # Lista numerada (1. , 2) )
        m_n = _RE_NUMBERED.match(linha)
        if m_n:
            nivel_ind = min(len(m_n.group(1)) // 2, 3)
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.65 + nivel_ind * 0.5)
            p.paragraph_format.first_line_indent = Cm(-0.45)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.15
            r_num = p.add_run(f"{m_n.group(2)} ")
            _aplicar_estilo_run(r_num, tamanho_pt=10.0, cor=_RGB_PRIMARIA, negrito=True)
            _adicionar_inline_markdown(p, m_n.group(3).strip(), tamanho_pt=10.0)
            idx += 1
            continue

        # Parágrafo comum (junta linhas contínuas simples até próxima quebra/elemento)
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.15
        _adicionar_inline_markdown(p, strip, tamanho_pt=10.0)
        idx += 1


def gerar_docx_parecer(
    parecer_markdown: str,
    *,
    metadados: dict[str, Any] | None = None,
) -> bytes:
    """Converte um parecer técnico em Markdown em um documento Word (.docx) formatado."""
    doc = Document()

    # Página A4 com margens de 2,0 cm
    secao = doc.sections[0]
    secao.page_width = Cm(21.0)
    secao.page_height = Cm(29.7)
    secao.top_margin = Cm(2.0)
    secao.bottom_margin = Cm(2.0)
    secao.left_margin = Cm(2.0)
    secao.right_margin = Cm(2.0)

    # Estilo base Calibri 10.5 pt
    estilo_normal = doc.styles["Normal"]
    estilo_normal.font.name = "Calibri"
    estilo_normal.font.size = Pt(10.5)
    estilo_normal.font.color.rgb = _RGB_TEXTO

    # Cabeçalho institucional
    p_tit = doc.add_paragraph()
    p_tit.paragraph_format.space_before = Pt(0)
    p_tit.paragraph_format.space_after = Pt(2)
    r_tit = p_tit.add_run("PARECER TÉCNICO DE EQUIVALÊNCIA")
    _aplicar_estilo_run(r_tit, tamanho_pt=15.0, cor=_RGB_PRIMARIA, negrito=True)

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(0)
    p_sub.paragraph_format.space_after = Pt(8)
    _set_paragraph_border(p_sub, bottom=(_COR_PRIMARIA, 12))
    r_sub = p_sub.add_run(
        "Conferência de Adesão a Ata de Registro de Preços — Lei nº 14.133/2021"
    )
    _aplicar_estilo_run(r_sub, tamanho_pt=9.5, cor=_RGB_MUTED)

    meta = metadados if isinstance(metadados, dict) else {}
    if meta:
        linhas_meta = _montar_linhas_metadados(meta)
        _adicionar_tabela_metadados(doc, linhas_meta)

        esp_uasg = _sanitizar_xml(meta.get("especificacao_uasg") or "").strip()
        if esp_uasg:
            _adicionar_heading(doc, "Especificação desejada pela UASG", 2)
            p_esp = doc.add_paragraph()
            p_esp.paragraph_format.space_before = Pt(2)
            p_esp.paragraph_format.space_after = Pt(6)
            p_esp.paragraph_format.left_indent = Cm(0.3)
            p_esp.paragraph_format.line_spacing = 1.15
            _set_paragraph_border(p_esp, left=(_COR_BORDA, 10))
            r_esp = p_esp.add_run(esp_uasg)
            _aplicar_estilo_run(r_esp, tamanho_pt=9.5, cor=_RGB_TEXTO)

    # Corpo do parecer
    _adicionar_heading(doc, "Análise técnica", 2)
    texto_corpo = _sanitizar_xml(parecer_markdown or "").strip()
    if texto_corpo:
        _renderizar_markdown_no_documento(doc, texto_corpo)
    else:
        p_vazio = doc.add_paragraph()
        r_vazio = p_vazio.add_run("Nenhum texto de parecer foi informado.")
        _aplicar_estilo_run(r_vazio, tamanho_pt=10.0, cor=_RGB_MUTED, italico=True)

    # Rodapé informativo
    footer = secao.footer
    p_ft = footer.paragraphs[0]
    p_ft.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_ft.paragraph_format.space_before = Pt(4)
    _set_paragraph_border(p_ft, bottom=None)
    r_ft = p_ft.add_run(
        "Documento de apoio à decisão gerado pelo Busca Atas. "
        "Conferir informações finais nos sistemas oficiais Compras.gov.br e PNCP."
    )
    _aplicar_estilo_run(r_ft, tamanho_pt=8.5, cor=_RGB_MUTED, italico=True)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

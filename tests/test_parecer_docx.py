"""Testes unitários offline do gerador de parecer em Word (src/parecer_docx.py)."""

from __future__ import annotations

import io

from docx import Document

from src.parecer_docx import gerar_docx_parecer


def test_gerar_docx_parecer_estrutura_tabela_e_sanitizacao():
    markdown = (
        "# Parecer de Equivalência\n\n"
        "1. **Veredito preliminar:** `APROVADO COM RESSALVAS`\n\n"
        "## Quadro comparativo\n\n"
        "| Requisito UASG | Proposta da empresa | Situação |\n"
        "|---|---|---|\n"
        "| **Chapa 24** | Chapa 24 aço carbono | `ATENDE` |\n"
        "| Pintura *eletrostática* | Não detalhada\x00\x0b | `CONFERIR` |\n\n"
        "---\n\n"
        "### Observações finais\n\n"
        "- Solicitar catálogo atualizado ao fornecedor.\n"
        "- Conferir prazo de garantia de *12 meses*.\n\n"
        "1. Primeira diligência recomendada.\n"
        "2. Validar certificação no portal oficial.\n\n"
        "> Texto citado com [link oficial](https://pncp.gov.br).\n"
    )
    metadados = {
        "ata": "00022/2025",
        "item": "39",
        "catmat": "630010",
        "pdm_rotulo": "Armário aço",
        "descricao": "Armário de aço 2 portas",
        "fornecedor_nome": "Empresa Exemplo Ltda",
        "fornecedor_cnpj": "00.000.000/0001-00",
        "orgao_gerenciador": "Universidade Federal Exemplo",
        "uasg": "153167",
        "uf": "PR",
        "valor_unitario": 1234.5,
        "verificacao_tecnica_status": "Ressalvas",
        "especificacao_uasg": "Armário de aço 2 portas, chapa 24, altura 198cm.",
        "analise_ia_meta": {
            "modelo_usado": "gemini-4-hydrogen",
            "executada_em": "28/12/2026 10:30",
            "tempo_segundos": 14.2,
        },
        "gerado_em": "28/12/2026 10:35",
    }

    raw = gerar_docx_parecer(markdown, metadados=metadados)
    assert isinstance(raw, bytes)
    assert raw[:2] == b"PK"

    doc = Document(io.BytesIO(raw))
    textos_paragrafos = [p.text for p in doc.paragraphs]
    assert any("PARECER TÉCNICO DE EQUIVALÊNCIA" in t for t in textos_paragrafos)
    assert any("Especificação desejada pela UASG" in t for t in textos_paragrafos)
    assert any("Armário de aço 2 portas, chapa 24" in t for t in textos_paragrafos)
    assert any("Quadro comparativo" in t for t in textos_paragrafos)
    assert any("Solicitar catálogo atualizado ao fornecedor." in t for t in textos_paragrafos)
    assert any("1. Primeira diligência recomendada." in t for t in textos_paragrafos)
    assert any("https://pncp.gov.br" in t for t in textos_paragrafos)

    # Deve existir ao menos 2 tabelas: metadados + quadro comparativo Markdown
    assert len(doc.tables) == 2

    tab_meta = doc.tables[0]
    meta_dict = {r.cells[0].text.strip(): r.cells[1].text.strip() for r in tab_meta.rows}
    assert meta_dict["Ata / Item"] == "00022/2025 · Item 39"
    assert "Empresa Exemplo Ltda" in meta_dict["Fornecedor vencedor"]
    assert meta_dict["Valor unitário registrado"] == "R$ 1.234,50"
    assert meta_dict["Situação técnica"] == "Ressalvas"
    assert "gemini-4-hydrogen" in meta_dict["Análise por IA"]
    assert "14,2s" in meta_dict["Análise por IA"]

    tab_comp = doc.tables[1]
    assert [c.text.strip() for c in tab_comp.rows[0].cells] == [
        "Requisito UASG",
        "Proposta da empresa",
        "Situação",
    ]
    assert [c.text.strip() for c in tab_comp.rows[1].cells] == [
        "Chapa 24",
        "Chapa 24 aço carbono",
        "ATENDE",
    ]
    assert tab_comp.rows[2].cells[1].text.strip() == "Não detalhada"

    # Confere que negrito foi aplicado em run
    assert any(
        r.bold and "Chapa 24" in r.text
        for r in tab_comp.rows[1].cells[0].paragraphs[0].runs
    )


def test_gerar_docx_parecer_vazio_sem_metadados():
    raw = gerar_docx_parecer("")
    doc = Document(io.BytesIO(raw))
    assert any("Nenhum texto de parecer" in p.text for p in doc.paragraphs)

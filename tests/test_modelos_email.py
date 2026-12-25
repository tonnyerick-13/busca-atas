"""Testes dos modelos e renderização de rascunhos de e-mail."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from src.busca import chave_item_busca
from src.modelos_email import (
    MODELOS_PADRAO,
    agrupar_itens_para_email,
    carregar_modelos,
    formatar_tabela_itens_texto,
    montar_mailto_seguro,
    montar_mailto_url,
    renderizar_rascunho,
    renderizar_rascunho_grupo,
    restaurar_modelos_padrao,
    salvar_modelos,
)


def test_salvar_carregar_e_restaurar_modelos(tmp_path: Path):
    arq = tmp_path / "modelos_email.json"
    padrao = carregar_modelos(arq)
    assert "fornecedor" in padrao and "gerenciador" in padrao

    custom = dict(padrao)
    custom["fornecedor"] = {"assunto": "Meu assunto {ata}", "corpo": "Corpo custom {desconhecido}"}
    salvar_modelos(custom, arq)

    lido = carregar_modelos(arq)
    assert lido["fornecedor"]["assunto"] == "Meu assunto {ata}"
    assert lido["fornecedor"]["corpo"] == "Corpo custom {desconhecido}"
    assert lido["gerenciador"]["assunto"] == padrao["gerenciador"]["assunto"]

    restaurado = restaurar_modelos_padrao(arq)
    assert restaurado["fornecedor"]["assunto"] == padrao["fornecedor"]["assunto"]


def test_renderizar_rascunho_seguro_e_mailto():
    item = {
        "ata": "00022/2025",
        "item": "00039",
        "catmat": "630010",
        "pdm_rotulo": "309 - ARMÁRIO AÇO",
        "descricao": "ARMÁRIO AÇO 16 PORTAS",
        "valor_unitario": 971.0,
        "fornecedor_nome": "EMPRESA TESTE LTDA",
        "fornecedor_cnpj": "18031025000118",
        "orgao_gerenciador": "COLEGIO PEDRO II",
        "uasg": "153167",
        "uf": "RJ",
        "data_vigencia_final": date(2026, 12, 30),
        "codigo_pncp_ata": "42414284000102-1-000202/2025-000003",
        "link_ata_pncp": "https://pncp.gov.br/app/atas/42414284000102/2025/202/3",
        "link_compra_pncp": "https://pncp.gov.br/app/editais/42414284000102/2025/000202",
    }
    assunto, corpo = renderizar_rascunho(
        "ARP {ata} - {nao_existe}",
        "Item {item}, Qtd {quantidade}, Total {valor_total_estimado}, Email {email_fornecedor}, Órgão {seu_orgao}",
        item,
        quantidade=3,
        contato_fornecedor={"email": "vendas@teste.com.br", "telefone": "(21) 3314-4144"},
        seu_orgao="UFRJ",
        sua_uasg="153115",
        sua_uf="RJ",
    )
    assert assunto == "ARP 00022/2025 - {nao_existe}"
    assert "Item 00039" in corpo
    assert "Qtd 3" in corpo
    assert "R$ 2.913,00" in corpo
    assert "vendas@teste.com.br" in corpo
    assert "UFRJ" in corpo

    url = montar_mailto_url("vendas@teste.com.br", "Assunto Teste", "Linha 1\nLinha 2")
    assert url.startswith("mailto:vendas%40teste.com.br?subject=")
    assert "Linha%201%0ALinha%202" in url

    url_sem_dest = montar_mailto_url("conferir", "Oi", "Corpo")
    assert url_sem_dest.startswith("mailto:?subject=")


def test_agrupar_e_renderizar_email_consolidado_e_mailto_seguro():
    item1 = {
        "ata": "00022/2025",
        "item": "00039",
        "catmat": "630010",
        "descricao": "ARMÁRIO AÇO",
        "valor_unitario": 100.0,
        "fornecedor_nome": "EMPRESA X",
        "fornecedor_cnpj": "18031025000118",
        "orgao_gerenciador": "COLEGIO PEDRO II",
        "uasg": "153167",
        "uf": "RJ",
        "data_vigencia_final": date(2026, 12, 30),
        "link_ata_pncp": "https://pncp.gov.br/app/atas/1",
    }
    item2 = dict(item1, item="00040", catmat="630011", descricao="CADEIRA GIRATÓRIA", valor_unitario=200.0)
    item_sem_cnpj = dict(item1, ata="00099/2026", item="00001", fornecedor_cnpj="conferir")

    # Agrupamento por fornecedor mantém itens sem CNPJ separados
    g_forn = agrupar_itens_para_email([item1, item2, item_sem_cnpj], tipo="fornecedor", agrupar=True)
    assert len(g_forn) == 2
    assert len(g_forn[0]["itens"]) == 2
    assert len(g_forn[1]["itens"]) == 1

    # Agrupamento por gerenciador (UASG + Ata)
    g_ger = agrupar_itens_para_email([item1, item2, item_sem_cnpj], tipo="gerenciador", agrupar=True)
    assert len(g_ger) == 2

    # Sem agrupar: 1 por item
    g_sep = agrupar_itens_para_email([item1, item2], tipo="fornecedor", agrupar=False)
    assert len(g_sep) == 2

    qtds = {chave_item_busca(item1): 2.0, chave_item_busca(item2): 3.0}
    tabela, total = formatar_tabela_itens_texto([item1, item2], qtds)
    assert total == 800.0
    assert "ARMÁRIO AÇO" in tabela and "CADEIRA GIRATÓRIA" in tabela

    assunto, corpo, total_r = renderizar_rascunho_grupo(
        MODELOS_PADRAO["fornecedor_multiplo"]["assunto"],
        MODELOS_PADRAO["fornecedor_multiplo"]["corpo"],
        [item1, item2],
        quantidades=qtds,
        seu_orgao="UFRJ",
        sua_uasg="153115",
        sua_uf="RJ",
    )
    assert total_r == 800.0
    assert "2 itens" in assunto
    assert "R$ 800,00" in corpo
    assert "Subtotal: R$ 200,00" in corpo
    assert "Subtotal: R$ 600,00" in corpo

    # mailto seguro: corpo muito longo é omitido mantendo Para + Assunto
    url_curta, omit_curta = montar_mailto_seguro("a@b.com", "Oi", "Corpo curto")
    assert omit_curta is False and "body=" in url_curta

    url_longa, omit_longa = montar_mailto_seguro("a@b.com", "Oi", "X" * 3000)
    assert omit_longa is True and "body=" not in url_longa and "subject=" in url_longa


def test_modelos_cancelamento_fornecedor():
    item1 = {
        "ata": "00022/2025",
        "item": "00039",
        "catmat": "630010",
        "descricao": "ARMÁRIO AÇO",
        "valor_unitario": 100.0,
        "fornecedor_nome": "EMPRESA X",
        "fornecedor_cnpj": "18031025000118",
        "orgao_gerenciador": "COLEGIO PEDRO II",
        "uasg": "153167",
        "uf": "RJ",
        "data_vigencia_final": date(2026, 12, 30),
        "link_ata_pncp": "https://pncp.gov.br/app/atas/1",
    }
    item2 = dict(item1, item="00040", descricao="ESTANTE AÇO")
    qtds = {chave_item_busca(item1): 2.0, chave_item_busca(item2): 1.0}

    assunto_1, corpo_1, _ = renderizar_rascunho_grupo(
        MODELOS_PADRAO["cancelamento_fornecedor"]["assunto"],
        MODELOS_PADRAO["cancelamento_fornecedor"]["corpo"],
        [item1],
        quantidades=qtds,
        seu_orgao="UFPR",
        sua_uasg="153079",
        sua_uf="PR",
        motivo_cancelamento="Sem orçamento disponível",
    )
    assert "desistência" in assunto_1.lower()
    assert "Sem orçamento disponível" in corpo_1
    assert "UFPR" in corpo_1

    assunto_m, corpo_m, _ = renderizar_rascunho_grupo(
        MODELOS_PADRAO["cancelamento_fornecedor_multiplo"]["assunto"],
        MODELOS_PADRAO["cancelamento_fornecedor_multiplo"]["corpo"],
        [item1, item2],
        quantidades=qtds,
        seu_orgao="UFPR",
        sua_uasg="153079",
        sua_uf="PR",
        motivo_cancelamento="Desistência da adesão pelo órgão",
    )
    assert "2 itens" in assunto_m
    assert "Desistência da adesão pelo órgão" in corpo_m
    assert "ARMÁRIO AÇO" in corpo_m and "ESTANTE AÇO" in corpo_m

"""Testes unitários das regras de negócio usando fixtures reais da Etapa 0 e PDM/futura."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from src.regras import (
    FiltrosBusca,
    PesosRanking,
    agregar_unidades_item,
    aplicar_filtros,
    avaliar_item,
    calcular_pontuacao_oportunidade,
    deduplicar_itens_arp,
    extrair_cnpj_pncp_compra,
    extrair_fornecedor_pncp,
    gerar_links_pncp,
    interpretar_esfera,
    normalizar_cnpj,
    normalizar_numero_item,
    normalizar_texto,
    ordenar_itens,
    parse_lista_catmats,
    parse_preco_br,
    separar_vigentes_e_futuros,
    validar_filtros_minimos,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "api_real"


def carregar_fixture(nome: str):
    return json.loads((FIXTURES_DIR / nome).read_text(encoding="utf-8"))


def test_normalizacoes_e_parsers():
    assert normalizar_texto("Armário Aço — PINTURA ELETROSTÁTICA") == "armario aco — pintura eletrostatica"
    assert normalizar_numero_item("00039") == "39"
    assert normalizar_numero_item("000") == "0"
    assert normalizar_cnpj("394.502/0001-44") == "00394502000144"
    assert normalizar_cnpj("00394502000144") == "00394502000144"
    assert extrair_cnpj_pncp_compra("42414284000102-1-000202/2025") == ("42414284000102", 202, "2025")
    assert extrair_cnpj_pncp_compra("invalido") is None
    assert parse_lista_catmats("630010, 123456; 630010\n789012 abc") == ["630010", "123456", "789012"]
    assert parse_preco_br("") is None
    assert parse_preco_br("1.500,50") == pytest.approx(1500.50)
    assert parse_preco_br("1500.50") == pytest.approx(1500.50)
    assert parse_preco_br("R$ 971,00") == pytest.approx(971.0)
    with pytest.raises(ValueError):
        parse_preco_br("-10")
    with pytest.raises(ValueError):
        parse_preco_br("abc")


def test_validar_filtros_minimos_somente_pdm_exige_segundo_filtro():
    ok, err = validar_filtros_minimos("catmat", ["630010"])
    assert ok is True and err is None

    ok_pdm_fail, err_pdm = validar_filtros_minimos("pdm", ["309"])
    assert ok_pdm_fail is False and "PDM" in (err_pdm or "")

    assert validar_filtros_minimos("pdm", ["309"], palavras_descricao="roupeiro")[0] is True
    assert validar_filtros_minimos("pdm", ["309"], preco_max=1500.0)[0] is True
    assert validar_filtros_minimos("pdm", ["309"], ufs_gerenciador=("RJ",))[0] is True
    assert validar_filtros_minimos("catmat", [])[0] is False


def test_interpretar_esfera_fixtures_reais():
    orgao_cp2 = carregar_fixture("pncp_orgao_42414284000102.json")
    orgao_marinha = carregar_fixture("pncp_orgao_00394502000144.json")
    orgao_foz = carregar_fixture("pncp_orgao_76206606000140.json")

    assert interpretar_esfera(orgao_cp2["esferaId"]) == ("Federal (F)", True)
    assert interpretar_esfera(orgao_marinha["esferaId"]) == ("Federal (F)", True)
    assert interpretar_esfera(orgao_foz["esferaId"]) == ("Municipal (M)", False)
    assert interpretar_esfera("E") == ("Estadual (E)", False)
    assert interpretar_esfera("D") == ("Distrital (D)", False)
    assert interpretar_esfera(None) == ("conferir", None)
    assert interpretar_esfera("X") == ("Outra (X) — conferir", False)


def test_fornecedor_reserva_pncp_fixture_real():
    resultados = carregar_fixture("pncp_resultados_exemplo.json")
    nome, cnpj = extrair_fornecedor_pncp(resultados)
    assert cnpj == "18031025000118"
    assert nome == "18.031.025 MARTA MARIA DA SILVA JUSTINO"

    assert extrair_fornecedor_pncp([resultados[0], resultados[0]]) == (None, None)
    assert extrair_fornecedor_pncp([]) == (None, None)
    assert extrair_fornecedor_pncp(None) == (None, None)


def test_agregar_unidades_fixture_real_e_multiplas_linhas():
    ep2_real = carregar_fixture("unidades_item_extra.json")["resultado"]
    agg_real = agregar_unidades_item(ep2_real)
    assert agg_real["saldo_api"] == 0.0
    assert agg_real["aceita_adesao"] == "Não"
    assert agg_real["qtd_limite_adesao_api"] == 0.0
    assert agg_real["qtd_registrada_ep2"] == 13.0

    assert agregar_unidades_item(None)["saldo_api"] is None
    assert agregar_unidades_item(None)["aceita_adesao"] == "conferir"
    assert agregar_unidades_item([])["aceita_adesao"] == "conferir"

    multi = [
        {"saldoAdesoes": 4.0, "qtdLimiteAdesao": 20.0, "aceitaAdesao": False, "quantidadeRegistrada": 5.0},
        {"saldoAdesoes": 12.0, "qtdLimiteAdesao": 20.0, "aceitaAdesao": True, "quantidadeRegistrada": 5.0},
    ]
    agg_multi = agregar_unidades_item(multi)
    assert agg_multi["saldo_api"] == 12.0
    assert agg_multi["aceita_adesao"] == "Sim"
    assert agg_multi["qtd_registrada_ep2"] == 10.0


def test_fixture_real_pdm_309_e_janela_futura():
    pdm_data = carregar_fixture("arp_pdm_309_janela1.json")["resultado"]
    assert len(pdm_data) > 100
    assert all(str(x.get("codigoPdm")) == "309" for x in pdm_data)

    fut_data = carregar_fixture("arp_janela_futura.json")["resultado"]
    assert len(fut_data) > 0
    avaliado_fut = avaliar_item(fut_data[0], esfera_id="F", data_referencia=date(2026, 12, 23))
    assert avaliado_fut["vigencia_futura"] is True
    assert avaliado_fut["dias_para_iniciar"] >= 1
    assert any("Vigência ainda não iniciada" in a for a in avaliado_fut["alertas"])

    janela1 = carregar_fixture("arp_item_630010_janela1.json")["resultado"]
    avaliado_vig = avaliar_item(janela1[0], esfera_id="F", data_referencia=date(2026, 12, 23))
    assert avaliado_vig["vigencia_futura"] is False
    assert avaliado_vig["pdm_rotulo"] == "309 - ARMÁRIO AÇO"

    vigs, futs = separar_vigentes_e_futuros([avaliado_vig, avaliado_fut])
    assert vigs == [avaliado_vig]
    assert futs == [avaliado_fut]


def test_avaliar_item_real_colegio_pedro_ii_com_timeout_saldo():
    janela1 = carregar_fixture("arp_item_630010_janela1.json")["resultado"]
    item_cp2 = janela1[0]
    uasg_cp2 = carregar_fixture("uasg_153167.json")["resultado"][0]
    orgao_cp2 = carregar_fixture("pncp_orgao_42414284000102.json")
    forn_reserva = extrair_fornecedor_pncp(carregar_fixture("pncp_resultados_exemplo.json"))

    avaliado = avaliar_item(
        item_cp2,
        unidades_ep2=None,
        uasg_info=uasg_cp2,
        esfera_id=orgao_cp2["esferaId"],
        fornecedor_reserva=forn_reserva,
        saldo_consultado=True,
        uf_carona="RJ",
        municipio_ibge_carona=3304557,
        data_referencia=date(2026, 12, 23),
    )

    assert avaliado["ata"] == "00022/2025"
    assert avaliado["link_ata_pncp"] == "https://pncp.gov.br/app/atas/42414284000102/2025/202/3"
    assert avaliado["link_compra_pncp"] == "https://pncp.gov.br/app/editais/42414284000102/2025/000202"
    assert gerar_links_pncp("invalido", "invalido") == ("", "")
    assert avaliado["dias_para_vencer"] == 7
    assert avaliado["esfera_eh_federal"] is True
    assert avaliado["proximidade_rotulo"] == "Mesmo município"
    assert avaliado["fornecedor_cnpj"] == "18031025000118"
    assert avaliado["limite_50_pct"] == 4.5
    assert avaliado["limite_global_lei"] == 18.0
    assert avaliado["max_universidade"] is None
    assert "Vence em menos de 15 dias" in avaliado["alertas"]
    assert "Saldo/adesão: conferir" in avaliado["alertas"]
    assert any("diverge do dobro da qtd." in a for a in avaliado["alertas"])

    filtrados = aplicar_filtros([avaliado], FiltrosBusca())
    assert len(filtrados) == 1
    assert aplicar_filtros([avaliado], FiltrosBusca(saldo_min=5)) == []
    assert aplicar_filtros([avaliado], FiltrosBusca(ufs_gerenciador=("MG",))) == []
    assert aplicar_filtros([avaliado], FiltrosBusca(ufs_gerenciador=("RJ",))) == [avaliado]


def test_pontuacao_oportunidade_e_ordenacoes():
    # Item 1: mesmo município, preço bom, saldo alto, muita vigência
    item_top = {
        "valor_unitario": 100.0,
        "max_universidade": 10.0,
        "dias_para_vencer": 180,
        "uf": "RJ",
        "codigo_municipio_ibge": 3304557,
        "nota_proximidade": 100.0,
        "proximidade_nivel": 0,
        "distancia_km": 0.0,
    }
    # Item 2: outro estado distante, preço alto, saldo baixo, pouca vigência
    item_baixo = {
        "valor_unitario": 400.0,
        "max_universidade": 1.0,
        "dias_para_vencer": 5,
        "uf": "AM",
        "codigo_municipio_ibge": 1302603,
        "nota_proximidade": 15.0,
        "proximidade_nivel": 3,
        "distancia_km": 2849.0,
    }
    # Item 3: sem saldo (parcial)
    item_parcial = {
        "valor_unitario": 100.0,
        "max_universidade": None,
        "dias_para_vencer": 180,
        "uf": "RJ",
        "codigo_municipio_ibge": 3304557,
        "nota_proximidade": 100.0,
        "proximidade_nivel": 0,
        "distancia_km": 0.0,
    }

    pontuados = calcular_pontuacao_oportunidade(
        [item_baixo, item_parcial, item_top],
        saldo_desejado=2.0,
        pesos=PesosRanking(),
        uf_carona="RJ",
        municipio_ibge_carona=3304557,
    )
    ords = ordenar_itens(pontuados, "oportunidade_desc")
    assert ords[0]["pontuacao_oportunidade"] > 90.0
    assert ords[0]["oportunidade_rotulo"].startswith("Alta (")
    assert "(parcial)" not in ords[0]["oportunidade_rotulo"]
    assert ords[-1]["oportunidade_rotulo"].startswith("Baixa (")
    assert any("(parcial)" in x["oportunidade_rotulo"] for x in ords)

    prox_ord = ordenar_itens(pontuados, "proximidade_asc")
    assert prox_ord[0]["uf"] == "RJ"
    assert prox_ord[-1]["uf"] == "AM"

    # Peso 100% em preço inverte preferência se preço do distante for menor
    barato_longe = dict(item_baixo, valor_unitario=50.0)
    p_preco = calcular_pontuacao_oportunidade(
        [item_top, barato_longe],
        pesos=PesosRanking(proximidade=0, preco=100, saldo=0, vigencia=0),
        uf_carona="RJ",
        municipio_ibge_carona=3304557,
    )
    assert ordenar_itens(p_preco, "oportunidade_desc")[0]["uf"] == "AM"

    # Quando CNPJ do fornecedor foi consultado, a sede do fornecedor entra na proximidade (60%)
    item_com_forn = dict(item_baixo, fornecedor_cnpj="18031025000118", valor_unitario=100.0)
    p_forn = calcular_pontuacao_oportunidade(
        [item_com_forn],
        uf_carona="RJ",
        municipio_ibge_carona=3304557,
        contatos_fornecedores={
            "18031025000118": {"cidade": "Rio de Janeiro", "uf": "RJ", "email": "a@b.com", "telefone": ""}
        },
    )
    assert "Forn.: Mesmo município" in p_forn[0]["proximidade_rotulo"]
    assert p_forn[0]["nota_proximidade"] > 60.0


def test_deduplicacao_vencidos_e_ordenacao():
    janela1 = carregar_fixture("arp_item_630010_janela1.json")["resultado"]
    janela2 = carregar_fixture("arp_item_630010_janela2.json")["resultado"]

    assert len(deduplicar_itens_arp([janela1[0], janela1[0], janela1[1]])) == 2

    avaliados_j2 = [avaliar_item(x, esfera_id="F", data_referencia=date(2026, 12, 23)) for x in janela2]
    assert aplicar_filtros(avaliados_j2, FiltrosBusca(so_adesao=False, saldo_min=0, dias_min_vencimento=0)) == []

    a = {"valor_unitario": 200.0, "max_universidade": None, "dias_para_vencer": 10}
    b = {"valor_unitario": 500.0, "max_universidade": 8.0, "dias_para_vencer": 40}
    c = {"valor_unitario": 100.0, "max_universidade": 3.0, "dias_para_vencer": 20}
    assert [x["valor_unitario"] for x in ordenar_itens([a, b, c], "preco_asc")] == [100.0, 200.0, 500.0]
    assert [x["max_universidade"] for x in ordenar_itens([a, b, c], "saldo_desc")] == [8.0, 3.0, None]
    assert [x["dias_para_vencer"] for x in ordenar_itens([a, b, c], "vigencia_desc")] == [40, 20, 10]
    assert [x["dias_para_vencer"] for x in ordenar_itens([a, b, c], "vigencia_asc")] == [10, 20, 40]

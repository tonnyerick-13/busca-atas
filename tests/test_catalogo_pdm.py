"""Testes do catálogo local de PDMs (sincronização com checkpoint e busca sem acento)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from src.catalogo_pdm import CatalogoPDM


def test_sincronizar_e_buscar_pdm_sem_acento(tmp_path: Path):
    sessao = MagicMock()

    p1 = MagicMock()
    p1.status_code = 200
    p1.json.return_value = {
        "totalPaginas": 2,
        "paginasRestantes": 1,
        "resultado": [
            {
                "codigoPdm": 309,
                "nomePdm": "ARMÁRIO AÇO",
                "codigoGrupo": 71,
                "nomeGrupo": "MOBILIÁRIO",
                "codigoClasse": 7110,
                "nomeClasse": "MOBILIÁRIO PARA ESCRITÓRIO",
            },
            {
                "codigoPdm": 500,
                "nomePdm": "CADEIRA ESCRITÓRIO",
                "codigoGrupo": 71,
                "nomeGrupo": "MOBILIÁRIO",
                "codigoClasse": 7110,
                "nomeClasse": "MOBILIÁRIO PARA ESCRITÓRIO",
            },
        ],
    }
    p2 = MagicMock()
    p2.status_code = 200
    p2.json.return_value = {
        "totalPaginas": 2,
        "paginasRestantes": 0,
        "resultado": [
            {
                "codigoPdm": 999,
                "nomePdm": "ESTANTE",
                "codigoGrupo": 71,
                "nomeGrupo": "ARMÁRIO E ESTANTES",
                "codigoClasse": 7125,
                "nomeClasse": "ARMÁRIOS",
            }
        ],
    }
    sessao.get.side_effect = [p1, p2]

    cat = CatalogoPDM(tmp_path / "pdm_test.db", sessao=sessao)
    assert cat.estatisticas()["total"] == 0

    res = cat.sincronizar()
    assert res["erros"] == []
    assert res["total_no_banco"] == 3
    assert cat.estatisticas()["incompleto"] is False

    # Busca sem acento prioriza match exato de nome sobre grupo/classe
    achados = cat.buscar("armario")
    assert [x["codigo_pdm"] for x in achados] == ["309", "999"]

    # Busca por código exato
    por_cod = cat.buscar("500")
    assert por_cod[0]["nome_pdm"] == "CADEIRA ESCRITÓRIO"


def test_sincronizar_salva_checkpoint_quando_falha_pagina_2(tmp_path: Path):
    sessao = MagicMock()
    p1 = MagicMock()
    p1.status_code = 200
    p1.json.return_value = {
        "totalPaginas": 2,
        "paginasRestantes": 1,
        "resultado": [
            {
                "codigoPdm": 309,
                "nomePdm": "ARMÁRIO AÇO",
                "codigoGrupo": 71,
                "nomeGrupo": "MOBILIÁRIO",
                "codigoClasse": 7110,
                "nomeClasse": "MOBILIÁRIO",
            }
        ],
    }
    p_erro = MagicMock()
    p_erro.status_code = 400
    p_erro.text = "erro simulado"
    sessao.get.side_effect = [p1, p_erro]

    cat = CatalogoPDM(tmp_path / "pdm_checkpoint.db", sessao=sessao, tentativas=1)
    res = cat.sincronizar()
    assert len(res["erros"]) == 1
    assert res["total_no_banco"] == 1
    assert cat.estatisticas()["incompleto"] is True
    assert cat.buscar("armario aco")[0]["codigo_pdm"] == "309"

"""Testes da consulta de contatos por CNPJ com cache de 30 dias e limite de 3 novos/min."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from src.cache import CacheSQLite
from src.contatos import (
    ConsultorContatos,
    extrair_contato_brasilapi,
    extrair_contato_cnpj_ws,
    formatar_telefone,
)


def test_formatar_telefone():
    assert formatar_telefone("21", "33144144") == "(21) 3314-4144"
    assert formatar_telefone("21", "999998888") == "(21) 99999-8888"
    assert formatar_telefone("2434020742") == "(24) 3402-0742"
    assert formatar_telefone("", "") == ""


def test_extrair_contatos_cnpj_ws_e_brasilapi():
    ws_mock = {
        "estabelecimento": {
            "email": "VENDAS@EMPRESA.COM.BR",
            "ddd1": "21",
            "telefone1": "33144144",
            "ddd2": None,
            "telefone2": None,
            "cidade": {"nome": "Rio de Janeiro"},
            "estado": {"sigla": "RJ"},
        }
    }
    res_ws = extrair_contato_cnpj_ws(ws_mock)
    assert res_ws["email"] == "vendas@empresa.com.br"
    assert res_ws["telefone"] == "(21) 3314-4144"
    assert res_ws["cidade_uf"] == "Rio de Janeiro/RJ"
    assert "CNPJ.ws" in res_ws["fonte"]

    br_mock = {
        "ddd_telefone_1": "4632112800",
        "ddd_telefone_2": "",
        "municipio": "SAO MIGUEL DO IGUACU",
        "uf": "PR",
    }
    res_br = extrair_contato_brasilapi(br_mock)
    assert res_br["email"] == "conferir"
    assert res_br["telefone"] == "(46) 3211-2800"
    assert res_br["cidade_uf"] == "Sao Miguel Do Iguacu/PR"
    assert "BrasilAPI" in res_br["fonte"]


def test_rate_limit_respeita_maximo_3_novas_e_nao_desconta_cache(tmp_path: Path):
    cache = CacheSQLite(tmp_path / "contatos_test.db")
    sessao = MagicMock()

    def fake_get(url, timeout=20):
        resp = MagicMock()
        resp.status_code = 200
        cnpj = url.rsplit("/", 1)[-1]
        resp.json.return_value = {
            "estabelecimento": {
                "email": f"contato_{cnpj[-4:]}@teste.gov.br",
                "ddd1": "21",
                "telefone1": "33144144",
                "cidade": {"nome": "Rio de Janeiro"},
                "estado": {"sigla": "RJ"},
            }
        }
        return resp

    sessao.get.side_effect = fake_get
    consultor = ConsultorContatos(cache=cache, sessao=sessao)

    cnpjs = [
        "11111111000101",
        "22222222000102",
        "33333333000103",
        "44444444000104",
        "11111111000101",  # duplicado
    ]
    res1 = consultor.consultar_lote(cnpjs)
    assert res1["consultados_agora"] == 3
    assert res1["do_cache"] == 0
    assert res1["adiados_por_limite"] == ["44444444000104"]
    assert res1["segundos_para_liberar"] > 0
    assert len(res1["contatos"]) == 3
    assert sessao.get.call_count == 3

    # Repetir os 3 já consultados não gasta chamadas externas nem slots
    res2 = consultor.consultar_lote(["11111111000101", "22222222000102", "33333333000103"])
    assert res2["do_cache"] == 3
    assert res2["consultados_agora"] == 0
    assert res2["adiados_por_limite"] == []
    assert sessao.get.call_count == 3

"""Testes da Busca rápida (sem saldo) e da reconsulta apenas de itens com 'conferir'."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from src.busca import (
    chave_item_busca,
    executar_busca,
    item_precisa_reconsulta,
    reconsultar_itens,
    reconsultar_itens_cesta,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "api_real"


def _fixture(nome: str):
    return json.loads((FIXTURES_DIR / nome).read_text(encoding="utf-8"))


def test_busca_rapida_pula_endpoint_saldo_e_reconsulta_recupera():
    janela1 = _fixture("arp_item_630010_janela1.json")["resultado"]
    item_cp2 = janela1[0]
    uasg_cp2 = _fixture("uasg_153167.json")["resultado"][0]
    orgao_cp2 = _fixture("pncp_orgao_42414284000102.json")
    resultados_pncp = _fixture("pncp_resultados_exemplo.json")

    cliente = MagicMock()
    cliente.consultar_arp_itens.side_effect = [
        ([item_cp2], []),
        ([], []),
    ]
    cliente.consultar_uasg.return_value = (uasg_cp2, None)
    cliente.consultar_pncp_orgao.return_value = (orgao_cp2, None)
    cliente.consultar_pncp_resultados.return_value = (resultados_pncp, None)

    res = executar_busca(
        ["630010"],
        api_client=cliente,
        incluir_futuras=False,
        consultar_saldo_automatico=False,
        data_referencia=date(2026, 12, 23),
    )
    assert res.modo_busca_rapida is True
    assert cliente.consultar_unidades_item.call_count == 0
    assert len(res.itens_avaliados) == 1
    assert res.itens_avaliados[0]["saldo_consultado"] is False
    assert item_precisa_reconsulta(res.itens_avaliados[0]) is True

    # Agora reconsulta apenas os pendentes e o saldo responde com sucesso
    cliente.consultar_unidades_item.return_value = (
        [{"saldoAdesoes": 8.0, "qtdLimiteAdesao": 18.0, "aceitaAdesao": True, "quantidadeRegistrada": 9.0}],
        None,
    )
    res2, resumo = reconsultar_itens(
        res,
        api_client=cliente,
        uf_carona="RJ",
        municipio_ibge_carona=3304557,
        data_referencia=date(2026, 12, 23),
    )
    assert resumo["tentados"] == 1
    assert resumo["recuperados"] == 1
    assert resumo["ainda_pendentes"] == 0
    assert res2.modo_busca_rapida is False
    assert res2.itens_avaliados[0]["saldo_api"] == 8.0
    assert res2.itens_avaliados[0]["max_universidade"] == 4.5
    assert item_precisa_reconsulta(res2.itens_avaliados[0]) is False


def test_reconsultar_apenas_chaves_selecionadas():
    janela1 = _fixture("arp_item_630010_janela1.json")["resultado"]
    item_a = janela1[0]
    item_b = dict(item_a, numeroAtaRegistroPreco="00099/2026", numeroItem="00001")
    uasg_cp2 = _fixture("uasg_153167.json")["resultado"][0]
    orgao_cp2 = _fixture("pncp_orgao_42414284000102.json")

    cliente = MagicMock()
    cliente.consultar_arp_itens.side_effect = [([item_a, item_b], []), ([], [])]
    cliente.consultar_uasg.return_value = (uasg_cp2, None)
    cliente.consultar_pncp_orgao.return_value = (orgao_cp2, None)
    cliente.consultar_pncp_resultados.return_value = (_fixture("pncp_resultados_exemplo.json"), None)

    res = executar_busca(
        ["630010"],
        api_client=cliente,
        incluir_futuras=False,
        consultar_saldo_automatico=False,
        data_referencia=date(2026, 12, 23),
    )
    alvo = chave_item_busca(res.itens_avaliados[0])
    cliente.consultar_unidades_item.return_value = (
        [{"saldoAdesoes": 5.0, "qtdLimiteAdesao": 18.0, "aceitaAdesao": True, "quantidadeRegistrada": 9.0}],
        None,
    )

    res2, resumo = reconsultar_itens(res, chaves_alvo={alvo}, api_client=cliente, data_referencia=date(2026, 12, 23))
    assert resumo["tentados"] == 1
    assert res2.itens_avaliados[0]["saldo_api"] == 5.0
    assert res2.itens_avaliados[1]["saldo_api"] is None

    # Reconsulta direta da cesta (funciona sem busca prévia)
    atualizados_cesta, resumo_cesta = reconsultar_itens_cesta(
        res2.itens_avaliados,
        api_client=cliente,
        data_referencia=date(2026, 12, 23),
    )
    assert resumo_cesta["tentados"] == 2
    assert all(x["saldo_api"] == 5.0 for x in atualizados_cesta)

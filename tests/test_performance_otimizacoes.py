"""Testes das 5 otimizações de desempenho (cache thread-safe, expansão PDM->CATMAT e corte precoce)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from src.busca import executar_busca, reconsultar_itens_cesta
from src.cache import CacheSQLite


def test_cache_sqlite_thread_safe(tmp_path: Path):
    cache = CacheSQLite(tmp_path / "cache_threads.db")

    def worker(i: int) -> None:
        chave = f"k_{i}"
        cache.salvar(chave, f"https://exemplo/{i}", {"idx": i})
        assert cache.obter(chave, ttl_segundos=60) == {"idx": i}

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(worker, range(40)))

    assert cache.estatisticas()["total_registros"] == 40


def test_expansao_pdm_para_catmat_indexado_e_fallback():
    cliente = MagicMock()
    cliente.consultar_itens_por_pdm.return_value = (
        [
            {"codigoItem": 630010, "descricaoItem": "ARMÁRIO AÇO ROUPEIRO 16 PORTAS CINZA"},
            {"codigoItem": 630011, "descricaoItem": "ARMÁRIO AÇO ROUPEIRO 8 PORTAS"},
            {"codigoItem": 111111, "descricaoItem": "ARMÁRIO AÇO COZINHA"},
        ],
        [],
    )
    cliente.consultar_arp_itens.return_value = ([], [])

    res = executar_busca(
        ["309"],
        tipo_busca="pdm",
        palavras_descricao="roupeiro 16",
        api_client=cliente,
        incluir_futuras=False,
        data_referencia=date(2026, 12, 24),
    )
    assert "PDM expandido para 1 CATMAT(s)" in res.estrategia_busca
    # Deve ter chamado por catmat='630010' nas 2 janelas, nunca codigo_pdm
    for call in cliente.consultar_arp_itens.call_args_list:
        assert call.kwargs.get("catmat") == "630010"
        assert "codigo_pdm" not in call.kwargs

    # Fallback quando 0 CATMATs batem com as palavras
    cliente.reset_mock()
    cliente.consultar_itens_por_pdm.return_value = (
        [{"codigoItem": 111111, "descricaoItem": "ARMÁRIO AÇO COZINHA"}],
        [],
    )
    cliente.consultar_arp_itens.return_value = ([], [])
    res_fb = executar_busca(
        ["309"],
        tipo_busca="pdm",
        palavras_descricao="inexistente xyz",
        api_client=cliente,
        incluir_futuras=False,
        data_referencia=date(2026, 12, 24),
    )
    assert "direta por PDM" in res_fb.estrategia_busca
    for call in cliente.consultar_arp_itens.call_args_list:
        assert call.kwargs.get("codigo_pdm") == "309"


def test_corte_precoce_elimina_chamadas_desnecessarias_de_uasg_e_pncp():
    item_sem_adesao = {
        "numeroAtaRegistroPreco": "00001/2026",
        "codigoUnidadeGerenciadora": "111111",
        "numeroItem": "00001",
        "codigoItem": 630010,
        "descricaoItem": "ARMÁRIO AÇO",
        "valorUnitario": 500.0,
        "maximoAdesao": 0.0,
        "quantidadeHomologadaItem": 10.0,
        "dataVigenciaInicial": "2026-01-01",
        "dataVigenciaFinal": "2027-01-01",
        "niFornecedor": "11111111000111",
        "nomeRazaoSocialFornecedor": "EMP A",
        "numeroControlePncpCompra": "11111111000111-1-000001/2026",
        "itemExcluido": False,
    }
    item_municipal = dict(
        item_sem_adesao,
        numeroAtaRegistroPreco="00002/2026",
        codigoUnidadeGerenciadora="222222",
        maximoAdesao=20.0,
        numeroControlePncpCompra="22222222000122-1-000002/2026",
    )
    item_federal = dict(
        item_sem_adesao,
        numeroAtaRegistroPreco="00003/2026",
        codigoUnidadeGerenciadora="333333",
        maximoAdesao=20.0,
        numeroControlePncpCompra="33333333000133-1-000003/2026",
    )

    cliente = MagicMock()
    cliente.consultar_arp_itens.side_effect = [
        ([item_sem_adesao, item_municipal, item_federal], []),
        ([], []),
    ]
    cliente.consultar_pncp_orgao.side_effect = lambda cnpj, usar_cache=True: (
        ({"esferaId": "M"}, None) if cnpj == "22222222000122" else ({"esferaId": "F"}, None)
    )
    cliente.consultar_uasg.return_value = (
        {"siglaUf": "RJ", "nomeMunicipioIbge": "RIO DE JANEIRO", "codigoMunicipioIbge": 3304557, "cnpjCpfOrgao": "33333333000133"},
        None,
    )

    res = executar_busca(
        ["630010"],
        api_client=cliente,
        incluir_futuras=False,
        consultar_saldo_automatico=False,
        pular_nao_federais=True,
        pular_sem_adesao=True,
        data_referencia=date(2026, 12, 24),
    )

    assert len(res.itens_avaliados) == 1
    assert res.itens_avaliados[0]["ata"] == "00003/2026"
    assert res.pulou_sem_adesao is True
    assert res.pulou_nao_federais is True
    # CNPJ do item sem adesão (111...) nunca foi consultado
    cnpjs_chamados = [c.args[0] for c in cliente.consultar_pncp_orgao.call_args_list]
    assert "11111111000111" not in cnpjs_chamados
    assert set(cnpjs_chamados) == {"22222222000122", "33333333000133"}
    # Apenas a UASG federal (333...) foi consultada
    uasgs_chamadas = [c.args[0] for c in cliente.consultar_uasg.call_args_list]
    assert uasgs_chamadas == ["333333"]
    # Saldo não foi consultado no modo busca rápida
    assert cliente.consultar_unidades_item.call_count == 0


def test_reconsultar_itens_cesta_paralelo():
    cliente = MagicMock()
    cliente.consultar_arp_itens.side_effect = [
        (
            [
                {
                    "numeroAtaRegistroPreco": f"0000{i}/2026",
                    "codigoUnidadeGerenciadora": "153167",
                    "numeroItem": f"0000{i}",
                    "codigoItem": 630010,
                    "descricaoItem": "ARMÁRIO",
                    "valorUnitario": 500.0,
                    "maximoAdesao": 10.0,
                    "quantidadeHomologadaItem": 5.0,
                    "dataVigenciaInicial": "2026-01-01",
                    "dataVigenciaFinal": "2027-01-01",
                    "niFornecedor": "11111111000111",
                    "nomeRazaoSocialFornecedor": "EMP",
                    "numeroControlePncpCompra": "42414284000102-1-000202/2025",
                    "itemExcluido": False,
                }
                for i in range(1, 5)
            ],
            [],
        ),
        ([], []),
    ]
    cliente.consultar_pncp_orgao.return_value = ({"esferaId": "F"}, None)
    cliente.consultar_uasg.return_value = ({"siglaUf": "RJ", "nomeMunicipioIbge": "RIO DE JANEIRO", "codigoMunicipioIbge": 3304557}, None)
    res = executar_busca(["630010"], api_client=cliente, incluir_futuras=False, consultar_saldo_automatico=False, data_referencia=date(2026, 12, 24))

    cliente.consultar_unidades_item.return_value = (
        [{"saldoAdesoes": 4.0, "qtdLimiteAdesao": 10.0, "aceitaAdesao": True, "quantidadeRegistrada": 5.0}],
        None,
    )
    atualizados, resumo = reconsultar_itens_cesta(res.itens_avaliados, api_client=cliente, data_referencia=date(2026, 12, 24))
    assert resumo["tentados"] == 4
    assert resumo["recuperados"] == 4
    assert all(x["saldo_api"] == 4.0 for x in atualizados)

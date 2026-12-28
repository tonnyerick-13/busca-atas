"""Testes da persistência de cestas nomeadas em SQLite."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.busca import chave_item_busca
from src.cestas import RepositorioCestas


def _item_exemplo(ata: str = "00022/2025", fim: date = date(2026, 12, 30), ini: date = date(2025, 12, 30)):
    return {
        "catmat": "630010",
        "ata": ata,
        "uasg": "153167",
        "item": "00039",
        "descricao": "ARMÁRIO AÇO",
        "valor_unitario": 971.0,
        "data_vigencia_inicial": ini,
        "data_vigencia_final": fim,
        "alertas": ["Saldo/adesão: conferir", "Vence em menos de 15 dias"],
    }


def test_crud_cestas_e_validacoes(tmp_path: Path):
    db = tmp_path / "cestas_test.db"
    repo = RepositorioCestas(db)

    padrao = repo.garantir_cesta_padrao()
    assert padrao["nome"] == "Cesta padrão"

    nova = repo.criar_cesta("Mobiliário Dez/2026")
    assert nova["total_itens"] == 0

    with pytest.raises(ValueError):
        repo.criar_cesta("")
    with pytest.raises(ValueError):
        repo.criar_cesta("Mobiliário Dez/2026")

    repo.renomear_cesta(nova["id"], "Mobiliário Laboratório")
    nomes = [c["nome"] for c in repo.listar_cestas()]
    assert "Mobiliário Laboratório" in nomes

    repo.excluir_cesta(nova["id"])
    assert len(repo.listar_cestas()) == 1


def test_adicionar_atualizar_remover_e_recalcular_vigencia(tmp_path: Path):
    db = tmp_path / "cestas_itens.db"
    repo = RepositorioCestas(db)
    cesta = repo.garantir_cesta_padrao()
    cid = cesta["id"]

    item = _item_exemplo(fim=date(2026, 12, 30), ini=date(2025, 12, 30))
    novos, atualizados = repo.adicionar_itens(cid, [item])
    assert (novos, atualizados) == (1, 0)

    # Adicionar o mesmo item novamente faz upsert sem duplicar
    novos2, atualizados2 = repo.adicionar_itens(cid, [dict(item, valor_unitario=950.0)])
    assert (novos2, atualizados2) == (0, 1)

    # Reabre em outra instância numa data posterior ao vencimento
    repo2 = RepositorioCestas(db)
    carregados = repo2.listar_itens(cid, data_referencia=date(2027, 1, 5))
    assert len(carregados) == 1
    assert carregados[0]["valor_unitario"] == 950.0
    assert carregados[0]["dias_para_vencer"] == -6
    assert carregados[0]["situacao_vigencia"] == "Vencida"
    assert "Ata vencida" in carregados[0]["alertas"]
    assert "Vence em menos de 15 dias" not in carregados[0]["alertas"]
    assert "Saldo/adesão: conferir" in carregados[0]["alertas"]

    # Reabre antes do início -> futura
    item_fut = _item_exemplo(ata="00099/2026", ini=date(2027, 1, 10), fim=date(2027, 12, 10))
    repo2.adicionar_itens(cid, [item_fut])
    carregados_fut = repo2.listar_itens(cid, data_referencia=date(2027, 1, 1))
    fut = [x for x in carregados_fut if x["ata"] == "00099/2026"][0]
    assert fut["vigencia_futura"] is True
    assert fut["dias_para_iniciar"] == 9
    assert any("Vigência ainda não iniciada" in a for a in fut["alertas"])

    removidos = repo2.remover_itens(cid, [chave_item_busca(item)])
    assert removidos == 1
    assert len(repo2.listar_itens(cid)) == 1


def test_atualizar_quantidades_e_preservar_ao_reconsultar(tmp_path: Path):
    db = tmp_path / "cestas_qtd.db"
    repo = RepositorioCestas(db)
    cesta = repo.garantir_cesta_padrao()
    cid = cesta["id"]

    item = _item_exemplo()
    chave = chave_item_busca(item)
    repo.adicionar_itens(cid, [item])
    assert repo.listar_itens(cid)[0]["quantidade_desejada"] == 1.0

    assert repo.atualizar_quantidades(cid, {chave: 4.0}) == 1
    assert repo.listar_itens(cid)[0]["quantidade_desejada"] == 4.0

    # Reconsultar saldo (dicionário sem quantidade_desejada) deve preservar a quantidade salva
    item_sem_qtd = dict(item, saldo_api=10.0)
    repo.atualizar_itens(cid, [item_sem_qtd])
    lido = repo.listar_itens(cid)[0]
    assert lido["saldo_api"] == 10.0
    assert lido["quantidade_desejada"] == 4.0


def test_acompanhamento_lote_preservacao_e_historico_fornecedores(tmp_path: Path):
    db = tmp_path / "cestas_acomp.db"
    repo = RepositorioCestas(db)
    c1 = repo.garantir_cesta_padrao()
    c2 = repo.criar_cesta("Segunda Cesta")

    item_a = dict(_item_exemplo(ata="00001/2026"), fornecedor_cnpj="18031025000118", fornecedor_nome="EMPRESA A")
    item_b = dict(_item_exemplo(ata="00002/2026"), fornecedor_cnpj="18031025000118", fornecedor_nome="EMPRESA A")
    item_c = dict(_item_exemplo(ata="00003/2026"), fornecedor_cnpj="00394502000144", fornecedor_nome="EMPRESA B")
    repo.adicionar_itens(c1["id"], [item_a, item_b])
    repo.adicionar_itens(c2["id"], [item_c])

    ka, kb, kc = chave_item_busca(item_a), chave_item_busca(item_b), chave_item_busca(item_c)
    assert repo.marcar_status_em_lote(c1["id"], [ka, kb], "Consultado") == 2

    repo.atualizar_acompanhamento(
        c1["id"],
        {ka: {"status_acompanhamento": "Aceitou", "observacoes_acompanhamento": "Entrega em 20 dias", "quantidade_desejada": 3.0}},
    )
    repo.atualizar_acompanhamento(c2["id"], {kc: {"status_acompanhamento": "Empenhado"}})

    with pytest.raises(ValueError):
        repo.marcar_status_em_lote(c1["id"], [ka], "StatusInexistente")

    # Reconsultar saldo não deve apagar status, observações nem data
    repo.atualizar_itens(c1["id"], [dict(item_a, saldo_api=12.0)])
    lido_a = [x for x in repo.listar_itens(c1["id"]) if chave_item_busca(x) == ka][0]
    assert lido_a["saldo_api"] == 12.0
    assert lido_a["status_acompanhamento"] == "Aceitou"
    assert lido_a["observacoes_acompanhamento"] == "Entrega em 20 dias"
    assert lido_a["quantidade_desejada"] == 3.0
    assert lido_a["data_status_atualizado"] != ""

    # Histórico agregado em todas as cestas
    hist = repo.resumo_historico_fornecedores()
    mapa_hist = {h["cnpj"]: h for h in hist}
    assert mapa_hist["18031025000118"]["aceitou"] == 1
    assert mapa_hist["18031025000118"]["consultado"] == 1
    assert mapa_hist["00394502000144"]["empenhado"] == 1


def test_migracao_tabela_antiga_sem_colunas_encerramento(tmp_path: Path):
    import sqlite3

    db = tmp_path / "cestas_legado.db"
    with sqlite3.connect(str(db)) as conn:
        conn.execute(
            """
            CREATE TABLE cestas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL UNIQUE,
                criada_em TEXT NOT NULL,
                atualizada_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO cestas (nome, criada_em, atualizada_em) VALUES (?, ?, ?)",
            ("Cesta Antiga", "2026-10-01T10:00:00", "2026-10-01T10:00:00"),
        )
        conn.commit()

    repo = RepositorioCestas(db)
    cestas = repo.listar_cestas()
    assert len(cestas) == 1
    assert cestas[0]["nome"] == "Cesta Antiga"
    assert cestas[0]["situacao"] == "ativa"
    assert cestas[0]["arquivada"] is False
    assert cestas[0]["motivo_encerramento"] == ""


def test_diagnosticar_etapa_cesta_todos_casos():
    from src.cestas import diagnosticar_etapa_cesta, item_reprovado_tecnicamente, separar_itens_aptos_e_reprovados

    # 1. Vazia -> pesquisar
    r_vazia = diagnosticar_etapa_cesta([])
    assert r_vazia["etapa"] == "pesquisar"
    assert r_vazia["etapa_indice"] == 1
    assert r_vazia["concluida"] is False

    # 2. Sem saldo -> cesta (Triagem)
    r_sem_saldo = diagnosticar_etapa_cesta(
        [{"valor_unitario": 100.0, "quantidade_desejada": 2.0, "saldo_api": None, "status_acompanhamento": "A consultar"}]
    )
    assert r_sem_saldo["etapa"] == "cesta"
    assert r_sem_saldo["etapa_indice"] == 2
    assert r_sem_saldo["etapa_rotulo"] == "Triagem"
    assert r_sem_saldo["valor_estimado"] == 200.0
    assert r_sem_saldo["itens_aptos"] == 1

    # 3. Saldo ok, sem contato iniciado e pendente de conferência -> conferir
    r_conferir = diagnosticar_etapa_cesta(
        [{"valor_unitario": 100.0, "saldo_api": 5.0, "status_acompanhamento": "A consultar"}]
    )
    assert r_conferir["etapa"] == "conferir"
    assert r_conferir["etapa_indice"] == 3
    assert r_conferir["pendentes_conferencia"] == 1

    # 4. Saldo ok, conferido (Atende) e 'A consultar' -> contatar (Não atende é ignorado)
    itens_mistos = [
        {
            "valor_unitario": 100.0,
            "quantidade_desejada": 2.0,
            "saldo_api": 5.0,
            "status_acompanhamento": "A consultar",
            "verificacao_tecnica_status": "Atende",
        },
        {
            "valor_unitario": 500.0,
            "quantidade_desejada": 5.0,
            "saldo_api": 10.0,
            "status_acompanhamento": "A consultar",
            "verificacao_tecnica_status": "Não atende",
        },
    ]
    aptos, reprovados = separar_itens_aptos_e_reprovados(itens_mistos)
    assert len(aptos) == 1 and len(reprovados) == 1
    assert item_reprovado_tecnicamente(reprovados[0]) is True

    r_contatar = diagnosticar_etapa_cesta(itens_mistos)
    assert r_contatar["etapa"] == "contatar"
    assert r_contatar["etapa_indice"] == 4
    assert r_contatar["itens_aptos"] == 1
    assert r_contatar["reprovados_tecnicos"] == 1
    assert r_contatar["valor_estimado"] == 200.0
    assert "1 a consultar" in r_contatar["pendencia"]

    # 5. Já iniciou contato mesmo com item pendente de conferência -> contatar (não volta para conferir)
    r_ja_contatando = diagnosticar_etapa_cesta(
        [
            {"valor_unitario": 100.0, "saldo_api": 5.0, "status_acompanhamento": "A consultar"},
            {"valor_unitario": 50.0, "saldo_api": 3.0, "status_acompanhamento": "Consultado"},
        ]
    )
    assert r_ja_contatando["etapa"] == "contatar"
    assert r_ja_contatando["etapa_indice"] == 4

    # 6. Nenhum 'A consultar', mas há 'Consultado' -> acompanhar (não concluída)
    r_aguardando = diagnosticar_etapa_cesta(
        [
            {"valor_unitario": 100.0, "saldo_api": 5.0, "status_acompanhamento": "Consultado"},
            {"valor_unitario": 50.0, "saldo_api": 3.0, "status_acompanhamento": "Aceitou"},
        ]
    )
    assert r_aguardando["etapa"] == "acompanhar"
    assert r_aguardando["etapa_indice"] == 5
    assert r_aguardando["concluida"] is False

    # 7. Todos aptos com desfecho (mesmo havendo 'Não atende') -> acompanhar + concluida=True
    r_concluida = diagnosticar_etapa_cesta(
        [
            {"valor_unitario": 100.0, "saldo_api": 5.0, "status_acompanhamento": "Aceitou"},
            {"valor_unitario": 50.0, "saldo_api": 3.0, "status_acompanhamento": "Recusou"},
            {"valor_unitario": 200.0, "saldo_api": 2.0, "status_acompanhamento": "Empenhado"},
            {"valor_unitario": 900.0, "saldo_api": 1.0, "status_acompanhamento": "A consultar", "verificacao_tecnica_status": "Não atende"},
        ]
    )
    assert r_concluida["etapa"] == "acompanhar"
    assert r_concluida["etapa_indice"] == 5
    assert r_concluida["concluida"] is True
    assert r_concluida["etapa_rotulo"] == "Concluída"

    # 8. Todos os itens reprovados ('Não atende') -> conferir
    r_todos_rep = diagnosticar_etapa_cesta(
        [
            {"valor_unitario": 100.0, "saldo_api": 5.0, "verificacao_tecnica_status": "Não atende"},
        ]
    )
    assert r_todos_rep["etapa"] == "conferir"
    assert r_todos_rep["etapa_indice"] == 3
    assert r_todos_rep["itens_aptos"] == 0
    assert r_todos_rep["reprovados_tecnicos"] == 1
    assert r_todos_rep["valor_estimado"] == 0.0


def test_persistencia_docs_pncp_e_migracao_legado(tmp_path: Path):
    import sqlite3

    db = tmp_path / "cestas_docs_legado.db"
    # Simula tabela cesta_item_conferencias antiga sem docs_pncp_json
    with sqlite3.connect(str(db)) as conn:
        conn.execute(
            """
            CREATE TABLE cestas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL UNIQUE,
                criada_em TEXT NOT NULL,
                atualizada_em TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE cesta_itens (
                cesta_id INTEGER NOT NULL,
                chave_item TEXT NOT NULL,
                item_json TEXT NOT NULL,
                adicionado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                PRIMARY KEY (cesta_id, chave_item)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE cesta_item_conferencias (
                cesta_id INTEGER NOT NULL,
                chave_item TEXT NOT NULL,
                ata_trecho_json TEXT NOT NULL DEFAULT '',
                ata_pdf_nome TEXT NOT NULL DEFAULT '',
                ata_pdf_bytes BLOB,
                pacote_json TEXT NOT NULL DEFAULT '',
                atualizado_em TEXT NOT NULL,
                PRIMARY KEY (cesta_id, chave_item)
            )
            """
        )
        conn.commit()

    repo = RepositorioCestas(db)
    cesta = repo.criar_cesta("Teste Docs")
    item = _item_exemplo()
    chave = chave_item_busca(item)
    repo.adicionar_itens(cesta["id"], [item])

    assert repo.listar_chaves_com_docs(cesta["id"]) == set()
    docs_payload = {
        "arquivos_ata": [{"titulo": "Ata Oficial", "url": "https://pncp.gov.br/ata.pdf"}],
        "arquivos_compra": [],
        "detalhe_item": {"unidade_medida": "UN"},
        "compra_meta": {"link_sistema_origem": "https://compras.gov.br/exemplo"},
        "erros": [],
    }
    repo.salvar_conferencia_item(cesta["id"], chave, docs_pncp=docs_payload)

    repo2 = RepositorioCestas(db)
    conf = repo2.obter_conferencia_item(cesta["id"], chave)
    assert conf["docs_pncp"] == docs_payload
    assert repo2.listar_chaves_com_docs(cesta["id"]) == {chave}


def test_encerrar_cancelar_desarquivar_e_garantir_padrao(tmp_path: Path):
    db = tmp_path / "cestas_arq.db"
    repo = RepositorioCestas(db)
    c1 = repo.garantir_cesta_padrao()
    item = dict(_item_exemplo(), saldo_api=10.0, status_acompanhamento="Empenhado")
    repo.adicionar_itens(c1["id"], [item])

    # Cancelar sem motivo deve falhar
    with pytest.raises(ValueError):
        repo.encerrar_cesta(c1["id"], situacao="cancelada", motivo="")

    # Situação inválida deve falhar
    with pytest.raises(ValueError):
        repo.encerrar_cesta(c1["id"], situacao="invalida")

    # Encerrar como cancelada com motivo e observação
    repo.encerrar_cesta(
        c1["id"],
        situacao="cancelada",
        motivo="Sem orçamento disponível",
        observacao="Suspenso pela diretoria",
    )
    todas = repo.listar_cestas()
    c1_arq = [c for c in todas if c["id"] == c1["id"]][0]
    assert c1_arq["situacao"] == "cancelada"
    assert c1_arq["arquivada"] is True
    assert c1_arq["motivo_encerramento"] == "Sem orçamento disponível"
    assert c1_arq["observacao_encerramento"] == "Suspenso pela diretoria"
    assert c1_arq["encerrada_em"] != ""
    assert repo.listar_cestas(apenas_ativas=True) == []

    # garantir_cesta_padrao cria nova cesta ativa sem colidir com nome arquivado
    c2 = repo.garantir_cesta_padrao()
    assert c2["id"] != c1["id"]
    assert c2["arquivada"] is False

    # resumo traz diagnóstico pronto
    com_resumo = repo.listar_cestas_com_resumo()
    mapa_res = {c["id"]: c["resumo"] for c in com_resumo}
    assert mapa_res[c1["id"]]["concluida"] is True
    assert mapa_res[c2["id"]]["etapa"] == "pesquisar"

    # Concluir e depois desarquivar
    repo.encerrar_cesta(c2["id"], situacao="concluida", observacao="Tudo certo")
    assert [c for c in repo.listar_cestas() if c["id"] == c2["id"]][0]["situacao"] == "concluida"

    repo.desarquivar_cesta(c1["id"])
    c1_reativada = [c for c in repo.listar_cestas() if c["id"] == c1["id"]][0]
    assert c1_reativada["situacao"] == "ativa"
    assert c1_reativada["arquivada"] is False
    assert c1_reativada["motivo_encerramento"] == ""
    assert c1_reativada["encerrada_em"] == ""


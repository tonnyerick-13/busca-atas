"""Testes de fumaça da interface Streamlit (cadeia lógica: Pesquisar -> Cesta -> Contatar -> Acompanhar)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

from app import OPCAO_TIPO_PDM, _formatar_item_curto, _formatar_nome_limpo, montar_dataframe_exibicao
from src.busca import ResultadoBusca
from src.cestas import RepositorioCestas

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def _init_tmp(self, path: Path) -> None:
    self.db_path = Path(path)
    self.db_path.parent.mkdir(parents=True, exist_ok=True)
    self._inicializar()


def _itens_mock():
    return [
        {
            "oportunidade_rotulo": "Média (62/100) (parcial)",
            "pontuacao_oportunidade": 62.0,
            "proximidade_rotulo": "Mesma UF (RJ)",
            "proximidade_nivel": 1,
            "distancia_km": None,
            "nota_proximidade": 80.0,
            "pdm_rotulo": "309 - ARMÁRIO AÇO",
            "catmat": "630010",
            "ata": "00022/2025",
            "item": "00039",
            "descricao": "ARMÁRIO AÇO",
            "valor_unitario": 971.0,
            "saldo_api": None,
            "max_universidade": None,
            "limite_50_pct": 4.5,
            "qtd_registrada": 9.0,
            "aceita_adesao": "conferir",
            "data_vigencia_inicial": date(2025, 12, 30),
            "data_vigencia_final": date(2026, 12, 30),
            "dias_para_vencer": 7,
            "vigencia_futura": False,
            "dias_para_iniciar": 0,
            "situacao_vigencia": "Vigente",
            "esfera_rotulo": "Federal (F)",
            "esfera_eh_federal": True,
            "uf": "RJ",
            "municipio": "RIO DE JANEIRO",
            "codigo_municipio_ibge": 3304557,
            "orgao_gerenciador": "COLEGIO PEDRO II",
            "uasg": "153167",
            "fornecedor_nome": "EMPRESA A",
            "fornecedor_cnpj": "18031025000118",
            "link_ata_pncp": "https://pncp.gov.br/app/atas/42414284000102/2025/202/3",
            "link_compra_pncp": "https://pncp.gov.br/app/editais/42414284000102/2025/000202",
            "item_excluido": False,
            "alertas": ["Vence em menos de 15 dias", "Saldo/adesão: conferir"],
            "codigo_pncp_ata": "42414284000102-1-000202/2025-000003",
        },
        {
            "oportunidade_rotulo": "Alta (86/100)",
            "pontuacao_oportunidade": 86.0,
            "proximidade_rotulo": "Estado vizinho (~358 km)",
            "proximidade_nivel": 2,
            "distancia_km": 358.0,
            "nota_proximidade": 62.1,
            "pdm_rotulo": "309 - ARMÁRIO AÇO",
            "catmat": "630010",
            "ata": "00099/2026",
            "item": "00001",
            "descricao": "ARMÁRIO AÇO REFORÇADO",
            "valor_unitario": 1200.5,
            "saldo_api": 10.0,
            "max_universidade": 4.5,
            "limite_50_pct": 4.5,
            "qtd_registrada": 9.0,
            "aceita_adesao": "Sim",
            "data_vigencia_inicial": date(2026, 12, 28),
            "data_vigencia_final": date(2027, 12, 28),
            "dias_para_vencer": 370,
            "vigencia_futura": True,
            "dias_para_iniciar": 5,
            "situacao_vigencia": "A iniciar em 5 dia(s)",
            "esfera_rotulo": "Federal (F)",
            "esfera_eh_federal": True,
            "uf": "SP",
            "municipio": "SAO PAULO",
            "codigo_municipio_ibge": 3550308,
            "orgao_gerenciador": "UNIVERSIDADE FEDERAL EXEMPLO",
            "uasg": "153000",
            "fornecedor_nome": "EMPRESA B",
            "fornecedor_cnpj": "00394502000144",
            "link_ata_pncp": "https://pncp.gov.br/app/atas/00394502000144/2026/1/1",
            "link_compra_pncp": "https://pncp.gov.br/app/editais/00394502000144/2026/000001",
            "item_excluido": False,
            "alertas": ["Vigência ainda não iniciada (inicia em 28/12/2026)"],
            "codigo_pncp_ata": "00394502000144-1-000001/2026-000001",
        },
    ]


def test_app_carrega_sem_excecao(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, tmp_path / "cestas.db"),
    )
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.run()
    assert not at.exception

    chaves_sb = {b.key for b in at.sidebar.button}
    assert "nav_etapa_pesquisar" in chaves_sb
    assert "nav_etapa_cesta" in chaves_sb
    assert "nav_etapa_contatar" in chaves_sb
    assert "nav_etapa_acompanhar" in chaves_sb
    assert "btn_sb_gerenciar_cestas" in chaves_sb
    assert "btn_sb_nova_cesta" in chaves_sb
    assert at.session_state["cesta_ativa_id"] is None
    assert at.session_state["filtro_codigos_catmat"] == ""
    assert at.get_by_key("nav_etapa_pesquisar").disabled is False
    assert at.get_by_key("nav_etapa_cesta").disabled is True
    assert at.get_by_key("nav_etapa_contatar").disabled is True
    assert at.get_by_key("nav_etapa_acompanhar").disabled is True
    assert any("Nenhuma cesta vinculada" in m.value for m in at.markdown)
    assert any("Arquivadas" in e.label for e in at.sidebar.expander)
    assert any("Pesquisar atas" in h.value for h in at.header)


def test_app_bloqueia_pdm_sem_segundo_filtro(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, tmp_path / "cestas.db"),
    )
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.run()
    assert not at.exception

    seg_tipo = at.get_by_key("filtro_tipo_busca")
    seg_tipo.set_value(OPCAO_TIPO_PDM)
    at.run()
    assert not at.exception

    area_pdm = at.get_by_key("filtro_codigos_pdm")
    area_pdm.set_value("309")
    btn_buscar = at.get_by_key("btn_buscar_atas")
    btn_buscar.click()
    at.run()
    assert not at.exception
    assert any("PDM" in w.value for w in at.warning)


def test_app_navega_entre_4_telas_com_voltar_e_avancar(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.garantir_cesta_padrao()
    itens = _itens_mock()
    repo_tmp.adicionar_itens(cesta["id"], itens)
    repo_tmp.adicionar_itens(
        cesta["id"],
        [dict(itens[0], item="00040", valor_unitario=500.0, descricao="ARMÁRIO AÇO AUXILIAR")],
    )

    df_enxuto = montar_dataframe_exibicao(itens, modo_enxuto=True, contexto="pesquisa")
    df_full = montar_dataframe_exibicao(itens, modo_enxuto=False, contexto="pesquisa")
    assert len(df_enxuto.columns) < len(df_full.columns)
    assert "Saldo adesão (API)" in df_full.columns
    assert isinstance(df_enxuto.iloc[0]["Alertas"], list)
    df_cesta_chk = montar_dataframe_exibicao(
        itens, modo_enxuto=True, incluir_situacao=True, contexto="cesta"
    )
    assert isinstance(df_cesta_chk.iloc[0]["Situação"], list)
    assert isinstance(df_cesta_chk.iloc[0]["Alertas"], list)

    # Tela 1: Pesquisar com resultados e cesta vinculada
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.session_state["cesta_ativa_id"] = int(cesta["id"])
    at.session_state["resultado_busca"] = ResultadoBusca(
        itens_avaliados=itens,
        erros=["Timeout simulado no Endpoint 2"],
        data_busca=datetime(2026, 12, 23, 18, 30, 0),
        catmats=["630010"],
        total_bruto_ativos=2,
        tempo_segundos=4.2,
    )
    at.run()
    assert not at.exception
    assert len(at.dataframe) == 1
    assert any("BUSCA INCOMPLETA" in e.value for e in at.error)
    assert any("Tentar novamente" in b.label for b in at.button)

    # Avançar para Tela 2 (Cesta) pelo botão do rodapé
    at.get_by_key("nav_pesq_avancar").click()
    at.run()
    assert not at.exception
    assert any("Cesta ·" in h.value for h in at.header)
    assert any("Consultar saldo" in b.label for b in at.button)
    assert any("Buscar documentos PNCP" in b.label for b in at.button)

    # Voltar para Pesquisar e avançar novamente
    at.get_by_key("nav_cesta_voltar").click()
    at.run()
    assert not at.exception
    assert any("Pesquisar atas" in h.value for h in at.header)

    at.get_by_key("nav_etapa_cesta").click()
    at.run()
    at.get_by_key("nav_cesta_avancar").click()
    at.run()
    assert not at.exception
    assert any("Contatar fornecedores" in h.value for h in at.header)
    assert len(at.tabs) == 3
    assert any("itens consolidados" in e.label for e in at.expander)
    assert any("Marcar" in b.label and "Consultado" in b.label for b in at.button)

    # Voltar para Cesta pelo botão do rodapé e depois avançar para Acompanhar
    at.get_by_key("nav_contatar_voltar").click()
    at.run()
    assert any("Cesta ·" in h.value for h in at.header)

    at.get_by_key("nav_cesta_avancar").click()
    at.run()
    at.get_by_key("nav_contatar_avancar").click()
    at.run()
    assert not at.exception
    assert any(h.value == "Acompanhar" for h in at.header)
    html_text = "\n".join(str(h.value) for h in at.html)
    assert "A consultar" in html_text
    assert "Empenhado" in html_text

    # Voltar para Contatar
    at.get_by_key("nav_acomp_voltar").click()
    at.run()
    assert any("Contatar fornecedores" in h.value for h in at.header)


def test_app_cesta_arquivada_cancelada_somente_consulta(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_cancel.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    c_ativa = repo_tmp.garantir_cesta_padrao()
    item_cont = dict(
        _itens_mock()[0],
        saldo_api=5.0,
        status_acompanhamento="Consultado",
    )
    repo_tmp.adicionar_itens(c_ativa["id"], [item_cont])
    repo_tmp.encerrar_cesta(
        c_ativa["id"],
        situacao="cancelada",
        motivo="Sem orçamento disponível",
        observacao="Suspenso no exercício",
    )
    repo_tmp.garantir_cesta_padrao()

    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.run()
    assert not at.exception

    # Abre a cesta arquivada pela pasta Arquivadas na lateral
    at.get_by_key(f"sb_cesta_arq_{c_ativa['id']}").click()
    at.run()
    assert not at.exception
    assert any("Cesta cancelada" in w.value for w in at.warning)
    assert any("Sem orçamento disponível" in w.value for w in at.warning)
    assert any("Desarquivar" in b.label for b in at.button)
    assert any("E-mails de cancelamento" in e.label for e in at.expander)
    assert at.data_editor[0].disabled is True


def test_app_nova_busca_limpa_filtros_mantendo_uf(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_ux.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["resultado_busca"] = ResultadoBusca(
        itens_avaliados=_itens_mock(),
        erros=[],
        data_busca=datetime(2026, 12, 23, 18, 30, 0),
        catmats=["630010"],
        total_bruto_ativos=2,
    )
    at.session_state["uf_carona_select"] = "RJ"
    at.run()
    assert not at.exception

    at.get_by_key("btn_nova_busca").click()
    at.run()
    assert not at.exception
    assert "resultado_busca" not in at.session_state
    assert at.session_state["uf_carona_select"] == "RJ"
    assert at.session_state["filtro_codigos_catmat"] == ""


def test_formatadores_visuais_item_e_nome():
    assert _formatar_item_curto("00009") == "9"
    assert _formatar_item_curto("00026") == "26"
    assert _formatar_item_curto("") == "conferir"
    assert (
        _formatar_nome_limpo("SDK SERVICOS DE INFORMATICA LTDA")
        == "SDK Servicos de Informatica Ltda"
    )
    assert _formatar_nome_limpo("EMPRESA DE TESTE S.A.", max_len=18).endswith("…")


def test_app_pesquisa_limpa_gerenciar_e_vincular_desvincular(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_limpo.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.criar_cesta("Mobiliário Existente")
    repo_tmp.adicionar_itens(cesta["id"], [_itens_mock()[0]])

    # Abre limpo mesmo existindo cesta no banco
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.run()
    assert not at.exception
    assert at.session_state["cesta_ativa_id"] is None
    assert at.session_state["filtro_codigos_catmat"] == ""
    assert at.get_by_key("nav_etapa_cesta").disabled is True

    # Com resultados e sem cesta vinculada, botão envia via diálogo
    at.session_state["resultado_busca"] = ResultadoBusca(
        itens_avaliados=_itens_mock(),
        erros=[],
        data_busca=datetime(2026, 12, 23, 18, 30, 0),
        catmats=["630010"],
        total_bruto_ativos=2,
    )
    at.run()
    assert not at.exception
    assert "Enviar para uma cesta" in at.get_by_key("btn_add_cesta").label

    # Abrir Gerenciar cestas funciona sem cesta ativa
    at.get_by_key("btn_sb_gerenciar_cestas").click()
    at.run()
    assert not at.exception

    # Clicar na cesta na lateral vincula e abre na etapa diagnosticada (Cesta, pois saldo_api=None)
    at.get_by_key(f"sb_cesta_{cesta['id']}").click()
    at.run()
    assert not at.exception
    assert at.session_state["cesta_ativa_id"] == int(cesta["id"])
    assert any("Cesta · Mobiliário Existente" in h.value for h in at.header)
    assert at.get_by_key("nav_etapa_cesta").disabled is False

    # Clicar em Desvincular volta para pesquisa avulsa sem apagar a cesta
    at.get_by_key("btn_ctx_desvincular").click()
    at.run()
    assert not at.exception
    assert at.session_state["cesta_ativa_id"] is None
    assert at.session_state["etapa_atual"] == "pesquisar"
    assert len(RepositorioCestas(db_tmp).listar_cestas()) == 1


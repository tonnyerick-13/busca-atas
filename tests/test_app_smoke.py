"""Testes de fumaça da interface Streamlit (cadeia lógica: Pesquisar -> Triagem -> Conferir -> Contatar -> Acompanhar)."""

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
    assert "nav_etapa_conferir" in chaves_sb
    assert "nav_etapa_contatar" in chaves_sb
    assert "nav_etapa_acompanhar" in chaves_sb
    assert "btn_sb_gerenciar_cestas" in chaves_sb
    assert "btn_sb_nova_cesta" in chaves_sb
    assert at.session_state["cesta_ativa_id"] is None
    assert at.session_state["filtro_codigos_catmat"] == ""
    assert at.get_by_key("nav_etapa_pesquisar").disabled is False
    assert at.get_by_key("nav_etapa_cesta").disabled is True
    assert at.get_by_key("nav_etapa_conferir").disabled is True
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


def test_app_navega_entre_5_telas_com_voltar_e_avancar(monkeypatch, tmp_path: Path):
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
    assert isinstance(df_cesta_chk.iloc[0]["Conferência"], list)
    assert "Qtd. desejada" in df_cesta_chk.columns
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

    # Avançar para Tela 2 (Triagem) pelo botão do rodapé
    at.get_by_key("nav_pesq_avancar").click()
    at.run()
    assert not at.exception
    assert any("Triagem ·" in h.value for h in at.header)
    assert any("Consultar saldo" in b.label for b in at.button)
    assert any("Quantidades desejadas" in m.value for m in at.markdown)
    assert len(at.data_editor) == 1

    # Atalho opcional: Pular para Contatar direto de Triagem
    at.get_by_key("nav_cesta_extra").click()
    at.run()
    assert not at.exception
    assert any("Contatar fornecedores" in h.value for h in at.header)
    assert len(at.tabs) == 2

    # Voltar para Conferir (Tela 3)
    at.get_by_key("nav_contatar_voltar").click()
    at.run()
    assert not at.exception
    assert any("Conferência técnica ·" in h.value for h in at.header)
    assert any("Buscar documentos PNCP" in b.label for b in at.button)

    # Voltar para Triagem e para Pesquisar
    at.get_by_key("nav_conferir_voltar").click()
    at.run()
    assert any("Triagem ·" in h.value for h in at.header)

    at.get_by_key("nav_cesta_voltar").click()
    at.run()
    assert not at.exception
    assert any("Pesquisar atas" in h.value for h in at.header)

    # Ir para Triagem -> Conferir -> Contatar -> Acompanhar
    at.get_by_key("nav_etapa_cesta").click()
    at.run()
    at.get_by_key("nav_cesta_avancar").click()
    at.run()
    assert any("Conferência técnica ·" in h.value for h in at.header)

    at.get_by_key("nav_conferir_avancar").click()
    at.run()
    assert not at.exception
    assert any("Contatar fornecedores" in h.value for h in at.header)
    assert len(at.tabs) == 2
    assert any("itens consolidados" in e.label for e in at.expander)
    assert any("Marcar" in b.label and "Consultado" in b.label for b in at.button)

    # Avançar para Tela 5 (Acompanhar)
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

    # Clicar na cesta na lateral vincula e abre na etapa diagnosticada (Triagem, pois saldo_api=None)
    at.get_by_key(f"sb_cesta_{cesta['id']}").click()
    at.run()
    assert not at.exception
    assert at.session_state["cesta_ativa_id"] == int(cesta["id"])
    assert any("Triagem · Mobiliário Existente" in h.value for h in at.header)
    assert at.get_by_key("nav_etapa_cesta").disabled is False

    # Clicar em Desvincular volta para pesquisa avulsa sem apagar a cesta
    at.get_by_key("btn_ctx_desvincular").click()
    at.run()
    assert not at.exception
    assert at.session_state["cesta_ativa_id"] is None
    assert at.session_state["etapa_atual"] == "pesquisar"
    assert len(RepositorioCestas(db_tmp).listar_cestas()) == 1


def test_app_conferencia_tecnica_equivalencia_na_cesta(monkeypatch, tmp_path: Path):
    import io
    import zipfile

    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_equiv.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.criar_cesta("Armários Teste")
    item_mock = dict(
        _itens_mock()[0],
        saldo_api=5.0,
        link_sistema_origem="https://cnetmobile.estaleiro.serpro.gov.br/comprasnet-web/public/landing?destino=acompanhamento-compra&compra=15316705900222025",
    )
    repo_tmp.adicionar_itens(cesta["id"], [item_mock])

    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.session_state["cesta_ativa_id"] = int(cesta["id"])
    at.session_state["etapa_atual"] = "conferir"
    at.run()
    assert not at.exception
    assert any(lb.value == "Compras.gov.br" for lb in at.link_button)

    chave_seg = "00022_2025_153167_00039_630010"
    cid = int(cesta["id"])

    # Preenche especificação da UASG e envia ZIP com proposta + CND
    at.get_by_key(f"esp_uasg_{cid}_{chave_seg}").set_value(
        "Armário de aço 2 portas, altura 198cm, chapa 24, 4 prateleiras reguláveis."
    ).run()
    assert not at.exception

    buf_zip = io.BytesIO()
    with zipfile.ZipFile(buf_zip, "w") as zf:
        zf.writestr("Proposta_Empresa_Item39.txt", b"Item 39: Armario aco chapa 24, 198cm, 4 prateleiras.")
        zf.writestr("CND_Federal.pdf", b"%PDF-1.4 fake")

    at.get_by_key(f"up_prop_{cid}_{chave_seg}").upload("pacote_empresa.zip", buf_zip.getvalue()).run()
    assert not at.exception

    # Gera o pacote de comparação assistido
    at.get_by_key(f"btn_gerar_pacote_{cid}_{chave_seg}").click().run()
    assert not at.exception
    assert any("Pacote pronto" in s.value for s in at.success)
    assert any("Armario aco chapa 24" in c.value for c in at.code)

    # Salva conferência técnica na cesta
    at.get_by_key(f"seg_tec_{cid}_{chave_seg}").set_value("Atende").run()
    at.get_by_key(f"par_tec_{cid}_{chave_seg}").set_value("Equivalência confirmada na proposta.").run()
    at.get_by_key(f"btn_salvar_tec_{cid}_{chave_seg}").click().run()
    assert not at.exception

    salvo = RepositorioCestas(db_tmp).listar_itens(cid)[0]
    assert salvo["verificacao_tecnica_status"] == "Atende"
    assert "Equivalência confirmada" in salvo["verificacao_tecnica_parecer"]
    assert "chapa 24" in salvo["especificacao_uasg"]

    # Simula reabrir o aplicativo em nova sessão: anexos e pacote salvo devem aparecer automaticamente
    at2 = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at2.session_state["uf_carona_select"] = "PR"
    at2.session_state["cesta_ativa_id"] = cid
    at2.session_state["etapa_atual"] = "conferir"
    at2.run()
    assert not at2.exception
    assert any("Proposta_Empresa_Item39.txt" in c.label for c in at2.checkbox)
    assert any("Armario aco chapa 24" in c.value for c in at2.code)
    assert any("Pacote pronto" in s.value for s in at2.success)


def test_app_persiste_uasg_uf_entre_sessoes_e_autopreenche_uf_da_uasg(monkeypatch, tmp_path: Path):
    import src.api_client as api_mod
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_orgao.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )
    monkeypatch.setattr(
        api_mod.ApiClient,
        "consultar_uasg",
        lambda self, codigo_uasg, usar_cache=True: (
            {
                "codigoUasg": str(codigo_uasg),
                "nomeUasg": "UNIVERSIDADE FEDERAL DE TESTE",
                "siglaUf": "MG",
                "nomeMunicipioIbge": "BELO HORIZONTE",
                "codigoMunicipioIbge": 3106200,
            },
            None,
        ),
    )

    # Sessão 1: abre sem UF -> abre diálogo do órgão, informa UASG e salva sem escolher UF manualmente
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.run()
    assert not at.exception
    at.get_by_key("dlg_input_uasg").set_value("153079").run()
    assert not at.exception
    assert at.get_by_key("dlg_select_uf_orgao").value == "MG"

    at.get_by_key("dlg_btn_salvar_orgao").click().run()
    assert not at.exception
    assert at.session_state["orgao_uasg_salva"] == "153079"
    assert at.session_state["uf_carona_select"] == "MG"

    # Sessão 2 (nova instância do app): já carrega UASG 153079 e UF MG automaticamente
    at2 = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at2.run()
    assert not at2.exception
    assert at2.session_state["orgao_uasg_salva"] == "153079"
    assert at2.session_state["uf_carona_select"] == "MG"
    assert at2.session_state["orgao_onboarding_mostrado"] is True
    assert any("UNIVERSIDADE FEDERAL DE TESTE" in m.value for m in at2.sidebar.markdown)


def test_app_analise_ia_um_clique_modo_hibrido(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod
    import src.ia_equivalencia as ia_mod

    db_tmp = tmp_path / "cestas_ia.db"
    cfg_ia_tmp = tmp_path / "ia_config.json"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ia_mod, "CAMINHO_CONFIG_IA_PADRAO", cfg_ia_tmp)
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.criar_cesta("Cesta IA Híbrida")
    item_mock = dict(_itens_mock()[0], saldo_api=5.0)
    repo_tmp.adicionar_itens(cesta["id"], [item_mock])
    cid = int(cesta["id"])
    chave_seg = "00022_2025_153167_00039_630010"

    # Sem chave configurada: exibe somente modo assistido (sem botão de 1 clique)
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.session_state["cesta_ativa_id"] = cid
    at.session_state["etapa_atual"] = "conferir"
    at.run()
    assert not at.exception
    assert not any("Analisar com IA agora" in b.label for b in at.button)
    assert any("Gerar pacote de comparação" in b.label for b in at.button)

    # Com chave salva localmente + mock da chamada Gemini: botão 1 clique aparece e salva parecer
    chave_falsa = "tok_" + "app_" + "5678"
    ia_mod.salvar_config_ia(api_key=chave_falsa, modelo="gemini-flash-latest", caminho=cfg_ia_tmp)
    monkeypatch.setattr(
        ia_mod,
        "analisar_equivalencia_gemini",
        lambda **kwargs: ia_mod.ResultadoAnaliseIA(
            sucesso=True,
            parecer_markdown=(
                "1. **Veredito preliminar:** `APROVADO COM RESSALVAS / DILIGÊNCIA`\n\n"
                "| Requisito | Documento | Classificação |\n|---|---|---|\n"
                "| Chapa 24 | Não informado | CONFERIR |"
            ),
            status_sugerido="Ressalvas",
            modelo_usado="gemini-flash-latest",
            arquivos_enviados_binario=["Proposta.pdf"],
            tokens_entrada=800,
            tokens_saida=200,
            tempo_segundos=12.4,
        ),
    )

    at2 = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at2.session_state["uf_carona_select"] = "PR"
    at2.session_state["cesta_ativa_id"] = cid
    at2.session_state["etapa_atual"] = "conferir"
    at2.session_state[f"tabs_cesta_det_{cid}"] = "Conferir equivalência"
    at2.run()
    assert not at2.exception
    assert any("Analisar com IA agora" in b.label for b in at2.button)
    assert at2.get_by_key(f"chk_vis_ia_{cid}_{chave_seg}").value is False

    at2.get_by_key(f"esp_uasg_{cid}_{chave_seg}").set_value("Armário de aço chapa 24, 2 portas.").run()
    at2.get_by_key(f"btn_analisar_ia_{cid}_{chave_seg}").click().run()
    assert not at2.exception
    assert at2.session_state[f"tabs_cesta_det_{cid}"] == "Conferir equivalência"

    salvo = RepositorioCestas(db_tmp).listar_itens(cid)[0]
    assert salvo["verificacao_tecnica_status"] == "Ressalvas"
    assert "APROVADO COM RESSALVAS" in salvo["verificacao_tecnica_parecer"]
    assert any("Visualizar parecer formatado" in e.label for e in at2.expander)
    assert any("APROVADO COM RESSALVAS" in m.value for m in at2.markdown)
    assert any("Baixar parecer (.docx)" in b.label for b in at2.get("download_button"))


def test_app_abrir_configuracoes_na_pesquisa_sem_chave_duplicada(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod
    import src.ia_equivalencia as ia_mod

    db_tmp = tmp_path / "cestas_cfg.db"
    cfg_ia_tmp = tmp_path / "ia_config.json"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ia_mod, "CAMINHO_CONFIG_IA_PADRAO", cfg_ia_tmp)
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.run()
    assert not at.exception
    assert at.session_state["etapa_atual"] == "pesquisar"

    # Abrir Configurações estando na tela 1 · Pesquisar não pode gerar StreamlitDuplicateElementKey
    at.get_by_key("btn_sb_config").click().run()
    assert not at.exception
    assert any("Salvar chave IA" in b.label for b in at.button)

    # Salvar chave fictícia no diálogo funciona sem erros
    chave_falsa = "tok_" + "cfg_" + "1234"
    at.get_by_key("dlg_input_gemini_key").set_value(chave_falsa).run()
    assert not at.exception
    at.get_by_key("dlg_btn_salvar_ia").click().run()
    assert not at.exception
    assert ia_mod.carregar_config_ia(cfg_ia_tmp)["api_key"] == chave_falsa


def test_app_aplicar_especificacao_toda_cesta_sem_erro_widget_instanciado(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod
    import src.equivalencia as eq_mod

    db_tmp = tmp_path / "cestas_aplicar_esp.db"
    regras_tmp = tmp_path / "regras_comparacao.md"
    monkeypatch.setattr(eq_mod, "CAMINHO_REGRAS_PADRAO", regras_tmp)
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.criar_cesta("Cesta Múltiplos Itens")
    item_1 = dict(_itens_mock()[0], saldo_api=5.0)
    item_2 = dict(_itens_mock()[0], item="00040", saldo_api=8.0)
    repo_tmp.adicionar_itens(cesta["id"], [item_1, item_2])
    cid = int(cesta["id"])
    chave_seg_1 = "00022_2025_153167_00039_630010"

    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.session_state["cesta_ativa_id"] = cid
    at.session_state["etapa_atual"] = "conferir"
    at.session_state[f"tabs_cesta_det_{cid}"] = "Conferir equivalência"
    at.run()
    assert not at.exception

    texto_esp = "Armário de aço 2 portas, chapa 24, altura 198cm."
    at.get_by_key(f"esp_uasg_{cid}_{chave_seg_1}").set_value(texto_esp).run()
    assert not at.exception

    # Clicar em "Aplicar a toda a cesta" não pode gerar StreamlitWidgetAlreadyInstantiatedError nem resetar a aba
    at.get_by_key(f"btn_aplicar_esp_cesta_{cid}_{chave_seg_1}").click().run()
    assert not at.exception
    assert at.session_state[f"tabs_cesta_det_{cid}"] == "Conferir equivalência"

    # Próximo rerun (quando msg_cesta some) também deve manter a aba ativa
    at.run()
    assert not at.exception
    assert at.session_state[f"tabs_cesta_det_{cid}"] == "Conferir equivalência"

    itens_salvos = RepositorioCestas(db_tmp).listar_itens(cid)
    assert len(itens_salvos) == 2
    assert all(it["especificacao_uasg"] == texto_esp for it in itens_salvos)

    # Clicar em "Restaurar padrão" das regras também não pode gerar erro nem resetar a aba
    eq_mod.salvar_regras_comparacao("Regras customizadas de teste", caminho=regras_tmp)
    at.get_by_key(f"btn_restaurar_regras_{cid}_{chave_seg_1}").click().run()
    assert not at.exception
    assert eq_mod.carregar_regras_comparacao(regras_tmp) == eq_mod.REGRAS_COMPARACAO_PADRAO
    assert at.session_state[f"tabs_cesta_det_{cid}"] == "Conferir equivalência"

    # Trocar de item na lista mestre deve manter a aba "Conferir equivalência"
    at.get_by_key(f"btn_pncp_mestre_{cid}_1").click().run()
    assert not at.exception
    assert at.session_state[f"tabs_cesta_det_{cid}"] == "Conferir equivalência"


def test_app_nao_atende_excluido_de_contatar_e_acompanhar_preservado(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_reprov.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.criar_cesta("Cesta Reprovação")
    item_apto = dict(
        _itens_mock()[0],
        saldo_api=10.0,
        valor_unitario=100.0,
        quantidade_desejada=2.0,
        fornecedor_nome="FORNECEDOR APTO",
        fornecedor_cnpj="18031025000118",
        verificacao_tecnica_status="Atende",
    )
    item_rep = dict(
        _itens_mock()[1],
        saldo_api=10.0,
        valor_unitario=500.0,
        quantidade_desejada=5.0,
        fornecedor_nome="FORNECEDOR REPROVADO",
        fornecedor_cnpj="00394502000144",
        verificacao_tecnica_status="Não atende",
        verificacao_tecnica_parecer="Dimensão incompatível com o DFD.",
    )
    repo_tmp.adicionar_itens(cesta["id"], [item_apto, item_rep])
    cid = int(cesta["id"])

    # Em 4 · Contatar: apenas item apto aparece em Contatos e Rascunhos
    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.session_state["cesta_ativa_id"] = cid
    at.session_state["etapa_atual"] = "contatar"
    at.run()
    assert not at.exception
    assert any("Não atende" in i.value and "excluídos automaticamente" in i.value for i in at.info)
    assert any("1** rascunho(s)" in c.value for c in at.caption)
    df_contatos = at.dataframe[0].value
    assert len(df_contatos) == 1
    assert df_contatos.iloc[0]["Fornecedor"] == "FORNECEDOR APTO"
    assert not any("FORNECEDOR REPROVADO" in e.label for e in at.expander)

    # Em 5 · Acompanhar: valor ativo é R$ 200,00 (2 * 100), reprovado fica recolhido no expander
    at.get_by_key("nav_contatar_avancar").click().run()
    assert not at.exception
    html_text = "\n".join(str(h.value) for h in at.html)
    assert "R$ 200,00" in html_text
    assert "R$ 2.700,00" not in html_text
    assert len(at.data_editor[0].value) == 1
    assert any("Itens reprovados na conferência técnica" in e.label for e in at.expander)




def test_app_filtro_conferencia_tecnica_em_contatar(monkeypatch, tmp_path: Path):
    import src.cestas as cestas_mod

    db_tmp = tmp_path / "cestas_filtro_contatar.db"
    monkeypatch.setattr(
        cestas_mod.RepositorioCestas,
        "__init__",
        lambda self, db_path=None: _init_tmp(self, db_tmp),
    )

    repo_tmp = RepositorioCestas(db_tmp)
    cesta = repo_tmp.criar_cesta("Cesta Filtro Contatar")
    base = _itens_mock()[0]
    itens = [
        dict(
            base,
            ata="00001/2026",
            item="00001",
            saldo_api=10.0,
            fornecedor_nome="FORN ATENDE",
            fornecedor_cnpj="18031025000118",
            verificacao_tecnica_status="Atende",
        ),
        dict(
            base,
            ata="00002/2026",
            item="00002",
            saldo_api=10.0,
            fornecedor_nome="FORN RESSALVAS",
            fornecedor_cnpj="00394502000144",
            verificacao_tecnica_status="Ressalvas",
        ),
        dict(
            base,
            ata="00003/2026",
            item="00003",
            saldo_api=10.0,
            fornecedor_nome="FORN PENDENTE",
            fornecedor_cnpj="42414284000102",
            verificacao_tecnica_status="Não verificada",
        ),
        dict(
            base,
            ata="00004/2026",
            item="00004",
            saldo_api=10.0,
            fornecedor_nome="FORN NAO ATENDE",
            fornecedor_cnpj="76206606000140",
            verificacao_tecnica_status="Não atende",
        ),
    ]
    repo_tmp.adicionar_itens(cesta["id"], itens)
    cid = int(cesta["id"])

    at = AppTest.from_file(str(APP_PATH), default_timeout=15)
    at.session_state["uf_carona_select"] = "PR"
    at.session_state["cesta_ativa_id"] = cid
    at.session_state["etapa_atual"] = "contatar"
    at.run()
    assert not at.exception

    # Padrão: todos os aptos (3 fornecedores, sem FORN NAO ATENDE)
    df_todos = at.dataframe[0].value
    assert set(df_todos["Fornecedor"].tolist()) == {"FORN ATENDE", "FORN RESSALVAS", "FORN PENDENTE"}
    assert "Conferência" in df_todos.columns
    assert any("3** rascunho(s)" in c.value for c in at.caption)
    assert any("sem conferência técnica" in w.value for w in at.warning)

    # Filtro: Atende / Ressalvas (2 fornecedores)
    at.get_by_key(f"filtro_tec_contatar_{cid}").set_value("atende_ressalvas").run()
    assert not at.exception
    df_ar = at.dataframe[0].value
    assert set(df_ar["Fornecedor"].tolist()) == {"FORN ATENDE", "FORN RESSALVAS"}
    assert any("2** rascunho(s)" in c.value for c in at.caption)
    assert not any("sem conferência técnica" in w.value for w in at.warning)

    # Filtro: Somente Atende (1 fornecedor)
    at.get_by_key(f"filtro_tec_contatar_{cid}").set_value("somente_atende").run()
    assert not at.exception
    df_at = at.dataframe[0].value
    assert df_at["Fornecedor"].tolist() == ["FORN ATENDE"]
    assert df_at.iloc[0]["Conferência"] == "Atende"
    assert any("1** rascunho(s)" in c.value for c in at.caption)
    assert not any("sem conferência técnica" in w.value for w in at.warning)

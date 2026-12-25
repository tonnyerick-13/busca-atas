"""Testes automatizados do avaliador de segurança e das blindagens do Busca Atas."""

from __future__ import annotations

import io
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from openpyxl import load_workbook

from scripts import avaliacao_seguranca as av
from scripts import preparar_dados_fase2 as prep
from src.api_client import MAX_PAGINAS_API, ApiClient
from src.busca import ResultadoBusca
from src.cache import CacheSQLite
from src.exportacao import gerar_excel, gerar_excel_cesta, sanitizar_texto_excel
from src.regras import FiltrosBusca, limpar_texto_externo_curto, url_https_segura


def _criar_projeto_limpo(tmp_path: Path) -> Path:
    proj = tmp_path / "proj_seguro"
    proj.mkdir()
    (proj / ".gitignore").write_text(
        "\n".join(
            [
                ".venv/",
                "__pycache__/",
                "*.pyc",
                "cache/",
                "config/",
                "*.db",
                "*.db-wal",
                "*.db-shm",
                "*.db-journal",
                "*.sqlite*",
                "*.xlsx",
                ".env",
                ".env.*",
                ".streamlit/secrets.toml",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    st_dir = proj / ".streamlit"
    st_dir.mkdir()
    (st_dir / "config.toml").write_text(
        '[server]\naddress = "127.0.0.1"\n\n[browser]\ngatherUsageStats = false\n\n[client]\ntoolbarMode = "minimal"\n',
        encoding="utf-8",
    )
    (proj / "requirements.txt").write_text(
        "requests>=2.31.0,<3.0.0\nstreamlit>=1.69.0,<2.0.0\n",
        encoding="utf-8",
    )
    (proj / "app.py").write_text(
        'import html\nimport streamlit as st\nst.html(f"<div>{html.escape(\'seguro\')}</div>")\n',
        encoding="utf-8",
    )
    return proj


def test_projeto_sintetico_limpo_nao_tem_alertas_criticos_ou_altos(tmp_path: Path):
    proj = _criar_projeto_limpo(tmp_path)
    achados = av.executar_avaliacao_completa(proj)
    severidades = {a.id: a.severidade for a in achados}
    assert severidades["SEG-01"] == "OK"
    assert severidades["SEG-02"] == "OK"
    assert severidades["SEG-03"] == "OK"
    assert severidades["SEG-05"] == "OK"
    assert severidades["SEG-07"] == "OK"
    assert severidades["SEG-08"] == "OK"
    assert severidades["SEG-09"] == "OK"
    assert severidades["SEG-10"] == "OK"
    assert severidades["SEG-18"] == "OK"


def test_detecta_chave_api_eval_unsafe_html_e_gitignore_incompleto(tmp_path: Path):
    proj = _criar_projeto_limpo(tmp_path)
    (proj / ".gitignore").write_text("*.db\n", encoding="utf-8")
    token_falso = "ghp_" + ("A1b2C3d4E5" * 4)
    (proj / "app.py").write_text(
        f'import streamlit as st\nAPI_KEY = "{token_falso}"\n'
        'eval("1+1")\n'
        'st.markdown("<b>oi</b>", unsafe_allow_html=True)\n',
        encoding="utf-8",
    )

    achados = av.executar_avaliacao_completa(proj)
    por_id = {a.id: a for a in achados}

    assert por_id["SEG-01"].severidade == "CRITICA"
    assert por_id["SEG-03"].severidade == "ALTA"
    assert por_id["SEG-08"].severidade == "CRITICA"
    assert por_id["SEG-10"].severidade == "ALTA"


def test_url_https_segura_e_limpeza_de_titulos_externos():
    assert url_https_segura("https://pncp.gov.br/app/atas/1/2026/1/1") == "https://pncp.gov.br/app/atas/1/2026/1/1"
    assert url_https_segura("http://pncp.gov.br/inseguro") == ""
    assert url_https_segura("javascript:alert(1)") == ""
    assert url_https_segura("data:text/html,<script>alert(1)</script>") == ""
    assert url_https_segura("https://pncp.gov.br/com espaco") == ""
    assert url_https_segura("https://localhost") == ""
    assert url_https_segura(None) == ""

    limpo = limpar_texto_externo_curto("Edital [Falso](https://malicioso.invalid)\r\nLinha 2")
    assert "[" not in limpo and "]" not in limpo
    assert "\n" not in limpo and "\r" not in limpo

    arqs = ApiClient._normalizar_arquivos_pncp(
        [
            {"titulo": "Ata [Link](https://x.invalid)", "url": "https://pncp.gov.br/arq1.pdf", "dataPublicacaoPncp": "2026-12-20T10:00:00"},
            {"titulo": "Malicioso JS", "url": "javascript:alert(1)"},
            {"titulo": "HTTP sem TLS", "url": "http://pncp.gov.br/arq2.pdf"},
        ]
    )
    assert len(arqs) == 1
    assert arqs[0]["url"] == "https://pncp.gov.br/arq1.pdf"
    assert "[" not in arqs[0]["titulo"]
    assert arqs[0]["data_publicacao"] == "2026-12-20"


def test_excel_bloqueia_injecao_de_formulas_preservando_numeros():
    assert sanitizar_texto_excel("=SUM(1,1)") == "'=SUM(1,1)"
    assert sanitizar_texto_excel("  =CMD|' /C calc'!A0") == "'  =CMD|' /C calc'!A0"
    assert sanitizar_texto_excel("+1+1") == "'+1+1"
    assert sanitizar_texto_excel("-ITEM") == "'-ITEM"
    assert sanitizar_texto_excel("@SUM(1,1)") == "'@SUM(1,1)"
    assert sanitizar_texto_excel("ARMÁRIO DE AÇO") == "ARMÁRIO DE AÇO"
    assert sanitizar_texto_excel(971.5) == 971.5

    item = {
        "oportunidade_rotulo": "Alta (90/100)",
        "proximidade_rotulo": "Mesmo município",
        "pdm_rotulo": "309 - ARMÁRIO",
        "catmat": "630010",
        "ata": "00001/2026",
        "item": "00001",
        "descricao": '=HYPERLINK("https://malicioso.invalid","Clique")',
        "valor_unitario": 250.0,
        "saldo_api": 10.0,
        "max_universidade": 5.0,
        "limite_50_pct": 5.0,
        "qtd_registrada": 10.0,
        "aceita_adesao": "Sim",
        "data_vigencia_inicial": date(2026, 1, 1),
        "data_vigencia_final": date(2026, 12, 31),
        "dias_para_vencer": 20,
        "vigencia_futura": False,
        "esfera_rotulo": "Federal (F)",
        "uf": "RJ",
        "municipio": "RIO DE JANEIRO",
        "orgao_gerenciador": "+ORGAO",
        "uasg": "153167",
        "fornecedor_nome": "@FORNECEDOR",
        "fornecedor_cnpj": "00394502000144",
        "link_ata_pncp": "http://link-inseguro-sem-tls.invalid/ata",
        "link_compra_pncp": "https://pncp.gov.br/app/editais/00394502000144/2026/1",
        "alertas": [],
        "codigo_pncp_ata": "00394502000144-1-000001/2026-000001",
        "quantidade_desejada": 2.0,
        "status_acompanhamento": "Aceitou",
        "observacoes_acompanhamento": "=1+1",
        "data_status_atualizado": "25/12/2026 16:00",
    }
    res = ResultadoBusca(
        itens_avaliados=[item],
        erros=["=ERRO_COM_FORMULA"],
        data_busca=datetime(2026, 12, 25, 16, 0, 0),
        catmats=["630010"],
    )

    for payload in (
        gerar_excel([item], res, FiltrosBusca()),
        gerar_excel_cesta("=CESTA_FORMULA", [item], erros=["=ERRO_CESTA"]),
    ):
        wb = load_workbook(io.BytesIO(payload), data_only=False)
        for aba in wb.sheetnames:
            ws = wb[aba]
            for r in range(1, ws.max_row + 1):
                for c in range(1, ws.max_column + 1):
                    cell = ws.cell(row=r, column=c)
                    assert cell.data_type != "f"
                    if isinstance(cell.value, str):
                        assert not cell.value.startswith(("=", "+", "-", "@"))
                    if cell.hyperlink is not None:
                        assert str(cell.hyperlink.target).startswith("https://")


def test_api_client_bloqueia_http_e_limita_paginacao(tmp_path: Path, monkeypatch):
    cliente = ApiClient(cache=CacheSQLite(tmp_path / "c.db"))
    with pytest.raises(ValueError, match="Protocolo inseguro"):
        cliente._get_json("k", "http://dadosabertos.compras.gov.br/teste", ttl=60)

    monkeypatch.setattr("src.api_client.MAX_PAGINAS_API", 2)
    monkeypatch.setattr(
        cliente,
        "_get_json",
        lambda *a, **kw: {"resultado": [{"codigoItem": 1}], "paginasRestantes": 99},
    )
    itens, erros = cliente.consultar_arp_itens(catmat="630010", dt_min="2026-01-01", dt_max="2026-12-31")
    assert len(itens) == 2
    assert any("limite de segurança de 2 páginas" in e for e in erros)
    assert MAX_PAGINAS_API == 50


def test_download_municipios_rejeita_sha256_adulterado(tmp_path: Path, monkeypatch):
    destino = tmp_path / "municipios_ibge.csv"
    monkeypatch.setattr(prep, "CAMINHO_MUNICIPIOS_CSV", destino)

    falso_resp = MagicMock()
    falso_resp.content = b"codigo_ibge,nome,latitude,longitude,capital,codigo_uf\nadulterado"
    falso_resp.raise_for_status = lambda: None
    monkeypatch.setattr(prep.requests, "get", lambda *a, **kw: falso_resp)

    with pytest.raises(ValueError, match="SHA-256"):
        prep.baixar_municipios(forcar=True)
    assert not destino.exists()


def test_repositorio_real_aprovado_sem_alertas_apos_correcao():
    achados = av.executar_avaliacao_completa(av.ROOT_DIR)
    nao_ok = [a for a in achados if a.severidade not in ("OK", "INFO")]
    assert nao_ok == [], f"Achados pendentes: {[(a.id, a.severidade, a.titulo) for a in nao_ok]}"

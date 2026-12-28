"""Interface Streamlit — Buscador de Atas de Registro de Preços (Lei 14.133/2021)."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.api_client import ApiClient
from src.busca import (
    ResultadoBusca,
    chave_item_busca,
    executar_busca,
    item_precisa_reconsulta,
    reconsultar_itens,
    reconsultar_itens_cesta,
)
from src.cache import CacheSQLite
from src.catalogo_pdm import CatalogoPDM
from src.cestas import (
    MOTIVOS_CANCELAMENTO_CESTA,
    STATUS_ACOMPANHAMENTO,
    STATUS_VERIFICACAO_TECNICA,
    RepositorioCestas,
    diagnosticar_etapa_cesta,
    item_reprovado_tecnicamente,
    separar_itens_aptos_e_reprovados,
)
from src.contatos import LIMITE_CNPJ_WS, ConsultorContatos
from src.equivalencia import (
    ArquivoInspecionado,
    carregar_regras_comparacao,
    extrair_texto_pdf,
    gerar_zip_pacote_equivalencia,
    inspecionar_arquivos_enviados,
    localizar_trecho_item_texto,
    montar_pacote_equivalencia,
    restaurar_regras_comparacao_padrao,
    salvar_regras_comparacao,
)
from src.exportacao import gerar_excel, gerar_excel_cesta
from src.geografia import UFS_BRASIL
from src.ia_equivalencia import (
    MODELO_GEMINI_PADRAO,
    MODELOS_GEMINI_SUGERIDOS,
    analisar_equivalencia_gemini,
    carregar_config_ia,
    listar_modelos_gemini,
    mascarar_chave_api,
    remover_chave_ia,
    salvar_config_ia,
)
from src.modelos_email import (
    MARCADORES_DISPONIVEIS,
    agrupar_itens_para_email,
    carregar_modelos,
    montar_mailto_seguro,
    renderizar_rascunho_grupo,
    restaurar_modelos_padrao,
    salvar_modelos,
)
from src.parecer_docx import gerar_docx_parecer
from src.regras import (
    FiltrosBusca,
    PesosRanking,
    aplicar_filtros,
    calcular_pontuacao_oportunidade,
    extrair_cnpj_pncp_compra,
    extrair_dados_pncp_ata,
    formatar_numero_br,
    limpar_texto_externo_curto,
    normalizar_cnpj,
    normalizar_numero_item,
    ordenar_itens,
    parse_lista_catmats,
    parse_preco_br,
    separar_vigentes_e_futuros,
    url_https_segura,
    validar_filtros_minimos,
)

@st.cache_data(show_spinner=False, max_entries=32)
def _gerar_docx_parecer_cache(parecer_md: str, metadados_json: str) -> bytes:
    """Gera e cacheia o parecer técnico formatado em Word (.docx)."""
    try:
        metadados = json.loads(metadados_json) if metadados_json else {}
    except ValueError:
        metadados = {}
    if not isinstance(metadados, dict):
        metadados = {}
    return gerar_docx_parecer(parecer_md, metadados=metadados)


def _cb_restaurar_regras_comparacao(widget_key: str) -> None:
    """Restaura regras padrão antes de instanciar o text_area na próxima execução."""
    st.session_state[widget_key] = restaurar_regras_comparacao_padrao()


OPCOES_ORDENACAO = {
    "Melhor oportunidade (pontuação)": "oportunidade_desc",
    "Menor preço unitário": "preco_asc",
    "Mais próximo (proximidade/distância)": "proximidade_asc",
    "Maior saldo p/ adesão (seu órgão)": "saldo_desc",
    "Maior prazo de vigência": "vigencia_desc",
    "Menor prazo de vigência": "vigencia_asc",
}

COLUNAS_ENXUTAS_PESQUISA = [
    "Oportunidade",
    "Proximidade",
    "Ata",
    "Item",
    "Descrição",
    "Valor unit. (R$)",
    "Limite 50% (Lei)",
    "Fim vigência",
    "UF",
    "Órgão gerenciador",
    "Fornecedor",
    "Link Ata PNCP",
    "Alertas",
]

COLUNAS_ENXUTAS_CESTA = [
    "Situação",
    "Conferência",
    "Oportunidade",
    "Proximidade",
    "Ata",
    "Item",
    "Descrição",
    "Valor unit. (R$)",
    "Qtd. desejada",
    "Saldo adesão (API)",
    "Máx. seu órgão (50%)",
    "Fim vigência",
    "UF",
    "Órgão gerenciador",
    "Fornecedor",
    "Link Ata PNCP",
    "Alertas",
]

CRITERIOS_PESQUISA = [
    "Somente órgãos federais",
    "Somente com adesão",
    "Incluir atas a iniciar (30 d)",
    "Busca rápida",
]

CRITERIOS_PADRAO = list(CRITERIOS_PESQUISA)

ETAPAS_FLUXO = [
    ("pesquisar", "Pesquisar", 1, ":material/search:"),
    ("cesta", "Triagem", 2, ":material/shopping_basket:"),
    ("conferir", "Conferir", 3, ":material/fact_check:"),
    ("contatar", "Contatar", 4, ":material/mail:"),
    ("acompanhar", "Acompanhar", 5, ":material/bar_chart:"),
]

OPCAO_TIPO_CATMAT = "Por código CATMAT"
OPCAO_TIPO_PDM = "Por nome do produto (PDM)"


# ------------------------------------------------------------------
# Estilo visual direcionado (.st-key-*) e helpers HTML read-only
# ------------------------------------------------------------------
def _injetar_estilo_visual() -> None:
    """Aplica refinamento visual fiel ao mockup usando apenas classes oficiais .st-key-*."""
    st.html(
        """
        <style>
        .st-key-sb_fluxo button,
        [class*="st-key-sb_cesta_wrap_"] button,
        .st-key-sb_cesta_wrap_ativa button,
        .st-key-btn_sb_nova_cesta button,
        .st-key-btn_sb_config button,
        .st-key-sb_arq_lista button,
        .st-key-pncp_lista_mestre button {
            display: flex !important;
            justify-content: flex-start !important;
            align-items: center !important;
            text-align: left !important;
            width: 100% !important;
        }
        .st-key-sb_fluxo button > div,
        .st-key-sb_fluxo button p,
        [class*="st-key-sb_cesta_wrap_"] button > div,
        [class*="st-key-sb_cesta_wrap_"] button p,
        .st-key-sb_cesta_wrap_ativa button > div,
        .st-key-sb_cesta_wrap_ativa button p,
        .st-key-btn_sb_nova_cesta button p,
        .st-key-btn_sb_config button p,
        .st-key-sb_arq_lista button p,
        .st-key-pncp_lista_mestre button > div,
        .st-key-pncp_lista_mestre button p {
            text-align: left !important;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }
        .st-key-sb_fluxo button {
            min-height: 2.15rem !important;
            padding: 0.3rem 0.65rem !important;
            font-size: 0.85rem !important;
            border-radius: 8px !important;
            border: 1px solid transparent !important;
            border-left: 3px solid transparent !important;
        }
        .st-key-sb_fluxo button:hover {
            background: #E8E6E0 !important;
        }
        .st-key-sb_fluxo button > div {
            width: 100% !important;
            justify-content: flex-start !important;
        }
        .st-key-sb_fluxo_ativo button {
            background: #FFFFFF !important;
            border: 1px solid #E6E4DE !important;
            border-left: 3px solid #1E3A5F !important;
            color: #1B1F24 !important;
            font-weight: 600 !important;
            box-shadow: 0 1px 2px rgba(27, 31, 36, 0.05) !important;
        }
        .st-key-sb_fluxo_ativo button:hover {
            background: #FFFFFF !important;
        }
        [class*="st-key-sb_cesta_wrap_"] {
            border: 1px solid transparent;
            border-radius: 8px;
            padding: 4px 6px;
            margin-bottom: 2px;
            transition: background-color 120ms ease;
        }
        [class*="st-key-sb_cesta_wrap_"]:hover {
            background: #EAE9E4;
        }
        .st-key-sb_cesta_wrap_ativa {
            background: #FFFFFF;
            border: 1px solid #E6E4DE;
            border-radius: 8px;
            padding: 6px 8px;
            margin-bottom: 2px;
        }
        .st-key-sb_cesta_wrap_ativa:hover {
            background: #FFFFFF;
        }
        [class*="st-key-sb_cesta_wrap_"] button,
        .st-key-sb_cesta_wrap_ativa button {
            min-height: 1.85rem !important;
            padding: 0.15rem 0.3rem !important;
        }
        .st-key-ctx_cesta_bar {
            background: #FFFFFF;
            border: 1px solid #E6E4DE;
            border-radius: 10px;
            padding: 0.45rem 0.9rem;
            margin-bottom: 0.25rem;
        }
        [class*="st-key-page_header_"] h2 {
            padding-top: 0;
            margin-top: 0;
            margin-bottom: 0.15rem;
            font-size: 1.375rem;
            line-height: 1.25;
        }
        .st-key-pesq_barra_envio {
            background: #F7F9FC;
            border: 1px solid #C9D5E4;
            border-radius: 10px;
            padding: 0.7rem 0.95rem;
        }
        .st-key-pncp_lista_mestre {
            padding: 0 !important;
            overflow: hidden !important;
            background: #FFFFFF !important;
        }
        .st-key-pncp_lista_mestre button {
            border-radius: 0 !important;
            border: none !important;
            border-bottom: 1px solid #F0EFEA !important;
            border-left: 3px solid transparent !important;
            padding: 0.55rem 0.75rem !important;
            align-items: flex-start !important;
            min-height: auto !important;
            margin: 0 !important;
        }
        .st-key-pncp_lista_mestre button > div {
            width: 100% !important;
            justify-content: flex-start !important;
        }
        .st-key-pncp_lista_mestre button p {
            line-height: 1.4 !important;
            width: 100% !important;
        }
        .st-key-pncp_item_ativo button {
            background: #F3F6FA !important;
            border-left: 3px solid #1E3A5F !important;
            color: #1B1F24 !important;
        }
        .st-key-pncp_item_ativo button:hover {
            background: #F3F6FA !important;
        }
        [class*="st-key-pncp_item_inativo_"] button {
            background: transparent !important;
            color: #1B1F24 !important;
        }
        [class*="st-key-pncp_item_inativo_"] button:hover {
            background: #FAFAF8 !important;
        }
        </style>
        """
    )


_PREPOSICOES_LOWER = {"de", "da", "do", "dos", "das", "e", "em", "com", "para"}
_SIGLAS_MAP = {
    "ltda": "Ltda",
    "s.a.": "S.A.",
    "s/a": "S/A",
    "me": "ME",
    "epp": "EPP",
    "eireli": "Eireli",
    "ti": "TI",
    "ufpr": "UFPR",
    "ufsc": "UFSC",
    "ifsc": "IFSC",
    "utfpr": "UTFPR",
    "ufrj": "UFRJ",
    "ufmg": "UFMG",
    "ufrgs": "UFRGS",
    "sdk": "SDK",
}


def _formatar_item_curto(num: Any) -> str:
    """Remove zeros à esquerda do número do item (ex.: '00009' -> '9')."""
    bruto = str(num or "").strip()
    if not bruto:
        return "conferir"
    limpo = normalizar_numero_item(bruto)
    return limpo if limpo else bruto


def _formatar_nome_limpo(nome: Any, max_len: int = 36) -> str:
    """Converte nomes vindos em caixa alta da API para capitalização legível."""
    texto = " ".join(str(nome or "").strip().split())
    if not texto:
        return "conferir"
    if texto.lower() == "conferir":
        return "conferir"
    if texto == texto.upper() and any(ch.isalpha() for ch in texto):
        palavras = texto.split(" ")
        ajustadas: list[str] = []
        for idx, p in enumerate(palavras):
            p_low = p.lower()
            if p_low in _SIGLAS_MAP:
                ajustadas.append(_SIGLAS_MAP[p_low])
            elif idx > 0 and p_low in _PREPOSICOES_LOWER:
                ajustadas.append(p_low)
            else:
                ajustadas.append(p_low.capitalize())
        texto = " ".join(ajustadas)
    if len(texto) > max_len:
        return texto[: max_len - 1].rstrip() + "…"
    return texto


def _renderizar_cabecalho_etapa(
    eyebrow: str,
    titulo: str,
    subtitulo: str | None = None,
    *,
    key_suffix: str,
) -> None:
    with st.container(key=f"page_header_{key_suffix}", gap=None):
        st.html(
            '<div style="font-size:11px;letter-spacing:0.08em;text-transform:uppercase;'
            'color:#9A9EA4;font-weight:600;line-height:1.2;margin-bottom:2px;">'
            f"{html.escape(eyebrow)}"
            "</div>"
        )
        st.header(titulo, anchor=False)
        if subtitulo:
            st.caption(subtitulo)


def _html_progresso_cesta_sidebar(resumo: dict[str, Any]) -> str:
    idx_atual = int(resumo.get("etapa_indice") or 1)
    concluida = bool(resumo.get("concluida"))
    barras: list[str] = []
    for passo in range(1, 6):
        if concluida or passo < idx_atual:
            cor = "#1E3A5F"
        elif passo == idx_atual:
            cor = "#8FA6C3"
        else:
            cor = "#D5D3CC"
        barras.append(
            f'<span style="width:8px;height:3px;border-radius:2px;background:{cor};display:inline-block;"></span>'
        )
    if concluida:
        texto_html = '<span style="font-size:11px;color:#2E7D5B;font-weight:500;">Concluída</span>'
    else:
        rot = html.escape(str(resumo.get("etapa_rotulo") or ""))
        pend = html.escape(str(resumo.get("pendencia") or ""))
        texto_html = f'<span style="font-size:11px;color:#666B72;">{rot} · {pend}</span>'
    return (
        '<div style="padding-left:6px;margin-top:2px;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">'
        f'<span style="display:inline-flex;gap:2px;">{"".join(barras)}</span>'
        f"{texto_html}"
        "</div>"
    )


def _renderizar_kpi_card(
    titulo: str,
    valor: str,
    *,
    sufixo: str = "",
    progresso: float | None = None,
) -> None:
    suf_html = (
        f' <span style="font-size:13px;font-weight:400;color:#666B72;">{html.escape(sufixo)}</span>'
        if sufixo
        else ""
    )
    prog_html = ""
    if progresso is not None:
        pct = max(0.0, min(100.0, float(progresso) * 100.0))
        prog_html = (
            '<div style="height:5px;border-radius:99px;background:#ECEBE6;overflow:hidden;margin-top:8px;">'
            f'<div style="height:100%;width:{pct:.1f}%;background:#1E3A5F;border-radius:99px;"></div>'
            "</div>"
        )
    with st.container(border=True, height="stretch"):
        st.html(
            '<div style="padding:2px 0;">'
            f'<div style="font-size:12px;color:#666B72;line-height:1.3;">{html.escape(titulo)}</div>'
            '<div style="font-size:21px;font-weight:600;letter-spacing:-0.01em;color:#1B1F24;'
            'margin-top:2px;font-variant-numeric:tabular-nums;line-height:1.25;">'
            f"{html.escape(valor)}{suf_html}"
            "</div>"
            f"{prog_html}"
            "</div>"
        )


def _renderizar_chips_filtros(partes: list[str]) -> None:
    chips_html = "".join(
        '<span style="display:inline-flex;align-items:center;border:1px solid #E6E4DE;'
        'background:#F6F6F3;border-radius:999px;padding:3px 10px;font-size:12px;color:#1B1F24;">'
        f"{html.escape(p)}</span>"
        for p in partes
    )
    st.html(
        '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">'
        '<span style="font-size:11px;text-transform:uppercase;letter-spacing:0.06em;'
        'color:#9A9EA4;font-weight:600;margin-right:4px;">Filtros</span>'
        f"{chips_html}"
        "</div>"
    )


def _renderizar_faixa_cota_contatos(
    total_forn: int,
    em_cache: int,
    pendentes: int,
    slots_livres: int,
    limite: int,
) -> None:
    pontos = "".join(
        f'<span style="width:11px;height:11px;border-radius:99px;display:inline-block;'
        f'background:{"#1E3A5F" if i < slots_livres else "#D5D3CC"};"></span>'
        for i in range(max(1, int(limite)))
    )
    st.html(
        '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:24px;padding:4px 0;">'
        '<div><div style="font-size:12px;color:#666B72;">Fornecedores únicos</div>'
        f'<div style="font-size:17px;font-weight:600;color:#1B1F24;font-variant-numeric:tabular-nums;">{int(total_forn)}</div></div>'
        '<div><div style="font-size:12px;color:#666B72;">Já no cache (30 d)</div>'
        f'<div style="font-size:17px;font-weight:600;color:#1B1F24;font-variant-numeric:tabular-nums;">{int(em_cache)}</div></div>'
        '<div><div style="font-size:12px;color:#666B72;">A consultar</div>'
        f'<div style="font-size:17px;font-weight:600;color:#1B1F24;font-variant-numeric:tabular-nums;">{int(pendentes)}</div></div>'
        '<div><div style="font-size:12px;color:#666B72;">Cota gratuita agora</div>'
        f'<div style="display:flex;align-items:center;gap:5px;margin-top:4px;">{pontos}'
        f'<span style="font-size:12px;color:#666B72;margin-left:4px;font-variant-numeric:tabular-nums;">'
        f"{int(slots_livres)} de {int(limite)} por minuto</span></div></div>"
        "</div>"
    )


def _renderizar_funil_acompanhar(
    contagem: dict[str, int],
    total_cesta: float,
    total_aceito: float,
    total_empenhado: float,
) -> None:
    def _bloco(
        rotulo: str,
        qtd: int,
        bg: str,
        cor_lbl: str,
        valor_txt: str = "",
        extra_style: str = "flex:1 1 120px;",
    ) -> str:
        val_html = (
            f'<div style="font-size:12px;color:#666B72;margin-top:2px;font-variant-numeric:tabular-nums;">'
            f"{html.escape(valor_txt)}</div>"
            if valor_txt
            else ""
        )
        return (
            f'<div style="{extra_style}background:{bg};border-radius:8px;padding:12px 14px;min-width:110px;">'
            f'<div style="font-size:12px;color:{cor_lbl};font-weight:500;">{html.escape(rotulo)}</div>'
            f'<div style="font-size:22px;font-weight:600;color:#1B1F24;font-variant-numeric:tabular-nums;line-height:1.2;margin-top:2px;">{int(qtd)}</div>'
            f"{val_html}"
            "</div>"
        )

    seta = '<div style="display:flex;align-items:center;color:#9A9EA4;font-size:18px;padding:0 2px;">›</div>'
    divisor = '<div style="width:1px;background:#E6E4DE;margin:4px 8px;align-self:stretch;"></div>'
    total_confirmado = total_aceito + total_empenhado
    pct_conf = (total_confirmado / total_cesta * 100.0) if total_cesta > 0 else 0.0

    with st.container(border=True):
        st.html(
            '<div style="display:flex;flex-wrap:wrap;align-items:stretch;gap:8px;">'
            + _bloco("A consultar", contagem.get("A consultar", 0), "#F6F6F3", "#666B72")
            + seta
            + _bloco("Consultado", contagem.get("Consultado", 0), "#EAEFF5", "#1E3A5F")
            + seta
            + _bloco(
                "Aceitou",
                contagem.get("Aceitou", 0),
                "#E7F2EC",
                "#2E7D5B",
                _fmt_moeda(total_aceito) if total_aceito > 0 else "",
            )
            + seta
            + _bloco(
                "Empenhado",
                contagem.get("Empenhado", 0),
                "#DCEBE3",
                "#2E7D5B",
                _fmt_moeda(total_empenhado) if total_empenhado > 0 else "",
            )
            + divisor
            + _bloco(
                "Recusou",
                contagem.get("Recusou", 0),
                "#FBEAE8",
                "#B42318",
                extra_style="flex:0 1 150px;",
            )
            + "</div>"
            '<div style="margin-top:10px;font-size:12px;color:#666B72;">'
            f'Total estimado da cesta <strong style="font-size:13px;color:#1B1F24;">{html.escape(_fmt_moeda(total_cesta))}</strong>'
            f' · aceito + empenhado <strong style="color:#1B1F24;">{html.escape(_fmt_moeda(total_confirmado))}</strong> ({pct_conf:.0f}%)'
            "</div>"
        )


def _cor_badge_tabela(texto: str) -> str:
    t = str(texto or "").strip().lower()
    if any(
        k in t
        for k in (
            "não atende",
            "nao atende",
            "vencida",
            "sem saldo",
            "divergência",
            "divergencia",
            "acima",
            "recusou",
        )
    ):
        return "#B42318"
    if any(k in t for k in ("menos de 15", "baixo", "atenção", "atencao", "ressalvas")):
        return "#9A6210"
    if any(k in t for k in ("vigente", "aceitou", "empenhado", "ok", "atende")):
        return "#2E7D5B"
    if any(k in t for k in ("iniciar", "futura", "consultado", "conferir")):
        return "#1E3A5F"
    return "#666B72"


def _montar_multiselect_column(
    df: pd.DataFrame,
    coluna: str,
    label: str,
    *,
    width: str | int | None = None,
) -> Any:
    opcoes: list[str] = []
    vistas: set[str] = set()
    for val in df[coluna].tolist():
        if isinstance(val, list):
            for item in val:
                s = str(item)
                if s and s not in vistas:
                    vistas.add(s)
                    opcoes.append(s)
    if not opcoes:
        return st.column_config.MultiselectColumn(label, width=width)
    cores = [_cor_badge_tabela(op) for op in opcoes]
    return st.column_config.MultiselectColumn(
        label,
        options=opcoes,
        color=cores,
        width=width,
    )


# ------------------------------------------------------------------
# Helpers puros e de estado
# ------------------------------------------------------------------
def _fmt_moeda(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _valor_texto_ou_conferir(valor: float | None) -> str:
    """Converte número opcional para texto, evitando erro de tipos mistos no PyArrow."""
    if valor is None:
        return "conferir"
    return formatar_numero_br(valor)


def _chave_item_ui(item: dict[str, Any]) -> str:
    return chave_item_busca(item)


def _rotulo_item_ui(item: dict[str, Any]) -> str:
    val = item.get("valor_unitario")
    val_txt = f"R$ {formatar_numero_br(float(val))}" if val is not None else "R$ conferir"
    orgao = str(item.get("orgao_gerenciador") or "")[:36]
    forn = str(item.get("fornecedor_nome") or "conferir")[:30]
    prefixo = "[Futura] " if item.get("vigencia_futura") else ""
    if item.get("situacao_vigencia") == "Vencida":
        prefixo = "[Vencida] "
    return f"{prefixo}Ata {item.get('ata')} · Item {item.get('item')} · {val_txt} · {orgao} — {forn}"


def _extrair_linhas_selecionadas(evento: Any, itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extrai de forma segura os itens correspondentes às linhas marcadas em st.dataframe."""
    selection = getattr(evento, "selection", None)
    indices = list(getattr(selection, "rows", None) or [])
    return [itens[i] for i in indices if 0 <= int(i) < len(itens)]


def _carregar_contatos_em_cache(
    itens: list[dict[str, Any]],
    consultor: ConsultorContatos,
) -> dict[str, dict[str, str]]:
    """Carrega contatos já salvos localmente (0 chamadas de rede) mesclando com a sessão."""
    em_sessao: dict[str, dict[str, str]] = dict(st.session_state.get("contatos_fornecedores") or {})
    for item in itens:
        cnpj = normalizar_cnpj(item.get("fornecedor_cnpj"))
        if len(cnpj) == 14 and cnpj not in em_sessao:
            salvo = consultor.obter_do_cache(cnpj)
            if salvo is not None:
                em_sessao[cnpj] = salvo
    st.session_state["contatos_fornecedores"] = em_sessao
    return em_sessao


def _ir_para_etapa(etapa: str) -> None:
    st.session_state["etapa_atual"] = etapa


def _ativar_cesta(cesta_id: int, etapa_destino: str) -> None:
    st.session_state["cesta_ativa_id"] = int(cesta_id)
    st.session_state["etapa_atual"] = etapa_destino


def _desvincular_cesta() -> None:
    st.session_state["cesta_ativa_id"] = None
    st.session_state["etapa_atual"] = "pesquisar"


def _inicializar_estado_sessao() -> None:
    defaults: dict[str, Any] = {
        "etapa_atual": "pesquisar",
        "cesta_ativa_id": None,
        "uf_carona_select": "",
        "orgao_uasg_salva": "",
        "orgao_onboarding_mostrado": False,
        "cfg_peso_prox": 35,
        "cfg_peso_preco": 35,
        "cfg_peso_saldo": 15,
        "cfg_peso_vig": 15,
        "cfg_ignorar_cache": False,
        "filtro_tipo_busca": OPCAO_TIPO_CATMAT,
        "filtro_codigos_catmat": "",
        "filtro_codigos_pdm": "",
        "busca_nome_pdm": "",
        "pdms_escolhidos_catalogo": [],
        "filtro_palavras": "",
        "filtro_preco_max": "",
        "filtro_ufs_ger": [],
        "filtro_saldo_min": 1,
        "filtro_dias_min": 1,
        "filtro_criterios": list(CRITERIOS_PADRAO),
        "pesq_editando_filtros": False,
    }
    for chave, valor in defaults.items():
        if chave not in st.session_state:
            st.session_state[chave] = valor


def _limpar_busca_callback() -> None:
    """Limpa resultados e todos os filtros de pesquisa sem apagar UASG/UF nem cestas."""
    st.session_state.pop("resultado_busca", None)
    st.session_state.pop("msg_reconsulta", None)
    st.session_state.pop("msg_adicionado_cesta", None)
    st.session_state["filtro_tipo_busca"] = OPCAO_TIPO_CATMAT
    st.session_state["filtro_codigos_catmat"] = ""
    st.session_state["filtro_codigos_pdm"] = ""
    st.session_state["busca_nome_pdm"] = ""
    st.session_state["pdms_escolhidos_catalogo"] = []
    st.session_state["filtro_palavras"] = ""
    st.session_state["filtro_preco_max"] = ""
    st.session_state["filtro_ufs_ger"] = []
    st.session_state["filtro_saldo_min"] = 1
    st.session_state["filtro_dias_min"] = 1
    st.session_state["filtro_criterios"] = list(CRITERIOS_PADRAO)
    st.session_state["cfg_ignorar_cache"] = False
    st.session_state["pesq_editando_filtros"] = True


def montar_dataframe_exibicao(
    itens: list[dict[str, Any]],
    *,
    contatos_fornecedores: dict[str, dict[str, str]] | None = None,
    incluir_dias_iniciar: bool = False,
    incluir_situacao: bool = False,
    modo_enxuto: bool = False,
    contexto: str = "pesquisa",
) -> pd.DataFrame:
    """Monta DataFrame seguro para st.dataframe (enxuto por padrão ou completo)."""
    contatos = contatos_fornecedores or {}
    linhas: list[dict[str, Any]] = []
    for item in itens:
        dt_ini = item.get("data_vigencia_inicial")
        dt_fim = item.get("data_vigencia_final")
        alertas = item.get("alertas") or []
        cnpj = normalizar_cnpj(item.get("fornecedor_cnpj"))
        contato = contatos.get(cnpj) if cnpj else None

        link_ata = str(item.get("link_ata_pncp") or "").strip()
        link_edital = str(item.get("link_compra_pncp") or "").strip()

        pont_raw = item.get("pontuacao_oportunidade")
        try:
            oportunidade_num = float(pont_raw) if pont_raw is not None else float("nan")
        except (TypeError, ValueError):
            oportunidade_num = float("nan")

        linha: dict[str, Any] = {}
        if incluir_situacao:
            sit_str = str(item.get("situacao_vigencia") or "Vigente").strip()
            linha["Situação"] = [sit_str] if sit_str else []
        if contexto == "cesta" or not modo_enxuto:
            st_tec_str = str(item.get("verificacao_tecnica_status") or "Não verificada").strip()
            linha["Conferência"] = [st_tec_str] if st_tec_str else ["Não verificada"]
            try:
                linha["Qtd. desejada"] = max(1, int(round(float(item.get("quantidade_desejada") or 1.0))))
            except (TypeError, ValueError):
                linha["Qtd. desejada"] = 1
        linha.update(
            {
                "Oportunidade": oportunidade_num,
                "Proximidade": str(item.get("proximidade_rotulo") or "conferir"),
                "PDM": str(item.get("pdm_rotulo") or "conferir"),
                "CATMAT": str(item.get("catmat") or ""),
                "Ata": str(item.get("ata") or ""),
                "Item": str(item.get("item") or ""),
                "Descrição": str(item.get("descricao") or ""),
                "Valor unit. (R$)": (
                    float(item["valor_unitario"])
                    if item.get("valor_unitario") is not None
                    else float("nan")
                ),
                "Saldo adesão (API)": _valor_texto_ou_conferir(item.get("saldo_api")),
                "Máx. seu órgão (50%)": _valor_texto_ou_conferir(item.get("max_universidade")),
                "Limite 50% (Lei)": (
                    float(item["limite_50_pct"])
                    if item.get("limite_50_pct") is not None
                    else float("nan")
                ),
                "Qtd. registrada": (
                    float(item["qtd_registrada"])
                    if item.get("qtd_registrada") is not None
                    else float("nan")
                ),
                "Aceita adesão": str(item.get("aceita_adesao") or "conferir"),
                "Início vigência": dt_ini.strftime("%d/%m/%Y") if dt_ini is not None else "conferir",
            }
        )
        if incluir_dias_iniciar:
            linha["Dias p/ iniciar"] = int(item.get("dias_para_iniciar") or 0)
        linha.update(
            {
                "Fim vigência": dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir",
                "Dias p/ vencer": (
                    float(item["dias_para_vencer"])
                    if item.get("dias_para_vencer") is not None
                    else float("nan")
                ),
                "Esfera": str(item.get("esfera_rotulo") or "conferir"),
                "UF": str(item.get("uf") or "conferir"),
                "Município": str(item.get("municipio") or "conferir"),
                "Órgão gerenciador": str(item.get("orgao_gerenciador") or "conferir"),
                "UASG": str(item.get("uasg") or ""),
                "Fornecedor": str(item.get("fornecedor_nome") or "conferir"),
                "CNPJ fornecedor": str(item.get("fornecedor_cnpj") or "conferir"),
                "E-mail fornecedor": str(contato.get("email") if contato else "não consultado"),
                "Telefone fornecedor": str(contato.get("telefone") if contato else "não consultado"),
                "Cidade/UF fornecedor": str(contato.get("cidade_uf") if contato else "não consultado"),
                "Link Ata PNCP": url_https_segura(link_ata) or None,
                "Link Edital PNCP": url_https_segura(link_edital) or None,
                "Alertas": [str(a) for a in alertas if str(a).strip()],
                "Código PNCP da ata": str(item.get("codigo_pncp_ata") or ""),
            }
        )
        linhas.append(linha)

    df = pd.DataFrame(linhas)
    if modo_enxuto and not df.empty:
        base = list(COLUNAS_ENXUTAS_CESTA if contexto == "cesta" else COLUNAS_ENXUTAS_PESQUISA)
        if incluir_dias_iniciar and "Dias p/ iniciar" not in base:
            idx_fim = base.index("Fim vigência") if "Fim vigência" in base else len(base)
            base.insert(idx_fim, "Dias p/ iniciar")
        colunas = [c for c in base if c in df.columns]
        return df[colunas]
    return df


def _renderizar_tabela_selecionavel(
    df: pd.DataFrame,
    *,
    key: str,
    alt: str,
    incluir_dias_iniciar: bool = False,
) -> Any:
    config: dict[str, Any] = {
        "Oportunidade": st.column_config.ProgressColumn(
            "Oportunidade",
            min_value=0,
            max_value=100,
            format="%.0f/100",
        ),
        "Valor unit. (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
        "Limite 50% (Lei)": st.column_config.NumberColumn(format="%.2f"),
        "Qtd. registrada": st.column_config.NumberColumn(format="%.2f"),
        "Dias p/ vencer": st.column_config.NumberColumn(format="%d"),
        "Descrição": st.column_config.TextColumn(width="large"),
        "Link Ata PNCP": st.column_config.LinkColumn(display_text="Abrir ata"),
        "Link Edital PNCP": st.column_config.LinkColumn(display_text="Abrir edital"),
    }
    if "Situação" in df.columns:
        config["Situação"] = _montar_multiselect_column(df, "Situação", "Situação")
    if "Conferência" in df.columns:
        config["Conferência"] = _montar_multiselect_column(df, "Conferência", "Conferência")
    if "Qtd. desejada" in df.columns:
        config["Qtd. desejada"] = st.column_config.NumberColumn("Qtd. desejada", format="%d")
    if "Alertas" in df.columns:
        config["Alertas"] = _montar_multiselect_column(df, "Alertas", "Alertas", width="medium")
    if incluir_dias_iniciar:
        config["Dias p/ iniciar"] = st.column_config.NumberColumn(format="%d")

    return st.dataframe(
        df,
        hide_index=True,
        column_config=config,
        on_select="rerun",
        selection_mode="multi-row",
        key=key,
        alt=alt,
    )


def _resolver_uasg_carona(
    uasg_digitada: str,
    cache: CacheSQLite,
    *,
    sincronizar_dialogo: bool = False,
) -> str:
    """Consulta UASG do órgão carona (com cache) e preenche automaticamente a UF."""
    limpa = "".join(ch for ch in str(uasg_digitada or "") if ch.isdigit())
    ultima = st.session_state.get("uasg_carona_consultada", "")
    if limpa == ultima:
        info_cache = st.session_state.get("orgao_carona_info")
        if isinstance(info_cache, dict):
            uf_c = str(info_cache.get("siglaUf") or "").strip().upper()
            if uf_c in UFS_BRASIL:
                return uf_c
        return ""

    st.session_state["uasg_carona_consultada"] = limpa
    st.session_state["orgao_carona_info"] = None
    st.session_state["orgao_carona_erro"] = None

    if not limpa:
        return ""

    if len(limpa) < 5:
        st.session_state["orgao_carona_erro"] = "Informe um código UASG com 5 ou 6 dígitos."
        return ""

    cliente = ApiClient(cache=cache, timeout=15, tentativas=2, espera_base=1.0)
    info, erro = cliente.consultar_uasg(limpa, usar_cache=True)
    if erro:
        st.session_state["orgao_carona_erro"] = (
            f"Não foi possível consultar sua UASG agora ({erro}). Selecione sua UF manualmente."
        )
        return ""
    if not info:
        st.session_state["orgao_carona_erro"] = f"UASG {limpa} não encontrada. Selecione sua UF manualmente."
        return ""

    st.session_state["orgao_carona_info"] = info
    uf_detectada = str(info.get("siglaUf") or "").strip().upper()
    if uf_detectada in UFS_BRASIL:
        st.session_state["uf_carona_select"] = uf_detectada
        if sincronizar_dialogo:
            st.session_state["dlg_select_uf_orgao"] = uf_detectada
        return uf_detectada
    return ""


def _carregar_contexto_orgao_salvo(repo_cestas: RepositorioCestas, cache: CacheSQLite) -> None:
    """Carrega UASG e UF salvos no banco local uma vez por sessão, sem sobrescrever pré-definições."""
    if st.session_state.get("_contexto_orgao_carregado"):
        return
    st.session_state["_contexto_orgao_carregado"] = True

    salvo = repo_cestas.obter_contexto_orgao()
    uasg_salva = str(salvo.get("uasg") or "").strip()
    uf_salva = str(salvo.get("uf") or "").strip().upper()
    info_salva = salvo.get("orgao_info")

    if not st.session_state.get("orgao_uasg_salva") and uasg_salva:
        st.session_state["orgao_uasg_salva"] = uasg_salva
    if not st.session_state.get("uf_carona_select") and uf_salva in UFS_BRASIL:
        st.session_state["uf_carona_select"] = uf_salva
    if not st.session_state.get("orgao_carona_info") and isinstance(info_salva, dict):
        st.session_state["orgao_carona_info"] = info_salva
        if uasg_salva:
            st.session_state["uasg_carona_consultada"] = uasg_salva

    # Se havia UASG salva sem UF ou sem metadados do órgão, completa automaticamente
    if uasg_salva and (
        not st.session_state.get("uf_carona_select")
        or not isinstance(st.session_state.get("orgao_carona_info"), dict)
    ):
        uf_det = _resolver_uasg_carona(uasg_salva, cache)
        uf_ef = str(st.session_state.get("uf_carona_select") or uf_det or "")
        if uf_ef or isinstance(st.session_state.get("orgao_carona_info"), dict):
            repo_cestas.salvar_contexto_orgao(
                uasg=uasg_salva,
                uf=uf_ef,
                orgao_info=st.session_state.get("orgao_carona_info"),
            )

    if st.session_state.get("uf_carona_select") or st.session_state.get("orgao_uasg_salva"):
        st.session_state["orgao_onboarding_mostrado"] = True


# ------------------------------------------------------------------
# Diálogos nativos (@st.dialog)
# ------------------------------------------------------------------
@st.dialog("Seu órgão (carona)", icon=":material/account_balance:")
def _dialog_orgao(cache: CacheSQLite, repo_cestas: RepositorioCestas) -> None:
    st.caption(
        "Fica salvo neste computador para os próximos acessos. Ao informar a UASG, "
        "a UF é preenchida automaticamente."
    )
    if "dlg_input_uasg" not in st.session_state:
        st.session_state["dlg_input_uasg"] = str(st.session_state.get("orgao_uasg_salva") or "")
    if "dlg_select_uf_orgao" not in st.session_state:
        uf_init = str(st.session_state.get("uf_carona_select") or "")
        st.session_state["dlg_select_uf_orgao"] = uf_init if uf_init in UFS_BRASIL else ""

    col_uasg, col_btn_u = st.columns([3, 1], vertical_alignment="bottom")
    with col_uasg:
        uasg_val = st.text_input(
            "Código UASG (opcional)",
            placeholder="Ex.: 153079",
            key="dlg_input_uasg",
        )
    with col_btn_u:
        clicar_buscar_uasg = st.button(
            "Buscar UF",
            icon=":material/search:",
            width="stretch",
            key="dlg_btn_buscar_uasg",
            help="Consulta a UASG e preenche a UF automaticamente.",
        )

    if clicar_buscar_uasg:
        st.session_state["uasg_carona_consultada"] = ""

    uf_auto = _resolver_uasg_carona(uasg_val, cache, sincronizar_dialogo=True)

    orgao_info = st.session_state.get("orgao_carona_info")
    orgao_erro = st.session_state.get("orgao_carona_erro")
    if isinstance(orgao_info, dict):
        nome_o = str(orgao_info.get("nomeUasg") or "Órgão identificado")
        mun_o = str(orgao_info.get("nomeMunicipioIbge") or "").strip()
        uf_o = str(orgao_info.get("siglaUf") or "").strip()
        st.success(f"**{nome_o}** — {mun_o}/{uf_o}", icon=":material/check_circle:")
    elif orgao_erro:
        st.warning(orgao_erro, icon=":material/warning:")

    uf_escolhida = st.selectbox(
        "UF (preenchida pela UASG, editável)",
        options=[""] + UFS_BRASIL,
        format_func=lambda x: "Selecione..." if x == "" else x,
        key="dlg_select_uf_orgao",
    )

    c_pular, c_salvar = st.columns([1, 1])
    with c_pular:
        if st.button("Pular por agora", width="stretch", key="dlg_btn_pular_orgao"):
            st.session_state["orgao_onboarding_mostrado"] = True
            st.session_state.pop("dlg_input_uasg", None)
            st.session_state.pop("dlg_select_uf_orgao", None)
            st.rerun()
    with c_salvar:
        if st.button("Salvar", type="primary", width="stretch", key="dlg_btn_salvar_orgao"):
            uasg_limpa = "".join(ch for ch in uasg_val if ch.isdigit())
            uf_final = uf_escolhida or uf_auto
            if not uf_final and isinstance(orgao_info, dict):
                uf_info = str(orgao_info.get("siglaUf") or "").strip().upper()
                if uf_info in UFS_BRASIL:
                    uf_final = uf_info
            st.session_state["orgao_uasg_salva"] = uasg_limpa
            st.session_state["uf_carona_select"] = uf_final
            st.session_state["orgao_onboarding_mostrado"] = True
            info_persistir = orgao_info if (uasg_limpa and isinstance(orgao_info, dict)) else None
            if not uasg_limpa:
                st.session_state["orgao_carona_info"] = None
                st.session_state["uasg_carona_consultada"] = ""
            repo_cestas.salvar_contexto_orgao(
                uasg=uasg_limpa,
                uf=uf_final,
                orgao_info=info_persistir,
            )
            st.session_state.pop("dlg_input_uasg", None)
            st.session_state.pop("dlg_select_uf_orgao", None)
            st.toast("Dados do órgão salvos para os próximos acessos.")
            st.rerun()


@st.dialog("Nova cesta", icon=":material/add:")
def _dialog_nova_cesta(repo_cestas: RepositorioCestas) -> None:
    st.caption("Crie uma cesta para organizar um novo conjunto de itens para adesão.")
    nome = st.text_input(
        "Nome da nova cesta",
        value="",
        placeholder="Ex.: Lab Química 2027",
        key="dlg_input_nova_cesta_nome",
    )
    c_canc, c_criar = st.columns([1, 1])
    with c_canc:
        if st.button("Cancelar", width="stretch", key="dlg_btn_canc_nova_cesta"):
            st.rerun()
    with c_criar:
        if st.button("Criar e ativar", type="primary", width="stretch", key="dlg_btn_criar_nova_cesta"):
            try:
                criada = repo_cestas.criar_cesta(nome)
                st.session_state["cesta_ativa_id"] = int(criada["id"])
                st.session_state["etapa_atual"] = "pesquisar"
                st.toast(f"Cesta '{criada['nome']}' criada e ativa.")
                st.rerun()
            except ValueError as exc:
                st.warning(str(exc), icon=":material/warning:")


@st.dialog("Enviar itens para uma cesta", icon=":material/shopping_basket:")
def _dialog_enviar_para_cesta(
    repo_cestas: RepositorioCestas,
    cestas_ativas: list[dict[str, Any]],
    selecionados: list[dict[str, Any]],
) -> None:
    if not selecionados:
        st.caption("Nenhum item selecionado.")
        if st.button("Fechar", width="stretch", key="dlg_envio_fechar_vazio"):
            st.rerun()
        return

    st.caption(f"Você selecionou **{len(selecionados)}** item(ns). Escolha o destino:")
    if cestas_ativas:
        destino = st.segmented_control(
            "Destino",
            options=["Criar nova cesta", "Usar cesta existente"],
            default="Criar nova cesta",
            required=True,
            key="dlg_seg_destino_envio",
        )
    else:
        destino = "Criar nova cesta"

    if destino == "Usar cesta existente" and cestas_ativas:
        cesta_esc = st.selectbox(
            "Cesta ativa",
            options=cestas_ativas,
            format_func=lambda c: f"{c['nome']} ({c['total_itens']} item(ns))",
            key="dlg_envio_cesta_exist",
        )
        c_canc, c_ok = st.columns(2)
        with c_canc:
            if st.button("Cancelar", width="stretch", key="dlg_envio_canc_exist"):
                st.rerun()
        with c_ok:
            if st.button(
                f"Enviar ({len(selecionados)})",
                type="primary",
                width="stretch",
                key="dlg_envio_conf_exist",
            ):
                novos, atualizados = repo_cestas.adicionar_itens(
                    int(cesta_esc["id"]), selecionados
                )
                st.session_state["cesta_ativa_id"] = int(cesta_esc["id"])
                st.session_state["msg_adicionado_cesta"] = (
                    f"Enviados para **{cesta_esc['nome']}**: "
                    f"**{novos}** novo(s) e **{atualizados}** atualizado(s)."
                )
                st.rerun()
    else:
        nome_novo = st.text_input(
            "Nome da nova cesta",
            value="",
            placeholder="Ex.: Mobiliário Dez/2026",
            key="dlg_envio_novo_nome",
        )
        c_canc, c_ok = st.columns(2)
        with c_canc:
            if st.button("Cancelar", width="stretch", key="dlg_envio_canc_novo"):
                st.rerun()
        with c_ok:
            if st.button(
                f"Criar e enviar ({len(selecionados)})",
                type="primary",
                width="stretch",
                key="dlg_envio_conf_novo",
            ):
                try:
                    criada = repo_cestas.criar_cesta(nome_novo)
                except ValueError as exc:
                    st.warning(str(exc), icon=":material/warning:")
                    return
                novos, atualizados = repo_cestas.adicionar_itens(
                    int(criada["id"]), selecionados
                )
                st.session_state["cesta_ativa_id"] = int(criada["id"])
                st.session_state["msg_adicionado_cesta"] = (
                    f"Cesta **{criada['nome']}** criada e ativa: "
                    f"**{novos}** item(ns) adicionado(s) ({atualizados} atualizado(s))."
                )
                st.rerun()


@st.dialog("Encerrar cesta", icon=":material/archive:")
def _dialog_encerrar_cesta(
    repo_cestas: RepositorioCestas,
    cesta_alvo: dict[str, Any],
    itens_alvo: list[dict[str, Any]],
    *,
    modo_inicial: str = "cancelada",
) -> None:
    st.caption(
        f"Encerrando **{cesta_alvo['nome']}**. "
        "Disponível em qualquer etapa: a cesta vai para **Arquivadas** e nada é apagado."
    )
    opcoes_sit = ["Concluída", "Cancelada"]
    padrao = "Concluída" if modo_inicial == "concluida" else "Cancelada"
    escolha = st.segmented_control(
        "Situação de encerramento",
        options=opcoes_sit,
        default=padrao,
        required=True,
        key=f"dlg_seg_encerrar_{cesta_alvo['id']}",
    )
    situacao = "concluida" if escolha == "Concluída" else "cancelada"
    borda_conc = "border:1.5px solid #1E3A5F;background:#F7F9FC;" if situacao == "concluida" else "border:1px solid #E6E4DE;background:#FFFFFF;"
    borda_canc = "border:1.5px solid #1E3A5F;background:#F7F9FC;" if situacao == "cancelada" else "border:1px solid #E6E4DE;background:#FFFFFF;"
    radio_conc = "border:4px solid #1E3A5F;" if situacao == "concluida" else "border:1.5px solid #D5D3CC;"
    radio_canc = "border:4px solid #1E3A5F;" if situacao == "cancelada" else "border:1.5px solid #D5D3CC;"
    st.html(
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:2px 0 6px 0;">'
        f'<div style="{borda_conc}border-radius:8px;padding:10px 12px;">'
        '<div style="display:flex;align-items:center;gap:7px;font-weight:600;font-size:13px;color:#1B1F24;">'
        f'<span style="width:13px;height:13px;border-radius:99px;display:inline-block;{radio_conc}"></span>Concluída</div>'
        '<div style="font-size:12px;color:#666B72;margin-top:4px;padding-left:20px;line-height:1.35;">'
        "Adesões resolvidas (aceitas, empenhadas ou recusadas).</div></div>"
        f'<div style="{borda_canc}border-radius:8px;padding:10px 12px;">'
        '<div style="display:flex;align-items:center;gap:7px;font-weight:600;font-size:13px;color:#1B1F24;">'
        f'<span style="width:13px;height:13px;border-radius:99px;display:inline-block;{radio_canc}"></span>Cancelada</div>'
        '<div style="font-size:12px;color:#666B72;margin-top:4px;padding-left:20px;line-height:1.35;">'
        "O órgão desistiu de aderir a estes itens.</div></div>"
        "</div>"
    )
    resumo = diagnosticar_etapa_cesta(itens_alvo)

    if situacao == "concluida":
        pendentes = resumo["a_consultar"] + resumo["consultados"]
        if resumo["total_itens"] == 0:
            st.warning("Esta cesta está vazia.", icon=":material/warning:")
        elif pendentes > 0:
            st.warning(
                f"{resumo['a_consultar']} item(ns) ainda estão como **A consultar** e "
                f"{resumo['consultados']} como **Consultado**. Eles serão arquivados como estão.",
                icon=":material/warning:",
            )
        else:
            st.success(
                f"Todos os {resumo['total_itens']} item(ns) têm desfecho "
                f"({resumo['empenhados']} empenhado(s), {resumo['aceitos']} aceito(s), {resumo['recusados']} recusado(s)).",
                icon=":material/check_circle:",
            )
        obs = st.text_area(
            "Observação de encerramento (opcional)",
            value="",
            placeholder="Ex.: processo concluído em dezembro/2026",
            key=f"dlg_obs_concluir_{cesta_alvo['id']}",
        )
        c1, c2 = st.columns([1, 1])
        with c1:
            if st.button("Voltar", width="stretch", key=f"dlg_voltar_conc_{cesta_alvo['id']}"):
                st.rerun()
        with c2:
            if st.button(
                "Arquivar como concluída",
                type="primary",
                icon=":material/archive:",
                width="stretch",
                key=f"dlg_conf_conc_{cesta_alvo['id']}",
            ):
                repo_cestas.encerrar_cesta(
                    int(cesta_alvo["id"]),
                    situacao="concluida",
                    observacao=obs,
                )
                st.session_state["cesta_ativa_id"] = None
                st.session_state["etapa_atual"] = "pesquisar"
                st.toast(f"Cesta '{cesta_alvo['nome']}' arquivada como concluída.")
                st.rerun()
    else:
        motivo_sel = st.selectbox(
            "Motivo do cancelamento",
            options=MOTIVOS_CANCELAMENTO_CESTA,
            index=0,
            key=f"dlg_motivo_cancel_{cesta_alvo['id']}",
        )
        motivo_outro = ""
        if motivo_sel == "Outro":
            motivo_outro = st.text_input(
                "Descreva o motivo",
                value="",
                placeholder="Informe o motivo da desistência",
                key=f"dlg_motivo_outro_{cesta_alvo['id']}",
            )
        obs = st.text_area(
            "Observação (opcional)",
            value="",
            placeholder="Ex.: demanda suspensa pela Pró-Reitoria em 20/12",
            key=f"dlg_obs_cancel_{cesta_alvo['id']}",
        )
        itens_contatados = [
            it
            for it in itens_alvo
            if str(it.get("status_acompanhamento") or "") in ("Consultado", "Aceitou")
        ]
        abrir_emails = False
        if itens_contatados:
            cnpjs_cont = {
                normalizar_cnpj(it.get("fornecedor_cnpj"))
                for it in itens_contatados
                if normalizar_cnpj(it.get("fornecedor_cnpj"))
            }
            qtd_forn = max(1, len(cnpjs_cont))
            st.info(
                f"{len(itens_contatados)} item(ns) ({qtd_forn} fornecedor(es)) já foram consultados. "
                "Recomenda-se avisá-los formalmente da desistência.",
                icon=":material/mail:",
            )
            abrir_emails = st.checkbox(
                "Abrir rascunhos de e-mail de cancelamento após arquivar",
                value=True,
                key=f"dlg_chk_email_cancel_{cesta_alvo['id']}",
            )

        c1, c2 = st.columns([1, 1])
        with c1:
            if st.button("Voltar", width="stretch", key=f"dlg_voltar_canc_{cesta_alvo['id']}"):
                st.rerun()
        with c2:
            if st.button(
                "Cancelar e arquivar",
                type="primary",
                icon=":material/archive:",
                width="stretch",
                key=f"dlg_conf_canc_{cesta_alvo['id']}",
            ):
                motivo_final = motivo_outro.strip() if motivo_sel == "Outro" else motivo_sel
                try:
                    repo_cestas.encerrar_cesta(
                        int(cesta_alvo["id"]),
                        situacao="cancelada",
                        motivo=motivo_final,
                        observacao=obs,
                    )
                except ValueError as exc:
                    st.warning(str(exc), icon=":material/warning:")
                    return

                if abrir_emails and itens_contatados:
                    st.session_state["cesta_ativa_id"] = int(cesta_alvo["id"])
                    st.session_state["etapa_atual"] = "acompanhar"
                    st.session_state["mostrar_emails_cancelamento_cesta_id"] = int(cesta_alvo["id"])
                else:
                    st.session_state["cesta_ativa_id"] = None
                    st.session_state["etapa_atual"] = "pesquisar"
                st.toast(f"Cesta '{cesta_alvo['nome']}' cancelada e movida para Arquivadas.")
                st.rerun()


@st.dialog("Gerenciar cestas", icon=":material/shopping_basket:", width="medium")
def _dialog_gerenciar_cestas(
    repo_cestas: RepositorioCestas,
    cestas_resumo: list[dict[str, Any]],
    cesta_ativa: dict[str, Any] | None,
) -> None:
    ativas = [c for c in cestas_resumo if not c["arquivada"]]
    arquivadas = [c for c in cestas_resumo if c["arquivada"]]

    st.caption("Cestas ativas")
    if not ativas:
        st.caption("Nenhuma cesta ativa.")
    else:
        for c in ativas:
            res = c["resumo"]
            eh_ativa = cesta_ativa is not None and int(c["id"]) == int(cesta_ativa["id"])
            with st.container(border=True):
                col_info, col_acao = st.columns([3, 2], vertical_alignment="center")
                with col_info:
                    sufixo_badge = " :blue-badge[Ativa]" if eh_ativa else ""
                    if res["concluida"]:
                        sufixo_badge += " :green-badge[Concluída]"
                    st.markdown(f"**{c['nome']}**{sufixo_badge}")
                    st.caption(f"{c['total_itens']} item(ns) · {res['etapa_rotulo']} · {res['pendencia']}")
                with col_acao:
                    b_col1, b_col2 = st.columns(2)
                    with b_col1:
                        if st.button(
                            "Ativar",
                            disabled=eh_ativa,
                            width="stretch",
                            key=f"dlg_ativar_cesta_{c['id']}",
                        ):
                            _ativar_cesta(int(c["id"]), res["etapa"])
                            st.rerun()
                    with b_col2:
                        if st.button(
                            "Encerrar",
                            width="stretch",
                            key=f"dlg_enc_lista_{c['id']}",
                        ):
                            st.session_state["_abrir_dialogo_encerrar"] = {
                                "cesta_id": int(c["id"]),
                                "modo": "concluida" if res["concluida"] else "cancelada",
                            }
                            st.rerun()

    st.divider(gap="small")
    if cesta_ativa is not None and not cesta_ativa["arquivada"]:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            nome_ren = st.text_input(
                "Renomear cesta ativa",
                value=cesta_ativa["nome"],
                key="dlg_input_renomear_cesta",
            )
            if st.button("Salvar nome", key="dlg_btn_salvar_renomear"):
                try:
                    repo_cestas.renomear_cesta(int(cesta_ativa["id"]), nome_ren)
                    st.toast("Nome da cesta atualizado.")
                    st.rerun()
                except ValueError as exc:
                    st.warning(str(exc), icon=":material/warning:")

    with st.container(horizontal=True, vertical_alignment="bottom"):
        novo_nome = st.text_input(
            "Nova cesta",
            value="",
            placeholder="Ex.: Mobiliário Dez/2026",
            key="dlg_ger_input_nova",
        )
        if st.button(
            "Criar e ativar",
            type="primary",
            icon=":material/add:",
            key="dlg_ger_btn_criar",
        ):
            try:
                criada = repo_cestas.criar_cesta(novo_nome)
                st.session_state["cesta_ativa_id"] = int(criada["id"])
                st.session_state["etapa_atual"] = "pesquisar"
                st.toast(f"Cesta '{criada['nome']}' criada e ativa.")
                st.rerun()
            except ValueError as exc:
                st.warning(str(exc), icon=":material/warning:")

    st.caption(
        f":material/archive: {len(arquivadas)} cesta(s) arquivada(s) — abra pela pasta "
        "**Arquivadas** no menu lateral para consultar ou desarquivar."
    )

    if cesta_ativa is not None:
        st.divider(gap="small")
        confirma = st.checkbox(
            f"Confirmar exclusão permanente de **{cesta_ativa['nome']}** (esta ação não pode ser desfeita)",
            value=False,
            key=f"dlg_chk_excluir_{cesta_ativa['id']}",
        )
        if st.button(
            "Excluir cesta ativa",
            icon=":material/delete:",
            disabled=not confirma,
            key=f"dlg_btn_excluir_{cesta_ativa['id']}",
        ):
            repo_cestas.excluir_cesta(int(cesta_ativa["id"]))
            st.session_state["cesta_ativa_id"] = None
            st.session_state["etapa_atual"] = "pesquisar"
            st.toast(f"Cesta '{cesta_ativa['nome']}' excluída.")
            st.rerun()


def _sincronizar_ignorar_cache_dlg() -> None:
    st.session_state["cfg_ignorar_cache"] = bool(
        st.session_state.get("dlg_chk_ignorar_cache", False)
    )


@st.dialog("Configurações", icon=":material/settings:")
def _dialog_configuracoes(catalogo_pdm: CatalogoPDM, cache: CacheSQLite) -> None:
    st.markdown("**Pesos do ranking de oportunidade**")
    p_prox = st.slider(
        "Proximidade (%)",
        0,
        100,
        int(st.session_state.get("cfg_peso_prox", 35)),
        5,
        key="dlg_sl_peso_prox",
    )
    p_preco = st.slider(
        "Preço (%)",
        0,
        100,
        int(st.session_state.get("cfg_peso_preco", 35)),
        5,
        key="dlg_sl_peso_preco",
    )
    p_saldo = st.slider(
        "Saldo (%)",
        0,
        100,
        int(st.session_state.get("cfg_peso_saldo", 15)),
        5,
        key="dlg_sl_peso_saldo",
    )
    p_vig = st.slider(
        "Vigência (%)",
        0,
        100,
        int(st.session_state.get("cfg_peso_vig", 15)),
        5,
        key="dlg_sl_peso_vig",
    )
    st.session_state["cfg_peso_prox"] = p_prox
    st.session_state["cfg_peso_preco"] = p_preco
    st.session_state["cfg_peso_saldo"] = p_saldo
    st.session_state["cfg_peso_vig"] = p_vig

    soma = p_prox + p_preco + p_saldo + p_vig
    col_s, col_r = st.columns([2, 1], vertical_alignment="center")
    with col_s:
        if soma == 100:
            st.badge(f"Soma {soma}%", icon=":material/check:", color="green")
        else:
            st.badge(f"Soma {soma}% (será normalizada)", icon=":material/warning:", color="orange")
    with col_r:
        if st.button("Restaurar padrão", width="stretch", key="dlg_btn_restaurar_pesos"):
            st.session_state["cfg_peso_prox"] = 35
            st.session_state["cfg_peso_preco"] = 35
            st.session_state["cfg_peso_saldo"] = 15
            st.session_state["cfg_peso_vig"] = 15
            st.rerun()

    st.divider(gap="small")
    st.markdown("**Dados locais**")

    stats_pdm = catalogo_pdm.estatisticas()
    c_pdm1, c_pdm2 = st.columns([2, 1], vertical_alignment="center")
    with c_pdm1:
        st.markdown("Catálogo PDM")
        st.caption(f"{stats_pdm['total']:,} grupos salvos localmente")
    with c_pdm2:
        if st.button("Atualizar", width="stretch", key="btn_up_pdm"):
            bp_up = st.progress(0.0, text="Atualizando catálogo de PDMs...")
            res_up = catalogo_pdm.sincronizar(on_progress=lambda f, m: bp_up.progress(f, text=m))
            bp_up.empty()
            if res_up["erros"]:
                st.warning(f"Atualização parcial: {res_up['erros'][0]}", icon=":material/warning:")
            else:
                st.success(f"Atualizado ({res_up['total_no_banco']} PDMs).", icon=":material/check_circle:")

    stats_c = cache.estatisticas()
    c_c1, c_c2 = st.columns([2, 1], vertical_alignment="center")
    with c_c1:
        st.markdown("Cache de consultas")
        st.caption(f"{stats_c['total_registros']} resposta(s) salva(s)")
    with c_c2:
        if st.button("Limpar", width="stretch", key="btn_limpar_cache"):
            removidos = cache.limpar()
            st.session_state["contatos_fornecedores"] = {}
            st.success(f"Cache limpo ({removidos} registro(s)).", icon=":material/check_circle:")

    st.toggle(
        "Ignorar cache na próxima busca",
        value=bool(st.session_state.get("cfg_ignorar_cache", False)),
        key="dlg_chk_ignorar_cache",
        on_change=_sincronizar_ignorar_cache_dlg,
    )

    st.divider(gap="small")
    st.markdown("**IA para conferência técnica (opcional — Gemini)**")
    cfg_ia = carregar_config_ia()
    if cfg_ia["api_key"]:
        sufixo_orig = " · variável de ambiente" if cfg_ia["origem_chave"] == "ambiente" else ""
        st.badge(
            f"Chave ativa ({mascarar_chave_api(cfg_ia['api_key'])}{sufixo_orig})",
            icon=":material/check:",
            color="green",
        )
    else:
        st.badge(
            "Sem chave · modo assistido gratuito",
            icon=":material/info:",
            color="gray",
        )

    st.caption(
        "Opcional e gratuita dentro da cota diária do "
        "[Google AI Studio](https://aistudio.google.com/apikey). "
        "A chave fica salva apenas neste computador (`config/ia_config.json`, fora do GitHub). "
        "Recomenda-se enviar apenas propostas e catálogos públicos."
    )

    if st.session_state.get("dlg_msg_ia_ok"):
        st.success(st.session_state.pop("dlg_msg_ia_ok"), icon=":material/check_circle:")
    if st.session_state.get("dlg_msg_ia_err"):
        st.error(st.session_state.pop("dlg_msg_ia_err"), icon=":material/error:")

    ia_key_ver = int(st.session_state.get("dlg_ia_key_ver", 0))
    widget_key_ia = (
        "dlg_input_gemini_key"
        if ia_key_ver == 0
        else f"dlg_input_gemini_key_v{ia_key_ver}"
    )
    chave_digitada = st.text_input(
        "Chave da API Gemini (Google AI Studio)",
        type="password",
        placeholder="Cole sua chave gratuita aqui...",
        key=widget_key_ia,
    )

    opcoes_modelos: list[str] = []
    for mod in (
        list(cfg_ia.get("modelos_disponiveis") or [])
        + list(MODELOS_GEMINI_SUGERIDOS)
        + [cfg_ia.get("modelo") or MODELO_GEMINI_PADRAO]
    ):
        mod_limpo = str(mod or "").strip()
        if mod_limpo and mod_limpo not in opcoes_modelos:
            opcoes_modelos.append(mod_limpo)
    modelo_atual_cfg = str(cfg_ia.get("modelo") or MODELO_GEMINI_PADRAO)
    idx_mod = opcoes_modelos.index(modelo_atual_cfg) if modelo_atual_cfg in opcoes_modelos else 0
    modelo_escolhido = st.selectbox(
        "Modelo Gemini",
        options=opcoes_modelos,
        index=idx_mod,
        key="dlg_select_gemini_modelo",
    )

    with st.container(horizontal=True):
        if st.button(
            "Salvar chave IA",
            type="primary",
            icon=":material/save:",
            key="dlg_btn_salvar_ia",
        ):
            chave_nova = str(chave_digitada or "").strip()
            chave_final = chave_nova or str(cfg_ia.get("api_key") or "").strip()
            if not chave_final:
                st.session_state["dlg_msg_ia_err"] = "Cole uma chave da API Gemini antes de salvar."
                st.rerun(scope="fragment")
            try:
                salvar_config_ia(
                    api_key=chave_final,
                    modelo=modelo_escolhido,
                    modelos_disponiveis=cfg_ia.get("modelos_disponiveis") or [],
                )
                if chave_nova:
                    st.session_state["dlg_ia_key_ver"] = ia_key_ver + 1
                    st.session_state["dlg_msg_ia_ok"] = (
                        f"Chave salva com segurança ({mascarar_chave_api(chave_final)}) "
                        f"usando o modelo **{modelo_escolhido}**."
                    )
                else:
                    st.session_state["dlg_msg_ia_ok"] = (
                        f"Modelo padrão atualizado para **{modelo_escolhido}**."
                    )
            except ValueError as exc:
                st.session_state["dlg_msg_ia_err"] = str(exc)
            st.rerun(scope="fragment")

        if st.button(
            "Testar chave",
            icon=":material/verified:",
            key="dlg_btn_testar_ia",
        ):
            chave_teste = str(chave_digitada or "").strip() or str(cfg_ia.get("api_key") or "").strip()
            if not chave_teste:
                st.session_state["dlg_msg_ia_err"] = "Informe ou salve uma chave da API Gemini para testar."
                st.rerun(scope="fragment")
            with st.spinner("Testando chave e consultando modelos disponíveis..."):
                modelos_ret, err_teste = listar_modelos_gemini(chave_teste)
            if err_teste:
                st.session_state["dlg_msg_ia_err"] = err_teste
            else:
                modelo_salvar = (
                    modelo_escolhido
                    if modelo_escolhido in modelos_ret
                    else (MODELO_GEMINI_PADRAO if MODELO_GEMINI_PADRAO in modelos_ret else modelos_ret[0])
                )
                if str(chave_digitada or "").strip() or cfg_ia["origem_chave"] == "arquivo":
                    salvar_config_ia(
                        api_key=chave_teste,
                        modelo=modelo_salvar,
                        modelos_disponiveis=modelos_ret,
                    )
                    if str(chave_digitada or "").strip():
                        st.session_state["dlg_ia_key_ver"] = ia_key_ver + 1
                st.session_state["dlg_msg_ia_ok"] = (
                    f"Chave válida! **{len(modelos_ret)}** modelo(s) disponível(is). "
                    f"Modelo selecionado: **{modelo_salvar}**."
                )
            st.rerun(scope="fragment")

        if st.button(
            "Remover chave",
            icon=":material/delete:",
            disabled=(cfg_ia["origem_chave"] != "arquivo"),
            key="dlg_btn_remover_ia",
        ):
            remover_chave_ia()
            st.session_state["dlg_ia_key_ver"] = ia_key_ver + 1
            st.session_state["dlg_msg_ia_ok"] = "Chave local removida. O modo assistido gratuito continua ativo."
            st.rerun(scope="fragment")


@st.dialog("Modelo de e-mail", icon=":material/edit:", width="large")
def _dialog_modelo_email(chave_base: str) -> None:
    modelos = carregar_modelos()
    dest_nome = "Fornecedor" if chave_base == "fornecedor" else "Órgão gerenciador"
    st.caption(f"Editando modelo de **{dest_nome}** (salvo localmente em `config/modelos_email.json`).")

    tipo_tpl_rot = st.segmented_control(
        "Formato do modelo",
        options=["Individual (1 item)", "Consolidado (2+ itens)"],
        default="Individual (1 item)",
        required=True,
        key=f"dlg_seg_edit_tpl_{chave_base}",
    )
    chave_modelo_edit = chave_base if tipo_tpl_rot == "Individual (1 item)" else f"{chave_base}_multiplo"

    assunto_edit = st.text_input(
        "Assunto",
        value=modelos[chave_modelo_edit]["assunto"],
        key=f"tpl_assunto_{chave_modelo_edit}",
    )
    corpo_edit = st.text_area(
        "Corpo do e-mail",
        value=modelos[chave_modelo_edit]["corpo"],
        height=230,
        key=f"tpl_corpo_{chave_modelo_edit}",
    )

    st.caption("Marcadores disponíveis")
    cols_m = st.columns(2)
    metade = (len(MARCADORES_DISPONIVEIS) + 1) // 2
    for idx_col, fatia in enumerate((MARCADORES_DISPONIVEIS[:metade], MARCADORES_DISPONIVEIS[metade:])):
        with cols_m[idx_col]:
            for tag, desc in fatia:
                st.caption(f"`{tag}` — {desc}")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Restaurar padrão", width="stretch", key=f"btn_restaurar_{chave_modelo_edit}"):
            restaurado = restaurar_modelos_padrao()
            for ck in (
                "fornecedor",
                "fornecedor_multiplo",
                "gerenciador",
                "gerenciador_multiplo",
                "cancelamento_fornecedor",
                "cancelamento_fornecedor_multiplo",
            ):
                st.session_state.pop(f"tpl_assunto_{ck}", None)
                st.session_state.pop(f"tpl_corpo_{ck}", None)
            st.toast("Modelos restaurados para o padrão.")
            st.rerun()
    with c2:
        if st.button(
            "Salvar modelo",
            type="primary",
            width="stretch",
            key=f"btn_salvar_{chave_modelo_edit}",
        ):
            modelos[chave_modelo_edit] = {"assunto": assunto_edit, "corpo": corpo_edit}
            salvar_modelos(modelos)
            st.toast("Modelo salvo com sucesso.")
            st.rerun()


# ------------------------------------------------------------------
# Componentes compartilhados (contexto da cesta e navegação inferior)
# ------------------------------------------------------------------
def _renderizar_barra_contexto_cesta(
    repo_cestas: RepositorioCestas,
    cestas_resumo: list[dict[str, Any]],
    cesta_ativa: dict[str, Any] | None,
    itens_cesta_raw: list[dict[str, Any]],
    resumo_ativa: dict[str, Any],
) -> None:
    if cesta_ativa is None:
        with st.container(key="ctx_cesta_bar"):
            c_info, c_acao = st.columns([3.5, 2.5], vertical_alignment="center")
            with c_info:
                st.markdown(
                    ":material/search: **Nenhuma cesta vinculada** · Pesquisa avulsa"
                )
            with c_acao:
                with st.container(horizontal=True, horizontal_alignment="right"):
                    st.button(
                        "Nova cesta",
                        icon=":material/add:",
                        key="btn_ctx_nova_cesta",
                        on_click=_dialog_nova_cesta,
                        args=(repo_cestas,),
                    )
                    st.button(
                        "Gerenciar cestas",
                        icon=":material/shopping_basket:",
                        type="tertiary",
                        key="btn_ctx_gerenciar",
                        on_click=_dialog_gerenciar_cestas,
                        args=(repo_cestas, cestas_resumo, None),
                    )
        return

    with st.container(key="ctx_cesta_bar"):
        c_info, c_acao = st.columns([3.6, 2.4], vertical_alignment="center")
        with c_info:
            valor_txt = _fmt_moeda(resumo_ativa["valor_estimado"])
            badge_sit = ""
            if cesta_ativa["arquivada"]:
                if cesta_ativa["situacao"] == "cancelada":
                    badge_sit = " :gray-badge[Cancelada · somente consulta]"
                else:
                    badge_sit = " :green-badge[Concluída · somente consulta]"
            resumo_itens_txt = (
                f"{resumo_ativa['itens_aptos']} item(ns) apto(s) "
                f"({resumo_ativa['reprovados_tecnicos']} não atende)"
                if resumo_ativa["reprovados_tecnicos"] > 0
                else f"{resumo_ativa['total_itens']} item(ns)"
            )
            st.markdown(
                f":material/shopping_basket: **{cesta_ativa['nome']}** · "
                f"{resumo_itens_txt} · {valor_txt}{badge_sit}"
            )
        with c_acao:
            with st.container(horizontal=True, horizontal_alignment="right"):
                if cesta_ativa["arquivada"]:
                    if st.button(
                        "Desarquivar",
                        icon=":material/unarchive:",
                        key="btn_ctx_desarquivar",
                    ):
                        repo_cestas.desarquivar_cesta(int(cesta_ativa["id"]))
                        st.toast(f"Cesta '{cesta_ativa['nome']}' reativada.")
                        st.rerun()
                    st.button(
                        "Fechar",
                        icon=":material/close:",
                        type="tertiary",
                        key="btn_ctx_desvincular",
                        help="Voltar para pesquisa avulsa sem apagar esta cesta.",
                        on_click=_desvincular_cesta,
                    )
                else:
                    modo_padrao = "concluida" if resumo_ativa["concluida"] else "cancelada"
                    st.button(
                        "Encerrar cesta",
                        icon=":material/archive:",
                        type="tertiary",
                        key="btn_ctx_encerrar",
                        on_click=_dialog_encerrar_cesta,
                        args=(repo_cestas, cesta_ativa, itens_cesta_raw),
                        kwargs={"modo_inicial": modo_padrao},
                    )
                    st.button(
                        "Desvincular",
                        icon=":material/close:",
                        type="tertiary",
                        key="btn_ctx_desvincular",
                        help="Voltar para pesquisa avulsa sem apagar esta cesta.",
                        on_click=_desvincular_cesta,
                    )

    if cesta_ativa["arquivada"]:
        data_enc = cesta_ativa["encerrada_em"] or "data não registrada"
        if cesta_ativa["situacao"] == "cancelada":
            motivo = cesta_ativa["motivo_encerramento"] or "não informado"
            obs_extra = (
                f" — {cesta_ativa['observacao_encerramento']}"
                if cesta_ativa["observacao_encerramento"]
                else ""
            )
            st.warning(
                f"**Cesta cancelada** em {data_enc} · Motivo: **{motivo}**{obs_extra}. "
                "Modo somente consulta.",
                icon=":material/archive:",
            )
        else:
            obs_extra = (
                f" — {cesta_ativa['observacao_encerramento']}"
                if cesta_ativa["observacao_encerramento"]
                else ""
            )
            st.info(
                f"**Cesta arquivada como concluída** em {data_enc}{obs_extra}. "
                "Modo somente consulta: dados, e-mails e Excel continuam disponíveis.",
                icon=":material/archive:",
            )


def _renderizar_barra_navegacao_rodape(
    *,
    etapa_voltar: str | None = None,
    label_voltar: str = "",
    etapa_avancar: str | None = None,
    label_avancar: str = "",
    acao_extra: tuple[str, str, Any, tuple[Any, ...], dict[str, Any]] | None = None,
    key_prefix: str,
) -> None:
    st.divider(gap="small")
    c_esq, c_dir = st.columns([1, 1], vertical_alignment="center")
    with c_esq:
        if etapa_voltar:
            st.button(
                label_voltar,
                icon=":material/arrow_back:",
                key=f"{key_prefix}_voltar",
                on_click=_ir_para_etapa,
                args=(etapa_voltar,),
            )
    with c_dir:
        with st.container(horizontal=True, horizontal_alignment="right"):
            if acao_extra is not None:
                lbl_x, ic_x, fn_x, args_x, kw_x = acao_extra
                st.button(
                    lbl_x,
                    icon=ic_x,
                    key=f"{key_prefix}_extra",
                    on_click=fn_x,
                    args=args_x,
                    kwargs=kw_x,
                )
            if etapa_avancar:
                st.button(
                    label_avancar,
                    type="primary",
                    icon=":material/arrow_forward:",
                    icon_position="right",
                    key=f"{key_prefix}_avancar",
                    on_click=_ir_para_etapa,
                    args=(etapa_avancar,),
                )


def _renderizar_bloco_emails_cancelamento(
    cesta_ativa: dict[str, Any],
    itens_cesta_raw: list[dict[str, Any]],
    contatos_fornecedores: dict[str, dict[str, str]],
    *,
    seu_orgao: str,
    sua_uasg: str,
    sua_uf: str,
    expandido: bool = False,
) -> None:
    itens_contatados = [
        it
        for it in itens_cesta_raw
        if str(it.get("status_acompanhamento") or "") in ("Consultado", "Aceitou")
    ]
    if not itens_contatados:
        return

    modelos = carregar_modelos()
    motivo_c = cesta_ativa.get("motivo_encerramento") or "desistência da adesão pelo órgão"
    grupos = agrupar_itens_para_email(itens_contatados, tipo="fornecedor", agrupar=True)

    with st.expander(
        f"E-mails de cancelamento aos fornecedores consultados ({len(grupos)})",
        expanded=expandido,
        icon=":material/mail:",
    ):
        st.caption(
            "Rascunhos prontos para comunicar a desistência formal aos fornecedores já contatados."
        )
        quantidades = {
            _chave_item_ui(it): max(1.0, float(it.get("quantidade_desejada") or 1.0))
            for it in itens_contatados
        }
        for idx_g, grupo in enumerate(grupos):
            itens_g = grupo["itens"]
            eh_multi = len(itens_g) > 1
            chave_tpl = (
                "cancelamento_fornecedor_multiplo" if eh_multi else "cancelamento_fornecedor"
            )
            primeiro = itens_g[0]
            cnpj_p = normalizar_cnpj(primeiro.get("fornecedor_cnpj"))
            contato = contatos_fornecedores.get(cnpj_p) if len(cnpj_p) == 14 else None
            assunto_p, corpo_p, _ = renderizar_rascunho_grupo(
                modelos[chave_tpl]["assunto"],
                modelos[chave_tpl]["corpo"],
                itens_g,
                quantidades=quantidades,
                contato_fornecedor=contato,
                seu_orgao=seu_orgao,
                sua_uasg=sua_uasg,
                sua_uf=sua_uf,
                motivo_cancelamento=motivo_c,
            )
            email_dest = (contato or {}).get("email") or ""
            email_exib = (
                email_dest
                if email_dest and email_dest != "conferir"
                else "conferir (informar manualmente)"
            )
            mailto_url, corpo_omitido = montar_mailto_seguro(email_dest, assunto_p, corpo_p)

            with st.container(border=True):
                st.markdown(
                    f"**{primeiro.get('fornecedor_nome') or 'conferir'}** · "
                    f"{len(itens_g)} item(ns) · Para: `{email_exib}`"
                )
                st.caption("Assunto")
                st.code(assunto_p, language=None)
                st.caption("Corpo")
                st.code(corpo_p, language=None)
                st.link_button(
                    "Abrir no meu e-mail",
                    mailto_url,
                    icon=":material/mail:",
                )
                if corpo_omitido:
                    st.caption(
                        "Texto longo para o limite de abertura automática: o link preenche "
                        "**Para + Assunto**; copie o corpo acima e cole no e-mail."
                    )


# ------------------------------------------------------------------
# Tela 1 — Pesquisar
# ------------------------------------------------------------------
def _renderizar_tela_pesquisar(
    *,
    cache: CacheSQLite,
    catalogo_pdm: CatalogoPDM,
    consultor_contatos: ConsultorContatos,
    repo_cestas: RepositorioCestas,
    cesta_ativa: dict[str, Any] | None,
    cestas_ativas: list[dict[str, Any]],
    total_cesta: int,
    pesos: PesosRanking,
    uf_carona: str,
    sua_uasg: str,
    municipio_ibge_carona: int | str | None,
    nome_municipio_carona: str | None,
) -> None:
    resultado_busca: ResultadoBusca | None = st.session_state.get("resultado_busca")
    stats_pdm = catalogo_pdm.estatisticas()

    ch1, ch2 = st.columns([3, 1], vertical_alignment="bottom")
    with ch1:
        _renderizar_cabecalho_etapa(
            "ETAPA 1 DE 5",
            "Pesquisar atas",
            "Encontre itens vigentes com saldo e adesão permitida." if resultado_busca is None else None,
            key_suffix="pesq",
        )
    with ch2:
        if resultado_busca is not None:
            st.button(
                "Nova busca",
                icon=":material/refresh:",
                on_click=_limpar_busca_callback,
                width="stretch",
                key="btn_nova_busca",
                help="Limpa resultados e filtros anteriores sem apagar sua UASG/UF nem suas cestas.",
            )

    mostrar_form = resultado_busca is None or bool(st.session_state.get("pesq_editando_filtros"))

    clicar_buscar = False
    preco_max_val: float | None = None
    erro_preco: str | None = None
    pdms_selecionados_catalogo: list[str] = list(
        st.session_state.get("pdms_escolhidos_catalogo") or []
    )

    if mostrar_form:
        with st.container(border=True):
            c_seg, c_adv = st.columns([3, 1], vertical_alignment="center")
            with c_seg:
                tipo_busca_rotulo = st.segmented_control(
                    "Buscar por",
                    options=[OPCAO_TIPO_CATMAT, OPCAO_TIPO_PDM],
                    required=True,
                    key="filtro_tipo_busca",
                    label_visibility="collapsed",
                )
            tipo_busca = "pdm" if tipo_busca_rotulo == OPCAO_TIPO_PDM else "catmat"

            with c_adv:
                with st.container(horizontal=True, horizontal_alignment="right"):
                    with st.popover("Avançado", icon=":material/tune:"):
                        st.number_input(
                            "Saldo mínimo disponível p/ adesão",
                            min_value=0,
                            step=1,
                            key="filtro_saldo_min",
                        )
                        st.number_input(
                            "Dias mínimos até vencer",
                            min_value=0,
                            step=1,
                            key="filtro_dias_min",
                        )
                        if tipo_busca == "pdm":
                            st.text_area(
                                "Códigos PDM (manual)",
                                placeholder="Ex.: 309",
                                height=72,
                                key="filtro_codigos_pdm",
                                help="Opcional se você selecionou PDMs pelo nome.",
                            )
                        st.toggle(
                            "Ignorar cache nesta busca",
                            key="cfg_ignorar_cache",
                        )

            if tipo_busca == "pdm":
                if stats_pdm["total"] == 0:
                    st.caption(
                        "O catálogo local de nomes ainda não foi baixado (~15 mil PDMs, leva poucos segundos)."
                    )
                    if st.button("Baixar catálogo oficial de PDMs", key="btn_baixar_pdm"):
                        bp = st.progress(0.0, text="Baixando catálogo oficial de PDMs...")
                        res_cat = catalogo_pdm.sincronizar(
                            on_progress=lambda f, m: bp.progress(f, text=m)
                        )
                        bp.empty()
                        if res_cat["erros"]:
                            st.warning(
                                f"Catálogo parcial ({res_cat['total_no_banco']} PDMs). Erro: {res_cat['erros'][0]}"
                            )
                        else:
                            st.success(f"Catálogo pronto ({res_cat['total_no_banco']} PDMs).")
                        st.rerun()
                else:
                    cp1, cp2 = st.columns([2, 3])
                    with cp1:
                        termo_pdm = st.text_input(
                            "Nome do produto (sem acento)",
                            placeholder="Ex.: armario aco, cadeira, microscopio",
                            key="busca_nome_pdm",
                        )
                        st.caption(f"Catálogo local: {stats_pdm['total']:,} PDMs")
                    with cp2:
                        if termo_pdm.strip():
                            achados_pdm = catalogo_pdm.buscar(termo_pdm, limite=40)
                            if achados_pdm:
                                opcoes_pdm = {
                                    p["codigo_pdm"]: f"{p['codigo_pdm']} — {p['nome_pdm']} ({p['nome_grupo']})"
                                    for p in achados_pdm
                                }
                                pdms_selecionados_catalogo = st.multiselect(
                                    "PDMs encontrados",
                                    options=list(opcoes_pdm.keys()),
                                    format_func=lambda k: opcoes_pdm[k],
                                    key="pdms_escolhidos_catalogo",
                                )
                            else:
                                st.caption("Nenhum PDM encontrado para esse termo.")
                        else:
                            st.caption("Digite o nome do produto ao lado para listar os PDMs correspondentes.")

                st.caption("Na busca por PDM, informe palavras, preço máximo ou UF para limitar o volume.")
            else:
                st.text_area(
                    "Códigos CATMAT (separe por vírgula ou espaço)",
                    height=68,
                    placeholder="Ex.: 630010, 451826",
                    key="filtro_codigos_catmat",
                    help="Não sabe o código CATMAT? Selecione 'Por nome do produto (PDM)' acima.",
                )

            f1, f2, f3 = st.columns(3)
            with f1:
                st.text_input(
                    "Palavras na descrição",
                    placeholder="Ex.: roupeiro 16 portas",
                    key="filtro_palavras",
                )
            with f2:
                st.text_input(
                    "Preço unitário máximo (R$)",
                    placeholder="Ex.: 1.500,00",
                    key="filtro_preco_max",
                )
            with f3:
                st.multiselect(
                    "UF do órgão gerenciador",
                    options=UFS_BRASIL,
                    key="filtro_ufs_ger",
                )

            criterios_sel = st.pills(
                "Critérios",
                options=CRITERIOS_PESQUISA,
                selection_mode="multi",
                key="filtro_criterios",
            )
            criterios_set = set(criterios_sel or [])
            st.caption(
                "Busca rápida: o saldo é consultado depois, só para os itens enviados à cesta."
            )

            c_meta, c_btn = st.columns([3, 1], vertical_alignment="center")
            with c_meta:
                cache_txt = (
                    "ignorar cache"
                    if st.session_state.get("cfg_ignorar_cache")
                    else "cache ativo"
                )
                st.caption(
                    f"Saldo mínimo {st.session_state.get('filtro_saldo_min', 1)} · "
                    f"vence em ≥ {st.session_state.get('filtro_dias_min', 1)} dia(s) · {cache_txt}"
                )
            with c_btn:
                clicar_buscar = st.button(
                    "Buscar atas",
                    type="primary",
                    icon=":material/search:",
                    width="stretch",
                    key="btn_buscar_atas",
                )
    else:
        criterios_set = set(st.session_state.get("filtro_criterios") or [])
        tipo_busca = (
            "pdm"
            if st.session_state.get("filtro_tipo_busca") == OPCAO_TIPO_PDM
            else "catmat"
        )

    palavras_txt = str(st.session_state.get("filtro_palavras") or "")
    preco_max_txt = str(st.session_state.get("filtro_preco_max") or "")
    ufs_gerenciador = tuple(st.session_state.get("filtro_ufs_ger") or [])
    saldo_min = int(st.session_state.get("filtro_saldo_min") or 0)
    dias_min = int(st.session_state.get("filtro_dias_min") or 0)
    so_federal = "Somente órgãos federais" in criterios_set
    so_adesao = "Somente com adesão" in criterios_set
    incluir_futuras = "Incluir atas a iniciar (30 d)" in criterios_set
    busca_rapida = "Busca rápida" in criterios_set
    ignorar_cache = bool(st.session_state.get("cfg_ignorar_cache", False))

    try:
        preco_max_val = parse_preco_br(preco_max_txt)
    except ValueError:
        erro_preco = "Preço máximo inválido. Use números como 1200,50 ou 1.200,50."
    if erro_preco:
        st.error(erro_preco, icon=":material/error:")

    if clicar_buscar:
        codigos_txt = str(
            st.session_state.get("filtro_codigos_pdm" if tipo_busca == "pdm" else "filtro_codigos_catmat")
            or ""
        )
        codigos_digitados = parse_lista_catmats(codigos_txt)
        codigos = (
            list(dict.fromkeys(pdms_selecionados_catalogo + codigos_digitados))
            if tipo_busca == "pdm"
            else codigos_digitados
        )
        valido, msg_erro = validar_filtros_minimos(
            tipo_busca,
            codigos,
            palavras_descricao=palavras_txt,
            preco_max=preco_max_val,
            ufs_gerenciador=ufs_gerenciador,
        )
        if erro_preco:
            st.warning("Corrija o preço máximo antes de buscar.", icon=":material/warning:")
        elif not valido:
            st.warning(msg_erro or "Verifique os filtros informados.", icon=":material/warning:")
        else:
            barra = st.progress(0.0, text="Iniciando consultas aos portais do governo...")
            cliente = ApiClient(cache=cache)
            resultado = executar_busca(
                codigos,
                tipo_busca=tipo_busca,
                api_client=cliente,
                usar_cache=not ignorar_cache,
                incluir_futuras=incluir_futuras,
                consultar_saldo_automatico=not busca_rapida,
                palavras_descricao=palavras_txt,
                preco_max=preco_max_val,
                ufs_gerenciador=ufs_gerenciador,
                pular_nao_federais=so_federal,
                pular_sem_adesao=so_adesao,
                uf_carona=uf_carona or None,
                municipio_ibge_carona=municipio_ibge_carona,
                on_progress=lambda f, m: barra.progress(f, text=m),
            )
            barra.empty()
            st.session_state["resultado_busca"] = resultado
            st.session_state["pesq_editando_filtros"] = False
            st.session_state.pop("msg_reconsulta", None)
            st.rerun()

    if resultado_busca is None:
        st.space("small")
        d1, d2, d3 = st.columns(3, border=True)
        with d1:
            st.caption("DICA")
            st.markdown("**Não sabe o CATMAT?**")
            st.caption(
                "Selecione 'Por nome do produto (PDM)' e escolha no catálogo local (~15 mil grupos)."
            )
        with d2:
            st.caption("RANKING")
            st.markdown("**Proximidade usa sua UASG**")
            st.caption(
                "Com o órgão definido na lateral, a distância até o fornecedor entra na pontuação."
            )
        with d3:
            st.caption("PRÓXIMO PASSO")
            st.markdown("**Marque e envie para Triagem**")
            st.caption(
                "Em Triagem você define quantidades e confirma o saldo (API); em Conferir analisa os PDFs oficiais."
            )
        return

    # Resumo compacto dos filtros quando recolhidos
    if not mostrar_form:
        with st.container(border=True):
            c_res, c_ed = st.columns([4, 1], vertical_alignment="center")
            with c_res:
                tipo_rot = "PDM" if resultado_busca.tipo_busca == "pdm" else "CATMAT"
                partes = [f"{tipo_rot} {', '.join(resultado_busca.catmats)}"]
                if palavras_txt.strip():
                    partes.append(f"descrição '{palavras_txt.strip()}'")
                if preco_max_val is not None:
                    partes.append(f"≤ {_fmt_moeda(preco_max_val)}")
                if ufs_gerenciador:
                    partes.append(f"UF {', '.join(ufs_gerenciador)}")
                if so_federal:
                    partes.append("Federais")
                if so_adesao:
                    partes.append("Com adesão")
                if busca_rapida:
                    partes.append("Busca rápida")
                _renderizar_chips_filtros(partes)
            with c_ed:
                if st.button("Editar filtros", width="stretch", key="btn_editar_filtros"):
                    st.session_state["pesq_editando_filtros"] = True
                    st.rerun()

    # Alertas de status / erros
    if resultado_busca.erros:
        st.error(
            f"**BUSCA INCOMPLETA** — {len(resultado_busca.erros)} consulta(s) às APIs do governo falharam. "
            "Os itens afetados permanecem marcados como **`conferir`**.",
            icon=":material/error:",
        )
        with st.expander("Ver detalhes dos erros"):
            for erro in resultado_busca.erros:
                st.write(f"- {erro}")

    if st.session_state.get("msg_reconsulta"):
        st.success(st.session_state.pop("msg_reconsulta"), icon=":material/check_circle:")
    if st.session_state.get("msg_adicionado_cesta"):
        st.success(st.session_state.pop("msg_adicionado_cesta"), icon=":material/check_circle:")

    qtd_pendentes = sum(1 for item in resultado_busca.itens_avaliados if item_precisa_reconsulta(item))
    if qtd_pendentes > 0:
        c_p1, c_p2 = st.columns([3, 1], vertical_alignment="center")
        somente_busca_rapida = bool(resultado_busca.modo_busca_rapida) and not bool(resultado_busca.erros)
        with c_p1:
            if somente_busca_rapida:
                st.caption(
                    f":material/info: **Busca rápida:** {qtd_pendentes} item(ns) sem saldo consultado. "
                    "Envie os escolhidos para **Triagem** para consultar o saldo apenas dos selecionados."
                )
        with c_p2:
            rotulo_reconsulta = (
                f"Consultar saldo aqui ({qtd_pendentes})"
                if somente_busca_rapida
                else f"Tentar novamente ({qtd_pendentes})"
            )
            help_reconsulta = (
                "Consulta o saldo de todos os resultados agora (mais lento do que consultar só os enviados para Triagem)."
                if somente_busca_rapida
                else "Reconsulta apenas os itens que falharam ou estão sem saldo."
            )
            if st.button(
                rotulo_reconsulta,
                icon=":material/refresh:",
                width="stretch",
                key="btn_retry_pesq",
                help=help_reconsulta,
            ):
                barra_r = st.progress(0.0, text="Reconsultando itens pendentes...")
                novo_res, resumo_r = reconsultar_itens(
                    resultado_busca,
                    uf_carona=uf_carona or None,
                    municipio_ibge_carona=municipio_ibge_carona,
                    on_progress=lambda f, m: barra_r.progress(f, text=m),
                )
                barra_r.empty()
                st.session_state["resultado_busca"] = novo_res
                st.session_state["msg_reconsulta"] = (
                    f"Reconsulta finalizada ({resumo_r['tentados']} item(ns)): "
                    f"**{resumo_r['recuperados']}** recuperado(s), "
                    f"**{resumo_r['ainda_pendentes']}** ainda com `conferir`."
                )
                st.rerun()

    filtros = FiltrosBusca(
        palavras_descricao=palavras_txt,
        preco_max=preco_max_val,
        saldo_min=float(saldo_min),
        so_federal=so_federal,
        so_adesao=so_adesao,
        dias_min_vencimento=int(dias_min),
        ufs_gerenciador=ufs_gerenciador,
    )

    itens_filtrados = aplicar_filtros(resultado_busca.itens_avaliados, filtros)
    vigentes_raw, futuros_raw = separar_vigentes_e_futuros(itens_filtrados)
    contatos_fornecedores = _carregar_contatos_em_cache(
        vigentes_raw + futuros_raw, consultor_contatos
    )

    vigentes_pont = calcular_pontuacao_oportunidade(
        vigentes_raw,
        saldo_desejado=float(saldo_min),
        pesos=pesos,
        uf_carona=uf_carona or "",
        municipio_ibge_carona=municipio_ibge_carona,
        nome_municipio_carona=nome_municipio_carona,
        contatos_fornecedores=contatos_fornecedores,
    )
    futuros_pont = calcular_pontuacao_oportunidade(
        futuros_raw,
        saldo_desejado=float(saldo_min),
        pesos=pesos,
        uf_carona=uf_carona or "",
        municipio_ibge_carona=municipio_ibge_carona,
        nome_municipio_carona=nome_municipio_carona,
        contatos_fornecedores=contatos_fornecedores,
    )

    precos_validos = [
        item["valor_unitario"]
        for item in vigentes_pont
        if item.get("valor_unitario") is not None
    ]
    menor_preco_txt = _fmt_moeda(min(precos_validos)) if precos_validos else "—"
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Vigentes", len(vigentes_pont), border=True, height="stretch")
    m2.metric("A iniciar (30 d)", len(futuros_pont), border=True, height="stretch")
    m3.metric(
        "Com alertas",
        sum(1 for item in vigentes_pont if item.get("alertas")),
        border=True,
        height="stretch",
    )
    m4.metric("Menor valor", menor_preco_txt, border=True, height="stretch")
    m5.metric(
        "Tempo de busca",
        f"{resultado_busca.tempo_segundos:.1f} s" if resultado_busca.tempo_segundos else "—",
        border=True,
        height="stretch",
    )

    with st.container(border=True):
        c_vis, c_ord, c_cols, c_exp = st.columns([2, 2, 1, 1], vertical_alignment="bottom")
        ver_futuras = False
        with c_vis:
            if futuros_pont:
                op_vig = f"Vigentes ({len(vigentes_pont)})"
                op_fut = f"A iniciar ({len(futuros_pont)})"
                escolha_visao = st.segmented_control(
                    "Exibir",
                    options=[op_vig, op_fut],
                    default=op_vig,
                    required=True,
                    label_visibility="collapsed",
                    key="visao_pesquisa",
                )
                ver_futuras = escolha_visao == op_fut
            else:
                st.markdown(f"**Atas vigentes ({len(vigentes_pont)})**")

        with c_ord:
            rotulo_ord = st.selectbox(
                "Ordenar por",
                options=list(OPCOES_ORDENACAO.keys()),
                index=0,
                label_visibility="collapsed",
                key="ord_pesquisa",
            )
        with c_cols:
            mostrar_todas = st.toggle("Todas as colunas", value=False, key="chk_todas_col_pesq")

        criterio_ord = OPCOES_ORDENACAO[rotulo_ord]
        vigentes_ord = ordenar_itens(vigentes_pont, criterio_ord)
        futuros_ord = ordenar_itens(futuros_pont, criterio_ord)

        with c_exp:
            excel_bytes = gerar_excel(
                vigentes_ord,
                resultado_busca,
                filtros,
                itens_futuros=futuros_ord,
                contatos_fornecedores=contatos_fornecedores,
                uf_carona=uf_carona or None,
                uasg_carona=sua_uasg or None,
            )
            st.download_button(
                label="Excel",
                icon=":material/download:",
                data=excel_bytes,
                file_name=f"atas_busca_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )

        itens_tabela = futuros_ord if ver_futuras else vigentes_ord
        if not itens_tabela:
            st.info("Nenhum item atende aos filtros atuais.", icon=":material/info:")
            selecionados: list[dict[str, Any]] = []
        else:
            st.caption("Marque as caixinhas à esquerda das linhas para enviar à sua cesta.")
            df_tab = montar_dataframe_exibicao(
                itens_tabela,
                contatos_fornecedores=contatos_fornecedores,
                incluir_dias_iniciar=ver_futuras,
                modo_enxuto=not mostrar_todas,
                contexto="pesquisa",
            )
            ev_tab = _renderizar_tabela_selecionavel(
                df_tab,
                key="tabela_futuras" if ver_futuras else "tabela_vigentes",
                incluir_dias_iniciar=ver_futuras,
                alt="Resultados da pesquisa de atas de registro de preços para seleção",
            )
            selecionados = _extrair_linhas_selecionadas(ev_tab, itens_tabela)
            estrat_txt = f" · {resultado_busca.estrategia_busca}" if resultado_busca.estrategia_busca else ""
            st.caption(
                f"Mostrando {len(itens_tabela)} item(ns) · "
                f"Enriquecidos: {resultado_busca.total_bruto_ativos} · "
                f"Descartados no pré-filtro: {resultado_busca.pulou_por_pre_filtro}{estrat_txt}"
            )

    if itens_tabela:
        with st.container(key="pesq_barra_envio"):
            cs1, cs2 = st.columns([3, 1.2], vertical_alignment="center")
            with cs1:
                if cesta_ativa is None:
                    st.markdown(
                        f":blue-badge[{len(selecionados)} selecionado(s)] "
                        "Nenhuma cesta vinculada — escolha ou crie uma ao enviar."
                    )
                elif cesta_ativa["arquivada"]:
                    st.caption(
                        f"A cesta **{cesta_ativa['nome']}** está arquivada (somente consulta). "
                        "Desarquive ou escolha outra cesta ativa para adicionar itens."
                    )
                else:
                    st.markdown(
                        f":blue-badge[{len(selecionados)} selecionado(s)] "
                        f"Serão enviados para **{cesta_ativa['nome']}**."
                    )
            with cs2:
                if cesta_ativa is None:
                    st.button(
                        f"Enviar para uma cesta ({len(selecionados)})",
                        type="primary",
                        icon=":material/arrow_forward:",
                        icon_position="right",
                        disabled=len(selecionados) == 0,
                        width="stretch",
                        key="btn_add_cesta",
                        on_click=_dialog_enviar_para_cesta,
                        args=(repo_cestas, cestas_ativas, selecionados),
                    )
                elif st.button(
                    f"Enviar à cesta ({len(selecionados)})",
                    type="primary",
                    icon=":material/arrow_forward:",
                    icon_position="right",
                    disabled=len(selecionados) == 0 or bool(cesta_ativa["arquivada"]),
                    width="stretch",
                    key="btn_add_cesta",
                ):
                    novos, atualizados = repo_cestas.adicionar_itens(
                        int(cesta_ativa["id"]), selecionados
                    )
                    st.session_state["msg_adicionado_cesta"] = (
                        f"Enviados para **{cesta_ativa['nome']}**: "
                        f"**{novos}** novo(s) e **{atualizados}** atualizado(s)."
                    )
                    st.rerun()

    if cesta_ativa is not None:
        _renderizar_barra_navegacao_rodape(
            etapa_avancar="cesta",
            label_avancar=f"Ir para Triagem ({total_cesta})",
            key_prefix="nav_pesq",
        )


def _consultar_documentos_pncp_item(
    cliente_docs: ApiClient,
    item: dict[str, Any],
    *,
    repo_cestas: RepositorioCestas,
    cesta_id: int,
    arquivada: bool,
) -> dict[str, Any]:
    """Consulta anexos da ata/edital, detalhes do item e linkSistemaOrigem (Compras.gov.br)."""
    erros_item: list[str] = []
    arquivos_ata: list[dict[str, str]] = []
    arquivos_compra: list[dict[str, str]] = []
    detalhe_item: dict[str, Any] | None = None
    compra_meta: dict[str, Any] | None = None

    dados_ata = extrair_dados_pncp_ata(item.get("codigo_pncp_ata"))
    if dados_ata:
        cnpj_a, seq_c, ano_a, seq_a = dados_ata
        arqs_a, err_a = cliente_docs.consultar_pncp_arquivos_ata(
            cnpj_a, ano_a, seq_c, seq_a
        )
        if err_a:
            erros_item.append(err_a)
        elif arqs_a:
            arquivos_ata = arqs_a

    dados_compra = extrair_cnpj_pncp_compra(item.get("codigo_pncp_compra"))
    if dados_compra:
        cnpj_c, seq_c_int, ano_c = dados_compra
        arqs_c, err_c = cliente_docs.consultar_pncp_arquivos_compra(
            cnpj_c, ano_c, seq_c_int
        )
        if err_c:
            erros_item.append(err_c)
        elif arqs_c:
            arquivos_compra = arqs_c

        meta_c, err_m = cliente_docs.consultar_pncp_compra(cnpj_c, ano_c, seq_c_int)
        if err_m:
            erros_item.append(err_m)
        elif isinstance(meta_c, dict):
            compra_meta = meta_c
            link_orig = url_https_segura(meta_c.get("link_sistema_origem"))
            if link_orig and not arquivada:
                repo_cestas.atualizar_verificacao_tecnica(
                    cesta_id,
                    _chave_item_ui(item),
                    link_sistema_origem=link_orig,
                )

        num_item_limpo = normalizar_numero_item(item.get("item"))
        if num_item_limpo.isdigit():
            det, err_d = cliente_docs.consultar_pncp_item_detalhe(
                cnpj_c, ano_c, seq_c_int, int(num_item_limpo)
            )
            if err_d:
                erros_item.append(err_d)
            else:
                detalhe_item = det

    resultado_docs = {
        "arquivos_ata": arquivos_ata,
        "arquivos_compra": arquivos_compra,
        "detalhe_item": detalhe_item,
        "compra_meta": compra_meta,
        "erros": erros_item,
    }
    if not arquivada:
        repo_cestas.salvar_conferencia_item(
            cesta_id,
            _chave_item_ui(item),
            docs_pncp=resultado_docs,
        )
    return resultado_docs


def _badge_verificacao_tecnica(status_tec: str) -> str:
    mapa = {
        "Atende": ":green-badge[Atende]",
        "Ressalvas": ":orange-badge[Ressalvas]",
        "Não atende": ":red-badge[Não atende]",
        "Conferir": ":blue-badge[Conferir]",
    }
    return mapa.get(status_tec, "")


def _fmt_tamanho_arquivo(tamanho_bytes: int) -> str:
    if tamanho_bytes >= 1024 * 1024:
        return f"{tamanho_bytes / (1024 * 1024):.1f} MB"
    if tamanho_bytes >= 1024:
        return f"{tamanho_bytes / 1024:.0f} KB"
    return f"{tamanho_bytes} B"


# ------------------------------------------------------------------
# Tela 2 — Triagem (quantidades, saldo real e descarte de inviáveis)
# ------------------------------------------------------------------
def _renderizar_tela_cesta(
    *,
    repo_cestas: RepositorioCestas,
    cesta_ativa: dict[str, Any],
    itens_cesta_raw: list[dict[str, Any]],
    cache: CacheSQLite,
    consultor_contatos: ConsultorContatos,
    pesos: PesosRanking,
    saldo_min: float,
    sua_uasg: str,
    uf_carona: str,
    municipio_ibge_carona: int | str | None,
    nome_municipio_carona: str | None,
) -> None:
    arquivada = bool(cesta_ativa["arquivada"])
    cid_ativo = int(cesta_ativa["id"])
    resumo = diagnosticar_etapa_cesta(itens_cesta_raw)
    itens_aptos, itens_reprovados = separar_itens_aptos_e_reprovados(itens_cesta_raw)

    ch1, ch2 = st.columns([3, 1], vertical_alignment="bottom")
    with ch1:
        _renderizar_cabecalho_etapa(
            "ETAPA 2 DE 5",
            f"Triagem · {cesta_ativa['nome']}",
            "Defina quantidades desejadas, confirme saldo real (API) e descarte atas inviáveis antes da conferência técnica.",
            key_suffix="cesta",
        )
    with ch2:
        if itens_cesta_raw:
            contatos_tmp = _carregar_contatos_em_cache(itens_cesta_raw, consultor_contatos)
            excel_cesta = gerar_excel_cesta(
                cesta_ativa["nome"],
                itens_cesta_raw,
                contatos_fornecedores=contatos_tmp,
                uf_carona=uf_carona or None,
                uasg_carona=sua_uasg or None,
                erros=st.session_state.get("erros_cesta") or [],
            )
            st.download_button(
                label="Excel",
                icon=":material/download:",
                data=excel_cesta,
                file_name=f"cesta_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )

    with st.container(key="cesta_status_slot"):
        if st.session_state.get("msg_cesta"):
            msg_ok_cesta = st.session_state.pop("msg_cesta")
            st.success(msg_ok_cesta, icon=":material/check_circle:")
            st.toast(msg_ok_cesta, icon=":material/check_circle:")

        erros_cesta = st.session_state.get("erros_cesta") or []
        if erros_cesta:
            st.error(
                f"**BUSCA INCOMPLETA na triagem** — {len(erros_cesta)} consulta(s) falharam ao atualizar saldo/dados. "
                "Os itens afetados continuam marcados como `conferir`.",
                icon=":material/error:",
            )
            with st.expander("Ver detalhes dos erros da triagem"):
                for e in erros_cesta:
                    st.write(f"- {e}")

    saldo_confirmados = max(0, resumo["itens_aptos"] - resumo["sem_saldo"])
    frac_saldo = (saldo_confirmados / resumo["itens_aptos"]) if resumo["itens_aptos"] > 0 else 0.0
    frac_conf = (
        resumo["verificados_tecnicos"] / resumo["total_itens"]
        if resumo["total_itens"] > 0
        else 0.0
    )

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        _renderizar_kpi_card(
            "Itens aptos",
            str(resumo["itens_aptos"]),
            sufixo=f"de {resumo['total_itens']}" if resumo["reprovados_tecnicos"] > 0 else "",
        )
    with m2:
        _renderizar_kpi_card(
            "Saldo confirmado",
            str(saldo_confirmados),
            sufixo=f"de {resumo['itens_aptos']}",
            progresso=frac_saldo,
        )
    with m3:
        _renderizar_kpi_card(
            "Conferidos",
            str(resumo["verificados_tecnicos"]),
            sufixo=f"de {resumo['total_itens']}",
            progresso=frac_conf,
        )
    with m4:
        _renderizar_kpi_card("Valor estimado", _fmt_moeda(resumo["valor_estimado"]))

    if not itens_cesta_raw:
        st.info(
            "Sua cesta está vazia. Pesquise atas e envie os itens selecionados para esta cesta.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="pesquisar",
            label_voltar="Ir para Pesquisar",
            key_prefix="nav_cesta_vazia",
        )
        return

    contatos_fornecedores = _carregar_contatos_em_cache(itens_cesta_raw, consultor_contatos)
    itens_pont = calcular_pontuacao_oportunidade(
        itens_cesta_raw,
        saldo_desejado=float(saldo_min),
        pesos=pesos,
        uf_carona=uf_carona or "",
        municipio_ibge_carona=municipio_ibge_carona,
        nome_municipio_carona=nome_municipio_carona,
        contatos_fornecedores=contatos_fornecedores,
    )

    with st.container(border=True):
        c_tit, c_ord, c_cols = st.columns([2, 2, 1], vertical_alignment="bottom")
        with c_tit:
            st.markdown("**Triagem de atas**")
            st.caption("Ações valem para todos os itens, ou apenas para os marcados.")
        with c_ord:
            rotulo_ord = st.selectbox(
                "Ordenar cesta por",
                options=list(OPCOES_ORDENACAO.keys()),
                index=0,
                label_visibility="collapsed",
                key="ord_cesta",
            )
        with c_cols:
            mostrar_todas = st.toggle("Todas as colunas", value=False, key="chk_todas_col_cesta")

        itens_ord = ordenar_itens(itens_pont, OPCOES_ORDENACAO[rotulo_ord])

        df_cesta = montar_dataframe_exibicao(
            itens_ord,
            contatos_fornecedores=contatos_fornecedores,
            incluir_situacao=True,
            modo_enxuto=not mostrar_todas,
            contexto="cesta",
        )
        ev_cesta = _renderizar_tabela_selecionavel(
            df_cesta,
            key="tabela_cesta",
            alt="Itens salvos na cesta para triagem de saldo, quantidade e conferência técnica",
        )
        marcados = _extrair_linhas_selecionadas(ev_cesta, itens_ord)
        itens_alvo = marcados if marcados else itens_ord

        with st.container(horizontal=True):
            if st.button(
                f"Consultar saldo ({len(itens_alvo)})",
                type="primary",
                icon=":material/refresh:",
                disabled=arquivada,
                key="btn_saldo_cesta",
            ):
                chaves_alvo = {_chave_item_ui(x) for x in itens_alvo}
                barra_c = st.progress(0.0, text="Consultando saldo e dados da cesta...")
                atualizados, resumo_c = reconsultar_itens_cesta(
                    itens_cesta_raw,
                    chaves_alvo=chaves_alvo,
                    uf_carona=uf_carona or None,
                    municipio_ibge_carona=municipio_ibge_carona,
                    on_progress=lambda f, m: barra_c.progress(f, text=m),
                )
                barra_c.empty()
                repo_cestas.atualizar_itens(cid_ativo, atualizados)
                st.session_state["erros_cesta"] = resumo_c["erros"]
                st.session_state["msg_cesta"] = (
                    f"Saldo/dados atualizados para **{resumo_c['tentados']}** item(ns): "
                    f"**{resumo_c['recuperados']}** completo(s), "
                    f"**{resumo_c['ainda_pendentes']}** ainda com `conferir`."
                )
                st.rerun()

            if len(marcados) == 1:
                item_unico = marcados[0]
                if st.button(
                    f"Conferir item ({_formatar_item_curto(item_unico.get('item'))})",
                    icon=":material/fact_check:",
                    key="btn_ir_conferir_item",
                ):
                    st.session_state[f"pncp_sel_{cid_ativo}"] = _chave_item_ui(item_unico)
                    st.session_state["etapa_atual"] = "conferir"
                    st.rerun()

            if st.button(
                f"Remover ({len(marcados)})",
                icon=":material/delete:",
                disabled=len(marcados) == 0 or arquivada,
                key="btn_rem_cesta",
            ):
                removidos = repo_cestas.remover_itens(
                    cid_ativo, [_chave_item_ui(x) for x in marcados]
                )
                st.session_state["msg_cesta"] = f"{removidos} item(ns) removido(s) da cesta."
                st.rerun()

    # Card de quantidades desejadas e limite legal (50%) — movido de Contatar para Triagem
    with st.container(border=True):
        st.markdown("**Quantidades desejadas e limite legal (50%)**")
        st.caption(
            "Edite a coluna **Qtd. desejada**. O sistema compara automaticamente com o limite de 50% "
            "(art. 86, § 4º) e com o saldo da API, atualizando o valor estimado da cesta."
        )
        if itens_reprovados:
            st.caption(
                f":material/info: {len(itens_reprovados)} item(ns) marcado(s) como **Não atende** "
                "não entram na definição de quantidades (mas seguem preservados em **3 · Conferir**)."
            )

        if not itens_aptos:
            st.info(
                "Todos os itens desta cesta estão marcados como **Não atende**. "
                "Revise a decisão em **3 · Conferir** ou pesquise novas atas.",
                icon=":material/info:",
            )
        else:
            quantidades_atuais: dict[str, float] = {}
            linhas_qtd: list[dict[str, Any]] = []
            mapa_chaves_qtd: list[str] = []
            for item in itens_aptos:
                chave_i = _chave_item_ui(item)
                qtd_salva = max(1, int(round(float(item.get("quantidade_desejada") or 1.0))))
                mapa_chaves_qtd.append(chave_i)
                quantidades_atuais[chave_i] = float(qtd_salva)

                lim_50 = item.get("limite_50_pct")
                saldo_api = item.get("saldo_api")
                if lim_50 is not None and qtd_salva > float(lim_50) + 1e-6:
                    verif = f"Acima de 50% ({formatar_numero_br(float(lim_50))})"
                elif saldo_api is not None and qtd_salva > float(saldo_api) + 1e-6:
                    verif = f"Acima do saldo ({formatar_numero_br(float(saldo_api))})"
                elif saldo_api is None:
                    verif = "Saldo a conferir"
                else:
                    verif = "OK"

                linhas_qtd.append(
                    {
                        "Ata": str(item.get("ata") or ""),
                        "Item": str(item.get("item") or ""),
                        "Descrição": str(item.get("descricao") or "")[:60],
                        "Fornecedor": str(item.get("fornecedor_nome") or "conferir")[:32],
                        "Conferência": str(item.get("verificacao_tecnica_status") or "Não verificada"),
                        "Limite 50% (Lei)": float(lim_50) if lim_50 is not None else float("nan"),
                        "Saldo API": _valor_texto_ou_conferir(saldo_api),
                        "Qtd. desejada": qtd_salva,
                        "Verificação": verif,
                    }
                )

            colunas_desabilitadas = [
                "Ata",
                "Item",
                "Descrição",
                "Fornecedor",
                "Conferência",
                "Limite 50% (Lei)",
                "Saldo API",
                "Verificação",
            ]
            if arquivada:
                colunas_desabilitadas.append("Qtd. desejada")

            df_qtd_editado = st.data_editor(
                pd.DataFrame(linhas_qtd),
                hide_index=True,
                disabled=colunas_desabilitadas,
                column_config={
                    "Limite 50% (Lei)": st.column_config.NumberColumn(format="%.2f"),
                    "Qtd. desejada": st.column_config.NumberColumn(min_value=1, step=1, format="%d"),
                },
                key=f"editor_qtd_cesta_{cid_ativo}",
                alt="Tabela de quantidades desejadas por item apto com verificação do limite legal de 50 por cento e saldo",
            )

            novas_quantidades: dict[str, float] = {}
            alertas_qtd: list[str] = []
            for idx_q, chave_i in enumerate(mapa_chaves_qtd):
                raw_q = df_qtd_editado.iloc[idx_q]["Qtd. desejada"]
                try:
                    val_q = max(1.0, float(raw_q))
                except (TypeError, ValueError):
                    val_q = 1.0
                novas_quantidades[chave_i] = val_q

                item_ref = itens_aptos[idx_q]
                lim_50 = item_ref.get("limite_50_pct")
                saldo_api = item_ref.get("saldo_api")
                if lim_50 is not None and val_q > float(lim_50) + 1e-6:
                    alertas_qtd.append(
                        f"Ata {item_ref.get('ata')} / Item {item_ref.get('item')}: quantidade "
                        f"**{formatar_numero_br(val_q)}** ultrapassa o limite de 50% "
                        f"({formatar_numero_br(float(lim_50))}) — art. 86, § 4º."
                    )
                if saldo_api is not None and val_q > float(saldo_api) + 1e-6:
                    alertas_qtd.append(
                        f"Ata {item_ref.get('ata')} / Item {item_ref.get('item')}: quantidade "
                        f"**{formatar_numero_br(val_q)}** maior que o saldo da API "
                        f"({formatar_numero_br(float(saldo_api))})."
                    )

            if not arquivada and novas_quantidades != quantidades_atuais:
                repo_cestas.atualizar_quantidades(cid_ativo, novas_quantidades)
                st.rerun()

            for alerta_q in alertas_qtd:
                st.warning(alerta_q, icon=":material/warning:")

    _renderizar_barra_navegacao_rodape(
        etapa_voltar="pesquisar",
        label_voltar="Voltar para Pesquisar",
        etapa_avancar="conferir",
        label_avancar="Continuar para Conferir",
        acao_extra=(
            "Pular para Contatar",
            ":material/mail:",
            _ir_para_etapa,
            ("contatar",),
            {},
        ),
        key_prefix="nav_cesta",
    )


# ------------------------------------------------------------------
# Tela 3 — Conferir (documentos oficiais PNCP e equivalência técnica)
# ------------------------------------------------------------------
def _renderizar_tela_conferir(
    *,
    repo_cestas: RepositorioCestas,
    cesta_ativa: dict[str, Any],
    itens_cesta_raw: list[dict[str, Any]],
    cache: CacheSQLite,
    consultor_contatos: ConsultorContatos,
    pesos: PesosRanking,
    saldo_min: float,
    uf_carona: str,
    municipio_ibge_carona: int | str | None,
    nome_municipio_carona: str | None,
) -> None:
    arquivada = bool(cesta_ativa["arquivada"])
    cid_ativo = int(cesta_ativa["id"])
    resumo = diagnosticar_etapa_cesta(itens_cesta_raw)

    _renderizar_cabecalho_etapa(
        "ETAPA 3 DE 5",
        f"Conferência técnica · {cesta_ativa['nome']}",
        "Consulte documentos oficiais (PNCP / Compras.gov.br), compare propostas com sua especificação e registre o parecer técnico. Etapa opcional para itens simples.",
        key_suffix="conferir",
    )

    if not itens_cesta_raw:
        st.info(
            "Sua cesta está vazia. Adicione atas em **Pesquisar** para iniciar a conferência técnica.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="pesquisar",
            label_voltar="Ir para Pesquisar",
            key_prefix="nav_conferir_vazia",
        )
        return

    with st.container(key="conferir_status_slot"):
        msg_conf = st.session_state.pop("msg_conferir", None) or st.session_state.pop(
            "msg_cesta", None
        )
        if msg_conf:
            st.success(msg_conf, icon=":material/check_circle:")
            st.toast(msg_conf, icon=":material/check_circle:")

    if "docs_pncp_cache_ui" not in st.session_state:
        st.session_state["docs_pncp_cache_ui"] = {}
    if "ata_pdf_cache_ui" not in st.session_state:
        st.session_state["ata_pdf_cache_ui"] = {}
    if "propostas_inspecionadas_ui" not in st.session_state:
        st.session_state["propostas_inspecionadas_ui"] = {}
    if "pacotes_equiv_ui" not in st.session_state:
        st.session_state["pacotes_equiv_ui"] = {}

    docs_ui: dict[str, dict[str, Any]] = st.session_state["docs_pncp_cache_ui"]
    ata_pdf_ui: dict[str, dict[str, Any]] = st.session_state["ata_pdf_cache_ui"]
    prop_ui: dict[str, dict[str, Any]] = st.session_state["propostas_inspecionadas_ui"]
    pacotes_ui: dict[str, dict[str, Any]] = st.session_state["pacotes_equiv_ui"]

    chaves_com_docs_db = repo_cestas.listar_chaves_com_docs(cid_ativo)
    chaves_com_docs = set(chaves_com_docs_db) | {
        _chave_item_ui(it) for it in itens_cesta_raw if _chave_item_ui(it) in docs_ui
    }
    frac_conf = (
        resumo["verificados_tecnicos"] / resumo["total_itens"]
        if resumo["total_itens"] > 0
        else 0.0
    )
    frac_docs = (
        len(chaves_com_docs) / resumo["total_itens"] if resumo["total_itens"] > 0 else 0.0
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        _renderizar_kpi_card(
            "Conferidos",
            str(resumo["verificados_tecnicos"]),
            sufixo=f"de {resumo['total_itens']}",
            progresso=frac_conf,
        )
    with k2:
        _renderizar_kpi_card("Atende / Ressalvas", str(resumo["atende_ou_ressalvas"]))
    with k3:
        _renderizar_kpi_card(
            "Não atende",
            str(resumo["reprovados_tecnicos"]),
            sufixo="fora de Contatar" if resumo["reprovados_tecnicos"] > 0 else "",
        )
    with k4:
        _renderizar_kpi_card(
            "Documentos PNCP",
            str(len(chaves_com_docs)),
            sufixo=f"de {resumo['total_itens']}",
            progresso=frac_docs,
        )

    contatos_fornecedores = _carregar_contatos_em_cache(itens_cesta_raw, consultor_contatos)
    itens_pont = calcular_pontuacao_oportunidade(
        itens_cesta_raw,
        saldo_desejado=float(saldo_min),
        pesos=pesos,
        uf_carona=uf_carona or "",
        municipio_ibge_carona=municipio_ibge_carona,
        nome_municipio_carona=nome_municipio_carona,
        contatos_fornecedores=contatos_fornecedores,
    )
    itens_ord = ordenar_itens(itens_pont, "oportunidade_desc")

    op_todos = f"Todos ({len(itens_ord)})"
    op_pend = f"Pendentes ({resumo['pendentes_conferencia']})"
    op_ok = f"Atende / Ressalvas ({resumo['atende_ou_ressalvas']})"
    op_rep = f"Não atende ({resumo['reprovados_tecnicos']})"

    cf1, cf2 = st.columns([3.2, 1.4], vertical_alignment="center")
    with cf1:
        filtro_conf = st.segmented_control(
            "Filtrar itens da conferência",
            options=[op_todos, op_pend, op_ok, op_rep],
            default=op_todos,
            required=True,
            label_visibility="collapsed",
            key=f"filtro_conf_seg_{cid_ativo}",
        )
    if filtro_conf == op_pend:
        itens_visiveis = [
            it
            for it in itens_ord
            if str(it.get("verificacao_tecnica_status") or "Não verificada")
            in ("Não verificada", "Conferir")
        ]
    elif filtro_conf == op_ok:
        itens_visiveis = [
            it
            for it in itens_ord
            if str(it.get("verificacao_tecnica_status") or "Não verificada")
            in ("Atende", "Ressalvas")
        ]
    elif filtro_conf == op_rep:
        itens_visiveis = [it for it in itens_ord if item_reprovado_tecnicamente(it)]
    else:
        itens_visiveis = itens_ord

    with cf2:
        buscar_docs = st.button(
            f"Buscar documentos PNCP ({len(itens_visiveis)})",
            icon=":material/description:",
            disabled=len(itens_visiveis) == 0,
            width="stretch",
            key="btn_docs_cesta",
        )

    if buscar_docs:
        cliente_docs = ApiClient(cache=cache, timeout=20, tentativas=2, espera_base=1.5)
        with st.spinner(
            f"Consultando documentos oficiais no PNCP ({len(itens_visiveis)} item(ns))..."
        ):
            for item in itens_visiveis:
                chave = _chave_item_ui(item)
                docs_ui[chave] = _consultar_documentos_pncp_item(
                    cliente_docs,
                    item,
                    repo_cestas=repo_cestas,
                    cesta_id=cid_ativo,
                    arquivada=arquivada,
                )
        st.rerun()

    if not itens_visiveis:
        st.info(
            "Nenhum item neste filtro. Selecione **Todos** acima para visualizar os demais itens da cesta.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="cesta",
            label_voltar="Voltar para Triagem",
            etapa_avancar="contatar",
            label_avancar=f"Continuar para Contatar ({resumo['itens_aptos']})",
            key_prefix="nav_conferir",
        )
        return

    col_mestre, col_detalhe = st.columns([2, 3])
    chaves_ord = [_chave_item_ui(it) for it in itens_visiveis]
    mapa_itens = {_chave_item_ui(it): it for it in itens_visiveis}
    anexos_por_item = repo_cestas.contar_anexos_por_item(cid_ativo)

    key_pncp_sel = f"pncp_sel_{cid_ativo}"
    if st.session_state.get(key_pncp_sel) not in mapa_itens:
        st.session_state[key_pncp_sel] = chaves_ord[0]
    chave_sel = str(st.session_state[key_pncp_sel])

    with col_mestre:
        with st.container(border=True, key="pncp_lista_mestre", gap=None):
            st.html(
                '<div style="padding:7px 12px;font-size:11px;letter-spacing:0.08em;'
                'text-transform:uppercase;font-weight:600;color:#9A9EA4;'
                'background:#FAFAF8;border-bottom:1px solid #E6E4DE;">'
                f"Itens exibidos ({len(itens_visiveis)})"
                "</div>"
            )
            for idx_m, ch in enumerate(chaves_ord):
                it = mapa_itens[ch]
                eh_sel = ch == chave_sel
                item_curto = _formatar_item_curto(it.get("item"))
                forn_limpo = _formatar_nome_limpo(
                    it.get("fornecedor_nome") or "conferir", max_len=34
                )
                badge_doc = (
                    ":green-badge[Docs ok]"
                    if ch in chaves_com_docs
                    else ":gray-badge[Não buscado]"
                )
                badge_tec = _badge_verificacao_tecnica(
                    str(it.get("verificacao_tecnica_status") or "Não verificada")
                )
                qtd_anx = anexos_por_item.get(ch, 0)
                badge_anx = (
                    f":gray-badge[{qtd_anx} anexo{'s' if qtd_anx != 1 else ''}]"
                    if qtd_anx > 0
                    else ""
                )
                badges_linha = " ".join(b for b in (badge_doc, badge_tec, badge_anx) if b)
                label_m = (
                    f"**{it.get('ata')} · item {item_curto}**  {badges_linha}  \n"
                    f":gray[{forn_limpo}]"
                )
                wrap_key = "pncp_item_ativo" if eh_sel else f"pncp_item_inativo_{idx_m}"
                with st.container(key=wrap_key, gap=None):
                    if st.button(
                        label_m,
                        type="tertiary",
                        width="stretch",
                        key=f"btn_pncp_mestre_{cesta_ativa['id']}_{idx_m}",
                    ):
                        st.session_state[key_pncp_sel] = ch
                        st.rerun()

    with col_detalhe:
        item_det = mapa_itens[chave_sel]
        item_det_curto = _formatar_item_curto(item_det.get("item"))
        chave_segura = re.sub(r"[^A-Za-z0-9_]", "_", chave_sel)
        forn_det = _formatar_nome_limpo(
            item_det.get("fornecedor_nome") or "conferir", max_len=48
        )
        org_det = _formatar_nome_limpo(
            item_det.get("orgao_gerenciador") or "conferir", max_len=42
        )
        dt_fim = item_det.get("data_vigencia_final")
        fim_txt = dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir"
        val_txt = (
            _fmt_moeda(float(item_det["valor_unitario"]))
            if item_det.get("valor_unitario") is not None
            else "conferir"
        )
        qtd_det = max(1, int(round(float(item_det.get("quantidade_desejada") or 1.0))))
        conf_salva = repo_cestas.obter_conferencia_item(cid_ativo, chave_sel)
        if chave_sel not in docs_ui and isinstance(conf_salva.get("docs_pncp"), dict):
            docs_ui[chave_sel] = conf_salva["docs_pncp"]
        info_docs = docs_ui.get(chave_sel)
        compra_meta = (info_docs or {}).get("compra_meta") if isinstance(info_docs, dict) else None
        link_origem = url_https_segura(
            (compra_meta or {}).get("link_sistema_origem")
            or item_det.get("link_sistema_origem")
        )

        with st.container(border=True, key=f"cesta_detalhe_card_{cesta_ativa['id']}"):
            st.html(
                '<div style="padding-bottom:10px;border-bottom:1px solid #E6E4DE;margin-bottom:8px;">'
                '<div style="font-size:15px;font-weight:600;color:#1B1F24;line-height:1.3;">'
                f"Ata {html.escape(str(item_det.get('ata') or 'conferir'))} · item {html.escape(item_det_curto)}"
                "</div>"
                '<div style="font-size:12px;color:#666B72;margin-top:2px;line-height:1.4;">'
                f"{html.escape(forn_det)} · {html.escape(org_det)} · "
                f'<strong style="color:#1B1F24;">{html.escape(val_txt)}</strong> · '
                f"qtd {qtd_det} · vence {html.escape(fim_txt)}"
                "</div>"
                "</div>"
            )

            link_ata = url_https_segura(item_det.get("link_ata_pncp"))
            link_compra = url_https_segura(item_det.get("link_compra_pncp"))
            lc1, lc2, lc3 = st.columns(3)
            with lc1:
                if link_ata:
                    st.link_button(
                        "Ata no PNCP",
                        link_ata,
                        icon=":material/open_in_new:",
                        width="stretch",
                    )
                else:
                    st.caption("Link da ata: conferir")
            with lc2:
                if link_compra:
                    st.link_button(
                        "Edital no PNCP",
                        link_compra,
                        icon=":material/open_in_new:",
                        width="stretch",
                    )
                else:
                    st.caption("Link do edital: conferir")
            with lc3:
                if link_origem:
                    st.link_button(
                        "Compras.gov.br",
                        link_origem,
                        icon=":material/open_in_new:",
                        width="stretch",
                        help="Abre a contratação no Compras.gov.br para baixar a proposta anexada pela empresa.",
                    )
                else:
                    if st.button(
                        "Link Compras.gov.br",
                        icon=":material/link:",
                        width="stretch",
                        key=f"btn_link_origem_{cesta_ativa['id']}_{chave_segura}",
                        help="Consulta o PNCP para obter o link direto da contratação no Compras.gov.br.",
                    ):
                        cliente_um = ApiClient(cache=cache, timeout=20, tentativas=2, espera_base=1.5)
                        with st.spinner("Consultando link do sistema de origem no PNCP..."):
                            docs_ui[chave_sel] = _consultar_documentos_pncp_item(
                                cliente_um,
                                item_det,
                                repo_cestas=repo_cestas,
                                cesta_id=int(cesta_ativa["id"]),
                                arquivada=arquivada,
                            )
                        st.rerun()

            tab_docs_pncp, tab_equiv = st.tabs(
                ["Documentos PNCP", "Conferir equivalência"],
                key=f"tabs_cesta_det_{cesta_ativa['id']}",
                on_change="rerun",
            )

            with tab_docs_pncp:
                if info_docs is None:
                    st.caption(
                        "Clique em **Buscar documentos PNCP** acima para carregar os anexos oficiais "
                        "e o link direto do **Compras.gov.br**."
                    )
                else:
                    for e in info_docs.get("erros") or []:
                        st.warning(f"Falha parcial: {e}", icon=":material/warning:")

                    det = info_docs.get("detalhe_item")
                    if isinstance(det, dict):
                        val_est = det.get("valor_unitario_estimado")
                        val_est_txt = (
                            _fmt_moeda(float(val_est)) if val_est is not None else "conferir"
                        )
                        un_txt = str(det.get("unidade_medida") or "conferir")
                        crit_txt = str(det.get("criterio_julgamento") or "conferir")
                        st.html(
                            '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));'
                            'gap:12px;padding:8px 0 6px 0;font-size:12px;">'
                            '<div><div style="color:#666B72;">Valor estimado</div>'
                            f'<div style="font-weight:600;color:#1B1F24;margin-top:2px;">{html.escape(val_est_txt)}</div></div>'
                            '<div><div style="color:#666B72;">Unidade</div>'
                            f'<div style="font-weight:600;color:#1B1F24;margin-top:2px;">{html.escape(un_txt)}</div></div>'
                            '<div><div style="color:#666B72;">Critério</div>'
                            f'<div style="font-weight:600;color:#1B1F24;margin-top:2px;">{html.escape(crit_txt)}</div></div>'
                            "</div>"
                        )
                        if det.get("informacao_complementar"):
                            st.caption(f"Informação complementar: {det['informacao_complementar']}")

                    arqs_ata = info_docs.get("arquivos_ata") or []
                    arqs_compra = info_docs.get("arquivos_compra") or []
                    if arqs_ata:
                        st.html(
                            '<div style="font-size:11px;letter-spacing:0.08em;text-transform:uppercase;'
                            'font-weight:600;color:#9A9EA4;margin-top:8px;margin-bottom:2px;">'
                            "Arquivos da ata</div>"
                        )
                        for doc in arqs_ata:
                            url_doc = url_https_segura(doc.get("url"))
                            if not url_doc:
                                continue
                            titulo_doc = limpar_texto_externo_curto(doc.get("titulo") or "Documento")
                            data_doc = limpar_texto_externo_curto(
                                doc.get("data_publicacao") or "", max_len=20
                            )
                            pub = f" ({data_doc})" if data_doc else ""
                            st.link_button(
                                f"{titulo_doc}{pub}",
                                url_doc,
                                icon=":material/description:",
                                type="tertiary",
                            )
                    if arqs_compra:
                        st.html(
                            '<div style="font-size:11px;letter-spacing:0.08em;text-transform:uppercase;'
                            'font-weight:600;color:#9A9EA4;margin-top:10px;margin-bottom:2px;">'
                            "Edital / Termo de Referência</div>"
                        )
                        for doc in arqs_compra:
                            url_doc = url_https_segura(doc.get("url"))
                            if not url_doc:
                                continue
                            titulo_doc = limpar_texto_externo_curto(doc.get("titulo") or "Documento")
                            data_doc = limpar_texto_externo_curto(
                                doc.get("data_publicacao") or "", max_len=20
                            )
                            pub = f" ({data_doc})" if data_doc else ""
                            st.link_button(
                                f"{titulo_doc}{pub}",
                                url_doc,
                                icon=":material/description:",
                                type="tertiary",
                            )
                    if not arqs_ata and not arqs_compra and not info_docs.get("erros"):
                        st.caption("Nenhum anexo retornado pelo PNCP para este item.")

            with tab_equiv:
                # Hidrata trecho da Ata salvo no banco quando ainda não carregado na sessão
                if chave_sel not in ata_pdf_ui and (
                    conf_salva.get("ata_trecho") or conf_salva.get("ata_pdf_bytes")
                ):
                    ata_pdf_ui[chave_sel] = {
                        "erro": None,
                        "aviso": None,
                        "trecho_ata": conf_salva.get("ata_trecho"),
                        "pdf_bytes": conf_salva.get("ata_pdf_bytes"),
                        "pdf_nome": conf_salva.get("ata_pdf_nome") or "",
                    }

                # 1 · Especificação desejada pela UASG
                esp_salva = str(item_det.get("especificacao_uasg") or "")
                esp_key = f"esp_uasg_{cid_ativo}_{chave_segura}"
                if esp_key not in st.session_state:
                    st.session_state[esp_key] = esp_salva

                esp_atual = st.text_area(
                    "1 · Especificação desejada pela UASG",
                    key=esp_key,
                    height=115,
                    disabled=arquivada,
                    placeholder=(
                        "Cole aqui a especificação técnica do DFD / Termo de Referência da sua UASG "
                        "(dimensões, material, tensão elétrica, acessórios, garantia, normas etc.)."
                    ),
                )
                with st.container(horizontal=True):
                    if st.button(
                        "Salvar especificação",
                        icon=":material/save:",
                        disabled=arquivada,
                        key=f"btn_salvar_esp_{cid_ativo}_{chave_segura}",
                    ):
                        repo_cestas.atualizar_verificacao_tecnica(
                            cid_ativo,
                            chave_sel,
                            especificacao_uasg=esp_atual,
                        )
                        st.session_state["msg_conferir"] = "Especificação da UASG salva neste item."
                        st.rerun()
                    if st.button(
                        f"Aplicar a toda a cesta ({len(itens_ord)})",
                        icon=":material/content_copy:",
                        disabled=arquivada or not esp_atual.strip(),
                        key=f"btn_aplicar_esp_cesta_{cid_ativo}_{chave_segura}",
                        help="Copia esta especificação para todos os itens desta cesta (útil quando todas as atas concorrem para o mesmo produto).",
                    ):
                        qtd_alt = repo_cestas.aplicar_especificacao_cesta(
                            cid_ativo, esp_atual
                        )
                        for ch_outro in [_chave_item_ui(it) for it in itens_ord]:
                            k_outro = f"esp_uasg_{cid_ativo}_{re.sub(r'[^A-Za-z0-9_]', '_', ch_outro)}"
                            if k_outro != esp_key:
                                st.session_state[k_outro] = esp_atual
                        st.session_state["msg_conferir"] = (
                            f"Especificação aplicada a **{qtd_alt}** item(ns) da cesta."
                        )
                        st.rerun()

                st.divider()

                # 2 · Camada 1 — Triagem rápida pela Ata (PDF oficial do PNCP)
                st.markdown("**2 · Camada 1 — Triagem pela Ata (PNCP)**")
                st.caption(
                    "Lê o PDF oficial da Ata no PNCP e localiza o trecho deste item para descartar "
                    "rapidamente incompatibilidades óbvias (marca, modelo ou especificação)."
                )
                if st.button(
                    "Ler item no PDF da Ata (PNCP)",
                    icon=":material/auto_stories:",
                    key=f"btn_ler_ata_{cid_ativo}_{chave_segura}",
                ):
                    cliente_ata = ApiClient(cache=cache, timeout=25, tentativas=2, espera_base=1.5)
                    with st.spinner("Baixando e lendo o PDF da Ata no PNCP..."):
                        if chave_sel not in docs_ui:
                            docs_ui[chave_sel] = _consultar_documentos_pncp_item(
                                cliente_ata,
                                item_det,
                                repo_cestas=repo_cestas,
                                cesta_id=cid_ativo,
                                arquivada=arquivada,
                            )
                        arqs_ata_disp = (docs_ui.get(chave_sel) or {}).get("arquivos_ata") or []
                        if not arqs_ata_disp:
                            ata_pdf_ui[chave_sel] = {
                                "erro": "O PNCP não retornou arquivo PDF da Ata para este item.",
                                "trecho_ata": None,
                                "pdf_bytes": None,
                                "pdf_nome": "",
                            }
                        else:
                            url_ata_pdf = url_https_segura(arqs_ata_disp[0].get("url"))
                            titulo_ata_pdf = limpar_texto_externo_curto(
                                arqs_ata_disp[0].get("titulo") or "Ata_PNCP.pdf"
                            )
                            bytes_pdf, nome_arq_pdf, err_dl = cliente_ata.baixar_arquivo_pncp(url_ata_pdf)
                            if err_dl or not bytes_pdf:
                                ata_pdf_ui[chave_sel] = {
                                    "erro": err_dl or "Não foi possível baixar o PDF da Ata.",
                                    "trecho_ata": None,
                                    "pdf_bytes": None,
                                    "pdf_nome": "",
                                }
                            else:
                                res_pdf = extrair_texto_pdf(bytes_pdf)
                                if res_pdf.erro:
                                    ata_pdf_ui[chave_sel] = {
                                        "erro": res_pdf.erro,
                                        "trecho_ata": None,
                                        "pdf_bytes": bytes_pdf,
                                        "pdf_nome": nome_arq_pdf,
                                    }
                                elif res_pdf.provavelmente_escaneado:
                                    ata_pdf_ui[chave_sel] = {
                                        "erro": None,
                                        "aviso": (
                                            f"O PDF da Ata ({res_pdf.total_paginas} pág.) parece escaneado "
                                            "como imagem (sem texto selecionável). Ele será incluído no "
                                            "pacote .zip para conferência visual."
                                        ),
                                        "trecho_ata": None,
                                        "pdf_bytes": bytes_pdf,
                                        "pdf_nome": nome_arq_pdf,
                                    }
                                    if not arquivada:
                                        repo_cestas.salvar_conferencia_item(
                                            cid_ativo,
                                            chave_sel,
                                            ata_trecho=None,
                                            ata_pdf_nome=nome_arq_pdf,
                                            ata_pdf_bytes=bytes_pdf,
                                        )
                                else:
                                    loc = localizar_trecho_item_texto(
                                        res_pdf.paginas,
                                        item_det.get("item") or "",
                                        descricao_referencia=str(item_det.get("descricao") or ""),
                                        valor_unitario=item_det.get("valor_unitario"),
                                    )
                                    loc["arquivo_nome"] = f"{titulo_ata_pdf} ({nome_arq_pdf})"
                                    loc["total_paginas"] = res_pdf.total_paginas
                                    trecho_salvar = loc if loc["encontrado"] else None
                                    ata_pdf_ui[chave_sel] = {
                                        "erro": None,
                                        "aviso": (
                                            None
                                            if loc["encontrado"]
                                            else (
                                                f"O item {item_det_curto} não foi localizado automaticamente "
                                                f"nas {res_pdf.total_paginas} páginas do PDF da Ata. "
                                                "Confira o arquivo diretamente ou anexe a proposta abaixo."
                                            )
                                        ),
                                        "trecho_ata": trecho_salvar,
                                        "pdf_bytes": bytes_pdf,
                                        "pdf_nome": nome_arq_pdf,
                                    }
                                    if not arquivada:
                                        repo_cestas.salvar_conferencia_item(
                                            cid_ativo,
                                            chave_sel,
                                            ata_trecho=trecho_salvar,
                                            ata_pdf_nome=nome_arq_pdf,
                                            ata_pdf_bytes=bytes_pdf,
                                        )
                    st.rerun()

                info_ata_pdf = ata_pdf_ui.get(chave_sel)
                if isinstance(info_ata_pdf, dict):
                    if info_ata_pdf.get("erro"):
                        st.warning(info_ata_pdf["erro"], icon=":material/warning:")
                    if info_ata_pdf.get("aviso"):
                        st.info(info_ata_pdf["aviso"], icon=":material/info:")
                    trecho_ata_salvo = info_ata_pdf.get("trecho_ata")
                    if isinstance(trecho_ata_salvo, dict) and trecho_ata_salvo.get("trecho"):
                        p_ini = trecho_ata_salvo.get("pagina_inicial")
                        p_fim = trecho_ata_salvo.get("pagina_final")
                        pag_txt = f"pág. {p_ini}" if p_ini == p_fim else f"pág. {p_ini}–{p_fim}"
                        conf_txt = str(trecho_ata_salvo.get("confianca") or "media")
                        st.caption(
                            f"Trecho encontrado na Ata ({pag_txt} de {trecho_ata_salvo.get('total_paginas', '?')} "
                            f"· confiança: **{conf_txt}**):"
                        )
                        altura_ata = (
                            220
                            if (
                                len(trecho_ata_salvo["trecho"]) > 550
                                or len(trecho_ata_salvo["trecho"].splitlines()) > 8
                            )
                            else "content"
                        )
                        st.code(
                            trecho_ata_salvo["trecho"],
                            language=None,
                            wrap_lines=True,
                            height=altura_ata,
                        )

                st.divider()

                # 3 · Camada 2 — Proposta e catálogo da empresa (PDF ou ZIP)
                st.markdown("**3 · Camada 2 — Proposta / catálogo da empresa (PDF ou ZIP)**")
                st.caption(
                    "Baixe o arquivo da proposta no **Compras.gov.br** (ou use o arquivo enviado pelo fornecedor) "
                    "e envie abaixo. Se for um **.zip**, certidões e documentos de habilitação são desmarcados automaticamente."
                )

                anexos_salvos_db = conf_salva.get("anexos") or []
                arquivos_salvos_selecionados: list[ArquivoInspecionado] = []
                if anexos_salvos_db:
                    st.caption(f"**Arquivos salvos neste item ({len(anexos_salvos_db)}):**")
                    for anx in anexos_salvos_db:
                        arq_salvo_obj = ArquivoInspecionado(
                            id_arquivo=anx["id_arquivo"],
                            nome_exibicao=anx["nome_exibicao"],
                            origem_zip=anx["origem_zip"],
                            extensao=anx["extensao"],
                            tamanho_bytes=anx["tamanho_bytes"],
                            categoria=anx["categoria"],
                            motivo_categoria=anx["motivo_categoria"],
                            selecionado_padrao=True,
                            conteudo_bytes=anx["conteudo_bytes"],
                            suporta_extracao_texto=anx["suporta_extracao_texto"],
                            aviso=anx["aviso"],
                        )
                        origem_s = f" (de {arq_salvo_obj.origem_zip})" if arq_salvo_obj.origem_zip else ""
                        c_chk_s, c_dl_s, c_rm_s = st.columns([8, 1, 1], vertical_alignment="center")
                        with c_chk_s:
                            usar_salvo = st.checkbox(
                                f"[Salvo] {arq_salvo_obj.nome_exibicao} · "
                                f"{_fmt_tamanho_arquivo(arq_salvo_obj.tamanho_bytes)}{origem_s}",
                                value=True,
                                help=arq_salvo_obj.motivo_categoria or "Arquivo salvo na cesta",
                                key=f"chk_salvo_{cid_ativo}_{chave_segura}_{anx['db_id']}",
                            )
                            if usar_salvo:
                                arquivos_salvos_selecionados.append(arq_salvo_obj)
                        with c_dl_s:
                            st.download_button(
                                "",
                                data=arq_salvo_obj.conteudo_bytes,
                                file_name=Path(arq_salvo_obj.nome_exibicao).name or "anexo",
                                icon=":material/download:",
                                help=f"Baixar {arq_salvo_obj.nome_exibicao}",
                                key=f"btn_dl_anx_{cid_ativo}_{chave_segura}_{anx['db_id']}",
                            )
                        with c_rm_s:
                            if st.button(
                                "",
                                icon=":material/delete:",
                                disabled=arquivada,
                                help=f"Remover {arq_salvo_obj.nome_exibicao} dos arquivos salvos",
                                key=f"btn_rm_anx_{cid_ativo}_{chave_segura}_{anx['db_id']}",
                            ):
                                repo_cestas.remover_anexo_item(cid_ativo, chave_sel, int(anx["db_id"]))
                                pacotes_ui.pop(chave_sel, None)
                                st.rerun()

                up_ver_key = f"up_ver_{cid_ativo}_{chave_segura}"
                up_ver = int(st.session_state.get(up_ver_key, 0))
                up_widget_key = (
                    f"up_prop_{cid_ativo}_{chave_segura}"
                    if up_ver == 0
                    else f"up_prop_{cid_ativo}_{chave_segura}_v{up_ver}"
                )
                uploads_prop = st.file_uploader(
                    "Arquivos da proposta ou catálogo (.pdf, .zip, .docx, .xlsx, .txt ou imagens)",
                    type=["pdf", "zip", "docx", "xlsx", "txt", "csv", "png", "jpg", "jpeg", "webp"],
                    accept_multiple_files=True,
                    disabled=arquivada,
                    key=up_widget_key,
                )

                novos_arquivos_selecionados: list[ArquivoInspecionado] = []
                if uploads_prop:
                    assinatura_up = tuple((f.name, f.size) for f in uploads_prop)
                    cache_up = prop_ui.get(chave_sel)
                    if not isinstance(cache_up, dict) or cache_up.get("assinatura") != assinatura_up:
                        lista_bruta = [(f.name, f.getvalue()) for f in uploads_prop]
                        arqs_insp, avisos_up = inspecionar_arquivos_enviados(lista_bruta)
                        prop_ui[chave_sel] = {
                            "assinatura": assinatura_up,
                            "arquivos": arqs_insp,
                            "avisos": avisos_up,
                        }
                    arqs_insp = prop_ui[chave_sel]["arquivos"]
                    avisos_up = prop_ui[chave_sel]["avisos"]

                    for av in avisos_up:
                        st.warning(av, icon=":material/warning:")

                    qtd_hab = sum(1 for a in arqs_insp if a.categoria == "habilitacao_ignorar")
                    qtd_prop = sum(1 for a in arqs_insp if a.categoria == "proposta_catalogo")
                    st.caption(
                        f"**{len(arqs_insp)}** novo(s) arquivo(s) identificado(s): "
                        f"**{qtd_prop}** proposta/catálogo · **{qtd_hab}** habilitação (desmarcado por padrão)."
                    )
                    for idx_a, arq in enumerate(arqs_insp):
                        origem_txt = f" (de {arq.origem_zip})" if arq.origem_zip else ""
                        cat_tag = (
                            "Proposta/Catálogo"
                            if arq.categoria == "proposta_catalogo"
                            else "Habilitação"
                            if arq.categoria == "habilitacao_ignorar"
                            else "Verificar"
                        )
                        rotulo_chk = (
                            f"[{cat_tag}] {arq.nome_exibicao} · {_fmt_tamanho_arquivo(arq.tamanho_bytes)}"
                            f"{origem_txt}"
                        )
                        marcado_arq = st.checkbox(
                            rotulo_chk,
                            value=arq.selecionado_padrao,
                            help=arq.motivo_categoria + (f" · {arq.aviso}" if arq.aviso else ""),
                            key=f"chk_arq_{cid_ativo}_{chave_segura}_v{up_ver}_{idx_a}_{arq.id_arquivo}",
                        )
                        if marcado_arq:
                            novos_arquivos_selecionados.append(arq)
                else:
                    prop_ui.pop(chave_sel, None)

                # Combina arquivos salvos marcados + novos arquivos marcados (sem duplicatas)
                arquivos_selecionados: list[ArquivoInspecionado] = []
                sigs_sel: set[tuple[str, int]] = set()
                for arq_cand in arquivos_salvos_selecionados + novos_arquivos_selecionados:
                    sig = (arq_cand.nome_exibicao, arq_cand.tamanho_bytes)
                    if sig not in sigs_sel:
                        sigs_sel.add(sig)
                        arquivos_selecionados.append(arq_cand)

                st.divider()

                # 4 · Analisar equivalência (Modo Híbrido)
                st.markdown("**4 · Analisar equivalência (Modo Híbrido)**")
                cfg_ia = carregar_config_ia()
                if "erro_ia_ui" not in st.session_state:
                    st.session_state["erro_ia_ui"] = {}
                erros_ia_ui: dict[str, str] = st.session_state["erro_ia_ui"]

                with st.expander(
                    "Ver / editar regras de comparação (Skill)",
                    icon=":material/tune:",
                    key=f"exp_regras_comp_{cid_ativo}_{chave_segura}",
                ):
                    regras_salvas = carregar_regras_comparacao()
                    key_regras_ed = f"txt_regras_comp_{cid_ativo}_{chave_segura}"
                    if key_regras_ed not in st.session_state:
                        st.session_state[key_regras_ed] = regras_salvas
                    novo_txt_regras = st.text_area(
                        "Regras de comparação técnica (salvas em config/regras_comparacao.md)",
                        key=key_regras_ed,
                        height=220,
                    )
                    with st.container(horizontal=True):
                        if st.button(
                            "Salvar regras",
                            icon=":material/save:",
                            key=f"btn_salvar_regras_{cid_ativo}_{chave_segura}",
                        ):
                            try:
                                salvar_regras_comparacao(novo_txt_regras)
                                st.success("Regras de comparação salvas.", icon=":material/check_circle:")
                            except ValueError as exc:
                                st.error(str(exc), icon=":material/error:")
                        st.button(
                            "Restaurar padrão",
                            icon=":material/restart_alt:",
                            key=f"btn_restaurar_regras_{cid_ativo}_{chave_segura}",
                            on_click=_cb_restaurar_regras_comparacao,
                            args=(key_regras_ed,),
                        )

                clicar_analisar_ia = False
                clicar_gerar_pacote = False
                forcar_visual_ia = False
                tem_chave_ia = bool(cfg_ia.get("api_key"))

                with st.container(horizontal=True):
                    if tem_chave_ia:
                        clicar_analisar_ia = st.button(
                            "Analisar com IA agora (1 clique)",
                            type="primary",
                            icon=":material/auto_awesome:",
                            disabled=arquivada,
                            key=f"btn_analisar_ia_{cid_ativo}_{chave_segura}",
                        )
                        clicar_gerar_pacote = st.button(
                            "Gerar pacote de comparação",
                            type="secondary",
                            icon=":material/fact_check:",
                            key=f"btn_gerar_pacote_{cid_ativo}_{chave_segura}",
                        )
                    else:
                        clicar_gerar_pacote = st.button(
                            "Gerar pacote de comparação",
                            type="primary",
                            icon=":material/fact_check:",
                            key=f"btn_gerar_pacote_{cid_ativo}_{chave_segura}",
                        )

                if tem_chave_ia:
                    forcar_visual_ia = st.checkbox(
                        "Enviar PDFs também como imagem (leitura visual de fotos/tabelas — mais lento)",
                        value=False,
                        disabled=arquivada,
                        key=f"chk_vis_ia_{cid_ativo}_{chave_segura}",
                        help=(
                            "Por padrão, PDFs com texto legível são enviados apenas como texto (muito mais rápido), "
                            "enquanto imagens e PDFs escaneados sempre vão em modo visual. Marque esta opção se a "
                            "proposta tiver fotos, desenhos ou tabelas que só aparecem bem visualmente."
                        ),
                    )
                    st.caption(
                        f"IA ativa: **{cfg_ia['modelo']}** ({mascarar_chave_api(cfg_ia['api_key'])}) · "
                        "PDFs com texto vão em modo rápido; imagens e PDFs escaneados vão automaticamente "
                        "em modo visual. O pacote gratuito continua disponível como plano B."
                    )
                else:
                    st.caption(
                        "Sem chave de API: use o modo assistido gratuito (copiar prompt ou baixar `.zip`). "
                        "Para análise em 1 clique dentro do app (incluindo PDFs escaneados e imagens), "
                        "cadastre uma chave gratuita do Google AI Studio em **Configurações** na barra lateral."
                    )

                if clicar_gerar_pacote or clicar_analisar_ia:
                    trecho_c1 = (ata_pdf_ui.get(chave_sel) or {}).get("trecho_ata")
                    ata_bytes_zip = (ata_pdf_ui.get(chave_sel) or {}).get("pdf_bytes")
                    ata_nome_zip = (ata_pdf_ui.get(chave_sel) or {}).get("pdf_nome") or "01_Ata_PNCP.pdf"

                    if (
                        not esp_atual.strip()
                        and not trecho_c1
                        and not ata_bytes_zip
                        and not arquivos_selecionados
                    ):
                        st.warning(
                            "Informe a especificação da UASG e/ou carregue a Ata (Camada 1) ou a "
                            "proposta da empresa (Camada 2) antes de analisar.",
                            icon=":material/warning:",
                        )
                    else:
                        erros_ia_ui.pop(chave_sel, None)
                        if esp_atual != esp_salva and not arquivada:
                            repo_cestas.atualizar_verificacao_tecnica(
                                cid_ativo,
                                chave_sel,
                                especificacao_uasg=esp_atual,
                            )
                        regras_atuais = carregar_regras_comparacao()
                        pacote_res = montar_pacote_equivalencia(
                            item_det,
                            especificacao_uasg=esp_atual,
                            regras=regras_atuais,
                            trecho_ata=trecho_c1,
                            arquivos_selecionados=arquivos_selecionados,
                        )
                        pacote_res["gerado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M")
                        pacote_res["qtd_arquivos_proposta"] = len(arquivos_selecionados)
                        zip_bytes = gerar_zip_pacote_equivalencia(
                            pacote_res["prompt"],
                            arquivos_selecionados=arquivos_selecionados,
                            ata_pdf_bytes=ata_bytes_zip,
                            ata_pdf_nome=ata_nome_zip,
                        )
                        pacote_res["zip_bytes"] = zip_bytes
                        pacotes_ui[chave_sel] = pacote_res

                        if not arquivada:
                            repo_cestas.salvar_conferencia_item(
                                cid_ativo,
                                chave_sel,
                                ata_trecho=trecho_c1 if trecho_c1 is not None else conf_salva.get("ata_trecho"),
                                ata_pdf_nome=ata_nome_zip if ata_bytes_zip else conf_salva.get("ata_pdf_nome", ""),
                                ata_pdf_bytes=ata_bytes_zip if ata_bytes_zip else conf_salva.get("ata_pdf_bytes"),
                                pacote=pacote_res,
                                novos_anexos=novos_arquivos_selecionados,
                            )

                        if clicar_analisar_ia:
                            with st.spinner(f"Analisando equivalência técnica com {cfg_ia['modelo']}..."):
                                res_ia = analisar_equivalencia_gemini(
                                    api_key=cfg_ia["api_key"],
                                    prompt_texto=pacote_res["prompt"],
                                    modelo=cfg_ia["modelo"],
                                    arquivos_selecionados=arquivos_selecionados,
                                    ata_pdf_bytes=ata_bytes_zip,
                                    ata_pdf_nome=ata_nome_zip,
                                    ata_escaneada=bool(ata_bytes_zip and not trecho_c1),
                                    arquivos_visuais=pacote_res.get("arquivos_visuais") or [],
                                    forcar_binario_pdfs=forcar_visual_ia,
                                )
                            if not res_ia.sucesso:
                                msg_err = res_ia.erro or "Falha desconhecida ao chamar a API Gemini."
                                if res_ia.cota_excedida:
                                    msg_err += (
                                        " O pacote assistido gratuito logo abaixo já foi salvo e está pronto "
                                        "para copiar/colar ou baixar em .zip."
                                    )
                                erros_ia_ui[chave_sel] = msg_err
                                if novos_arquivos_selecionados and not arquivada:
                                    st.session_state[up_ver_key] = up_ver + 1
                                    prop_ui.pop(chave_sel, None)
                                    st.rerun()
                            else:
                                meta_ia = {
                                    "modelo_usado": res_ia.modelo_usado,
                                    "arquivos_enviados_binario": res_ia.arquivos_enviados_binario,
                                    "avisos": res_ia.avisos,
                                    "tokens_entrada": res_ia.tokens_entrada,
                                    "tokens_saida": res_ia.tokens_saida,
                                    "tempo_segundos": res_ia.tempo_segundos,
                                    "executada_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
                                }
                                pacote_res["analise_ia_meta"] = meta_ia
                                pacotes_ui[chave_sel] = pacote_res
                                if not arquivada:
                                    repo_cestas.atualizar_verificacao_tecnica(
                                        cid_ativo,
                                        chave_sel,
                                        especificacao_uasg=esp_atual,
                                        status=res_ia.status_sugerido,
                                        parecer=res_ia.parecer_markdown,
                                    )
                                    repo_cestas.salvar_conferencia_item(
                                        cid_ativo,
                                        chave_sel,
                                        pacote=pacote_res,
                                    )
                                st.session_state.pop(f"seg_tec_{cid_ativo}_{chave_segura}", None)
                                st.session_state.pop(f"par_tec_{cid_ativo}_{chave_segura}", None)
                                if novos_arquivos_selecionados and not arquivada:
                                    st.session_state[up_ver_key] = up_ver + 1
                                    prop_ui.pop(chave_sel, None)
                                tempo_msg = (
                                    f" em {float(res_ia.tempo_segundos):.1f}s".replace(".", ",")
                                    if res_ia.tempo_segundos is not None
                                    else ""
                                )
                                st.session_state["msg_conferir"] = (
                                    f"Análise concluída com **{res_ia.modelo_usado}**{tempo_msg}! "
                                    f"Situação técnica sugerida: **{res_ia.status_sugerido}**."
                                )
                                st.rerun()
                        elif novos_arquivos_selecionados and not arquivada:
                            st.session_state[up_ver_key] = up_ver + 1
                            prop_ui.pop(chave_sel, None)
                            st.rerun()

                if erros_ia_ui.get(chave_sel):
                    st.error(erros_ia_ui[chave_sel], icon=":material/error:")

                # Se ainda não está na sessão, restaura o pacote salvo no banco (inclusive .zip)
                pacote_pronto = pacotes_ui.get(chave_sel)
                if pacote_pronto is None and isinstance(conf_salva.get("pacote"), dict):
                    pac_db = dict(conf_salva["pacote"])
                    if pac_db.get("prompt"):
                        arqs_para_zip = arquivos_salvos_selecionados or [
                            ArquivoInspecionado(
                                id_arquivo=a["id_arquivo"],
                                nome_exibicao=a["nome_exibicao"],
                                origem_zip=a["origem_zip"],
                                extensao=a["extensao"],
                                tamanho_bytes=a["tamanho_bytes"],
                                categoria=a["categoria"],
                                motivo_categoria=a["motivo_categoria"],
                                selecionado_padrao=True,
                                conteudo_bytes=a["conteudo_bytes"],
                                suporta_extracao_texto=a["suporta_extracao_texto"],
                                aviso=a["aviso"],
                            )
                            for a in anexos_salvos_db
                        ]
                        pac_db["zip_bytes"] = gerar_zip_pacote_equivalencia(
                            str(pac_db["prompt"]),
                            arquivos_selecionados=arqs_para_zip,
                            ata_pdf_bytes=conf_salva.get("ata_pdf_bytes"),
                            ata_pdf_nome=conf_salva.get("ata_pdf_nome") or "01_Ata_PNCP.pdf",
                        )
                        pacote_pronto = pac_db
                        pacotes_ui[chave_sel] = pac_db

                if isinstance(pacote_pronto, dict) and pacote_pronto.get("prompt"):
                    partes_resumo: list[str] = []
                    if pacote_pronto.get("tem_camada_1"):
                        partes_resumo.append("Ata PNCP (Camada 1)")
                    if pacote_pronto.get("tem_camada_2"):
                        partes_resumo.append(
                            f"{pacote_pronto.get('qtd_arquivos_proposta', 0)} arquivo(s) da proposta (Camada 2)"
                        )
                    fontes_txt = " + ".join(partes_resumo) if partes_resumo else "somente dados resumidos"
                    gerado_em_txt = (
                        f" · salvo em {pacote_pronto['gerado_em']}"
                        if pacote_pronto.get("gerado_em")
                        else ""
                    )
                    st.success(
                        f"Pacote pronto ({fontes_txt} · {int(pacote_pronto.get('total_caracteres') or len(pacote_pronto['prompt'])):,} caracteres{gerado_em_txt}). "
                        "Use o ícone de copiar no canto superior direito do bloco abaixo e cole no **Gemini**, "
                        "**ChatGPT** ou **NotebookLM**.",
                        icon=":material/check_circle:",
                    )
                    for av_p in pacote_pronto.get("avisos") or []:
                        st.info(av_p, icon=":material/info:")

                    nome_zip_dl = (
                        f"equivalencia_ata_{re.sub(r'[^0-9A-Za-z]', '_', str(item_det.get('ata') or 'item'))}"
                        f"_item_{item_det_curto}.zip"
                    )
                    st.download_button(
                        "Baixar pacote limpo (.zip) para NotebookLM / IA",
                        data=pacote_pronto["zip_bytes"],
                        file_name=nome_zip_dl,
                        mime="application/zip",
                        icon=":material/folder_zip:",
                        key=f"btn_dl_zip_pacote_{cid_ativo}_{chave_segura}",
                    )
                    st.code(
                        pacote_pronto["prompt"],
                        language="markdown",
                        wrap_lines=True,
                        height=300,
                    )

                st.divider()

                # 5 · Registrar conclusão técnica na cesta
                st.markdown("**5 · Registrar resultado técnico na cesta**")
                status_tec_salvo = str(item_det.get("verificacao_tecnica_status") or "Não verificada")
                if status_tec_salvo not in STATUS_VERIFICACAO_TECNICA:
                    status_tec_salvo = "Não verificada"
                status_tec_sel = st.segmented_control(
                    "Situação técnica do item",
                    options=STATUS_VERIFICACAO_TECNICA,
                    default=status_tec_salvo,
                    selection_mode="single",
                    disabled=arquivada,
                    wrap=True,
                    key=f"seg_tec_{cid_ativo}_{chave_segura}",
                )
                if status_tec_sel == "Não atende":
                    st.caption(
                        ":material/info: Este item e o parecer `.docx` continuam salvos na cesta, "
                        "mas ele sai automaticamente de **4 · Contatar** e do valor ativo em **5 · Acompanhar**."
                    )
                parecer_key = f"par_tec_{cid_ativo}_{chave_segura}"
                if parecer_key not in st.session_state:
                    st.session_state[parecer_key] = str(item_det.get("verificacao_tecnica_parecer") or "")
                parecer_atual = st.text_area(
                    "Parecer técnico / resposta da IA (opcional)",
                    key=parecer_key,
                    height=100,
                    disabled=arquivada,
                    placeholder="Cole aqui o resumo da análise ou anote pontos para diligência ao fornecedor.",
                )

                meta_ia_salva = (
                    (pacote_pronto or {}).get("analise_ia_meta")
                    if isinstance(pacote_pronto, dict)
                    else None
                )
                if isinstance(meta_ia_salva, dict) and meta_ia_salva.get("modelo_usado"):
                    partes_meta = [f"IA: **{meta_ia_salva['modelo_usado']}**"]
                    if meta_ia_salva.get("executada_em"):
                        partes_meta.append(f"em {meta_ia_salva['executada_em']}")
                    if meta_ia_salva.get("tempo_segundos") is not None:
                        try:
                            tempo_fmt = f"{float(meta_ia_salva['tempo_segundos']):.1f}s".replace(".", ",")
                            partes_meta.append(f"duração: {tempo_fmt}")
                        except (TypeError, ValueError):
                            pass
                    arqs_bin = meta_ia_salva.get("arquivos_enviados_binario") or []
                    if arqs_bin:
                        partes_meta.append(f"{len(arqs_bin)} arquivo(s) lido(s) visualmente")
                    if meta_ia_salva.get("tokens_entrada") is not None:
                        partes_meta.append(f"{meta_ia_salva['tokens_entrada']:,} tokens entrada")
                    if meta_ia_salva.get("tokens_saida") is not None:
                        partes_meta.append(f"{meta_ia_salva['tokens_saida']:,} tokens saída")
                    st.caption(" · ".join(partes_meta))
                    for av_ia in meta_ia_salva.get("avisos") or []:
                        st.info(av_ia, icon=":material/info:")

                if item_det.get("verificacao_tecnica_atualizada_em"):
                    st.caption(f"Última atualização técnica: {item_det['verificacao_tecnica_atualizada_em']}")

                if parecer_atual.strip():
                    with st.expander(
                        "Visualizar parecer formatado",
                        icon=":material/visibility:",
                        key=f"exp_ver_parecer_{cid_ativo}_{chave_segura}",
                    ):
                        with st.container(height=340, border=True):
                            st.markdown(parecer_atual)

                with st.container(horizontal=True):
                    clicou_salvar_tec = st.button(
                        "Salvar conferência técnica",
                        icon=":material/check:",
                        disabled=arquivada,
                        key=f"btn_salvar_tec_{cid_ativo}_{chave_segura}",
                    )
                    if parecer_atual.strip():
                        base_nome_par = (
                            f"parecer_ata_{re.sub(r'[^0-9A-Za-z]', '_', str(item_det.get('ata') or 'item'))}"
                            f"_item_{item_det_curto}"
                        )
                        metadados_docx = {
                            "ata": item_det.get("ata"),
                            "item": item_det.get("item"),
                            "catmat": item_det.get("catmat"),
                            "pdm_rotulo": item_det.get("pdm_rotulo"),
                            "descricao": item_det.get("descricao"),
                            "fornecedor_nome": item_det.get("fornecedor_nome"),
                            "fornecedor_cnpj": item_det.get("fornecedor_cnpj"),
                            "orgao_gerenciador": item_det.get("orgao_gerenciador"),
                            "uasg": item_det.get("uasg"),
                            "uf": item_det.get("uf"),
                            "valor_unitario": item_det.get("valor_unitario"),
                            "verificacao_tecnica_status": status_tec_sel or status_tec_salvo,
                            "especificacao_uasg": esp_atual,
                            "analise_ia_meta": meta_ia_salva if isinstance(meta_ia_salva, dict) else None,
                            "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
                        }
                        st.download_button(
                            "Baixar parecer (.docx)",
                            data=_gerar_docx_parecer_cache(
                                parecer_atual,
                                json.dumps(metadados_docx, ensure_ascii=False, sort_keys=True, default=str),
                            ),
                            file_name=f"{base_nome_par}.docx",
                            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            icon=":material/description:",
                            key=f"btn_dl_parecer_docx_{cid_ativo}_{chave_segura}",
                        )
                        st.download_button(
                            "Baixar parecer (.md)",
                            data=parecer_atual.encode("utf-8"),
                            file_name=f"{base_nome_par}.md",
                            mime="text/markdown",
                            icon=":material/download:",
                            key=f"btn_dl_parecer_{cid_ativo}_{chave_segura}",
                        )

                if clicou_salvar_tec:
                    repo_cestas.atualizar_verificacao_tecnica(
                        cid_ativo,
                        chave_sel,
                        especificacao_uasg=esp_atual,
                        status=status_tec_sel or status_tec_salvo,
                        parecer=parecer_atual,
                    )
                    info_ata_atual = ata_pdf_ui.get(chave_sel)
                    pac_atual = pacotes_ui.get(chave_sel)
                    salvar_kwargs: dict[str, Any] = {
                        "novos_anexos": novos_arquivos_selecionados,
                    }
                    if isinstance(info_ata_atual, dict):
                        if info_ata_atual.get("trecho_ata") is not None:
                            salvar_kwargs["ata_trecho"] = info_ata_atual.get("trecho_ata")
                        if info_ata_atual.get("pdf_bytes"):
                            salvar_kwargs["ata_pdf_bytes"] = info_ata_atual.get("pdf_bytes")
                            salvar_kwargs["ata_pdf_nome"] = info_ata_atual.get("pdf_nome") or ""
                    if isinstance(pac_atual, dict) and pac_atual.get("prompt"):
                        salvar_kwargs["pacote"] = pac_atual

                    repo_cestas.salvar_conferencia_item(cid_ativo, chave_sel, **salvar_kwargs)
                    if novos_arquivos_selecionados:
                        st.session_state[up_ver_key] = up_ver + 1
                        prop_ui.pop(chave_sel, None)

                    st.session_state["msg_conferir"] = (
                        f"Conferência técnica salva como **{status_tec_sel or status_tec_salvo}** "
                        "(incluindo anexos e pacote de comparação)."
                    )
                    st.rerun()

    _renderizar_barra_navegacao_rodape(
        etapa_voltar="cesta",
        label_voltar="Voltar para Triagem",
        etapa_avancar="contatar",
        label_avancar=f"Continuar para Contatar ({resumo['itens_aptos']})",
        key_prefix="nav_conferir",
    )


# ------------------------------------------------------------------
# Tela 4 — Contatar (Contatos -> Rascunhos de e-mail para itens aptos)
# ------------------------------------------------------------------
def _renderizar_tela_contatos_emails(
    *,
    repo_cestas: RepositorioCestas,
    cesta_ativa: dict[str, Any],
    itens_cesta_raw: list[dict[str, Any]],
    consultor: ConsultorContatos,
    seu_orgao: str,
    sua_uasg: str,
    sua_uf: str,
) -> None:
    arquivada = bool(cesta_ativa["arquivada"])
    cid_ativo = int(cesta_ativa["id"])
    _renderizar_cabecalho_etapa(
        "ETAPA 4 DE 5",
        "Contatar fornecedores e gerenciadores",
        "Obtenha contatos (Receita Federal) e gere os pedidos de aceite para os itens aptos.",
        key_suffix="contatar",
    )

    if not itens_cesta_raw:
        st.info(
            "Sua cesta está vazia. Adicione atas em **Pesquisar** antes de consultar contatos "
            "ou gerar rascunhos de e-mail.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="cesta",
            label_voltar="Voltar para Triagem",
            key_prefix="nav_contatar_vazia",
        )
        return

    itens_aptos, itens_reprovados = separar_itens_aptos_e_reprovados(itens_cesta_raw)
    if itens_reprovados:
        st.info(
            f"**{len(itens_reprovados)}** item(ns) marcado(s) como **Não atende** foram excluídos "
            "automaticamente desta etapa (não gastam cota de CNPJ nem geram e-mail). "
            "Os pareceres continuam salvos em **3 · Conferir**.",
            icon=":material/info:",
        )

    if not itens_aptos:
        st.info(
            "Não há itens aptos para contatar nesta cesta. Revise as decisões em **3 · Conferir** "
            "ou adicione novas atas em **1 · Pesquisar**.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="conferir",
            label_voltar="Voltar para Conferir",
            etapa_avancar="acompanhar",
            label_avancar="Ir para Acompanhar",
            key_prefix="nav_contatar",
        )
        return

    qtd_atende = sum(
        1
        for it in itens_aptos
        if str(it.get("verificacao_tecnica_status") or "Não verificada") == "Atende"
    )
    qtd_atende_ressalvas = sum(
        1
        for it in itens_aptos
        if str(it.get("verificacao_tecnica_status") or "Não verificada")
        in ("Atende", "Ressalvas")
    )
    rotulos_filtro_tec = {
        "todos_aptos": f"Todos os aptos ({len(itens_aptos)})",
        "atende_ressalvas": f"Atende / Ressalvas ({qtd_atende_ressalvas})",
        "somente_atende": f"Somente Atende ({qtd_atende})",
    }
    filtro_tec_contatar = st.segmented_control(
        "Filtrar por conferência técnica",
        options=list(rotulos_filtro_tec.keys()),
        default="todos_aptos",
        format_func=lambda k: rotulos_filtro_tec[k],
        required=True,
        key=f"filtro_tec_contatar_{cid_ativo}",
    )

    if filtro_tec_contatar == "somente_atende":
        itens_contatar = [
            it
            for it in itens_aptos
            if str(it.get("verificacao_tecnica_status") or "Não verificada") == "Atende"
        ]
    elif filtro_tec_contatar == "atende_ressalvas":
        itens_contatar = [
            it
            for it in itens_aptos
            if str(it.get("verificacao_tecnica_status") or "Não verificada")
            in ("Atende", "Ressalvas")
        ]
    else:
        itens_contatar = itens_aptos

    if not itens_contatar:
        st.info(
            "Nenhum item atende ao filtro selecionado acima. Troque o filtro ou conclua a "
            "conferência técnica em **3 · Conferir**.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="conferir",
            label_voltar="Voltar para Conferir",
            etapa_avancar="acompanhar",
            label_avancar="Continuar para Acompanhar",
            key_prefix="nav_contatar",
        )
        return

    qtd_sem_conf = sum(
        1
        for it in itens_contatar
        if str(it.get("verificacao_tecnica_status") or "Não verificada")
        in ("Não verificada", "Conferir")
    )
    qtd_excesso_lim = sum(
        1
        for it in itens_contatar
        if (
            it.get("limite_50_pct") is not None
            and float(it.get("quantidade_desejada") or 1.0) > float(it["limite_50_pct"]) + 1e-6
        )
        or (
            it.get("saldo_api") is not None
            and float(it.get("quantidade_desejada") or 1.0) > float(it["saldo_api"]) + 1e-6
        )
    )
    if qtd_sem_conf > 0 or qtd_excesso_lim > 0:
        avisos_topo: list[str] = []
        if qtd_sem_conf > 0:
            avisos_topo.append(
                f"**{qtd_sem_conf}** item(ns) ainda sem conferência técnica finalizada (etapa **3 · Conferir**)"
            )
        if qtd_excesso_lim > 0:
            avisos_topo.append(
                f"**{qtd_excesso_lim}** item(ns) com quantidade acima de 50% ou do saldo API (etapa **2 · Triagem**)"
            )
        st.warning("Atenção antes de enviar: " + " · ".join(avisos_topo) + ".", icon=":material/warning:")

    contatos_fornecedores = _carregar_contatos_em_cache(itens_contatar, consultor)
    quantidades_atuais = {
        _chave_item_ui(it): max(1.0, float(it.get("quantidade_desejada") or 1.0))
        for it in itens_contatar
    }

    tab_cont, tab_rasc = st.tabs(
        ["1 · Contatos", "2 · Rascunhos de e-mail"],
        key=f"tabs_contatar_{cid_ativo}",
        on_change="rerun",
    )

    # Aba 1 — Contatos
    with tab_cont:
        cnpjs_unicos: list[str] = []
        vistos_c: set[str] = set()
        contagem_por_cnpj: dict[str, int] = {}
        nome_por_cnpj: dict[str, str] = {}
        status_tec_por_cnpj: dict[str, list[str]] = {}
        for item in itens_contatar:
            c = normalizar_cnpj(item.get("fornecedor_cnpj"))
            if len(c) == 14:
                contagem_por_cnpj[c] = contagem_por_cnpj.get(c, 0) + 1
                nome_por_cnpj.setdefault(c, str(item.get("fornecedor_nome") or "conferir"))
                st_tec_i = str(item.get("verificacao_tecnica_status") or "Não verificada")
                lista_st = status_tec_por_cnpj.setdefault(c, [])
                if st_tec_i not in lista_st:
                    lista_st.append(st_tec_i)
                if c not in vistos_c:
                    vistos_c.add(c)
                    cnpjs_unicos.append(c)

        ja_em_cache = sum(1 for c in cnpjs_unicos if c in contatos_fornecedores)
        precisam_consulta = len(cnpjs_unicos) - ja_em_cache
        slots_livres, espera_seg = consultor.slots_disponiveis_agora()

        with st.container(border=True):
            c_faixa, c_btn_cont = st.columns([3.2, 1.5], vertical_alignment="center")
            with c_faixa:
                _renderizar_faixa_cota_contatos(
                    total_forn=len(cnpjs_unicos),
                    em_cache=ja_em_cache,
                    pendentes=precisam_consulta,
                    slots_livres=slots_livres,
                    limite=LIMITE_CNPJ_WS,
                )
            with c_btn_cont:
                if st.button(
                    "Buscar contatos dos fornecedores",
                    type="primary",
                    icon=":material/search:",
                    disabled=len(cnpjs_unicos) == 0,
                    width="stretch",
                    key="btn_contatos_cesta",
                ):
                    with st.spinner("Consultando dados públicos de CNPJ na Receita Federal..."):
                        res = consultor.consultar_lote(cnpjs_unicos, usar_cache=True)
                    contatos_fornecedores.update(res["contatos"])
                    st.session_state["contatos_fornecedores"] = contatos_fornecedores
                    st.session_state["ultimo_resumo_contatos"] = res

        if slots_livres == 0 and precisam_consulta > 0:
            st.caption(
                f"Aguarde cerca de **{espera_seg} segundo(s)** para liberar novas consultas gratuitas."
            )

        ultimo = st.session_state.get("ultimo_resumo_contatos")
        if isinstance(ultimo, dict):
            st.caption(
                f"Última execução: **{ultimo['do_cache']}** do cache local · "
                f"**{ultimo['consultados_agora']}** consultado(s) agora."
            )
            if ultimo.get("adiados_por_limite"):
                st.warning(
                    f"Limite gratuito atingido ({LIMITE_CNPJ_WS}/min). "
                    f"**{len(ultimo['adiados_por_limite'])}** CNPJ(s) ficaram para a próxima rodada — "
                    f"aguarde cerca de **{ultimo['segundos_para_liberar']} segundo(s)** e clique novamente.",
                    icon=":material/warning:",
                )
            for err in ultimo.get("erros") or []:
                st.warning(err, icon=":material/warning:")

        linhas_contatos: list[dict[str, Any]] = []
        for cnpj in cnpjs_unicos:
            c_info = contatos_fornecedores.get(cnpj)
            linhas_contatos.append(
                {
                    "Fornecedor": nome_por_cnpj[cnpj],
                    "CNPJ": cnpj,
                    "Conferência": ", ".join(status_tec_por_cnpj.get(cnpj) or ["Não verificada"]),
                    "E-mail": str(c_info.get("email") if c_info else "não consultado"),
                    "Telefone": str(c_info.get("telefone") if c_info else "—"),
                    "Cidade/UF": str(c_info.get("cidade_uf") if c_info else "—"),
                    "Itens": contagem_por_cnpj[cnpj],
                    "Origem": str(c_info.get("fonte") if c_info else "pendente"),
                }
            )
        if linhas_contatos:
            st.dataframe(
                pd.DataFrame(linhas_contatos),
                hide_index=True,
                alt="Contatos públicos dos fornecedores únicos da cesta obtidos na Receita Federal",
            )
        else:
            st.caption("Nenhum fornecedor com CNPJ válido encontrado nesta cesta.")

    # Aba 2 — Rascunhos de e-mail
    with tab_rasc:
        modelos = carregar_modelos()
        qtd_a_cons = sum(
            1
            for it in itens_contatar
            if str(it.get("status_acompanhamento") or "A consultar") == "A consultar"
        )
        ec1, ec2, ec3 = st.columns([2.2, 1.5, 1], vertical_alignment="bottom")
        with ec1:
            op_forn = "Fornecedor · aceite e proposta"
            op_ger = "Órgão gerenciador · anuência"
            dest_opcao = st.segmented_control(
                "Destinatário",
                options=[op_forn, op_ger],
                default=op_forn,
                required=True,
                key="radio_dest_email",
            )
        chave_base = "fornecedor" if dest_opcao == op_forn else "gerenciador"

        with ec2:
            agrupar_emails = st.toggle(
                "Agrupar itens do mesmo fornecedor",
                value=True,
                key="chk_agrupar_emails",
            )
        with ec3:
            st.button(
                "Editar modelo",
                icon=":material/edit:",
                type="tertiary",
                width="stretch",
                key="btn_abrir_modelo_email",
                on_click=_dialog_modelo_email,
                args=(chave_base,),
            )

        so_pendentes_email = st.toggle(
            f"Apenas 'A consultar' ({qtd_a_cons})",
            value=False,
            key=f"chk_so_pendentes_email_{cid_ativo}",
        )

        with st.container(key="contatar_msg_slot"):
            if st.session_state.get("msg_email_status"):
                msg_em = st.session_state.pop("msg_email_status")
                st.success(msg_em, icon=":material/check_circle:")
                st.toast(msg_em, icon=":material/check_circle:")

        itens_rasc = (
            [
                it
                for it in itens_contatar
                if str(it.get("status_acompanhamento") or "A consultar") == "A consultar"
            ]
            if so_pendentes_email
            else itens_contatar
        )
        grupos = agrupar_itens_para_email(itens_rasc, tipo=chave_base, agrupar=agrupar_emails)
        if so_pendentes_email and not itens_rasc:
            st.info(
                "Todos os itens exibidos já foram marcados como consultados.",
                icon=":material/check_circle:",
            )
        else:
            st.caption(
                f"**{len(grupos)}** rascunho(s) de e-mail para **{len(itens_rasc)}** item(ns)."
            )

        for idx_g, grupo in enumerate(grupos):
            itens_g = grupo["itens"]
            eh_multi = len(itens_g) > 1
            chave_tpl = f"{chave_base}_multiplo" if eh_multi else chave_base
            assunto_tpl = modelos[chave_tpl]["assunto"]
            corpo_tpl = modelos[chave_tpl]["corpo"]

            primeiro = itens_g[0]
            cnpj_p = normalizar_cnpj(primeiro.get("fornecedor_cnpj"))
            contato = contatos_fornecedores.get(cnpj_p) if len(cnpj_p) == 14 else None

            assunto_pronto, corpo_pronto, total_geral = renderizar_rascunho_grupo(
                assunto_tpl,
                corpo_tpl,
                itens_g,
                quantidades=quantidades_atuais,
                contato_fornecedor=contato,
                seu_orgao=seu_orgao,
                sua_uasg=sua_uasg,
                sua_uf=sua_uf,
                incluir_fornecedor_tabela=(chave_base == "gerenciador"),
            )
            email_dest = (contato or {}).get("email") if chave_base == "fornecedor" else ""
            email_dest_exib = (
                email_dest
                if email_dest and email_dest != "conferir"
                else "conferir (informar manualmente)"
            )
            mailto_url, corpo_omitido = montar_mailto_seguro(
                email_dest, assunto_pronto, corpo_pronto
            )
            total_str = _fmt_moeda(total_geral) if total_geral is not None else "conferir"
            status_atuais = [
                str(it.get("status_acompanhamento") or "A consultar") for it in itens_g
            ]
            status_resumo = ", ".join(dict.fromkeys(status_atuais))

            if eh_multi:
                if chave_base == "fornecedor":
                    titulo_exp = (
                        f"{primeiro.get('fornecedor_nome') or 'conferir'} — "
                        f"{len(itens_g)} itens consolidados · {total_str} ({status_resumo})"
                    )
                else:
                    titulo_exp = (
                        f"{primeiro.get('orgao_gerenciador') or 'conferir'} · Ata {primeiro.get('ata')} — "
                        f"{len(itens_g)} itens consolidados · {total_str} ({status_resumo})"
                    )
            else:
                titulo_exp = f"{_rotulo_item_ui(primeiro)} ({status_resumo})"

            with st.expander(titulo_exp, expanded=(idx_g == 0)):
                st.markdown(f"**Para:** `{email_dest_exib}`")
                if eh_multi:
                    linhas_vis = []
                    for it in itens_g:
                        qtd_i = quantidades_atuais.get(_chave_item_ui(it), 1.0)
                        vu = it.get("valor_unitario")
                        linhas_vis.append(
                            {
                                "Ata": str(it.get("ata") or ""),
                                "Item": str(it.get("item") or ""),
                                "CATMAT": str(it.get("catmat") or ""),
                                "Descrição": str(it.get("descricao") or "")[:70],
                                "Qtd.": int(round(qtd_i)),
                                "Valor unit. (R$)": float(vu) if vu is not None else float("nan"),
                                "Subtotal (R$)": float(vu) * qtd_i if vu is not None else float("nan"),
                            }
                        )
                    st.dataframe(
                        pd.DataFrame(linhas_vis),
                        hide_index=True,
                        column_config={
                            "Valor unit. (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                            "Subtotal (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                        },
                        alt="Resumo dos itens consolidados incluídos neste rascunho de e-mail",
                    )

                st.caption("Assunto")
                st.code(assunto_pronto, language=None)
                st.caption("Corpo do e-mail (use o ícone no canto para copiar)")
                st.code(corpo_pronto, language=None)

                bc1, bc2 = st.columns([1, 1])
                with bc1:
                    st.link_button(
                        "Abrir no meu e-mail",
                        mailto_url,
                        icon=":material/mail:",
                        width="stretch",
                    )
                with bc2:
                    chaves_g = [_chave_item_ui(it) for it in itens_g]
                    label_btn = (
                        f"Marcar {len(itens_g)} item(ns) como Consultado"
                        if eh_multi
                        else "Marcar como Consultado"
                    )
                    if st.button(
                        label_btn,
                        icon=":material/check:",
                        disabled=arquivada,
                        width="stretch",
                        key=f"btn_cons_{chave_base}_{grupo['chave']}",
                    ):
                        repo_cestas.marcar_status_em_lote(
                            int(cesta_ativa["id"]), chaves_g, "Consultado"
                        )
                        st.session_state["msg_email_status"] = (
                            f"{len(itens_g)} item(ns) marcado(s) como **Consultado**."
                        )
                        st.rerun()

                if corpo_omitido:
                    st.caption(
                        "Este e-mail consolidado ficou longo para o limite de abertura automática "
                        "do Windows: o link acima preenche **Para + Assunto**; copie o corpo acima e cole."
                    )

    _renderizar_barra_navegacao_rodape(
        etapa_voltar="conferir",
        label_voltar="Voltar para Conferir",
        etapa_avancar="acompanhar",
        label_avancar="Continuar para Acompanhar",
        key_prefix="nav_contatar",
    )


# ------------------------------------------------------------------
# Tela 5 — Acompanhar
# ------------------------------------------------------------------
def _renderizar_tela_acompanhar(
    *,
    repo_cestas: RepositorioCestas,
    cesta_ativa: dict[str, Any],
    itens_cesta_raw: list[dict[str, Any]],
    consultor: ConsultorContatos,
    seu_orgao: str,
    sua_uasg: str,
    sua_uf: str,
) -> None:
    arquivada = bool(cesta_ativa["arquivada"])
    contatos_fornecedores = _carregar_contatos_em_cache(itens_cesta_raw, consultor)

    ch1, ch2 = st.columns([3, 1], vertical_alignment="bottom")
    with ch1:
        _renderizar_cabecalho_etapa(
            "ETAPA 5 DE 5",
            "Acompanhar",
            "Registre o desfecho de cada item apto. Tudo é salvo automaticamente neste computador.",
            key_suffix="acomp",
        )
    with ch2:
        if itens_cesta_raw:
            excel_bytes = gerar_excel_cesta(
                cesta_ativa["nome"],
                itens_cesta_raw,
                contatos_fornecedores=contatos_fornecedores,
                uf_carona=sua_uf or None,
                uasg_carona=sua_uasg or None,
            )
            st.download_button(
                label="Excel",
                icon=":material/download:",
                data=excel_bytes,
                file_name=f"acompanhamento_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )

    if not itens_cesta_raw:
        st.info(
            "Sua cesta está vazia. Adicione atas em **Pesquisar** para começar o acompanhamento.",
            icon=":material/info:",
        )
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="pesquisar",
            label_voltar="Ir para Pesquisar",
            key_prefix="nav_acomp_vazia",
        )
        return

    # Rascunhos de e-mail de cancelamento quando a cesta foi cancelada
    if cesta_ativa["situacao"] == "cancelada":
        expandir_cancel = (
            st.session_state.get("mostrar_emails_cancelamento_cesta_id") == int(cesta_ativa["id"])
        )
        if expandir_cancel:
            st.session_state.pop("mostrar_emails_cancelamento_cesta_id", None)
        _renderizar_bloco_emails_cancelamento(
            cesta_ativa,
            itens_cesta_raw,
            contatos_fornecedores,
            seu_orgao=seu_orgao,
            sua_uasg=sua_uasg,
            sua_uf=sua_uf,
            expandido=expandir_cancel,
        )

    itens_aptos, itens_reprovados = separar_itens_aptos_e_reprovados(itens_cesta_raw)

    # Funil de status e valores financeiros (somente itens aptos)
    contagem: dict[str, int] = {s: 0 for s in STATUS_ACOMPANHAMENTO}
    total_cesta = 0.0
    total_aceito = 0.0
    total_empenhado = 0.0
    for item in itens_aptos:
        st_item = str(item.get("status_acompanhamento") or "A consultar")
        if st_item not in contagem:
            st_item = "A consultar"
        contagem[st_item] += 1
        qtd = float(item.get("quantidade_desejada") or 1.0)
        vu = item.get("valor_unitario")
        if vu is not None:
            sub = float(vu) * qtd
            total_cesta += sub
            if st_item == "Aceitou":
                total_aceito += sub
            elif st_item == "Empenhado":
                total_empenhado += sub

    _renderizar_funil_acompanhar(
        contagem=contagem,
        total_cesta=total_cesta,
        total_aceito=total_aceito,
        total_empenhado=total_empenhado,
    )

    # Pontos de atenção (somente itens aptos)
    alertas_atencao: list[str] = []
    for item in itens_aptos:
        st_item = str(item.get("status_acompanhamento") or "A consultar")
        if st_item not in ("Consultado", "Aceitou", "Empenhado"):
            continue
        dias = item.get("dias_para_vencer")
        id_item = f"Ata {item.get('ata')} · item {item.get('item')} ({st_item})"
        if dias is not None and dias < 0:
            alertas_atencao.append(f"**{id_item}** está **VENCIDA** — confira antes de empenhar.")
        elif dias is not None and 0 <= dias < 15:
            alertas_atencao.append(f"**{id_item}** vence em **{dias} dia(s)**.")
        lim_50 = item.get("limite_50_pct")
        qtd = float(item.get("quantidade_desejada") or 1.0)
        if lim_50 is not None and qtd > float(lim_50) + 1e-6:
            alertas_atencao.append(
                f"**{id_item}**: quantidade ({formatar_numero_br(qtd)}) acima do limite de 50% "
                f"({formatar_numero_br(float(lim_50))})."
            )

    if alertas_atencao:
        st.warning(
            "**Pontos de atenção:**\n" + "\n".join(f"- {a}" for a in alertas_atencao),
            icon=":material/warning:",
        )

    # Tabela editável com filtro por pills (somente itens aptos)
    with st.container(border=True):
        status_filtro_sel = st.pills(
            "Filtrar por status",
            options=STATUS_ACOMPANHAMENTO,
            default=STATUS_ACOMPANHAMENTO,
            selection_mode="multi",
            key=f"filtro_status_acomp_{cesta_ativa['id']}",
        )
        status_filtro = list(status_filtro_sel or [])

        itens_exib = [
            it
            for it in itens_aptos
            if str(it.get("status_acompanhamento") or "A consultar") in status_filtro
        ]

        if not itens_aptos:
            st.info(
                "Todos os itens desta cesta foram reprovados na conferência técnica (**Não atende**). "
                "Os registros e pareceres permanecem disponíveis logo abaixo e em **3 · Conferir**.",
                icon=":material/info:",
            )
        elif not itens_exib:
            st.info(
                "Nenhum item corresponde aos status selecionados.",
                icon=":material/info:",
            )
        else:
            if arquivada:
                st.caption("Cesta arquivada: visualização em modo somente consulta.")
            else:
                st.caption(
                    "Edite diretamente **Status**, **Qtd. desejada** e **Observações** — salvo automaticamente."
                )

            linhas_acomp: list[dict[str, Any]] = []
            mapa_chaves: list[str] = []
            originais: dict[str, tuple[str, float, str]] = {}

            for item in itens_exib:
                chave = _chave_item_ui(item)
                mapa_chaves.append(chave)
                st_atual = str(item.get("status_acompanhamento") or "A consultar")
                qtd_atual = max(1, int(round(float(item.get("quantidade_desejada") or 1.0))))
                obs_atual = str(item.get("observacoes_acompanhamento") or "")
                originais[chave] = (st_atual, float(qtd_atual), obs_atual)

                vu = item.get("valor_unitario")
                dt_fim = item.get("data_vigencia_final")
                linhas_acomp.append(
                    {
                        "Status": st_atual,
                        "Conferência": str(item.get("verificacao_tecnica_status") or "Não verificada"),
                        "Ata": str(item.get("ata") or ""),
                        "Item": str(item.get("item") or ""),
                        "Descrição": str(item.get("descricao") or "")[:60],
                        "Fornecedor": str(item.get("fornecedor_nome") or "conferir")[:30],
                        "Órgão gerenciador": str(item.get("orgao_gerenciador") or "conferir")[:28],
                        "Qtd. desejada": qtd_atual,
                        "Valor unit. (R$)": float(vu) if vu is not None else float("nan"),
                        "Total estimado (R$)": float(vu) * qtd_atual if vu is not None else float("nan"),
                        "Fim vigência": dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir",
                        "Atualizado em": str(item.get("data_status_atualizado") or "—"),
                        "Observações": obs_atual,
                    }
                )

            chave_editor = f"editor_acomp_{cesta_ativa['id']}_{'_'.join(sorted(status_filtro))}"
            df_edit = st.data_editor(
                pd.DataFrame(linhas_acomp),
                hide_index=True,
                disabled=(
                    True
                    if arquivada
                    else [
                        "Conferência",
                        "Ata",
                        "Item",
                        "Descrição",
                        "Fornecedor",
                        "Órgão gerenciador",
                        "Valor unit. (R$)",
                        "Total estimado (R$)",
                        "Fim vigência",
                        "Atualizado em",
                    ]
                ),
                column_config={
                    "Status": st.column_config.SelectboxColumn(
                        "Status",
                        options=STATUS_ACOMPANHAMENTO,
                        required=True,
                    ),
                    "Qtd. desejada": st.column_config.NumberColumn(min_value=1, step=1, format="%d"),
                    "Valor unit. (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Total estimado (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Observações": st.column_config.TextColumn(width="large"),
                },
                key=chave_editor,
                alt="Tabela de acompanhamento de status, quantidades e observações dos itens aptos da cesta",
            )

            if not arquivada:
                atualizacoes: dict[str, dict[str, Any]] = {}
                for idx, chave in enumerate(mapa_chaves):
                    row = df_edit.iloc[idx]
                    novo_st = str(row["Status"] or "A consultar")
                    try:
                        nova_qtd = max(1.0, float(row["Qtd. desejada"]))
                    except (TypeError, ValueError):
                        nova_qtd = 1.0
                    nova_obs = "" if pd.isna(row["Observações"]) else str(row["Observações"])
                    if (novo_st, nova_qtd, nova_obs) != originais[chave]:
                        atualizacoes[chave] = {
                            "status_acompanhamento": novo_st,
                            "quantidade_desejada": nova_qtd,
                            "observacoes_acompanhamento": nova_obs,
                        }

                if atualizacoes:
                    repo_cestas.atualizar_acompanhamento(int(cesta_ativa["id"]), atualizacoes)
                    st.rerun()

    if itens_reprovados:
        with st.expander(
            f"Itens reprovados na conferência técnica — fora do funil ({len(itens_reprovados)})",
            expanded=False,
            icon=":material/block:",
        ):
            st.caption(
                "Estes itens foram marcados como **Não atende** e não somam no valor estimado nem "
                "entram nos e-mails. O parecer completo em `.docx` continua salvo em **3 · Conferir**."
            )
            linhas_rep = []
            for it_r in itens_reprovados:
                vu_r = it_r.get("valor_unitario")
                par_r = " ".join(str(it_r.get("verificacao_tecnica_parecer") or "").split())
                if len(par_r) > 140:
                    par_r = par_r[:139].rstrip() + "…"
                linhas_rep.append(
                    {
                        "Ata": str(it_r.get("ata") or ""),
                        "Item": str(it_r.get("item") or ""),
                        "Descrição": str(it_r.get("descricao") or "")[:60],
                        "Fornecedor": str(it_r.get("fornecedor_nome") or "conferir")[:30],
                        "Valor unit. (R$)": float(vu_r) if vu_r is not None else float("nan"),
                        "Conferência": str(it_r.get("verificacao_tecnica_status") or "Não atende"),
                        "Atualizado em": str(it_r.get("verificacao_tecnica_atualizada_em") or "—"),
                        "Parecer (resumo)": par_r or "—",
                    }
                )
            st.dataframe(
                pd.DataFrame(linhas_rep),
                hide_index=True,
                column_config={
                    "Valor unit. (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Parecer (resumo)": st.column_config.TextColumn(width="large"),
                },
                alt="Itens reprovados na conferência técnica preservados para justificativa processual",
            )

    # Histórico de fornecedores (todas as cestas)
    historico = repo_cestas.resumo_historico_fornecedores()
    with st.expander(
        f"Histórico de fornecedores (todas as cestas · {len(historico)} fornecedor(es))",
        icon=":material/bar_chart:",
    ):
        if not historico:
            st.caption(
                "Quando você marcar itens como Consultado, Aceitou, Recusou ou Empenhado, "
                "o histórico aparece aqui."
            )
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Fornecedor": h["fornecedor_nome"],
                            "CNPJ": h["cnpj"],
                            "Empenhado": h["empenhado"],
                            "Aceitou": h["aceitou"],
                            "Recusou": h["recusou"],
                            "Consultado": h["consultado"],
                        }
                        for h in historico
                    ]
                ),
                hide_index=True,
                alt="Histórico consolidado de respostas por fornecedor em todas as cestas",
            )

    if not arquivada:
        resumo_a = diagnosticar_etapa_cesta(itens_cesta_raw)
        modo_enc = "concluida" if resumo_a["concluida"] else "cancelada"
        _renderizar_barra_navegacao_rodape(
            etapa_voltar="contatar",
            label_voltar="Voltar para Contatar",
            etapa_avancar="pesquisar",
            label_avancar="Pesquisar mais itens",
            acao_extra=(
                "Encerrar cesta",
                ":material/archive:",
                _dialog_encerrar_cesta,
                (repo_cestas, cesta_ativa, itens_cesta_raw),
                {"modo_inicial": modo_enc},
            ),
            key_prefix="nav_acomp",
        )


# ------------------------------------------------------------------
# Entrada principal
# ------------------------------------------------------------------
def main() -> None:
    st.set_page_config(
        page_title="Busca Atas — Registro de Preços",
        page_icon=":material/description:",
        layout="wide",
    )
    _inicializar_estado_sessao()
    _injetar_estilo_visual()

    cache = CacheSQLite()
    catalogo_pdm = CatalogoPDM()
    consultor_contatos = ConsultorContatos(cache=cache)
    repo_cestas = RepositorioCestas()
    _carregar_contexto_orgao_salvo(repo_cestas, cache)

    cestas_resumo = repo_cestas.listar_cestas_com_resumo()
    mapa_cestas = {int(c["id"]): c for c in cestas_resumo}

    cesta_ativa_id = st.session_state.get("cesta_ativa_id")
    if cesta_ativa_id is not None and int(cesta_ativa_id) in mapa_cestas:
        cesta_ativa: dict[str, Any] | None = mapa_cestas[int(cesta_ativa_id)]
        itens_cesta_raw = repo_cestas.listar_itens(int(cesta_ativa["id"]))
        resumo_ativa = diagnosticar_etapa_cesta(itens_cesta_raw)
    else:
        st.session_state["cesta_ativa_id"] = None
        cesta_ativa = None
        itens_cesta_raw = []
        resumo_ativa = diagnosticar_etapa_cesta([])
    total_cesta = resumo_ativa["total_itens"]

    cestas_ativas = [c for c in cestas_resumo if not c["arquivada"]]
    cestas_arquivadas = [c for c in cestas_resumo if c["arquivada"]]

    etapa_atual = str(st.session_state.get("etapa_atual") or "pesquisar")
    if etapa_atual not in ("pesquisar", "cesta", "conferir", "contatar", "acompanhar") or (
        cesta_ativa is None and etapa_atual != "pesquisar"
    ):
        etapa_atual = "pesquisar"
        st.session_state["etapa_atual"] = etapa_atual

    # Dados do órgão carona
    orgao_info = st.session_state.get("orgao_carona_info")
    uf_carona = str(st.session_state.get("uf_carona_select") or "")
    uasg_carona = str(st.session_state.get("orgao_uasg_salva") or "")
    municipio_ibge_carona: int | str | None = None
    nome_municipio_carona: str | None = None
    seu_orgao_nome = ""
    if isinstance(orgao_info, dict):
        seu_orgao_nome = str(orgao_info.get("nomeUasg") or "")
        mun_o = str(orgao_info.get("nomeMunicipioIbge") or "").strip()
        uf_uasg = str(orgao_info.get("siglaUf") or "").strip().upper()
        if not uf_carona or uf_carona == uf_uasg:
            municipio_ibge_carona = orgao_info.get("codigoMunicipioIbge")
            nome_municipio_carona = mun_o or None

    # Encadeamento opcional vindo de dentro do diálogo Gerenciar cestas
    pedido_encerrar = st.session_state.pop("_abrir_dialogo_encerrar", None)
    if isinstance(pedido_encerrar, dict) and pedido_encerrar.get("cesta_id") in mapa_cestas:
        cid_e = int(pedido_encerrar["cesta_id"])
        _dialog_encerrar_cesta(
            repo_cestas,
            mapa_cestas[cid_e],
            repo_cestas.listar_itens(cid_e),
            modo_inicial=str(pedido_encerrar.get("modo") or "cancelada"),
        )
    elif (
        not uf_carona
        and not st.session_state.get("orgao_onboarding_mostrado")
        and st.session_state.get("resultado_busca") is None
    ):
        st.session_state["orgao_onboarding_mostrado"] = True
        _dialog_orgao(cache, repo_cestas)

    # Barra lateral enxuta: Fluxo -> Minhas cestas -> Arquivadas -> Órgão -> Configurações
    with st.sidebar:
        st.html(
            '<div style="padding-bottom:10px;margin-bottom:6px;border-bottom:1px solid #E6E4DE;">'
            '<div style="font-size:16px;font-weight:600;color:#1B1F24;line-height:1.25;">Busca Atas</div>'
            '<div style="font-size:12px;color:#666B72;margin-top:2px;line-height:1.3;">Registro de preços · Lei 14.133</div>'
            "</div>"
        )

        st.html(
            '<div style="padding:2px 6px 4px 6px;font-size:11px;letter-spacing:0.08em;'
            'text-transform:uppercase;color:#9A9EA4;font-weight:600;">Fluxo</div>'
        )
        with st.container(key="sb_fluxo", gap=None):
            for codigo, rotulo, indice, icone in ETAPAS_FLUXO:
                eh_atual = etapa_atual == codigo
                desabilitado = cesta_ativa is None and codigo != "pesquisar"
                badge_val: int | None = None
                help_nav: str | None = (
                    "Selecione ou crie uma cesta primeiro." if desabilitado else None
                )
                if cesta_ativa is not None:
                    if codigo == "cesta":
                        badge_val = int(resumo_ativa["total_itens"])
                        if resumo_ativa["sem_saldo"] > 0:
                            help_nav = f"{resumo_ativa['sem_saldo']} item(ns) apto(s) sem saldo confirmado."
                    elif codigo == "conferir":
                        if resumo_ativa["pendentes_conferencia"] > 0:
                            badge_val = int(resumo_ativa["pendentes_conferencia"])
                        partes_h = [f"{resumo_ativa['pendentes_conferencia']} pendente(s)"]
                        if resumo_ativa["reprovados_tecnicos"] > 0:
                            partes_h.append(f"{resumo_ativa['reprovados_tecnicos']} não atende(m)")
                        help_nav = "Conferência técnica (opcional): " + " · ".join(partes_h)
                    elif codigo == "contatar":
                        if resumo_ativa["a_consultar"] > 0:
                            badge_val = int(resumo_ativa["a_consultar"])
                        help_nav = f"{resumo_ativa['a_consultar']} item(ns) apto(s) a consultar."
                    elif codigo == "acompanhar":
                        if resumo_ativa["consultados"] > 0:
                            badge_val = int(resumo_ativa["consultados"])
                        help_nav = f"{resumo_ativa['consultados']} aguardando retorno."

                if badge_val is not None:
                    badge_cor = "blue-badge" if eh_atual else "gray-badge"
                    label_nav = f"{indice} · {rotulo}  :{badge_cor}[{badge_val}]"
                else:
                    label_nav = f"{indice} · {rotulo}"

                if cesta_ativa is not None and not eh_atual and indice < resumo_ativa["etapa_indice"]:
                    ic_nav = ":material/check_circle:"
                else:
                    ic_nav = icone

                if eh_atual:
                    with st.container(key="sb_fluxo_ativo", gap=None):
                        st.button(
                            label_nav,
                            icon=ic_nav,
                            type="tertiary",
                            width="stretch",
                            disabled=desabilitado,
                            help=help_nav,
                            key=f"nav_etapa_{codigo}",
                            on_click=_ir_para_etapa,
                            args=(codigo,),
                        )
                else:
                    st.button(
                        label_nav,
                        icon=ic_nav,
                        type="tertiary",
                        width="stretch",
                        disabled=desabilitado,
                        help=help_nav,
                        key=f"nav_etapa_{codigo}",
                        on_click=_ir_para_etapa,
                        args=(codigo,),
                    )

        st.divider(gap="small")
        c_mc1, c_mc2 = st.columns([3, 2], vertical_alignment="center")
        with c_mc1:
            st.caption("MINHAS CESTAS")
        with c_mc2:
            st.button(
                "Gerenciar",
                type="tertiary",
                size="small",
                width="stretch",
                key="btn_sb_gerenciar_cestas",
                on_click=_dialog_gerenciar_cestas,
                args=(repo_cestas, cestas_resumo, cesta_ativa),
            )

        if not cestas_ativas:
            st.caption("Nenhuma cesta ativa ainda.")
        for c in cestas_ativas:
            res_c = c["resumo"]
            eh_c_ativa = cesta_ativa is not None and int(c["id"]) == int(cesta_ativa["id"])
            wrap_c_key = "sb_cesta_wrap_ativa" if eh_c_ativa else f"sb_cesta_wrap_{c['id']}"
            with st.container(key=wrap_c_key, gap=None):
                st.button(
                    f"{c['nome']} ({c['total_itens']})",
                    type="tertiary",
                    width="stretch",
                    key=f"sb_cesta_{c['id']}",
                    help=f"Abrir cesta na etapa {res_c['etapa_rotulo']}",
                    on_click=_ativar_cesta,
                    args=(int(c["id"]), res_c["etapa"]),
                )
                if res_c["concluida"]:
                    c_p1, c_p2 = st.columns([2, 1.3], vertical_alignment="center")
                    with c_p1:
                        st.html(_html_progresso_cesta_sidebar(res_c))
                    with c_p2:
                        itens_c_arq = (
                            itens_cesta_raw if eh_c_ativa else repo_cestas.listar_itens(int(c["id"]))
                        )
                        st.button(
                            "Arquivar",
                            icon=":material/archive:",
                            type="tertiary",
                            size="small",
                            width="stretch",
                            key=f"sb_arq_rapido_{c['id']}",
                            on_click=_dialog_encerrar_cesta,
                            args=(repo_cestas, c, itens_c_arq),
                            kwargs={"modo_inicial": "concluida"},
                        )
                else:
                    st.html(_html_progresso_cesta_sidebar(res_c))

        st.button(
            "Nova cesta",
            icon=":material/add:",
            type="tertiary",
            width="stretch",
            key="btn_sb_nova_cesta",
            on_click=_dialog_nova_cesta,
            args=(repo_cestas,),
        )

        with st.expander(
            f"Arquivadas ({len(cestas_arquivadas)})",
            expanded=False,
            icon=":material/archive:",
        ):
            if not cestas_arquivadas:
                st.caption("Nenhuma cesta arquivada ainda.")
            else:
                with st.container(key="sb_arq_lista", gap=None):
                    for ca in cestas_arquivadas:
                        eh_ca_ativa = cesta_ativa is not None and int(ca["id"]) == int(cesta_ativa["id"])
                        tag_sit = "Cancelada" if ca["situacao"] == "cancelada" else "Concluída"
                        st.button(
                            f"{ca['nome']} · {tag_sit}",
                            type="secondary" if eh_ca_ativa else "tertiary",
                            width="stretch",
                            key=f"sb_cesta_arq_{ca['id']}",
                            on_click=_ativar_cesta,
                            args=(int(ca["id"]), "acompanhar"),
                        )

        st.divider(gap="small")
        st.caption("CONTEXTO")
        with st.container(border=True):
            if seu_orgao_nome:
                st.markdown(f"**{seu_orgao_nome[:36]}**")
                detalhe_org = f"UASG {uasg_carona}" if uasg_carona else ""
                loc_org = f"{nome_municipio_carona}/{uf_carona}" if nome_municipio_carona else uf_carona
                st.caption(" · ".join(p for p in (detalhe_org, loc_org) if p))
            elif uf_carona:
                st.markdown(f"**UF informada: {uf_carona}**")
                if uasg_carona:
                    st.caption(f"UASG {uasg_carona}")
            else:
                st.markdown("**Órgão não informado**")
                st.caption("Informe UASG ou UF para proximidade")
            st.button(
                "Alterar",
                type="tertiary",
                size="small",
                width="stretch",
                key="btn_sb_alterar_orgao",
                on_click=_dialog_orgao,
                args=(cache, repo_cestas),
            )

        st.button(
            "Configurações",
            icon=":material/settings:",
            type="tertiary",
            width="stretch",
            key="btn_sb_config",
            on_click=_dialog_configuracoes,
            args=(catalogo_pdm, cache),
        )
        st.caption("Apoio à decisão. Confira sempre no Compras.gov.br / PNCP.")

    # Pesos do ranking
    pesos = PesosRanking(
        proximidade=float(st.session_state.get("cfg_peso_prox", 35)),
        preco=float(st.session_state.get("cfg_peso_preco", 35)),
        saldo=float(st.session_state.get("cfg_peso_saldo", 15)),
        vigencia=float(st.session_state.get("cfg_peso_vig", 15)),
    )

    # Barra superior fixa com contexto da cesta em todas as etapas
    _renderizar_barra_contexto_cesta(
        repo_cestas=repo_cestas,
        cestas_resumo=cestas_resumo,
        cesta_ativa=cesta_ativa,
        itens_cesta_raw=itens_cesta_raw,
        resumo_ativa=resumo_ativa,
    )

    # Conteúdo principal da etapa atual
    if etapa_atual == "pesquisar" or cesta_ativa is None:
        _renderizar_tela_pesquisar(
            cache=cache,
            catalogo_pdm=catalogo_pdm,
            consultor_contatos=consultor_contatos,
            repo_cestas=repo_cestas,
            cesta_ativa=cesta_ativa,
            cestas_ativas=cestas_ativas,
            total_cesta=total_cesta,
            pesos=pesos,
            uf_carona=uf_carona,
            sua_uasg=uasg_carona,
            municipio_ibge_carona=municipio_ibge_carona,
            nome_municipio_carona=nome_municipio_carona,
        )
    elif etapa_atual == "cesta":
        _renderizar_tela_cesta(
            repo_cestas=repo_cestas,
            cesta_ativa=cesta_ativa,
            itens_cesta_raw=itens_cesta_raw,
            cache=cache,
            consultor_contatos=consultor_contatos,
            pesos=pesos,
            saldo_min=float(st.session_state.get("filtro_saldo_min", 1)),
            sua_uasg=uasg_carona,
            uf_carona=uf_carona,
            municipio_ibge_carona=municipio_ibge_carona,
            nome_municipio_carona=nome_municipio_carona,
        )
    elif etapa_atual == "conferir":
        _renderizar_tela_conferir(
            repo_cestas=repo_cestas,
            cesta_ativa=cesta_ativa,
            itens_cesta_raw=itens_cesta_raw,
            cache=cache,
            consultor_contatos=consultor_contatos,
            pesos=pesos,
            saldo_min=float(st.session_state.get("filtro_saldo_min", 1)),
            uf_carona=uf_carona,
            municipio_ibge_carona=municipio_ibge_carona,
            nome_municipio_carona=nome_municipio_carona,
        )
    elif etapa_atual == "contatar":
        _renderizar_tela_contatos_emails(
            repo_cestas=repo_cestas,
            cesta_ativa=cesta_ativa,
            itens_cesta_raw=itens_cesta_raw,
            consultor=consultor_contatos,
            seu_orgao=seu_orgao_nome,
            sua_uasg=uasg_carona,
            sua_uf=uf_carona,
        )
    else:
        _renderizar_tela_acompanhar(
            repo_cestas=repo_cestas,
            cesta_ativa=cesta_ativa,
            itens_cesta_raw=itens_cesta_raw,
            consultor=consultor_contatos,
            seu_orgao=seu_orgao_nome,
            sua_uasg=uasg_carona,
            sua_uf=uf_carona,
        )

    st.divider(gap="small")
    st.caption(
        "Lei 14.133/2021, art. 86: a adesão exige justificativa de vantagem, preço compatível "
        "com o mercado e aceite formal do órgão gerenciador e do fornecedor (§ 2º). "
        "Distância calculada com os 5.571 municípios do IBGE (+ sede do fornecedor quando consultada). "
        "**Faça sempre a conferência final no sistema oficial (Compras.gov.br / PNCP).**"
    )


if __name__ == "__main__":
    main()

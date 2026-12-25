"""Interface Streamlit — Buscador de Atas de Registro de Preços (Lei 14.133/2021)."""

from __future__ import annotations

import html
from datetime import datetime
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
    RepositorioCestas,
    diagnosticar_etapa_cesta,
)
from src.contatos import LIMITE_CNPJ_WS, ConsultorContatos
from src.exportacao import gerar_excel, gerar_excel_cesta
from src.geografia import UFS_BRASIL
from src.modelos_email import (
    MARCADORES_DISPONIVEIS,
    agrupar_itens_para_email,
    carregar_modelos,
    montar_mailto_seguro,
    renderizar_rascunho_grupo,
    restaurar_modelos_padrao,
    salvar_modelos,
)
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
    "Oportunidade",
    "Proximidade",
    "Ata",
    "Item",
    "Descrição",
    "Valor unit. (R$)",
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
    ("cesta", "Cesta", 2, ":material/shopping_basket:"),
    ("contatar", "Contatar", 3, ":material/mail:"),
    ("acompanhar", "Acompanhar", 4, ":material/bar_chart:"),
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
    for passo in range(1, 5):
        if concluida or passo < idx_atual:
            cor = "#1E3A5F"
        elif passo == idx_atual:
            cor = "#8FA6C3"
        else:
            cor = "#D5D3CC"
        barras.append(
            f'<span style="width:10px;height:3px;border-radius:2px;background:{cor};display:inline-block;"></span>'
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
    if any(k in t for k in ("vencida", "sem saldo", "divergência", "divergencia", "acima", "recusou")):
        return "#B42318"
    if any(k in t for k in ("menos de 15", "baixo", "atenção", "atencao")):
        return "#9A6210"
    if any(k in t for k in ("vigente", "aceitou", "empenhado", "ok")):
        return "#2E7D5B"
    if any(k in t for k in ("iniciar", "futura", "consultado")):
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


def _resolver_uasg_carona(uasg_digitada: str, cache: CacheSQLite) -> None:
    """Consulta UASG do órgão carona (com cache) somente quando o valor mudar."""
    limpa = "".join(ch for ch in uasg_digitada if ch.isdigit())
    ultima = st.session_state.get("uasg_carona_consultada", "")
    if limpa == ultima:
        return

    st.session_state["uasg_carona_consultada"] = limpa
    st.session_state["orgao_carona_info"] = None
    st.session_state["orgao_carona_erro"] = None

    if not limpa:
        return

    if len(limpa) < 5:
        st.session_state["orgao_carona_erro"] = "Informe um código UASG com 5 ou 6 dígitos."
        return

    cliente = ApiClient(cache=cache, timeout=15, tentativas=2, espera_base=1.0)
    info, erro = cliente.consultar_uasg(limpa, usar_cache=True)
    if erro:
        st.session_state["orgao_carona_erro"] = (
            f"Não foi possível consultar sua UASG agora ({erro}). Selecione sua UF manualmente."
        )
        return
    if not info:
        st.session_state["orgao_carona_erro"] = f"UASG {limpa} não encontrada. Selecione sua UF manualmente."
        return

    st.session_state["orgao_carona_info"] = info
    uf_detectada = str(info.get("siglaUf") or "").strip().upper()
    if uf_detectada in UFS_BRASIL:
        st.session_state["uf_carona_select"] = uf_detectada


# ------------------------------------------------------------------
# Diálogos nativos (@st.dialog)
# ------------------------------------------------------------------
@st.dialog("Seu órgão (carona)", icon=":material/account_balance:")
def _dialog_orgao(cache: CacheSQLite) -> None:
    st.caption("Usado para conferir esfera, calcular proximidade e preencher os rascunhos de e-mail.")
    uasg_val = st.text_input(
        "Código UASG (opcional)",
        value=str(st.session_state.get("orgao_uasg_salva") or ""),
        placeholder="Ex.: 153079",
        key="dlg_input_uasg",
    )
    _resolver_uasg_carona(uasg_val, cache)

    orgao_info = st.session_state.get("orgao_carona_info")
    orgao_erro = st.session_state.get("orgao_carona_erro")
    if isinstance(orgao_info, dict):
        nome_o = str(orgao_info.get("nomeUasg") or "Órgão identificado")
        mun_o = str(orgao_info.get("nomeMunicipioIbge") or "").strip()
        uf_o = str(orgao_info.get("siglaUf") or "").strip()
        st.success(f"**{nome_o}** — {mun_o}/{uf_o}", icon=":material/check_circle:")
    elif orgao_erro:
        st.warning(orgao_erro, icon=":material/warning:")

    uf_atual = str(st.session_state.get("uf_carona_select") or "")
    idx_uf = ([""] + UFS_BRASIL).index(uf_atual) if uf_atual in UFS_BRASIL else 0
    uf_escolhida = st.selectbox(
        "UF (preenchida pela UASG, editável)",
        options=[""] + UFS_BRASIL,
        index=idx_uf,
        format_func=lambda x: "Selecione..." if x == "" else x,
        key="dlg_select_uf_orgao",
    )

    c_pular, c_salvar = st.columns([1, 1])
    with c_pular:
        if st.button("Pular por agora", width="stretch", key="dlg_btn_pular_orgao"):
            st.session_state["orgao_onboarding_mostrado"] = True
            st.rerun()
    with c_salvar:
        if st.button("Salvar", type="primary", width="stretch", key="dlg_btn_salvar_orgao"):
            st.session_state["orgao_uasg_salva"] = "".join(ch for ch in uasg_val if ch.isdigit())
            st.session_state["uf_carona_select"] = uf_escolhida
            st.session_state["orgao_onboarding_mostrado"] = True
            st.toast("Dados do órgão atualizados.")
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
        key="cfg_ignorar_cache",
    )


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
            st.markdown(
                f":material/shopping_basket: **{cesta_ativa['nome']}** · "
                f"{resumo_ativa['total_itens']} item(ns) · {valor_txt}{badge_sit}"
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
            "ETAPA 1 DE 4",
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
            st.markdown("**Marque e envie à cesta**")
            st.caption(
                "Na etapa Cesta você confirma o saldo real (API) e acessa os PDFs oficiais do PNCP."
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
        with c_p1:
            if resultado_busca.modo_busca_rapida:
                st.caption(
                    f":material/info: **Busca rápida:** {qtd_pendentes} item(ns) sem saldo consultado. "
                    "Envie os escolhidos para **Cesta** para consultar o saldo."
                )
        with c_p2:
            if st.button(
                f"Tentar novamente ({qtd_pendentes})",
                icon=":material/refresh:",
                width="stretch",
                key="btn_retry_pesq",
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
            label_avancar=f"Ir para Cesta ({total_cesta})",
            key_prefix="nav_pesq",
        )


# ------------------------------------------------------------------
# Tela 2 — Cesta (triagem, saldo e documentos oficiais no PNCP)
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
    resumo = diagnosticar_etapa_cesta(itens_cesta_raw)

    ch1, ch2 = st.columns([3, 1], vertical_alignment="bottom")
    with ch1:
        _renderizar_cabecalho_etapa(
            "ETAPA 2 DE 4",
            f"Cesta · {cesta_ativa['nome']}",
            "Confirme saldo real (API) e documentos oficiais antes de contatar.",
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

    if st.session_state.get("msg_cesta"):
        st.success(st.session_state.pop("msg_cesta"), icon=":material/check_circle:")

    erros_cesta = st.session_state.get("erros_cesta") or []
    if erros_cesta:
        st.error(
            f"**BUSCA INCOMPLETA na cesta** — {len(erros_cesta)} consulta(s) falharam ao atualizar saldo/dados. "
            "Os itens afetados continuam marcados como `conferir`.",
            icon=":material/error:",
        )
        with st.expander("Ver detalhes dos erros da cesta"):
            for e in erros_cesta:
                st.write(f"- {e}")

    if "docs_pncp_cache_ui" not in st.session_state:
        st.session_state["docs_pncp_cache_ui"] = {}
    docs_ui: dict[str, dict[str, Any]] = st.session_state["docs_pncp_cache_ui"]

    saldo_confirmados = max(0, resumo["total_itens"] - resumo["sem_saldo"])
    docs_obtidos = sum(1 for it in itens_cesta_raw if _chave_item_ui(it) in docs_ui)
    frac_saldo = (saldo_confirmados / resumo["total_itens"]) if resumo["total_itens"] > 0 else 0.0
    frac_docs = (docs_obtidos / resumo["total_itens"]) if resumo["total_itens"] > 0 else 0.0

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        _renderizar_kpi_card("Itens na cesta", str(resumo["total_itens"]))
    with m2:
        _renderizar_kpi_card(
            "Saldo confirmado",
            str(saldo_confirmados),
            sufixo=f"de {resumo['total_itens']}",
            progresso=frac_saldo,
        )
    with m3:
        _renderizar_kpi_card(
            "Documentos obtidos",
            str(docs_obtidos),
            sufixo=f"de {resumo['total_itens']}",
            progresso=frac_docs,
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
            st.markdown("**Triagem**")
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
            alt="Itens salvos na cesta para conferência de saldo e documentos",
        )
        marcados = _extrair_linhas_selecionadas(ev_cesta, itens_ord)
        itens_alvo = marcados if marcados else itens_ord
        alvo_desc = (
            f"{len(marcados)} item(ns) marcado(s)"
            if marcados
            else f"todos os {len(itens_ord)} item(ns) da cesta"
        )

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
                repo_cestas.atualizar_itens(int(cesta_ativa["id"]), atualizados)
                st.session_state["erros_cesta"] = resumo_c["erros"]
                st.session_state["msg_cesta"] = (
                    f"Saldo/dados atualizados para **{resumo_c['tentados']}** item(ns): "
                    f"**{resumo_c['recuperados']}** completo(s), "
                    f"**{resumo_c['ainda_pendentes']}** ainda com `conferir`."
                )
                st.rerun()

            buscar_docs = st.button(
                f"Buscar documentos PNCP ({len(itens_alvo)})",
                icon=":material/description:",
                key="btn_docs_cesta",
            )

            if st.button(
                f"Remover ({len(marcados)})",
                icon=":material/delete:",
                disabled=len(marcados) == 0 or arquivada,
                key="btn_rem_cesta",
            ):
                removidos = repo_cestas.remover_itens(
                    int(cesta_ativa["id"]), [_chave_item_ui(x) for x in marcados]
                )
                st.session_state["msg_cesta"] = f"{removidos} item(ns) removido(s) da cesta."
                st.rerun()

    if buscar_docs:
        cliente_docs = ApiClient(cache=cache, timeout=20, tentativas=2, espera_base=1.5)
        with st.spinner(f"Consultando documentos oficiais no PNCP ({alvo_desc})..."):
            for item in itens_alvo:
                chave = _chave_item_ui(item)
                erros_item: list[str] = []
                arquivos_ata: list[dict[str, str]] = []
                arquivos_compra: list[dict[str, str]] = []
                detalhe_item: dict[str, Any] | None = None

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

                    num_item_limpo = normalizar_numero_item(item.get("item"))
                    if num_item_limpo.isdigit():
                        det, err_d = cliente_docs.consultar_pncp_item_detalhe(
                            cnpj_c, ano_c, seq_c_int, int(num_item_limpo)
                        )
                        if err_d:
                            erros_item.append(err_d)
                        else:
                            detalhe_item = det

                docs_ui[chave] = {
                    "arquivos_ata": arquivos_ata,
                    "arquivos_compra": arquivos_compra,
                    "detalhe_item": detalhe_item,
                    "erros": erros_item,
                }
        st.rerun()

    # Documentos oficiais (PNCP) em mestre-detalhe (Proposta A)
    st.subheader("Documentos oficiais (PNCP)", anchor=False)
    desc_cab = (
        f"{len(itens_ord)} item(ns) na cesta · clique em um item à esquerda para abrir os links e PDFs."
    )
    if marcados:
        desc_cab += f" (busca aplicada em: **{alvo_desc}**)"
    st.caption(desc_cab)

    col_mestre, col_detalhe = st.columns([2, 3])
    chaves_ord = [_chave_item_ui(it) for it in itens_ord]
    mapa_itens = {_chave_item_ui(it): it for it in itens_ord}

    key_pncp_sel = f"pncp_sel_{cesta_ativa['id']}"
    if st.session_state.get(key_pncp_sel) not in mapa_itens:
        st.session_state[key_pncp_sel] = chaves_ord[0]
    chave_sel = str(st.session_state[key_pncp_sel])

    with col_mestre:
        with st.container(border=True, key="pncp_lista_mestre", gap=None):
            st.html(
                '<div style="padding:7px 12px;font-size:11px;letter-spacing:0.08em;'
                'text-transform:uppercase;font-weight:600;color:#9A9EA4;'
                'background:#FAFAF8;border-bottom:1px solid #E6E4DE;">'
                f"Itens da cesta ({len(itens_ord)})"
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
                    if ch in docs_ui
                    else ":gray-badge[Não buscado]"
                )
                label_m = (
                    f"**{it.get('ata')} · item {item_curto}**  {badge_doc}  \n"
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
        with st.container(border=True):
            st.html(
                '<div style="padding-bottom:10px;border-bottom:1px solid #E6E4DE;margin-bottom:8px;">'
                '<div style="font-size:15px;font-weight:600;color:#1B1F24;line-height:1.3;">'
                f"Ata {html.escape(str(item_det.get('ata') or 'conferir'))} · item {html.escape(item_det_curto)}"
                "</div>"
                '<div style="font-size:12px;color:#666B72;margin-top:2px;line-height:1.4;">'
                f"{html.escape(forn_det)} · {html.escape(org_det)} · "
                f'<strong style="color:#1B1F24;">{html.escape(val_txt)}</strong> · '
                f"vence {html.escape(fim_txt)}"
                "</div>"
                "</div>"
            )

            link_ata = url_https_segura(item_det.get("link_ata_pncp"))
            link_compra = url_https_segura(item_det.get("link_compra_pncp"))
            lc1, lc2 = st.columns(2)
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

            info_docs = docs_ui.get(chave_sel)
            if info_docs is None:
                st.caption("Clique em **Buscar documentos PNCP** acima para carregar os anexos oficiais.")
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

    _renderizar_barra_navegacao_rodape(
        etapa_voltar="pesquisar",
        label_voltar="Voltar para Pesquisar",
        etapa_avancar="contatar",
        label_avancar="Continuar para Contatar",
        key_prefix="nav_cesta",
    )


# ------------------------------------------------------------------
# Tela 3 — Contatar (Quantidades -> Contatos -> Rascunhos de e-mail)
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
    _renderizar_cabecalho_etapa(
        "ETAPA 3 DE 4",
        "Contatar fornecedores e gerenciadores",
        "Defina quantidades, obtenha contatos (Receita Federal) e gere os pedidos de aceite.",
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
            label_voltar="Voltar para Cesta",
            key_prefix="nav_contatar_vazia",
        )
        return

    contatos_fornecedores = _carregar_contatos_em_cache(itens_cesta_raw, consultor)

    tab_qtd, tab_cont, tab_rasc = st.tabs(
        ["1 · Quantidades", "2 · Contatos", "3 · Rascunhos de e-mail"]
    )

    # Aba 1 — Quantidades
    quantidades_atuais: dict[str, float] = {}
    with tab_qtd:
        st.caption(
            "Edite a coluna **Qtd. desejada**. O sistema compara automaticamente com o limite de 50% "
            "(art. 86, § 4º) e com o saldo da API."
        )
        linhas_qtd: list[dict[str, Any]] = []
        mapa_chaves_qtd: list[str] = []
        for item in itens_cesta_raw:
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
                    "Fornecedor": str(item.get("fornecedor_nome") or "conferir")[:35],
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
            key=f"editor_qtd_cesta_{cesta_ativa['id']}",
            alt="Tabela de quantidades desejadas por item com verificação do limite legal de 50 por cento e saldo",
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

            item_ref = itens_cesta_raw[idx_q]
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
            repo_cestas.atualizar_quantidades(int(cesta_ativa["id"]), novas_quantidades)
            quantidades_atuais = novas_quantidades

        for alerta_q in alertas_qtd:
            st.warning(alerta_q, icon=":material/warning:")

    # Aba 2 — Contatos
    with tab_cont:
        cnpjs_unicos: list[str] = []
        vistos_c: set[str] = set()
        contagem_por_cnpj: dict[str, int] = {}
        nome_por_cnpj: dict[str, str] = {}
        for item in itens_cesta_raw:
            c = normalizar_cnpj(item.get("fornecedor_cnpj"))
            if len(c) == 14:
                contagem_por_cnpj[c] = contagem_por_cnpj.get(c, 0) + 1
                nome_por_cnpj.setdefault(c, str(item.get("fornecedor_nome") or "conferir"))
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

    # Aba 3 — Rascunhos de e-mail
    with tab_rasc:
        modelos = carregar_modelos()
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

        if st.session_state.get("msg_email_status"):
            st.success(st.session_state.pop("msg_email_status"), icon=":material/check_circle:")

        grupos = agrupar_itens_para_email(itens_cesta_raw, tipo=chave_base, agrupar=agrupar_emails)
        st.caption(
            f"**{len(grupos)}** rascunho(s) de e-mail para **{len(itens_cesta_raw)}** item(ns) da cesta."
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
        etapa_voltar="cesta",
        label_voltar="Voltar para Cesta",
        etapa_avancar="acompanhar",
        label_avancar="Continuar para Acompanhar",
        key_prefix="nav_contatar",
    )


# ------------------------------------------------------------------
# Tela 4 — Acompanhar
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
            "ETAPA 4 DE 4",
            "Acompanhar",
            "Registre o desfecho de cada item. Tudo é salvo automaticamente neste computador.",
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

    # Funil de status e valores financeiros
    contagem: dict[str, int] = {s: 0 for s in STATUS_ACOMPANHAMENTO}
    total_cesta = 0.0
    total_aceito = 0.0
    total_empenhado = 0.0
    for item in itens_cesta_raw:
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

    # Pontos de atenção
    alertas_atencao: list[str] = []
    for item in itens_cesta_raw:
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

    # Tabela editável com filtro por pills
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
            for it in itens_cesta_raw
            if str(it.get("status_acompanhamento") or "A consultar") in status_filtro
        ]

        if not itens_exib:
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
                alt="Tabela de acompanhamento de status, quantidades e observações dos itens da cesta",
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
    if etapa_atual not in ("pesquisar", "cesta", "contatar", "acompanhar") or (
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
        _dialog_orgao(cache)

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
                help_nav = "Selecione ou crie uma cesta primeiro." if desabilitado else None
                if codigo == "pesquisar" or cesta_ativa is None:
                    label_nav = f"{indice} · {rotulo}"
                else:
                    badge_cor = "blue-badge" if eh_atual else "gray-badge"
                    label_nav = f"{indice} · {rotulo}  :{badge_cor}[{total_cesta}]"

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
                args=(cache,),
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

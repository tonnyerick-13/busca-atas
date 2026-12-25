"""Orquestração otimizada da busca de atas: expansão PDM->CATMAT, paralelismo e corte precoce."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable

from src.api_client import ApiClient
from src.regras import (
    avaliar_item,
    deduplicar_itens_arp,
    extrair_cnpj_pncp_compra,
    extrair_fornecedor_pncp,
    interpretar_esfera,
    normalizar_cnpj,
    normalizar_numero_item,
    normalizar_texto,
    parse_data_iso,
)

ProgressCallback = Callable[[float, str], None]

MAX_WORKERS_PADRAO = 6
MAX_WORKERS_SALDO = 5
LIMITE_CATMATS_EXPANDIDOS_COM_PALAVRA = 30
LIMITE_CATMATS_EXPANDIDOS_SEM_PALAVRA = 15


@dataclass
class ResultadoBusca:
    """Resultado consolidado de uma execução de busca."""

    itens_avaliados: list[dict[str, Any]]
    erros: list[str]
    data_busca: datetime
    catmats: list[str]
    tipo_busca: str = "catmat"
    incluir_futuras: bool = True
    modo_busca_rapida: bool = False
    pulou_nao_federais: bool = False
    pulou_sem_adesao: bool = False
    palavras_pre_filtro: str = ""
    preco_max_pre_filtro: float | None = None
    ufs_pre_filtro: tuple[str, ...] = ()
    pulou_por_pre_filtro: int = 0
    total_bruto_ativos: int = 0
    tempo_segundos: float = 0.0
    estrategia_busca: str = ""
    alertas_extra: list[str] = field(default_factory=list)


def chave_item_busca(item: dict[str, Any]) -> str:
    """Gera identificador estável para um item exibido na interface."""
    return f"{item.get('ata')}|{item.get('uasg')}|{item.get('item')}|{item.get('catmat')}"


def item_precisa_reconsulta(item: dict[str, Any]) -> bool:
    """Indica se falta algum dado importante (saldo, adesão, esfera, UF ou fornecedor)."""
    return bool(
        not item.get("saldo_consultado")
        or item.get("saldo_api") is None
        or item.get("aceita_adesao") == "conferir"
        or item.get("esfera_eh_federal") is None
        or item.get("uf") == "conferir"
        or item.get("fornecedor_cnpj") == "conferir"
    )


def _extrair_max_adesao(item: dict[str, Any]) -> float | None:
    raw = item.get("maximoAdesao")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _expandir_pdms_para_alvos(
    codigos_pdm: list[str],
    palavras: list[str],
    cliente: ApiClient,
    usar_cache: bool,
) -> tuple[list[tuple[str, str]], list[str], str]:
    """Tenta converter códigos PDM em códigos CATMAT indexados (muito mais rápidos na API de atas).

    Retorna (lista de (modo, codigo), erros, descricao_estrategia).
    """
    alvos: list[tuple[str, str]] = []
    erros: list[str] = []
    total_expandidos = 0
    fallback_pdm = 0

    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_PADRAO, max(1, len(codigos_pdm)))) as ex:
        futuros = {
            ex.submit(cliente.consultar_itens_por_pdm, cod, usar_cache=usar_cache): cod
            for cod in codigos_pdm
        }
        mapa_resultados: dict[str, tuple[list[dict[str, Any]], list[str]]] = {}
        for fut in as_completed(futuros):
            cod = futuros[fut]
            mapa_resultados[cod] = fut.result()

    vistos: set[tuple[str, str]] = set()
    for cod in codigos_pdm:
        catalogo, errs = mapa_resultados.get(cod, ([], []))
        erros.extend(errs)
        if not catalogo:
            alvo = ("pdm", cod)
            if alvo not in vistos:
                vistos.add(alvo)
                alvos.append(alvo)
            fallback_pdm += 1
            continue

        if palavras:
            filtrados = [
                str(x.get("codigoItem") or "").strip()
                for x in catalogo
                if all(p in normalizar_texto(x.get("descricaoItem")) for p in palavras)
                and str(x.get("codigoItem") or "").strip().isdigit()
            ]
            unicos = list(dict.fromkeys(filtrados))
            if 1 <= len(unicos) <= LIMITE_CATMATS_EXPANDIDOS_COM_PALAVRA:
                for cm in unicos:
                    alvo = ("catmat", cm)
                    if alvo not in vistos:
                        vistos.add(alvo)
                        alvos.append(alvo)
                total_expandidos += len(unicos)
            else:
                alvo = ("pdm", cod)
                if alvo not in vistos:
                    vistos.add(alvo)
                    alvos.append(alvo)
                fallback_pdm += 1
        else:
            unicos = list(
                dict.fromkeys(
                    str(x.get("codigoItem") or "").strip()
                    for x in catalogo
                    if str(x.get("codigoItem") or "").strip().isdigit()
                )
            )
            if 1 <= len(unicos) <= LIMITE_CATMATS_EXPANDIDOS_SEM_PALAVRA:
                for cm in unicos:
                    alvo = ("catmat", cm)
                    if alvo not in vistos:
                        vistos.add(alvo)
                        alvos.append(alvo)
                total_expandidos += len(unicos)
            else:
                alvo = ("pdm", cod)
                if alvo not in vistos:
                    vistos.add(alvo)
                    alvos.append(alvo)
                fallback_pdm += 1

    if total_expandidos and not fallback_pdm:
        estrategia = f"PDM expandido para {total_expandidos} CATMAT(s) indexado(s)"
    elif total_expandidos and fallback_pdm:
        estrategia = f"Híbrida: {total_expandidos} CATMAT(s) + {fallback_pdm} PDM(s) direto"
    else:
        estrategia = "Consulta direta por PDM"
    return alvos, erros, estrategia


def executar_busca(
    codigos: list[str],
    *,
    tipo_busca: str = "catmat",
    api_client: ApiClient | None = None,
    usar_cache: bool = True,
    incluir_futuras: bool = True,
    consultar_saldo_automatico: bool = True,
    palavras_descricao: str = "",
    preco_max: float | None = None,
    ufs_gerenciador: tuple[str, ...] | list[str] = (),
    pular_nao_federais: bool = True,
    pular_sem_adesao: bool = True,
    uf_carona: str | None = None,
    municipio_ibge_carona: int | str | None = None,
    on_progress: ProgressCallback | None = None,
    data_referencia: date | None = None,
) -> ResultadoBusca:
    """Consulta atas com paralelismo moderado, expansão PDM->CATMAT e corte precoce."""
    t0 = time.perf_counter()
    cliente = api_client or ApiClient()
    hoje = data_referencia or date.today()
    erros: list[str] = []
    ufs_norm = tuple(sorted({u.strip().upper() for u in ufs_gerenciador if u and u.strip()}))
    palavras = [p for p in normalizar_texto(palavras_descricao).split() if p]

    def reportar(fracao: float, mensagem: str) -> None:
        if on_progress is not None:
            on_progress(max(0.0, min(1.0, fracao)), mensagem)

    janelas: list[tuple[date, date]] = [
        (hoje - timedelta(days=365), hoje),
        (hoje - timedelta(days=730), hoje - timedelta(days=366)),
    ]
    if incluir_futuras:
        janelas.append((hoje + timedelta(days=1), hoje + timedelta(days=30)))

    # Etapa 0: expansão inteligente PDM -> CATMAT indexado
    estrategia = "Consulta direta por CATMAT"
    if tipo_busca == "pdm":
        reportar(0.04, "Mapeando códigos CATMAT dentro do(s) PDM(s) informado(s)...")
        alvos_arp, errs_exp, estrategia = _expandir_pdms_para_alvos(codigos, palavras, cliente, usar_cache)
        erros.extend(errs_exp)
    else:
        alvos_arp = [("catmat", cod) for cod in codigos]

    # Etapa 1: consulta paralela das janelas ARP (reportando progresso na thread principal)
    tarefas_arp = [
        (modo, cod, dt_min, dt_max)
        for modo, cod in alvos_arp
        for dt_min, dt_max in janelas
    ]
    brutos: list[dict[str, Any]] = []
    total_tarefas = max(1, len(tarefas_arp))
    concluidas = 0

    def _exec_tarefa_arp(modo: str, cod: str, dt_min: date, dt_max: date) -> tuple[list[dict[str, Any]], list[str]]:
        if modo == "pdm":
            return cliente.consultar_arp_itens(
                codigo_pdm=cod,
                dt_min=dt_min.isoformat(),
                dt_max=dt_max.isoformat(),
                usar_cache=usar_cache,
            )
        return cliente.consultar_arp_itens(
            catmat=cod,
            dt_min=dt_min.isoformat(),
            dt_max=dt_max.isoformat(),
            usar_cache=usar_cache,
        )

    if tarefas_arp:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_PADRAO, len(tarefas_arp))) as ex:
            futs = [ex.submit(_exec_tarefa_arp, *t) for t in tarefas_arp]
            for fut in as_completed(futs):
                itens_j, errs_j = fut.result()
                brutos.extend(itens_j)
                erros.extend(errs_j)
                concluidas += 1
                reportar(
                    0.08 + 0.30 * (concluidas / total_tarefas),
                    f"Consultando atas ({concluidas}/{total_tarefas} janela(s))...",
                )

    # Etapa 2: deduplicação e corte imediato ANTES de qualquer chamada de enriquecimento
    deduplicados = deduplicar_itens_arp(brutos)
    candidatos: list[dict[str, Any]] = []
    pulou_por_pre_filtro = 0
    pulou_algum_sem_adesao = False

    for item in deduplicados:
        if item.get("itemExcluido"):
            continue
        dt_fim = parse_data_iso(item.get("dataVigenciaFinal"))
        if dt_fim is None or dt_fim < hoje:
            continue

        if palavras:
            desc_norm = normalizar_texto(item.get("descricaoItem"))
            if not all(p in desc_norm for p in palavras):
                pulou_por_pre_filtro += 1
                continue

        if preco_max is not None:
            raw_val = item.get("valorUnitario")
            try:
                val_num = float(raw_val) if raw_val is not None else None
            except (TypeError, ValueError):
                val_num = None
            if val_num is not None and val_num > preco_max:
                pulou_por_pre_filtro += 1
                continue

        if pular_sem_adesao:
            max_ad = _extrair_max_adesao(item)
            if max_ad is not None and max_ad <= 0:
                pulou_algum_sem_adesao = True
                continue

        candidatos.append(item)

    # Etapa 3: Esfera PNCP PRIMEIRO por CNPJ único (metade das chamadas em comparação com UASG)
    memo_orgao: dict[str, dict[str, Any] | None] = {}
    cnpjs_para_consultar: list[str] = []
    vistos_cnpj: set[str] = set()
    for item in candidatos:
        parsed_c = extrair_cnpj_pncp_compra(item.get("numeroControlePncpCompra"))
        if parsed_c is not None:
            cnpj = parsed_c[0]
            if cnpj and cnpj not in vistos_cnpj:
                vistos_cnpj.add(cnpj)
                cnpjs_para_consultar.append(cnpj)

    if cnpjs_para_consultar:
        reportar(0.42, f"Verificando esfera de {len(cnpjs_para_consultar)} órgão(s) no PNCP...")
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_PADRAO, len(cnpjs_para_consultar))) as ex:
            fut_org = {
                ex.submit(cliente.consultar_pncp_orgao, cnpj, usar_cache=usar_cache): cnpj
                for cnpj in cnpjs_para_consultar
            }
            for fut in as_completed(fut_org):
                cnpj = fut_org[fut]
                org_info, err_o = fut.result()
                memo_orgao[cnpj] = org_info
                if err_o:
                    erros.append(err_o)

    sobreviventes_esfera: list[dict[str, Any]] = []
    pulou_algum_nao_federal = False
    for item in candidatos:
        parsed_c = extrair_cnpj_pncp_compra(item.get("numeroControlePncpCompra"))
        cnpj = parsed_c[0] if parsed_c is not None else ""
        org_dados = memo_orgao.get(cnpj) if cnpj else None
        esfera_id = org_dados.get("esferaId") if isinstance(org_dados, dict) else None
        _, esfera_eh_federal = interpretar_esfera(esfera_id)
        if pular_nao_federais and esfera_eh_federal is False:
            pulou_algum_nao_federal = True
            continue
        sobreviventes_esfera.append(item)

    # Etapa 4: UASG em paralelo apenas para os órgãos sobreviventes
    memo_uasg: dict[str, dict[str, Any] | None] = {}
    uasgs_unicas = list(
        dict.fromkeys(
            str(item.get("codigoUnidadeGerenciadora") or "").strip()
            for item in sobreviventes_esfera
            if str(item.get("codigoUnidadeGerenciadora") or "").strip()
        )
    )
    if uasgs_unicas:
        reportar(0.60, f"Consultando localização de {len(uasgs_unicas)} UASG(s)...")
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_PADRAO, len(uasgs_unicas))) as ex:
            fut_uasg = {
                ex.submit(cliente.consultar_uasg, uasg, usar_cache=usar_cache): uasg
                for uasg in uasgs_unicas
            }
            for fut in as_completed(fut_uasg):
                uasg = fut_uasg[fut]
                u_info, err_u = fut.result()
                memo_uasg[uasg] = u_info
                if err_u:
                    erros.append(err_u)

    # Fallback raro: item sem CNPJ em numeroControlePncpCompra, mas com CNPJ na UASG
    cnpjs_fallback = []
    for item in sobreviventes_esfera:
        if extrair_cnpj_pncp_compra(item.get("numeroControlePncpCompra")) is None:
            uasg = str(item.get("codigoUnidadeGerenciadora") or "").strip()
            cnpj_u = normalizar_cnpj((memo_uasg.get(uasg) or {}).get("cnpjCpfOrgao"))
            if cnpj_u and cnpj_u not in memo_orgao and cnpj_u not in cnpjs_fallback:
                cnpjs_fallback.append(cnpj_u)

    if cnpjs_fallback:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_PADRAO, len(cnpjs_fallback))) as ex:
            fut_fb = {
                ex.submit(cliente.consultar_pncp_orgao, cnpj, usar_cache=usar_cache): cnpj
                for cnpj in cnpjs_fallback
            }
            for fut in as_completed(fut_fb):
                cnpj = fut_fb[fut]
                org_info, err_o = fut.result()
                memo_orgao[cnpj] = org_info
                if err_o:
                    erros.append(err_o)

    ativos_finais: list[tuple[dict[str, Any], dict[str, Any] | None, str | None]] = []
    for item in sobreviventes_esfera:
        uasg = str(item.get("codigoUnidadeGerenciadora") or "").strip()
        uasg_info = memo_uasg.get(uasg) if uasg else None

        uf_item = str((uasg_info or {}).get("siglaUf") or "").strip().upper()
        if ufs_norm and uf_item and uf_item not in ufs_norm:
            pulou_por_pre_filtro += 1
            continue

        parsed_c = extrair_cnpj_pncp_compra(item.get("numeroControlePncpCompra"))
        cnpj_org = parsed_c[0] if parsed_c is not None else normalizar_cnpj((uasg_info or {}).get("cnpjCpfOrgao"))
        org_dados = memo_orgao.get(cnpj_org) if cnpj_org else None
        esfera_id = org_dados.get("esferaId") if isinstance(org_dados, dict) else None
        _, esfera_eh_federal = interpretar_esfera(esfera_id)
        if pular_nao_federais and esfera_eh_federal is False:
            pulou_algum_nao_federal = True
            continue

        ativos_finais.append((item, uasg_info, esfera_id))

    # Etapa 5: Fornecedor reserva PNCP + Saldo (opcional) em paralelo
    mapa_forn_reserva: dict[int, tuple[str | None, str | None]] = {}
    tarefas_forn: list[tuple[int, str, str, int, int]] = []
    for idx, (item, _, _) in enumerate(ativos_finais):
        if not item.get("niFornecedor"):
            parsed = extrair_cnpj_pncp_compra(item.get("numeroControlePncpCompra"))
            num_item_str = normalizar_numero_item(item.get("numeroItem"))
            if parsed is not None and num_item_str.isdigit():
                tarefas_forn.append((idx, parsed[0], parsed[2], parsed[1], int(num_item_str)))

    if tarefas_forn:
        reportar(0.75, f"Recuperando {len(tarefas_forn)} fornecedor(es) no PNCP...")
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_PADRAO, len(tarefas_forn))) as ex:
            fut_f = {
                ex.submit(
                    cliente.consultar_pncp_resultados,
                    cnpj,
                    ano,
                    seq,
                    num_i,
                    usar_cache=usar_cache,
                ): idx
                for idx, cnpj, ano, seq, num_i in tarefas_forn
            }
            for fut in as_completed(fut_f):
                idx = fut_f[fut]
                res_ep5, err_f = fut.result()
                if err_f:
                    erros.append(err_f)
                else:
                    mapa_forn_reserva[idx] = extrair_fornecedor_pncp(res_ep5)

    mapa_unidades: dict[int, list[dict[str, Any]] | None] = {}
    if consultar_saldo_automatico and ativos_finais:
        reportar(0.84, f"Consultando saldo de adesão de {len(ativos_finais)} item(ns)...")
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_SALDO, len(ativos_finais))) as ex:
            fut_s = {
                ex.submit(
                    cliente.consultar_unidades_item,
                    str(item.get("numeroAtaRegistroPreco") or "").strip(),
                    str(item.get("codigoUnidadeGerenciadora") or "").strip(),
                    str(item.get("numeroItem") or "").strip(),
                    usar_cache=usar_cache,
                ): idx
                for idx, (item, _, _) in enumerate(ativos_finais)
            }
            done_s = 0
            for fut in as_completed(fut_s):
                idx = fut_s[fut]
                u_ep2, err_s = fut.result()
                mapa_unidades[idx] = u_ep2
                if err_s:
                    erros.append(err_s)
                done_s += 1
                reportar(0.84 + 0.14 * (done_s / len(ativos_finais)), f"Saldo consultado ({done_s}/{len(ativos_finais)})...")

    itens_avaliados: list[dict[str, Any]] = []
    for idx, (item, uasg_info, esfera_id) in enumerate(ativos_finais):
        avaliado = avaliar_item(
            item,
            unidades_ep2=mapa_unidades.get(idx) if consultar_saldo_automatico else None,
            uasg_info=uasg_info,
            esfera_id=esfera_id,
            fornecedor_reserva=mapa_forn_reserva.get(idx, (None, None)),
            saldo_consultado=consultar_saldo_automatico,
            uf_carona=uf_carona,
            municipio_ibge_carona=municipio_ibge_carona,
            data_referencia=hoje,
        )
        itens_avaliados.append(avaliado)

    tempo_total = round(time.perf_counter() - t0, 2)
    reportar(1.0, f"Busca concluída em {tempo_total:.1f}s.")
    return ResultadoBusca(
        itens_avaliados=itens_avaliados,
        erros=erros,
        data_busca=datetime.now(),
        catmats=list(codigos),
        tipo_busca=tipo_busca,
        incluir_futuras=incluir_futuras,
        modo_busca_rapida=not consultar_saldo_automatico,
        pulou_nao_federais=pulou_algum_nao_federal,
        pulou_sem_adesao=pulou_algum_sem_adesao,
        palavras_pre_filtro=palavras_descricao.strip(),
        preco_max_pre_filtro=preco_max,
        ufs_pre_filtro=ufs_norm,
        pulou_por_pre_filtro=pulou_por_pre_filtro,
        total_bruto_ativos=len(ativos_finais),
        tempo_segundos=tempo_total,
        estrategia_busca=estrategia,
    )


def _reconsultar_um_item(
    atual: dict[str, Any],
    *,
    forcar_saldo: bool,
    cliente: ApiClient,
    uf_carona: str | None,
    municipio_ibge_carona: int | str | None,
    hoje: date,
) -> tuple[dict[str, Any], list[str], bool, bool]:
    raw_arp = atual.get("_raw_arp")
    if not isinstance(raw_arp, dict):
        return atual, [], False, True

    estava_pendente = item_precisa_reconsulta(atual)
    erros_item: list[str] = []

    ata = str(atual.get("ata") or "")
    uasg = str(atual.get("uasg") or "")
    num_item = str(atual.get("item") or "")

    # 1. UASG (se faltar)
    if atual.get("uf") == "conferir" and uasg:
        u_info, err_u = cliente.consultar_uasg(uasg, usar_cache=False)
        if err_u:
            erros_item.append(err_u)
            uasg_info = None
        else:
            uasg_info = u_info
    else:
        uasg_info = {
            "siglaUf": atual.get("uf") if atual.get("uf") != "conferir" else "",
            "nomeMunicipioIbge": atual.get("municipio") if atual.get("municipio") != "conferir" else "",
            "codigoMunicipioIbge": atual.get("codigo_municipio_ibge"),
        }

    # 2. Esfera PNCP (se faltar)
    esfera_id: str | None = atual.get("esfera_id")
    if atual.get("esfera_eh_federal") is None:
        cnpj_orgao = normalizar_cnpj((uasg_info or {}).get("cnpjCpfOrgao"))
        if not cnpj_orgao:
            parsed_c = extrair_cnpj_pncp_compra(atual.get("codigo_pncp_compra"))
            if parsed_c is not None:
                cnpj_orgao = parsed_c[0]
        if cnpj_orgao:
            org_info, err_o = cliente.consultar_pncp_orgao(cnpj_orgao, usar_cache=False)
            if err_o:
                erros_item.append(err_o)
            elif isinstance(org_info, dict):
                esfera_id = org_info.get("esferaId")

    # 3. Saldo de adesão
    unidades_ep2: list[dict[str, Any]] | None = None
    saldo_consultado = bool(atual.get("saldo_consultado"))
    precisa_saldo = (
        forcar_saldo
        or not saldo_consultado
        or atual.get("saldo_api") is None
        or atual.get("aceita_adesao") == "conferir"
    )
    if precisa_saldo:
        saldo_consultado = True
        u_ep2, err_s = cliente.consultar_unidades_item(ata, uasg, num_item, usar_cache=False)
        if err_s:
            erros_item.append(err_s)
        else:
            unidades_ep2 = u_ep2
    else:
        unidades_ep2 = [
            {
                "saldoAdesoes": atual.get("saldo_api"),
                "qtdLimiteAdesao": atual.get("qtd_limite_adesao_api"),
                "aceitaAdesao": True if atual.get("aceita_adesao") == "Sim" else False if atual.get("aceita_adesao") == "Não" else None,
                "quantidadeRegistrada": atual.get("qtd_registrada"),
            }
        ]

    # 4. Fornecedor reserva PNCP (se faltar)
    forn_reserva: tuple[str | None, str | None] = (
        atual.get("fornecedor_nome") if atual.get("fornecedor_nome") != "conferir" else None,
        atual.get("fornecedor_cnpj") if atual.get("fornecedor_cnpj") != "conferir" else None,
    )
    if atual.get("fornecedor_cnpj") == "conferir" or atual.get("fornecedor_nome") == "conferir":
        parsed = extrair_cnpj_pncp_compra(atual.get("codigo_pncp_compra"))
        item_num_int_str = normalizar_numero_item(num_item)
        if parsed is not None and item_num_int_str.isdigit():
            cnpj_compra, seq_compra, ano_compra = parsed
            res_ep5, err_f = cliente.consultar_pncp_resultados(
                cnpj_compra, ano_compra, seq_compra, int(item_num_int_str), usar_cache=False
            )
            if err_f:
                erros_item.append(err_f)
            else:
                nome_r, cnpj_r = extrair_fornecedor_pncp(res_ep5)
                if nome_r or cnpj_r:
                    forn_reserva = (nome_r, cnpj_r)

    reavaliado = avaliar_item(
        raw_arp,
        unidades_ep2=unidades_ep2,
        uasg_info=uasg_info,
        esfera_id=esfera_id,
        fornecedor_reserva=forn_reserva,
        saldo_consultado=saldo_consultado,
        uf_carona=uf_carona,
        municipio_ibge_carona=municipio_ibge_carona,
        data_referencia=hoje,
    )
    recuperou = estava_pendente and not item_precisa_reconsulta(reavaliado)
    pendente_agora = item_precisa_reconsulta(reavaliado)
    return reavaliado, erros_item, recuperou, pendente_agora


def reconsultar_itens(
    resultado_busca: ResultadoBusca,
    chaves_alvo: set[str] | None = None,
    *,
    api_client: ApiClient | None = None,
    uf_carona: str | None = None,
    municipio_ibge_carona: int | str | None = None,
    on_progress: ProgressCallback | None = None,
    data_referencia: date | None = None,
) -> tuple[ResultadoBusca, dict[str, Any]]:
    """Reconsulta em paralelo apenas os itens com 'conferir' (ou os selecionados)."""
    cliente = api_client or ApiClient(timeout=35, tentativas=2, espera_base=1.5)
    hoje = data_referencia or date.today()

    indices_alvo: list[int] = []
    for idx, item in enumerate(resultado_busca.itens_avaliados):
        if chaves_alvo is not None:
            if chave_item_busca(item) in chaves_alvo:
                indices_alvo.append(idx)
        elif item_precisa_reconsulta(item):
            indices_alvo.append(idx)

    novos_itens = list(resultado_busca.itens_avaliados)
    novos_erros: list[str] = []
    recuperados = 0
    ainda_pendentes = 0
    total_alvo = len(indices_alvo)

    def reportar(fracao: float, mensagem: str) -> None:
        if on_progress is not None:
            on_progress(max(0.0, min(1.0, fracao)), mensagem)

    if indices_alvo:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS_SALDO, total_alvo)) as ex:
            futuros = {
                ex.submit(
                    _reconsultar_um_item,
                    novos_itens[idx],
                    forcar_saldo=chaves_alvo is not None,
                    cliente=cliente,
                    uf_carona=uf_carona,
                    municipio_ibge_carona=municipio_ibge_carona,
                    hoje=hoje,
                ): idx
                for idx in indices_alvo
            }
            concluidos = 0
            for fut in as_completed(futuros):
                idx = futuros[fut]
                reavaliado, errs_item, rec, pend = fut.result()
                novos_itens[idx] = reavaliado
                novos_erros.extend(errs_item)
                if rec:
                    recuperados += 1
                if pend:
                    ainda_pendentes += 1
                concluidos += 1
                reportar(concluidos / total_alvo, f"Reconsultando itens ({concluidos}/{total_alvo})...")

    erros_janela = [
        e for e in resultado_busca.erros if e.startswith("CATMAT ") or e.startswith("PDM ")
    ]
    erros_finais = erros_janela + novos_erros
    if chaves_alvo is not None:
        chaves_reconsultadas = {chave_item_busca(novos_itens[i]) for i in indices_alvo}
        for erro_antigo in resultado_busca.erros:
            if erro_antigo in erros_finais:
                continue
            if erro_antigo.startswith("Saldo/adesão (ata "):
                ata_match = any(
                    f"ata {chave.split('|')[0]}, UASG {chave.split('|')[1]}, item {chave.split('|')[2]}" in erro_antigo
                    for chave in chaves_reconsultadas
                )
                if ata_match:
                    continue
            erros_finais.append(erro_antigo)

    reportar(1.0, "Reconsulta concluída.")
    novo_resultado = ResultadoBusca(
        itens_avaliados=novos_itens,
        erros=erros_finais,
        data_busca=resultado_busca.data_busca,
        catmats=list(resultado_busca.catmats),
        tipo_busca=resultado_busca.tipo_busca,
        incluir_futuras=resultado_busca.incluir_futuras,
        modo_busca_rapida=any(not x.get("saldo_consultado") for x in novos_itens),
        pulou_nao_federais=resultado_busca.pulou_nao_federais,
        pulou_sem_adesao=resultado_busca.pulou_sem_adesao,
        palavras_pre_filtro=resultado_busca.palavras_pre_filtro,
        preco_max_pre_filtro=resultado_busca.preco_max_pre_filtro,
        ufs_pre_filtro=resultado_busca.ufs_pre_filtro,
        pulou_por_pre_filtro=resultado_busca.pulou_por_pre_filtro,
        total_bruto_ativos=resultado_busca.total_bruto_ativos,
        tempo_segundos=resultado_busca.tempo_segundos,
        estrategia_busca=resultado_busca.estrategia_busca,
    )
    resumo = {
        "tentados": total_alvo,
        "recuperados": recuperados,
        "ainda_pendentes": ainda_pendentes,
        "erros": novos_erros,
    }
    return novo_resultado, resumo


def reconsultar_itens_cesta(
    itens_cesta: list[dict[str, Any]],
    chaves_alvo: set[str] | None = None,
    *,
    api_client: ApiClient | None = None,
    uf_carona: str | None = None,
    municipio_ibge_carona: int | str | None = None,
    on_progress: ProgressCallback | None = None,
    data_referencia: date | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Atualiza saldo/dados em paralelo diretamente sobre itens salvos em uma cesta."""
    alvos = chaves_alvo if chaves_alvo is not None else {chave_item_busca(item) for item in itens_cesta}
    temp = ResultadoBusca(
        itens_avaliados=list(itens_cesta),
        erros=[],
        data_busca=datetime.now(),
        catmats=[],
    )
    atualizado, resumo = reconsultar_itens(
        temp,
        chaves_alvo=alvos,
        api_client=api_client,
        uf_carona=uf_carona,
        municipio_ibge_carona=municipio_ibge_carona,
        on_progress=on_progress,
        data_referencia=data_referencia,
    )
    return atualizado.itens_avaliados, resumo

"""Diagnóstico real das APIs para planejar a Fase 2 (Opção C — Híbrida).

Mede:
1. Volume e tempo de carga geral (7 e 30 dias) e formato real de `tipoItem`.
2. Volume e tempo de carga por PDM favorito (309, janelas 0..365d e 366..730d).
3. Fontes gratuitas de coordenadas (lat/lon) por código IBGE dos municípios.
4. Taxa de sucesso e latência de `3_consultarUnidadesItem` com timeout de 45s.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

BASE_COMPRAS = "https://dadosabertos.compras.gov.br"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "api_real"


def criar_sessao() -> requests.Session:
    s = requests.Session()
    s.headers.update({"Accept": "application/json", "User-Agent": "busca-atas/diag-fase2"})
    return s


def salvar_json(nome: str, dados: Any) -> Path:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    caminho = FIXTURES_DIR / nome
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho


def medir_get_json(
    sessao: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
    timeout: int = 45,
) -> tuple[Any | None, int | None, float, str, str]:
    t0 = time.perf_counter()
    try:
        r = sessao.get(url, params=params, timeout=timeout)
        elapsed = time.perf_counter() - t0
        if r.status_code >= 400:
            return None, r.status_code, elapsed, r.url, r.text[:300]
        return r.json(), r.status_code, elapsed, r.url, ""
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        return None, None, elapsed, url, str(exc)


def imprimir_titulo(texto: str) -> None:
    print()
    print("=" * 80)
    print(texto)
    print("=" * 80)


def main() -> int:
    sessao = criar_sessao()
    hoje = date.today()
    url_arp = f"{BASE_COMPRAS}/modulo-arp/2_consultarARPItem"
    url_unid = f"{BASE_COMPRAS}/modulo-arp/3_consultarUnidadesItem"

    print(f"Data de execução: {hoje.isoformat()}")

    # ------------------------------------------------------------------
    # TESTE 1: Carga geral por período (7d e 30d) + formato de tipoItem
    # ------------------------------------------------------------------
    imprimir_titulo("TESTE 1 — Carga geral (7d e 30d) e formato de tipoItem")

    dt_7d = (hoje - timedelta(days=7)).isoformat()
    dt_30d = (hoje - timedelta(days=30)).isoformat()
    dt_hoje = hoje.isoformat()

    filtro_tipo_valido: dict[str, str] = {}
    dados_7d_ok: dict[str, Any] | None = None
    tempo_pag_7d = 0.0

    for label, extra in [
        ("tipoItem='Material'", {"tipoItem": "Material"}),
        ("tipoItem='M'", {"tipoItem": "M"}),
        ("sem tipoItem", {}),
    ]:
        params = {
            "dataVigenciaInicialMin": dt_7d,
            "dataVigenciaInicialMax": dt_hoje,
            "pagina": 1,
            "tamanhoPagina": 500,
            **extra,
        }
        print(f"\n-> 7 dias ({dt_7d} a {dt_hoje}) | {label}")
        dados, status, dt_s, url_final, err = medir_get_json(sessao, url_arp, params=params, timeout=45)
        print(f"   HTTP={status} | tempo={dt_s:.2f}s | URL={url_final}")
        if err:
            print(f"   Erro/detalhe: {err}")
            continue
        if isinstance(dados, dict):
            total_reg = dados.get("totalRegistros")
            total_pag = dados.get("totalPaginas")
            restantes = dados.get("paginasRestantes")
            res = dados.get("resultado") if isinstance(dados.get("resultado"), list) else []
            print(
                f"   totalRegistros={total_reg} | totalPaginas={total_pag} | "
                f"paginasRestantes={restantes} | itens_na_pag={len(res)}"
            )
            if total_pag:
                est_s = dt_s * float(total_pag)
                print(f"   Estimativa linear para baixar todas as páginas (7d): ~{est_s:.1f}s ({est_s/60:.1f} min)")
            if res and dados_7d_ok is None:
                dados_7d_ok = dados
                tempo_pag_7d = dt_s
                filtro_tipo_valido = extra
                tipos = sorted({str(x.get("tipoItem")) for x in res})
                print(f"   Valores de tipoItem vistos na pág. 1: {tipos}")
                break

    if dados_7d_ok is not None:
        res_7d = dados_7d_ok.get("resultado") or []
        amostra = {
            "totalRegistros": dados_7d_ok.get("totalRegistros"),
            "totalPaginas": dados_7d_ok.get("totalPaginas"),
            "paginasRestantes": dados_7d_ok.get("paginasRestantes"),
            "filtro_usado": filtro_tipo_valido,
            "resultado": res_7d[:20],
        }
        caminho = salvar_json("arp_geral_7d_amostra.json", amostra)
        print(f"   Amostra (metadados + 20 primeiros itens) salva em: {caminho.name}")

    # Janela de 30 dias com o filtro que funcionou
    print(f"\n-> 30 dias ({dt_30d} a {dt_hoje}) | filtro={filtro_tipo_valido or 'sem tipoItem'}")
    params_30 = {
        "dataVigenciaInicialMin": dt_30d,
        "dataVigenciaInicialMax": dt_hoje,
        "pagina": 1,
        "tamanhoPagina": 500,
        **filtro_tipo_valido,
    }
    dados_30, status_30, dt_30, url_30, err_30 = medir_get_json(sessao, url_arp, params=params_30, timeout=45)
    print(f"   HTTP={status_30} | tempo={dt_30:.2f}s | URL={url_30}")
    if err_30:
        print(f"   Erro/detalhe: {err_30}")
    elif isinstance(dados_30, dict):
        total_reg = dados_30.get("totalRegistros")
        total_pag = dados_30.get("totalPaginas")
        restantes = dados_30.get("paginasRestantes")
        res_30 = dados_30.get("resultado") if isinstance(dados_30.get("resultado"), list) else []
        print(
            f"   totalRegistros={total_reg} | totalPaginas={total_pag} | "
            f"paginasRestantes={restantes} | itens_na_pag={len(res_30)}"
        )
        if total_pag:
            base_t = max(dt_30, tempo_pag_7d)
            est_s = base_t * float(total_pag)
            print(f"   Estimativa linear para baixar todas as páginas (30d): ~{est_s:.1f}s ({est_s/60:.1f} min)")

    # ------------------------------------------------------------------
    # TESTE 2: PDM favorito 309 nas duas janelas (0..365d e 366..730d)
    # ------------------------------------------------------------------
    imprimir_titulo("TESTE 2 — PDM favorito 309 (0..365d e 366..730d)")

    itens_pdm_vigentes: list[dict[str, Any]] = []
    for nome_j, d_min, d_max in [
        ("janela1 (0..365d)", hoje - timedelta(days=365), hoje),
        ("janela2 (366..730d)", hoje - timedelta(days=730), hoje - timedelta(days=366)),
    ]:
        params_pdm = {
            "codigoPdm": "309",
            "dataVigenciaInicialMin": d_min.isoformat(),
            "dataVigenciaInicialMax": d_max.isoformat(),
            "pagina": 1,
            "tamanhoPagina": 500,
        }
        print(f"\n-> PDM 309 | {nome_j} ({d_min} a {d_max})")
        dados_p, status_p, dt_p, url_p, err_p = medir_get_json(sessao, url_arp, params=params_pdm, timeout=45)
        print(f"   HTTP={status_p} | tempo={dt_p:.2f}s | URL={url_p}")
        if err_p:
            print(f"   Erro/detalhe: {err_p}")
            continue
        if isinstance(dados_p, dict):
            res_p = dados_p.get("resultado") if isinstance(dados_p.get("resultado"), list) else []
            vig = [
                x
                for x in res_p
                if not x.get("itemExcluido") and str(x.get("dataVigenciaFinal") or "")[:10] >= dt_hoje
            ]
            print(
                f"   totalRegistros={dados_p.get('totalRegistros')} | totalPaginas={dados_p.get('totalPaginas')} | "
                f"itens_na_pag={len(res_p)} | vigentes_nesta_pag={len(vig)}"
            )
            if "janela2" in nome_j:
                caminho_j2 = salvar_json("arp_pdm_309_janela2.json", dados_p)
                print(f"   Salvo em: {caminho_j2.name}")
            itens_pdm_vigentes.extend(vig)

    # ------------------------------------------------------------------
    # TESTE 3: Fonte gratuita de coordenadas (lat/lon) por código IBGE
    # ------------------------------------------------------------------
    imprimir_titulo("TESTE 3 — Coordenadas gratuitas por código IBGE dos municípios")

    # 3a: API oficial do IBGE
    url_ibge = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios/3304557"
    print(f"\n-> IBGE API oficial: {url_ibge}")
    dados_ibge, st_ibge, dt_ibge, _, err_ibge = medir_get_json(sessao, url_ibge, timeout=20)
    print(f"   HTTP={st_ibge} | tempo={dt_ibge:.2f}s")
    if err_ibge:
        print(f"   Erro: {err_ibge}")
    elif isinstance(dados_ibge, dict):
        print(f"   Chaves retornadas: {list(dados_ibge.keys())}")
        tem_lat = any("lat" in k.lower() or "coord" in k.lower() for k in dados_ibge.keys())
        print(f"   Contém latitude/coordenadas no topo? {tem_lat}")

    # 3b: CSV público aberto derivado do IBGE
    url_csv = "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv"
    print(f"\n-> CSV público municípios IBGE: {url_csv}")
    t0 = time.perf_counter()
    try:
        r_csv = sessao.get(url_csv, timeout=30)
        dt_csv = time.perf_counter() - t0
        print(f"   HTTP={r_csv.status_code} | tempo={dt_csv:.2f}s | tamanho={len(r_csv.content) / 1024:.1f} KB")
        if r_csv.status_code == 200:
            texto = r_csv.content.decode("utf-8-sig")
            leitor = csv.DictReader(io.StringIO(texto))
            print(f"   Cabeçalho exato: {leitor.fieldnames}")
            total_linhas = 0
            exemplos: dict[str, dict[str, str]] = {}
            for row in leitor:
                total_linhas += 1
                cod = str(row.get("codigo_ibge") or "").strip()
                if cod in ("3304557", "4108304"):
                    exemplos[cod] = row
            print(f"   Total de municípios: {total_linhas}")
            for cod, row in exemplos.items():
                print(f"   Amostra IBGE {cod}: {row}")
        else:
            print(f"   Erro: {r_csv.text[:200]}")
    except Exception as exc:
        print(f"   Erro ao baixar CSV: {exc}")

    # ------------------------------------------------------------------
    # TESTE 4: Latência/sucesso de 3_consultarUnidadesItem com timeout=45s
    # ------------------------------------------------------------------
    imprimir_titulo("TESTE 4 — 3_consultarUnidadesItem (timeout=45s) em 2 itens vigentes")

    candidatos_t4: list[dict[str, Any]] = []
    if dados_7d_ok is not None:
        for x in dados_7d_ok.get("resultado") or []:
            if not x.get("itemExcluido") and str(x.get("dataVigenciaFinal") or "")[:10] >= dt_hoje:
                candidatos_t4.append(x)
                break
    for x in itens_pdm_vigentes:
        if x not in candidatos_t4:
            candidatos_t4.append(x)
            break

    for idx, item in enumerate(candidatos_t4[:2], start=1):
        params_u = {
            "numeroAta": str(item.get("numeroAtaRegistroPreco") or ""),
            "unidadeGerenciadora": str(item.get("codigoUnidadeGerenciadora") or ""),
            "numeroItem": str(item.get("numeroItem") or ""),
        }
        print(f"\n-> Item {idx}: {params_u}")
        dados_u, st_u, dt_u, url_u, err_u = medir_get_json(sessao, url_unid, params=params_u, timeout=45)
        print(f"   HTTP={st_u} | tempo={dt_u:.2f}s | URL={url_u}")
        if err_u:
            print(f"   Erro/timeout: {err_u}")
        elif isinstance(dados_u, dict):
            res_u = dados_u.get("resultado") if isinstance(dados_u.get("resultado"), list) else []
            print(f"   Sucesso! linhas={len(res_u)}")
            if res_u:
                r0 = res_u[0]
                print(
                    f"   saldoAdesoes={r0.get('saldoAdesoes')} | "
                    f"aceitaAdesao={r0.get('aceitaAdesao')} | "
                    f"quantidadeRegistrada={r0.get('quantidadeRegistrada')}"
                )

    print("\n" + "=" * 80)
    print("DIAGNÓSTICO DA FASE 2 CONCLUÍDO.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

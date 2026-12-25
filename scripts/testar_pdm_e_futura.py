"""Validação real na API Compras.gov.br: codigoPdm=309 e janela de vigência futura (+30 dias)."""

from __future__ import annotations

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
    s.headers.update({"Accept": "application/json", "User-Agent": "busca-atas/0.2"})
    return s


def salvar_json(nome: str, dados: Any) -> Path:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    caminho = FIXTURES_DIR / nome
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho


def consultar_json(
    sessao: requests.Session,
    url: str,
    params: dict[str, Any],
    tentativas: int = 3,
    timeout: int = 30,
) -> tuple[Any, int, str]:
    ultimo_erro: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        try:
            r = sessao.get(url, params=params, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
            if r.status_code >= 400:
                raise ValueError(f"HTTP {r.status_code} em {r.url}: {r.text[:400]}")
            return r.json(), r.status_code, r.url
        except ValueError:
            raise
        except Exception as exc:
            ultimo_erro = exc
            if tentativa < tentativas:
                espera = 2 * tentativa
                print(f"  [Aviso] Tentativa {tentativa}/{tentativas} falhou ({exc}). Aguardando {espera}s...")
                time.sleep(espera)
    raise RuntimeError(f"Falha após {tentativas} tentativas: {ultimo_erro}")


def resumir_resultado(dados: Any, hoje: date) -> None:
    if not isinstance(dados, dict):
        print(f"  Tipo inesperado: {type(dados).__name__}")
        return
    resultado = dados.get("resultado") if isinstance(dados.get("resultado"), list) else []
    print(
        f"  totalRegistros={dados.get('totalRegistros')} | totalPaginas={dados.get('totalPaginas')} "
        f"| paginasRestantes={dados.get('paginasRestantes')} | itens_na_pagina={len(resultado)}"
    )
    vigentes = sum(
        1
        for x in resultado
        if not x.get("itemExcluido") and str(x.get("dataVigenciaFinal") or "")[:10] >= hoje.isoformat()
    )
    print(f"  Itens vigentes (fim >= {hoje.isoformat()} e não excluído): {vigentes}")
    if resultado:
        chaves = list(resultado[0].keys())
        print(f"  Chaves do 1º item ({len(chaves)}): {chaves}")
        print("  Amostra (até 3 itens):")
        for item in resultado[:3]:
            print(
                f"    - ata={item.get('numeroAtaRegistroPreco')} | uasg={item.get('codigoUnidadeGerenciadora')} "
                f"| codigoPdm={item.get('codigoPdm')!r} | nomePdm={item.get('nomePdm')!r} "
                f"| codigoItem={item.get('codigoItem')!r} | ini={item.get('dataVigenciaInicial')} "
                f"| fim={item.get('dataVigenciaFinal')} | valor={item.get('valorUnitario')}"
            )


def main() -> int:
    sessao = criar_sessao()
    hoje = date.today()
    dt_ini_j1 = (hoje - timedelta(days=365)).isoformat()
    dt_fim_j1 = hoje.isoformat()
    dt_ini_fut = (hoje + timedelta(days=1)).isoformat()
    dt_fim_fut = (hoje + timedelta(days=30)).isoformat()
    url = f"{BASE_COMPRAS}/modulo-arp/2_consultarARPItem"
    erros: list[str] = []

    print(f"Data de execução: {hoje.isoformat()}")

    # 1. Teste PDM = 309
    print("\n" + "=" * 80)
    print("TESTE 1 — codigoPdm=309 (janela normal 1 ano)")
    print("=" * 80)
    params_pdm = {
        "codigoPdm": "309",
        "dataVigenciaInicialMin": dt_ini_j1,
        "dataVigenciaInicialMax": dt_fim_j1,
        "pagina": 1,
        "tamanhoPagina": 500,
    }
    qtd_pdm_309 = 0
    try:
        dados, status, url_final = consultar_json(sessao, url, params_pdm)
        caminho = salvar_json("arp_pdm_309_janela1.json", dados)
        print(f"  URL: {url_final}")
        print(f"  HTTP: {status} | Salvo em: {caminho.name}")
        resumir_resultado(dados, hoje)
        qtd_pdm_309 = len(dados.get("resultado") or []) if isinstance(dados, dict) else 0
    except Exception as exc:
        msg = f"Teste 1 (codigoPdm=309): {exc}"
        erros.append(msg)
        print(f"  [ERRO] {msg}")

    if qtd_pdm_309 == 0:
        print("\n-> Tentando fallback codigoPdm='00309'")
        params_pdm_pad = dict(params_pdm, codigoPdm="00309")
        try:
            dados_p, status_p, url_p = consultar_json(sessao, url, params_pdm_pad)
            print(f"  URL: {url_p}")
            print(f"  HTTP: {status_p}")
            resumir_resultado(dados_p, hoje)
        except Exception as exc:
            msg = f"Teste 1b (codigoPdm=00309): {exc}"
            erros.append(msg)
            print(f"  [ERRO] {msg}")

    # 2. Teste Janela Futura (+1 a +30 dias) com codigoPdm=309
    print("\n" + "=" * 80)
    print(f"TESTE 2a — Janela futura ({dt_ini_fut} a {dt_fim_fut}) com codigoPdm=309")
    print("=" * 80)
    params_fut_pdm = {
        "codigoPdm": "309",
        "dataVigenciaInicialMin": dt_ini_fut,
        "dataVigenciaInicialMax": dt_fim_fut,
        "pagina": 1,
        "tamanhoPagina": 100,
    }
    try:
        dados_fp, status_fp, url_fp = consultar_json(sessao, url, params_fut_pdm)
        print(f"  URL: {url_fp}")
        print(f"  HTTP: {status_fp}")
        resumir_resultado(dados_fp, hoje)
    except Exception as exc:
        msg = f"Teste 2a (janela futura PDM 309): {exc}"
        erros.append(msg)
        print(f"  [ERRO] {msg}")

    # 3. Teste Janela Futura (+1 a +30 dias) sem filtro de item (tamanhoPagina=10)
    print("\n" + "=" * 80)
    print(f"TESTE 2b — Janela futura ({dt_ini_fut} a {dt_fim_fut}) geral (tamanhoPagina=10)")
    print("=" * 80)
    params_fut_geral = {
        "dataVigenciaInicialMin": dt_ini_fut,
        "dataVigenciaInicialMax": dt_fim_fut,
        "pagina": 1,
        "tamanhoPagina": 10,
    }
    try:
        dados_fg, status_fg, url_fg = consultar_json(sessao, url, params_fut_geral)
        caminho_fg = salvar_json("arp_janela_futura.json", dados_fg)
        print(f"  URL: {url_fg}")
        print(f"  HTTP: {status_fg} | Salvo em: {caminho_fg.name}")
        resumir_resultado(dados_fg, hoje)
    except Exception as exc:
        msg = f"Teste 2b (janela futura geral): {exc}"
        erros.append(msg)
        print(f"  [ERRO] {msg}")

    print("\n" + "=" * 80)
    if erros:
        print(f"FINALIZADO COM {len(erros)} ERRO(S):")
        for e in erros:
            print(f"  - {e}")
        return 1
    print("TODOS OS TESTES DE PDM E JANELA FUTURA RESPONDERAM COM HTTP 200.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

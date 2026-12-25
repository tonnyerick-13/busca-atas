"""Etapa 0: Testa os 5 endpoints reais do Compras.gov.br e PNCP e salva as respostas.

Uso básico:
    .\\.venv\\Scripts\\python.exe scripts\\testar_apis.py

Uso com outros CATMATs:
    .\\.venv\\Scripts\\python.exe scripts\\testar_apis.py 630010 123456 789012
"""

from __future__ import annotations

import argparse
import json
import re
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
BASE_PNCP = "https://pncp.gov.br/api/pncp/v1"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "api_real"
PADRAO_PNCP_COMPRA = re.compile(r"^(\d{14})-\d-(\d+)/(\d{4})$")


def criar_sessao() -> requests.Session:
    sessao = requests.Session()
    sessao.headers.update(
        {
            "Accept": "application/json",
            "User-Agent": "busca-atas/0.1",
        }
    )
    return sessao


def salvar_json(nome_arquivo: str, dados: Any) -> Path:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    caminho = FIXTURES_DIR / nome_arquivo
    caminho.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return caminho


def consultar_json(
    sessao: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
    tentativas: int = 3,
    timeout: int = 30,
) -> tuple[Any, int, str]:
    """Consulta uma URL JSON com repetição em caso de erro de rede/HTTP 5xx/429."""
    ultimo_erro: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        try:
            resposta = sessao.get(url, params=params, timeout=timeout)
            status = resposta.status_code
            url_final = resposta.url

            if status in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {status} temporário em {url_final}: {resposta.text[:300]}")

            if status >= 400:
                raise ValueError(f"HTTP {status} em {url_final}: {resposta.text[:400]}")

            try:
                dados = resposta.json()
            except ValueError as exc:
                raise ValueError(
                    f"Resposta não é JSON válido em {url_final} (HTTP {status}): {resposta.text[:300]}"
                ) from exc

            return dados, status, url_final
        except ValueError:
            # Erros 4xx (exceto 429) ou JSON inválido não melhoram insistindo
            raise
        except Exception as exc:
            ultimo_erro = exc
            if tentativa < tentativas:
                espera = 2 * tentativa
                print(f"  [Aviso] Tentativa {tentativa}/{tentativas} falhou ({exc}). Aguardando {espera}s...")
                time.sleep(espera)

    raise RuntimeError(f"Falha após {tentativas} tentativas: {ultimo_erro}")


def normalizar_numero_item(valor: Any) -> str:
    texto = str(valor or "").strip()
    return texto.lstrip("0") or "0"


def normalizar_cnpj(valor: Any) -> tuple[str, bool]:
    bruto = str(valor or "").strip()
    digitos = re.sub(r"\D", "", bruto)
    precisou_normalizar = bruto != digitos or len(digitos) != 14
    if digitos and len(digitos) < 14:
        digitos = digitos.zfill(14)
    return digitos, precisou_normalizar


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Testa os 5 endpoints reais (Compras.gov.br e PNCP) e salva fixtures JSON."
    )
    parser.add_argument(
        "catmats",
        nargs="*",
        default=["630010"],
        help="Um ou mais códigos CATMAT para testar (padrão: 630010).",
    )
    parser.add_argument("--ata", default="00022/2025", help="Número da ata de exemplo.")
    parser.add_argument("--uasg", default="153167", help="UASG gerenciadora de exemplo.")
    parser.add_argument("--item", default="00039", help="Número do item de exemplo.")
    return parser.parse_args()


def imprimir_titulo(texto: str) -> None:
    print()
    print("=" * 80)
    print(texto)
    print("=" * 80)


def main() -> int:
    args = parse_args()
    hoje = date.today()
    sessao = criar_sessao()
    erros: list[str] = []

    print(f"Data de execução: {hoje.isoformat()}")
    print(f"CATMATs: {', '.join(args.catmats)}")
    print(f"Exemplo alvo: ata={args.ata}, uasg={args.uasg}, item={args.item}")
    print(f"Pasta das respostas salvas: {FIXTURES_DIR}")

    janelas = [
        ("janela1", hoje - timedelta(days=365), hoje),
        ("janela2", hoje - timedelta(days=730), hoje - timedelta(days=366)),
    ]

    # ------------------------------------------------------------------
    # ENDPOINT 1: /modulo-arp/2_consultarARPItem
    # ------------------------------------------------------------------
    imprimir_titulo("ENDPOINT 1 — Itens de ata (/modulo-arp/2_consultarARPItem)")
    todos_itens: list[dict[str, Any]] = []
    item_exemplo_encontrado: dict[str, Any] | None = None

    for catmat in args.catmats:
        for nome_janela, dt_min, dt_max in janelas:
            url = f"{BASE_COMPRAS}/modulo-arp/2_consultarARPItem"
            params = {
                "codigoItem": catmat,
                "dataVigenciaInicialMin": dt_min.isoformat(),
                "dataVigenciaInicialMax": dt_max.isoformat(),
                "pagina": 1,
                "tamanhoPagina": 500,
            }
            print(f"\n-> CATMAT {catmat} | {nome_janela} ({dt_min} a {dt_max})")
            try:
                dados, status, url_final = consultar_json(sessao, url, params=params)
                caminho = salvar_json(f"arp_item_{catmat}_{nome_janela}.json", dados)
                resultado = dados.get("resultado") if isinstance(dados, dict) else []
                if not isinstance(resultado, list):
                    resultado = []
                total = dados.get("totalRegistros") if isinstance(dados, dict) else "n/d"
                restantes = dados.get("paginasRestantes") if isinstance(dados, dict) else "n/d"
                print(f"   URL: {url_final}")
                print(f"   HTTP: {status} | totalRegistros={total} | paginasRestantes={restantes} | itens_na_pagina={len(resultado)}")
                print(f"   Chaves topo: {list(dados.keys()) if isinstance(dados, dict) else type(dados).__name__}")
                print(f"   Salvo em: {caminho.name}")

                vigentes = 0
                for item in resultado:
                    dt_fim_str = str(item.get("dataVigenciaFinal") or "")[:10]
                    if dt_fim_str >= hoje.isoformat() and not item.get("itemExcluido"):
                        vigentes += 1
                    if (
                        str(item.get("numeroAtaRegistroPreco") or "").strip() == args.ata
                        and str(item.get("codigoUnidadeGerenciadora") or "").strip() == args.uasg
                        and normalizar_numero_item(item.get("numeroItem")) == normalizar_numero_item(args.item)
                    ):
                        item_exemplo_encontrado = item
                print(f"   Itens vigentes (dataVigenciaFinal >= {hoje.isoformat()} e não excluído): {vigentes}")

                if resultado:
                    print(f"   Chaves do 1º item ({len(resultado[0])} campos): {list(resultado[0].keys())}")
                todos_itens.extend(resultado)
            except Exception as exc:
                msg = f"Endpoint 1 (CATMAT {catmat}, {nome_janela}): {exc}"
                erros.append(msg)
                print(f"   [ERRO] {msg}")

    if item_exemplo_encontrado:
        print("\nItem de exemplo ENCONTRADO no Endpoint 1:")
        print(json.dumps(item_exemplo_encontrado, ensure_ascii=False, indent=2))
    elif todos_itens:
        print(f"\nItem de exemplo ({args.ata} / UASG {args.uasg} / item {args.item}) NÃO encontrado nas janelas consultadas.")
        print("Mostrando o 1º item retornado como referência real:")
        print(json.dumps(todos_itens[0], ensure_ascii=False, indent=2))
    else:
        print("\nNenhum item retornado no Endpoint 1.")

    # ------------------------------------------------------------------
    # ENDPOINT 2: /modulo-arp/3_consultarUnidadesItem
    # ------------------------------------------------------------------
    imprimir_titulo("ENDPOINT 2 — Saldo de adesão (/modulo-arp/3_consultarUnidadesItem)")

    if item_exemplo_encontrado:
        ata_ex = str(item_exemplo_encontrado.get("numeroAtaRegistroPreco"))
        uasg_ex = str(item_exemplo_encontrado.get("codigoUnidadeGerenciadora"))
        item_ex = str(item_exemplo_encontrado.get("numeroItem"))
        ref_ep1 = item_exemplo_encontrado
    else:
        ata_ex = args.ata
        uasg_ex = args.uasg
        item_ex = args.item
        ref_ep1 = None

    alvos_ep2: list[tuple[str, str, str, str, dict[str, Any] | None]] = [
        ("unidades_item_exemplo.json", ata_ex, uasg_ex, item_ex, ref_ep1)
    ]

    # Buscar até 1 item extra distinto (preferindo vigente)
    for cand in todos_itens:
        ata_c = str(cand.get("numeroAtaRegistroPreco") or "").strip()
        uasg_c = str(cand.get("codigoUnidadeGerenciadora") or "").strip()
        item_c = str(cand.get("numeroItem") or "").strip()
        if (ata_c, uasg_c, normalizar_numero_item(item_c)) != (ata_ex, uasg_ex, normalizar_numero_item(item_ex)):
            dt_fim_c = str(cand.get("dataVigenciaFinal") or "")[:10]
            if dt_fim_c >= hoje.isoformat() and not cand.get("itemExcluido"):
                alvos_ep2.append(("unidades_item_extra.json", ata_c, uasg_c, item_c, cand))
                break
    if len(alvos_ep2) == 1:
        for cand in todos_itens:
            ata_c = str(cand.get("numeroAtaRegistroPreco") or "").strip()
            uasg_c = str(cand.get("codigoUnidadeGerenciadora") or "").strip()
            item_c = str(cand.get("numeroItem") or "").strip()
            if (ata_c, uasg_c, normalizar_numero_item(item_c)) != (ata_ex, uasg_ex, normalizar_numero_item(item_ex)):
                alvos_ep2.append(("unidades_item_extra.json", ata_c, uasg_c, item_c, cand))
                break

    for arquivo, ata, uasg, num_item, item_ep1 in alvos_ep2:
        url = f"{BASE_COMPRAS}/modulo-arp/3_consultarUnidadesItem"
        params = {
            "numeroAta": ata,
            "unidadeGerenciadora": uasg,
            "numeroItem": num_item,
        }
        print(f"\n-> ata={ata} | uasg={uasg} | item={num_item}")
        try:
            dados, status, url_final = consultar_json(sessao, url, params=params)
            caminho = salvar_json(arquivo, dados)
            resultado = dados.get("resultado") if isinstance(dados, dict) else []
            if not isinstance(resultado, list):
                resultado = []
            print(f"   URL: {url_final}")
            print(f"   HTTP: {status} | linhas em resultado: {len(resultado)} | salvo em: {caminho.name}")
            if resultado:
                primeiro = resultado[0]
                chaves = list(primeiro.keys())
                print(f"   Chaves reais ({len(chaves)}): {chaves}")
                tem_plural = "saldoAdesoes" in primeiro
                tem_singular = "saldoAdesao" in primeiro
                print(f"   Confirmação campo saldo: saldoAdesoes={tem_plural} | saldoAdesao={tem_singular}")
                for idx, linha in enumerate(resultado[:5], start=1):
                    print(
                        f"   Linha {idx}: codigoUnidade={linha.get('codigoUnidade')} | "
                        f"tipoUnidade={linha.get('tipoUnidade')} | "
                        f"saldoAdesoes={linha.get('saldoAdesoes')} | "
                        f"qtdLimiteAdesao={linha.get('qtdLimiteAdesao')} | "
                        f"aceitaAdesao={linha.get('aceitaAdesao')} | "
                        f"quantidadeRegistrada={linha.get('quantidadeRegistrada')}"
                    )
                if len(resultado) > 5:
                    print(f"   ... ({len(resultado) - 5} linha(s) adicional(is) no arquivo salvo)")
                if item_ep1 is not None:
                    print(
                        f"   Comparação c/ Endpoint 1: quantidadeHomologadaItem={item_ep1.get('quantidadeHomologadaItem')} | "
                        f"maximoAdesao={item_ep1.get('maximoAdesao')}"
                    )
        except Exception as exc:
            msg = f"Endpoint 2 (ata={ata}, uasg={uasg}, item={num_item}): {exc}"
            erros.append(msg)
            print(f"   [ERRO] {msg}")

    # ------------------------------------------------------------------
    # ENDPOINT 3: /modulo-uasg/1_consultarUasg
    # ------------------------------------------------------------------
    imprimir_titulo("ENDPOINT 3 — UASG (/modulo-uasg/1_consultarUasg)")

    uasgs_para_testar: list[str] = [args.uasg]
    outras_uasgs: list[str] = []
    for item in todos_itens:
        u = str(item.get("codigoUnidadeGerenciadora") or "").strip()
        if u and u not in uasgs_para_testar and u not in outras_uasgs:
            outras_uasgs.append(u)

    # Priorizar uma UASG começando com '9' para tentar testar esfera não federal
    uasg_9 = [u for u in outras_uasgs if u.startswith("9")]
    uasg_nao_9 = [u for u in outras_uasgs if not u.startswith("9")]
    if uasg_9:
        uasgs_para_testar.append(uasg_9[0])
    for u in uasg_nao_9 + uasg_9[1:]:
        if len(uasgs_para_testar) >= 3:
            break
        if u not in uasgs_para_testar:
            uasgs_para_testar.append(u)

    cnpjs_encontrados: list[tuple[str, str, bool]] = []  # (uasg, cnpj_14, precisou_norm)

    for uasg in uasgs_para_testar:
        url = f"{BASE_COMPRAS}/modulo-uasg/1_consultarUasg"
        params = {
            "pagina": 1,
            "codigoUasg": uasg,
            "statusUasg": "true",
        }
        print(f"\n-> UASG {uasg}")
        try:
            dados, status, url_final = consultar_json(sessao, url, params=params)
            caminho = salvar_json(f"uasg_{uasg}.json", dados)
            resultado = dados.get("resultado") if isinstance(dados, dict) else []
            if not isinstance(resultado, list):
                resultado = []
            print(f"   URL: {url_final}")
            print(f"   HTTP: {status} | linhas: {len(resultado)} | salvo em: {caminho.name}")
            if resultado:
                reg = resultado[0]
                print(f"   Chaves reais ({len(reg)}): {list(reg.keys())}")
                cnpj_bruto = reg.get("cnpjCpfOrgao")
                cnpj_norm, norm = normalizar_cnpj(cnpj_bruto)
                print(f"   nomeUasg={reg.get('nomeUasg')}")
                print(f"   siglaUf={reg.get('siglaUf')} | nomeMunicipioIbge={reg.get('nomeMunicipioIbge')} | codigoMunicipioIbge={reg.get('codigoMunicipioIbge')}")
                print(f"   cnpjCpfOrgao (bruto)={cnpj_bruto!r} | normalizado={cnpj_norm!r} | precisou_normalizar={norm}")
                if cnpj_norm and all(c[1] != cnpj_norm for c in cnpjs_encontrados):
                    cnpjs_encontrados.append((uasg, cnpj_norm, norm))
        except Exception as exc:
            msg = f"Endpoint 3 (UASG {uasg}): {exc}"
            erros.append(msg)
            print(f"   [ERRO] {msg}")

    # ------------------------------------------------------------------
    # ENDPOINT 4: PNCP esfera do órgão (/api/pncp/v1/orgaos/{cnpj})
    # ------------------------------------------------------------------
    imprimir_titulo("ENDPOINT 4 — Esfera do órgão (PNCP /orgaos/{cnpj})")

    if not cnpjs_encontrados:
        msg = "Endpoint 4: nenhum CNPJ obtido do Endpoint 3 para testar."
        erros.append(msg)
        print(f"   [ERRO] {msg}")

    for uasg, cnpj, norm in cnpjs_encontrados:
        url = f"{BASE_PNCP}/orgaos/{cnpj}"
        print(f"\n-> CNPJ {cnpj} (origem UASG {uasg}, normalizado={norm})")
        try:
            dados, status, url_final = consultar_json(sessao, url)
            caminho = salvar_json(f"pncp_orgao_{cnpj}.json", dados)
            print(f"   URL: {url_final}")
            print(f"   HTTP: {status} | salvo em: {caminho.name}")
            if isinstance(dados, dict):
                print(f"   Chaves reais ({len(dados)}): {list(dados.keys())}")
                print(
                    f"   cnpj={dados.get('cnpj')} | razaoSocial={dados.get('razaoSocial')} | "
                    f"esferaId={dados.get('esferaId')!r} | poderId={dados.get('poderId')!r}"
                )
        except Exception as exc:
            msg = f"Endpoint 4 (CNPJ {cnpj}, UASG {uasg}): {exc}"
            erros.append(msg)
            print(f"   [ERRO] {msg}")

    # ------------------------------------------------------------------
    # ENDPOINT 5: PNCP fornecedor reserva (/orgaos/{cnpj}/compras/{ano}/{seq}/itens/{item}/resultados)
    # ------------------------------------------------------------------
    imprimir_titulo("ENDPOINT 5 — Fornecedor reserva (PNCP /compras/.../itens/.../resultados)")

    alvo_ep5: dict[str, Any] | None = None
    motivo_ep5 = ""
    # Preferir item com niFornecedor nulo/vazio e numeroControlePncpCompra válido
    for item in todos_itens:
        ni = item.get("niFornecedor")
        controle = str(item.get("numeroControlePncpCompra") or "").strip()
        if not ni and PADRAO_PNCP_COMPRA.match(controle):
            alvo_ep5 = item
            motivo_ep5 = "item com niFornecedor nulo/vazio"
            break

    if alvo_ep5 is None and item_exemplo_encontrado:
        controle = str(item_exemplo_encontrado.get("numeroControlePncpCompra") or "").strip()
        if PADRAO_PNCP_COMPRA.match(controle):
            alvo_ep5 = item_exemplo_encontrado
            motivo_ep5 = "item de exemplo (niFornecedor já estava preenchido)"

    if alvo_ep5 is None:
        for item in todos_itens:
            controle = str(item.get("numeroControlePncpCompra") or "").strip()
            if PADRAO_PNCP_COMPRA.match(controle):
                alvo_ep5 = item
                motivo_ep5 = "1º item com numeroControlePncpCompra válido (niFornecedor preenchido)"
                break

    if alvo_ep5 is None:
        msg = "Endpoint 5: nenhum item com numeroControlePncpCompra válido encontrado para testar."
        erros.append(msg)
        print(f"   [ERRO] {msg}")
    else:
        controle = str(alvo_ep5.get("numeroControlePncpCompra")).strip()
        m = PADRAO_PNCP_COMPRA.match(controle)
        assert m is not None
        cnpj_compra, seq_str, ano_str = m.group(1), m.group(2), m.group(3)
        seq_int = int(seq_str)
        item_int = int(normalizar_numero_item(alvo_ep5.get("numeroItem")))
        url = f"{BASE_PNCP}/orgaos/{cnpj_compra}/compras/{ano_str}/{seq_int}/itens/{item_int}/resultados"
        print(f"\n-> Motivo da escolha: {motivo_ep5}")
        print(f"   ata={alvo_ep5.get('numeroAtaRegistroPreco')} | uasg={alvo_ep5.get('codigoUnidadeGerenciadora')} | item={alvo_ep5.get('numeroItem')}")
        print(f"   numeroControlePncpCompra={controle}")
        print(f"   niFornecedor no Endpoint 1={alvo_ep5.get('niFornecedor')!r}")
        try:
            dados, status, url_final = consultar_json(sessao, url)
            caminho = salvar_json("pncp_resultados_exemplo.json", dados)
            print(f"   URL: {url_final}")
            print(f"   HTTP: {status} | salvo em: {caminho.name}")
            if isinstance(dados, list):
                print(f"   Quantidade de resultados: {len(dados)}")
                if dados:
                    r0 = dados[0]
                    print(f"   Chaves reais ({len(r0)}): {list(r0.keys())}")
                    print(
                        f"   niFornecedor={r0.get('niFornecedor')!r} | "
                        f"nomeRazaoSocialFornecedor={r0.get('nomeRazaoSocialFornecedor')!r} | "
                        f"valorUnitarioHomologado={r0.get('valorUnitarioHomologado')!r} | "
                        f"quantidadeHomologada={r0.get('quantidadeHomologada')!r}"
                    )
            else:
                print(f"   Tipo inesperado da resposta: {type(dados).__name__}")
        except Exception as exc:
            msg = f"Endpoint 5 ({url}): {exc}"
            erros.append(msg)
            print(f"   [ERRO] {msg}")

    # ------------------------------------------------------------------
    # RESUMO FINAL
    # ------------------------------------------------------------------
    imprimir_titulo("RESUMO FINAL")
    if erros:
        print(f"BUSCA INCOMPLETA — {len(erros)} erro(s) encontrado(s):")
        for e in erros:
            print(f"  - {e}")
        return 1

    print("Todos os 5 endpoints responderam com sucesso.")
    print(f"Respostas brutas salvas em: {FIXTURES_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

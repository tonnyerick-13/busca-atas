"""Baixa os dados leves offline da Fase 2: municípios IBGE (381 KB) e catálogo de PDMs (~15 mil)."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.catalogo_pdm import CatalogoPDM

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

COMMIT_MUNICIPIOS_CSV = "975a51d6f2e7a9ee22a734a42ebd624263812f0c"
SHA256_MUNICIPIOS_CSV = "22bd03d004361329f69ddfa3f6c99cd53012aa53972a172e10b141288ad0b1fe"
MAX_BYTES_MUNICIPIOS_CSV = 2 * 1024 * 1024
URL_MUNICIPIOS_CSV = (
    f"https://raw.githubusercontent.com/kelvins/municipios-brasileiros/"
    f"{COMMIT_MUNICIPIOS_CSV}/csv/municipios.csv"
)
CAMINHO_MUNICIPIOS_CSV = ROOT_DIR / "data" / "municipios_ibge.csv"


def baixar_municipios(forcar: bool = False) -> None:
    if CAMINHO_MUNICIPIOS_CSV.exists() and not forcar:
        print(f"[OK] {CAMINHO_MUNICIPIOS_CSV.name} já existe ({CAMINHO_MUNICIPIOS_CSV.stat().st_size / 1024:.1f} KB).")
        return
    print(f"Baixando municípios do IBGE de {URL_MUNICIPIOS_CSV}...")
    r = requests.get(URL_MUNICIPIOS_CSV, timeout=30)
    r.raise_for_status()
    if len(r.content) > MAX_BYTES_MUNICIPIOS_CSV:
        raise ValueError("Arquivo municipios.csv excedeu o tamanho máximo permitido (2 MB).")
    sha_obtido = hashlib.sha256(r.content).hexdigest()
    if sha_obtido != SHA256_MUNICIPIOS_CSV:
        raise ValueError(
            f"Falha na verificação de integridade SHA-256 de municipios.csv "
            f"(esperado {SHA256_MUNICIPIOS_CSV[:12]}..., recebido {sha_obtido[:12]}...)."
        )
    CAMINHO_MUNICIPIOS_CSV.parent.mkdir(parents=True, exist_ok=True)
    CAMINHO_MUNICIPIOS_CSV.write_bytes(r.content)
    print(f"[OK] Salvo e verificado (SHA-256) em {CAMINHO_MUNICIPIOS_CSV} ({len(r.content) / 1024:.1f} KB).")


def sincronizar_pdms(forcar: bool = False) -> int:
    cat = CatalogoPDM()
    stats = cat.estatisticas()
    if stats["total"] > 0 and not stats["incompleto"] and not forcar:
        print(f"[OK] Catálogo PDM já possui {stats['total']} registros (atualizado em {stats['atualizado_em']}).")
        return 0
    print("Sincronizando catálogo oficial de PDMs ativos (Compras.gov.br)...")

    def progresso(frac: float, msg: str) -> None:
        if int(frac * 100) % 20 == 0 or frac >= 0.99:
            print(f"  [{int(frac * 100):3d}%] {msg}")

    res = cat.sincronizar(on_progress=progresso)
    print(
        f"[OK] {res['total_no_banco']} PDMs no banco local "
        f"({res['paginas_baixadas']} página(s) baixada(s))."
    )
    if res["erros"]:
        print(f"[AVISO] Sincronização INCOMPLETA — {len(res['erros'])} erro(s):")
        for e in res["erros"]:
            print(f"  - {e}")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--forcar", action="store_true", help="Rebaixa ambos os arquivos.")
    args = parser.parse_args()
    baixar_municipios(forcar=args.forcar)
    return sincronizar_pdms(forcar=args.forcar)


if __name__ == "__main__":
    sys.exit(main())

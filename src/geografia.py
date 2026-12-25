"""Módulo geográfico offline (100% gratuito) usando municípios do IBGE com fallback para capitais."""

from __future__ import annotations

import csv
import math
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

CAMINHO_MUNICIPIOS_CSV = Path(__file__).resolve().parent.parent / "data" / "municipios_ibge.csv"

UFS_BRASIL: list[str] = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO",
    "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
    "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]

CODIGO_UF_IBGE_PARA_SIGLA: dict[str, str] = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA",
    "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
    "41": "PR", "42": "SC", "43": "RS",
    "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

COORDENADAS_CAPITAIS: dict[str, tuple[float, float]] = {
    "AC": (-9.9754, -67.8249),
    "AL": (-9.6658, -35.7350),
    "AM": (-3.1190, -60.0217),
    "AP": (0.0349, -51.0694),
    "BA": (-12.9714, -38.5014),
    "CE": (-3.7319, -38.5267),
    "DF": (-15.7942, -47.8822),
    "ES": (-20.3155, -40.3128),
    "GO": (-16.6869, -49.2648),
    "MA": (-2.5307, -44.3068),
    "MG": (-19.9167, -43.9345),
    "MS": (-20.4697, -54.6201),
    "MT": (-15.6014, -56.0979),
    "PA": (-1.4558, -48.4902),
    "PB": (-7.1195, -34.8450),
    "PE": (-8.0476, -34.8770),
    "PI": (-5.0920, -42.8038),
    "PR": (-25.4284, -49.2733),
    "RJ": (-22.9068, -43.1729),
    "RN": (-5.7945, -35.2110),
    "RO": (-8.7612, -63.9039),
    "RR": (2.8235, -60.6758),
    "RS": (-30.0346, -51.2177),
    "SC": (-27.5954, -48.5480),
    "SE": (-10.9472, -37.0731),
    "SP": (-23.5505, -46.6333),
    "TO": (-10.1840, -48.3336),
}

FRONTEIRAS_UF: dict[str, set[str]] = {
    "AC": {"AM", "RO"},
    "AL": {"BA", "PE", "SE"},
    "AM": {"AC", "MT", "PA", "RO", "RR"},
    "AP": {"PA"},
    "BA": {"AL", "ES", "GO", "MG", "PE", "PI", "SE", "TO"},
    "CE": {"PB", "PE", "PI", "RN"},
    "DF": {"GO", "MG"},
    "ES": {"BA", "MG", "RJ"},
    "GO": {"BA", "DF", "MG", "MS", "MT", "TO"},
    "MA": {"PA", "PI", "TO"},
    "MG": {"BA", "DF", "ES", "GO", "MS", "RJ", "SP"},
    "MS": {"GO", "MG", "MT", "PR", "SP"},
    "MT": {"AM", "GO", "MS", "PA", "RO", "TO"},
    "PA": {"AM", "AP", "MA", "MT", "RR", "TO"},
    "PB": {"CE", "PE", "RN"},
    "PE": {"AL", "BA", "CE", "PB", "PI"},
    "PI": {"BA", "CE", "MA", "PE", "TO"},
    "PR": {"MS", "SC", "SP"},
    "RJ": {"ES", "MG", "SP"},
    "RN": {"CE", "PB"},
    "RO": {"AC", "AM", "MT"},
    "RR": {"AM", "PA"},
    "RS": {"SC"},
    "SC": {"PR", "RS"},
    "SE": {"AL", "BA"},
    "SP": {"MG", "MS", "PR", "RJ"},
    "TO": {"BA", "GO", "MA", "MT", "PA", "PI"},
}


def _normalizar_nome_municipio(nome: Any) -> str:
    texto = str(nome or "").strip().lower()
    if not texto or texto == "conferir":
        return ""
    decomposto = unicodedata.normalize("NFD", texto)
    return " ".join("".join(ch for ch in decomposto if unicodedata.category(ch) != "Mn").split())


def _normalizar_uf(uf: Any) -> str:
    texto = str(uf or "").strip().upper()
    return texto if texto in COORDENADAS_CAPITAIS else ""


def _normalizar_ibge(codigo: Any) -> str:
    texto = str(codigo or "").strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto if texto.isdigit() and texto != "0" else ""


@lru_cache(maxsize=1)
def _carregar_municipios_ibge() -> tuple[
    dict[str, tuple[float, float, str, str]],
    dict[tuple[str, str], tuple[float, float, str, str]],
]:
    por_codigo: dict[str, tuple[float, float, str, str]] = {}
    por_nome_uf: dict[tuple[str, str], tuple[float, float, str, str]] = {}
    if not CAMINHO_MUNICIPIOS_CSV.exists():
        return por_codigo, por_nome_uf

    with CAMINHO_MUNICIPIOS_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        for row in leitor:
            cod = _normalizar_ibge(row.get("codigo_ibge"))
            uf = CODIGO_UF_IBGE_PARA_SIGLA.get(str(row.get("codigo_uf") or "").strip(), "")
            nome = str(row.get("nome") or "").strip()
            try:
                lat = float(row["latitude"])
                lon = float(row["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            if not cod or not uf:
                continue
            info = (lat, lon, nome, uf)
            por_codigo[cod] = info
            nome_norm = _normalizar_nome_municipio(nome)
            if nome_norm:
                por_nome_uf[(nome_norm, uf)] = info
    return por_codigo, por_nome_uf


def obter_coordenada_municipio(
    uf: str | None,
    codigo_ibge: int | str | None = None,
    nome_municipio: str | None = None,
) -> tuple[tuple[float, float] | None, bool]:
    """Retorna ((lat, lon), eh_exato_municipio) com fallback para a capital da UF."""
    por_codigo, por_nome_uf = _carregar_municipios_ibge()

    cod = _normalizar_ibge(codigo_ibge)
    if cod and cod in por_codigo:
        lat, lon, _, _ = por_codigo[cod]
        return (lat, lon), True

    uf_norm = _normalizar_uf(uf)
    nome_norm = _normalizar_nome_municipio(nome_municipio)
    if nome_norm and uf_norm and (nome_norm, uf_norm) in por_nome_uf:
        lat, lon, _, _ = por_nome_uf[(nome_norm, uf_norm)]
        return (lat, lon), True

    if uf_norm in COORDENADAS_CAPITAIS:
        return COORDENADAS_CAPITAIS[uf_norm], False

    return None, False


def distancia_haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcula distância aproximada em linha reta (km) entre duas coordenadas."""
    raio_terra_km = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)

    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return raio_terra_km * c


def calcular_proximidade(
    uf_carona: str | None,
    municipio_ibge_carona: int | str | None,
    uf_gerenciador: str | None,
    municipio_ibge_gerenciador: int | str | None,
    *,
    nome_municipio_carona: str | None = None,
    nome_municipio_gerenciador: str | None = None,
) -> dict[str, Any]:
    """Classifica a proximidade usando municípios reais do IBGE (fallback para capitais)."""
    uf_c = _normalizar_uf(uf_carona)
    if not uf_c:
        return {
            "rotulo": "Informe sua UF",
            "nivel_proximidade": 4,
            "distancia_km": None,
            "nota_proximidade": None,
            "precisao": "indefinida",
        }

    uf_g = _normalizar_uf(uf_gerenciador)
    if not uf_g:
        return {
            "rotulo": "conferir",
            "nivel_proximidade": 4,
            "distancia_km": None,
            "nota_proximidade": None,
            "precisao": "indefinida",
        }

    ibge_c = _normalizar_ibge(municipio_ibge_carona)
    ibge_g = _normalizar_ibge(municipio_ibge_gerenciador)
    nome_c_norm = _normalizar_nome_municipio(nome_municipio_carona)
    nome_g_norm = _normalizar_nome_municipio(nome_municipio_gerenciador)

    por_codigo, _ = _carregar_municipios_ibge()
    if not nome_c_norm and ibge_c and ibge_c in por_codigo:
        nome_c_norm = _normalizar_nome_municipio(por_codigo[ibge_c][2])
    if not nome_g_norm and ibge_g and ibge_g in por_codigo:
        nome_g_norm = _normalizar_nome_municipio(por_codigo[ibge_g][2])

    mesmo_mun = (ibge_c and ibge_g and ibge_c == ibge_g) or (
        uf_c == uf_g and nome_c_norm and nome_g_norm and nome_c_norm == nome_g_norm
    )
    if mesmo_mun:
        return {
            "rotulo": "Mesmo município",
            "nivel_proximidade": 0,
            "distancia_km": 0.0,
            "nota_proximidade": 100.0,
            "precisao": "municipio",
        }

    coord_c, exato_c = obter_coordenada_municipio(uf_c, ibge_c, nome_municipio_carona)
    coord_g, exato_g = obter_coordenada_municipio(uf_g, ibge_g, nome_municipio_gerenciador)
    precisao = "municipio" if (exato_c and exato_g) else "capital"

    if uf_c == uf_g:
        if exato_c and exato_g and coord_c and coord_g:
            dist_km = round(distancia_haversine_km(coord_c[0], coord_c[1], coord_g[0], coord_g[1]), 0)
            nota = round(max(72.0, min(95.0, 95.0 - (dist_km / 1200.0) * 23.0)), 1)
            return {
                "rotulo": f"Mesma UF (~{int(dist_km)} km)",
                "nivel_proximidade": 1,
                "distancia_km": dist_km,
                "nota_proximidade": nota,
                "precisao": "municipio",
            }
        return {
            "rotulo": f"Mesma UF ({uf_g})",
            "nivel_proximidade": 1,
            "distancia_km": None,
            "nota_proximidade": 80.0,
            "precisao": "uf",
        }

    if coord_c and coord_g:
        dist_km = round(distancia_haversine_km(coord_c[0], coord_c[1], coord_g[0], coord_g[1]), 0)
    else:
        lat1, lon1 = COORDENADAS_CAPITAIS[uf_c]
        lat2, lon2 = COORDENADAS_CAPITAIS[uf_g]
        dist_km = round(distancia_haversine_km(lat1, lon1, lat2, lon2), 0)

    if uf_g in FRONTEIRAS_UF.get(uf_c, set()):
        nota = round(max(45.0, min(65.0, 65.0 - (dist_km / 2500.0) * 20.0)), 1)
        return {
            "rotulo": f"Estado vizinho (~{int(dist_km)} km)",
            "nivel_proximidade": 2,
            "distancia_km": dist_km,
            "nota_proximidade": nota,
            "precisao": precisao,
        }

    nota = round(max(5.0, min(44.0, 44.0 - (dist_km / 4000.0) * 39.0)), 1)
    return {
        "rotulo": f"Outro estado (~{int(dist_km)} km)",
        "nivel_proximidade": 3,
        "distancia_km": dist_km,
        "nota_proximidade": nota,
        "precisao": precisao,
    }

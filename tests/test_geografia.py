"""Testes do módulo geográfico offline."""

from __future__ import annotations

from src.geografia import (
    COORDENADAS_CAPITAIS,
    FRONTEIRAS_UF,
    UFS_BRASIL,
    calcular_proximidade,
    distancia_haversine_km,
)


def test_capitais_e_fronteiras_sao_completas_e_simetricas():
    assert len(UFS_BRASIL) == 27
    assert set(COORDENADAS_CAPITAIS.keys()) == set(UFS_BRASIL)
    assert set(FRONTEIRAS_UF.keys()) == set(UFS_BRASIL)
    for uf, vizinhos in FRONTEIRAS_UF.items():
        assert uf not in vizinhos
        for v in vizinhos:
            assert uf in FRONTEIRAS_UF[v], f"Assimetria: {uf} <-> {v}"


def test_distancia_haversine_razoavel():
    # Rio de Janeiro <-> São Paulo (~358 km em linha reta)
    dist = distancia_haversine_km(*COORDENADAS_CAPITAIS["RJ"], *COORDENADAS_CAPITAIS["SP"])
    assert 330 < dist < 390


def test_calcular_proximidade_todos_os_niveis():
    p_sem_uf = calcular_proximidade(None, None, "RJ", 3304557)
    assert p_sem_uf["rotulo"] == "Informe sua UF"
    assert p_sem_uf["nivel_proximidade"] == 4
    assert p_sem_uf["nota_proximidade"] is None

    p_sem_ger = calcular_proximidade("RJ", 3304557, "conferir", None)
    assert p_sem_ger["rotulo"] == "conferir"
    assert p_sem_ger["nota_proximidade"] is None

    p_mun = calcular_proximidade("RJ", 3304557, "RJ", 3304557)
    assert p_mun["rotulo"] == "Mesmo município"
    assert p_mun["nivel_proximidade"] == 0
    assert p_mun["nota_proximidade"] == 100.0

    p_uf = calcular_proximidade("RJ", 3304557, "RJ", 3303302)
    # Com municípios IBGE offline carregados, Rio <-> Niterói dá ~10-15 km
    assert p_uf["nivel_proximidade"] == 1
    assert p_uf["rotulo"].startswith("Mesma UF (~")
    assert p_uf["distancia_km"] is not None and 5 <= p_uf["distancia_km"] <= 25
    assert 90.0 <= p_uf["nota_proximidade"] <= 95.0

    # Rio <-> Barra Mansa (~100-130 km, dentro da mesma UF)
    p_bm = calcular_proximidade("RJ", 3304557, "RJ", None, nome_municipio_gerenciador="BARRA MANSA")
    assert p_bm["nivel_proximidade"] == 1
    assert p_bm["distancia_km"] is not None and 90 <= p_bm["distancia_km"] <= 140
    assert p_bm["nota_proximidade"] < p_uf["nota_proximidade"]

    # Sem município do carona (só UF): fallback gracioso
    p_so_uf = calcular_proximidade("RJ", None, "RJ", 3303302)
    assert p_so_uf["rotulo"] == "Mesma UF (RJ)"
    assert p_so_uf["nota_proximidade"] == 80.0

    # Match por nome sem acento (ex.: vindo da Receita Federal)
    p_nome = calcular_proximidade("PR", 4108304, "PR", None, nome_municipio_gerenciador="SAO MIGUEL DO IGUACU")
    assert p_nome["nivel_proximidade"] == 1
    assert p_nome["distancia_km"] is not None and 20 <= p_nome["distancia_km"] <= 60

    p_viz = calcular_proximidade("RJ", 3304557, "MG", 3106200)
    assert p_viz["rotulo"].startswith("Estado vizinho (~")
    assert p_viz["nivel_proximidade"] == 2
    assert 45.0 <= p_viz["nota_proximidade"] <= 65.0

    p_longe = calcular_proximidade("RJ", 3304557, "AM", 1302603)
    assert p_longe["rotulo"].startswith("Outro estado (~")
    assert p_longe["nivel_proximidade"] == 3
    assert 5.0 <= p_longe["nota_proximidade"] <= 44.0

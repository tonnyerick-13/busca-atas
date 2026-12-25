"""Testes do cache local em SQLite."""

from __future__ import annotations

import time
from pathlib import Path

from src.cache import CacheSQLite


def test_cache_hit_expiracao_e_limpeza(tmp_path: Path):
    cache = CacheSQLite(tmp_path / "teste_cache.db")
    assert cache.estatisticas()["total_registros"] == 0
    assert cache.obter("k1", ttl_segundos=60) is None

    cache.salvar("k1", "https://exemplo.gov.br/api", {"ok": True, "itens": [1, 2]})
    assert cache.estatisticas()["total_registros"] == 1
    assert cache.obter("k1", ttl_segundos=60) == {"ok": True, "itens": [1, 2]}

    time.sleep(0.05)
    assert cache.obter("k1", ttl_segundos=0) is None

    removidos = cache.limpar()
    assert removidos == 1
    assert cache.estatisticas()["total_registros"] == 0

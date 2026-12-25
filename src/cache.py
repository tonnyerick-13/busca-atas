"""Cache local em SQLite (thread-safe, WAL) para respostas HTTP válidas."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

CAMINHO_CACHE_PADRAO = Path(__file__).resolve().parent.parent / "cache" / "api_cache.db"


class CacheSQLite:
    """Armazena respostas JSON bem-sucedidas (HTTP 200) com validade por TTL."""

    def __init__(self, db_path: Path | str = CAMINHO_CACHE_PADRAO) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=20, check_same_thread=False)

    def _inicializar(self) -> None:
        with self._lock:
            with self._conectar() as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS http_cache (
                        cache_key TEXT PRIMARY KEY,
                        url TEXT NOT NULL,
                        response_json TEXT NOT NULL,
                        fetched_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS rate_limit_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        service TEXT NOT NULL,
                        called_at REAL NOT NULL
                    )
                    """
                )
                conn.commit()

    def obter(self, chave: str, ttl_segundos: int) -> Any | None:
        """Retorna o JSON salvo se existir e ainda estiver dentro do TTL."""
        agora = time.time()
        with self._lock:
            with self._conectar() as conn:
                row = conn.execute(
                    "SELECT response_json, fetched_at FROM http_cache WHERE cache_key = ?",
                    (chave,),
                ).fetchone()
        if row is None:
            return None
        response_json, fetched_at = row
        if agora - float(fetched_at) > ttl_segundos:
            return None
        return json.loads(response_json)

    def salvar(self, chave: str, url: str, dados: Any) -> None:
        """Salva ou atualiza uma resposta válida no cache."""
        agora = time.time()
        serializado = json.dumps(dados, ensure_ascii=False)
        with self._lock:
            with self._conectar() as conn:
                conn.execute(
                    """
                    INSERT INTO http_cache (cache_key, url, response_json, fetched_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        url = excluded.url,
                        response_json = excluded.response_json,
                        fetched_at = excluded.fetched_at
                    """,
                    (chave, url, serializado, agora),
                )
                conn.commit()

    def limpar(self) -> int:
        """Apaga todas as entradas do cache e retorna a quantidade removida."""
        with self._lock:
            with self._conectar() as conn:
                cursor = conn.execute("DELETE FROM http_cache")
                conn.commit()
                return int(cursor.rowcount or 0)

    def estatisticas(self) -> dict[str, int]:
        """Retorna métricas simples do cache local."""
        with self._lock:
            with self._conectar() as conn:
                total = conn.execute("SELECT COUNT(*) FROM http_cache").fetchone()[0]
        return {"total_registros": int(total)}

    def registrar_chamada_rate_limit(self, service: str) -> None:
        """Registra o instante de uma chamada externa sujeita a limite por minuto."""
        agora = time.time()
        with self._lock:
            with self._conectar() as conn:
                conn.execute(
                    "INSERT INTO rate_limit_log (service, called_at) VALUES (?, ?)",
                    (service, agora),
                )
                conn.commit()

    def consultar_slots_rate_limit(
        self,
        service: str,
        limite: int,
        janela_segundos: int,
    ) -> tuple[int, int]:
        """Retorna (slots_disponiveis, segundos_para_liberar) dentro da janela móvel."""
        agora = time.time()
        corte = agora - janela_segundos
        with self._lock:
            with self._conectar() as conn:
                conn.execute(
                    "DELETE FROM rate_limit_log WHERE service = ? AND called_at <= ?",
                    (service, corte),
                )
                rows = conn.execute(
                    "SELECT called_at FROM rate_limit_log WHERE service = ? ORDER BY called_at ASC",
                    (service,),
                ).fetchall()
                conn.commit()

        usados = len(rows)
        disponiveis = max(0, limite - usados)
        if disponiveis > 0 or not rows:
            return disponiveis, 0
        mais_antiga = float(rows[0][0])
        espera = max(1, int(round((mais_antiga + janela_segundos) - agora)))
        return 0, espera

"""Catálogo local leve de PDMs oficiais (Compras.gov.br) para busca por nome do produto."""

from __future__ import annotations

import sqlite3
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import requests

CAMINHO_CATALOGO_PDM = Path(__file__).resolve().parent.parent / "data" / "catalogo_pdm.db"
URL_PDM_MATERIAL = "https://dadosabertos.compras.gov.br/modulo-material/3_consultarPdmMaterial"
MAX_PAGINAS_PDM = 100

ProgressCallback = Callable[[float, str], None]


def _normalizar(texto: str | None) -> str:
    if not texto:
        return ""
    decomposto = unicodedata.normalize("NFD", str(texto).lower())
    return "".join(ch for ch in decomposto if unicodedata.category(ch) != "Mn")


class CatalogoPDM:
    """Armazena e pesquisa localmente os ~15 mil PDMs ativos de materiais."""

    def __init__(
        self,
        db_path: Path | str = CAMINHO_CATALOGO_PDM,
        *,
        timeout: int = 25,
        tentativas: int = 3,
        sessao: requests.Session | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.tentativas = tentativas
        self.sessao = sessao or requests.Session()
        self.sessao.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "busca-atas/2.0",
            }
        )
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=20)

    def _inicializar(self) -> None:
        with self._conectar() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pdm_catalogo (
                    codigo_pdm TEXT PRIMARY KEY,
                    nome_pdm TEXT NOT NULL,
                    nome_pdm_norm TEXT NOT NULL,
                    codigo_grupo TEXT,
                    nome_grupo TEXT,
                    nome_grupo_norm TEXT,
                    codigo_classe TEXT,
                    nome_classe TEXT,
                    nome_classe_norm TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pdm_meta (
                    chave TEXT PRIMARY KEY,
                    valor TEXT
                )
                """
            )
            conn.commit()

    def _set_meta(self, conn: sqlite3.Connection, chave: str, valor: str) -> None:
        conn.execute(
            """
            INSERT INTO pdm_meta (chave, valor) VALUES (?, ?)
            ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor
            """,
            (chave, valor),
        )

    def estatisticas(self) -> dict[str, Any]:
        with self._conectar() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM pdm_catalogo").fetchone()[0])
            rows = conn.execute("SELECT chave, valor FROM pdm_meta").fetchall()
        meta = {k: v for k, v in rows}
        return {
            "total": total,
            "atualizado_em": meta.get("atualizado_em"),
            "incompleto": meta.get("incompleto") == "1",
        }

    def _consultar_pagina(self, pagina: int, tamanho_pagina: int = 500) -> dict[str, Any]:
        params = {
            "pagina": pagina,
            "tamanhoPagina": tamanho_pagina,
            "statusPdm": "true",
        }
        ultimo_erro: Exception | None = None
        for tentativa in range(1, self.tentativas + 1):
            try:
                r = self.sessao.get(URL_PDM_MATERIAL, params=params, timeout=self.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"HTTP {r.status_code} temporário")
                if r.status_code >= 400:
                    raise ValueError(f"HTTP {r.status_code}: {r.text[:200]}")
                dados = r.json()
                if not isinstance(dados, dict):
                    raise ValueError("Resposta inesperada da API de PDMs")
                return dados
            except ValueError:
                raise
            except Exception as exc:
                ultimo_erro = exc
                if tentativa < self.tentativas:
                    time.sleep(2.0 * tentativa)
        raise RuntimeError(f"Falha após {self.tentativas} tentativas na pág. {pagina}: {ultimo_erro}")

    def sincronizar(self, on_progress: ProgressCallback | None = None) -> dict[str, Any]:
        """Baixa e salva os PDMs ativos página a página (checkpoint no SQLite)."""
        pagina = 1
        total_salvos = 0
        paginas_baixadas = 0
        erros: list[str] = []

        while pagina <= MAX_PAGINAS_PDM:
            try:
                dados = self._consultar_pagina(pagina, tamanho_pagina=500)
            except Exception as exc:
                erros.append(f"Catálogo PDM (pág. {pagina}): {exc}")
                break

            resultado = dados.get("resultado") if isinstance(dados.get("resultado"), list) else []
            registros: list[tuple[str, ...]] = []
            for row in resultado:
                if not isinstance(row, dict):
                    continue
                cod_pdm = str(row.get("codigoPdm") or "").strip()
                nome_pdm = str(row.get("nomePdm") or "").strip().strip('"')
                if not cod_pdm or not nome_pdm:
                    continue
                cod_grupo = str(row.get("codigoGrupo") or "").strip()
                nome_grupo = str(row.get("nomeGrupo") or "").strip()
                cod_classe = str(row.get("codigoClasse") or "").strip()
                nome_classe = str(row.get("nomeClasse") or "").strip()
                registros.append(
                    (
                        cod_pdm,
                        nome_pdm,
                        _normalizar(nome_pdm),
                        cod_grupo,
                        nome_grupo,
                        _normalizar(nome_grupo),
                        cod_classe,
                        nome_classe,
                        _normalizar(nome_classe),
                    )
                )

            with self._conectar() as conn:
                if registros:
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO pdm_catalogo (
                            codigo_pdm, nome_pdm, nome_pdm_norm,
                            codigo_grupo, nome_grupo, nome_grupo_norm,
                            codigo_classe, nome_classe, nome_classe_norm
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        registros,
                    )
                    total_salvos += len(registros)
                paginas_baixadas += 1
                self._set_meta(conn, "atualizado_em", datetime.now().strftime("%d/%m/%Y %H:%M"))
                self._set_meta(conn, "incompleto", "0")
                conn.commit()

            total_paginas = int(dados.get("totalPaginas") or paginas_baixadas)
            restantes = int(dados.get("paginasRestantes") or 0)
            if on_progress is not None:
                frac = min(1.0, paginas_baixadas / max(1, total_paginas))
                on_progress(frac, f"Baixando catálogo de PDMs... pág. {pagina}/{total_paginas} ({total_salvos} itens)")

            if restantes <= 0:
                break
            if pagina >= MAX_PAGINAS_PDM:
                erros.append(
                    f"Catálogo PDM: limite de segurança de {MAX_PAGINAS_PDM} páginas atingido."
                )
                break
            pagina += 1

        with self._conectar() as conn:
            total_db = int(conn.execute("SELECT COUNT(*) FROM pdm_catalogo").fetchone()[0])
            self._set_meta(conn, "total_registros", str(total_db))
            self._set_meta(conn, "incompleto", "1" if erros else "0")
            conn.commit()

        return {
            "total_salvos": total_salvos,
            "total_no_banco": total_db,
            "paginas_baixadas": paginas_baixadas,
            "erros": erros,
        }

    def buscar(self, termo: str, limite: int = 50) -> list[dict[str, str]]:
        """Busca PDMs por código ou palavras sem acento em nome/grupo/classe."""
        termo_norm = _normalizar(termo).strip()
        if not termo_norm:
            return []
        tokens = [t for t in termo_norm.split() if t]
        if not tokens:
            return []

        clausulas = []
        parametros: list[str] = []
        for token in tokens:
            clausulas.append(
                "(codigo_pdm || ' ' || nome_pdm_norm || ' ' || COALESCE(nome_grupo_norm, '') || ' ' || COALESCE(nome_classe_norm, '')) LIKE ?"
            )
            parametros.append(f"%{token}%")

        sql = f"""
            SELECT codigo_pdm, nome_pdm, nome_pdm_norm, codigo_grupo, nome_grupo, codigo_classe, nome_classe
            FROM pdm_catalogo
            WHERE {' AND '.join(clausulas)}
        """
        with self._conectar() as conn:
            rows = conn.execute(sql, parametros).fetchall()

        resultados: list[tuple[tuple[int, str], dict[str, str]]] = []
        for cod_pdm, nome_pdm, nome_pdm_norm, cod_grupo, nome_grupo, cod_classe, nome_classe in rows:
            if cod_pdm == termo_norm:
                prio = 0
            elif nome_pdm_norm.startswith(termo_norm):
                prio = 1
            elif all(t in nome_pdm_norm for t in tokens):
                prio = 2
            else:
                prio = 3
            resultados.append(
                (
                    (prio, nome_pdm_norm),
                    {
                        "codigo_pdm": cod_pdm,
                        "nome_pdm": nome_pdm,
                        "codigo_grupo": cod_grupo or "",
                        "nome_grupo": nome_grupo or "",
                        "codigo_classe": cod_classe or "",
                        "nome_classe": nome_classe or "",
                    },
                )
            )

        resultados.sort(key=lambda pair: pair[0])
        return [item for _, item in resultados[:limite]]

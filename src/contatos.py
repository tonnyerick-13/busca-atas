"""Consulta de contatos de fornecedores por CNPJ (Receita Federal) com limite seguro."""

from __future__ import annotations

import re
from typing import Any

import requests

from src.cache import CacheSQLite
from src.regras import normalizar_cnpj

TTL_CONTATO_CNPJ = 30 * 24 * 3600    # 30 dias para dados completos (CNPJ.ws)
TTL_CONTATO_FALLBACK = 24 * 3600     # 24 horas para fallback sem e-mail (BrasilAPI)
LIMITE_CNPJ_WS = 3                   # Máximo de 3 novas consultas por janela
JANELA_CNPJ_WS_SEGUNDOS = 65         # Margem de segurança sobre o limite de 60s da API
SERVICO_CNPJ_WS = "publica_cnpj_ws"


def formatar_telefone(ddd: str | None, numero: str | None = None) -> str:
    """Formata telefone brasileiro com DDD (ex.: '(21) 3314-4144')."""
    if numero is None:
        digitos = re.sub(r"\D", "", str(ddd or ""))
        if len(digitos) < 10:
            return ""
        ddd_d, num_d = digitos[:2], digitos[2:]
    else:
        ddd_d = re.sub(r"\D", "", str(ddd or ""))
        num_d = re.sub(r"\D", "", str(numero or ""))
        if not num_d:
            return ""
        if not ddd_d and len(num_d) >= 10:
            ddd_d, num_d = num_d[:2], num_d[2:]

    if len(num_d) == 9:
        num_fmt = f"{num_d[:5]}-{num_d[5:]}"
    elif len(num_d) == 8:
        num_fmt = f"{num_d[:4]}-{num_d[4:]}"
    else:
        num_fmt = num_d

    return f"({ddd_d}) {num_fmt}" if ddd_d else num_fmt


def extrair_contato_cnpj_ws(dados: dict[str, Any]) -> dict[str, str]:
    """Extrai e-mail, telefones e cidade/UF da resposta da publica.cnpj.ws."""
    est = dados.get("estabelecimento") if isinstance(dados.get("estabelecimento"), dict) else {}
    email = str(est.get("email") or "").strip().lower() or "conferir"

    telefones: list[str] = []
    for d_key, t_key in (("ddd1", "telefone1"), ("ddd2", "telefone2")):
        fmt = formatar_telefone(est.get(d_key), est.get(t_key))
        if fmt and fmt not in telefones:
            telefones.append(fmt)
    telefone = " / ".join(telefones) if telefones else "conferir"

    cidade_obj = est.get("cidade") if isinstance(est.get("cidade"), dict) else {}
    estado_obj = est.get("estado") if isinstance(est.get("estado"), dict) else {}
    cidade = str(cidade_obj.get("nome") or "").strip()
    uf = str(estado_obj.get("sigla") or "").strip().upper()
    cidade_uf = f"{cidade}/{uf}" if cidade and uf else (uf or cidade or "conferir")

    return {
        "email": email,
        "telefone": telefone,
        "cidade": cidade,
        "uf": uf,
        "cidade_uf": cidade_uf,
        "fonte": "Receita Federal (CNPJ.ws)",
    }


def extrair_contato_brasilapi(dados: dict[str, Any]) -> dict[str, str]:
    """Extrai telefone e cidade/UF da BrasilAPI (quando CNPJ.ws estiver indisponível)."""
    telefones: list[str] = []
    for chave in ("ddd_telefone_1", "ddd_telefone_2"):
        fmt = formatar_telefone(dados.get(chave))
        if fmt and fmt not in telefones:
            telefones.append(fmt)
    telefone = " / ".join(telefones) if telefones else "conferir"

    cidade = str(dados.get("municipio") or "").strip().title()
    uf = str(dados.get("uf") or "").strip().upper()
    cidade_uf = f"{cidade}/{uf}" if cidade and uf else (uf or cidade or "conferir")

    return {
        "email": "conferir",
        "telefone": telefone,
        "cidade": cidade,
        "uf": uf,
        "cidade_uf": cidade_uf,
        "fonte": "Receita Federal (BrasilAPI — sem e-mail)",
    }


class ConsultorContatos:
    """Consulta contatos de fornecedores respeitando limite de 3 consultas novas/min."""

    def __init__(
        self,
        cache: CacheSQLite | None = None,
        timeout: int = 20,
        sessao: requests.Session | None = None,
    ) -> None:
        self.cache = cache or CacheSQLite()
        self.timeout = timeout
        self.sessao = sessao or requests.Session()
        self.sessao.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "busca-atas/1.2",
            }
        )

    @staticmethod
    def _chave(cnpj: str) -> str:
        return f"contato_cnpj/{cnpj}"

    @staticmethod
    def _chave_fallback(cnpj: str) -> str:
        return f"contato_cnpj_fallback/{cnpj}"

    def obter_do_cache(self, cnpj: str) -> dict[str, str] | None:
        """Lê contato já salvo localmente (0 chamadas de rede)."""
        norm = normalizar_cnpj(cnpj)
        if len(norm) != 14:
            return None
        completo = self.cache.obter(self._chave(norm), TTL_CONTATO_CNPJ)
        if isinstance(completo, dict):
            return completo
        parcial = self.cache.obter(self._chave_fallback(norm), TTL_CONTATO_FALLBACK)
        if isinstance(parcial, dict):
            return parcial
        return None

    def slots_disponiveis_agora(self) -> tuple[int, int]:
        """Retorna (slots_livres, segundos_para_liberar) na janela atual."""
        return self.cache.consultar_slots_rate_limit(
            SERVICO_CNPJ_WS,
            LIMITE_CNPJ_WS,
            JANELA_CNPJ_WS_SEGUNDOS,
        )

    def _consultar_cnpj_ws(self, cnpj: str) -> dict[str, str]:
        url = f"https://publica.cnpj.ws/cnpj/{cnpj}"
        self.cache.registrar_chamada_rate_limit(SERVICO_CNPJ_WS)
        r = self.sessao.get(url, timeout=self.timeout)
        if r.status_code == 429:
            raise RuntimeError("HTTP 429 (limite temporário de 3 consultas/min atingido na CNPJ.ws)")
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code} na CNPJ.ws")
        dados = r.json()
        if not isinstance(dados, dict):
            raise RuntimeError("Resposta inesperada na CNPJ.ws")
        contato = extrair_contato_cnpj_ws(dados)
        self.cache.salvar(self._chave(cnpj), url, contato)
        return contato

    def _consultar_brasilapi(self, cnpj: str) -> dict[str, str]:
        url = f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
        r = self.sessao.get(url, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code} na BrasilAPI")
        dados = r.json()
        if not isinstance(dados, dict):
            raise RuntimeError("Resposta inesperada na BrasilAPI")
        contato = extrair_contato_brasilapi(dados)
        self.cache.salvar(self._chave_fallback(cnpj), url, contato)
        return contato

    def consultar_lote(
        self,
        cnpjs: list[str],
        *,
        usar_cache: bool = True,
    ) -> dict[str, Any]:
        """Consulta CNPJs respeitando cache (30d) e limite móvel (máx. 3 novos/min)."""
        unicos: list[str] = []
        vistos: set[str] = set()
        for raw in cnpjs:
            norm = normalizar_cnpj(raw)
            if len(norm) == 14 and norm not in vistos:
                vistos.add(norm)
                unicos.append(norm)

        contatos: dict[str, dict[str, str]] = {}
        pendentes: list[str] = []
        do_cache = 0
        consultados_agora = 0
        adiados: list[str] = []
        erros: list[str] = []

        for cnpj in unicos:
            if usar_cache:
                salvo = self.obter_do_cache(cnpj)
                if salvo is not None:
                    contatos[cnpj] = salvo
                    do_cache += 1
                    continue
            pendentes.append(cnpj)

        for cnpj in pendentes:
            slots, espera = self.slots_disponiveis_agora()
            if slots <= 0:
                adiados.append(cnpj)
                continue

            try:
                contatos[cnpj] = self._consultar_cnpj_ws(cnpj)
                consultados_agora += 1
            except Exception as exc_ws:
                try:
                    contatos[cnpj] = self._consultar_brasilapi(cnpj)
                    consultados_agora += 1
                    erros.append(
                        f"CNPJ {cnpj}: e-mail indisponível na CNPJ.ws ({exc_ws}); "
                        "telefone obtido pela BrasilAPI (e-mail: conferir)."
                    )
                except Exception as exc_br:
                    erros.append(
                        f"CNPJ {cnpj}: falha ao consultar contato (CNPJ.ws: {exc_ws} | BrasilAPI: {exc_br})."
                    )

        _, segundos_para_liberar = self.slots_disponiveis_agora()
        return {
            "contatos": contatos,
            "do_cache": do_cache,
            "consultados_agora": consultados_agora,
            "adiados_por_limite": adiados,
            "segundos_para_liberar": segundos_para_liberar if adiados else 0,
            "erros": erros,
        }

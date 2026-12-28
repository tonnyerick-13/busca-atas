"""Cliente HTTP para Compras.gov.br e PNCP com cache SQLite, sessões por thread e timeouts calibrados."""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

import requests
from requests.adapters import HTTPAdapter

from src.cache import CacheSQLite
from src.regras import limpar_texto_externo_curto, url_https_segura

BASE_COMPRAS = "https://dadosabertos.compras.gov.br"
BASE_PNCP = "https://pncp.gov.br/api/pncp/v1"
BASE_PNCP_CONSULTA = "https://pncp.gov.br/api/consulta/v1"
MAX_PAGINAS_API = 50
MAX_BYTES_DOWNLOAD_PNCP = 25 * 1024 * 1024  # 25 MB

TTL_ARP_ITEM = 6 * 3600         # 6 horas
TTL_ITENS_PDM = 7 * 24 * 3600   # 7 dias
TTL_UNIDADES_ITEM = 2 * 3600    # 2 horas
TTL_UASG = 7 * 24 * 3600        # 7 dias
TTL_PNCP_ORGAO = 7 * 24 * 3600  # 7 dias
TTL_PNCP_RESULTADOS = 24 * 3600 # 24 horas
TTL_PNCP_DOCS = 24 * 3600       # 24 horas


def _chave_cache(endpoint: str, params: dict[str, Any] | None = None) -> str:
    if not params:
        return endpoint
    ordenado = json.dumps(params, sort_keys=True, ensure_ascii=False)
    return f"{endpoint}?{ordenado}"


class ApiClient:
    """Realiza consultas às APIs governamentais com retry, cache e segurança em threads."""

    def __init__(
        self,
        cache: CacheSQLite | None = None,
        timeout: int | None = None,
        tentativas: int = 2,
        espera_base: float = 1.5,
    ) -> None:
        self.cache = cache or CacheSQLite()
        self.timeout = timeout  # None = usa timeout calibrado por endpoint
        self.tentativas = tentativas
        self.espera_base = espera_base
        self._local = threading.local()

    def _sessao(self) -> requests.Session:
        sessao = getattr(self._local, "sessao", None)
        if sessao is None:
            sessao = requests.Session()
            adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10)
            sessao.mount("https://", adapter)
            sessao.headers.update(
                {
                    "Accept": "application/json",
                    "User-Agent": "busca-atas/2.1",
                }
            )
            self._local.sessao = sessao
        return sessao

    def _resolver_timeout(self, padrao_endpoint: int) -> int:
        if self.timeout is not None:
            return int(self.timeout)
        return padrao_endpoint

    def _get_json(
        self,
        chave: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        ttl: int,
        timeout_endpoint: int = 15,
        tentativas_endpoint: int | None = None,
        espera_endpoint: float | None = None,
        usar_cache: bool = True,
    ) -> Any:
        if not url.startswith("https://"):
            raise ValueError(f"Protocolo inseguro bloqueado: {url}")

        if usar_cache:
            em_cache = self.cache.obter(chave, ttl)
            if em_cache is not None:
                return em_cache

        timeout_ef = self._resolver_timeout(timeout_endpoint)
        tentativas_ef = tentativas_endpoint if tentativas_endpoint is not None else self.tentativas
        espera_ef = espera_endpoint if espera_endpoint is not None else self.espera_base
        sessao = self._sessao()

        ultimo_erro: Exception | None = None
        for tentativa in range(1, tentativas_ef + 1):
            try:
                resposta = sessao.get(url, params=params, timeout=timeout_ef)
                if not str(resposta.url).startswith("https://"):
                    raise ValueError(f"Redirecionamento inseguro bloqueado em {url}")
                status = resposta.status_code

                if status in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"HTTP {status} temporário em {resposta.url}")
                if status >= 400:
                    raise ValueError(f"HTTP {status} em {resposta.url}")

                try:
                    dados = resposta.json()
                except ValueError as exc:
                    raise ValueError(f"Resposta inválida (não JSON) em {resposta.url}") from exc

                self.cache.salvar(chave, resposta.url, dados)
                return dados
            except ValueError:
                raise
            except Exception as exc:
                ultimo_erro = exc
                if tentativa < tentativas_ef:
                    time.sleep(espera_ef * tentativa)

        raise RuntimeError(f"Falha após {tentativas_ef} tentativa(s) em {url}: {ultimo_erro}")

    def consultar_itens_por_pdm(
        self,
        codigo_pdm: str,
        *,
        usar_cache: bool = True,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Lista os códigos CATMAT e descrições de um PDM (endpoint rápido, cache 7 dias)."""
        itens: list[dict[str, Any]] = []
        erros: list[str] = []
        pagina = 1
        url = f"{BASE_COMPRAS}/modulo-material/4_consultarItemMaterial"
        pdm_limpo = str(codigo_pdm).strip()

        while pagina <= MAX_PAGINAS_API:
            params = {
                "codigoPdm": pdm_limpo,
                "statusItem": "true",
                "pagina": pagina,
                "tamanhoPagina": 500,
            }
            chave = _chave_cache("itens_por_pdm", params)
            try:
                dados = self._get_json(
                    chave,
                    url,
                    params=params,
                    ttl=TTL_ITENS_PDM,
                    timeout_endpoint=15,
                    tentativas_endpoint=2,
                    espera_endpoint=1.0,
                    usar_cache=usar_cache,
                )
            except Exception as exc:
                erros.append(f"Catálogo CATMAT do PDM {pdm_limpo} (pág. {pagina}): {exc}")
                break

            resultado = dados.get("resultado") if isinstance(dados, dict) else []
            if isinstance(resultado, list):
                itens.extend(resultado)

            restantes = int((dados.get("paginasRestantes") if isinstance(dados, dict) else 0) or 0)
            if restantes <= 0:
                break
            if pagina >= MAX_PAGINAS_API:
                erros.append(
                    f"Catálogo CATMAT do PDM {pdm_limpo}: limite de segurança de {MAX_PAGINAS_API} páginas atingido."
                )
                break
            pagina += 1

        return itens, erros

    def consultar_arp_itens(
        self,
        catmat: str | None = None,
        dt_min: str = "",
        dt_max: str = "",
        *,
        codigo_pdm: str | None = None,
        usar_cache: bool = True,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Consulta todas as páginas de /modulo-arp/2_consultarARPItem por CATMAT ou PDM."""
        if not catmat and not codigo_pdm:
            raise ValueError("Informe catmat ou codigo_pdm.")

        itens: list[dict[str, Any]] = []
        erros: list[str] = []
        pagina = 1
        url = f"{BASE_COMPRAS}/modulo-arp/2_consultarARPItem"
        rotulo = f"PDM {codigo_pdm}" if codigo_pdm else f"CATMAT {catmat}"

        while pagina <= MAX_PAGINAS_API:
            params: dict[str, Any] = {
                "dataVigenciaInicialMin": dt_min,
                "dataVigenciaInicialMax": dt_max,
                "pagina": pagina,
                "tamanhoPagina": 500,
            }
            if codigo_pdm:
                params["codigoPdm"] = str(codigo_pdm).strip()
            else:
                params["codigoItem"] = str(catmat).strip()

            chave = _chave_cache("arp_item", params)
            try:
                dados = self._get_json(
                    chave,
                    url,
                    params=params,
                    ttl=TTL_ARP_ITEM,
                    timeout_endpoint=20,
                    tentativas_endpoint=2,
                    espera_endpoint=1.5,
                    usar_cache=usar_cache,
                )
            except Exception as exc:
                erros.append(f"{rotulo} ({dt_min} a {dt_max}, pág. {pagina}): {exc}")
                break

            resultado = dados.get("resultado") if isinstance(dados, dict) else []
            if isinstance(resultado, list):
                itens.extend(resultado)

            restantes = int((dados.get("paginasRestantes") if isinstance(dados, dict) else 0) or 0)
            if restantes <= 0:
                break
            if pagina >= MAX_PAGINAS_API:
                erros.append(
                    f"{rotulo} ({dt_min} a {dt_max}): limite de segurança de {MAX_PAGINAS_API} páginas atingido."
                )
                break
            pagina += 1

        return itens, erros

    def consultar_unidades_item(
        self,
        numero_ata: str,
        uasg: str,
        numero_item: str,
        *,
        usar_cache: bool = True,
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        """Consulta saldo de adesão em /modulo-arp/3_consultarUnidadesItem."""
        url = f"{BASE_COMPRAS}/modulo-arp/3_consultarUnidadesItem"
        params = {
            "numeroAta": numero_ata,
            "unidadeGerenciadora": uasg,
            "numeroItem": numero_item,
        }
        chave = _chave_cache("unidades_item", params)
        try:
            dados = self._get_json(
                chave,
                url,
                params=params,
                ttl=TTL_UNIDADES_ITEM,
                timeout_endpoint=15,
                tentativas_endpoint=2,
                espera_endpoint=1.5,
                usar_cache=usar_cache,
            )
            resultado = dados.get("resultado") if isinstance(dados, dict) else None
            if not isinstance(resultado, list):
                return [], None
            return resultado, None
        except Exception as exc:
            return None, f"Saldo/adesão (ata {numero_ata}, UASG {uasg}, item {numero_item}): {exc}"

    def consultar_uasg(
        self,
        codigo_uasg: str,
        *,
        usar_cache: bool = True,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Consulta dados da UASG. Tenta statusUasg=true e, se vazio, sem o filtro."""
        url = f"{BASE_COMPRAS}/modulo-uasg/1_consultarUasg"
        tentativas_params = [
            {"pagina": 1, "codigoUasg": codigo_uasg, "statusUasg": "true"},
            {"pagina": 1, "codigoUasg": codigo_uasg},
        ]
        for params in tentativas_params:
            chave = _chave_cache("uasg", params)
            try:
                dados = self._get_json(
                    chave,
                    url,
                    params=params,
                    ttl=TTL_UASG,
                    timeout_endpoint=12,
                    tentativas_endpoint=2,
                    espera_endpoint=1.0,
                    usar_cache=usar_cache,
                )
                resultado = dados.get("resultado") if isinstance(dados, dict) else []
                if isinstance(resultado, list) and resultado:
                    return resultado[0], None
            except Exception as exc:
                return None, f"UASG {codigo_uasg}: {exc}"
        return None, None

    def consultar_pncp_orgao(
        self,
        cnpj: str,
        *,
        usar_cache: bool = True,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Consulta esferaId e dados do órgão no PNCP."""
        url = f"{BASE_PNCP}/orgaos/{cnpj}"
        chave = _chave_cache(f"pncp_orgao/{cnpj}")
        try:
            dados = self._get_json(
                chave,
                url,
                ttl=TTL_PNCP_ORGAO,
                timeout_endpoint=12,
                tentativas_endpoint=2,
                espera_endpoint=1.0,
                usar_cache=usar_cache,
            )
            if isinstance(dados, dict):
                return dados, None
            return None, None
        except Exception as exc:
            return None, f"Esfera PNCP (CNPJ {cnpj}): {exc}"

    def consultar_pncp_resultados(
        self,
        cnpj: str,
        ano: str,
        sequencial: int,
        numero_item: int,
        *,
        usar_cache: bool = True,
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        """Consulta resultados homologados do item no PNCP (fornecedor reserva)."""
        url = f"{BASE_PNCP}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{numero_item}/resultados"
        chave = _chave_cache(f"pncp_resultados/{cnpj}/{ano}/{sequencial}/{numero_item}")
        try:
            dados = self._get_json(
                chave,
                url,
                ttl=TTL_PNCP_RESULTADOS,
                timeout_endpoint=12,
                tentativas_endpoint=2,
                espera_endpoint=1.0,
                usar_cache=usar_cache,
            )
            if isinstance(dados, list):
                return dados, None
            return [], None
        except Exception as exc:
            return None, f"Fornecedor PNCP (CNPJ {cnpj}, compra {sequencial}/{ano}, item {numero_item}): {exc}"

    @staticmethod
    def _normalizar_arquivos_pncp(dados: Any) -> list[dict[str, str]]:
        if not isinstance(dados, list):
            return []
        documentos: list[dict[str, str]] = []
        for doc in dados:
            if not isinstance(doc, dict):
                continue
            url_doc = url_https_segura(doc.get("url") or doc.get("uri"))
            if not url_doc:
                continue
            tipo = limpar_texto_externo_curto(
                doc.get("tipoDocumentoNome") or doc.get("tipoDocumentoDescricao") or "",
                max_len=100,
            )
            titulo = (
                limpar_texto_externo_curto(doc.get("titulo") or tipo or "Documento", max_len=140)
                or "Documento"
            )
            data_pub = re.sub(r"[^0-9\-/]", "", str(doc.get("dataPublicacaoPncp") or "")[:10])
            documentos.append(
                {
                    "titulo": titulo,
                    "tipo": tipo,
                    "url": url_doc,
                    "data_publicacao": data_pub,
                }
            )
        return documentos

    def consultar_pncp_arquivos_compra(
        self,
        cnpj: str,
        ano: str,
        sequencial: int | str,
        *,
        usar_cache: bool = True,
    ) -> tuple[list[dict[str, str]] | None, str | None]:
        """Consulta links dos arquivos da compra (Edital, TR, etc.) no PNCP."""
        seq_int = int(str(sequencial).lstrip("0") or "0")
        url = f"{BASE_PNCP}/orgaos/{cnpj}/compras/{ano}/{seq_int}/arquivos"
        chave = _chave_cache(f"pncp_arquivos_compra/{cnpj}/{ano}/{seq_int}")
        try:
            dados = self._get_json(
                chave,
                url,
                ttl=TTL_PNCP_DOCS,
                timeout_endpoint=15,
                tentativas_endpoint=2,
                espera_endpoint=1.0,
                usar_cache=usar_cache,
            )
            return self._normalizar_arquivos_pncp(dados), None
        except Exception as exc:
            return None, f"Arquivos da compra no PNCP (CNPJ {cnpj}, compra {seq_int}/{ano}): {exc}"

    def consultar_pncp_arquivos_ata(
        self,
        cnpj: str,
        ano: str,
        sequencial: int | str,
        sequencial_ata: int | str,
        *,
        usar_cache: bool = True,
    ) -> tuple[list[dict[str, str]] | None, str | None]:
        """Consulta links dos arquivos da ata (PDF assinado, anexos) no PNCP."""
        seq_int = int(str(sequencial).lstrip("0") or "0")
        seq_ata_int = int(str(sequencial_ata).lstrip("0") or "0")
        url = f"{BASE_PNCP}/orgaos/{cnpj}/compras/{ano}/{seq_int}/atas/{seq_ata_int}/arquivos"
        chave = _chave_cache(f"pncp_arquivos_ata/{cnpj}/{ano}/{seq_int}/{seq_ata_int}")
        try:
            dados = self._get_json(
                chave,
                url,
                ttl=TTL_PNCP_DOCS,
                timeout_endpoint=15,
                tentativas_endpoint=2,
                espera_endpoint=1.0,
                usar_cache=usar_cache,
            )
            return self._normalizar_arquivos_pncp(dados), None
        except Exception as exc:
            return None, f"Arquivos da ata no PNCP (CNPJ {cnpj}, compra {seq_int}/{ano}, ata {seq_ata_int}): {exc}"

    def consultar_pncp_item_detalhe(
        self,
        cnpj: str,
        ano: str,
        sequencial: int | str,
        numero_item: int | str,
        *,
        usar_cache: bool = True,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Consulta detalhes extras do item no PNCP (valor estimado, unidade, info complementar)."""
        seq_int = int(str(sequencial).lstrip("0") or "0")
        item_int = int(str(numero_item).lstrip("0") or "0")
        url = f"{BASE_PNCP}/orgaos/{cnpj}/compras/{ano}/{seq_int}/itens/{item_int}"
        chave = _chave_cache(f"pncp_item_detalhe/{cnpj}/{ano}/{seq_int}/{item_int}")
        try:
            dados = self._get_json(
                chave,
                url,
                ttl=TTL_PNCP_DOCS,
                timeout_endpoint=15,
                tentativas_endpoint=2,
                espera_endpoint=1.0,
                usar_cache=usar_cache,
            )
            if not isinstance(dados, dict):
                return None, None
            return {
                "descricao": dados.get("descricao"),
                "informacao_complementar": dados.get("informacaoComplementar"),
                "valor_unitario_estimado": dados.get("valorUnitarioEstimado"),
                "unidade_medida": dados.get("unidadeMedida"),
                "criterio_julgamento": dados.get("criterioJulgamentoNome"),
            }, None
        except Exception as exc:
            return None, f"Detalhes do item no PNCP (CNPJ {cnpj}, compra {seq_int}/{ano}, item {item_int}): {exc}"

    def consultar_pncp_compra(
        self,
        cnpj: str,
        ano: str,
        sequencial: int | str,
        *,
        usar_cache: bool = True,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Consulta metadados da compra no PNCP, incluindo linkSistemaOrigem (Compras.gov.br)."""
        seq_int = int(str(sequencial).lstrip("0") or "0")
        url = f"{BASE_PNCP_CONSULTA}/orgaos/{cnpj}/compras/{ano}/{seq_int}"
        chave = _chave_cache(f"pncp_compra/{cnpj}/{ano}/{seq_int}")
        try:
            dados = self._get_json(
                chave,
                url,
                ttl=TTL_PNCP_DOCS,
                timeout_endpoint=15,
                tentativas_endpoint=2,
                espera_endpoint=1.0,
                usar_cache=usar_cache,
            )
            if not isinstance(dados, dict):
                return None, None
            return {
                "numero_compra": str(dados.get("numeroCompra") or "").strip(),
                "ano_compra": dados.get("anoCompra"),
                "processo": str(dados.get("processo") or "").strip(),
                "modalidade": limpar_texto_externo_curto(dados.get("modalidadeNome") or "", max_len=80),
                "objeto": limpar_texto_externo_curto(dados.get("objetoCompra") or "", max_len=400),
                "sistema_origem": limpar_texto_externo_curto(dados.get("usuarioNome") or "", max_len=80),
                "link_sistema_origem": url_https_segura(dados.get("linkSistemaOrigem")),
                "link_processo_eletronico": url_https_segura(dados.get("linkProcessoEletronico")),
            }, None
        except Exception as exc:
            return None, f"Dados da compra no PNCP (CNPJ {cnpj}, compra {seq_int}/{ano}): {exc}"

    @staticmethod
    def _eh_host_pncp_permitido(url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme.lower() == "https" and (host == "pncp.gov.br" or host.endswith(".pncp.gov.br"))

    @staticmethod
    def _extrair_nome_arquivo_header(content_disposition: str, fallback: str = "documento.pdf") -> str:
        texto = str(content_disposition or "")
        match_utf = re.search(r"filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;\r\n]+)", texto)
        if match_utf:
            bruto = unquote(match_utf.group(1)).strip().strip('"')
        else:
            match = re.search(r'filename\s*=\s*"?([^";\r\n]+)"?', texto)
            bruto = match.group(1).strip() if match else ""
        limpo = re.sub(r"[^A-Za-z0-9._\-\s]", "_", bruto).strip(" .")
        return limpo or fallback

    def baixar_arquivo_pncp(
        self,
        url: str,
        *,
        tamanho_max_bytes: int = MAX_BYTES_DOWNLOAD_PNCP,
    ) -> tuple[bytes | None, str, str | None]:
        """Baixa um anexo oficial diretamente do PNCP com trava de domínio, HTTPS e tamanho."""
        url_segura = url_https_segura(url)
        if not url_segura or not self._eh_host_pncp_permitido(url_segura):
            return None, "", "URL de download bloqueada: permitido apenas domínio oficial pncp.gov.br via HTTPS."

        sessao = self._sessao()
        timeout_ef = self._resolver_timeout(30)
        ultimo_erro: Exception | None = None
        for tentativa in range(1, self.tentativas + 1):
            try:
                with sessao.get(
                    url_segura,
                    timeout=timeout_ef,
                    stream=True,
                    headers={"Accept": "*/*"},
                ) as resp:
                    url_final = str(resp.url)
                    if not url_final.startswith("https://") or not self._eh_host_pncp_permitido(url_final):
                        return None, "", "Redirecionamento fora do domínio oficial pncp.gov.br bloqueado."
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise RuntimeError(f"HTTP {resp.status_code} temporário ao baixar arquivo do PNCP.")
                    if resp.status_code >= 400:
                        return None, "", f"HTTP {resp.status_code} ao baixar arquivo do PNCP."

                    tamanho_hdr = resp.headers.get("Content-Length")
                    if tamanho_hdr and tamanho_hdr.isdigit() and int(tamanho_hdr) > tamanho_max_bytes:
                        return (
                            None,
                            "",
                            f"Arquivo excede o limite de segurança ({tamanho_max_bytes // (1024 * 1024)} MB).",
                        )

                    blocos: list[bytes] = []
                    acumulado = 0
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        acumulado += len(chunk)
                        if acumulado > tamanho_max_bytes:
                            return (
                                None,
                                "",
                                f"Arquivo excede o limite de segurança ({tamanho_max_bytes // (1024 * 1024)} MB).",
                            )
                        blocos.append(chunk)

                    nome = self._extrair_nome_arquivo_header(
                        resp.headers.get("Content-Disposition", ""),
                        fallback="documento_pncp.pdf",
                    )
                    return b"".join(blocos), nome, None
            except Exception as exc:
                ultimo_erro = exc
                if tentativa < self.tentativas:
                    time.sleep(self.espera_base * tentativa)

        return None, "", f"Falha ao baixar arquivo do PNCP: {ultimo_erro}"

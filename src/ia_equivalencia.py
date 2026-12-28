"""Cliente desacoplado para análise técnica de equivalência via API REST gratuita do Google Gemini.

Este módulo não depende de Streamlit, banco de cestas nem APIs de atas, permitindo
sua reutilização direta em outras ferramentas (ex.: análise técnica de licitações próprias).
Usa apenas biblioteca padrão e `requests` (zero novas dependências).
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter

from src.equivalencia import ArquivoInspecionado

CAMINHO_CONFIG_IA_PADRAO = Path(__file__).resolve().parent.parent / "config" / "ia_config.json"
BASE_GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
HOST_GEMINI_PREFIXO = "https://generativelanguage.googleapis.com/"

MODELO_GEMINI_PADRAO = "gemini-flash-latest"
MODELOS_GEMINI_SUGERIDOS: list[str] = [
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]

MAX_BYTES_INLINE_ARQUIVO = 12 * 1024 * 1024  # 12 MB
MAX_BYTES_INLINE_TOTAL = 16 * 1024 * 1024    # 16 MB

MIME_INLINE_SUPORTADO: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

PADRAO_NOME_MODELO = re.compile(r"^[A-Za-z0-9._\-]{3,80}$")

_TERMOS_EXCLUIR_MODELO = (
    "embedding",
    "imagen",
    "veo",
    "tts",
    "aqa",
    "bison",
    "gecko",
    "-image",
    "transcribe",
    "robotics",
    "computer-use",
    "nano-banana",
)
_STATUS_VALIDOS = {"Atende", "Ressalvas", "Não atende", "Conferir"}


@dataclass
class ResultadoAnaliseIA:
    """Resultado consolidado de uma análise técnica executada via API Gemini."""

    sucesso: bool
    parecer_markdown: str
    status_sugerido: str
    modelo_usado: str
    arquivos_enviados_binario: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    erro: str | None = None
    cota_excedida: bool = False
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    tempo_segundos: float | None = None


def _normalizar_para_busca(texto: str) -> str:
    decomposto = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(ch for ch in decomposto if unicodedata.category(ch) != "Mn")


def _criar_sessao_https() -> requests.Session:
    """Cria sessão HTTP restrita exclusivamente ao protocolo HTTPS."""
    sessao = requests.Session()
    sessao.mount("https://", HTTPAdapter(pool_connections=4, pool_maxsize=4))
    sessao.headers.update(
        {
            "Accept": "application/json",
            "User-Agent": "busca-atas-ia/1.0",
        }
    )
    return sessao


def _sanitizar_erro_api(mensagem: str, chave: str) -> str:
    """Remove qualquer ocorrência acidental da chave antes de exibir erros."""
    texto = str(mensagem or "").strip()
    chave_limpa = str(chave or "").strip()
    if chave_limpa:
        texto = texto.replace(chave_limpa, "[CHAVE_OCULTADA]")
    return texto[:500]


def _extrair_mensagem_erro_resposta(resp: requests.Response, chave: str) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            err_obj = payload.get("error")
            if isinstance(err_obj, dict) and err_obj.get("message"):
                return _sanitizar_erro_api(str(err_obj["message"]), chave)
    except ValueError:
        pass
    return _sanitizar_erro_api(resp.text or f"HTTP {resp.status_code}", chave)


def modelo_adequado_para_analise(nome: str) -> bool:
    """Indica se um modelo Gemini é adequado para leitura/análise textual e multimodal."""
    nome_limpo = str(nome or "").strip()
    if nome_limpo.startswith("models/"):
        nome_limpo = nome_limpo[len("models/") :]
    if not PADRAO_NOME_MODELO.match(nome_limpo):
        return False
    nome_low = nome_limpo.lower()
    if "gemini" not in nome_low:
        return False
    return not any(termo in nome_low for termo in _TERMOS_EXCLUIR_MODELO)


def _limpar_lista_modelos(modelos: Any, *, somente_adequados: bool = False) -> list[str]:
    if not isinstance(modelos, list):
        return []
    limpos: list[str] = []
    for item in modelos:
        nome = str(item or "").strip()
        if nome.startswith("models/"):
            nome = nome[len("models/") :]
        if not PADRAO_NOME_MODELO.match(nome) or nome in limpos:
            continue
        if somente_adequados and not modelo_adequado_para_analise(nome):
            continue
        limpos.append(nome)
    return limpos


def mascarar_chave_api(chave: str) -> str:
    """Exibe apenas prefixo e sufixo da chave para confirmação visual segura."""
    limpa = str(chave or "").strip()
    if not limpa:
        return ""
    if len(limpa) < 10:
        return "••••"
    return f"{limpa[:4]}••••{limpa[-4:]}"


def carregar_config_ia(caminho: Path | str | None = None) -> dict[str, Any]:
    """Carrega configuração local da API Gemini (arquivo em config/ ou variável de ambiente)."""
    path = Path(caminho) if caminho is not None else CAMINHO_CONFIG_IA_PADRAO
    chave_arquivo = ""
    modelo = MODELO_GEMINI_PADRAO
    modelos_disponiveis: list[str] = []

    if path.is_file():
        try:
            dados = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = {}
        if isinstance(dados, dict):
            chave_arquivo = str(dados.get("api_key") or "").strip()
            modelo_salvo = str(dados.get("modelo") or "").strip()
            if PADRAO_NOME_MODELO.match(modelo_salvo):
                modelo = modelo_salvo
            modelos_disponiveis = _limpar_lista_modelos(
                dados.get("modelos_disponiveis"),
                somente_adequados=True,
            )

    if chave_arquivo:
        return {
            "api_key": chave_arquivo,
            "modelo": modelo,
            "modelos_disponiveis": modelos_disponiveis,
            "origem_chave": "arquivo",
        }

    chave_env = os.environ.get("GEMINI_API_KEY", "").strip()
    if chave_env:
        return {
            "api_key": chave_env,
            "modelo": modelo,
            "modelos_disponiveis": modelos_disponiveis,
            "origem_chave": "ambiente",
        }

    return {
        "api_key": "",
        "modelo": modelo,
        "modelos_disponiveis": modelos_disponiveis,
        "origem_chave": "nenhuma",
    }


def salvar_config_ia(
    *,
    api_key: str,
    modelo: str = MODELO_GEMINI_PADRAO,
    modelos_disponiveis: list[str] | None = None,
    caminho: Path | str | None = None,
) -> None:
    """Salva chave e preferências do Gemini em JSON local (pasta config/, ignorada no Git)."""
    modelo_limpo = str(modelo or MODELO_GEMINI_PADRAO).strip()
    if not PADRAO_NOME_MODELO.match(modelo_limpo):
        raise ValueError(f"Nome de modelo Gemini inválido: {modelo_limpo!r}")

    chave_limpa = str(api_key or "").strip()
    path = Path(caminho) if caminho is not None else CAMINHO_CONFIG_IA_PADRAO
    path.parent.mkdir(parents=True, exist_ok=True)

    lista_modelos = _limpar_lista_modelos(modelos_disponiveis) if modelos_disponiveis is not None else []
    payload = {
        "api_key": chave_limpa,
        "modelo": modelo_limpo,
        "modelos_disponiveis": lista_modelos,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def remover_chave_ia(caminho: Path | str | None = None) -> None:
    """Remove a chave salva localmente mantendo o modelo preferido (ou apaga o arquivo se vazio)."""
    path = Path(caminho) if caminho is not None else CAMINHO_CONFIG_IA_PADRAO
    if not path.is_file():
        return
    try:
        dados = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        path.unlink(missing_ok=True)
        return

    if not isinstance(dados, dict):
        path.unlink(missing_ok=True)
        return

    modelo_salvo = str(dados.get("modelo") or "").strip()
    modelos_salvos = _limpar_lista_modelos(dados.get("modelos_disponiveis"))
    if not PADRAO_NOME_MODELO.match(modelo_salvo):
        path.unlink(missing_ok=True)
        return

    payload = {
        "api_key": "",
        "modelo": modelo_salvo,
        "modelos_disponiveis": modelos_salvos,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def listar_modelos_gemini(
    api_key: str,
    *,
    timeout: int = 20,
    sessao: requests.Session | None = None,
) -> tuple[list[str], str | None]:
    """Consulta modelos disponíveis para generateContent e valida a chave informada."""
    chave = str(api_key or "").strip()
    if not chave:
        return [], "Informe uma chave da API Gemini para testar."

    url = f"{BASE_GEMINI_API}/models"
    http = sessao or _criar_sessao_https()
    try:
        resp = http.get(
            url,
            params={"pageSize": 100},
            headers={"x-goog-api-key": chave},
            timeout=timeout,
        )
    except requests.Timeout:
        return [], "Tempo esgotado ao consultar os modelos do Gemini. Tente novamente."
    except requests.RequestException as exc:
        return [], f"Erro de conexão ao consultar a API Gemini: {_sanitizar_erro_api(str(exc), chave)}"

    url_final = str(getattr(resp, "url", url) or url)
    if not url_final.startswith(HOST_GEMINI_PREFIXO):
        return [], "Redirecionamento inesperado fora do domínio oficial da API Gemini bloqueado."

    status = int(resp.status_code)
    if status in (400, 401, 403):
        det = _extrair_mensagem_erro_resposta(resp, chave)
        return [], f"Chave da API Gemini inválida ou sem permissão (HTTP {status}): {det}"
    if status == 429:
        return [], "Cota gratuita da API Gemini temporariamente atingida (HTTP 429). Aguarde e tente novamente."
    if status >= 400:
        det = _extrair_mensagem_erro_resposta(resp, chave)
        return [], f"Falha ao listar modelos do Gemini (HTTP {status}): {det}"

    try:
        dados = resp.json()
    except ValueError:
        return [], "Resposta inválida (não JSON) recebida da API Gemini."

    modelos_raw = dados.get("models") if isinstance(dados, dict) else []
    if not isinstance(modelos_raw, list):
        return [], "Formato inesperado ao listar modelos do Gemini."

    candidatos: list[str] = []
    for item in modelos_raw:
        if not isinstance(item, dict):
            continue
        metodos = item.get("supportedGenerationMethods") or []
        if not isinstance(metodos, list) or "generateContent" not in metodos:
            continue
        nome_bruto = str(item.get("name") or "").strip()
        nome = nome_bruto[len("models/") :] if nome_bruto.startswith("models/") else nome_bruto
        if not modelo_adequado_para_analise(nome):
            continue
        if nome not in candidatos:
            candidatos.append(nome)

    if not candidatos:
        return [], "A chave respondeu, mas nenhum modelo Gemini compatível com análise foi retornado."

    topo_prioritario = [m for m in ("gemini-flash-latest", "gemini-flash-lite-latest") if m in candidatos]
    restante = [m for m in candidatos if m not in topo_prioritario]
    flash = sorted(m for m in restante if "flash" in m.lower())
    pro = sorted(m for m in restante if "flash" not in m.lower() and "pro" in m.lower())
    outros = sorted(m for m in restante if "flash" not in m.lower() and "pro" not in m.lower())

    ordenados = topo_prioritario + flash + pro + outros
    return ordenados, None


def preparar_partes_gemini(
    prompt_texto: str,
    *,
    arquivos_selecionados: list[ArquivoInspecionado] | None = None,
    ata_pdf_bytes: bytes | None = None,
    ata_pdf_nome: str = "",
    ata_escaneada: bool = False,
    arquivos_visuais: list[str] | set[str] | None = None,
    forcar_binario_pdfs: bool = False,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Monta partes multimodais (texto + PDFs/imagens inline) respeitando orçamento de tamanho.

    Por padrão (`forcar_binario_pdfs=False`), envia em binário apenas imagens, PDFs
    escaneados/sem texto legível listados em `arquivos_visuais` e a Ata escaneada — evitando
    re-enviar PDFs textuais já extraídos no prompt e acelerando muito a resposta.
    """
    parts: list[dict[str, Any]] = [{"text": str(prompt_texto or "")}]
    enviados: list[str] = []
    avisos: list[str] = []
    bytes_total = 0
    visuais_set = {str(n) for n in (arquivos_visuais or [])}

    def _tentar_anexar(nome: str, conteudo: bytes, mime: str) -> None:
        nonlocal bytes_total
        tam = len(conteudo)
        if tam <= 0:
            return
        if tam > MAX_BYTES_INLINE_ARQUIVO:
            avisos.append(
                f"Arquivo '{nome}' ({tam / (1024 * 1024):.1f} MB) excede o limite inline de "
                f"{MAX_BYTES_INLINE_ARQUIVO // (1024 * 1024)} MB; análise seguiu apenas com o texto extraído."
            )
            return
        if bytes_total + tam > MAX_BYTES_INLINE_TOTAL:
            avisos.append(
                f"Arquivo '{nome}' ({tam / (1024 * 1024):.1f} MB) não coube no limite total inline de "
                f"{MAX_BYTES_INLINE_TOTAL // (1024 * 1024)} MB; análise seguiu apenas com o texto extraído."
            )
            return
        codificado = base64.b64encode(conteudo).decode("ascii")
        parts.append(
            {
                "inline_data": {
                    "mime_type": mime,
                    "data": codificado,
                }
            }
        )
        bytes_total += tam
        enviados.append(nome)

    prioridade_alta: list[tuple[str, bytes, str]] = []
    prioridade_media: list[tuple[str, bytes, str]] = []

    for arq in arquivos_selecionados or []:
        ext = str(arq.extensao or Path(arq.nome_exibicao).suffix).lower()
        mime = MIME_INLINE_SUPORTADO.get(ext)
        if not mime or not arq.conteudo_bytes:
            continue
        eh_visual_obrigatorio = (
            ext != ".pdf"
            or not arq.suporta_extracao_texto
            or arq.nome_exibicao in visuais_set
        )
        if eh_visual_obrigatorio:
            prioridade_alta.append((arq.nome_exibicao, arq.conteudo_bytes, mime))
        elif forcar_binario_pdfs:
            prioridade_media.append((arq.nome_exibicao, arq.conteudo_bytes, mime))

    ata_item: tuple[str, bytes, str] | None = None
    if ata_pdf_bytes:
        nome_ata = str(ata_pdf_nome or "Ata_PNCP.pdf").strip() or "Ata_PNCP.pdf"
        ata_item = (nome_ata, ata_pdf_bytes, "application/pdf")

    # Ordem: (1) imagens / PDFs escaneados, (2) Ata escaneada, (3) PDFs textuais (se opt-in), (4) Ata textual (se opt-in)
    fila: list[tuple[str, bytes, str]] = list(prioridade_alta)
    if ata_item and ata_escaneada:
        fila.append(ata_item)
    fila.extend(prioridade_media)
    if ata_item and not ata_escaneada and forcar_binario_pdfs:
        fila.append(ata_item)

    for nome, conteudo, mime in fila:
        _tentar_anexar(nome, conteudo, mime)

    return parts, enviados, avisos


def extrair_status_sugerido_parecer(parecer_markdown: str) -> str:
    """Extrai o status sugerido a partir do veredito preliminar no parecer da IA."""
    texto = str(parecer_markdown or "").strip()
    if not texto:
        return "Conferir"

    # Prioriza o trecho inicial (seção "1. Veredito preliminar") para não confundir com palavras do corpo
    trecho_veredito = _normalizar_para_busca(texto[:1200])
    texto_todo = _normalizar_para_busca(texto)

    def _classificar(alvo: str) -> str | None:
        if "incompativel" in alvo:
            return "Não atende"
        if "aprovado com ressalvas" in alvo or "diligencia" in alvo:
            return "Ressalvas"
        if "dados insuficientes" in alvo:
            return "Conferir"
        if "aprovado para adesao" in alvo:
            return "Atende"
        return None

    res_inicio = _classificar(trecho_veredito)
    if res_inicio in _STATUS_VALIDOS:
        return res_inicio
    res_geral = _classificar(texto_todo)
    if res_geral in _STATUS_VALIDOS:
        return res_geral
    return "Conferir"


def analisar_equivalencia_gemini(
    *,
    api_key: str,
    prompt_texto: str,
    modelo: str = MODELO_GEMINI_PADRAO,
    arquivos_selecionados: list[ArquivoInspecionado] | None = None,
    ata_pdf_bytes: bytes | None = None,
    ata_pdf_nome: str = "",
    ata_escaneada: bool = False,
    arquivos_visuais: list[str] | set[str] | None = None,
    forcar_binario_pdfs: bool = False,
    timeout: int | tuple[int, int] = (15, 180),
    sessao: requests.Session | None = None,
) -> ResultadoAnaliseIA:
    """Executa análise multimodal de equivalência técnica usando a API REST do Google Gemini."""
    chave = str(api_key or "").strip()
    modelo_limpo = str(modelo or MODELO_GEMINI_PADRAO).strip()

    if not chave:
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            erro="Nenhuma chave da API Gemini configurada. Cadastre uma chave gratuita em Configurações ou use o modo assistido.",
        )

    if not PADRAO_NOME_MODELO.match(modelo_limpo):
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            erro=f"Nome de modelo Gemini inválido: {modelo_limpo!r}.",
        )

    parts, enviados, avisos = preparar_partes_gemini(
        prompt_texto,
        arquivos_selecionados=arquivos_selecionados,
        ata_pdf_bytes=ata_pdf_bytes,
        ata_pdf_nome=ata_pdf_nome,
        ata_escaneada=ata_escaneada,
        arquivos_visuais=arquivos_visuais,
        forcar_binario_pdfs=forcar_binario_pdfs,
    )

    url = f"{BASE_GEMINI_API}/models/{modelo_limpo}:generateContent"
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.1},
    }
    http = sessao or _criar_sessao_https()
    t0 = time.perf_counter()

    try:
        resp = http.post(
            url,
            headers={
                "x-goog-api-key": chave,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout:
        duracao = round(time.perf_counter() - t0, 1)
        duracao_txt = f"{duracao:.1f}s".replace(".", ",")
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro=(
                f"Tempo esgotado após {duracao_txt} aguardando resposta da API Gemini ({modelo_limpo}). "
                "Tente um modelo mais leve (ex.: gemini-4-hydrogen ou gemini-flash-latest), "
                "desmarque a leitura visual de PDFs se estiver ativa, ou use o pacote assistido gratuito logo abaixo."
            ),
        )
    except requests.RequestException as exc:
        duracao = round(time.perf_counter() - t0, 1)
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro=f"Erro de conexão com a API Gemini: {_sanitizar_erro_api(str(exc), chave)}",
        )

    duracao = round(time.perf_counter() - t0, 1)

    url_final = str(getattr(resp, "url", url) or url)
    if not url_final.startswith(HOST_GEMINI_PREFIXO):
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro="Redirecionamento inesperado fora do domínio oficial da API Gemini bloqueado.",
        )

    status = int(resp.status_code)
    if status == 429:
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            cota_excedida=True,
            tempo_segundos=duracao,
            erro=(
                "Cota gratuita da API Gemini atingida (HTTP 429). "
                "Aguarde alguns instantes ou use o pacote assistido gratuito logo abaixo (copiar/colar ou .zip)."
            ),
        )
    if status == 404:
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro=(
                f"Modelo '{modelo_limpo}' indisponível para sua chave (HTTP 404). "
                "Abra Configurações e clique em 'Testar chave' para carregar os modelos disponíveis."
            ),
        )
    if status in (400, 401, 403):
        det = _extrair_mensagem_erro_resposta(resp, chave)
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro=f"Chave da API Gemini inválida ou requisição rejeitada (HTTP {status}): {det}",
        )
    if status >= 400:
        det = _extrair_mensagem_erro_resposta(resp, chave)
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro=f"Falha na API Gemini (HTTP {status}): {det}",
        )

    try:
        dados = resp.json()
    except ValueError:
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro="Resposta inválida (não JSON) recebida da API Gemini.",
        )

    if not isinstance(dados, dict):
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro="Formato de resposta inesperado da API Gemini.",
        )

    feedback = dados.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        motivo = str(feedback.get("blockReason"))
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro=f"A análise foi bloqueada pelo filtro de segurança da API Gemini ({motivo}).",
        )

    candidatos = dados.get("candidates")
    if not isinstance(candidatos, list) or not candidatos:
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro="A API Gemini não retornou candidatos de resposta. Tente novamente ou use o modo assistido.",
        )

    primeiro = candidatos[0] if isinstance(candidatos[0], dict) else {}
    content = primeiro.get("content") if isinstance(primeiro.get("content"), dict) else {}
    partes_resp = content.get("parts") if isinstance(content.get("parts"), list) else []
    textos = [
        str(p.get("text"))
        for p in partes_resp
        if isinstance(p, dict) and p.get("text")
    ]
    parecer = "\n".join(textos).strip()

    if not parecer:
        return ResultadoAnaliseIA(
            sucesso=False,
            parecer_markdown="",
            status_sugerido="Conferir",
            modelo_usado=modelo_limpo,
            arquivos_enviados_binario=enviados,
            avisos=avisos,
            tempo_segundos=duracao,
            erro="A API Gemini retornou uma resposta vazia.",
        )

    uso = dados.get("usageMetadata") if isinstance(dados.get("usageMetadata"), dict) else {}
    tokens_in = int(uso["promptTokenCount"]) if str(uso.get("promptTokenCount", "")).isdigit() else None
    tokens_out = int(uso["candidatesTokenCount"]) if str(uso.get("candidatesTokenCount", "")).isdigit() else None

    return ResultadoAnaliseIA(
        sucesso=True,
        parecer_markdown=parecer,
        status_sugerido=extrair_status_sugerido_parecer(parecer),
        modelo_usado=modelo_limpo,
        arquivos_enviados_binario=enviados,
        avisos=avisos,
        tokens_entrada=tokens_in,
        tokens_saida=tokens_out,
        tempo_segundos=duracao,
    )

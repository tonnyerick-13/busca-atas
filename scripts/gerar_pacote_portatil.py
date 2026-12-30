"""Gerador do pacote portátil do Busca Atas para Windows (Python 3.12 embutido).

Monta um arquivo ZIP pronto para uso sem instalação de Python, sem privilégios de
administrador e sem baixar bibliotecas na máquina do usuário final.

Usa apenas a biblioteca padrão do Python na orquestração.

Uso:
    python scripts/gerar_pacote_portatil.py --versao v1.0.0 --saida dist
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent

VERSAO_PYTHON_PORTATIL = "3.12.10"
URL_PYTHON_EMBED = (
    f"https://www.python.org/ftp/python/{VERSAO_PYTHON_PORTATIL}/"
    f"python-{VERSAO_PYTHON_PORTATIL}-embed-amd64.zip"
)
SHA256_PYTHON_EMBED = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
MAX_BYTES_PYTHON_EMBED = 30 * 1024 * 1024  # 30 MB

NOME_PASTA_RAIZ_PADRAO = "BuscaAtas"
ARQUIVO_BAT_PORTATIL = "Abrir Busca Atas.bat"
ARQUIVO_LEIA_ME_PORTATIL = "LEIA-ME-PORTATIL.txt"
PACOTES_SOMENTE_DEV = {"pytest"}

PADRAO_VERSAO_SEGURA = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,39}$")
PADRAO_NOME_PACOTE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")

NOMES_PROIBIDOS_GLOBAL = {
    "cestas.db",
    "cestas.db-wal",
    "cestas.db-shm",
    "cestas.db-journal",
    "api_cache.db",
    "api_cache.db-wal",
    "api_cache.db-shm",
    "api_cache.db-journal",
    "ia_config.json",
    "modelos_email.json",
    "secrets.toml",
    ".env",
}

PASTAS_PROIBIDAS_APP = {"cache", "config", ".git", ".venv", "tests", "dist", "build_portatil"}
EXTENSOES_PROIBIDAS_APP = {".key", ".pem", ".xlsx", ".docx"}

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def calcular_sha256_arquivo(caminho: Path) -> str:
    """Calcula o SHA-256 hexadecimal de um arquivo em disco."""
    h = hashlib.sha256()
    with Path(caminho).open("rb") as fh:
        for bloco in iter(lambda: fh.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def validar_versao_release(versao: str) -> str:
    """Valida string de versão para uso seguro em nomes de arquivos."""
    limpa = str(versao or "").strip()
    if not PADRAO_VERSAO_SEGURA.match(limpa) or ".." in limpa:
        raise ValueError(
            f"Versão inválida: {versao!r}. Use apenas letras, números, ponto, hífen ou sublinhado "
            "(ex.: v1.0.0)."
        )
    return limpa


def carregar_dependencias_runtime(req_path: Path) -> list[str]:
    """Lê requirements.txt e remove dependências exclusivas de desenvolvimento/teste."""
    caminho = Path(req_path)
    if not caminho.is_file():
        raise FileNotFoundError(f"Arquivo requirements.txt não encontrado em {caminho}.")

    dependencias: list[str] = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        limpa = linha.split("#", 1)[0].strip()
        if not limpa:
            continue
        match = PADRAO_NOME_PACOTE.match(limpa)
        if not match:
            raise ValueError(f"Linha inválida em requirements.txt: {linha!r}")
        nome_norm = re.sub(r"[-_.]+", "-", match.group(1).lower())
        if nome_norm in PACOTES_SOMENTE_DEV:
            continue
        dependencias.append(limpa)
    return dependencias


def _baixar_bytes_https(url: str, max_bytes: int, timeout: int = 60) -> bytes:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"URL insegura ou inválida (somente HTTPS permitido): {url!r}")

    req = urllib.request.Request(url, headers={"User-Agent": "BuscaAtas-PortableBuilder/1.0"})
    chunks: list[bytes] = []
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        url_final = resp.geturl()
        if urlparse(url_final).scheme != "https":
            raise ValueError(f"Redirecionamento inseguro bloqueado: {url_final!r}")
        while True:
            bloco = resp.read(65536)
            if not bloco:
                break
            total += len(bloco)
            if total > max_bytes:
                raise ValueError(
                    f"Download excedeu o limite máximo de segurança ({max_bytes} bytes)."
                )
            chunks.append(bloco)
    return b"".join(chunks)


def baixar_python_embeddable(
    destino_zip: Path,
    *,
    url: str = URL_PYTHON_EMBED,
    sha256_esperado: str = SHA256_PYTHON_EMBED,
    max_bytes: int = MAX_BYTES_PYTHON_EMBED,
    fetcher: Callable[[str, int], bytes] | None = None,
) -> Path:
    """Baixa o ZIP oficial do Python Embeddable exigindo HTTPS e validação SHA-256."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"URL insegura ou inválida (somente HTTPS permitido): {url!r}")

    destino = Path(destino_zip)
    sha_alvo = sha256_esperado.strip().lower()

    if destino.is_file() and calcular_sha256_arquivo(destino) == sha_alvo:
        print(f"[OK] Python Embeddable em cache local verificado (SHA-256 ok): {destino.name}")
        return destino

    print(f"Baixando Python {VERSAO_PYTHON_PORTATIL} Embeddable de {url}...")
    baixar_fn = fetcher if fetcher is not None else _baixar_bytes_https
    conteudo = baixar_fn(url, max_bytes)
    if len(conteudo) > max_bytes:
        raise ValueError(
            f"Conteúdo baixado excedeu o limite máximo permitido ({max_bytes} bytes)."
        )

    sha_obtido = hashlib.sha256(conteudo).hexdigest().lower()
    if sha_obtido != sha_alvo:
        raise ValueError(
            f"Falha na verificação SHA-256 do Python Embeddable "
            f"(esperado {sha_alvo[:12]}..., recebido {sha_obtido[:12]}...)."
        )

    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    print(f"[OK] Python Embeddable baixado e verificado (SHA-256 ok, {len(conteudo) / (1024 * 1024):.1f} MB).")
    return destino


def _extrair_zip_seguro(zip_path: Path, destino_dir: Path) -> None:
    """Extrai um ZIP impedindo path traversal (Zip Slip)."""
    destino_abs = destino_dir.resolve()
    destino_abs.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            alvo = (destino_abs / info.filename).resolve()
            if destino_abs not in alvo.parents and alvo != destino_abs:
                raise ValueError(f"Entrada insegura detectada no ZIP: {info.filename!r}")
        zf.extractall(destino_abs)


def configurar_pth_embeddable(python_dir: Path) -> Path:
    """Configura python312._pth para habilitar site-packages e importar src/ da raiz."""
    py_dir = Path(python_dir)
    candidatos = sorted(py_dir.glob("python*._pth"))
    if not candidatos:
        raise FileNotFoundError(f"Arquivo python*._pth não encontrado em {py_dir}.")
    pth_path = candidatos[0]
    zip_stdlib = pth_path.name.replace("._pth", ".zip")
    linhas = [
        zip_stdlib,
        ".",
        r"Lib\site-packages",
        r"..\..",
        "import site",
        "",
    ]
    pth_path.write_bytes("\n".join(linhas).encode("utf-8"))
    return pth_path


def gerar_conteudo_bat_portatil() -> bytes:
    """Gera Abrir Busca Atas.bat em ASCII puro, CRLF estrito e sem BOM UTF-8."""
    linhas = [
        "@echo off",
        "setlocal EnableExtensions",
        "chcp 65001 >nul",
        'cd /d "%~dp0"',
        "",
        'set "PYTHONHOME="',
        'set "PYTHONPATH="',
        'set "PYTHONNOUSERSITE=1"',
        'set "PYTHONUTF8=1"',
        'set "STREAMLIT_BROWSER_GATHER_USAGE_STATS=false"',
        "",
        r'if not exist ".\runtime\python\python.exe" (',
        r"    echo [ERRO] Pasta runtime\python nao encontrada.",
        "    echo Extraia todo o conteudo do arquivo ZIP antes de abrir o Busca Atas.",
        "    pause",
        "    exit /b 1",
        ")",
        "",
        "echo.",
        "echo Iniciando o Busca Atas... (feche esta janela ou pressione Ctrl+C para encerrar)",
        "echo Se o navegador nao abrir automaticamente, acesse: http://localhost:8501",
        "echo.",
        r'".\runtime\python\python.exe" -m streamlit run app.py --server.address 127.0.0.1',
        "if errorlevel 1 (",
        "    echo.",
        "    echo [ERRO] O Busca Atas foi encerrado com erro.",
        "    pause",
        "    exit /b 1",
        ")",
        "exit /b 0",
        "",
    ]
    texto = "\r\n".join(linhas)
    dados = texto.encode("ascii")
    return dados


def gerar_leia_me_portatil(versao: str) -> str:
    """Gera guia rápido em português claro para o usuário final da versão portátil."""
    linhas = [
        "================================================================",
        f"  BUSCA ATAS - VERSAO PORTATIL WINDOWS ({versao})",
        "================================================================",
        "",
        "COMO ABRIR (NAO PRECISA INSTALAR PYTHON):",
        "  1. Extraia TODO o conteudo deste arquivo ZIP para uma pasta",
        "     (ex.: Documentos\\BuscaAtas ou um pendrive).",
        "     NAO execute direto de dentro do ZIP sem extrair.",
        '  2. De um clique duplo em "Abrir Busca Atas.bat".',
        "  3. Se o Windows exibir a tela azul do SmartScreen, clique em",
        '     "Mais informacoes" -> "Executar assim mesmo".',
        "  4. O navegador abrira automaticamente em http://localhost:8501.",
        "",
        "COMO FECHAR:",
        "  - Feche a janela preta do terminal que abriu com o Busca Atas",
        "    ou clique nela e pressione Ctrl + C.",
        "  - Seus dados ficam salvos automaticamente no computador.",
        "",
        "ONDE FICAM SEUS DADOS E COMO FAZER BACKUP:",
        "  - data\\cestas.db  -> suas cestas, UASG/UF, status e conferencias.",
        "  - config\\          -> modelos de e-mail, regras e chave IA opcional.",
        "  Para fazer backup, basta copiar esses arquivos para um local seguro.",
        "",
        "COMO ATUALIZAR PARA UMA NOVA VERSAO:",
        "  1. Baixe e extraia o ZIP da nova versao em uma nova pasta.",
        "  2. Copie data\\cestas.db e a pasta config\\ da pasta antiga",
        "     para o mesmo local dentro da pasta nova.",
        '  3. Abra "Abrir Busca Atas.bat" na pasta nova.',
        "",
        "AVISO DE SEGURANCA:",
        "  - O sistema funciona apenas no seu proprio computador (127.0.0.1).",
        "  - Ferramenta de apoio a decisao: confirme sempre vigencias, saldos",
        "    e esferas nos sistemas oficiais (Compras.gov.br e PNCP).",
        "================================================================",
        "",
    ]
    return "\r\n".join(linhas)


def gerar_notas_release(versao: str, nome_zip: str, sha256_zip: str) -> str:
    """Gera o texto amigável exibido na página de Release do GitHub."""
    return "\n".join(
        [
            f"## Busca Atas {versao} — Versão Portátil para Windows",
            "",
            "**Não precisa instalar Python nem ter permissão de administrador.**",
            "",
            "### Como usar em 3 passos",
            f"1. Baixe o arquivo **`{nome_zip}`** abaixo.",
            "2. Clique com o botão direito no ZIP → **Extrair tudo** (escolha Documentos, Área de Trabalho ou um pendrive).",
            "3. Abra a pasta extraída (`BuscaAtas`) e dê um **clique duplo em `Abrir Busca Atas.bat`**.",
            "",
            "> Se o Windows exibir a tela azul do **SmartScreen**, clique em *Mais informações* → *Executar assim mesmo*.",
            "> O aplicativo funciona exclusivamente no seu próprio computador (`http://localhost:8501`).",
            "",
            "### Como atualizar de uma versão anterior",
            "Copie **`data\\cestas.db`** e a pasta **`config\\`** da pasta antiga para a pasta nova.",
            "",
            "### Verificação de integridade (SHA-256)",
            "```text",
            f"{sha256_zip}  {nome_zip}",
            "```",
            "",
        ]
    )


def _limpar_pycache(pasta: Path) -> None:
    for pycache in sorted(pasta.rglob("__pycache__"), reverse=True):
        if pycache.is_dir():
            shutil.rmtree(pycache, ignore_errors=True)
    for pyc in pasta.rglob("*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass


def instalar_dependencias_portateis(
    site_packages: Path,
    dependencias: list[str],
    *,
    python_pip: str = sys.executable,
    runner: Callable[..., Any] = subprocess.run,
) -> None:
    """Instala apenas wheels binários de produção em runtime/python/Lib/site-packages."""
    destino = Path(site_packages)
    destino.mkdir(parents=True, exist_ok=True)

    cmd = [
        python_pip,
        "-m",
        "pip",
        "install",
        "--target",
        str(destino),
        "--only-binary=:all:",
        "--no-warn-script-location",
        "--upgrade",
    ]
    if sys.version_info[:2] != (3, 12) or sys.platform != "win32":
        cmd.extend(["--platform", "win_amd64", "--python-version", "3.12", "--implementation", "cp"])
    cmd.extend(dependencias)

    print(f"Instalando {len(dependencias)} dependência(s) de produção em {destino}...")
    res = runner(cmd)
    if getattr(res, "returncode", 1) != 0:
        raise RuntimeError(
            "Falha ao instalar dependências para o pacote portátil (pip retornou erro)."
        )
    _limpar_pycache(destino)


def copiar_arquivos_aplicacao(
    project_dir: Path,
    staging_app_dir: Path,
    *,
    incluir_pdm: bool = True,
) -> None:
    """Copia estritamente a lista branca de arquivos do Busca Atas (zero dados pessoais)."""
    origem = Path(project_dir).resolve()
    destino = Path(staging_app_dir).resolve()
    destino.mkdir(parents=True, exist_ok=True)

    obrigatorios = [
        Path("app.py"),
        Path("LICENSE"),
        Path(".streamlit/config.toml"),
        Path("data/municipios_ibge.csv"),
    ]
    for rel in obrigatorios:
        src = origem / rel
        if not src.is_file():
            raise FileNotFoundError(f"Arquivo obrigatório ausente para o pacote portátil: {src}")
        dst = destino / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    src_dir = origem / "src"
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Pasta src/ não encontrada em {origem}.")
    for py_file in sorted(src_dir.rglob("*.py")):
        rel = py_file.relative_to(origem)
        if "__pycache__" in rel.parts:
            continue
        dst = destino / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(py_file, dst)

    if incluir_pdm:
        pdm_src = origem / "data" / "catalogo_pdm.db"
        if pdm_src.is_file():
            pdm_dst = destino / "data" / "catalogo_pdm.db"
            pdm_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pdm_src, pdm_dst)
            print(f"[OK] Catálogo PDM incluído ({pdm_src.stat().st_size / (1024 * 1024):.1f} MB).")
        else:
            print("[AVISO] data/catalogo_pdm.db não encontrado — o pacote abrirá sem catálogo pré-carregado.")


def executar_smoke_test_portatil(
    staging_app_dir: Path,
    *,
    runner: Callable[..., Any] = subprocess.run,
) -> None:
    """Valida que o Python portátil carrega bibliotecas e módulos de src/ em ambiente limpo."""
    if sys.platform != "win32":
        print("[INFO] Smoke test de execução Windows ignorado neste sistema operacional.")
        return

    py_exe = Path(staging_app_dir) / "runtime" / "python" / "python.exe"
    if not py_exe.is_file():
        raise FileNotFoundError(f"Executável portátil não encontrado: {py_exe}")

    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUTF8"] = "1"

    codigo = (
        "import requests, streamlit, pandas, openpyxl, pypdf, docx, "
        "src.regras, src.cestas, src.equivalencia, src.parecer_docx, src.ia_equivalencia; "
        "print('SMOKE_PORTATIL_OK')"
    )
    print("Executando smoke test com o Python 3.12 portátil isolado...")
    res = runner(
        [str(py_exe), "-c", codigo],
        cwd=str(staging_app_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    saida = (getattr(res, "stdout", "") or "") + (getattr(res, "stderr", "") or "")
    if getattr(res, "returncode", 1) != 0 or "SMOKE_PORTATIL_OK" not in saida:
        raise RuntimeError(f"Smoke test do pacote portátil falhou:\n{saida}")
    print("[OK] Smoke test aprovado (todas as bibliotecas e módulos src/ carregaram).")


def auditar_zip_portatil(
    zip_path: Path,
    nome_pasta_raiz: str = NOME_PASTA_RAIZ_PADRAO,
) -> list[str]:
    """Audita integridade, formato do .bat e ausência de dados sensíveis dentro do ZIP."""
    violacoes: list[str] = []
    caminho = Path(zip_path)
    if not caminho.is_file():
        return [f"Arquivo ZIP não encontrado: {caminho}"]

    prefixo_raiz = f"{nome_pasta_raiz}/"
    prefixo_runtime = f"{nome_pasta_raiz}/runtime/python/"

    obrigatorios = {
        f"{nome_pasta_raiz}/{ARQUIVO_BAT_PORTATIL}",
        f"{nome_pasta_raiz}/{ARQUIVO_LEIA_ME_PORTATIL}",
        f"{nome_pasta_raiz}/app.py",
        f"{nome_pasta_raiz}/.streamlit/config.toml",
        f"{nome_pasta_raiz}/src/regras.py",
        f"{nome_pasta_raiz}/data/municipios_ibge.csv",
        f"{nome_pasta_raiz}/runtime/python/python.exe",
        f"{nome_pasta_raiz}/runtime/python/python312._pth",
    }

    with zipfile.ZipFile(caminho, "r") as zf:
        nomes = set(zf.namelist())

        for item in sorted(obrigatorios):
            if item not in nomes:
                violacoes.append(f"Arquivo obrigatório ausente no ZIP: {item}")

        for nome in sorted(nomes):
            norm = nome.replace("\\", "/")
            if norm.startswith("/") or ".." in norm.split("/"):
                violacoes.append(f"Caminho inseguro dentro do ZIP: {nome}")
                continue
            if not norm.startswith(prefixo_raiz):
                violacoes.append(f"Entrada fora da pasta raiz '{nome_pasta_raiz}/': {nome}")
                continue

            partes = norm.split("/")
            nome_arq = partes[-1].lower()
            if nome_arq in NOMES_PROIBIDOS_GLOBAL:
                violacoes.append(f"Arquivo sensível proibido encontrado no ZIP: {nome}")
                continue

            if not norm.startswith(prefixo_runtime):
                partes_pasta = {p.lower() for p in partes[1:-1]}
                proibidas_hit = partes_pasta & PASTAS_PROIBIDAS_APP
                if proibidas_hit:
                    violacoes.append(
                        f"Pasta proibida fora do runtime ({sorted(proibidas_hit)}): {nome}"
                    )
                elif nome_arq.startswith(".env") or Path(nome_arq).suffix in EXTENSOES_PROIBIDAS_APP:
                    violacoes.append(f"Extensão/arquivo proibido fora do runtime: {nome}")

        bat_entry = f"{nome_pasta_raiz}/{ARQUIVO_BAT_PORTATIL}"
        if bat_entry in nomes:
            bat_raw = zf.read(bat_entry)
            if bat_raw.startswith(b"\xef\xbb\xbf"):
                violacoes.append(f"{ARQUIVO_BAT_PORTATIL} não pode ter BOM UTF-8.")
            if b"\r\n" not in bat_raw or b"\n" in bat_raw.replace(b"\r\n", b""):
                violacoes.append(f"{ARQUIVO_BAT_PORTATIL} deve usar exclusivamente quebras CRLF.")
            try:
                bat_txt = bat_raw.decode("ascii")
            except UnicodeDecodeError:
                violacoes.append(f"{ARQUIVO_BAT_PORTATIL} deve conter apenas caracteres ASCII.")
                bat_txt = ""
            if bat_txt:
                if "--server.address 127.0.0.1" not in bat_txt:
                    violacoes.append(f"{ARQUIVO_BAT_PORTATIL} deve fixar --server.address 127.0.0.1.")
                if r"runtime\python\python.exe" not in bat_txt:
                    violacoes.append(f"{ARQUIVO_BAT_PORTATIL} deve invocar runtime\\python\\python.exe.")

        pth_entry = f"{nome_pasta_raiz}/runtime/python/python312._pth"
        if pth_entry in nomes:
            pth_txt = zf.read(pth_entry).decode("utf-8", errors="ignore")
            for trecho in ("import site", r"Lib\site-packages", r"..\.."):
                if trecho not in pth_txt:
                    violacoes.append(f"python312._pth não contém diretiva obrigatória: {trecho!r}")

    return violacoes


def _compactar_pasta(pasta_raiz: Path, destino_zip: Path) -> None:
    destino_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for arq in sorted(pasta_raiz.rglob("*")):
            if not arq.is_file():
                continue
            arcname = f"{pasta_raiz.name}/{arq.relative_to(pasta_raiz).as_posix()}"
            zf.write(arq, arcname=arcname)


def gerar_pacote_portatil(
    project_dir: Path = ROOT_DIR,
    *,
    versao: str = "dev",
    saida_dir: Path | None = None,
    cache_download_dir: Path | None = None,
    incluir_pdm: bool = True,
    pular_smoke_test: bool = False,
    gerar_notas: bool = False,
    nome_pasta_raiz: str = NOME_PASTA_RAIZ_PADRAO,
    python_embed_url: str = URL_PYTHON_EMBED,
    python_embed_sha256: str = SHA256_PYTHON_EMBED,
    fetcher: Callable[[str, int], bytes] | None = None,
    runner: Callable[..., Any] = subprocess.run,
) -> Path:
    """Orquestra a criação, teste e auditoria do ZIP portátil para Windows."""
    versao_ok = validar_versao_release(versao)
    proj = Path(project_dir).resolve()
    destino_saida = (Path(saida_dir) if saida_dir is not None else proj / "dist").resolve()
    cache_dir = (
        Path(cache_download_dir)
        if cache_download_dir is not None
        else Path(tempfile.gettempdir()) / "busca_atas_portatil_cache"
    )
    embed_zip = cache_dir / f"python-{VERSAO_PYTHON_PORTATIL}-embed-amd64.zip"

    dependencias = carregar_dependencias_runtime(proj / "requirements.txt")
    baixar_python_embeddable(
        embed_zip,
        url=python_embed_url,
        sha256_esperado=python_embed_sha256,
        fetcher=fetcher,
    )

    nome_zip = f"BuscaAtas-Windows-Portatil-{versao_ok}.zip"
    zip_final = destino_saida / nome_zip

    with tempfile.TemporaryDirectory(prefix="busca_atas_portatil_") as tmp:
        staging_root = Path(tmp) / nome_pasta_raiz
        python_dir = staging_root / "runtime" / "python"
        site_packages = python_dir / "Lib" / "site-packages"

        _extrair_zip_seguro(embed_zip, python_dir)
        configurar_pth_embeddable(python_dir)
        instalar_dependencias_portateis(site_packages, dependencias, runner=runner)
        copiar_arquivos_aplicacao(proj, staging_root, incluir_pdm=incluir_pdm)

        (staging_root / ARQUIVO_BAT_PORTATIL).write_bytes(gerar_conteudo_bat_portatil())
        (staging_root / ARQUIVO_LEIA_ME_PORTATIL).write_bytes(
            gerar_leia_me_portatil(versao_ok).encode("utf-8")
        )

        if not pular_smoke_test:
            executar_smoke_test_portatil(staging_root, runner=runner)

        print(f"Compactando pacote em {zip_final}...")
        _compactar_pasta(staging_root, zip_final)

    violacoes = auditar_zip_portatil(zip_final, nome_pasta_raiz=nome_pasta_raiz)
    if violacoes:
        zip_final.unlink(missing_ok=True)
        detalhe = "\n  - ".join(violacoes)
        raise RuntimeError(f"Auditoria do pacote portátil reprovada:\n  - {detalhe}")

    sha_zip = calcular_sha256_arquivo(zip_final)
    destino_saida.mkdir(parents=True, exist_ok=True)
    (destino_saida / "SHA256SUMS.txt").write_text(f"{sha_zip}  {nome_zip}\n", encoding="utf-8")
    if gerar_notas:
        (destino_saida / "RELEASE_NOTES.md").write_text(
            gerar_notas_release(versao_ok, nome_zip, sha_zip),
            encoding="utf-8",
        )

    tamanho_mb = zip_final.stat().st_size / (1024 * 1024)
    print(f"[OK] Pacote portátil gerado e auditado: {zip_final} ({tamanho_mb:.1f} MB)")
    print(f"[OK] SHA-256: {sha_zip}")
    return zip_final


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera o pacote portátil do Busca Atas para Windows (Python 3.12 embutido)."
    )
    parser.add_argument("--versao", default="dev", help="Versão do pacote (ex.: v1.0.0).")
    parser.add_argument(
        "--dir-projeto",
        type=Path,
        default=ROOT_DIR,
        help="Pasta raiz do repositório Busca Atas.",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=ROOT_DIR / "dist",
        help="Pasta de saída do ZIP e SHA256SUMS.txt.",
    )
    parser.add_argument(
        "--cache-download",
        type=Path,
        default=None,
        help="Pasta opcional para cache do ZIP oficial do Python Embeddable.",
    )
    parser.add_argument(
        "--sem-pdm",
        action="store_true",
        help="Não incluir data/catalogo_pdm.db no pacote.",
    )
    parser.add_argument(
        "--pular-smoke-test",
        action="store_true",
        help="Pula a verificação de importação no Python embutido.",
    )
    parser.add_argument(
        "--gerar-notas-release",
        action="store_true",
        help="Gera também dist/RELEASE_NOTES.md para publicação no GitHub Releases.",
    )
    args = parser.parse_args(argv)

    gerar_pacote_portatil(
        project_dir=args.dir_projeto,
        versao=args.versao,
        saida_dir=args.saida,
        cache_download_dir=args.cache_download,
        incluir_pdm=not args.sem_pdm,
        pular_smoke_test=args.pular_smoke_test,
        gerar_notas=args.gerar_notas_release,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

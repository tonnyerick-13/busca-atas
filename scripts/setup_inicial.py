"""Instalacao inicial guiada do Busca Atas (apenas biblioteca padrao do Python).

Exige confirmacao explicita S ou N do usuario antes de criar o ambiente virtual
(.venv), instalar dependencias de requirements.txt ou baixar o catalogo de PDMs.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

ROOT_DIR = Path(__file__).resolve().parent.parent
VERSAO_MINIMA_PYTHON = (3, 11)
ARQUIVO_HASH = ".setup_hash"
CODIGO_PRONTO = 0
CODIGO_ERRO = 1
CODIGO_CANCELADO = 2
CODIGO_PENDENTE = 10

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def calcular_hash_requirements(req_path: Path) -> str:
    """Calcula SHA-256 normalizado (LF) do arquivo requirements.txt."""
    conteudo = req_path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(conteudo).hexdigest()


def caminho_executavel_venv(venv_dir: Path, nome: str) -> Path:
    """Retorna o caminho esperado de um executavel dentro de .venv."""
    if sys.platform.startswith("win"):
        return venv_dir / "Scripts" / f"{nome}.exe"
    return venv_dir / "bin" / nome


def ambiente_esta_pronto(project_dir: Path) -> bool:
    """Verifica se .venv, streamlit e o hash de requirements.txt estao em dia."""
    req_path = project_dir / "requirements.txt"
    venv_dir = project_dir / ".venv"
    hash_path = venv_dir / ARQUIVO_HASH
    if not req_path.is_file():
        return False
    if not caminho_executavel_venv(venv_dir, "python").is_file():
        return False
    if not caminho_executavel_venv(venv_dir, "streamlit").is_file():
        return False
    if not hash_path.is_file():
        return False
    try:
        salvo = hash_path.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return salvo == calcular_hash_requirements(req_path)


def marcar_ambiente_pronto(project_dir: Path) -> bool:
    """Registra o hash atual de requirements.txt caso .venv ja tenha streamlit."""
    req_path = project_dir / "requirements.txt"
    venv_dir = project_dir / ".venv"
    if not req_path.is_file():
        return False
    if not caminho_executavel_venv(venv_dir, "streamlit").is_file():
        return False
    hash_path = venv_dir / ARQUIVO_HASH
    hash_path.write_text(calcular_hash_requirements(req_path) + "\n", encoding="utf-8")
    return True


def solicitar_confirmacao_sn(
    mensagem: str = "Deseja continuar com a instalação agora? [S/N]: ",
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[..., Any] = print,
) -> bool:
    """Aceita somente S/s ou N/n; repete a pergunta em qualquer outra entrada."""
    while True:
        try:
            resposta = str(input_fn(mensagem)).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print_fn()
            return False
        if resposta == "s":
            return True
        if resposta == "n":
            return False
        print_fn("Resposta inválida. Digite apenas S (Sim) ou N (Não).")


def _exibir_resumo_instalacao(
    project_dir: Path,
    venv_dir: Path,
    atualizacao: bool,
    print_fn: Callable[..., Any],
) -> None:
    print_fn("=" * 64)
    print_fn("  Busca Atas — Configuração inicial")
    print_fn("=" * 64)
    if atualizacao:
        print_fn("As dependências do projeto foram atualizadas ou ainda não estão")
        print_fn("completas nesta pasta.")
    else:
        print_fn("Esta parece ser a primeira execução do Busca Atas nesta pasta.")
    print_fn("")
    print_fn("O que será feito (apenas dentro desta pasta, sem administrador):")
    if not venv_dir.exists():
        print_fn(f"  1. Criar ambiente virtual isolado em: {venv_dir}")
    else:
        print_fn(f"  1. Atualizar ambiente virtual isolado em: {venv_dir}")
    print_fn("  2. Instalar as bibliotecas gratuitas listadas em requirements.txt")
    print_fn("     (requests, streamlit, pandas, openpyxl, pypdf, python-docx, pytest)")
    print_fn("  3. Preparar a base local leve (municípios IBGE e catálogo PDM)")
    print_fn("     — se a API do governo estiver instável, o app abre mesmo assim.")
    print_fn("")
    print_fn(f"Pasta do projeto: {project_dir}")
    print_fn("Nenhuma configuração global do seu sistema será alterada.")
    print_fn("=" * 64)


def executar_setup(
    project_dir: Path,
    *,
    python_base: str = sys.executable,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[..., Any] = print,
    runner: Callable[..., Any] = subprocess.run,
    forcar: bool = False,
) -> int:
    """Executa o fluxo completo de instalacao com confirmacao obrigatoria S/N."""
    project_dir = Path(project_dir).resolve()
    req_path = project_dir / "requirements.txt"
    venv_dir = project_dir / ".venv"

    if not req_path.is_file():
        print_fn(f"[ERRO] Arquivo requirements.txt não encontrado em {project_dir}.")
        return CODIGO_ERRO

    if not forcar and ambiente_esta_pronto(project_dir):
        return CODIGO_PRONTO

    if sys.version_info < VERSAO_MINIMA_PYTHON:
        atual = f"{sys.version_info.major}.{sys.version_info.minor}"
        minimo = f"{VERSAO_MINIMA_PYTHON[0]}.{VERSAO_MINIMA_PYTHON[1]}"
        print_fn(
            f"[ERRO] Python {atual} detectado. É necessário Python {minimo} ou superior."
        )
        return CODIGO_ERRO

    atualizacao = venv_dir.exists()
    _exibir_resumo_instalacao(project_dir, venv_dir, atualizacao, print_fn)

    if not solicitar_confirmacao_sn(input_fn=input_fn, print_fn=print_fn):
        print_fn("Instalação cancelada pelo usuário. Nenhuma alteração foi feita.")
        return CODIGO_CANCELADO

    if not venv_dir.exists():
        print_fn("\n[1/3] Criando ambiente virtual isolado (.venv)...")
        res_venv = runner([python_base, "-m", "venv", str(venv_dir)], cwd=str(project_dir))
        if getattr(res_venv, "returncode", 1) != 0:
            print_fn("[ERRO] Não foi possível criar o ambiente virtual (.venv).")
            return CODIGO_ERRO
    else:
        print_fn("\n[1/3] Ambiente virtual (.venv) já existente — reutilizando.")

    py_venv = caminho_executavel_venv(venv_dir, "python")
    print_fn("\n[2/3] Instalando bibliotecas de requirements.txt...")
    res_pip = runner(
        [str(py_venv), "-m", "pip", "install", "-r", str(req_path)],
        cwd=str(project_dir),
    )
    if getattr(res_pip, "returncode", 1) != 0:
        print_fn(
            "[ERRO] Falha ao instalar as bibliotecas. Verifique sua conexão com a internet "
            "(ou configurações de proxy da rede) e tente novamente."
        )
        return CODIGO_ERRO

    hash_path = venv_dir / ARQUIVO_HASH
    hash_path.write_text(calcular_hash_requirements(req_path) + "\n", encoding="utf-8")

    script_dados = project_dir / "scripts" / "preparar_dados_fase2.py"
    if script_dados.is_file():
        print_fn("\n[3/3] Preparando dados locais (municípios IBGE e catálogo PDM)...")
        res_dados = runner([str(py_venv), str(script_dados)], cwd=str(project_dir))
        if getattr(res_dados, "returncode", 0) != 0:
            print_fn(
                "[AVISO] Não foi possível concluir a sincronização do Catálogo PDM agora "
                "(possível instabilidade da API do governo). O Busca Atas abrirá normalmente "
                "e você pode atualizar o catálogo depois em 'Configurações' ou na busca por PDM."
            )
    else:
        print_fn("\n[3/3] Script de dados locais não encontrado — etapa ignorada.")

    print_fn("\n[OK] Configuração inicial concluída com sucesso!")
    return CODIGO_PRONTO


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Configuração inicial guiada do Busca Atas (confirmação S/N)."
    )
    parser.add_argument(
        "--dir-projeto",
        type=Path,
        default=ROOT_DIR,
        help="Pasta raiz do projeto (padrão: pasta pai de scripts/).",
    )
    parser.add_argument(
        "--verificar",
        action="store_true",
        help="Apenas verifica se .venv está pronto (exit 0=sim, 10=não).",
    )
    parser.add_argument(
        "--marcar-pronto",
        action="store_true",
        help="Grava .venv/.setup_hash se streamlit já estiver instalado.",
    )
    parser.add_argument(
        "--forcar",
        action="store_true",
        help="Executa o fluxo de confirmação e instalação mesmo se já estiver pronto.",
    )
    args = parser.parse_args(argv)
    proj = args.dir_projeto.resolve()

    if args.verificar:
        return CODIGO_PRONTO if ambiente_esta_pronto(proj) else CODIGO_PENDENTE

    if args.marcar_pronto:
        if marcar_ambiente_pronto(proj):
            print("[OK] Hash de requirements.txt registrado em .venv/.setup_hash.")
            return CODIGO_PRONTO
        print("[ERRO] Ambiente .venv ainda não possui streamlit instalado.")
        return CODIGO_ERRO

    return executar_setup(proj, forcar=args.forcar)


if __name__ == "__main__":
    raise SystemExit(main())

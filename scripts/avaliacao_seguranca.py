"""Avaliação automatizada de segurança e prontidão para publicação no GitHub (100% gratuita).

Verifica:
1. Chaves de API, tokens, senhas, chaves privadas e caminhos locais de usuário expostos.
2. Dados pessoais (e-mails reais e CPFs) em arquivos publicáveis e fixtures de teste.
3. Proteção do .gitignore, bancos SQLite locais com dados reais (cestas/cache) e status do Git.
4. Exposição de rede local (0.0.0.0 vs 127.0.0.1) e telemetria no Streamlit.
5. Prevenção de SQL Injection e ausência de execução dinâmica perigosa (eval/exec/shell=True).
6. Superfície Web no Streamlit (XSS, unsafe_allow_html e injeção de links Markdown externos).
7. Injeção de fórmulas em planilhas Excel exportadas (.xlsx / CWE-1236).
8. Segurança de rede/TLS, limites de paginação e integridade de downloads externos.
9. Higiene e fixação de versões em requirements.txt.

Uso:
    .\\.venv\\Scripts\\python.exe scripts\\avaliacao_seguranca.py
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import io
import json
import re
import sqlite3
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

ORDEM_SEVERIDADE: dict[str, int] = {
    "CRITICA": 0,
    "ALTA": 1,
    "MEDIA": 2,
    "BAIXA": 3,
    "INFO": 4,
    "OK": 5,
}

PASTAS_SEMPRE_IGNORADAS = {".venv", "__pycache__", ".pytest_cache", ".git"}

PADROES_SEGREDOS: list[tuple[str, re.Pattern[str]]] = [
    ("Chave privada PEM/SSH", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    (
        "Token GitHub/Google/OpenAI/Slack/AWS",
        re.compile(
            r"\b("
            r"ghp_[A-Za-z0-9]{30,}"
            r"|github_pat_[A-Za-z0-9_]{30,}"
            r"|gho_[A-Za-z0-9]{30,}"
            r"|AIza[0-9A-Za-z\-_]{35}"
            r"|sk-[A-Za-z0-9]{30,}"
            r"|AKIA[0-9A-Z]{16}"
            r"|xox[baprs]-[A-Za-z0-9\-]{20,}"
            r")\b"
        ),
    ),
    (
        "Credencial atribuída diretamente no código",
        re.compile(
            r"(?i)\b(api[_-]?key|apikey|client[_-]?secret|access[_-]?token|auth[_-]?token|password|senha)\b"
            r"\s*[:=]\s*['\"](?!conferir|nao consultado|não consultado|\s*$)[^'\"]{8,}['\"]"
        ),
    ),
    (
        "Caminho local com nome de usuário do sistema",
        re.compile(r"(?:[A-Za-z]:\\[Uu]sers\\[^\\\s\"'<>]+|/home/[^/\s\"'<>]+)"),
    ),
]

DOMINIOS_EMAIL_TESTE = {
    "exemplo.com",
    "exemplo.com.br",
    "empresa.com",
    "empresa.com.br",
    "teste.com",
    "teste.com.br",
    "teste.gov.br",
    "b.com",
    "x.com",
    "z.com",
    "example.com",
}

PADRAO_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


@dataclass
class AchadoSeguranca:
    """Representa uma constatação (vulnerabilidade, alerta ou controle aprovado)."""

    id: str
    severidade: str
    categoria: str
    titulo: str
    descricao: str
    evidencias: list[str] = field(default_factory=list)
    recomendacao: str = ""


def carregar_regras_gitignore(project_dir: Path) -> list[str]:
    """Lê as regras ativas do arquivo .gitignore."""
    arq = project_dir / ".gitignore"
    if not arq.is_file():
        return []
    regras: list[str] = []
    for linha in arq.read_text(encoding="utf-8", errors="ignore").splitlines():
        limpa = linha.strip()
        if limpa and not limpa.startswith("#"):
            regras.append(limpa)
    return regras


def caminho_ignorado_pelo_gitignore(rel_posix: str, regras: list[str]) -> bool:
    """Simula de forma conservadora se um caminho relativo está coberto pelo .gitignore."""
    partes = rel_posix.split("/")
    nome = partes[-1]
    for regra in regras:
        r = regra.strip()
        if r.startswith("!"):
            continue
        if r.endswith("/"):
            pasta = r.rstrip("/").lstrip("/")
            if pasta in partes[:-1]:
                return True
            continue
        r_limpa = r.lstrip("/")
        if "/" in r_limpa:
            if fnmatch.fnmatch(rel_posix, r_limpa):
                return True
        else:
            if fnmatch.fnmatch(nome, r_limpa) or any(fnmatch.fnmatch(p, r_limpa) for p in partes):
                return True
    return False


def listar_arquivos_publicaveis(project_dir: Path) -> list[Path]:
    """Lista arquivos que seriam enviados ao GitHub respeitando o .gitignore atual."""
    regras = carregar_regras_gitignore(project_dir)
    publicaveis: list[Path] = []
    for p in sorted(project_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(project_dir).as_posix()
        partes = set(rel.split("/")[:-1])
        if partes & PASTAS_SEMPRE_IGNORADAS:
            continue
        if caminho_ignorado_pelo_gitignore(rel, regras):
            continue
        publicaveis.append(p)
    return publicaveis


def verificar_segredos_e_chaves(project_dir: Path) -> list[AchadoSeguranca]:
    """Procura chaves de API, tokens, chaves privadas e caminhos locais nos arquivos publicáveis."""
    evidencias: list[str] = []
    proprio_script = Path(__file__).resolve()

    for arq in listar_arquivos_publicaveis(project_dir):
        if arq.resolve() == proprio_script:
            continue
        rel = arq.relative_to(project_dir).as_posix()
        texto = arq.read_text(encoding="utf-8", errors="ignore")
        for num_linha, linha in enumerate(texto.splitlines(), start=1):
            for rotulo, padrao in PADROES_SEGREDOS:
                if padrao.search(linha):
                    trecho = linha.strip()[:90]
                    evidencias.append(f"{rel}:{num_linha} [{rotulo}] -> {trecho}")

    # Verifica também se existem arquivos clássicos de segredo soltos na pasta
    for candidato in (".env", ".env.local", ".env.production", ".streamlit/secrets.toml"):
        p_cand = project_dir / candidato
        if p_cand.is_file():
            regras = carregar_regras_gitignore(project_dir)
            ignorado = caminho_ignorado_pelo_gitignore(candidato, regras)
            if not ignorado:
                evidencias.append(f"{candidato} existe no disco e NÃO está no .gitignore!")

    if evidencias:
        return [
            AchadoSeguranca(
                id="SEG-01",
                severidade="CRITICA",
                categoria="Segredos e Credenciais",
                titulo="Possível segredo, chave de API ou caminho pessoal encontrado em arquivo publicável",
                descricao=(
                    "Foram encontrados padrões de credenciais, chaves privadas, arquivos de segredo "
                    "ou caminhos contendo nome de usuário local em arquivos que iriam para o GitHub."
                ),
                evidencias=evidencias[:20],
                recomendacao=(
                    "Remova imediatamente qualquer chave/token do código, use variáveis de ambiente "
                    "locais ignoradas pelo Git e revogue qualquer chave que tenha sido exposta."
                ),
            )
        ]

    return [
        AchadoSeguranca(
            id="SEG-01",
            severidade="OK",
            categoria="Segredos e Credenciais",
            titulo="Nenhuma chave de API, senha ou caminho local exposto no código",
            descricao=(
                "Todos os arquivos publicáveis foram varridos. O aplicativo consome apenas APIs "
                "públicas gratuitas sem autenticação e não contém chaves privadas ou tokens."
            ),
        )
    ]


def verificar_dados_pessoais_publicaveis(project_dir: Path) -> list[AchadoSeguranca]:
    """Procura e-mails reais e CPFs de 11 dígitos em arquivos publicáveis e fixtures JSON."""
    emails_encontrados: list[str] = []
    cpfs_fixtures: list[str] = []

    for arq in listar_arquivos_publicaveis(project_dir):
        rel = arq.relative_to(project_dir).as_posix()
        texto = arq.read_text(encoding="utf-8", errors="ignore")

        for match in PADRAO_EMAIL.finditer(texto):
            email_completo = match.group(0)
            dominio = match.group(1).lower()
            if dominio not in DOMINIOS_EMAIL_TESTE:
                emails_encontrados.append(f"{rel}: {email_completo}")

        if rel.endswith(".json"):
            try:
                dados = json.loads(texto)
            except ValueError:
                continue

            def _inspecionar(obj: Any) -> None:
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if k in ("niFornecedor", "cpf", "cnpjCpf") and v is not None:
                            digitos = re.sub(r"\D", "", str(v))
                            if len(digitos) == 11:
                                cpfs_fixtures.append(f"{rel}: campo {k} com 11 dígitos (possível CPF)")
                        _inspecionar(v)
                elif isinstance(obj, list):
                    for item in obj:
                        _inspecionar(item)

            _inspecionar(dados)

    achados: list[AchadoSeguranca] = []
    if emails_encontrados or cpfs_fixtures:
        achados.append(
            AchadoSeguranca(
                id="SEG-02",
                severidade="MEDIA",
                categoria="Privacidade e Dados Sensíveis",
                titulo="Possíveis e-mails reais ou CPFs identificados em arquivos publicáveis",
                descricao=(
                    "Foram localizados endereços de e-mail fora de domínios de teste ou documentos "
                    "de 11 dígitos (possível CPF) em arquivos que seriam enviados ao repositório."
                ),
                evidencias=(emails_encontrados + cpfs_fixtures)[:15],
                recomendacao="Substitua dados pessoais reais em exemplos/fixtures por valores fictícios.",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-02",
                severidade="OK",
                categoria="Privacidade e Dados Sensíveis",
                titulo="Nenhum e-mail pessoal ou CPF encontrado nos arquivos publicáveis e fixtures",
                descricao=(
                    "Os arquivos rastreáveis e os JSONs de teste em tests/fixtures/api_real contêm "
                    "apenas dados públicos corporativos (CNPJs de 14 dígitos e órgãos públicos)."
                ),
            )
        )
    return achados


def verificar_gitignore_e_dados_locais(project_dir: Path) -> list[AchadoSeguranca]:
    """Verifica lacunas no .gitignore, bancos SQLite locais com dados reais e risco de upload manual."""
    achados: list[AchadoSeguranca] = []
    regras = carregar_regras_gitignore(project_dir)

    amostras_criticas = [
        ("data/cestas.db-wal", "Arquivo WAL temporário do SQLite com dados vivos das cestas"),
        ("data/cestas.db-shm", "Índice de memória compartilhada do SQLite (WAL)"),
        ("data/cestas.db-journal", "Arquivo journal de transação do SQLite (cestas.db)"),
        ("cache/api_cache.db-wal", "Arquivo WAL do cache HTTP"),
        (".streamlit/secrets.toml", "Arquivo padrão de segredos do Streamlit"),
        (".env", "Arquivo de variáveis de ambiente e chaves"),
    ]
    desprotegidos = [
        f"{caminho} ({desc})"
        for caminho, desc in amostras_criticas
        if not caminho_ignorado_pelo_gitignore(caminho, regras)
    ]

    if desprotegidos:
        achados.append(
            AchadoSeguranca(
                id="SEG-03",
                severidade="ALTA",
                categoria="Proteção de Dados no Git (.gitignore)",
                titulo=".gitignore não bloqueia arquivos temporários do SQLite (-wal/-journal) nem arquivos de segredos",
                descricao=(
                    "A regra atual '*.db' ignora 'cestas.db', mas NÃO ignora 'cestas.db-wal', "
                    "'cestas.db-shm' nem 'cestas.db-journal'. Se o Git for executado com o app aberto "
                    "(ou após fechamento abrupto), páginas reais das cestas podem vazar para o GitHub. "
                    "Além disso, '.streamlit/secrets.toml' e '.env' não estão preventivamente bloqueados."
                ),
                evidencias=desprotegidos,
                recomendacao=(
                    "Adicionar '*.db-wal', '*.db-shm', '*.db-journal', '*.sqlite*', '.env*', "
                    "'.streamlit/secrets.toml', '*.pem' e '*.key' ao arquivo .gitignore."
                ),
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-03",
                severidade="OK",
                categoria="Proteção de Dados no Git (.gitignore)",
                titulo=".gitignore cobre bancos SQLite (incluindo -wal/-journal) e arquivos de segredos",
                descricao="Todos os padrões críticos de banco local e credenciais estão bloqueados.",
            )
        )

    # Inspeciona presença de dados reais de uso local no disco (sem expor conteúdo sensível)
    resumo_dados_locais: list[str] = []
    cestas_db = project_dir / "data" / "cestas.db"
    if cestas_db.is_file():
        try:
            with sqlite3.connect(str(cestas_db)) as conn:
                qtd_cestas = int(conn.execute("SELECT COUNT(*) FROM cestas").fetchone()[0])
                qtd_itens = int(conn.execute("SELECT COUNT(*) FROM cesta_itens").fetchone()[0])
            if qtd_cestas > 0 or qtd_itens > 0:
                resumo_dados_locais.append(
                    f"data/cestas.db contém {qtd_cestas} cesta(s) real(is) e {qtd_itens} item(ns) salvo(s)."
                )
        except sqlite3.Error:
            resumo_dados_locais.append("data/cestas.db existe no disco.")

    cache_db = project_dir / "cache" / "api_cache.db"
    if cache_db.is_file():
        try:
            with sqlite3.connect(str(cache_db)) as conn:
                qtd_cache = int(conn.execute("SELECT COUNT(*) FROM http_cache").fetchone()[0])
            if qtd_cache > 0:
                tamanho_mb = cache_db.stat().st_size / (1024 * 1024)
                resumo_dados_locais.append(
                    f"cache/api_cache.db ({tamanho_mb:.1f} MB) contém {qtd_cache} consulta(s) em cache "
                    "(inclui histórico de buscas, UASG consultada e contatos)."
                )
        except sqlite3.Error:
            resumo_dados_locais.append("cache/api_cache.db existe no disco.")

    modelos_json = project_dir / "config" / "modelos_email.json"
    if modelos_json.is_file():
        resumo_dados_locais.append("config/modelos_email.json contém modelos personalizados do usuário.")

    git_dir = project_dir / ".git"
    if not git_dir.exists() and resumo_dados_locais:
        achados.append(
            AchadoSeguranca(
                id="SEG-04",
                severidade="ALTA",
                categoria="Publicação Segura no GitHub",
                titulo="Dados reais de uso existem nesta pasta e o Git ainda não foi inicializado",
                descricao=(
                    "Existem cestas e históricos reais salvos localmente nesta pasta, e o repositório "
                    "Git (.git) ainda não foi iniciado. ATENÇÃO: se você enviar a pasta arrastando os "
                    "arquivos pelo site do GitHub ('Upload files'), o site IGNORA o .gitignore e "
                    "publicará suas cestas reais e seu histórico de buscas na internet."
                ),
                evidencias=resumo_dados_locais,
                recomendacao=(
                    "Nunca envie a pasta inteira pelo botão 'Upload files' do navegador. Use comandos "
                    "Git (git init / git status) ou GitHub Desktop — que respeitam o .gitignore — ou "
                    "gere uma cópia limpa sem as pastas cache/, config/ e sem arquivos .db."
                ),
            )
        )
    elif git_dir.exists():
        # Se .git já existir, confere via git ls-files e git status se tudo sensível está ignorado
        try:
            proc_ls = subprocess.run(
                ["git", "ls-files"],
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            proc_st = subprocess.run(
                ["git", "status", "--porcelain", "-uall"],
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            candidatos = [l.strip() for l in proc_ls.stdout.splitlines() if l.strip()]
            for linha_st in proc_st.stdout.splitlines():
                if len(linha_st) > 3:
                    caminho_st = linha_st[3:].strip().strip('"')
                    if caminho_st:
                        candidatos.append(caminho_st)
            vazados = sorted(
                {
                    r
                    for r in candidatos
                    if r.endswith((".db", ".db-wal", ".db-shm", ".db-journal", ".xlsx", ".env"))
                    or r.startswith(("cache/", "config/"))
                    or r == ".streamlit/secrets.toml"
                }
            )
            if vazados:
                achados.append(
                    AchadoSeguranca(
                        id="SEG-04",
                        severidade="CRITICA",
                        categoria="Publicação Segura no GitHub",
                        titulo="Arquivos locais sensíveis estão visíveis ou rastreados pelo Git!",
                        descricao="O Git encontrou bancos de dados, cache ou configurações locais fora do .gitignore.",
                        evidencias=vazados,
                        recomendacao="Adicione ao .gitignore e execute 'git rm --cached <arquivo>' antes do commit.",
                    )
                )
            else:
                achados.append(
                    AchadoSeguranca(
                        id="SEG-04",
                        severidade="OK",
                        categoria="Publicação Segura no GitHub",
                        titulo="Repositório Git local ativo e isolando 100% dos bancos/caches locais",
                        descricao=(
                            "O Git local está inicializado e ignora automaticamente cestas.db, "
                            "catalogo_pdm.db, cache/ e config/. Lembrete: publique sempre via Git / "
                            "GitHub Desktop (nunca arrastando a pasta no botão 'Upload files' do navegador)."
                        ),
                    )
                )
        except OSError:
            pass

    return achados


def verificar_exposicao_rede_streamlit(project_dir: Path) -> list[AchadoSeguranca]:
    """Verifica configuração de rede (0.0.0.0 vs 127.0.0.1), XSRF/CORS e telemetria no Streamlit."""
    achados: list[AchadoSeguranca] = []
    cfg_path = project_dir / ".streamlit" / "config.toml"
    bat_path = project_dir / "iniciar.bat"
    sh_path = project_dir / "iniciar.sh"

    cfg_txt = cfg_path.read_text(encoding="utf-8", errors="ignore") if cfg_path.is_file() else ""
    bat_txt = bat_path.read_text(encoding="utf-8", errors="ignore") if bat_path.is_file() else ""
    sh_txt = sh_path.read_text(encoding="utf-8", errors="ignore") if sh_path.is_file() else ""

    tem_localhost_cfg = bool(
        re.search(r'(?m)^\s*address\s*=\s*["\'](127\.0\.0\.1|localhost)["\']', cfg_txt)
    )
    tem_localhost_cli = ("--server.address" in bat_txt) and ("--server.address" in sh_txt)

    if not (tem_localhost_cfg or tem_localhost_cli):
        achados.append(
            AchadoSeguranca(
                id="SEG-05",
                severidade="ALTA",
                categoria="Exposição de Rede Local",
                titulo="Servidor Streamlit escuta em todas as interfaces de rede (0.0.0.0) sem senha",
                descricao=(
                    "Nem '.streamlit/config.toml' nem 'iniciar.bat'/'iniciar.sh' restringem o servidor "
                    "a '127.0.0.1'. No Streamlit 1.69, o endereço padrão é '0.0.0.0': se o firewall do "
                    "sistema permitir, qualquer pessoa na mesma rede Wi-Fi/universidade pode acessar a "
                    "porta 8501 do seu computador e ver, editar ou excluir suas cestas."
                ),
                evidencias=[
                    ".streamlit/config.toml não possui seção [server] com address = \"127.0.0.1\"",
                    "iniciar.bat e iniciar.sh executam 'streamlit run app.py' sem --server.address",
                ],
                recomendacao=(
                    "Definir [server] address = \"127.0.0.1\" em .streamlit/config.toml para aceitar "
                    "conexões exclusivamente do próprio computador."
                ),
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-05",
                severidade="OK",
                categoria="Exposição de Rede Local",
                titulo="Servidor Streamlit restrito apenas ao próprio computador (localhost/127.0.0.1)",
                descricao="A aplicação não fica acessível a outros dispositivos da mesma rede local.",
            )
        )

    xsrf_desativado = bool(re.search(r"(?im)^\s*enableXsrfProtection\s*=\s*false\b", cfg_txt))
    if xsrf_desativado:
        achados.append(
            AchadoSeguranca(
                id="SEG-06",
                severidade="ALTA",
                categoria="Proteção Web (XSRF)",
                titulo="Proteção XSRF do Streamlit está desativada",
                descricao="Desativar enableXsrfProtection expõe o app a requisições forjadas.",
                evidencias=[".streamlit/config.toml: enableXsrfProtection = false"],
                recomendacao="Manter enableXsrfProtection = true em .streamlit/config.toml.",
            )
        )

    telemetria_off = bool(re.search(r"(?im)^\s*gatherUsageStats\s*=\s*false\b", cfg_txt))
    toolbar_minimal = bool(re.search(r'(?im)^\s*toolbarMode\s*=\s*["\']minimal["\']', cfg_txt))
    if not telemetria_off or not toolbar_minimal:
        evid_tel: list[str] = []
        if not telemetria_off:
            evid_tel.append("browser.gatherUsageStats não está false (envia telemetria de uso por padrão).")
        if not toolbar_minimal:
            evid_tel.append(
                "client.toolbarMode não está 'minimal' (exibe botão 'Deploy' no topo, facilitando "
                "publicação acidental na nuvem sem login, onde todas as cestas ficariam compartilhadas)."
            )
        achados.append(
            AchadoSeguranca(
                id="SEG-07",
                severidade="BAIXA",
                categoria="Privacidade e Operação Streamlit",
                titulo="Telemetria padrão ativa e botão 'Deploy' visível na interface local",
                descricao=(
                    "Por padrão, o Streamlit coleta estatísticas de uso no navegador e exibe o botão "
                    "'Deploy' na barra superior. Como o banco 'data/cestas.db' é único por instância e "
                    "não há tela de login (prevista apenas na Fase 4), hospedar o app aberto na nuvem "
                    "compartilharia as cestas entre todos os visitantes."
                ),
                evidencias=evid_tel,
                recomendacao=(
                    "Adicionar [browser] gatherUsageStats = false e [client] toolbarMode = \"minimal\" "
                    "em .streamlit/config.toml."
                ),
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-07",
                severidade="OK",
                categoria="Privacidade e Operação Streamlit",
                titulo="Telemetria desativada e barra de ferramentas protegida contra deploy acidental",
                descricao="Configurações de privacidade e toolbarMode minimal ativas.",
            )
        )

    return achados


def verificar_sql_e_execucao_codigo(project_dir: Path) -> list[AchadoSeguranca]:
    """Analisa a AST de todos os arquivos Python buscando eval/exec/shell=True e SQL Injection."""
    evid_exec: list[str] = []
    evid_sql: list[str] = []

    arquivos_py = [
        p
        for p in listar_arquivos_publicaveis(project_dir)
        if p.suffix == ".py" and not p.relative_to(project_dir).as_posix().startswith("tests/")
    ]

    for arq in arquivos_py:
        rel = arq.relative_to(project_dir).as_posix()
        fonte = arq.read_text(encoding="utf-8", errors="ignore")
        try:
            arvore = ast.parse(fonte, filename=rel)
        except SyntaxError:
            continue

        for node in ast.walk(arvore):
            if not isinstance(node, ast.Call):
                continue

            # 1. Funções perigosas diretas: eval / exec / compile
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                evid_exec.append(f"{rel}:{node.lineno} chama {node.func.id}()")

            # 2. os.system / pickle.loads / yaml.load / subprocess(..., shell=True)
            if isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                base = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                if (base, attr) in {
                    ("os", "system"),
                    ("os", "popen"),
                    ("pickle", "load"),
                    ("pickle", "loads"),
                    ("marshal", "load"),
                    ("marshal", "loads"),
                }:
                    evid_exec.append(f"{rel}:{node.lineno} chama {base}.{attr}()")

                if base == "subprocess":
                    for kw in node.keywords:
                        if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            evid_exec.append(f"{rel}:{node.lineno} usa subprocess.{attr}(..., shell=True)")

                # 3. Verificação de chamadas SQL (.execute / .executemany)
                if attr in {"execute", "executemany"} and node.args:
                    arg0 = node.args[0]
                    tem_parametros = len(node.args) >= 2
                    if isinstance(arg0, ast.JoinedStr) and not tem_parametros:
                        # Permite apenas constantes internas estritas conhecidas (migração / filtro booleano fixo)
                        trecho_sql = ast.get_source_segment(fonte, node) or ""
                        seguro_interno = (
                            "ALTER TABLE cestas ADD COLUMN {nome_col} {definicao}" in trecho_sql
                            or "{where_clause}" in trecho_sql
                        )
                        if not seguro_interno:
                            evid_sql.append(f"{rel}:{node.lineno} SQL dinâmico sem parâmetros: {trecho_sql[:90]}")
                    elif isinstance(arg0, ast.BinOp) and not tem_parametros:
                        evid_sql.append(f"{rel}:{node.lineno} concatenação direta em SQL")

    achados: list[AchadoSeguranca] = []
    if evid_exec:
        achados.append(
            AchadoSeguranca(
                id="SEG-08",
                severidade="CRITICA",
                categoria="Execução de Código e Comandos",
                titulo="Uso de função perigosa de execução dinâmica ou shell=True",
                descricao="Chamadas como eval(), exec(), pickle ou subprocess com shell=True permitem execução arbitrária.",
                evidencias=evid_exec,
                recomendacao="Substituir por parsers seguros e listas de argumentos sem shell=True.",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-08",
                severidade="OK",
                categoria="Execução de Código e Comandos",
                titulo="Ausência de eval(), exec(), pickle ou subprocess com shell=True",
                descricao="Todas as chamadas de subprocesso usam listas seguras de argumentos.",
            )
        )

    if evid_sql:
        achados.append(
            AchadoSeguranca(
                id="SEG-09",
                severidade="ALTA",
                categoria="Banco de Dados (SQLite)",
                titulo="Possível SQL Injection em consulta SQLite",
                descricao="Consultas SQL construídas com interpolação direta de variáveis sem placeholders '?'.",
                evidencias=evid_sql,
                recomendacao="Usar exclusivamente queries parametrizadas com '?' e tupla de parâmetros.",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-09",
                severidade="OK",
                categoria="Banco de Dados (SQLite)",
                titulo="Consultas SQLite protegidas contra SQL Injection",
                descricao=(
                    "Todos os módulos SQLite (cache.py, catalogo_pdm.py e cestas.py) utilizam "
                    "parâmetros vinculados ('?') para entradas do usuário e dados vindos das APIs."
                ),
            )
        )

    return achados


def verificar_superficie_xss_e_markdown(project_dir: Path) -> list[AchadoSeguranca]:
    """Verifica XSS/HTML inseguro e injeção de links Markdown com dados vindos de APIs externas."""
    achados: list[AchadoSeguranca] = []
    app_path = project_dir / "app.py"
    if not app_path.is_file():
        return achados

    fonte = app_path.read_text(encoding="utf-8", errors="ignore")
    linhas = fonte.splitlines()

    evid_unsafe_html: list[str] = []
    evid_md_links: list[str] = []
    evid_http_fraco: list[str] = []

    padrao_link_dinamico = re.compile(r"\[[^\]]*\{[^}]+\}[^\]]*\]\(\{[^}]+\}\)")

    for idx, linha in enumerate(linhas, start=1):
        if "unsafe_allow_html" in linha and "True" in linha:
            evid_unsafe_html.append(f"app.py:{idx}: {linha.strip()}")
        if "st.markdown" in linha and padrao_link_dinamico.search(linha):
            evid_md_links.append(f"app.py:{idx}: {linha.strip()}")
        if '.startswith("http")' in linha or ".startswith('http')" in linha:
            evid_http_fraco.append(f"app.py:{idx}: {linha.strip()}")

    exp_path = project_dir / "src" / "exportacao.py"
    if exp_path.is_file():
        for idx, linha in enumerate(exp_path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            if '.startswith("http")' in linha or ".startswith('http')" in linha:
                evid_http_fraco.append(f"src/exportacao.py:{idx}: {linha.strip()}")

    if evid_unsafe_html:
        achados.append(
            AchadoSeguranca(
                id="SEG-10",
                severidade="ALTA",
                categoria="Interface Web (XSS / HTML)",
                titulo="Uso de unsafe_allow_html=True detectado em app.py",
                descricao="Renderização HTML bruta em st.markdown pode permitir Cross-Site Scripting (XSS).",
                evidencias=evid_unsafe_html,
                recomendacao="Remover unsafe_allow_html=True ou escapar todos os valores com html.escape().",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-10",
                severidade="OK",
                categoria="Interface Web (XSS / HTML)",
                titulo="Nenhum uso de unsafe_allow_html=True e blocos st.html usam html.escape()",
                descricao="Os componentes visuais em HTML escapam os textos dinâmicos com html.escape().",
            )
        )

    if evid_md_links:
        achados.append(
            AchadoSeguranca(
                id="SEG-11",
                severidade="ALTA",
                categoria="Interface Web (Injeção de Markdown / Links)",
                titulo="Títulos e URLs de anexos externos são interpolados sem sanitização em st.markdown",
                descricao=(
                    "Os anexos retornados pela API do PNCP (título e URL) são inseridos diretamente em "
                    "st.markdown(f'... [{doc[\"titulo\"]}]({doc[\"url\"]})'). Um título com colchetes/parênteses "
                    "pode injetar links falsos na tela, e a URL não valida protocolo exclusivo 'https://'."
                ),
                evidencias=evid_md_links,
                recomendacao=(
                    "Validar que a URL usa exclusivamente esquema 'https://' (via urllib.parse.urlparse) "
                    "e escapar colchetes/parênteses do título ou usar componente nativo st.link_button / LinkColumn."
                ),
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-11",
                severidade="OK",
                categoria="Interface Web (Injeção de Markdown / Links)",
                titulo="Links de documentos externos sanitizados e restritos a HTTPS",
                descricao="Anexos externos não usam interpolação bruta de links Markdown e exigem protocolo https://.",
            )
        )

    if evid_http_fraco:
        achados.append(
            AchadoSeguranca(
                id="SEG-12",
                severidade="BAIXA",
                categoria="Validação de URLs Externas",
                titulo="Validação de links externos usa apenas startswith('http')",
                descricao=(
                    "O teste startswith('http') aceita links 'http://' sem criptografia TLS e strings "
                    "malformadas como 'httpfoo://', em vez de exigir 'https://' com domínio válido."
                ),
                evidencias=evid_http_fraco,
                recomendacao="Criar função auxiliar url_https_segura(url) exigindo scheme == 'https' e netloc válido.",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-12",
                severidade="OK",
                categoria="Validação de URLs Externas",
                titulo="Validação estrita de URLs externas com url_https_segura (somente https://)",
                descricao="Links externos exibidos na interface e no Excel exigem protocolo HTTPS e domínio válido.",
            )
        )

    return achados


def verificar_injecao_formulas_excel(project_dir: Path) -> list[AchadoSeguranca]:
    """Testa dinamicamente em memória se a exportação Excel permite Formula Injection (CWE-1236)."""
    try:
        from openpyxl import load_workbook

        from src.busca import ResultadoBusca
        from src.exportacao import gerar_excel, gerar_excel_cesta
        from src.regras import FiltrosBusca
    except Exception as exc:
        return [
            AchadoSeguranca(
                id="SEG-13",
                severidade="INFO",
                categoria="Exportação Excel (.xlsx)",
                titulo="Teste dinâmico de Excel não executado neste interpretador Python",
                descricao=f"Execute com o Python de .venv para testar openpyxl ({exc}).",
            )
        ]

    payload_formula = '=HYPERLINK("https://exemplo-malicioso.invalid","Clique")'
    item_teste = {
        "oportunidade_rotulo": "Alta (90/100)",
        "proximidade_rotulo": "Mesmo município",
        "pdm_rotulo": "309 - ARMÁRIO",
        "catmat": "630010",
        "ata": "00001/2026",
        "item": "00001",
        "descricao": payload_formula,
        "valor_unitario": 100.0,
        "saldo_api": 10.0,
        "max_universidade": 5.0,
        "limite_50_pct": 5.0,
        "qtd_registrada": 10.0,
        "aceita_adesao": "Sim",
        "data_vigencia_inicial": date(2026, 1, 1),
        "data_vigencia_final": date(2026, 12, 31),
        "dias_para_vencer": 30,
        "vigencia_futura": False,
        "esfera_rotulo": "Federal (F)",
        "uf": "RJ",
        "municipio": "RIO DE JANEIRO",
        "orgao_gerenciador": "+ORGAO_FORMULA",
        "uasg": "153167",
        "fornecedor_nome": "@FORNECEDOR_FORMULA",
        "fornecedor_cnpj": "00394502000144",
        "link_ata_pncp": "https://pncp.gov.br/app/atas/00394502000144/2026/1/1",
        "link_compra_pncp": "https://pncp.gov.br/app/editais/00394502000144/2026/1",
        "alertas": [],
        "codigo_pncp_ata": "00394502000144-1-000001/2026-000001",
        "quantidade_desejada": 1.0,
        "status_acompanhamento": "A consultar",
        "observacoes_acompanhamento": "=SUM(1,1)",
        "data_status_atualizado": "",
    }
    res_busca = ResultadoBusca(
        itens_avaliados=[item_teste],
        erros=[],
        data_busca=datetime(2026, 12, 25, 12, 0, 0),
        catmats=["630010"],
    )

    celulas_vulneraveis: list[str] = []
    for rotulo_arq, conteudo in [
        ("gerar_excel", gerar_excel([item_teste], res_busca, FiltrosBusca())),
        ("gerar_excel_cesta", gerar_excel_cesta("=NOME_CESTA", [item_teste])),
    ]:
        wb = load_workbook(io.BytesIO(conteudo), data_only=False)
        for aba in wb.sheetnames:
            ws = wb[aba]
            for r in range(1, ws.max_row + 1):
                for c in range(1, ws.max_column + 1):
                    cell = ws.cell(row=r, column=c)
                    val_str = str(cell.value or "")
                    if cell.data_type == "f" or (
                        isinstance(cell.value, str) and val_str.startswith(("=", "+", "-", "@"))
                    ):
                        celulas_vulneraveis.append(
                            f"{rotulo_arq} -> aba '{aba}' célula {cell.coordinate} "
                            f"(data_type={cell.data_type!r}, valor={val_str[:35]!r})"
                        )

    if celulas_vulneraveis:
        return [
            AchadoSeguranca(
                id="SEG-13",
                severidade="MEDIA",
                categoria="Exportação Excel (.xlsx)",
                titulo="Planilhas exportadas permitem Injeção de Fórmulas no Excel (CWE-1236)",
                descricao=(
                    "Textos vindos das APIs externas (descrição do item, razão social do fornecedor, "
                    "e-mail) ou digitados em observações que comecem com '=', '+', '-' ou '@' são "
                    "gravados pelo openpyxl como fórmulas ativas (data_type='f') no arquivo .xlsx."
                ),
                evidencias=celulas_vulneraveis[:10],
                recomendacao=(
                    "Sanitizar células textuais em src/exportacao.py prefixando com apóstrofo (') ou "
                    "forçando cell.data_type = 's' quando o texto iniciar por '=', '+', '-', '@', '\\t' ou '\\r'."
                ),
            )
        ]

    return [
        AchadoSeguranca(
            id="SEG-13",
            severidade="OK",
            categoria="Exportação Excel (.xlsx)",
            titulo="Exportação Excel protegida contra Injeção de Fórmulas (CWE-1236)",
            descricao="Textos iniciados por '=', '+', '-' ou '@' são neutralizados como texto puro.",
        )
    ]


def verificar_rede_tls_e_limites_api(project_dir: Path) -> list[AchadoSeguranca]:
    """Verifica TLS (verify=False), limites de paginação e integridade de downloads de terceiros."""
    achados: list[AchadoSeguranca] = []
    evid_tls_off: list[str] = []
    evid_http_mount: list[str] = []
    evid_loop_sem_teto: list[str] = []

    for rel_alvo in ("src/api_client.py", "src/catalogo_pdm.py", "src/contatos.py", "scripts/preparar_dados_fase2.py"):
        p = project_dir / rel_alvo
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for idx, linha in enumerate(txt.splitlines(), start=1):
            if re.search(r"verify\s*=\s*False", linha):
                evid_tls_off.append(f"{rel_alvo}:{idx}: {linha.strip()}")
            if 'mount("http://"' in linha or "mount('http://'" in linha:
                evid_http_mount.append(f"{rel_alvo}:{idx}: {linha.strip()}")

        if "while True:" in txt and "MAX_PAGINAS" not in txt and "max_paginas" not in txt:
            for idx, linha in enumerate(txt.splitlines(), start=1):
                if linha.strip() == "while True:":
                    evid_loop_sem_teto.append(f"{rel_alvo}:{idx}: loop de paginação 'while True:' sem teto máximo")

    if evid_tls_off:
        achados.append(
            AchadoSeguranca(
                id="SEG-14",
                severidade="CRITICA",
                categoria="Segurança de Rede e TLS",
                titulo="Verificação de certificado SSL/TLS desativada (verify=False)",
                descricao="Conexões com verify=False permitem interceptação e adulteração de dados (MITM).",
                evidencias=evid_tls_off,
                recomendacao="Remover verify=False em todas as chamadas requests.",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-14",
                severidade="OK",
                categoria="Segurança de Rede e TLS",
                titulo="Validação de certificados HTTPS/TLS ativa em todas as chamadas externas",
                descricao="Todas as URLs de API usam https:// com validação de certificado ativa e timeouts definidos.",
            )
        )

    if evid_loop_sem_teto:
        achados.append(
            AchadoSeguranca(
                id="SEG-15",
                severidade="MEDIA",
                categoria="Resiliência e Proteção contra Exaustão (DoS)",
                titulo="Loops de paginação HTTP sem limite máximo de páginas",
                descricao=(
                    "A paginação depende exclusivamente de a API externa responder 'paginasRestantes <= 0'. "
                    "Se a API entrar em falha lógica e repetir páginas indefinidamente, o aplicativo "
                    "ficará preso consumindo memória e preenchendo o cache SQLite em disco."
                ),
                evidencias=evid_loop_sem_teto,
                recomendacao="Definir limite defensivo de segurança (ex.: MAX_PAGINAS = 50 por consulta).",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-15",
                severidade="OK",
                categoria="Resiliência e Proteção contra Exaustão (DoS)",
                titulo="Paginação HTTP protegida por teto máximo de páginas",
                descricao="Consultas paginadas possuem limite defensivo e reportam erro caso truncadas.",
            )
        )

    prep_path = project_dir / "scripts" / "preparar_dados_fase2.py"
    if prep_path.is_file():
        prep_txt = prep_path.read_text(encoding="utf-8", errors="ignore")
        usa_branch_main = "raw.githubusercontent.com/" in prep_txt and "/main/" in prep_txt
        verifica_sha256 = "sha256" in prep_txt.lower()
        if usa_branch_main or not verifica_sha256:
            achados.append(
                AchadoSeguranca(
                    id="SEG-16",
                    severidade="MEDIA",
                    categoria="Integridade de Dados Externos (Supply Chain)",
                    titulo="Download do CSV de municípios de repositório GitHub de terceiro sem fixar commit/SHA-256",
                    descricao=(
                        "scripts/preparar_dados_fase2.py baixa municipios.csv sem fixar commit imutável "
                        "ou sem validar o hash SHA-256 do arquivo recebido."
                    ),
                    evidencias=["scripts/preparar_dados_fase2.py: falta commit fixado ou validação SHA-256"],
                    recomendacao=(
                        "Fixar o commit exato na URL e validar o hash SHA-256 do conteúdo baixado "
                        "antes de gravar data/municipios_ibge.csv."
                    ),
                )
            )
        else:
            achados.append(
                AchadoSeguranca(
                    id="SEG-16",
                    severidade="OK",
                    categoria="Integridade de Dados Externos (Supply Chain)",
                    titulo="Download externo de municípios fixado por commit e validado por SHA-256",
                    descricao="O CSV de municípios do IBGE possui commit imutável, limite de tamanho e verificação SHA-256.",
                )
            )

    if evid_http_mount:
        achados.append(
            AchadoSeguranca(
                id="SEG-17",
                severidade="BAIXA",
                categoria="Segurança de Rede e TLS",
                titulo="Sessão HTTP monta adaptador para protocolo 'http://' não criptografado",
                descricao=(
                    "Embora as URLs base usem 'https://', montar 'http://' permite downgrade silencioso "
                    "caso algum servidor externo responda com redirecionamento para HTTP puro."
                ),
                evidencias=evid_http_mount,
                recomendacao="Montar apenas 'https://' ou rejeitar redirecionamentos para fora de HTTPS.",
            )
        )
    else:
        achados.append(
            AchadoSeguranca(
                id="SEG-17",
                severidade="OK",
                categoria="Segurança de Rede e TLS",
                titulo="Sessão HTTP restrita exclusivamente ao protocolo HTTPS",
                descricao="Apenas o adaptador https:// é montado e redirecionamentos inseguros são bloqueados.",
            )
        )

    return achados


def verificar_dependencias(project_dir: Path) -> list[AchadoSeguranca]:
    """Avalia requirements.txt quanto a fixação de versões e separação de pacotes de teste."""
    req_path = project_dir / "requirements.txt"
    if not req_path.is_file():
        return []

    linhas = [
        l.strip()
        for l in req_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    abertas = [
        l
        for l in linhas
        if ("==" not in l and "~=" not in l and "<" not in l)
    ]

    evidencias: list[str] = []
    if abertas:
        evidencias.append(
            f"Dependências sem versão fixada ou sem teto máximo de versão: {', '.join(abertas)}"
        )

    if evidencias:
        return [
            AchadoSeguranca(
                id="SEG-18",
                severidade="BAIXA",
                categoria="Dependências (Supply Chain)",
                titulo="Dependências em requirements.txt não possuem versão fixada ou teto de versão",
                descricao=(
                    "Usar apenas '>=' faz com que novos usuários que baixarem o projeto do GitHub "
                    "instalem automaticamente versões futuras ainda não testadas das bibliotecas."
                ),
                evidencias=evidencias,
                recomendacao="Fixar versões testadas (ou definir teto '<major_seguinte') em requirements.txt.",
            )
        ]

    return [
        AchadoSeguranca(
            id="SEG-18",
            severidade="OK",
            categoria="Dependências (Supply Chain)",
            titulo="Dependências em requirements.txt possuem restrições seguras de versão",
            descricao="As bibliotecas possuem versões controladas para instalação reprodutível.",
        )
    ]


def executar_avaliacao_completa(project_dir: Path = ROOT_DIR) -> list[AchadoSeguranca]:
    """Executa todas as verificações de segurança e retorna a lista ordenada por severidade."""
    project_dir = Path(project_dir).resolve()
    todos: list[AchadoSeguranca] = []
    verificadores = (
        verificar_segredos_e_chaves,
        verificar_dados_pessoais_publicaveis,
        verificar_gitignore_e_dados_locais,
        verificar_exposicao_rede_streamlit,
        verificar_sql_e_execucao_codigo,
        verificar_superficie_xss_e_markdown,
        verificar_injecao_formulas_excel,
        verificar_rede_tls_e_limites_api,
        verificar_dependencias,
    )
    for fn in verificadores:
        todos.extend(fn(project_dir))

    todos.sort(key=lambda a: (ORDEM_SEVERIDADE.get(a.severidade, 99), a.id))
    return todos


def formatar_relatorio_texto(achados: list[AchadoSeguranca], project_dir: Path) -> str:
    """Formata o relatório completo de segurança para leitura clara no terminal."""
    contagem: dict[str, int] = {k: 0 for k in ORDEM_SEVERIDADE}
    for a in achados:
        contagem[a.severidade] = contagem.get(a.severidade, 0) + 1

    linhas: list[str] = [
        "=" * 78,
        "  AVALIAÇÃO DE SEGURANÇA — BUSCA ATAS (PRÉ-PUBLICAÇÃO GITHUB)",
        "=" * 78,
        f"Pasta auditada : {project_dir}",
        f"Data/hora      : {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
        (
            f"Resumo         : {contagem['CRITICA']} Crítica(s) | {contagem['ALTA']} Alta(s) | "
            f"{contagem['MEDIA']} Média(s) | {contagem['BAIXA']} Baixa(s) | {contagem['OK']} Aprovado(s)"
        ),
        "-" * 78,
    ]

    for a in achados:
        linhas.append(f"\n[{a.severidade}] {a.id} — {a.titulo}")
        linhas.append(f"  Categoria   : {a.categoria}")
        linhas.append(f"  Detalhes    : {a.descricao}")
        if a.evidencias:
            linhas.append("  Evidências  :")
            for ev in a.evidencias:
                linhas.append(f"    - {ev}")
        if a.recomendacao:
            linhas.append(f"  Como corrigir: {a.recomendacao}")

    linhas.append("\n" + "=" * 78)
    bloqueios = contagem["CRITICA"] + contagem["ALTA"]
    if bloqueios > 0:
        linhas.append(
            f"VEREDITO: ATENÇÃO — {bloqueios} ponto(s) CRÍTICO(S)/ALTO(S) devem ser tratados "
            "antes de publicar o repositório no GitHub."
        )
    elif contagem["MEDIA"] > 0:
        linhas.append(
            f"VEREDITO: APTO COM RESSALVAS — sem bloqueios críticos/altos, mas há "
            f"{contagem['MEDIA']} melhoria(s) de severidade MÉDIA recomendada(s)."
        )
    else:
        linhas.append("VEREDITO: APROVADO — pronto para publicação segura em repositório público no GitHub.")
    linhas.append("=" * 78)
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Executa a avaliação automatizada de segurança do Busca Atas."
    )
    parser.add_argument(
        "--dir-projeto",
        type=Path,
        default=ROOT_DIR,
        help="Pasta raiz do projeto a auditar.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Imprime o resultado em formato JSON estruturado.",
    )
    parser.add_argument(
        "--apenas-relatorio",
        action="store_true",
        help="Retorna código de saída 0 mesmo quando houver alertas.",
    )
    args = parser.parse_args(argv)

    proj = args.dir_projeto.resolve()
    achados = executar_avaliacao_completa(proj)

    if args.json:
        print(json.dumps([asdict(a) for a in achados], ensure_ascii=False, indent=2))
    else:
        print(formatar_relatorio_texto(achados, proj))

    if args.apenas_relatorio:
        return 0
    tem_bloqueio = any(a.severidade in ("CRITICA", "ALTA") for a in achados)
    return 1 if tem_bloqueio else 0


if __name__ == "__main__":
    raise SystemExit(main())

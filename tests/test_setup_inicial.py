"""Testes unitarios offline do instalador inicial guiado (scripts/setup_inicial.py)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from scripts import setup_inicial as si


def _criar_projeto_fake(tmp_path: Path, req_conteudo: str = "requests>=2.31.0\nstreamlit>=1.69.0\n") -> Path:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "requirements.txt").write_text(req_conteudo, encoding="utf-8")
    scripts_dir = proj / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "preparar_dados_fase2.py").write_text("print('ok')\n", encoding="utf-8")
    return proj


def test_solicitar_confirmacao_sn_aceita_somente_s_ou_n():
    mensagens: list[str] = []

    respostas_s = iter(["", "x", "sim", "  S  "])
    assert si.solicitar_confirmacao_sn(
        input_fn=lambda _: next(respostas_s),
        print_fn=lambda *a, **kw: mensagens.append(" ".join(str(x) for x in a)),
    ) is True
    assert sum("Resposta inválida" in m for m in mensagens) == 3

    respostas_n = iter(["nao", "n"])
    assert si.solicitar_confirmacao_sn(
        input_fn=lambda _: next(respostas_n),
        print_fn=lambda *a, **kw: None,
    ) is False


def test_executar_setup_recusa_com_n_nao_altera_nada(tmp_path: Path):
    proj = _criar_projeto_fake(tmp_path)
    chamadas: list[list[str]] = []

    def fake_runner(cmd, **kwargs):
        chamadas.append(list(cmd))
        return SimpleNamespace(returncode=0)

    rc = si.executar_setup(
        proj,
        python_base="python-fake",
        input_fn=lambda _: "N",
        print_fn=lambda *a, **kw: None,
        runner=fake_runner,
    )
    assert rc == si.CODIGO_CANCELADO
    assert chamadas == []
    assert not (proj / ".venv").exists()


def test_executar_setup_com_s_instala_e_detecta_mudanca_no_requirements(tmp_path: Path):
    proj = _criar_projeto_fake(tmp_path)
    chamadas: list[list[str]] = []

    def fake_runner(cmd, **kwargs):
        chamadas.append(list(cmd))
        if "-m" in cmd and "venv" in cmd:
            venv_dir = Path(cmd[-1])
            py_exe = si.caminho_executavel_venv(venv_dir, "python")
            st_exe = si.caminho_executavel_venv(venv_dir, "streamlit")
            py_exe.parent.mkdir(parents=True, exist_ok=True)
            py_exe.write_text("", encoding="utf-8")
            st_exe.write_text("", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    assert si.ambiente_esta_pronto(proj) is False

    rc = si.executar_setup(
        proj,
        python_base="python-fake",
        input_fn=lambda _: "s",
        print_fn=lambda *a, **kw: None,
        runner=fake_runner,
    )
    assert rc == si.CODIGO_PRONTO
    assert len(chamadas) == 3
    assert any("pip" in c for c in chamadas[1])
    assert any("preparar_dados_fase2.py" in c for c in chamadas[2])
    assert si.ambiente_esta_pronto(proj) is True

    # Mudar requirements.txt invalida o estado "pronto"
    (proj / "requirements.txt").write_text("requests>=2.32.0\nstreamlit>=1.69.0\n", encoding="utf-8")
    assert si.ambiente_esta_pronto(proj) is False


def test_executar_setup_falha_no_pdm_nao_aborta_instalacao(tmp_path: Path):
    proj = _criar_projeto_fake(tmp_path)
    mensagens: list[str] = []

    def fake_runner(cmd, **kwargs):
        if "-m" in cmd and "venv" in cmd:
            venv_dir = Path(cmd[-1])
            py_exe = si.caminho_executavel_venv(venv_dir, "python")
            st_exe = si.caminho_executavel_venv(venv_dir, "streamlit")
            py_exe.parent.mkdir(parents=True, exist_ok=True)
            py_exe.write_text("", encoding="utf-8")
            st_exe.write_text("", encoding="utf-8")
            return SimpleNamespace(returncode=0)
        if any("preparar_dados_fase2.py" in part for part in cmd):
            return SimpleNamespace(returncode=1)
        return SimpleNamespace(returncode=0)

    rc = si.executar_setup(
        proj,
        python_base="python-fake",
        input_fn=lambda _: "S",
        print_fn=lambda *a, **kw: mensagens.append(" ".join(str(x) for x in a)),
        runner=fake_runner,
    )
    assert rc == si.CODIGO_PRONTO
    assert any("[AVISO]" in m for m in mensagens)
    assert si.ambiente_esta_pronto(proj) is True


def test_scripts_inicio_e_gitattributes_preservam_quebras_de_linha():
    bat_raw = (si.ROOT_DIR / "iniciar.bat").read_bytes()
    assert not bat_raw.startswith(b"\xef\xbb\xbf"), "iniciar.bat nao deve ter BOM UTF-8"
    assert b"\r\n" in bat_raw, "iniciar.bat deve usar quebras de linha CRLF"
    assert b"\n" not in bat_raw.replace(b"\r\n", b""), "iniciar.bat nao pode ter LF isolado"
    bat_raw.decode("ascii")

    sh_raw = (si.ROOT_DIR / "iniciar.sh").read_bytes()
    assert not sh_raw.startswith(b"\xef\xbb\xbf"), "iniciar.sh nao deve ter BOM UTF-8"
    assert b"\r\n" not in sh_raw, "iniciar.sh deve usar apenas quebras de linha LF"

    gitattrs = (si.ROOT_DIR / ".gitattributes").read_text(encoding="utf-8")
    assert "*.bat -text" in gitattrs
    assert "*.sh text eol=lf" in gitattrs

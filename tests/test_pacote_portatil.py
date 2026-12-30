"""Testes unitários offline do gerador de pacote portátil Windows (scripts/gerar_pacote_portatil.py)."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

from scripts import gerar_pacote_portatil as gpp


def _zip_embed_fake_bytes() -> tuple[bytes, str]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("python.exe", b"FAKE_PYTHON_EXE")
        zf.writestr("python312.zip", b"FAKE_STDLIB")
        zf.writestr("python312._pth", "python312.zip\n.\n#import site\n")
    raw = buf.getvalue()
    return raw, hashlib.sha256(raw).hexdigest()


def _criar_projeto_fake_com_segredos(base_dir: Path) -> Path:
    proj = base_dir / "repo_fake"
    (proj / ".streamlit").mkdir(parents=True)
    (proj / "src").mkdir(parents=True)
    (proj / "data").mkdir(parents=True)
    (proj / "config").mkdir(parents=True)
    (proj / "cache").mkdir(parents=True)
    (proj / "tests").mkdir(parents=True)

    (proj / "requirements.txt").write_text(
        "# comentario\nrequests>=2.31.0,<3.0.0\nstreamlit>=1.69.0,<2.0.0\npytest>=8.0.0,<10.0.0\n",
        encoding="utf-8",
    )
    (proj / "app.py").write_text("print('app')\n", encoding="utf-8")
    (proj / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (proj / ".streamlit" / "config.toml").write_text('[server]\naddress = "127.0.0.1"\n', encoding="utf-8")
    (proj / "src" / "__init__.py").write_text("", encoding="utf-8")
    (proj / "src" / "regras.py").write_text("OK = True\n", encoding="utf-8")
    (proj / "data" / "municipios_ibge.csv").write_text("codigo_ibge,nome\n3304557,Rio\n", encoding="utf-8")
    (proj / "data" / "catalogo_pdm.db").write_bytes(b"PDM_OK")

    # Arquivos sensíveis que NUNCA podem entrar no ZIP portátil
    (proj / "data" / "cestas.db").write_bytes(b"CESTAS_PRIVADAS")
    (proj / "data" / "cestas.db-wal").write_bytes(b"WAL_PRIVADO")
    (proj / "config" / "ia_config.json").write_text('{"chave": "secreta"}', encoding="utf-8")
    (proj / "config" / "modelos_email.json").write_text("{}", encoding="utf-8")
    (proj / "cache" / "api_cache.db").write_bytes(b"CACHE_PRIVADO")
    (proj / ".env").write_text("TESTE=1\n", encoding="utf-8")
    (proj / ".streamlit" / "secrets.toml").write_text("segredo = '1'\n", encoding="utf-8")
    (proj / "tests" / "test_algo.py").write_text("def test_x(): pass\n", encoding="utf-8")
    return proj


def _deve_falhar_value_error(fn, *args, **kwargs) -> None:
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError("Esperava ValueError, mas nenhuma exceção foi levantada.")


def test_carregar_dependencias_runtime_exclui_pytest(tmp_path: Path):
    req = tmp_path / "requirements.txt"
    req.write_text(
        "# dependencias\n"
        "requests>=2.31.0,<3.0.0  # http\n"
        "streamlit>=1.69.0,<2.0.0\n"
        "pytest>=8.0.0,<10.0.0\n"
        "pytest-cov>=5.0.0\n"
        "openpyxl>=3.1.2,<4.0.0\n",
        encoding="utf-8",
    )
    deps = gpp.carregar_dependencias_runtime(req)
    assert "requests>=2.31.0,<3.0.0" in deps
    assert "streamlit>=1.69.0,<2.0.0" in deps
    assert "openpyxl>=3.1.2,<4.0.0" in deps
    assert "pytest-cov>=5.0.0" in deps
    assert all(not d.startswith("pytest>") for d in deps)


def test_validar_versao_release_rejeita_valores_invalidos():
    assert gpp.validar_versao_release("v1.0.0") == "v1.0.0"
    assert gpp.validar_versao_release("v1.0.0-beta.1") == "v1.0.0-beta.1"
    assert gpp.validar_versao_release("teste") == "teste"
    for invalida in ("", "../v1", "v1/../../x", "v1 0", "v1..0", ".oculto"):
        _deve_falhar_value_error(gpp.validar_versao_release, invalida)


def test_baixar_python_embeddable_rejeita_sha256_invalido_e_http(tmp_path: Path):
    destino = tmp_path / "py.zip"
    _deve_falhar_value_error(
        gpp.baixar_python_embeddable,
        destino,
        url="http://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
        sha256_esperado="0" * 64,
    )
    _deve_falhar_value_error(
        gpp.baixar_python_embeddable,
        destino,
        url=gpp.URL_PYTHON_EMBED,
        sha256_esperado="a" * 64,
        fetcher=lambda _url, _max: b"conteudo-adulterado",
    )
    assert not destino.exists()


def test_bat_portatil_e_pth_tem_formato_e_isolamento_corretos(tmp_path: Path):
    bat_raw = gpp.gerar_conteudo_bat_portatil()
    assert not bat_raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in bat_raw
    assert b"\n" not in bat_raw.replace(b"\r\n", b"")
    bat_txt = bat_raw.decode("ascii")
    for trecho in (
        'set "PYTHONHOME="',
        'set "PYTHONPATH="',
        'set "PYTHONNOUSERSITE=1"',
        'set "PYTHONUTF8=1"',
        'set "STREAMLIT_BROWSER_GATHER_USAGE_STATS=false"',
        r'".\runtime\python\python.exe" -m streamlit run app.py --server.address 127.0.0.1',
    ):
        assert trecho in bat_txt, f"Trecho ausente no BAT portátil: {trecho}"

    py_dir = tmp_path / "py"
    py_dir.mkdir()
    pth = py_dir / "python312._pth"
    pth.write_text("python312.zip\n.\n#import site\n", encoding="utf-8")
    gpp.configurar_pth_embeddable(py_dir)
    conteudo = pth.read_text(encoding="utf-8")
    assert "python312.zip" in conteudo
    assert r"Lib\site-packages" in conteudo
    assert r"..\.." in conteudo
    assert "\nimport site\n" in conteudo


def test_gerar_pacote_portatil_exclui_dados_sensiveis_e_auditoria_funciona(tmp_path: Path):
    proj = _criar_projeto_fake_com_segredos(tmp_path)
    embed_bytes, embed_sha = _zip_embed_fake_bytes()
    saida = tmp_path / "dist"
    cache_dl = tmp_path / "dl"

    def fake_runner(cmd, **kwargs):
        # Simula pip install --target criando certifi/cacert.pem legítimo dentro do runtime
        if "--target" in cmd:
            target = Path(cmd[cmd.index("--target") + 1])
            certifi_dir = target / "certifi"
            certifi_dir.mkdir(parents=True, exist_ok=True)
            (certifi_dir / "cacert.pem").write_text("CERT_OK\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="SMOKE_PORTATIL_OK", stderr="")

    zip_gerado = gpp.gerar_pacote_portatil(
        project_dir=proj,
        versao="v1.0.0-teste",
        saida_dir=saida,
        cache_download_dir=cache_dl,
        python_embed_sha256=embed_sha,
        fetcher=lambda _url, _max: embed_bytes,
        runner=fake_runner,
        gerar_notas=True,
    )

    assert zip_gerado.is_file()
    assert (saida / "SHA256SUMS.txt").is_file()
    assert (saida / "RELEASE_NOTES.md").is_file()
    assert gpp.auditar_zip_portatil(zip_gerado) == []

    with zipfile.ZipFile(zip_gerado, "r") as zf:
        nomes = set(zf.namelist())
        assert "BuscaAtas/runtime/python/Lib/site-packages/certifi/cacert.pem" in nomes
        assert "BuscaAtas/data/catalogo_pdm.db" in nomes
        assert "BuscaAtas/data/municipios_ibge.csv" in nomes
        for proibido in (
            "BuscaAtas/data/cestas.db",
            "BuscaAtas/data/cestas.db-wal",
            "BuscaAtas/config/ia_config.json",
            "BuscaAtas/config/modelos_email.json",
            "BuscaAtas/cache/api_cache.db",
            "BuscaAtas/.env",
            "BuscaAtas/.streamlit/secrets.toml",
            "BuscaAtas/tests/test_algo.py",
        ):
            assert proibido not in nomes

    # Confirma que a auditoria reprova um ZIP adulterado com cestas.db
    zip_ruim = tmp_path / "ruim.zip"
    with zipfile.ZipFile(zip_gerado, "r") as src_z, zipfile.ZipFile(zip_ruim, "w") as dst_z:
        for info in src_z.infolist():
            dst_z.writestr(info, src_z.read(info.filename))
        dst_z.writestr("BuscaAtas/data/cestas.db", b"VAZADO")
    violacoes = gpp.auditar_zip_portatil(zip_ruim)
    assert any("cestas.db" in v for v in violacoes)


if __name__ == "__main__":
    import inspect
    import tempfile

    testes = [
        test_carregar_dependencias_runtime_exclui_pytest,
        test_validar_versao_release_rejeita_valores_invalidos,
        test_baixar_python_embeddable_rejeita_sha256_invalido_e_http,
        test_bat_portatil_e_pth_tem_formato_e_isolamento_corretos,
        test_gerar_pacote_portatil_exclui_dados_sensiveis_e_auditoria_funciona,
    ]
    for fn in testes:
        if "tmp_path" in inspect.signature(fn).parameters:
            with tempfile.TemporaryDirectory() as td:
                fn(Path(td))
        else:
            fn()
        print(f"[PASS] {fn.__name__}")
    print(f"OK: {len(testes)} teste(s) passaram.")

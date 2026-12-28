"""Testes unitários offline do módulo desacoplado de IA (src/ia_equivalencia.py)."""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from src.equivalencia import ArquivoInspecionado
from src.ia_equivalencia import (
    MAX_BYTES_INLINE_ARQUIVO,
    MODELO_GEMINI_PADRAO,
    analisar_equivalencia_gemini,
    carregar_config_ia,
    extrair_status_sugerido_parecer,
    listar_modelos_gemini,
    mascarar_chave_api,
    preparar_partes_gemini,
    remover_chave_ia,
    salvar_config_ia,
)


def _chave_ficticia() -> str:
    # Montada por partes para não simular literal de segredo no código-fonte
    return "tok_" + "demo_" + "9876"


def _mk_arquivo(
    nome: str,
    conteudo: bytes,
    ext: str,
    *,
    suporta_texto: bool = True,
) -> ArquivoInspecionado:
    return ArquivoInspecionado(
        id_arquivo=nome,
        nome_exibicao=nome,
        origem_zip="",
        extensao=ext,
        tamanho_bytes=len(conteudo),
        categoria="proposta_catalogo",
        motivo_categoria="Teste",
        selecionado_padrao=True,
        conteudo_bytes=conteudo,
        suporta_extracao_texto=suporta_texto,
    )


def _mock_resp(
    *,
    status_code: int = 200,
    url: str = "https://generativelanguage.googleapis.com/v1beta/models",
    json_data: object = None,
    text: str = "",
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.url = url
    resp.text = text
    if json_data is None:
        resp.json.side_effect = ValueError("sem json")
    else:
        resp.json.return_value = json_data
    return resp


def test_config_ia_salvar_carregar_ambiente_e_remover(tmp_path: Path, monkeypatch):
    arq = tmp_path / "ia_config.json"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    cfg0 = carregar_config_ia(arq)
    assert cfg0["api_key"] == ""
    assert cfg0["modelo"] == MODELO_GEMINI_PADRAO
    assert cfg0["origem_chave"] == "nenhuma"

    # Fallback para variável de ambiente
    chave_env = "env_" + "demo_" + "1234"
    monkeypatch.setenv("GEMINI_API_KEY", chave_env)
    cfg_env = carregar_config_ia(arq)
    assert cfg_env["api_key"] == chave_env
    assert cfg_env["origem_chave"] == "ambiente"

    # Arquivo local tem precedência sobre ambiente (e filtra modelos não documentais salvos)
    chave_arq = _chave_ficticia()
    salvar_config_ia(
        api_key=chave_arq,
        modelo="gemini-flash-lite-latest",
        modelos_disponiveis=[
            "models/gemini-flash-lite-latest",
            "models/gemini-2.5-flash-image",
            "models/gemini-transcribe-1",
            "models/gemini-4-hydrogen",
            "modelo inválido!",
        ],
        caminho=arq,
    )
    cfg_salva = carregar_config_ia(arq)
    assert cfg_salva["api_key"] == chave_arq
    assert cfg_salva["modelo"] == "gemini-flash-lite-latest"
    assert cfg_salva["modelos_disponiveis"] == ["gemini-flash-lite-latest", "gemini-4-hydrogen"]
    assert cfg_salva["origem_chave"] == "arquivo"

    # Valida rejeição de nome de modelo malformado
    with pytest.raises(ValueError, match="inválido"):
        salvar_config_ia(api_key=chave_arq, modelo="../invalido", caminho=arq)

    # Remover chave mantém modelo salvo e volta para origem ambiente/nenhuma
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    remover_chave_ia(arq)
    cfg_pos = carregar_config_ia(arq)
    assert cfg_pos["api_key"] == ""
    assert cfg_pos["modelo"] == "gemini-flash-lite-latest"
    assert cfg_pos["origem_chave"] == "nenhuma"


def test_mascarar_chave_api():
    assert mascarar_chave_api("") == ""
    assert mascarar_chave_api("abc123") == "••••"
    mascarada = mascarar_chave_api("1234" + "ABCDEF" + "9876")
    assert mascarada == "1234••••9876"


def test_extrair_status_sugerido_parecer():
    assert extrair_status_sugerido_parecer("1. **Veredito preliminar:** `APROVADO PARA ADESÃO`") == "Atende"
    assert (
        extrair_status_sugerido_parecer("1. Veredito preliminar: APROVADO COM RESSALVAS / DILIGÊNCIA")
        == "Ressalvas"
    )
    assert extrair_status_sugerido_parecer("1. Veredito preliminar: INCOMPATÍVEL com a tensão exigida.") == "Não atende"
    assert extrair_status_sugerido_parecer("1. Veredito preliminar: DADOS INSUFICIENTES (PDF ilegível)") == "Conferir"
    assert extrair_status_sugerido_parecer("Texto genérico sem conclusão clara.") == "Conferir"


def test_preparar_partes_gemini_prioridade_e_limites():
    img = _mk_arquivo("catalogo.png", b"\x89PNGdata", ".png", suporta_texto=False)
    pdf_escaneado = _mk_arquivo("scan.pdf", b"%PDF-1.4 scan", ".pdf", suporta_texto=True)
    pdf_ok = _mk_arquivo("proposta.pdf", b"%PDF-1.4 prop", ".pdf", suporta_texto=True)
    pdf_gigante = _mk_arquivo(
        "manual_enorme.pdf",
        b"x" * (MAX_BYTES_INLINE_ARQUIVO + 10),
        ".pdf",
        suporta_texto=True,
    )
    docx_txt = _mk_arquivo("ficha.docx", b"PK\x03\x04fake", ".docx", suporta_texto=True)

    # Modo padrão (rápido): envia apenas imagens, PDFs escaneados listados em arquivos_visuais e Ata escaneada
    parts, enviados, avisos = preparar_partes_gemini(
        "Prompt principal",
        arquivos_selecionados=[pdf_ok, pdf_escaneado, pdf_gigante, img, docx_txt],
        ata_pdf_bytes=b"%PDF-1.4 ata",
        ata_pdf_nome="Ata_PNCP.pdf",
        ata_escaneada=True,
        arquivos_visuais=["scan.pdf"],
    )
    assert parts[0] == {"text": "Prompt principal"}
    assert enviados == ["scan.pdf", "catalogo.png", "Ata_PNCP.pdf"]
    assert avisos == []

    # Com Ata textual e modo rápido, nem a Ata nem o PDF textual sobem em binário
    _, enviados_txt, _ = preparar_partes_gemini(
        "Prompt principal",
        arquivos_selecionados=[pdf_ok, img],
        ata_pdf_bytes=b"%PDF-1.4 ata",
        ata_pdf_nome="Ata_PNCP.pdf",
        ata_escaneada=False,
        arquivos_visuais=["catalogo.png"],
    )
    assert enviados_txt == ["catalogo.png"]

    # Modo visual explícito (forcar_binario_pdfs=True): inclui também PDFs textuais e Ata textual
    parts_full, enviados_full, avisos_full = preparar_partes_gemini(
        "Prompt principal",
        arquivos_selecionados=[pdf_ok, pdf_escaneado, pdf_gigante, img, docx_txt],
        ata_pdf_bytes=b"%PDF-1.4 ata",
        ata_pdf_nome="Ata_PNCP.pdf",
        ata_escaneada=False,
        arquivos_visuais=["scan.pdf"],
        forcar_binario_pdfs=True,
    )
    assert parts_full[0] == {"text": "Prompt principal"}
    assert enviados_full == ["scan.pdf", "catalogo.png", "proposta.pdf", "Ata_PNCP.pdf"]
    assert any("manual_enorme.pdf" in a for a in avisos_full)
    assert parts_full[2]["inline_data"]["mime_type"] == "image/png"
    assert base64.b64decode(parts_full[2]["inline_data"]["data"]) == b"\x89PNGdata"


def test_listar_modelos_gemini_filtra_e_usa_header():
    chave = _chave_ficticia()
    sessao = MagicMock()
    sessao.get.return_value = _mock_resp(
        status_code=200,
        json_data={
            "models": [
                {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-flash-latest", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-4-hydrogen", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-4-helium", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent", "generateContent"]},
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-flash-image", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.5-transcribe", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-robotics-er-2-preview", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-computer-use-preview-10-2025", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-nano-banana-3", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-tts", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/outro-modelo", "supportedGenerationMethods": ["countTokens"]},
            ]
        },
    )

    modelos, erro = listar_modelos_gemini(chave, sessao=sessao)
    assert erro is None
    assert modelos[0] == "gemini-flash-latest"
    assert "gemini-2.5-flash" in modelos
    assert "gemini-2.5-pro" in modelos
    assert "gemini-4-hydrogen" in modelos
    assert "gemini-4-helium" in modelos
    assert "gemini-embedding-001" not in modelos
    assert "gemini-2.5-tts" not in modelos
    assert "gemini-2.5-flash-image" not in modelos
    assert "gemini-3.5-transcribe" not in modelos
    assert "gemini-robotics-er-2-preview" not in modelos
    assert "gemini-2.5-computer-use-preview-10-2025" not in modelos
    assert "gemini-nano-banana-3" not in modelos

    # Confere que chave vai no cabeçalho, nunca na URL
    args, kwargs = sessao.get.call_args
    assert chave not in str(args[0])
    assert kwargs["headers"]["x-goog-api-key"] == chave

    # Erros 403 e 429
    sessao.get.return_value = _mock_resp(
        status_code=403,
        json_data={"error": {"message": f"Chave rejeitada {chave}"}},
    )
    modelos_403, err_403 = listar_modelos_gemini(chave, sessao=sessao)
    assert modelos_403 == []
    assert err_403 is not None and "HTTP 403" in err_403 and chave not in err_403

    sessao.get.return_value = _mock_resp(status_code=429, json_data={})
    _, err_429 = listar_modelos_gemini(chave, sessao=sessao)
    assert err_429 is not None and "429" in err_429


def test_analisar_equivalencia_gemini_sucesso_e_erros():
    chave = _chave_ficticia()
    sessao = MagicMock()

    # Sucesso
    sessao.post.return_value = _mock_resp(
        status_code=200,
        url="https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
        json_data={
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": (
                                    "1. **Veredito preliminar:** `APROVADO COM RESSALVAS / DILIGÊNCIA`\n\n"
                                    "2. **Identificação conferida:** Item 26, Marca AXPRO."
                                )
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 350},
        },
    )
    res_ok = analisar_equivalencia_gemini(
        api_key=chave,
        prompt_texto="Compare item 26",
        arquivos_selecionados=[_mk_arquivo("prop.pdf", b"%PDF-1.4 x", ".pdf")],
        sessao=sessao,
    )
    assert res_ok.sucesso is True
    assert res_ok.status_sugerido == "Ressalvas"
    assert res_ok.tokens_entrada == 1200
    assert res_ok.tokens_saida == 350
    assert res_ok.tempo_segundos is not None and res_ok.tempo_segundos >= 0
    # Modo rápido padrão não reenvia PDF textual em binário
    assert res_ok.arquivos_enviados_binario == []
    post_args, post_kwargs = sessao.post.call_args
    assert chave not in str(post_args[0])
    assert post_kwargs["headers"]["x-goog-api-key"] == chave
    assert post_kwargs["timeout"] == (15, 180)

    # Com opt-in visual, o PDF textual vai em binário
    res_vis = analisar_equivalencia_gemini(
        api_key=chave,
        prompt_texto="Compare item 26",
        arquivos_selecionados=[_mk_arquivo("prop.pdf", b"%PDF-1.4 x", ".pdf")],
        forcar_binario_pdfs=True,
        sessao=sessao,
    )
    assert res_vis.sucesso is True
    assert res_vis.arquivos_enviados_binario == ["prop.pdf"]

    # Timeout informa duração e orienta sobre modelo mais leve / pacote assistido
    sessao.post.side_effect = requests.Timeout("timed out")
    res_to = analisar_equivalencia_gemini(api_key=chave, prompt_texto="Teste", sessao=sessao)
    assert res_to.sucesso is False
    assert res_to.tempo_segundos is not None
    assert "Tempo esgotado" in (res_to.erro or "")
    assert "gemini-4-hydrogen" in (res_to.erro or "")
    sessao.post.side_effect = None

    # Erro 429 (cota excedida)
    sessao.post.return_value = _mock_resp(
        status_code=429,
        url="https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
        json_data={"error": {"message": "Quota exceeded"}},
    )
    res_429 = analisar_equivalencia_gemini(api_key=chave, prompt_texto="Teste", sessao=sessao)
    assert res_429.sucesso is False
    assert res_429.cota_excedida is True
    assert "modo assistido" in (res_429.erro or "").lower() or "pacote assistido" in (res_429.erro or "").lower()

    # Erro 404 (modelo indisponível)
    sessao.post.return_value = _mock_resp(
        status_code=404,
        url="https://generativelanguage.googleapis.com/v1beta/models/modelo-velho:generateContent",
        json_data={"error": {"message": "Not found"}},
    )
    res_404 = analisar_equivalencia_gemini(
        api_key=chave,
        prompt_texto="Teste",
        modelo="modelo-velho",
        sessao=sessao,
    )
    assert res_404.sucesso is False
    assert "Testar chave" in (res_404.erro or "")

    # Erro 403 sanitiza chave
    sessao.post.return_value = _mock_resp(
        status_code=403,
        url="https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
        json_data={"error": {"message": f"Invalid key: {chave}"}},
    )
    res_403 = analisar_equivalencia_gemini(api_key=chave, prompt_texto="Teste", sessao=sessao)
    assert res_403.sucesso is False
    assert chave not in (res_403.erro or "")

    # Modelo inválido
    res_mod = analisar_equivalencia_gemini(api_key=chave, prompt_texto="Teste", modelo="../ruim", sessao=sessao)
    assert res_mod.sucesso is False
    assert "inválido" in (res_mod.erro or "")

"""Testes unitários offline da conferência técnica de equivalência (Etapa 1)."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from openpyxl import Workbook
from pypdf import PdfWriter

from src.api_client import ApiClient
from src.cache import CacheSQLite
from src.cestas import RepositorioCestas
from src.equivalencia import (
    REGRAS_COMPARACAO_PADRAO,
    carregar_regras_comparacao,
    classificar_arquivo_proposta,
    extrair_conteudo_arquivo,
    extrair_texto_pdf,
    gerar_zip_pacote_equivalencia,
    inspecionar_arquivos_enviados,
    localizar_trecho_item_texto,
    montar_pacote_equivalencia,
    reformatar_texto_pdf,
    restaurar_regras_comparacao_padrao,
    salvar_regras_comparacao,
)


def _pdf_em_branco_bytes(num_paginas: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(num_paginas):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _pdf_simples_com_texto(texto_ascii: str) -> bytes:
    """Gera um PDF mínimo válido com uma linha de texto extraível (sem dependências extras)."""
    escapado = texto_ascii.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 50 750 Td ({escapado}) Tj ET".encode("latin-1")
    objetos = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objetos:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.write(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return buf.getvalue()


def _docx_fake_bytes(paragrafos: list[str]) -> bytes:
    buf = io.BytesIO()
    corpo = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafos
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{corpo}</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def _xlsx_fake_bytes(linhas: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Proposta"
    for row in linhas:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_regras_comparacao_carregar_salvar_e_restaurar(tmp_path: Path):
    arq = tmp_path / "regras_comparacao.md"
    assert carregar_regras_comparacao(arq) == REGRAS_COMPARACAO_PADRAO

    salvar_regras_comparacao("# Minhas Regras\nVerificar tensão 220V.", arq)
    assert "Verificar tensão 220V." in carregar_regras_comparacao(arq)

    with pytest.raises(ValueError, match="vazias"):
        salvar_regras_comparacao("   ", arq)

    restaurado = restaurar_regras_comparacao_padrao(arq)
    assert restaurado == REGRAS_COMPARACAO_PADRAO
    assert carregar_regras_comparacao(arq) == REGRAS_COMPARACAO_PADRAO


def test_extrair_texto_pdf_detecta_texto_e_pdf_escaneado():
    pdf_txt = _pdf_simples_com_texto("Item 26 Computador AXPRO MASTER 16GB RAM SSD 512GB R$ 2.716,00")
    res = extrair_texto_pdf(pdf_txt)
    assert res.erro is None
    assert res.total_paginas == 1
    assert res.provavelmente_escaneado is False
    assert "AXPRO MASTER" in res.paginas[0][1]

    pdf_branco = _pdf_em_branco_bytes(2)
    res_esc = extrair_texto_pdf(pdf_branco)
    assert res_esc.erro is None
    assert res_esc.total_paginas == 2
    assert res_esc.provavelmente_escaneado is True

    res_vazio = extrair_texto_pdf(b"")
    assert res_vazio.erro is not None


def test_localizar_trecho_item_respeita_fronteiras_e_nao_confunde_quantidade():
    paginas = [
        (1, "ATA DE REGISTRO DE PRECOS\nTabela de itens registrados"),
        (
            2,
            "33\nCONJUNTO ESCOLAR\nMilan\nUND\n113\nR$ 329,00\n"
            "34\nMESA PARA CADEIRANTE COM INCLINACAO\n"
            "Tampo em MDP 18mm cor cinza borda PP 2mm\n"
            "Modelo: Focus.\nMilan\nUND\n50\nR$ 356,00\nR$ 17.800,00\n12 meses\n"
            "36\nMESA ESTACAO DE TRABALHO EM L\nMilan\nUND\n33\nR$ 894,00",
        ),
    ]
    loc = localizar_trecho_item_texto(
        paginas,
        "00034",
        descricao_referencia="MESA PARA CADEIRANTE",
        valor_unitario=356.0,
    )
    assert loc["encontrado"] is True
    assert loc["pagina_inicial"] == 2
    assert loc["pagina_final"] == 2
    assert loc["confianca"] == "alta"
    assert "MESA PARA CADEIRANTE" in loc["trecho"]
    assert "R$ 356,00" in loc["trecho"]
    assert "12 meses" in loc["trecho"]
    assert "ESTACAO DE TRABALHO" not in loc["trecho"]

    loc_inexistente = localizar_trecho_item_texto(paginas, "999", descricao_referencia="ITEM INEXISTENTE")
    assert loc_inexistente["encontrado"] is False


def test_reformatar_texto_pdf_corrige_quebras_de_coluna_e_hifens():
    bruto = (
        "34\n"
        "MESA PARA\n"
        "CADEIRANTE\n"
        "COM\n"
        "INCLINAÇÃO:\n"
        "TAMPO: Material:\n"
        "MDP de 18mm,\n"
        "Revestido em\n"
        "Laminado de Baixa\n"
        "Pressão (BP); Pintura:\n"
        "epóxi\ufffdpó.\n"
        "-Processador 6 Núcleos de\n"
        "CPU\n"
        "-HDMI 4096x2160@30\n"
        "Hz\n"
        "Sistema Operacional\n"
        "-Windows 11 Pro\n"
        "3 de 11\n"
        "R$\n"
        "1.250,00"
    )
    limpo = reformatar_texto_pdf(bruto)
    assert "\ufffd" not in limpo
    assert "epóxi-pó." in limpo
    assert "34 MESA PARA CADEIRANTE COM INCLINAÇÃO:" in limpo
    assert "Laminado de Baixa Pressão (BP);" in limpo
    assert "- Processador 6 Núcleos de CPU" in limpo
    assert "- HDMI 4096x2160@30 Hz" in limpo
    assert "\nSistema Operacional\n- Windows 11 Pro" in limpo
    assert "3 de 11" not in limpo
    assert "R$ 1.250,00" in limpo


def test_classificacao_e_descompactacao_zip_segura():
    assert classificar_arquivo_proposta("Proposta_Readequada_Item26.pdf")[0] == "proposta_catalogo"
    assert classificar_arquivo_proposta("Catalogo_Fabricante_ModeloX.pdf")[0] == "proposta_catalogo"
    assert classificar_arquivo_proposta("CND_Receita_Federal.pdf")[0] == "habilitacao_ignorar"
    assert classificar_arquivo_proposta("CRF_FGTS_2026.pdf")[0] == "habilitacao_ignorar"
    assert classificar_arquivo_proposta("Balanco_Patrimonial_2025.pdf")[0] == "habilitacao_ignorar"
    assert classificar_arquivo_proposta("Contrato_Social_Consolidado.pdf")[0] == "habilitacao_ignorar"
    assert classificar_arquivo_proposta("anexos.rar")[0] == "outro_verificar"
    # Exceção: arquivo com 'proposta' no nome continua marcado mesmo mencionando declaração
    assert classificar_arquivo_proposta("Proposta_com_declaracao.pdf")[0] == "proposta_catalogo"

    buf_zip = io.BytesIO()
    with zipfile.ZipFile(buf_zip, "w") as zf:
        zf.writestr("Proposta_Comercial.pdf", _pdf_simples_com_texto("Proposta item 26 Marca AXPRO Modelo Master"))
        zf.writestr("Planilha_Itens.xlsx", _xlsx_fake_bytes([["Item", "Marca", "Modelo"], [26, "AXPRO", "Master"]]))
        zf.writestr("Ficha_Tecnica.docx", _docx_fake_bytes(["Ficha tecnica", "Processador 6 nucleos", "SSD 512GB"]))
        zf.writestr("habilitacao/CND_Federal.pdf", b"%PDF-1.4 fake")
        zf.writestr("habilitacao/Balanco_2025.pdf", b"%PDF-1.4 fake")
        zf.writestr("catalogo_extra.rar", b"Rar!fake")
        zf.writestr("../zip_slip_malicioso.pdf", b"nao deve entrar")
        zf.writestr("__MACOSX/._lixo.pdf", b"ignorar")

    arquivos, avisos = inspecionar_arquivos_enviados([("anexos_fornecedor.zip", buf_zip.getvalue())])
    nomes = [a.nome_exibicao for a in arquivos]

    assert "Proposta_Comercial.pdf" in nomes
    assert "Planilha_Itens.xlsx" in nomes
    assert "Ficha_Tecnica.docx" in nomes
    assert "habilitacao/CND_Federal.pdf" in nomes
    assert not any("zip_slip" in n for n in nomes)
    assert not any("__MACOSX" in n for n in nomes)

    por_nome = {a.nome_exibicao: a for a in arquivos}
    assert por_nome["Proposta_Comercial.pdf"].selecionado_padrao is True
    assert por_nome["habilitacao/CND_Federal.pdf"].selecionado_padrao is False
    assert por_nome["habilitacao/Balanco_2025.pdf"].selecionado_padrao is False
    assert por_nome["catalogo_extra.rar"].selecionado_padrao is False
    assert "rar" in por_nome["catalogo_extra.rar"].aviso.lower()

    # Extração de conteúdo de .docx e .xlsx
    ext_docx = extrair_conteudo_arquivo(por_nome["Ficha_Tecnica.docx"])
    assert "SSD 512GB" in ext_docx["texto"]
    ext_xlsx = extrair_conteudo_arquivo(por_nome["Planilha_Itens.xlsx"])
    assert "AXPRO" in ext_xlsx["texto"]
    assert avisos == []


def test_montar_pacote_e_gerar_zip_limpo():
    item = {
        "ata": "11003/2026",
        "item": "00026",
        "catmat": "482392",
        "pdm_rotulo": "6661 - MICROCOMPUTADOR",
        "descricao": "MICROCOMPUTADOR",
        "fornecedor_nome": "EMPRESA EXEMPLO LTDA",
        "fornecedor_cnpj": "57601436000153",
        "orgao_gerenciador": "ORGAO FEDERAL EXEMPLO",
        "uasg": "160176",
        "uf": "PB",
        "valor_unitario": 2716.0,
        "data_vigencia_final": date(2027, 7, 15),
        "link_ata_pncp": "https://pncp.gov.br/app/atas/00394452000103/2025/25393/2",
    }
    arqs, _ = inspecionar_arquivos_enviados(
        [("Proposta_Item26.txt", b"Item 26: Microcomputador AXPRO Master, 16GB RAM, SSD 512GB, garantia 36 meses.")]
    )
    pacote = montar_pacote_equivalencia(
        item,
        especificacao_uasg="Microcomputador com 16GB RAM DDR4, SSD 512GB NVMe e garantia mínima 36 meses.",
        regras=REGRAS_COMPARACAO_PADRAO,
        trecho_ata={
            "arquivo_nome": "Ata_11003.pdf",
            "pagina_inicial": 2,
            "pagina_final": 3,
            "trecho": "26 Computador tipo I Marca AXPRO Modelo AXPRO MASTER 8GB RAM",
        },
        arquivos_selecionados=arqs,
    )
    assert pacote["tem_camada_1"] is True
    assert pacote["tem_camada_2"] is True
    assert "ESPECIFICAÇÃO DESEJADA PELA UASG" in pacote["prompt"]
    assert "CAMADA 1 — TRECHO OFICIAL DA ATA" in pacote["prompt"]
    assert "CAMADA 2 — DOCUMENTOS DA PROPOSTA" in pacote["prompt"]
    assert "AXPRO Master" in pacote["prompt"]

    zip_bytes = gerar_zip_pacote_equivalencia(
        pacote["prompt"],
        arquivos_selecionados=arqs,
        ata_pdf_bytes=b"%PDF-1.4 ata",
        ata_pdf_nome="Ata_11003.pdf",
    )
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        nomes_zip = zf.namelist()
    assert "00_PROMPT_E_REGRAS.txt" in nomes_zip
    assert "Ata_11003.pdf" in nomes_zip
    assert "Proposta_Item26.txt" in nomes_zip


def test_api_client_pncp_compra_e_download_seguro(tmp_path: Path, monkeypatch):
    cliente = ApiClient(cache=CacheSQLite(tmp_path / "cache.db"))

    monkeypatch.setattr(
        cliente,
        "_get_json",
        lambda *a, **kw: {
            "numeroCompra": "90011",
            "anoCompra": 2025,
            "processo": "64278008881202504",
            "modalidadeNome": "Pregão - Eletrônico",
            "objetoCompra": "Aquisição de TIC",
            "usuarioNome": "Compras.gov.br",
            "linkSistemaOrigem": "https://cnetmobile.estaleiro.serpro.gov.br/comprasnet-web/public/landing?destino=acompanhamento-compra&compra=16017605900112025",
            "linkProcessoEletronico": None,
        },
    )
    meta, err = cliente.consultar_pncp_compra("00394452000103", "2025", 25393)
    assert err is None
    assert meta is not None
    assert meta["link_sistema_origem"].startswith("https://cnetmobile.estaleiro.serpro.gov.br/")

    # Download bloqueia domínio fora do pncp.gov.br e protocolo HTTP
    dados, _, err_host = cliente.baixar_arquivo_pncp("https://exemplo-externo.invalid/arq.pdf")
    assert dados is None and err_host is not None
    dados2, _, err_http = cliente.baixar_arquivo_pncp("http://pncp.gov.br/arq.pdf")
    assert dados2 is None and err_http is not None

    # Download válido em pncp.gov.br
    resp_ok = MagicMock()
    resp_ok.__enter__.return_value = resp_ok
    resp_ok.__exit__.return_value = False
    resp_ok.url = "https://pncp.gov.br/pncp-api/v1/orgaos/00394452000103/compras/2025/25393/atas/2/arquivos/1"
    resp_ok.status_code = 200
    resp_ok.headers = {
        "Content-Length": "12",
        "Content-Disposition": 'attachment; filename="Ata_11003.pdf"',
    }
    resp_ok.iter_content.return_value = [b"%PDF-1.7 abc"]
    monkeypatch.setattr(cliente._sessao(), "get", lambda *a, **kw: resp_ok)

    conteudo, nome, err_ok = cliente.baixar_arquivo_pncp(resp_ok.url)
    assert err_ok is None
    assert conteudo == b"%PDF-1.7 abc"
    assert nome == "Ata_11003.pdf"


def test_cestas_preserva_verificacao_tecnica_e_aplica_especificacao_cesta(tmp_path: Path):
    repo = RepositorioCestas(tmp_path / "cestas.db")
    cesta = repo.criar_cesta("Computadores")
    item1 = {
        "ata": "11003/2026",
        "uasg": "160176",
        "item": "00026",
        "catmat": "482392",
        "descricao": "MICROCOMPUTADOR",
    }
    item2 = {
        "ata": "00029/2026",
        "uasg": "160047",
        "item": "00009",
        "catmat": "630339",
        "descricao": "MICROCOMPUTADOR TIPO II",
    }
    repo.adicionar_itens(cesta["id"], [item1, item2])

    qtd = repo.aplicar_especificacao_cesta(cesta["id"], "RAM 16GB, SSD 512GB, garantia 36 meses")
    assert qtd == 2

    chave1 = "11003/2026|160176|00026|482392"
    mudou = repo.atualizar_verificacao_tecnica(
        cesta["id"],
        chave1,
        status="Ressalvas",
        parecer="Ata tem 8GB RAM; conferir se proposta aceita 16GB.",
        link_sistema_origem="https://cnetmobile.estaleiro.serpro.gov.br/comprasnet-web/public/landing?compra=123",
    )
    assert mudou is True

    # Reatualizar item (simulando nova consulta de saldo) preserva os campos técnicos
    repo.atualizar_itens(cesta["id"], [dict(item1, saldo_api=10.0)])
    salvos = {f"{x['ata']}|{x['uasg']}|{x['item']}|{x['catmat']}": x for x in repo.listar_itens(cesta["id"])}
    assert salvos[chave1]["especificacao_uasg"] == "RAM 16GB, SSD 512GB, garantia 36 meses"
    assert salvos[chave1]["verificacao_tecnica_status"] == "Ressalvas"
    assert "8GB RAM" in salvos[chave1]["verificacao_tecnica_parecer"]
    assert salvos[chave1]["link_sistema_origem"].startswith("https://cnetmobile.estaleiro.serpro.gov.br/")
    assert salvos["00029/2026|160047|00009|630339"]["especificacao_uasg"] == "RAM 16GB, SSD 512GB, garantia 36 meses"


def test_cestas_persiste_contexto_orgao_uasg_e_uf(tmp_path: Path):
    db = tmp_path / "cestas_ctx.db"
    repo1 = RepositorioCestas(db)
    assert repo1.obter_contexto_orgao() == {"uasg": "", "uf": "", "orgao_info": None}

    repo1.salvar_contexto_orgao(
        uasg="153-079",
        uf="pr",
        orgao_info={"nomeUasg": "UNIVERSIDADE FEDERAL EXEMPLO", "siglaUf": "PR", "codigoMunicipioIbge": 4106902},
    )

    # Nova instância (simula reabrir o aplicativo)
    repo2 = RepositorioCestas(db)
    ctx = repo2.obter_contexto_orgao()
    assert ctx["uasg"] == "153079"
    assert ctx["uf"] == "PR"
    assert ctx["orgao_info"]["nomeUasg"] == "UNIVERSIDADE FEDERAL EXEMPLO"


def test_cestas_persiste_anexos_ata_e_pacote_com_cascata(tmp_path: Path):
    db = tmp_path / "cestas_anexos.db"
    repo = RepositorioCestas(db)
    cesta = repo.criar_cesta("Lab Química")
    item = {
        "ata": "00010/2026",
        "uasg": "153079",
        "item": "00005",
        "catmat": "450001",
        "descricao": "BALANCA ANALITICA",
    }
    repo.adicionar_itens(cesta["id"], [item])
    chave = "00010/2026|153079|00005|450001"

    arqs, _ = inspecionar_arquivos_enviados(
        [("Proposta_Balanca.txt", b"Marca Gehaka modelo AG200 220V")]
    )
    repo.salvar_conferencia_item(
        cesta["id"],
        chave,
        ata_trecho={"pagina_inicial": 2, "pagina_final": 2, "trecho": "5 BALANCA ANALITICA", "confianca": "alta"},
        ata_pdf_nome="Ata_10.pdf",
        ata_pdf_bytes=b"%PDF-1.7 ata",
        pacote={
            "prompt": "# Regras\nTexto completo do pacote salvo",
            "avisos": [],
            "tem_camada_1": True,
            "tem_camada_2": True,
            "total_caracteres": 38,
            "qtd_arquivos_proposta": 1,
            "gerado_em": "27/12/2026 17:15",
            "zip_bytes": b"nao deve ir no json",
        },
        novos_anexos=arqs,
    )
    # Mesclar novamente o mesmo arquivo não duplica
    repo.salvar_conferencia_item(cesta["id"], chave, novos_anexos=arqs)

    # Nova instância (simula reabrir o aplicativo)
    repo2 = RepositorioCestas(db)
    assert repo2.contar_anexos_por_item(cesta["id"]) == {chave: 1}
    conf = repo2.obter_conferencia_item(cesta["id"], chave)
    assert conf["ata_trecho"]["trecho"] == "5 BALANCA ANALITICA"
    assert conf["ata_pdf_bytes"] == b"%PDF-1.7 ata"
    assert conf["pacote"]["prompt"] == "# Regras\nTexto completo do pacote salvo"
    assert "zip_bytes" not in conf["pacote"]
    assert len(conf["anexos"]) == 1
    assert conf["anexos"][0]["nome_exibicao"] == "Proposta_Balanca.txt"
    assert conf["anexos"][0]["conteudo_bytes"] == b"Marca Gehaka modelo AG200 220V"

    # Remoção individual de anexo
    assert repo2.remover_anexo_item(cesta["id"], chave, conf["anexos"][0]["db_id"]) is True
    assert repo2.contar_anexos_por_item(cesta["id"]) == {}

    # Reanexa e remove o item da cesta -> cascata remove conferência e anexos
    repo2.salvar_conferencia_item(cesta["id"], chave, novos_anexos=arqs)
    repo2.remover_itens(cesta["id"], [chave])
    conf_vazia = repo2.obter_conferencia_item(cesta["id"], chave)
    assert conf_vazia["pacote"] is None
    assert conf_vazia["anexos"] == []

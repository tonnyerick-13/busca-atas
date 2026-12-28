"""Testes da exportação para Excel (.xlsx)."""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from src.busca import ResultadoBusca
from src.exportacao import gerar_excel, gerar_excel_cesta
from src.regras import FiltrosBusca


def test_gerar_excel_preserva_zeros_aba_futura_e_busca_incompleta():
    item_vig = {
        "oportunidade_rotulo": "Alta (88/100)",
        "proximidade_rotulo": "Mesmo município",
        "pdm_rotulo": "309 - ARMÁRIO AÇO",
        "catmat": "630010",
        "ata": "00022/2025",
        "item": "00039",
        "descricao": "ARMÁRIO AÇO",
        "valor_unitario": 971.0,
        "saldo_api": None,
        "max_universidade": None,
        "limite_50_pct": 4.5,
        "qtd_registrada": 9.0,
        "aceita_adesao": "conferir",
        "data_vigencia_inicial": date(2025, 12, 30),
        "data_vigencia_final": date(2026, 12, 30),
        "dias_para_vencer": 7,
        "esfera_rotulo": "Federal (F)",
        "uf": "RJ",
        "municipio": "RIO DE JANEIRO",
        "orgao_gerenciador": "COLEGIO PEDRO II",
        "uasg": "001234",
        "fornecedor_nome": "EMPRESA EXEMPLO LTDA",
        "fornecedor_cnpj": "00394502000144",
        "link_ata_pncp": "https://pncp.gov.br/app/atas/42414284000102/2025/202/3",
        "link_compra_pncp": "https://pncp.gov.br/app/editais/42414284000102/2025/000202",
        "alertas": ["Vence em menos de 15 dias", "Saldo/adesão: conferir"],
        "codigo_pncp_ata": "42414284000102-1-000202/2025-000003",
    }
    item_fut = dict(
        item_vig,
        ata="00999/2026",
        data_vigencia_inicial=date(2026, 12, 30),
        dias_para_iniciar=7,
        data_vigencia_final=date(2027, 12, 30),
        dias_para_vencer=372,
    )
    resultado = ResultadoBusca(
        itens_avaliados=[item_vig, item_fut],
        erros=["Saldo/adesão (ata 00022/2025): timeout"],
        data_busca=datetime(2026, 12, 23, 18, 30, 0),
        catmats=["309"],
        tipo_busca="pdm",
    )
    filtros = FiltrosBusca(palavras_descricao="armario", preco_max=1500.0, ufs_gerenciador=("RJ",))

    conteudo = gerar_excel(
        [item_vig],
        resultado,
        filtros,
        itens_futuros=[item_fut],
        contatos_fornecedores={
            "00394502000144": {
                "email": "contato@exemplo.com.br",
                "telefone": "(21) 3314-4144",
                "cidade_uf": "Rio de Janeiro/RJ",
            }
        },
        uf_carona="RJ",
        uasg_carona="153167",
    )
    wb = load_workbook(BytesIO(conteudo))

    assert "Resultados" in wb.sheetnames
    assert "Vigencia Futura" in wb.sheetnames
    assert "Resumo e Avisos" in wb.sheetnames

    ws = wb["Resultados"]
    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
    assert ws.cell(row=2, column=headers.index("Oportunidade") + 1).value == "Alta (88/100)"
    assert ws.cell(row=2, column=headers.index("Proximidade") + 1).value == "Mesmo município"
    assert ws.cell(row=2, column=headers.index("PDM") + 1).value == "309 - ARMÁRIO AÇO"
    assert ws.cell(row=2, column=headers.index("UASG") + 1).value == "001234"
    assert ws.cell(row=2, column=headers.index("UASG") + 1).number_format == "@"
    assert ws.cell(row=2, column=headers.index("CNPJ fornecedor") + 1).value == "00394502000144"
    assert ws.cell(row=2, column=headers.index("CNPJ fornecedor") + 1).number_format == "@"
    assert ws.cell(row=2, column=headers.index("E-mail fornecedor") + 1).value == "contato@exemplo.com.br"
    assert ws.cell(row=2, column=headers.index("Telefone fornecedor") + 1).value == "(21) 3314-4144"
    assert ws.cell(row=2, column=headers.index("Cidade/UF fornecedor") + 1).value == "Rio de Janeiro/RJ"
    assert ws.cell(row=2, column=headers.index("Link Ata PNCP") + 1).value == "https://pncp.gov.br/app/atas/42414284000102/2025/202/3"
    assert ws.cell(row=2, column=headers.index("Link Edital PNCP") + 1).value == "https://pncp.gov.br/app/editais/42414284000102/2025/000202"
    assert ws.cell(row=2, column=headers.index("Saldo adesão (API)") + 1).value == "conferir"
    assert ws.cell(row=2, column=headers.index("Valor unit. (R$)") + 1).value == 971.0

    ws_fut = wb["Vigencia Futura"]
    headers_fut = [ws_fut.cell(row=1, column=c).value for c in range(1, ws_fut.max_column + 1)]
    assert ws_fut.cell(row=2, column=headers_fut.index("Dias p/ iniciar") + 1).value == 7

    ws_resumo = wb["Resumo e Avisos"]
    valores_resumo = [ws_resumo.cell(row=r, column=2).value for r in range(1, ws_resumo.max_row + 1)]
    assert "BUSCA INCOMPLETA" in valores_resumo
    assert "PDM (grupo de material)" in valores_resumo
    erros_col_a = [ws_resumo.cell(row=r, column=1).value for r in range(1, ws_resumo.max_row + 1)]
    assert any("timeout" in str(v) for v in erros_col_a)


def test_gerar_excel_cesta():
    item_vig = {
        "oportunidade_rotulo": "Alta (90/100)",
        "proximidade_rotulo": "Mesmo município",
        "pdm_rotulo": "309 - ARMÁRIO AÇO",
        "catmat": "630010",
        "ata": "00022/2025",
        "item": "00039",
        "descricao": "ARMÁRIO AÇO",
        "valor_unitario": 971.0,
        "saldo_api": 10.0,
        "max_universidade": 4.5,
        "limite_50_pct": 4.5,
        "qtd_registrada": 9.0,
        "aceita_adesao": "Sim",
        "data_vigencia_inicial": date(2025, 12, 30),
        "data_vigencia_final": date(2026, 12, 30),
        "dias_para_vencer": 7,
        "vigencia_futura": False,
        "esfera_rotulo": "Federal (F)",
        "uf": "RJ",
        "municipio": "RIO DE JANEIRO",
        "orgao_gerenciador": "COLEGIO PEDRO II",
        "uasg": "153167",
        "fornecedor_nome": "EMPRESA EXEMPLO",
        "fornecedor_cnpj": "00394502000144",
        "link_ata_pncp": "https://pncp.gov.br/app/atas/42414284000102/2025/202/3",
        "link_compra_pncp": "https://pncp.gov.br/app/editais/42414284000102/2025/000202",
        "alertas": [],
        "codigo_pncp_ata": "42414284000102-1-000202/2025-000003",
        "quantidade_desejada": 3.0,
        "status_acompanhamento": "Aceitou",
        "verificacao_tecnica_status": "Atende",
        "observacoes_acompanhamento": "Fornecedor confirmou entrega em 15 dias",
        "data_status_atualizado": "24/12/2026 19:20",
    }
    item_rep = dict(
        item_vig,
        item="00040",
        verificacao_tecnica_status="Não atende",
        status_acompanhamento="A consultar",
    )
    conteudo = gerar_excel_cesta("Mobiliário Teste", [item_vig, item_rep], uf_carona="RJ", uasg_carona="153167")
    wb = load_workbook(BytesIO(conteudo))
    assert "Resultados" in wb.sheetnames
    assert "Acompanhamento" in wb.sheetnames
    assert "Resumo e Avisos" in wb.sheetnames
    ws_ac = wb["Acompanhamento"]
    cabs = [ws_ac.cell(row=1, column=c).value for c in range(1, ws_ac.max_column + 1)]
    assert ws_ac.cell(row=2, column=cabs.index("Status") + 1).value == "Aceitou"
    assert ws_ac.cell(row=2, column=cabs.index("Conferência técnica") + 1).value == "Atende"
    assert ws_ac.cell(row=3, column=cabs.index("Conferência técnica") + 1).value == "Não atende"
    assert ws_ac.cell(row=2, column=cabs.index("Qtd. desejada") + 1).value == 3.0
    assert ws_ac.cell(row=2, column=cabs.index("Valor total estimado (R$)") + 1).value == 2913.0
    assert ws_ac.cell(row=2, column=cabs.index("CNPJ fornecedor") + 1).value == "00394502000144"
    assert ws_ac.cell(row=2, column=cabs.index("CNPJ fornecedor") + 1).number_format == "@"
    assert ws_ac.cell(row=2, column=cabs.index("Observações") + 1).value == "Fornecedor confirmou entrega em 15 dias"
    ws_r = wb["Resumo e Avisos"]
    vals = [ws_r.cell(row=r, column=2).value for r in range(1, ws_r.max_row + 1)]
    assert "Mobiliário Teste" in vals
    labels_r = [ws_r.cell(row=r, column=1).value for r in range(1, ws_r.max_row + 1)]
    idx_rep = labels_r.index("Reprovados na conferência técnica (Não atende)") + 1
    assert ws_r.cell(row=idx_rep, column=2).value == 1

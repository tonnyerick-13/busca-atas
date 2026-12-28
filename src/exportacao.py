"""Exportação dos resultados filtrados para Excel (.xlsx) usando openpyxl."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.busca import ResultadoBusca
from src.regras import (
    FiltrosBusca,
    formatar_numero_br,
    normalizar_cnpj,
    separar_vigentes_e_futuros,
    url_https_segura,
)

PREFIXOS_FORMULA_PERIGOSOS = ("=", "+", "-", "@", "\t", "\r")


def sanitizar_texto_excel(valor: Any) -> Any:
    """Neutraliza textos iniciados por '=', '+', '-', '@' contra Formula Injection (CWE-1236)."""
    if not isinstance(valor, str) or not valor:
        return valor
    sem_espaco_esq = valor.lstrip(" \t\r\n")
    if valor.startswith(PREFIXOS_FORMULA_PERIGOSOS) or sem_espaco_esq.startswith(
        PREFIXOS_FORMULA_PERIGOSOS
    ):
        return f"'{valor}"
    return valor


def _escrever_celula(ws, row: int, column: int, value: Any):
    valor_seguro = sanitizar_texto_excel(value)
    cell = ws.cell(row=row, column=column, value=valor_seguro)
    if isinstance(valor_seguro, str):
        cell.data_type = "s"
    return cell

CABECALHOS_RESULTADOS = [
    "Oportunidade",
    "Proximidade",
    "PDM",
    "CATMAT",
    "Ata",
    "Item",
    "Descrição",
    "Valor unit. (R$)",
    "Saldo adesão (API)",
    "Máx. seu órgão (50%)",
    "Limite 50% (Lei)",
    "Qtd. registrada",
    "Aceita adesão",
    "Início vigência",
    "Fim vigência",
    "Dias p/ vencer",
    "Esfera",
    "UF",
    "Município",
    "Órgão gerenciador",
    "UASG",
    "Fornecedor",
    "CNPJ fornecedor",
    "E-mail fornecedor",
    "Telefone fornecedor",
    "Cidade/UF fornecedor",
    "Link Ata PNCP",
    "Link Edital PNCP",
    "Alertas",
    "Código PNCP da ata",
]

CABECALHOS_FUTUROS = [
    "Oportunidade",
    "Proximidade",
    "PDM",
    "CATMAT",
    "Ata",
    "Item",
    "Descrição",
    "Valor unit. (R$)",
    "Saldo adesão (API)",
    "Máx. seu órgão (50%)",
    "Limite 50% (Lei)",
    "Qtd. registrada",
    "Aceita adesão",
    "Início vigência",
    "Dias p/ iniciar",
    "Fim vigência",
    "Dias p/ vencer",
    "Esfera",
    "UF",
    "Município",
    "Órgão gerenciador",
    "UASG",
    "Fornecedor",
    "CNPJ fornecedor",
    "E-mail fornecedor",
    "Telefone fornecedor",
    "Cidade/UF fornecedor",
    "Link Ata PNCP",
    "Link Edital PNCP",
    "Alertas",
    "Código PNCP da ata",
]


def _contato_do_item(item: dict[str, Any], contatos: dict[str, dict[str, str]]) -> dict[str, str]:
    cnpj = normalizar_cnpj(item.get("fornecedor_cnpj"))
    if cnpj and cnpj in contatos:
        return contatos[cnpj]
    return {
        "email": "não consultado",
        "telefone": "não consultado",
        "cidade_uf": "não consultado",
    }


def _preencher_aba_itens(
    ws,
    itens: list[dict[str, Any]],
    cabecalhos: list[str],
    *,
    contatos: dict[str, dict[str, str]],
    incluir_dias_iniciar: bool,
    fonte_cabecalho: Font,
    fill_cabecalho: PatternFill,
    fill_alerta: PatternFill,
) -> None:
    col_texto = {
        cabecalhos.index(c) + 1
        for c in ("CATMAT", "Ata", "Item", "UASG", "CNPJ fornecedor", "Código PNCP da ata")
    }
    col_valor = cabecalhos.index("Valor unit. (R$)") + 1
    cols_qtd = {
        cabecalhos.index(c) + 1
        for c in ("Saldo adesão (API)", "Máx. seu órgão (50%)", "Limite 50% (Lei)", "Qtd. registrada")
    }
    cols_int = {cabecalhos.index("Dias p/ vencer") + 1}
    if incluir_dias_iniciar:
        cols_int.add(cabecalhos.index("Dias p/ iniciar") + 1)
    cols_link = {cabecalhos.index("Link Ata PNCP") + 1, cabecalhos.index("Link Edital PNCP") + 1}

    ws.append(cabecalhos)
    for col_idx in range(1, len(cabecalhos) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = fonte_cabecalho
        cell.fill = fill_cabecalho
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for row_idx, item in enumerate(itens, start=2):
        alertas = item.get("alertas") or []
        alertas_txt = "; ".join(alertas)
        dt_ini = item.get("data_vigencia_inicial")
        dt_fim = item.get("data_vigencia_final")
        dt_ini_val = dt_ini.strftime("%d/%m/%Y") if dt_ini is not None else "conferir"
        dt_fim_val = dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir"
        contato = _contato_do_item(item, contatos)

        valores = [
            str(item.get("oportunidade_rotulo") or "conferir"),
            str(item.get("proximidade_rotulo") or "conferir"),
            str(item.get("pdm_rotulo") or "conferir"),
            str(item.get("catmat") or ""),
            str(item.get("ata") or ""),
            str(item.get("item") or ""),
            str(item.get("descricao") or ""),
            item.get("valor_unitario") if item.get("valor_unitario") is not None else "conferir",
            item.get("saldo_api") if item.get("saldo_api") is not None else "conferir",
            item.get("max_universidade") if item.get("max_universidade") is not None else "conferir",
            item.get("limite_50_pct") if item.get("limite_50_pct") is not None else "conferir",
            item.get("qtd_registrada") if item.get("qtd_registrada") is not None else "conferir",
            str(item.get("aceita_adesao") or "conferir"),
            dt_ini_val,
        ]
        if incluir_dias_iniciar:
            valores.append(int(item.get("dias_para_iniciar") or 0))
        valores.extend(
            [
                dt_fim_val,
                item.get("dias_para_vencer") if item.get("dias_para_vencer") is not None else "conferir",
                str(item.get("esfera_rotulo") or "conferir"),
                str(item.get("uf") or "conferir"),
                str(item.get("municipio") or "conferir"),
                str(item.get("orgao_gerenciador") or "conferir"),
                str(item.get("uasg") or ""),
                str(item.get("fornecedor_nome") or "conferir"),
                str(item.get("fornecedor_cnpj") or "conferir"),
                str(contato.get("email") or "não consultado"),
                str(contato.get("telefone") or "não consultado"),
                str(contato.get("cidade_uf") or "não consultado"),
                str(item.get("link_ata_pncp") or "conferir"),
                str(item.get("link_compra_pncp") or "conferir"),
                alertas_txt,
                str(item.get("codigo_pncp_ata") or ""),
            ]
        )

        for col_idx, val in enumerate(valores, start=1):
            cell = _escrever_celula(ws, row=row_idx, column=col_idx, value=val)
            if col_idx in col_texto:
                cell.number_format = "@"
            elif col_idx == col_valor and isinstance(val, (int, float)):
                cell.number_format = '"R$ "#,##0.00'
            elif col_idx in cols_qtd and isinstance(val, (int, float)):
                cell.number_format = "#,##0.##"
            elif col_idx in cols_int and isinstance(val, (int, float)):
                cell.number_format = "0"
            elif col_idx in cols_link and isinstance(val, str) and url_https_segura(val):
                cell.hyperlink = url_https_segura(val)
                cell.font = Font(color="1D4ED8", underline="single")

            if alertas:
                cell.fill = fill_alerta

    ws.freeze_panes = "A2"
    ultima_col = get_column_letter(len(cabecalhos))
    ws.auto_filter.ref = f"A1:{ultima_col}{max(1, len(itens) + 1)}"

    larguras_max_por_nome = {
        "Descrição": 55,
        "Órgão gerenciador": 35,
        "Fornecedor": 35,
        "Alertas": 45,
        "Código PNCP da ata": 36,
        "Link Ata PNCP": 42,
        "Link Edital PNCP": 42,
        "E-mail fornecedor": 32,
        "PDM": 30,
        "Proximidade": 26,
        "Oportunidade": 22,
    }
    for col_idx, cab in enumerate(cabecalhos, start=1):
        maior = len(cab)
        for row_idx in range(2, min(len(itens) + 2, 200)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                maior = max(maior, len(str(val)))
        limite = larguras_max_por_nome.get(cab, 24)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(maior + 3, 12), limite)


def gerar_excel(
    itens_filtrados: list[dict[str, Any]],
    resultado_busca: ResultadoBusca,
    filtros: FiltrosBusca,
    *,
    itens_futuros: list[dict[str, Any]] | None = None,
    contatos_fornecedores: dict[str, dict[str, str]] | None = None,
    uf_carona: str | None = None,
    uasg_carona: str | None = None,
) -> bytes:
    """Gera planilha Excel (.xlsx) em memória com vigentes, vigência futura e resumo."""
    wb = Workbook()
    contatos = contatos_fornecedores or {}
    fill_cabecalho = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    fill_alerta = PatternFill(start_color="FFF9E6", end_color="FFF9E6", fill_type="solid")
    fonte_cabecalho = Font(bold=True, color="1F2937")

    # Aba 1: Resultados (atas vigentes agora)
    ws = wb.active
    ws.title = "Resultados"
    _preencher_aba_itens(
        ws,
        itens_filtrados,
        CABECALHOS_RESULTADOS,
        contatos=contatos,
        incluir_dias_iniciar=False,
        fonte_cabecalho=fonte_cabecalho,
        fill_cabecalho=fill_cabecalho,
        fill_alerta=fill_alerta,
    )

    # Aba 2 (opcional): Vigência Futura
    futuros = itens_futuros or []
    if futuros:
        ws_fut = wb.create_sheet(title="Vigencia Futura")
        _preencher_aba_itens(
            ws_fut,
            futuros,
            CABECALHOS_FUTUROS,
            contatos=contatos,
            incluir_dias_iniciar=True,
            fonte_cabecalho=fonte_cabecalho,
            fill_cabecalho=fill_cabecalho,
            fill_alerta=fill_alerta,
        )

    # Aba final: Resumo e Avisos
    ws_resumo = wb.create_sheet(title="Resumo e Avisos")
    status_texto = "BUSCA INCOMPLETA" if resultado_busca.erros else "Completa"
    tipo_txt = "PDM (grupo de material)" if resultado_busca.tipo_busca == "pdm" else "CATMAT"

    linhas_resumo = [
        ("Campo", "Valor"),
        ("Data/hora da consulta", resultado_busca.data_busca.strftime("%d/%m/%Y %H:%M:%S")),
        ("Status da consulta", status_texto),
        ("Tipo de busca", tipo_txt),
        ("Códigos consultados", ", ".join(resultado_busca.catmats)),
        ("Sua UASG (carona)", uasg_carona or "(não informada)"),
        ("Sua UF (carona)", uf_carona or "(não informada)"),
        ("Total de itens vigentes exibidos", len(itens_filtrados)),
        ("Total com vigência a iniciar (até 30 dias)", len(futuros)),
        ("Contatos de fornecedores incluídos (cache/consulta)", len(contatos)),
        ("Palavras na descrição", filtros.palavras_descricao or "(nenhuma)"),
        (
            "Preço unitário máximo (R$)",
            f"R$ {formatar_numero_br(filtros.preco_max)}" if filtros.preco_max is not None else "(sem limite)",
        ),
        ("UF(s) do órgão gerenciador", ", ".join(filtros.ufs_gerenciador) if filtros.ufs_gerenciador else "(todas)"),
        ("Quantidade mínima de saldo", formatar_numero_br(filtros.saldo_min)),
        ("Somente órgãos federais", "Sim" if filtros.so_federal else "Não"),
        ("Somente com adesão", "Sim" if filtros.so_adesao else "Não"),
        ("Dias mínimos até vencer", filtros.dias_min_vencimento),
        ("", ""),
        ("Avisos Legais (Lei 14.133/2021)", ""),
        (
            "Art. 86, § 8º",
            "Órgãos e entidades federais não podem aderir a atas estaduais, distritais ou municipais.",
        ),
        (
            "Art. 86, § 4º",
            "As aquisições adicionais por cada órgão não podem exceder 50% dos quantitativos registrados.",
        ),
        (
            "Art. 86, § 5º",
            "O quantitativo total de adesões na ata não pode exceder o dobro do quantitativo registrado.",
        ),
        (
            "Art. 86, § 2º",
            "A adesão exige justificativa de vantagem, preço compatível com o mercado e aceite do gerenciador e do fornecedor.",
        ),
        (
            "Contatos da Receita Federal",
            "E-mail e telefone vêm da base pública do CNPJ (Receita Federal) — em alguns casos pode ser o contato do contador.",
        ),
        (
            "Distância aproximada",
            "Quando o órgão gerenciador é de outro estado, a distância exibida é uma estimativa entre capitais (em linha reta).",
        ),
        (
            "Conferência final",
            "Este sistema apoia a tomada de decisão; a conferência final deve sempre ser feita no sistema oficial (Compras.gov.br / PNCP).",
        ),
    ]

    for row_idx, (col_a, col_b) in enumerate(linhas_resumo, start=1):
        ca = _escrever_celula(ws_resumo, row=row_idx, column=1, value=col_a)
        cb = _escrever_celula(ws_resumo, row=row_idx, column=2, value=col_b)
        if row_idx == 1:
            ca.font = fonte_cabecalho
            cb.font = fonte_cabecalho
            ca.fill = fill_cabecalho
            cb.fill = fill_cabecalho
        elif col_a in ("Status da consulta", "Avisos Legais (Lei 14.133/2021)"):
            ca.font = Font(bold=True)
            if col_a == "Status da consulta" and resultado_busca.erros:
                cb.font = Font(bold=True, color="B91C1C")
        cb.alignment = Alignment(wrap_text=True, vertical="top")

    if resultado_busca.erros:
        linha_atual = len(linhas_resumo) + 2
        cab_erro = _escrever_celula(
            ws_resumo, row=linha_atual, column=1, value="Erros registrados (BUSCA INCOMPLETA)"
        )
        cab_erro.font = Font(bold=True, color="B91C1C")
        for erro in resultado_busca.erros:
            linha_atual += 1
            _escrever_celula(ws_resumo, row=linha_atual, column=1, value=erro).alignment = Alignment(
                wrap_text=True
            )

    ws_resumo.column_dimensions["A"].width = 44
    ws_resumo.column_dimensions["B"].width = 90

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def gerar_excel_cesta(
    nome_cesta: str,
    itens_cesta: list[dict[str, Any]],
    *,
    contatos_fornecedores: dict[str, dict[str, str]] | None = None,
    uf_carona: str | None = None,
    uasg_carona: str | None = None,
    erros: list[str] | None = None,
) -> bytes:
    """Exporta somente os itens salvos em uma cesta (separando vigentes e futuras)."""
    vigentes, futuros = separar_vigentes_e_futuros(itens_cesta)
    wb = Workbook()
    contatos = contatos_fornecedores or {}
    erros_lista = list(erros or [])
    fill_cabecalho = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    fill_alerta = PatternFill(start_color="FFF9E6", end_color="FFF9E6", fill_type="solid")
    fonte_cabecalho = Font(bold=True, color="1F2937")

    ws = wb.active
    ws.title = "Resultados"
    _preencher_aba_itens(
        ws,
        vigentes,
        CABECALHOS_RESULTADOS,
        contatos=contatos,
        incluir_dias_iniciar=False,
        fonte_cabecalho=fonte_cabecalho,
        fill_cabecalho=fill_cabecalho,
        fill_alerta=fill_alerta,
    )

    if futuros:
        ws_fut = wb.create_sheet(title="Vigencia Futura")
        _preencher_aba_itens(
            ws_fut,
            futuros,
            CABECALHOS_FUTUROS,
            contatos=contatos,
            incluir_dias_iniciar=True,
            fonte_cabecalho=fonte_cabecalho,
            fill_cabecalho=fill_cabecalho,
            fill_alerta=fill_alerta,
        )

    # Aba Acompanhamento (status, quantidade desejada, valor total e observações)
    ws_acomp = wb.create_sheet(title="Acompanhamento")
    cabs_acomp = [
        "Status",
        "Conferência técnica",
        "Ata",
        "Item",
        "CATMAT",
        "Descrição",
        "Fornecedor",
        "CNPJ fornecedor",
        "Órgão gerenciador",
        "UASG",
        "Qtd. desejada",
        "Valor unit. (R$)",
        "Valor total estimado (R$)",
        "Fim vigência",
        "Atualizado em",
        "Observações",
    ]
    ws_acomp.append(cabs_acomp)
    for col_idx in range(1, len(cabs_acomp) + 1):
        cell = ws_acomp.cell(row=1, column=col_idx)
        cell.font = fonte_cabecalho
        cell.fill = fill_cabecalho
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    cores_status = {
        "Aceitou": PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid"),
        "Empenhado": PatternFill(start_color="E3F2FD", end_color="E3F2FD", fill_type="solid"),
        "Recusou": PatternFill(start_color="FFEBEE", end_color="FFEBEE", fill_type="solid"),
        "Consultado": PatternFill(start_color="FFFDE7", end_color="FFFDE7", fill_type="solid"),
    }
    contagem_status: dict[str, int] = {
        "A consultar": 0,
        "Consultado": 0,
        "Aceitou": 0,
        "Recusou": 0,
        "Empenhado": 0,
    }
    cols_texto_acomp = {
        cabs_acomp.index(c) + 1 for c in ("Ata", "Item", "CATMAT", "CNPJ fornecedor", "UASG")
    }
    col_qtd_acomp = cabs_acomp.index("Qtd. desejada") + 1
    cols_moeda_acomp = {
        cabs_acomp.index("Valor unit. (R$)") + 1,
        cabs_acomp.index("Valor total estimado (R$)") + 1,
    }
    qtd_nao_atende = 0
    for row_idx, item in enumerate(itens_cesta, start=2):
        status = str(item.get("status_acompanhamento") or "A consultar")
        status_tec = str(item.get("verificacao_tecnica_status") or "Não verificada")
        if status_tec == "Não atende":
            qtd_nao_atende += 1
        contagem_status[status] = contagem_status.get(status, 0) + 1
        qtd_des = float(item.get("quantidade_desejada") or 1.0)
        vu = item.get("valor_unitario")
        val_total = float(vu) * qtd_des if vu is not None else "conferir"
        dt_fim = item.get("data_vigencia_final")
        dt_fim_txt = dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir"
        valores_a = [
            status,
            status_tec,
            str(item.get("ata") or ""),
            str(item.get("item") or ""),
            str(item.get("catmat") or ""),
            str(item.get("descricao") or ""),
            str(item.get("fornecedor_nome") or "conferir"),
            str(item.get("fornecedor_cnpj") or "conferir"),
            str(item.get("orgao_gerenciador") or "conferir"),
            str(item.get("uasg") or ""),
            qtd_des,
            float(vu) if vu is not None else "conferir",
            val_total,
            dt_fim_txt,
            str(item.get("data_status_atualizado") or ""),
            str(item.get("observacoes_acompanhamento") or ""),
        ]
        fill_linha = cores_status.get(status)
        for col_idx, val in enumerate(valores_a, start=1):
            cell = _escrever_celula(ws_acomp, row=row_idx, column=col_idx, value=val)
            if col_idx in cols_texto_acomp:
                cell.number_format = "@"
            elif col_idx == col_qtd_acomp and isinstance(val, (int, float)):
                cell.number_format = "#,##0.##"
            elif col_idx in cols_moeda_acomp and isinstance(val, (int, float)):
                cell.number_format = '"R$ "#,##0.00'
            if fill_linha is not None:
                cell.fill = fill_linha

    ws_acomp.freeze_panes = "A2"
    ws_acomp.auto_filter.ref = f"A1:{get_column_letter(len(cabs_acomp))}{max(1, len(itens_cesta) + 1)}"
    for col_idx, cab in enumerate(cabs_acomp, start=1):
        maior = len(cab)
        for r in range(2, min(len(itens_cesta) + 2, 200)):
            v = ws_acomp.cell(row=r, column=col_idx).value
            if v is not None:
                maior = max(maior, len(str(v)))
        ws_acomp.column_dimensions[get_column_letter(col_idx)].width = min(max(maior + 3, 12), 50)

    ws_resumo = wb.create_sheet(title="Resumo e Avisos")
    status_texto = "BUSCA INCOMPLETA" if erros_lista else "Completa"
    linhas_resumo = [
        ("Campo", "Valor"),
        ("Cesta exportada", nome_cesta),
        ("Data/hora da exportação", datetime.now().strftime("%d/%m/%Y %H:%M:%S")),
        ("Status da última atualização de saldo", status_texto),
        ("Sua UASG (carona)", uasg_carona or "(não informada)"),
        ("Sua UF (carona)", uf_carona or "(não informada)"),
        ("Total de itens na cesta", len(itens_cesta)),
        ("Reprovados na conferência técnica (Não atende)", qtd_nao_atende),
        ("Vigentes", len(vigentes)),
        ("Vigência a iniciar", len(futuros)),
        ("Status — A consultar", contagem_status.get("A consultar", 0)),
        ("Status — Consultado", contagem_status.get("Consultado", 0)),
        ("Status — Aceitou", contagem_status.get("Aceitou", 0)),
        ("Status — Recusou", contagem_status.get("Recusou", 0)),
        ("Status — Empenhado", contagem_status.get("Empenhado", 0)),
        ("Contatos incluídos", len(contatos)),
        ("", ""),
        ("Avisos Legais (Lei 14.133/2021)", ""),
        ("Art. 86, § 8º", "Órgãos federais não aderem a atas estaduais, distritais ou municipais."),
        ("Art. 86, § 4º", "Cada órgão pode aderir a até 50% dos quantitativos registrados."),
        ("Art. 86, § 5º", "O total de adesões na ata não pode exceder o dobro do quantitativo registrado."),
        ("Art. 86, § 2º", "Exige justificativa de vantagem, preço de mercado e aceite do gerenciador e do fornecedor."),
        ("Conferência final", "Confirme sempre os dados finais no sistema oficial (Compras.gov.br / PNCP)."),
    ]
    for row_idx, (col_a, col_b) in enumerate(linhas_resumo, start=1):
        ca = _escrever_celula(ws_resumo, row=row_idx, column=1, value=col_a)
        cb = _escrever_celula(ws_resumo, row=row_idx, column=2, value=col_b)
        if row_idx == 1:
            ca.font = fonte_cabecalho
            cb.font = fonte_cabecalho
            ca.fill = fill_cabecalho
            cb.fill = fill_cabecalho
        elif col_a in ("Status da última atualização de saldo", "Avisos Legais (Lei 14.133/2021)"):
            ca.font = Font(bold=True)
            if col_a == "Status da última atualização de saldo" and erros_lista:
                cb.font = Font(bold=True, color="B91C1C")
        cb.alignment = Alignment(wrap_text=True, vertical="top")

    if erros_lista:
        linha_atual = len(linhas_resumo) + 2
        cab_erro = _escrever_celula(
            ws_resumo, row=linha_atual, column=1, value="Erros registrados (BUSCA INCOMPLETA)"
        )
        cab_erro.font = Font(bold=True, color="B91C1C")
        for erro in erros_lista:
            linha_atual += 1
            _escrever_celula(ws_resumo, row=linha_atual, column=1, value=erro).alignment = Alignment(
                wrap_text=True
            )

    ws_resumo.column_dimensions["A"].width = 40
    ws_resumo.column_dimensions["B"].width = 90

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()

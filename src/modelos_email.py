"""Gerenciamento, agrupamento e personalização de rascunhos de e-mail para adesão a atas."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from src.busca import chave_item_busca
from src.regras import formatar_numero_br, normalizar_cnpj

CAMINHO_MODELOS_PADRAO = Path(__file__).resolve().parent.parent / "config" / "modelos_email.json"
PADRAO_MARCADOR = re.compile(r"\{([a-zA-Z0-9_]+)\}")
TODAS_CHAVES_MODELO = (
    "fornecedor",
    "fornecedor_multiplo",
    "gerenciador",
    "gerenciador_multiplo",
    "cancelamento_fornecedor",
    "cancelamento_fornecedor_multiplo",
)

MARCADORES_DISPONIVEIS: list[tuple[str, str]] = [
    ("{ata}", "Número da ata (ex.: 00022/2025)"),
    ("{atas_lista}", "Lista de atas (quando houver 2+ itens)"),
    ("{item}", "Número do item na ata"),
    ("{qtd_itens}", "Quantidade de itens no e-mail consolidado"),
    ("{catmat}", "Código CATMAT"),
    ("{pdm}", "PDM (código e nome)"),
    ("{descricao}", "Descrição do item"),
    ("{quantidade}", "Quantidade desejada para adesão (1 item)"),
    ("{valor_unitario}", "Valor unitário (ex.: R$ 971,00)"),
    ("{valor_total_estimado}", "Valor total estimado (1 item)"),
    ("{tabela_itens}", "Tabela/lista em texto dos itens consolidados"),
    ("{valor_total_geral}", "Valor total geral dos itens consolidados"),
    ("{fornecedor}", "Razão social do fornecedor"),
    ("{cnpj_fornecedor}", "CNPJ do fornecedor"),
    ("{email_fornecedor}", "E-mail do fornecedor (se consultado)"),
    ("{telefone_fornecedor}", "Telefone do fornecedor (se consultado)"),
    ("{orgao_gerenciador}", "Nome do órgão gerenciador"),
    ("{uasg_gerenciador}", "UASG do órgão gerenciador"),
    ("{uf_gerenciador}", "UF do órgão gerenciador"),
    ("{vigencia_fim}", "Data final de vigência"),
    ("{codigo_pncp_ata}", "Código de controle da ata no PNCP"),
    ("{link_ata_pncp}", "Link oficial da ata no PNCP"),
    ("{link_compra_pncp}", "Link oficial do edital/compra no PNCP"),
    ("{seu_orgao}", "Nome do seu órgão (carona)"),
    ("{sua_uasg}", "Sua UASG"),
    ("{sua_uf}", "Sua UF"),
    ("{motivo_cancelamento}", "Motivo do cancelamento da cesta"),
]

MODELOS_PADRAO: dict[str, dict[str, str]] = {
    "fornecedor": {
        "assunto": "Consulta de adesão à ARP nº {ata} — Item {item} ({seu_orgao})",
        "corpo": (
            "Prezados,\n\n"
            "Em nome de {seu_orgao} (UASG {sua_uasg}/{sua_uf}), consultamos o interesse dessa empresa "
            "em fornecer o item abaixo por meio de adesão (carona) à Ata de Registro de Preços nº {ata}, "
            "gerenciada por {orgao_gerenciador} (UASG {uasg_gerenciador}/{uf_gerenciador}), "
            "nos termos do art. 86, § 2º, da Lei nº 14.133/2021:\n\n"
            "- Ata / Item: {ata} — Item {item}\n"
            "- CATMAT: {catmat}\n"
            "- Descrição: {descricao}\n"
            "- Quantidade pretendida: {quantidade}\n"
            "- Valor unitário registrado: {valor_unitario}\n"
            "- Valor total estimado: {valor_total_estimado}\n"
            "- Vigência da ata até: {vigencia_fim}\n"
            "- Link oficial no PNCP: {link_ata_pncp}\n\n"
            "Caso haja interesse, solicitamos a gentileza de encaminhar:\n"
            "1. Manifestação formal de aceite ao fornecimento nas condições registradas na ata;\n"
            "2. Proposta comercial atualizada com indicação de marca, modelo e fabricante;\n"
            "3. Catálogo ou ficha técnica do produto ofertado e prazo estimado de entrega.\n\n"
            "Ficamos à disposição para eventuais esclarecimentos.\n\n"
            "Atenciosamente,\n"
            "{seu_orgao} — UASG {sua_uasg}"
        ),
    },
    "fornecedor_multiplo": {
        "assunto": "Consulta de adesão — {qtd_itens} itens na(s) ARP nº {atas_lista} ({seu_orgao})",
        "corpo": (
            "Prezados,\n\n"
            "Em nome de {seu_orgao} (UASG {sua_uasg}/{sua_uf}), consultamos o interesse dessa empresa "
            "({fornecedor}, CNPJ {cnpj_fornecedor}) em fornecer os {qtd_itens} itens listados abaixo "
            "por meio de adesão (carona) à(s) respectiva(s) Ata(s) de Registro de Preços, "
            "nos termos do art. 86, § 2º, da Lei nº 14.133/2021:\n\n"
            "{tabela_itens}\n\n"
            "Valor total geral estimado: {valor_total_geral}\n\n"
            "Caso haja interesse (total ou parcial), solicitamos a gentileza de encaminhar:\n"
            "1. Manifestação formal de aceite ao fornecimento indicando quais itens podem ser atendidos;\n"
            "2. Proposta comercial atualizada com marca, modelo e fabricante de cada item;\n"
            "3. Catálogo ou ficha técnica dos produtos ofertados e prazo estimado de entrega.\n\n"
            "Ficamos à disposição para eventuais esclarecimentos.\n\n"
            "Atenciosamente,\n"
            "{seu_orgao} — UASG {sua_uasg}"
        ),
    },
    "gerenciador": {
        "assunto": "Solicitação de anuência para adesão à ARP nº {ata} — Item {item} ({seu_orgao})",
        "corpo": (
            "Prezado(a) responsável pela gestão da Ata,\n\n"
            "Em nome de {seu_orgao} (UASG {sua_uasg}/{sua_uf}), solicitamos a análise de disponibilidade "
            "de saldo e eventual anuência desse órgão para adesão (carona) ao item abaixo da "
            "Ata de Registro de Preços nº {ata}, conforme art. 86 da Lei nº 14.133/2021:\n\n"
            "- Ata / Item: {ata} — Item {item}\n"
            "- CATMAT: {catmat}\n"
            "- Descrição: {descricao}\n"
            "- Quantidade pretendida: {quantidade}\n"
            "- Valor unitário registrado: {valor_unitario}\n"
            "- Fornecedor registrado: {fornecedor} (CNPJ {cnpj_fornecedor})\n"
            "- Vigência da ata até: {vigencia_fim}\n"
            "- Código PNCP da ata: {codigo_pncp_ata}\n"
            "- Link oficial no PNCP: {link_ata_pncp}\n\n"
            "Agradecemos se puderem confirmar o saldo disponível para adesão e os procedimentos "
            "internos necessários para formalização.\n\n"
            "Atenciosamente,\n"
            "{seu_orgao} — UASG {sua_uasg}"
        ),
    },
    "gerenciador_multiplo": {
        "assunto": "Solicitação de anuência para adesão — {qtd_itens} itens da ARP nº {ata} ({seu_orgao})",
        "corpo": (
            "Prezado(a) responsável pela gestão da Ata,\n\n"
            "Em nome de {seu_orgao} (UASG {sua_uasg}/{sua_uf}), solicitamos a análise de disponibilidade "
            "de saldo e eventual anuência desse órgão ({orgao_gerenciador}, UASG {uasg_gerenciador}/{uf_gerenciador}) "
            "para adesão (carona) aos {qtd_itens} itens abaixo da Ata de Registro de Preços nº {ata}, "
            "conforme art. 86 da Lei nº 14.133/2021:\n\n"
            "{tabela_itens}\n\n"
            "Valor total geral estimado: {valor_total_geral}\n"
            "Código PNCP da ata: {codigo_pncp_ata}\n"
            "Link oficial no PNCP: {link_ata_pncp}\n\n"
            "Agradecemos se puderem confirmar o saldo disponível para cada item e os procedimentos "
            "internos necessários para formalização.\n\n"
            "Atenciosamente,\n"
            "{seu_orgao} — UASG {sua_uasg}"
        ),
    },
    "cancelamento_fornecedor": {
        "assunto": "Comunicado de desistência de adesão à ARP nº {ata} — Item {item} ({seu_orgao})",
        "corpo": (
            "Prezados,\n\n"
            "Em nome de {seu_orgao} (UASG {sua_uasg}/{sua_uf}), agradecemos a atenção prestada "
            "na consulta referente à adesão (carona) ao item abaixo da Ata de Registro de Preços nº {ata}, "
            "gerenciada por {orgao_gerenciador} (UASG {uasg_gerenciador}/{uf_gerenciador}):\n\n"
            "- Ata / Item: {ata} — Item {item}\n"
            "- CATMAT: {catmat}\n"
            "- Descrição: {descricao}\n"
            "- Quantidade anteriormente consultada: {quantidade}\n\n"
            "Informamos que, por motivo de {motivo_cancelamento}, não daremos prosseguimento "
            "à referida solicitação de adesão neste momento.\n\n"
            "Agradecemos pela colaboração e permanecemos à disposição.\n\n"
            "Atenciosamente,\n"
            "{seu_orgao} — UASG {sua_uasg}"
        ),
    },
    "cancelamento_fornecedor_multiplo": {
        "assunto": "Comunicado de desistência de adesão — {qtd_itens} itens na(s) ARP nº {atas_lista} ({seu_orgao})",
        "corpo": (
            "Prezados,\n\n"
            "Em nome de {seu_orgao} (UASG {sua_uasg}/{sua_uf}), agradecemos a atenção prestada "
            "na consulta referente à adesão (carona) aos {qtd_itens} itens listados abaixo "
            "({fornecedor}, CNPJ {cnpj_fornecedor}):\n\n"
            "{tabela_itens}\n\n"
            "Informamos que, por motivo de {motivo_cancelamento}, não daremos prosseguimento "
            "às referidas solicitações de adesão neste momento.\n\n"
            "Agradecemos pela colaboração e permanecemos à disposição.\n\n"
            "Atenciosamente,\n"
            "{seu_orgao} — UASG {sua_uasg}"
        ),
    },
}


def carregar_modelos(caminho: Path | str = CAMINHO_MODELOS_PADRAO) -> dict[str, dict[str, str]]:
    """Carrega os modelos salvos localmente, preenchendo eventuais lacunas com o padrão."""
    resultado = {k: dict(v) for k, v in MODELOS_PADRAO.items()}
    path = Path(caminho)
    if not path.exists():
        return resultado
    try:
        salvo = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return resultado
    if not isinstance(salvo, dict):
        return resultado
    for chave in TODAS_CHAVES_MODELO:
        bloco = salvo.get(chave)
        if isinstance(bloco, dict):
            if isinstance(bloco.get("assunto"), str):
                resultado[chave]["assunto"] = bloco["assunto"]
            if isinstance(bloco.get("corpo"), str):
                resultado[chave]["corpo"] = bloco["corpo"]
    return resultado


def salvar_modelos(modelos: dict[str, dict[str, str]], caminho: Path | str = CAMINHO_MODELOS_PADRAO) -> None:
    """Salva os modelos customizados em JSON UTF-8."""
    path = Path(caminho)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(modelos, ensure_ascii=False, indent=2), encoding="utf-8")


def restaurar_modelos_padrao(caminho: Path | str = CAMINHO_MODELOS_PADRAO) -> dict[str, dict[str, str]]:
    """Restaura e salva os modelos padrão."""
    padrao = {k: dict(v) for k, v in MODELOS_PADRAO.items()}
    salvar_modelos(padrao, caminho=caminho)
    return padrao


def _substituir_seguro(template: str, valores: dict[str, str]) -> str:
    return PADRAO_MARCADOR.sub(lambda m: valores.get(m.group(1), m.group(0)), template)


def _formatar_moeda_br(valor: float | None) -> str:
    if valor is None:
        return "conferir"
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def agrupar_itens_para_email(
    itens: list[dict[str, Any]],
    *,
    tipo: str,
    agrupar: bool = True,
) -> list[dict[str, Any]]:
    """Agrupa itens por CNPJ (fornecedor) ou UASG+Ata (gerenciador) quando agrupar=True."""
    if not agrupar:
        return [
            {
                "chave": f"item_{idx}_{chave_item_busca(item)}",
                "itens": [item],
                "tipo": tipo,
            }
            for idx, item in enumerate(itens)
        ]

    grupos: dict[str, list[dict[str, Any]]] = {}
    ordem: list[str] = []

    for idx, item in enumerate(itens):
        if tipo == "fornecedor":
            cnpj = normalizar_cnpj(item.get("fornecedor_cnpj"))
            chave = f"forn_{cnpj}" if len(cnpj) == 14 else f"sem_cnpj_{idx}"
        else:
            uasg = str(item.get("uasg") or "").strip()
            ata = str(item.get("ata") or "").strip()
            chave = f"ger_{uasg}|{ata}" if (uasg or ata) else f"sem_ata_{idx}"

        if chave not in grupos:
            grupos[chave] = []
            ordem.append(chave)
        grupos[chave].append(item)

    return [{"chave": c, "itens": grupos[c], "tipo": tipo} for c in ordem]


def formatar_tabela_itens_texto(
    itens: list[dict[str, Any]],
    quantidades: dict[str, float],
    *,
    incluir_fornecedor: bool = False,
) -> tuple[str, float | None]:
    """Formata lista numerada em texto puro para colar no e-mail e calcula o total geral."""
    linhas: list[str] = []
    total_geral = 0.0
    tem_preco = False

    for idx, item in enumerate(itens, start=1):
        chave = chave_item_busca(item)
        qtd = float(quantidades.get(chave, item.get("quantidade_desejada") or 1.0))
        val_unit = item.get("valor_unitario")
        if val_unit is not None:
            subtotal = float(val_unit) * qtd
            total_geral += subtotal
            tem_preco = True
            val_txt = _formatar_moeda_br(float(val_unit))
            sub_txt = _formatar_moeda_br(subtotal)
        else:
            val_txt = "conferir"
            sub_txt = "conferir"

        dt_fim = item.get("data_vigencia_final")
        vig_txt = dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir"
        desc = str(item.get("descricao") or "conferir").strip()
        if len(desc) > 160:
            desc = desc[:157] + "..."

        bloco = [
            f"{idx}. Ata {item.get('ata') or 'conferir'} | Item {item.get('item') or 'conferir'} | CATMAT {item.get('catmat') or 'conferir'}",
            f"   Descrição: {desc}",
            f"   Quantidade: {formatar_numero_br(qtd)} | Valor unit.: {val_txt} | Subtotal: {sub_txt}",
            f"   Órgão gerenciador: {item.get('orgao_gerenciador') or 'conferir'} (UASG {item.get('uasg') or 'conferir'}/{item.get('uf') or 'conferir'}) | Vigência até: {vig_txt}",
        ]
        if incluir_fornecedor:
            bloco.append(
                f"   Fornecedor: {item.get('fornecedor_nome') or 'conferir'} (CNPJ {item.get('fornecedor_cnpj') or 'conferir'})"
            )
        link = str(item.get("link_ata_pncp") or "").strip()
        if link:
            bloco.append(f"   PNCP: {link}")
        linhas.append("\n".join(bloco))

    return "\n\n".join(linhas), (round(total_geral, 2) if tem_preco else None)


def renderizar_rascunho(
    assunto_tpl: str,
    corpo_tpl: str,
    item: dict[str, Any],
    *,
    quantidade: float = 1.0,
    contato_fornecedor: dict[str, str] | None = None,
    seu_orgao: str = "",
    sua_uasg: str = "",
    sua_uf: str = "",
    motivo_cancelamento: str = "",
) -> tuple[str, str]:
    """Preenche assunto e corpo para 1 item sem quebrar em marcadores desconhecidos."""
    valor_unit = item.get("valor_unitario")
    valor_unit_txt = _formatar_moeda_br(float(valor_unit)) if valor_unit is not None else "conferir"
    valor_total_txt = (
        _formatar_moeda_br(float(valor_unit) * float(quantidade))
        if valor_unit is not None
        else "conferir"
    )
    dt_fim = item.get("data_vigencia_final")
    vigencia_fim = dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir"

    contato = contato_fornecedor or {}
    tabela_unit, _ = formatar_tabela_itens_texto(
        [item],
        {chave_item_busca(item): float(quantidade)},
        incluir_fornecedor=False,
    )
    valores = {
        "ata": str(item.get("ata") or "conferir"),
        "atas_lista": str(item.get("ata") or "conferir"),
        "item": str(item.get("item") or "conferir"),
        "qtd_itens": "1",
        "catmat": str(item.get("catmat") or "conferir"),
        "pdm": str(item.get("pdm_rotulo") or "conferir"),
        "descricao": str(item.get("descricao") or "conferir"),
        "quantidade": formatar_numero_br(float(quantidade)),
        "valor_unitario": valor_unit_txt,
        "valor_total_estimado": valor_total_txt,
        "valor_total_geral": valor_total_txt,
        "tabela_itens": tabela_unit,
        "fornecedor": str(item.get("fornecedor_nome") or "conferir"),
        "cnpj_fornecedor": str(item.get("fornecedor_cnpj") or "conferir"),
        "email_fornecedor": str(contato.get("email") or "conferir"),
        "telefone_fornecedor": str(contato.get("telefone") or "conferir"),
        "orgao_gerenciador": str(item.get("orgao_gerenciador") or "conferir"),
        "uasg_gerenciador": str(item.get("uasg") or "conferir"),
        "uf_gerenciador": str(item.get("uf") or "conferir"),
        "vigencia_fim": vigencia_fim,
        "codigo_pncp_ata": str(item.get("codigo_pncp_ata") or "conferir"),
        "link_ata_pncp": str(item.get("link_ata_pncp") or "conferir"),
        "link_compra_pncp": str(item.get("link_compra_pncp") or "conferir"),
        "seu_orgao": str(seu_orgao or "").strip() or "[SEU ÓRGÃO]",
        "sua_uasg": str(sua_uasg or "").strip() or "[SUA UASG]",
        "sua_uf": str(sua_uf or "").strip() or "[SUA UF]",
        "motivo_cancelamento": str(motivo_cancelamento or "").strip() or "desistência da adesão pelo órgão",
    }

    return _substituir_seguro(assunto_tpl, valores), _substituir_seguro(corpo_tpl, valores)


def renderizar_rascunho_grupo(
    assunto_tpl: str,
    corpo_tpl: str,
    itens_grupo: list[dict[str, Any]],
    *,
    quantidades: dict[str, float],
    contato_fornecedor: dict[str, str] | None = None,
    seu_orgao: str = "",
    sua_uasg: str = "",
    sua_uf: str = "",
    incluir_fornecedor_tabela: bool = False,
    motivo_cancelamento: str = "",
) -> tuple[str, str, float | None]:
    """Renderiza e-mail individual ou consolidado; retorna (assunto, corpo, total_geral)."""
    if not itens_grupo:
        return "", "", None

    if len(itens_grupo) == 1:
        unico = itens_grupo[0]
        qtd = float(quantidades.get(chave_item_busca(unico), unico.get("quantidade_desejada") or 1.0))
        assunto, corpo = renderizar_rascunho(
            assunto_tpl,
            corpo_tpl,
            unico,
            quantidade=qtd,
            contato_fornecedor=contato_fornecedor,
            seu_orgao=seu_orgao,
            sua_uasg=sua_uasg,
            sua_uf=sua_uf,
            motivo_cancelamento=motivo_cancelamento,
        )
        total = float(unico["valor_unitario"]) * qtd if unico.get("valor_unitario") is not None else None
        return assunto, corpo, (round(total, 2) if total is not None else None)

    primeiro = itens_grupo[0]
    tabela_txt, total_geral = formatar_tabela_itens_texto(
        itens_grupo,
        quantidades,
        incluir_fornecedor=incluir_fornecedor_tabela,
    )
    atas_unicas = list(dict.fromkeys(str(i.get("ata") or "").strip() for i in itens_grupo if i.get("ata")))
    atas_lista = ", ".join(atas_unicas) if atas_unicas else "conferir"
    contato = contato_fornecedor or {}
    total_txt = _formatar_moeda_br(total_geral)
    dt_fim = primeiro.get("data_vigencia_final")
    vig_fim = dt_fim.strftime("%d/%m/%Y") if dt_fim is not None else "conferir"

    valores = {
        "ata": str(primeiro.get("ata") or "conferir"),
        "atas_lista": atas_lista,
        "item": ", ".join(str(i.get("item") or "?") for i in itens_grupo),
        "qtd_itens": str(len(itens_grupo)),
        "catmat": ", ".join(dict.fromkeys(str(i.get("catmat") or "?") for i in itens_grupo)),
        "pdm": str(primeiro.get("pdm_rotulo") or "conferir"),
        "descricao": f"{len(itens_grupo)} itens (veja lista abaixo)",
        "quantidade": "conforme tabela",
        "valor_unitario": "conforme tabela",
        "valor_total_estimado": total_txt,
        "valor_total_geral": total_txt,
        "tabela_itens": tabela_txt,
        "fornecedor": str(primeiro.get("fornecedor_nome") or "conferir"),
        "cnpj_fornecedor": str(primeiro.get("fornecedor_cnpj") or "conferir"),
        "email_fornecedor": str(contato.get("email") or "conferir"),
        "telefone_fornecedor": str(contato.get("telefone") or "conferir"),
        "orgao_gerenciador": str(primeiro.get("orgao_gerenciador") or "conferir"),
        "uasg_gerenciador": str(primeiro.get("uasg") or "conferir"),
        "uf_gerenciador": str(primeiro.get("uf") or "conferir"),
        "vigencia_fim": vig_fim,
        "codigo_pncp_ata": str(primeiro.get("codigo_pncp_ata") or "conferir"),
        "link_ata_pncp": str(primeiro.get("link_ata_pncp") or "conferir"),
        "link_compra_pncp": str(primeiro.get("link_compra_pncp") or "conferir"),
        "seu_orgao": str(seu_orgao or "").strip() or "[SEU ÓRGÃO]",
        "sua_uasg": str(sua_uasg or "").strip() or "[SUA UASG]",
        "sua_uf": str(sua_uf or "").strip() or "[SUA UF]",
        "motivo_cancelamento": str(motivo_cancelamento or "").strip() or "desistência da adesão pelo órgão",
    }
    return _substituir_seguro(assunto_tpl, valores), _substituir_seguro(corpo_tpl, valores), total_geral


def montar_mailto_url(destinatario: str | None, assunto: str, corpo: str) -> str:
    """Monta link mailto: seguro para abrir o cliente de e-mail padrão do usuário."""
    dest = str(destinatario or "").strip()
    if dest.lower() in ("conferir", "não consultado"):
        dest = ""
    return f"mailto:{quote(dest)}?subject={quote(assunto)}&body={quote(corpo)}"


def montar_mailto_seguro(
    destinatario: str | None,
    assunto: str,
    corpo: str,
    *,
    limite_url: int = 1800,
) -> tuple[str, bool]:
    """Protege contra o limite de tamanho de mailto: no Windows.

    Retorna (url, corpo_omitido_por_tamanho).
    """
    dest = str(destinatario or "").strip()
    if dest.lower() in ("conferir", "não consultado"):
        dest = ""
    url_completa = montar_mailto_url(dest, assunto, corpo)
    if len(url_completa) <= limite_url:
        return url_completa, False
    return f"mailto:{quote(dest)}?subject={quote(assunto)}", True

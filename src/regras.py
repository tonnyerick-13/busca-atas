"""Regras de negócio puras (Lei 14.133/2021) para o Buscador de Atas."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from urllib.parse import urlparse

from src.geografia import calcular_proximidade

PADRAO_PNCP_COMPRA = re.compile(r"^(\d{14})-\d-(\d+)/(\d{4})$")
PADRAO_PNCP_ATA = re.compile(r"^(\d{14})-\d-(\d+)/(\d{4})-(\d+)$")
TOLERANCIA_NUMERICA = 0.01


@dataclass(frozen=True)
class PesosRanking:
    """Pesos configuráveis do indicador de oportunidade (somam 100 por padrão)."""

    proximidade: float = 35.0
    preco: float = 35.0
    saldo: float = 15.0
    vigencia: float = 15.0


@dataclass(frozen=True)
class FiltrosBusca:
    """Critérios de filtragem aplicáveis na Fase 1."""

    palavras_descricao: str = ""
    preco_max: float | None = None
    saldo_min: float = 1.0
    so_federal: bool = True
    so_adesao: bool = True
    dias_min_vencimento: int = 1
    ufs_gerenciador: tuple[str, ...] = ()


def normalizar_texto(texto: str | None) -> str:
    """Converte para minúsculas e remove acentos para comparação textual."""
    if not texto:
        return ""
    decomposto = unicodedata.normalize("NFD", str(texto).lower())
    return "".join(ch for ch in decomposto if unicodedata.category(ch) != "Mn")


def normalizar_numero_item(valor: Any) -> str:
    """Remove zeros à esquerda do número do item (ex.: '00039' -> '39')."""
    texto = str(valor or "").strip()
    if not texto:
        return ""
    return texto.lstrip("0") or "0"


def normalizar_cnpj(valor: Any) -> str:
    """Retorna apenas os dígitos do CNPJ, completando com zeros à esquerda até 14."""
    digitos = re.sub(r"\D", "", str(valor or "").strip())
    if not digitos:
        return ""
    if len(digitos) < 14:
        digitos = digitos.zfill(14)
    return digitos


def extrair_cnpj_pncp_compra(numero_controle: str | None) -> tuple[str, int, str] | None:
    """Extrai (cnpj, sequencial, ano) de numeroControlePncpCompra."""
    texto = str(numero_controle or "").strip()
    match = PADRAO_PNCP_COMPRA.match(texto)
    if not match:
        return None
    return match.group(1), int(match.group(2)), match.group(3)


def extrair_dados_pncp_ata(numero_controle_ata: str | None) -> tuple[str, str, str, str] | None:
    """Extrai (cnpj, seq_compra_str, ano, seq_ata_str) de numeroControlePncpAta."""
    texto = str(numero_controle_ata or "").strip()
    match = PADRAO_PNCP_ATA.match(texto)
    if not match:
        return None
    return match.group(1), match.group(2), match.group(3), match.group(4)


def gerar_links_pncp(
    numero_controle_compra: str | None,
    numero_controle_ata: str | None,
) -> tuple[str, str]:
    """Gera (link_ata_pncp, link_compra_pncp) offline a partir dos códigos PNCP."""
    link_compra = ""
    match_compra = PADRAO_PNCP_COMPRA.match(str(numero_controle_compra or "").strip())
    if match_compra:
        cnpj_c, seq_c_str, ano_c = match_compra.group(1), match_compra.group(2), match_compra.group(3)
        link_compra = f"https://pncp.gov.br/app/editais/{cnpj_c}/{ano_c}/{seq_c_str}"

    link_ata = ""
    dados_ata = extrair_dados_pncp_ata(numero_controle_ata)
    if dados_ata:
        cnpj_a, seq_c_str, ano_a, seq_a_str = dados_ata
        link_ata = f"https://pncp.gov.br/app/atas/{cnpj_a}/{ano_a}/{int(seq_c_str)}/{int(seq_a_str)}"

    return link_ata, link_compra


def url_https_segura(url: Any) -> str:
    """Retorna a URL limpa somente se usar protocolo HTTPS com domínio válido."""
    texto = str(url or "").strip()
    if not texto or any(ch.isspace() or ord(ch) < 32 for ch in texto):
        return ""
    parsed = urlparse(texto)
    if parsed.scheme.lower() != "https" or not parsed.netloc or "." not in parsed.netloc:
        return ""
    return texto


def limpar_texto_externo_curto(texto: Any, max_len: int = 140) -> str:
    """Remove caracteres de controle e colchetes de Markdown em títulos vindos de APIs."""
    bruto = " ".join(str(texto or "").split())
    sem_ctrl = "".join(ch for ch in bruto if ord(ch) >= 32)
    seguro = sem_ctrl.replace("[", "(").replace("]", ")")
    if len(seguro) > max_len:
        return seguro[: max_len - 1].rstrip() + "…"
    return seguro


def parse_lista_catmats(texto: str) -> list[str]:
    """Separa códigos numéricos (CATMAT ou PDM) por vírgula, ponto e vírgula, espaço ou linha."""
    if not texto:
        return []
    tokens = re.split(r"[,;\s]+", texto.strip())
    codigos: list[str] = []
    vistos: set[str] = set()
    for token in tokens:
        limpo = token.strip()
        if not limpo:
            continue
        if limpo.isdigit() and limpo not in vistos:
            vistos.add(limpo)
            codigos.append(limpo)
    return codigos


def parse_preco_br(texto: str | None) -> float | None:
    """Converte preço textual em formato brasileiro ou padrão para float.

    Aceita vazio -> None, '1.500,50', '1500,50', '1500.50' e '971'.
    """
    bruto = str(texto or "").strip()
    if not bruto:
        return None
    limpo = bruto.replace("R$", "").replace(" ", "")
    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        valor = float(limpo)
    except ValueError as exc:
        raise ValueError(f"Preço inválido: {texto!r}") from exc
    if valor < 0:
        raise ValueError("O preço máximo não pode ser negativo.")
    return valor


def validar_filtros_minimos(
    tipo_busca: str,
    codigos: list[str],
    palavras_descricao: str = "",
    preco_max: float | None = None,
    ufs_gerenciador: tuple[str, ...] | list[str] = (),
) -> tuple[bool, str | None]:
    """Exige pelo menos um código e, apenas na busca por PDM, ao menos um 2º filtro."""
    if not codigos:
        rotulo = "PDM" if tipo_busca == "pdm" else "CATMAT"
        return False, f"Informe pelo menos um código {rotulo} válido (somente números)."

    if tipo_busca == "pdm":
        tem_palavra = bool(str(palavras_descricao or "").strip())
        tem_preco = preco_max is not None
        tem_uf = bool(list(ufs_gerenciador))
        if not (tem_palavra or tem_preco or tem_uf):
            return (
                False,
                "Na busca por **PDM**, informe pelo menos **1 filtro adicional** para agilizar a consulta: "
                "**Palavras na descrição**, **Preço unitário máximo** ou **UF do órgão gerenciador**.",
            )

    return True, None


def parse_data_iso(valor: Any) -> date | None:
    """Converte data ISO ('YYYY-MM-DD' ou 'YYYY-MM-DDTHH:MM:SS') em date."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        try:
            return datetime.fromisoformat(texto).date()
        except ValueError:
            return None


def _to_float(valor: Any) -> float | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def formatar_numero_br(valor: float | None) -> str:
    """Formata número para exibição amigável em português (sem casas se inteiro)."""
    if valor is None:
        return "conferir"
    if abs(valor - round(valor)) < 1e-9:
        return f"{int(round(valor)):,}".replace(",", ".")
    texto = f"{valor:,.2f}".rstrip("0").rstrip(".")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def interpretar_esfera(esfera_id: str | None) -> tuple[str, bool | None]:
    """Interpreta esferaId do PNCP conforme Regra 1 (nunca usa prefixo de UASG)."""
    val = str(esfera_id or "").strip().upper()
    if not val:
        return "conferir", None
    if val == "F":
        return "Federal (F)", True
    if val == "E":
        return "Estadual (E)", False
    if val == "M":
        return "Municipal (M)", False
    if val == "D":
        return "Distrital (D)", False
    return f"Outra ({val}) — conferir", False


def agregar_unidades_item(resultado_ep2: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Agrega as linhas retornadas por /modulo-arp/3_consultarUnidadesItem.

    Usa o campo real `saldoAdesoes` (plural), confirmado na Etapa 0.
    """
    if not resultado_ep2:
        return {
            "saldo_api": None,
            "aceita_adesao": "conferir",
            "qtd_limite_adesao_api": None,
            "qtd_registrada_ep2": None,
        }

    saldos = [v for linha in resultado_ep2 if (v := _to_float(linha.get("saldoAdesoes"))) is not None]
    limites = [v for linha in resultado_ep2 if (v := _to_float(linha.get("qtdLimiteAdesao"))) is not None]
    qtds_reg = [
        v for linha in resultado_ep2 if (v := _to_float(linha.get("quantidadeRegistrada"))) is not None
    ]
    flags_aceita = [linha.get("aceitaAdesao") for linha in resultado_ep2]

    if True in flags_aceita:
        aceita = "Sim"
    elif False in flags_aceita:
        aceita = "Não"
    else:
        aceita = "conferir"

    return {
        "saldo_api": max(saldos) if saldos else None,
        "aceita_adesao": aceita,
        "qtd_limite_adesao_api": max(limites) if limites else None,
        "qtd_registrada_ep2": sum(qtds_reg) if qtds_reg else None,
    }


def extrair_fornecedor_pncp(resultados_ep5: list[dict[str, Any]] | None) -> tuple[str | None, str | None]:
    """Recupera fornecedor do PNCP somente quando há um único vencedor."""
    if not isinstance(resultados_ep5, list) or len(resultados_ep5) != 1:
        return None, None
    unico = resultados_ep5[0]
    if not isinstance(unico, dict):
        return None, None
    nome = str(unico.get("nomeRazaoSocialFornecedor") or "").strip() or None
    cnpj = normalizar_cnpj(unico.get("niFornecedor")) or None
    return nome, cnpj


def chave_deduplicacao_item(item: dict[str, Any]) -> tuple[str, str, str, str]:
    """Gera chave única para deduplicação entre janelas/páginas."""
    return (
        str(item.get("numeroAtaRegistroPreco") or "").strip(),
        str(item.get("codigoUnidadeGerenciadora") or "").strip(),
        normalizar_numero_item(item.get("numeroItem")),
        normalizar_cnpj(item.get("niFornecedor")),
    )


def deduplicar_itens_arp(itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove registros duplicados preservando a primeira ocorrência."""
    unicos: list[dict[str, Any]] = []
    vistos: set[tuple[str, str, str, str]] = set()
    for item in itens:
        chave = chave_deduplicacao_item(item)
        if chave in vistos:
            continue
        vistos.add(chave)
        unicos.append(item)
    return unicos


def avaliar_item(
    item_arp: dict[str, Any],
    *,
    unidades_ep2: list[dict[str, Any]] | None = None,
    uasg_info: dict[str, Any] | None = None,
    esfera_id: str | None = None,
    fornecedor_reserva: tuple[str | None, str | None] = (None, None),
    saldo_consultado: bool = True,
    uf_carona: str | None = None,
    municipio_ibge_carona: int | str | None = None,
    data_referencia: date | None = None,
) -> dict[str, Any]:
    """Consolida dados brutos e aplica as regras da Lei 14.133/2021 para um item."""
    hoje = data_referencia or date.today()
    data_ini = parse_data_iso(item_arp.get("dataVigenciaInicial"))
    data_fim = parse_data_iso(item_arp.get("dataVigenciaFinal"))
    dias_para_vencer = (data_fim - hoje).days if data_fim is not None else None

    vigencia_futura = bool(data_ini is not None and data_ini > hoje)
    dias_para_iniciar = (data_ini - hoje).days if vigencia_futura and data_ini is not None else 0
    if vigencia_futura and data_ini is not None:
        situacao_vigencia = f"A iniciar em {dias_para_iniciar} dia(s)"
    elif dias_para_vencer is not None and dias_para_vencer < 0:
        situacao_vigencia = "Vencida"
    else:
        situacao_vigencia = "Vigente"

    agg = agregar_unidades_item(unidades_ep2)
    saldo_api = agg["saldo_api"]
    aceita_adesao = agg["aceita_adesao"]
    qtd_limite_adesao_api = agg["qtd_limite_adesao_api"]
    qtd_registrada_ep2 = agg["qtd_registrada_ep2"]

    qtd_homologada_ep1 = _to_float(item_arp.get("quantidadeHomologadaItem"))
    qtd_registrada = qtd_homologada_ep1 if qtd_homologada_ep1 is not None else qtd_registrada_ep2
    maximo_adesao = _to_float(item_arp.get("maximoAdesao"))

    limite_50_pct = round(qtd_registrada * 0.5, 2) if qtd_registrada is not None else None
    limite_global_lei = round(qtd_registrada * 2.0, 2) if qtd_registrada is not None else None

    if limite_50_pct is not None and saldo_api is not None:
        max_universidade: float | None = round(min(limite_50_pct, saldo_api), 2)
    else:
        max_universidade = None

    esfera_rotulo, esfera_eh_federal = interpretar_esfera(esfera_id)

    forn_nome_ep1 = str(item_arp.get("nomeRazaoSocialFornecedor") or "").strip() or None
    forn_cnpj_ep1 = normalizar_cnpj(item_arp.get("niFornecedor")) or None
    res_nome, res_cnpj = fornecedor_reserva
    fornecedor_nome = forn_nome_ep1 or res_nome or "conferir"
    fornecedor_cnpj = forn_cnpj_ep1 or res_cnpj or "conferir"

    sigla_uf = str((uasg_info or {}).get("siglaUf") or "").strip().upper() or "conferir"
    municipio = str((uasg_info or {}).get("nomeMunicipioIbge") or "").strip() or "conferir"
    codigo_municipio_ibge = (uasg_info or {}).get("codigoMunicipioIbge")

    codigo_pdm = str(item_arp.get("codigoPdm") or "").strip()
    nome_pdm = str(item_arp.get("nomePdm") or "").strip()
    if codigo_pdm and nome_pdm:
        pdm_rotulo = f"{codigo_pdm} - {nome_pdm}"
    else:
        pdm_rotulo = codigo_pdm or nome_pdm or "conferir"

    prox = calcular_proximidade(
        uf_carona,
        municipio_ibge_carona,
        sigla_uf,
        codigo_municipio_ibge,
        nome_municipio_gerenciador=municipio if municipio != "conferir" else None,
    )

    alertas: list[str] = []
    if vigencia_futura and data_ini is not None:
        alertas.append(f"Vigência ainda não iniciada (inicia em {data_ini.strftime('%d/%m/%Y')})")
    if dias_para_vencer is not None and 0 <= dias_para_vencer < 15:
        alertas.append("Vence em menos de 15 dias")
    if esfera_eh_federal is None:
        alertas.append("Esfera do órgão: conferir")
    if not saldo_consultado or saldo_api is None or aceita_adesao == "conferir":
        alertas.append("Saldo/adesão: conferir")
    if fornecedor_nome == "conferir" or fornecedor_cnpj == "conferir":
        alertas.append("Fornecedor: conferir")

    # Regra 2: alertas de divergência entre limites da API e o cálculo legal (2x global)
    if maximo_adesao is not None and maximo_adesao > 0 and limite_global_lei is not None:
        if abs(maximo_adesao - limite_global_lei) > TOLERANCIA_NUMERICA:
            alertas.append(
                f"Máx. adesão na API ({formatar_numero_br(maximo_adesao)}) diverge do dobro da qtd. ({formatar_numero_br(limite_global_lei)})"
            )
    if qtd_limite_adesao_api is not None and qtd_limite_adesao_api > 0 and limite_global_lei is not None:
        if abs(qtd_limite_adesao_api - limite_global_lei) > TOLERANCIA_NUMERICA:
            alertas.append(
                f"Limite adesão (unidades) ({formatar_numero_br(qtd_limite_adesao_api)}) diverge do dobro da qtd. ({formatar_numero_br(limite_global_lei)})"
            )
    if saldo_api is not None and limite_global_lei is not None and qtd_registrada is not None and qtd_registrada > 0:
        if saldo_api - limite_global_lei > TOLERANCIA_NUMERICA:
            alertas.append("Saldo da API maior que o dobro da qtd. registrada")
    if qtd_registrada_ep2 is not None and qtd_homologada_ep1 is not None:
        if abs(qtd_registrada_ep2 - qtd_homologada_ep1) > TOLERANCIA_NUMERICA:
            alertas.append("Qtd. registrada diverge entre APIs")
    if maximo_adesao is not None and aceita_adesao in ("Sim", "Não"):
        if maximo_adesao > 0 and aceita_adesao == "Não":
            alertas.append("Divergência sobre adesão entre APIs")
        elif maximo_adesao <= 0 and aceita_adesao == "Sim":
            alertas.append("Divergência sobre adesão entre APIs")

    codigo_pncp_ata = str(item_arp.get("numeroControlePncpAta") or "").strip()
    codigo_pncp_compra = str(item_arp.get("numeroControlePncpCompra") or "").strip()
    link_ata_pncp, link_compra_pncp = gerar_links_pncp(codigo_pncp_compra, codigo_pncp_ata)

    return {
        "catmat": str(item_arp.get("codigoItem") or "").strip(),
        "codigo_pdm": codigo_pdm,
        "nome_pdm": nome_pdm,
        "pdm_rotulo": pdm_rotulo,
        "ata": str(item_arp.get("numeroAtaRegistroPreco") or "").strip(),
        "uasg": str(item_arp.get("codigoUnidadeGerenciadora") or "").strip(),
        "orgao_gerenciador": str(item_arp.get("nomeUnidadeGerenciadora") or "").strip() or "conferir",
        "item": str(item_arp.get("numeroItem") or "").strip(),
        "descricao": str(item_arp.get("descricaoItem") or "").strip(),
        "valor_unitario": _to_float(item_arp.get("valorUnitario")),
        "qtd_registrada": qtd_registrada,
        "maximo_adesao_api": maximo_adesao,
        "saldo_api": saldo_api,
        "qtd_limite_adesao_api": qtd_limite_adesao_api,
        "limite_50_pct": limite_50_pct,
        "limite_global_lei": limite_global_lei,
        "max_universidade": max_universidade,
        "aceita_adesao": aceita_adesao,
        "saldo_consultado": saldo_consultado,
        "data_vigencia_inicial": data_ini,
        "data_vigencia_final": data_fim,
        "dias_para_vencer": dias_para_vencer,
        "vigencia_futura": vigencia_futura,
        "dias_para_iniciar": dias_para_iniciar,
        "situacao_vigencia": situacao_vigencia,
        "esfera_id": str(esfera_id or "").strip().upper() or None,
        "esfera_rotulo": esfera_rotulo,
        "esfera_eh_federal": esfera_eh_federal,
        "uf": sigla_uf,
        "municipio": municipio,
        "codigo_municipio_ibge": codigo_municipio_ibge,
        "proximidade_rotulo": prox["rotulo"],
        "proximidade_nivel": prox["nivel_proximidade"],
        "distancia_km": prox["distancia_km"],
        "nota_proximidade": prox["nota_proximidade"],
        "pontuacao_oportunidade": None,
        "oportunidade_rotulo": "conferir",
        "oportunidade_parcial": True,
        "fornecedor_nome": fornecedor_nome,
        "fornecedor_cnpj": fornecedor_cnpj,
        "item_excluido": bool(item_arp.get("itemExcluido")),
        "codigo_pncp_ata": codigo_pncp_ata,
        "codigo_pncp_compra": codigo_pncp_compra,
        "link_ata_pncp": link_ata_pncp,
        "link_compra_pncp": link_compra_pncp,
        "alertas": alertas,
        "_raw_arp": {
            "codigoItem": item_arp.get("codigoItem"),
            "numeroAtaRegistroPreco": item_arp.get("numeroAtaRegistroPreco"),
            "codigoUnidadeGerenciadora": item_arp.get("codigoUnidadeGerenciadora"),
            "nomeUnidadeGerenciadora": item_arp.get("nomeUnidadeGerenciadora"),
            "numeroItem": item_arp.get("numeroItem"),
            "descricaoItem": item_arp.get("descricaoItem"),
            "valorUnitario": item_arp.get("valorUnitario"),
            "quantidadeHomologadaItem": item_arp.get("quantidadeHomologadaItem"),
            "maximoAdesao": item_arp.get("maximoAdesao"),
            "dataVigenciaInicial": item_arp.get("dataVigenciaInicial"),
            "dataVigenciaFinal": item_arp.get("dataVigenciaFinal"),
            "niFornecedor": item_arp.get("niFornecedor"),
            "nomeRazaoSocialFornecedor": item_arp.get("nomeRazaoSocialFornecedor"),
            "itemExcluido": item_arp.get("itemExcluido"),
            "numeroControlePncpAta": item_arp.get("numeroControlePncpAta"),
            "numeroControlePncpCompra": item_arp.get("numeroControlePncpCompra"),
            "codigoPdm": item_arp.get("codigoPdm"),
            "nomePdm": item_arp.get("nomePdm"),
        },
    }


def aplicar_filtros(itens_avaliados: list[dict[str, Any]], filtros: FiltrosBusca) -> list[dict[str, Any]]:
    """Filtra itens avaliados mantendo itens com dados ausentes marcados como 'conferir'."""
    palavras = [p for p in normalizar_texto(filtros.palavras_descricao).split() if p]
    ufs_filtro = {u.strip().upper() for u in filtros.ufs_gerenciador if u and u.strip()}
    filtrados: list[dict[str, Any]] = []

    for item in itens_avaliados:
        if item.get("item_excluido"):
            continue

        dias = item.get("dias_para_vencer")
        if dias is None or dias < 0 or dias < filtros.dias_min_vencimento:
            continue

        if palavras:
            desc_norm = normalizar_texto(item.get("descricao"))
            if not all(p in desc_norm for p in palavras):
                continue

        if ufs_filtro:
            uf_item = str(item.get("uf") or "").strip().upper()
            if uf_item and uf_item != "CONFERIR" and uf_item not in ufs_filtro:
                continue

        valor_unit = item.get("valor_unitario")
        if filtros.preco_max is not None and valor_unit is not None and valor_unit > filtros.preco_max:
            continue

        if filtros.so_federal and item.get("esfera_eh_federal") is False:
            continue

        if filtros.so_adesao:
            aceita = item.get("aceita_adesao")
            max_ad = item.get("maximo_adesao_api")
            if aceita == "Não":
                continue
            if aceita == "conferir" and max_ad is not None and max_ad <= 0:
                continue

        if filtros.saldo_min > 0:
            max_univ = item.get("max_universidade")
            lim_50 = item.get("limite_50_pct")
            if max_univ is not None:
                if max_univ < filtros.saldo_min:
                    continue
            else:
                if lim_50 is not None and lim_50 < filtros.saldo_min:
                    continue

        filtrados.append(item)

    return filtrados


def separar_vigentes_e_futuros(
    itens: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separa itens já vigentes dos itens cuja vigência ainda vai iniciar."""
    vigentes = [item for item in itens if not item.get("vigencia_futura")]
    futuros = [item for item in itens if item.get("vigencia_futura")]
    return vigentes, futuros


def calcular_pontuacao_oportunidade(
    itens: list[dict[str, Any]],
    *,
    saldo_desejado: float = 1.0,
    pesos: PesosRanking | None = None,
    uf_carona: str | None = None,
    municipio_ibge_carona: int | str | None = None,
    nome_municipio_carona: str | None = None,
    contatos_fornecedores: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Calcula nota de 0 a 100 de chance/atratividade (considerando sede do fornecedor se consultada)."""
    if not itens:
        return []

    p = pesos or PesosRanking()
    soma_pesos = p.proximidade + p.preco + p.saldo + p.vigencia
    if soma_pesos <= 0:
        p = PesosRanking()
        soma_pesos = 100.0

    contatos = contatos_fornecedores or {}
    precos_validos = [
        float(item["valor_unitario"])
        for item in itens
        if item.get("valor_unitario") is not None and float(item["valor_unitario"]) >= 0
    ]
    menor_preco = min(precos_validos) if precos_validos else None

    atualizados: list[dict[str, Any]] = []
    for item in itens:
        copia = dict(item)
        parcial = False

        # Recalcula proximidade do órgão gerenciador quando UF do carona é informada
        if uf_carona is not None:
            mun_ger = copia.get("municipio")
            prox_ger = calcular_proximidade(
                uf_carona,
                municipio_ibge_carona,
                copia.get("uf"),
                copia.get("codigo_municipio_ibge"),
                nome_municipio_carona=nome_municipio_carona,
                nome_municipio_gerenciador=mun_ger if mun_ger != "conferir" else None,
            )
            copia["proximidade_rotulo"] = prox_ger["rotulo"]
            copia["proximidade_nivel"] = prox_ger["nivel_proximidade"]
            copia["distancia_km"] = prox_ger["distancia_km"]
            copia["nota_proximidade"] = prox_ger["nota_proximidade"]

        # Combina com a sede do fornecedor (quando o CNPJ já foi consultado na Receita Federal)
        nota_prox = copia.get("nota_proximidade")
        cnpj_forn = normalizar_cnpj(copia.get("fornecedor_cnpj"))
        contato_forn = contatos.get(cnpj_forn) if len(cnpj_forn) == 14 else None
        if uf_carona and isinstance(contato_forn, dict) and contato_forn.get("uf"):
            prox_forn = calcular_proximidade(
                uf_carona,
                municipio_ibge_carona,
                contato_forn.get("uf"),
                None,
                nome_municipio_carona=nome_municipio_carona,
                nome_municipio_gerenciador=contato_forn.get("cidade"),
            )
            copia["proximidade_fornecedor_rotulo"] = prox_forn["rotulo"]
            nota_f = prox_forn["nota_proximidade"]
            if nota_f is not None and nota_prox is not None:
                nota_prox = round(0.6 * nota_f + 0.4 * nota_prox, 1)
                copia["proximidade_rotulo"] = f"{copia['proximidade_rotulo']} | Forn.: {prox_forn['rotulo']}"
                copia["nota_proximidade"] = nota_prox
            elif nota_f is not None:
                nota_prox = nota_f
                copia["proximidade_rotulo"] = f"Forn.: {prox_forn['rotulo']}"
                copia["nota_proximidade"] = nota_prox

        # 1. Proximidade (0..100)
        if nota_prox is None:
            nota_prox = 50.0
            parcial = True

        # 2. Preço (0..100, relativo ao menor preço do conjunto)
        preco_item = copia.get("valor_unitario")
        if preco_item is None or menor_preco is None:
            nota_preco = 50.0
            parcial = True
        elif menor_preco == 0:
            nota_preco = 100.0 if preco_item == 0 else 50.0
        else:
            nota_preco = min(100.0, 100.0 * (menor_preco / max(float(preco_item), 1e-9)))

        # 3. Saldo suficiente (0..100)
        max_univ = copia.get("max_universidade")
        if max_univ is None:
            nota_saldo = 50.0
            parcial = True
        elif saldo_desejado <= 0:
            nota_saldo = 100.0 if max_univ > 0 else 0.0
        elif max_univ >= saldo_desejado:
            folga = min(1.0, (max_univ - saldo_desejado) / max(saldo_desejado, 1.0))
            nota_saldo = 80.0 + 20.0 * folga
        else:
            nota_saldo = max(0.0, 70.0 * (max_univ / saldo_desejado))

        # 4. Vigência restante (0..100)
        dias = copia.get("dias_para_vencer")
        if dias is None:
            nota_vig = 50.0
            parcial = True
        elif dias >= 90:
            nota_vig = 100.0
        elif dias >= 15:
            nota_vig = 40.0 + 60.0 * ((dias - 15) / 75.0)
        else:
            nota_vig = max(5.0, 35.0 * (max(0, dias) / 15.0))

        score = (
            nota_prox * p.proximidade
            + nota_preco * p.preco
            + nota_saldo * p.saldo
            + nota_vig * p.vigencia
        ) / soma_pesos
        score = round(max(0.0, min(100.0, score)), 1)

        if score >= 75.0:
            faixa = "Alta"
        elif score >= 50.0:
            faixa = "Média"
        else:
            faixa = "Baixa"

        sufixo = " (parcial)" if parcial else ""
        copia["pontuacao_oportunidade"] = score
        copia["oportunidade_rotulo"] = f"{faixa} ({int(round(score))}/100){sufixo}"
        copia["oportunidade_parcial"] = parcial
        atualizados.append(copia)

    return atualizados


def ordenar_itens(itens: list[dict[str, Any]], criterio: str = "oportunidade_desc") -> list[dict[str, Any]]:
    """Ordena a lista de itens conforme o critério escolhido pelo usuário."""
    if criterio == "oportunidade_desc":
        return sorted(
            itens,
            key=lambda x: (
                x.get("pontuacao_oportunidade") is None,
                -(x.get("pontuacao_oportunidade") or 0.0),
                x.get("valor_unitario") if x.get("valor_unitario") is not None else float("inf"),
            ),
        )
    if criterio == "proximidade_asc":
        return sorted(
            itens,
            key=lambda x: (
                x.get("proximidade_nivel") if x.get("proximidade_nivel") is not None else 4,
                x.get("distancia_km") if x.get("distancia_km") is not None else float("inf"),
                x.get("valor_unitario") if x.get("valor_unitario") is not None else float("inf"),
            ),
        )
    if criterio == "saldo_desc":
        return sorted(
            itens,
            key=lambda x: (
                x.get("max_universidade") is None,
                -(x.get("max_universidade") or 0.0),
                x.get("valor_unitario") if x.get("valor_unitario") is not None else float("inf"),
            ),
        )
    if criterio == "vigencia_desc":
        return sorted(
            itens,
            key=lambda x: (
                x.get("dias_para_vencer") is None,
                -(x.get("dias_para_vencer") if x.get("dias_para_vencer") is not None else -1),
                x.get("valor_unitario") if x.get("valor_unitario") is not None else float("inf"),
            ),
        )
    if criterio == "vigencia_asc":
        return sorted(
            itens,
            key=lambda x: (
                x.get("dias_para_vencer") is None,
                x.get("dias_para_vencer") if x.get("dias_para_vencer") is not None else float("inf"),
                x.get("valor_unitario") if x.get("valor_unitario") is not None else float("inf"),
            ),
        )
    # Menor preço unitário primeiro
    return sorted(
        itens,
        key=lambda x: (
            x.get("valor_unitario") is None,
            x.get("valor_unitario") if x.get("valor_unitario") is not None else float("inf"),
        ),
    )

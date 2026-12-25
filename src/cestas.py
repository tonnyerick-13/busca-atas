"""Persistência local de cestas nomeadas de atas em SQLite (100% gratuito)."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from src.busca import chave_item_busca
from src.regras import parse_data_iso

CAMINHO_CESTAS_DB = Path(__file__).resolve().parent.parent / "data" / "cestas.db"
NOME_CESTA_PADRAO = "Cesta padrão"
STATUS_ACOMPANHAMENTO = ["A consultar", "Consultado", "Aceitou", "Recusou", "Empenhado"]
STATUS_DESFECHO = ("Aceitou", "Recusou", "Empenhado")
SITUACOES_CESTA = ("ativa", "concluida", "cancelada")
MOTIVOS_CANCELAMENTO_CESTA = [
    "Desistência da adesão pelo órgão",
    "Sem orçamento disponível",
    "Preço não vantajoso",
    "Demanda atendida por outra via",
    "Outro",
]
_CAMPOS_USUARIO_PRESERVADOS = (
    "quantidade_desejada",
    "status_acompanhamento",
    "observacoes_acompanhamento",
    "data_status_atualizado",
)


def diagnosticar_etapa_cesta(itens: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcula a etapa atual e a pendência principal da cesta a partir de seus itens."""
    total_itens = len(itens)
    sem_saldo = 0
    a_consultar = 0
    consultados = 0
    aceitos = 0
    recusados = 0
    empenhados = 0
    valor_estimado = 0.0

    for item in itens:
        if item.get("saldo_api") is None:
            sem_saldo += 1
        st_item = str(item.get("status_acompanhamento") or "A consultar").strip()
        if st_item not in STATUS_ACOMPANHAMENTO:
            st_item = "A consultar"
        if st_item == "A consultar":
            a_consultar += 1
        elif st_item == "Consultado":
            consultados += 1
        elif st_item == "Aceitou":
            aceitos += 1
        elif st_item == "Recusou":
            recusados += 1
        elif st_item == "Empenhado":
            empenhados += 1

        vu = item.get("valor_unitario")
        if vu is not None:
            try:
                qtd = max(1.0, float(item.get("quantidade_desejada") or 1.0))
                valor_estimado += float(vu) * qtd
            except (TypeError, ValueError):
                pass

    if total_itens == 0:
        etapa = "pesquisar"
        etapa_indice = 1
        etapa_rotulo = "Pesquisar"
        pendencia = "Vazia"
        concluida = False
    elif sem_saldo > 0:
        etapa = "cesta"
        etapa_indice = 2
        etapa_rotulo = "Cesta"
        pendencia = f"{sem_saldo} sem saldo"
        concluida = False
    elif a_consultar > 0:
        etapa = "contatar"
        etapa_indice = 3
        etapa_rotulo = "Contatar"
        pendencia = f"{a_consultar} a consultar"
        concluida = False
    elif consultados == 0:
        etapa = "acompanhar"
        etapa_indice = 4
        etapa_rotulo = "Concluída"
        pendencia = "Pronta para arquivar"
        concluida = True
    else:
        etapa = "acompanhar"
        etapa_indice = 4
        etapa_rotulo = "Acompanhar"
        pendencia = f"{consultados} aguardando"
        concluida = False

    return {
        "total_itens": total_itens,
        "sem_saldo": sem_saldo,
        "a_consultar": a_consultar,
        "consultados": consultados,
        "aceitos": aceitos,
        "recusados": recusados,
        "empenhados": empenhados,
        "valor_estimado": round(valor_estimado, 2),
        "etapa": etapa,
        "etapa_indice": etapa_indice,
        "etapa_rotulo": etapa_rotulo,
        "pendencia": pendencia,
        "concluida": concluida,
    }


def _serializar_item(item: dict[str, Any]) -> str:
    copia = dict(item)
    for campo_data in ("data_vigencia_inicial", "data_vigencia_final"):
        val = copia.get(campo_data)
        if isinstance(val, (date, datetime)):
            copia[campo_data] = val.strftime("%Y-%m-%d")
    return json.dumps(copia, ensure_ascii=False, default=str)


def _desserializar_item(item_json: str, *, data_referencia: date | None = None) -> dict[str, Any]:
    item = json.loads(item_json)
    hoje = data_referencia or date.today()

    dt_ini = parse_data_iso(item.get("data_vigencia_inicial"))
    dt_fim = parse_data_iso(item.get("data_vigencia_final"))
    item["data_vigencia_inicial"] = dt_ini
    item["data_vigencia_final"] = dt_fim

    # Recalcula prazos e alertas temporais em relação à data de abertura da cesta
    dias_para_vencer = (dt_fim - hoje).days if dt_fim is not None else None
    vigencia_futura = bool(dt_ini is not None and dt_ini > hoje)
    dias_para_iniciar = (dt_ini - hoje).days if vigencia_futura and dt_ini is not None else 0

    item["dias_para_vencer"] = dias_para_vencer
    item["vigencia_futura"] = vigencia_futura
    item["dias_para_iniciar"] = dias_para_iniciar

    if dias_para_vencer is not None and dias_para_vencer < 0:
        item["situacao_vigencia"] = "Vencida"
    elif vigencia_futura and dt_ini is not None:
        item["situacao_vigencia"] = f"A iniciar em {dias_para_iniciar} dia(s)"
    else:
        item["situacao_vigencia"] = "Vigente"

    alertas_base = [
        str(a)
        for a in (item.get("alertas") or [])
        if not str(a).startswith("Vigência ainda não iniciada")
        and str(a) not in ("Vence em menos de 15 dias", "Ata vencida")
    ]
    alertas_temporais: list[str] = []
    if dias_para_vencer is not None and dias_para_vencer < 0:
        alertas_temporais.append("Ata vencida")
    else:
        if vigencia_futura and dt_ini is not None:
            alertas_temporais.append(f"Vigência ainda não iniciada (inicia em {dt_ini.strftime('%d/%m/%Y')})")
        if dias_para_vencer is not None and 0 <= dias_para_vencer < 15:
            alertas_temporais.append("Vence em menos de 15 dias")
    item["alertas"] = alertas_temporais + alertas_base
    try:
        qtd = float(item.get("quantidade_desejada") or 1.0)
        item["quantidade_desejada"] = qtd if qtd >= 1.0 else 1.0
    except (TypeError, ValueError):
        item["quantidade_desejada"] = 1.0

    status_salvo = str(item.get("status_acompanhamento") or "").strip()
    item["status_acompanhamento"] = (
        status_salvo if status_salvo in STATUS_ACOMPANHAMENTO else "A consultar"
    )
    item["observacoes_acompanhamento"] = str(item.get("observacoes_acompanhamento") or "")
    item["data_status_atualizado"] = str(item.get("data_status_atualizado") or "")
    return item


class RepositorioCestas:
    """Gerencia cestas nomeadas salvas em SQLite local."""

    def __init__(self, db_path: Path | str = CAMINHO_CESTAS_DB) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _inicializar(self) -> None:
        with self._conectar() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cestas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL UNIQUE,
                    criada_em TEXT NOT NULL,
                    atualizada_em TEXT NOT NULL,
                    situacao TEXT NOT NULL DEFAULT 'ativa',
                    motivo_encerramento TEXT NOT NULL DEFAULT '',
                    observacao_encerramento TEXT NOT NULL DEFAULT '',
                    encerrada_em TEXT NOT NULL DEFAULT ''
                )
                """
            )
            colunas_existentes = {
                str(r[1]) for r in conn.execute("PRAGMA table_info(cestas)").fetchall()
            }
            migracoes = [
                ("situacao", "TEXT NOT NULL DEFAULT 'ativa'"),
                ("motivo_encerramento", "TEXT NOT NULL DEFAULT ''"),
                ("observacao_encerramento", "TEXT NOT NULL DEFAULT ''"),
                ("encerrada_em", "TEXT NOT NULL DEFAULT ''"),
            ]
            for nome_col, definicao in migracoes:
                if nome_col not in colunas_existentes:
                    conn.execute(f"ALTER TABLE cestas ADD COLUMN {nome_col} {definicao}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cesta_itens (
                    cesta_id INTEGER NOT NULL,
                    chave_item TEXT NOT NULL,
                    item_json TEXT NOT NULL,
                    adicionado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL,
                    PRIMARY KEY (cesta_id, chave_item),
                    FOREIGN KEY (cesta_id) REFERENCES cestas(id) ON DELETE CASCADE
                )
                """
            )
            conn.commit()

    def listar_cestas(self, *, apenas_ativas: bool = False) -> list[dict[str, Any]]:
        where_clause = "WHERE c.situacao = 'ativa'" if apenas_ativas else ""
        with self._conectar() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    c.id,
                    c.nome,
                    c.criada_em,
                    c.atualizada_em,
                    c.situacao,
                    c.motivo_encerramento,
                    c.observacao_encerramento,
                    c.encerrada_em,
                    COUNT(ci.chave_item) AS total_itens
                FROM cestas c
                LEFT JOIN cesta_itens ci ON ci.cesta_id = c.id
                {where_clause}
                GROUP BY c.id
                ORDER BY c.atualizada_em DESC, c.id DESC
                """
            ).fetchall()
        resultado: list[dict[str, Any]] = []
        for r in rows:
            situacao = str(r[4] or "ativa").strip()
            if situacao not in SITUACOES_CESTA:
                situacao = "ativa"
            resultado.append(
                {
                    "id": int(r[0]),
                    "nome": str(r[1]),
                    "criada_em": str(r[2]),
                    "atualizada_em": str(r[3]),
                    "situacao": situacao,
                    "arquivada": situacao != "ativa",
                    "motivo_encerramento": str(r[5] or ""),
                    "observacao_encerramento": str(r[6] or ""),
                    "encerrada_em": str(r[7] or ""),
                    "total_itens": int(r[8]),
                }
            )
        return resultado

    def listar_cestas_com_resumo(self) -> list[dict[str, Any]]:
        cestas = self.listar_cestas()
        itens_por_cesta: dict[int, list[dict[str, Any]]] = {int(c["id"]): [] for c in cestas}
        with self._conectar() as conn:
            rows = conn.execute("SELECT cesta_id, item_json FROM cesta_itens").fetchall()
        for cid, payload in rows:
            cid_int = int(cid)
            if cid_int not in itens_por_cesta:
                continue
            try:
                itens_por_cesta[cid_int].append(json.loads(payload))
            except ValueError:
                continue
        for c in cestas:
            c["resumo"] = diagnosticar_etapa_cesta(itens_por_cesta.get(int(c["id"]), []))
        return cestas

    def garantir_cesta_padrao(self) -> dict[str, Any]:
        cestas_ativas = self.listar_cestas(apenas_ativas=True)
        if cestas_ativas:
            return cestas_ativas[0]
        nomes_existentes = {c["nome"] for c in self.listar_cestas()}
        candidato = NOME_CESTA_PADRAO
        contador = 2
        while candidato in nomes_existentes:
            candidato = f"{NOME_CESTA_PADRAO} ({contador})"
            contador += 1
        return self.criar_cesta(candidato)

    def criar_cesta(self, nome: str) -> dict[str, Any]:
        nome_limpo = str(nome or "").strip()
        if not nome_limpo:
            raise ValueError("Informe um nome para a cesta.")
        agora = datetime.now().isoformat(timespec="seconds")
        try:
            with self._conectar() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO cestas (nome, criada_em, atualizada_em, situacao)
                    VALUES (?, ?, ?, 'ativa')
                    """,
                    (nome_limpo, agora, agora),
                )
                cesta_id = int(cur.lastrowid)
                conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Já existe uma cesta com o nome '{nome_limpo}'.") from exc
        return {
            "id": cesta_id,
            "nome": nome_limpo,
            "criada_em": agora,
            "atualizada_em": agora,
            "situacao": "ativa",
            "arquivada": False,
            "motivo_encerramento": "",
            "observacao_encerramento": "",
            "encerrada_em": "",
            "total_itens": 0,
        }

    def encerrar_cesta(
        self,
        cesta_id: int,
        *,
        situacao: str,
        motivo: str = "",
        observacao: str = "",
    ) -> None:
        sit_limpa = str(situacao or "").strip().lower()
        if sit_limpa not in ("concluida", "cancelada"):
            raise ValueError(f"Situação de encerramento inválida: {situacao!r}")
        motivo_limpo = str(motivo or "").strip()
        obs_limpa = str(observacao or "").strip()
        if sit_limpa == "cancelada" and not motivo_limpo:
            raise ValueError("Informe o motivo do cancelamento da cesta.")
        agora_iso = datetime.now().isoformat(timespec="seconds")
        agora_br = datetime.now().strftime("%d/%m/%Y %H:%M")
        with self._conectar() as conn:
            conn.execute(
                """
                UPDATE cestas
                SET situacao = ?,
                    motivo_encerramento = ?,
                    observacao_encerramento = ?,
                    encerrada_em = ?,
                    atualizada_em = ?
                WHERE id = ?
                """,
                (sit_limpa, motivo_limpo, obs_limpa, agora_br, agora_iso, int(cesta_id)),
            )
            conn.commit()

    def desarquivar_cesta(self, cesta_id: int) -> None:
        agora_iso = datetime.now().isoformat(timespec="seconds")
        with self._conectar() as conn:
            conn.execute(
                """
                UPDATE cestas
                SET situacao = 'ativa',
                    motivo_encerramento = '',
                    observacao_encerramento = '',
                    encerrada_em = '',
                    atualizada_em = ?
                WHERE id = ?
                """,
                (agora_iso, int(cesta_id)),
            )
            conn.commit()

    def renomear_cesta(self, cesta_id: int, novo_nome: str) -> None:
        nome_limpo = str(novo_nome or "").strip()
        if not nome_limpo:
            raise ValueError("Informe um novo nome válido para a cesta.")
        agora = datetime.now().isoformat(timespec="seconds")
        try:
            with self._conectar() as conn:
                conn.execute(
                    "UPDATE cestas SET nome = ?, atualizada_em = ? WHERE id = ?",
                    (nome_limpo, agora, int(cesta_id)),
                )
                conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Já existe uma cesta com o nome '{nome_limpo}'.") from exc

    def excluir_cesta(self, cesta_id: int) -> None:
        with self._conectar() as conn:
            conn.execute("DELETE FROM cestas WHERE id = ?", (int(cesta_id),))
            conn.commit()

    def listar_itens(
        self,
        cesta_id: int,
        *,
        data_referencia: date | None = None,
    ) -> list[dict[str, Any]]:
        with self._conectar() as conn:
            rows = conn.execute(
                """
                SELECT item_json
                FROM cesta_itens
                WHERE cesta_id = ?
                ORDER BY adicionado_em ASC, chave_item ASC
                """,
                (int(cesta_id),),
            ).fetchall()
        return [_desserializar_item(r[0], data_referencia=data_referencia) for r in rows]

    def adicionar_itens(self, cesta_id: int, itens: list[dict[str, Any]]) -> tuple[int, int]:
        """Adiciona ou atualiza itens na cesta. Retorna (novos, atualizados)."""
        if not itens:
            return 0, 0
        agora = datetime.now().isoformat(timespec="seconds")
        novos = 0
        atualizados = 0
        with self._conectar() as conn:
            existentes = {
                r[0]: r[1]
                for r in conn.execute(
                    "SELECT chave_item, item_json FROM cesta_itens WHERE cesta_id = ?",
                    (int(cesta_id),),
                ).fetchall()
            }
            for item in itens:
                chave = chave_item_busca(item)
                copia = dict(item)
                if chave in existentes:
                    try:
                        antigo = json.loads(existentes[chave])
                        for campo in _CAMPOS_USUARIO_PRESERVADOS:
                            if not copia.get(campo) and antigo.get(campo):
                                copia[campo] = antigo[campo]
                    except ValueError:
                        pass
                    payload = _serializar_item(copia)
                    conn.execute(
                        """
                        UPDATE cesta_itens
                        SET item_json = ?, atualizado_em = ?
                        WHERE cesta_id = ? AND chave_item = ?
                        """,
                        (payload, agora, int(cesta_id), chave),
                    )
                    atualizados += 1
                else:
                    payload = _serializar_item(copia)
                    conn.execute(
                        """
                        INSERT INTO cesta_itens (cesta_id, chave_item, item_json, adicionado_em, atualizado_em)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (int(cesta_id), chave, payload, agora, agora),
                    )
                    existentes[chave] = payload
                    novos += 1
            conn.execute(
                "UPDATE cestas SET atualizada_em = ? WHERE id = ?",
                (agora, int(cesta_id)),
            )
            conn.commit()
        return novos, atualizados

    def atualizar_itens(self, cesta_id: int, itens: list[dict[str, Any]]) -> int:
        """Atualiza o conteúdo salvo dos itens já presentes na cesta."""
        if not itens:
            return 0
        agora = datetime.now().isoformat(timespec="seconds")
        count = 0
        with self._conectar() as conn:
            existentes = {
                r[0]: r[1]
                for r in conn.execute(
                    "SELECT chave_item, item_json FROM cesta_itens WHERE cesta_id = ?",
                    (int(cesta_id),),
                ).fetchall()
            }
            for item in itens:
                chave = chave_item_busca(item)
                if chave not in existentes:
                    continue
                copia = dict(item)
                try:
                    antigo = json.loads(existentes[chave])
                    for campo in _CAMPOS_USUARIO_PRESERVADOS:
                        if not copia.get(campo) and antigo.get(campo):
                            copia[campo] = antigo[campo]
                except ValueError:
                    pass
                payload = _serializar_item(copia)
                cur = conn.execute(
                    """
                    UPDATE cesta_itens
                    SET item_json = ?, atualizado_em = ?
                    WHERE cesta_id = ? AND chave_item = ?
                    """,
                    (payload, agora, int(cesta_id), chave),
                )
                count += int(cur.rowcount or 0)
            if count > 0:
                conn.execute(
                    "UPDATE cestas SET atualizada_em = ? WHERE id = ?",
                    (agora, int(cesta_id)),
                )
            conn.commit()
        return count

    def atualizar_quantidades(self, cesta_id: int, quantidades_por_chave: dict[str, float]) -> int:
        """Atualiza apenas quantidade_desejada (>= 1) dos itens já salvos na cesta."""
        if not quantidades_por_chave:
            return 0
        agora = datetime.now().isoformat(timespec="seconds")
        alterados = 0
        with self._conectar() as conn:
            rows = conn.execute(
                "SELECT chave_item, item_json FROM cesta_itens WHERE cesta_id = ?",
                (int(cesta_id),),
            ).fetchall()
            for chave, payload_atual in rows:
                if chave not in quantidades_por_chave:
                    continue
                try:
                    nova_qtd = max(1.0, float(quantidades_por_chave[chave]))
                except (TypeError, ValueError):
                    continue
                dados = json.loads(payload_atual)
                if float(dados.get("quantidade_desejada") or 1.0) == nova_qtd:
                    continue
                dados["quantidade_desejada"] = nova_qtd
                conn.execute(
                    "UPDATE cesta_itens SET item_json = ?, atualizado_em = ? WHERE cesta_id = ? AND chave_item = ?",
                    (_serializar_item(dados), agora, int(cesta_id), chave),
                )
                alterados += 1
            if alterados > 0:
                conn.execute(
                    "UPDATE cestas SET atualizada_em = ? WHERE id = ?",
                    (agora, int(cesta_id)),
                )
            conn.commit()
        return alterados

    def atualizar_acompanhamento(
        self,
        cesta_id: int,
        atualizacoes_por_chave: dict[str, dict[str, Any]],
    ) -> int:
        """Atualiza status, observações e quantidade (opcional) dos itens da cesta."""
        if not atualizacoes_por_chave:
            return 0
        agora_iso = datetime.now().isoformat(timespec="seconds")
        agora_br = datetime.now().strftime("%d/%m/%Y %H:%M")
        alterados = 0
        with self._conectar() as conn:
            rows = conn.execute(
                "SELECT chave_item, item_json FROM cesta_itens WHERE cesta_id = ?",
                (int(cesta_id),),
            ).fetchall()
            for chave, payload_atual in rows:
                upd = atualizacoes_por_chave.get(chave)
                if not isinstance(upd, dict):
                    continue
                dados = json.loads(payload_atual)
                mudou_acompanhamento = False
                mudou_alguma_coisa = False

                if "status_acompanhamento" in upd:
                    novo_status = str(upd["status_acompanhamento"] or "").strip()
                    if novo_status not in STATUS_ACOMPANHAMENTO:
                        raise ValueError(f"Status inválido: {novo_status!r}")
                    atual_status = str(dados.get("status_acompanhamento") or "A consultar")
                    if novo_status != atual_status:
                        dados["status_acompanhamento"] = novo_status
                        mudou_acompanhamento = True
                        mudou_alguma_coisa = True

                if "observacoes_acompanhamento" in upd:
                    nova_obs = str(upd["observacoes_acompanhamento"] or "")
                    atual_obs = str(dados.get("observacoes_acompanhamento") or "")
                    if nova_obs != atual_obs:
                        dados["observacoes_acompanhamento"] = nova_obs
                        mudou_acompanhamento = True
                        mudou_alguma_coisa = True

                if "quantidade_desejada" in upd:
                    try:
                        nova_qtd = max(1.0, float(upd["quantidade_desejada"]))
                        if float(dados.get("quantidade_desejada") or 1.0) != nova_qtd:
                            dados["quantidade_desejada"] = nova_qtd
                            mudou_alguma_coisa = True
                    except (TypeError, ValueError):
                        pass

                if mudou_acompanhamento:
                    dados["data_status_atualizado"] = agora_br

                if mudou_alguma_coisa:
                    conn.execute(
                        "UPDATE cesta_itens SET item_json = ?, atualizado_em = ? WHERE cesta_id = ? AND chave_item = ?",
                        (_serializar_item(dados), agora_iso, int(cesta_id), chave),
                    )
                    alterados += 1
            if alterados > 0:
                conn.execute(
                    "UPDATE cestas SET atualizada_em = ? WHERE id = ?",
                    (agora_iso, int(cesta_id)),
                )
            conn.commit()
        return alterados

    def marcar_status_em_lote(self, cesta_id: int, chaves: list[str], novo_status: str) -> int:
        """Atualiza o status de acompanhamento de vários itens de uma vez."""
        if novo_status not in STATUS_ACOMPANHAMENTO:
            raise ValueError(f"Status inválido: {novo_status!r}")
        return self.atualizar_acompanhamento(
            cesta_id,
            {chave: {"status_acompanhamento": novo_status} for chave in chaves},
        )

    def resumo_historico_fornecedores(self) -> list[dict[str, Any]]:
        """Agrega o histórico de respostas por fornecedor em todas as cestas salvas."""
        agregado: dict[str, dict[str, Any]] = {}
        with self._conectar() as conn:
            rows = conn.execute("SELECT item_json FROM cesta_itens").fetchall()
        for (payload,) in rows:
            try:
                item = json.loads(payload)
            except ValueError:
                continue
            status = str(item.get("status_acompanhamento") or "A consultar")
            if status == "A consultar":
                continue
            cnpj = str(item.get("fornecedor_cnpj") or "").strip()
            nome = str(item.get("fornecedor_nome") or "conferir").strip()
            chave = cnpj if (cnpj and cnpj != "conferir") else f"nome:{nome}"
            if chave not in agregado:
                agregado[chave] = {
                    "cnpj": cnpj or "conferir",
                    "fornecedor_nome": nome,
                    "consultado": 0,
                    "aceitou": 0,
                    "recusou": 0,
                    "empenhado": 0,
                }
            if status == "Consultado":
                agregado[chave]["consultado"] += 1
            elif status == "Aceitou":
                agregado[chave]["aceitou"] += 1
            elif status == "Recusou":
                agregado[chave]["recusou"] += 1
            elif status == "Empenhado":
                agregado[chave]["empenhado"] += 1

        lista = list(agregado.values())
        lista.sort(key=lambda x: (-(x["empenhado"] + x["aceitou"]), x["recusou"], x["fornecedor_nome"]))
        return lista

    def remover_itens(self, cesta_id: int, chaves: list[str]) -> int:
        if not chaves:
            return 0
        agora = datetime.now().isoformat(timespec="seconds")
        removidos = 0
        with self._conectar() as conn:
            for chave in chaves:
                cur = conn.execute(
                    "DELETE FROM cesta_itens WHERE cesta_id = ? AND chave_item = ?",
                    (int(cesta_id), chave),
                )
                removidos += int(cur.rowcount or 0)
            if removidos > 0:
                conn.execute(
                    "UPDATE cestas SET atualizada_em = ? WHERE id = ?",
                    (agora, int(cesta_id)),
                )
            conn.commit()
        return removidos

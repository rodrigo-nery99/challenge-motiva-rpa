"""Registro das baixas de atendimento (tabela ``atendimentos`` no mesmo SQLite da Sprint 1)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import fields
from pathlib import Path

from .modelos import agora
from .modelos_campo import STATUS_EM_ABERTO, Atendimento

COLUNAS_JSON = {"arquivos", "leitura", "relatorio", "verificacoes", "avisos_ia", "custo_detalhe", "aprovacoes"}
COLUNAS_BOOL = {"relatorio_editado", "sla_cumprido"}
_TIPOS = {"id": "INTEGER PRIMARY KEY AUTOINCREMENT", "custo_estimado": "REAL", "segundos_processamento": "REAL",
          "relatorio_editado": "INTEGER", "sla_cumprido": "INTEGER"}


class RepositorioAtendimentos:
    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self._conexao() as con:
            colunas = [f.name for f in fields(Atendimento)]
            definicoes = ", ".join(c + " " + _TIPOS.get(c, "TEXT") for c in colunas)
            con.execute(f"CREATE TABLE IF NOT EXISTS atendimentos ({definicoes})")
            existentes = {r["name"] for r in con.execute("PRAGMA table_info(atendimentos)")}
            for c in colunas:
                if c not in existentes:
                    con.execute(f"ALTER TABLE atendimentos ADD COLUMN {c} " + _TIPOS.get(c, "TEXT"))
            con.execute("CREATE INDEX IF NOT EXISTS ix_atend_protocolo ON atendimentos(protocolo)")
            con.execute("CREATE INDEX IF NOT EXISTS ix_atend_status ON atendimentos(status)")

    @contextmanager
    def _conexao(self):
        con = sqlite3.connect(self.caminho)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()

    @staticmethod
    def _para_linha(a: Atendimento) -> dict:
        d = a.como_dict()
        for c in COLUNAS_JSON:
            d[c] = json.dumps(d[c], ensure_ascii=False)
        for c in COLUNAS_BOOL:
            if d[c] is not None:
                d[c] = int(bool(d[c]))
        return d

    @staticmethod
    def _de_linha(row: sqlite3.Row) -> Atendimento:
        d = dict(row)
        for c in COLUNAS_JSON:
            d[c] = json.loads(d[c]) if d.get(c) else ({} if c in ("leitura", "relatorio") else [])
        for c in COLUNAS_BOOL:
            if d.get(c) is not None:
                d[c] = bool(d[c])
        return Atendimento(**d)

    def inserir(self, a: Atendimento) -> Atendimento:
        a.criado_em = a.atualizado_em = agora().isoformat()
        linha = self._para_linha(a)
        linha.pop("id")
        colunas = ", ".join(linha)
        marcadores = ", ".join(":" + c for c in linha)
        with self._conexao() as con:
            cur = con.execute(f"INSERT INTO atendimentos ({colunas}) VALUES ({marcadores})", linha)
            a.id = cur.lastrowid
        return a

    def atualizar(self, a: Atendimento) -> Atendimento:
        a.atualizado_em = agora().isoformat()
        linha = self._para_linha(a)
        sets = ", ".join(f"{c} = :{c}" for c in linha if c != "id")
        with self._conexao() as con:
            con.execute(f"UPDATE atendimentos SET {sets} WHERE id = :id", linha)
        return a

    def obter(self, atendimento_id: int) -> Atendimento | None:
        with self._conexao() as con:
            row = con.execute("SELECT * FROM atendimentos WHERE id = ?", (atendimento_id,)).fetchone()
        return self._de_linha(row) if row else None

    def por_protocolo(self, protocolo: str) -> list[Atendimento]:
        with self._conexao() as con:
            rows = con.execute("SELECT * FROM atendimentos WHERE upper(protocolo) = upper(?) ORDER BY id DESC",
                               (protocolo,)).fetchall()
        return [self._de_linha(r) for r in rows]

    def em_aberto_do_protocolo(self, protocolo: str) -> Atendimento | None:
        return next((a for a in self.por_protocolo(protocolo) if a.status in STATUS_EM_ABERTO), None)

    def listar(self, status: list[str] | tuple[str, ...] | str | None = None, limite: int = 200) -> list[Atendimento]:
        sql, params = "SELECT * FROM atendimentos", []
        if status:
            lista = [status] if isinstance(status, str) else list(status)
            sql += f" WHERE status IN ({', '.join('?' * len(lista))})"
            params += lista
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limite)
        with self._conexao() as con:
            return [self._de_linha(r) for r in con.execute(sql, params).fetchall()]
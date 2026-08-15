"""Conexão com o Postgres e runner de migrações."""

from __future__ import annotations

import hashlib
from pathlib import Path

import psycopg

from . import config

MIGRACOES_DIR = config.RAIZ / "migrations"


def conectar() -> psycopg.Connection:
    return psycopg.connect(config.DSN)


def migrar() -> list[str]:
    """Aplica migrações pendentes em ordem lexicográfica. Idempotente."""
    aplicadas: list[str] = []
    with conectar() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migracoes (
                  nome        text PRIMARY KEY,
                  hash        char(64) NOT NULL,
                  aplicada_em timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            cur.execute("SELECT nome, hash FROM schema_migracoes")
            ja = dict(cur.fetchall())

            for caminho in sorted(MIGRACOES_DIR.glob("*.sql")):
                sql = caminho.read_text(encoding="utf-8")
                h = hashlib.sha256(sql.encode("utf-8")).hexdigest()
                if caminho.name in ja:
                    if ja[caminho.name] != h:
                        raise RuntimeError(
                            f"Migração {caminho.name} foi alterada depois de aplicada. "
                            "Crie uma migração nova em vez de editar a existente."
                        )
                    continue
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migracoes (nome, hash) VALUES (%s, %s)",
                    (caminho.name, h),
                )
                aplicadas.append(caminho.name)
        conn.commit()
    return aplicadas


def sha256_arquivo(caminho: Path, blocos: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        while bloco := f.read(blocos):
            h.update(bloco)
    return h.hexdigest()

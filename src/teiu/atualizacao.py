"""Política de atualização diária (D-023) e trava de execução (D-024).

O ETag do TCU **não** é sinal de mudança de conteúdo: os cinco arquivos do
recorte são republicados em bloco, dentro da mesma janela de 28 segundos, com
ETag e `last-modified` novos e o conteúdo idêntico — verificado por `Range` no
último MB. Ver docs/plano-fase-1.md §2.1.

Daí a política:

  - ETag igual ao da última carga  -> conteúdo garantidamente igual, não baixa
  - ano corrente e anterior        -> baixa sempre, é onde a publicação acontece
  - ano antigo com tamanho diferente -> baixa
  - a cada 7 dias                  -> baixa tudo e faz o diff completo

O risco residual — edição em ano antigo que preserve o tamanho exato do arquivo —
é fechado pela varredura semanal, e está assumido no plano.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import httpx

from . import config

# Chave da trava consultiva. Constante fixa: o pior que pode acontecer é colidir
# com outra aplicação usando o mesmo número no mesmo banco, que é nosso.
TRAVA = 8_172_026

DIAS_VARREDURA_COMPLETA = 7


@contextmanager
def trava_exclusiva(conn):
    """Impede duas execuções simultâneas. Morre junto com a conexão."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (TRAVA,))
        (obtida,) = cur.fetchone()
    if not obtida:
        raise RuntimeError(
            "outra execução do Teiú já está em andamento neste banco "
            "(trava consultiva ocupada) — nada foi tocado"
        )
    try:
        yield
    finally:
        # Se o corpo falhou dentro de uma transação, ela está abortada e
        # qualquer comando aqui — inclusive o unlock — levanta
        # `InFailedSqlTransaction`, que **substitui** o erro de verdade no
        # traceback. Aconteceu na etapa 6 da Fase 2: o `CREATE INDEX` estourou o
        # `/dev/shm` do contêiner e o que apareceu por cima foi "transaction is
        # aborted". A trava morre junto com a conexão de qualquer forma, então
        # falhar em soltá-la nunca vale mais que ver a causa.
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (TRAVA,))
        except Exception:
            conn.rollback()


TENTATIVAS = 3


def cabecalhos(url: str, tentativas: int = TENTATIVAS) -> dict:
    """HEAD no arquivo. Cinco requisições por execução, custo desprezível.

    Com repetição: numa execução de cron, falha transitória de rede é rotina, e
    uma resolução de nome que falha não é motivo para não olhar o arquivo.
    """
    for tentativa in range(1, tentativas + 1):
        try:
            with httpx.Client(
                timeout=30, follow_redirects=True,
                headers={"User-Agent": config.USER_AGENT},
            ) as cliente:
                resposta = cliente.head(url)
                resposta.raise_for_status()
                return {
                    "tamanho": int(resposta.headers.get("content-length", 0)) or None,
                    "etag": resposta.headers.get("etag"),
                    "last_modified": resposta.headers.get("last-modified"),
                }
        except httpx.HTTPError as exc:
            if tentativa == tentativas:
                raise
            espera = 2 ** tentativa
            print(f"  {type(exc).__name__} — nova tentativa em {espera}s "
                  f"({tentativa}/{tentativas - 1})", flush=True)
            time.sleep(espera)
    raise AssertionError("inalcançável")


def decidir(
    arquivo,
    registro: dict | None,
    cabecalho: dict,
    hoje: date,
    completo: bool = False,
) -> tuple[bool, bool, str]:
    """Devolve (baixar, forcar_download, motivo).

    `forcar_download` distingue "nunca carregamos isto, o cache em disco serve"
    de "precisamos dos bytes de agora".
    """
    if registro is None or registro.get("status") != "concluido":
        return True, False, "ainda não carregado"

    etag_anterior = registro.get("etag")
    if etag_anterior and cabecalho.get("etag") == etag_anterior:
        return False, False, "etag inalterado desde a última carga"

    if completo:
        return True, True, "varredura completa"

    if arquivo.ano is not None and arquivo.ano >= hoje.year - 1:
        return True, True, "ano corrente ou anterior"

    if cabecalho.get("tamanho") and cabecalho["tamanho"] != registro.get("tamanho_bytes"):
        return True, True, (
            f"tamanho mudou: {registro.get('tamanho_bytes'):,} -> {cabecalho['tamanho']:,}"
        )

    return False, False, "tamanho inalterado"


def varredura_completa_devida(conn, urls: list[str], dias: int = DIAS_VARREDURA_COMPLETA) -> bool:
    """Verdadeiro quando algum arquivo do recorte não é baixado há `dias`."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM unnest(%s::text[]) u(url)"
            " WHERE NOT EXISTS (SELECT 1 FROM ingestao_arquivos i"
            "                    WHERE i.arquivo_url = u.url"
            "                      AND i.baixado_em >= %s)",
            (urls, datetime.now() - timedelta(days=dias)),
        )
        (atrasados,) = cur.fetchone()
    return atrasados > 0


def registrar_download(conn, url: str, cabecalho: dict, tamanho_local: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestao_arquivos
               SET etag = %s, last_modified = %s, baixado_em = now(),
                   tamanho_bytes = %s, visto_em = now()
             WHERE arquivo_url = %s
            """,
            (cabecalho.get("etag"), cabecalho.get("last_modified"), tamanho_local, url),
        )
    conn.commit()

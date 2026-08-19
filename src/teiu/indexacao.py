"""Chunking como transformação banco→banco (D-018 / plano-fase-1.md P-1).

Lê `acordao_secoes`, escreve `acordao_chunks`. Não faz parte do parsing: rechunkar
o recorte inteiro custa uma varredura de tabela, não 1,97 GB de download.

Como a chave única inclui `versao_pipeline`, duas estratégias de chunking podem
conviver e ser comparadas contra o mesmo conjunto de avaliação — simetricamente ao
que D-004 faz com modelos de embedding.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from . import chunking, prefixo

LOTE = 5000          # chunks acumulados antes de um COPY
LOTE_SECOES = 100    # seções lidas por vez

COLUNAS_COPY = (
    "id, acordao_id, secao_id, secao, versao_pipeline, sequencia,"
    " texto, char_inicio, char_fim, prefixo_contextual"
)

# A lista de trabalho é fechada **antes** da primeira escrita, de propósito.
# Deixar a anti-junção viva enquanto se insere na mesma tabela custou caro: com
# `acordao_chunks` recém-truncada, o planner estimava zero linhas, escolhia
# nested loop com sondagem por índice, e cada sondagem ficava mais lenta à
# medida que a tabela crescia por baixo — 181 chunks/s contra 1.861 quando a
# tabela já tinha estatística. Materializar os IDs primeiro tira o planner da
# jogada: o custo da leitura deixa de depender do quanto já foi escrito.
SELECT_PENDENTES = """
SELECT s.id
  FROM acordao_secoes s
  JOIN acordaos a ON a.id = s.acordao_id
 WHERE NOT EXISTS (SELECT 1
                     FROM acordao_chunks c
                    WHERE c.secao_id = s.id
                      AND c.versao_pipeline = %(versao)s)
"""

SELECT_SECOES = """
SELECT s.id, s.acordao_id, s.secao, s.texto,
       a.tribunal, a.num_acordao, a.ano_acordao, a.colegiado, a.relator,
       a.data_sessao, a.processo, a.tipo_processo, a.assunto
  FROM acordao_secoes s
  JOIN acordaos a ON a.id = s.acordao_id
 WHERE s.id = ANY(%(ids)s)
"""


@dataclass
class Resultado:
    secoes: int = 0
    chunks: int = 0
    pendentes: int = 0
    versao: str = ""
    tamanhos: list[int] = field(default_factory=list)


def _parametros(ano: int | None) -> tuple[str, dict]:
    if ano is None:
        return "", {}
    return " AND a.ano_acordao = %(ano)s", {"ano": ano}


def apagar_versao(conn, versao: str, ano: int | None = None) -> int:
    """Remove os chunks de uma versão. Usado por `--refazer` e para descartar
    a estratégia perdedora depois de uma comparação."""
    _, extra = _parametros(ano)
    sql = "DELETE FROM acordao_chunks c WHERE c.versao_pipeline = %(versao)s"
    if ano is not None:
        sql += (" AND EXISTS (SELECT 1 FROM acordaos a"
                " WHERE a.id = c.acordao_id AND a.ano_acordao = %(ano)s)")
    with conn.cursor() as cur:
        cur.execute(sql, {"versao": versao, **extra})
        removidos = cur.rowcount
    conn.commit()
    return removidos


def secoes_pendentes(conn, versao: str, ano: int | None = None) -> list:
    """IDs das seções que ainda não têm chunk nesta versão.

    Roda uma vez, antes de qualquer escrita. Ver a nota em `SELECT_PENDENTES`.
    """
    filtro, extra = _parametros(ano)
    with conn.cursor() as cur:
        cur.execute(SELECT_PENDENTES + filtro, {"versao": versao, **extra})
        return [linha[0] for linha in cur.fetchall()]


def chunkar_pendentes(
    conn,
    versao: str,
    ano: int | None = None,
    alvo: int = chunking.ALVO,
    minimo: int = chunking.MINIMO,
    maximo: int = chunking.MAXIMO,
    sobrepor: int = chunking.SOBREPOR,
    silencioso: bool = False,
) -> Resultado:
    """Chunka toda seção que ainda não tem chunk nesta versão."""
    resultado = Resultado(versao=versao)
    pendentes = secoes_pendentes(conn, versao, ano)
    resultado.pendentes = len(pendentes)
    if not pendentes:
        return resultado
    if not silencioso:
        print(f"    {len(pendentes):,} seções pendentes", flush=True)

    lote: list[tuple] = []

    def descarregar() -> None:
        if not lote:
            return
        with conn.cursor() as cur:
            with cur.copy(f"COPY acordao_chunks ({COLUNAS_COPY}) FROM STDIN") as copia:
                for linha in lote:
                    copia.write_row(linha)
        conn.commit()
        lote.clear()

    for inicio_lote in range(0, len(pendentes), LOTE_SECOES):
        ids = pendentes[inicio_lote:inicio_lote + LOTE_SECOES]
        with conn.cursor() as cur:
            cur.execute(SELECT_SECOES, {"ids": ids})
            linhas = cur.fetchall()

        for linha in linhas:
            (secao_id, acordao_id, secao, texto, tribunal, num, ano_ac, colegiado,
             relator, data_sessao, processo, tipo_processo, assunto) = linha

            contexto = prefixo.montar(
                secao=secao, tribunal=tribunal, num_acordao=num, ano_acordao=ano_ac,
                colegiado=colegiado, relator=relator, data_sessao=data_sessao,
                processo=processo, tipo_processo=tipo_processo, assunto=assunto,
            )

            resultado.secoes += 1
            for sequencia, (ini, fim) in enumerate(
                chunking.chunkar(texto, alvo=alvo, minimo=minimo,
                                 maximo=maximo, sobrepor=sobrepor)
            ):
                # A fatia, nunca uma remontagem: é o que faz a invariante de
                # JUR07 valer por construção (D-020).
                lote.append((uuid.uuid4(), acordao_id, secao_id, secao, versao,
                             sequencia, texto[ini:fim], ini, fim, contexto))
                resultado.chunks += 1
                resultado.tamanhos.append(fim - ini)

            if len(lote) >= LOTE:
                descarregar()
                if not silencioso:
                    print(f"    {resultado.chunks:,} chunks de "
                          f"{resultado.secoes:,}/{len(pendentes):,} seções...",
                          flush=True)

    descarregar()
    with conn.cursor() as cur:
        cur.execute("ANALYZE acordao_chunks")
    conn.commit()
    return resultado


def estatisticas(conn, versao: str | None = None) -> list[tuple]:
    """Contagem e distribuição de tamanho por versão de chunking."""
    sql = """
        SELECT versao_pipeline,
               count(*)                                              AS chunks,
               count(DISTINCT acordao_id)                            AS acordaos,
               min(char_fim - char_inicio)                           AS minimo,
               round(avg(char_fim - char_inicio))                    AS media,
               percentile_disc(0.5) WITHIN GROUP (ORDER BY char_fim - char_inicio) AS mediana,
               max(char_fim - char_inicio)                           AS maximo,
               pg_size_pretty(sum(char_fim - char_inicio)::bigint)   AS total
          FROM acordao_chunks
    """
    parametros: dict = {}
    if versao:
        sql += " WHERE versao_pipeline = %(versao)s"
        parametros["versao"] = versao
    sql += " GROUP BY versao_pipeline ORDER BY versao_pipeline"
    with conn.cursor() as cur:
        cur.execute(sql, parametros)
        return cur.fetchall()


# ------------------------------------------------- simulação de alvo (etapa 8)

# A amostra é de **seções**, e os chunks dela entram todos. Amostrar chunk a
# chunk daria a distribuição de uma versão que ainda não existe — o que se quer
# medir é justamente o que outro alvo produziria. Pooling os chunks de uma
# amostra uniforme de seções reproduz a distribuição de chunks do corpus sem
# viés: cada seção contribui com a fatia que ela de fato tem lá.
SELECT_AMOSTRA_SECOES = """
SELECT s.secao, s.texto,
       a.tribunal, a.num_acordao, a.ano_acordao, a.colegiado, a.relator,
       a.data_sessao, a.processo, a.tipo_processo, a.assunto
  FROM acordao_secoes s
  JOIN acordaos a ON a.id = s.acordao_id
 WHERE NOT (s.secao = ANY(%(fora)s))
 ORDER BY md5(s.id::text)
 LIMIT %(quantas)s
"""


@dataclass(frozen=True)
class SecaoAmostrada:
    secao: str
    texto: str
    prefixo: str


def amostra_de_secoes(
    conn, quantas: int = 1500, secoes_fora: tuple[str, ...] = ("QUORUM",)
) -> list[SecaoAmostrada]:
    """Seções reais do corpus, as mesmas em toda execução.

    `md5(id::text)` pelo mesmo motivo da amostra de chunks de `embedding`:
    sorteio estável, independente da ordem física da tabela, para que duas
    simulações sejam comparáveis entre si.
    """
    with conn.cursor() as cur:
        cur.execute(SELECT_AMOSTRA_SECOES,
                    {"fora": list(secoes_fora), "quantas": quantas})
        saida = []
        for (secao, texto, tribunal, num, ano, colegiado, relator, data_sessao,
             processo, tipo_processo, assunto) in cur.fetchall():
            saida.append(SecaoAmostrada(secao, texto, prefixo.montar(
                secao=secao, tribunal=tribunal, num_acordao=num, ano_acordao=ano,
                colegiado=colegiado, relator=relator, data_sessao=data_sessao,
                processo=processo, tipo_processo=tipo_processo, assunto=assunto,
            )))
        return saida


def simular(
    secoes: list[SecaoAmostrada],
    alvo: int,
    minimo: int = chunking.MINIMO,
    maximo: int = chunking.MAXIMO,
    sobrepor: int = chunking.SOBREPOR,
    com_prefixo: bool = True,
) -> list[str]:
    """Os textos que `chunkar` produziria naquele alvo, prontos para o modelo.

    Prontos para o modelo, e não os textos crus: o que estoura o limite de
    tokens é o que de fato vai para o E5, prefixo contextual incluído — e o
    prefixo custa entre 40 e 60 tokens em todo chunk. Medir sem ele subestimaria
    a truncagem em exatamente a parte que não depende do alvo.
    """
    from .embedding import texto_do_chunk

    saida: list[str] = []
    for secao in secoes:
        for ini, fim in chunking.chunkar(
            secao.texto, alvo=alvo, minimo=minimo, maximo=maximo,
            sobrepor=sobrepor
        ):
            saida.append(
                texto_do_chunk(secao.prefixo, secao.texto[ini:fim], com_prefixo)
            )
    return saida

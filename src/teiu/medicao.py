"""Relatório de medição do corpus.

Existe para substituir por números reais as estimativas registradas em
docs/referencias-externas.md — em particular a contagem de acórdãos, que foi
retirada por falta de base amostral, e a contagem de chunks, que dimensiona a
Fase 2.
"""

from __future__ import annotations

import statistics
from datetime import datetime

from . import indexacao

CONSULTAS_DISTRIBUICAO = """
SELECT count(*)                          AS acordaos,
       count(DISTINCT processo)          AS processos,
       min(data_sessao)                  AS primeira_sessao,
       max(data_sessao)                  AS ultima_sessao,
       count(*) FILTER (WHERE url_processo IS NULL) AS sem_url,
       count(*) FILTER (WHERE data_sessao IS NULL)  AS sem_data
  FROM acordaos
"""


def _tabela(titulo: str, linhas: list[tuple], colunas: tuple[str, ...]) -> str:
    largura = [len(c) for c in colunas]
    for linha in linhas:
        for i, valor in enumerate(linha):
            largura[i] = max(largura[i], len(str(valor)))
    saida = [f"\n{titulo}", "-" * (sum(largura) + 3 * len(colunas))]
    saida.append("  ".join(c.ljust(largura[i]) for i, c in enumerate(colunas)))
    for linha in linhas:
        saida.append("  ".join(str(v).ljust(largura[i]) for i, v in enumerate(linha)))
    return "\n".join(saida)


def relatorio(conn, est=None, versao: str | None = None) -> str:
    partes: list[str] = [
        "=" * 78,
        f"MEDIÇÃO DO CORPUS    ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
        "=" * 78,
    ]

    with conn.cursor() as cur:
        cur.execute(CONSULTAS_DISTRIBUICAO)
        (acordaos, processos, primeira, ultima, sem_url, sem_data) = cur.fetchone()

        partes.append(f"""
CONTAGEM
  Acórdãos carregados ....... {acordaos:,}
  Processos distintos ....... {processos:,}
  Período ................... {primeira} a {ultima}
  Sem URL de processo ....... {sem_url:,}
  Sem data de sessão ........ {sem_data:,}""")

        cur.execute("""
            SELECT ano_acordao, count(*), pg_size_pretty(sum(length(a.sumario))::bigint)
              FROM acordaos a GROUP BY ano_acordao ORDER BY ano_acordao
        """)
        partes.append(_tabela("POR ANO", cur.fetchall(), ("ano", "acórdãos", "súmarios")))

        cur.execute("""
            SELECT colegiado, count(*) FROM acordaos
             GROUP BY colegiado ORDER BY count(*) DESC
        """)
        partes.append(_tabela("POR COLEGIADO", cur.fetchall(), ("colegiado", "acórdãos")))

        cur.execute("""
            SELECT tipo, count(*) FROM acordaos GROUP BY tipo ORDER BY count(*) DESC
        """)
        partes.append(_tabela("POR TIPO", cur.fetchall(), ("tipo", "acórdãos")))

        cur.execute("""
            SELECT secao,
                   count(*)                              AS ocorrencias,
                   min(n_chars)                          AS minimo,
                   round(avg(n_chars))                   AS media,
                   percentile_disc(0.5) WITHIN GROUP (ORDER BY n_chars) AS mediana,
                   max(n_chars)                          AS maximo,
                   pg_size_pretty(sum(n_chars)::bigint)  AS total
              FROM acordao_secoes GROUP BY secao ORDER BY sum(n_chars) DESC
        """)
        partes.append(_tabela(
            "POR SEÇÃO (caracteres de texto limpo)", cur.fetchall(),
            ("seção", "ocorr.", "mín", "média", "mediana", "máx", "total"),
        ))

        cur.execute("""
            SELECT round(avg(t))::bigint, percentile_disc(0.5) WITHIN GROUP (ORDER BY t),
                   min(t), max(t), sum(t)
              FROM (SELECT acordao_id, sum(n_chars) AS t
                      FROM acordao_secoes GROUP BY acordao_id) s
        """)
        media, mediana, minimo, maximo, total = cur.fetchone()
        razao = (media / mediana) if mediana else 0
        partes.append(f"""
TAMANHO POR ACÓRDÃO (texto limpo, em caracteres)
  Mínimo .................... {minimo:,}
  Mediana ................... {mediana:,}
  Média ..................... {media:,}
  Máximo .................... {maximo:,}
  Total ..................... {total:,} chars
  Média / mediana ........... {razao:.1f}x   {"<-- distribuicao enviesada" if razao > 2 else ""}""")

        linhas = indexacao.estatisticas(conn)
        if linhas:
            partes.append(_tabela(
                "CHUNKS (por versão de pipeline)", linhas,
                ("versão", "chunks", "acórdãos", "mín", "média", "mediana", "máx", "total"),
            ))
            cur.execute("""
                SELECT versao_pipeline, secao, count(*)
                  FROM acordao_chunks GROUP BY 1, 2 ORDER BY 1, count(*) DESC
            """)
            partes.append(_tabela(
                "CHUNKS POR SEÇÃO", cur.fetchall(), ("versão", "seção", "chunks"),
            ))
        else:
            partes.append("\nCHUNKS\n  nenhum chunk gerado ainda — rode `./teiu chunkar`")

        cur.execute("""
            SELECT ano, status, registros, registros_novos, registros_alterados,
                   registros_removidos, to_char(processado_em, 'DD/MM HH24:MI')
              FROM ingestao_arquivos
             WHERE base = 'Acórdãos' AND ano IS NOT NULL AND processado_em IS NOT NULL
             ORDER BY ano
        """)
        linhas = cur.fetchall()
        if linhas:
            partes.append(_tabela(
                "ARQUIVOS PROCESSADOS", linhas,
                ("ano", "status", "registros", "novos", "alter.", "remov.", "em"),
            ))

    if est is not None:
        partes.append(f"""
QUALIDADE DA INGESTÃO
  Registros lidos ........... {est.registros_lidos:,}
  Novos ..................... {est.novos:,}
  Alterados ................. {est.alterados:,}
  Removidos ................. {est.removidos:,}
  Intactos (não tocados) .... {est.intactos:,}
  Descartados (sigilosos) ... {est.sigilosos:,}
  Descartados (duplicados) .. {est.duplicados:,}
  Descartados (sem KEY) ..... {est.sem_chave:,}
  Descartados (aridade) ..... {est.aridade_errada:,}
  Seções criadas ............ {est.secoes_criadas:,}

OVERHEAD DE MARKUP (campos de texto)
  Bytes brutos .............. {est.bytes_brutos:,}
  Bytes após limpeza ........ {est.bytes_limpos:,}
  Overhead .................. {est.overhead_markup:.1f}%
  Campos com HTML ........... {est.campos_com_html:,} de {est.campos_texto:,}""")

        if est.tamanhos:
            partes.append(f"""
  Conferência independente do tamanho (medido na ingestão, não no banco)
    mediana ................. {statistics.median(est.tamanhos):,.0f} chars
    média ................... {statistics.mean(est.tamanhos):,.0f} chars""")

    partes.append(f"""
PENDENTE — requer o modelo de embedding (Fase 2)
  Caracteres por token e tempo de embedding em CPU só podem ser medidos com o
  tokenizer do modelo escolhido. Até lá, a estimativa de 3,5 chars/token em
  docs/referencias-externas.md §1.1 continua não verificada.
  A contagem de chunks acima{f" (versão {versao})" if versao else ""} é o insumo
  que dimensiona o tempo de embedding e o índice HNSW.
""")
    partes.append("=" * 78)
    return "\n".join(partes)

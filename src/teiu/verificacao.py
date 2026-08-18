"""Conferência das invariantes do corpus, no banco real.

É o teste de integração da Fase 1, e o que sustenta JUR07: a citação não é "veio
deste acórdão", é "está exatamente nestes offsets desta seção". Se a fatia não
bater, a rastreabilidade é decorativa.

Varredura completa, não amostra. Sai com código diferente de zero se algo falhar.

A Fase 2 acrescentou as duas checagens do gold de trecho (P-8), pela mesma razão:
uma faixa de ouro é uma afirmação sobre offsets de seção, e se a fatia não for
literalmente o que o TCU selecionou, toda medição de recall de trecho mede outra
coisa. Elas não dependem da versão de chunking — o gold vive em offsets de seção
justamente para sobreviver a rechunkagem.

A etapa 3 acrescentou a atualidade da `lexema_df` (P-5), que é de outra natureza:
não é uma invariante de rastreabilidade, é o único sintoma de uma falha que de
resto seria silenciosa — busca que responde bem depressa, escolhendo os termos
errados porque a frequência que ela consultou é de um corpus que não existe mais.

A etapa 6 acrescentou três da perna vetorial (§13, invariante 2), e as três são
desse mesmo tipo: recorte de P-3 conferido em vez de declarado, um modelo por
versão de chunking, e a cobertura do que foi embeddado. Nenhuma delas é sobre
correção de dado — as chaves estrangeiras já garantem que todo vetor aponta para
um chunk que existe. Elas são sobre o corpus vetorial ser o que o relatório da
fase diz que ele é, porque uma tabela pela metade e um espaço vetorial misturado
respondem consulta normalmente, com números piores e sem sintoma.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

BRANCOS = " \\t\\n\\r"


@dataclass
class Checagem:
    nome: str
    explicacao: str
    sql: str


CHECAGENS = [
    Checagem(
        "fatia literal",
        "chunk.texto tem que ser exatamente secao.texto[char_inicio:char_fim]",
        """
        SELECT count(*) FROM acordao_chunks c
          JOIN acordao_secoes s ON s.id = c.secao_id
         WHERE c.versao_pipeline = %(versao)s
           AND c.texto <> substr(s.texto, c.char_inicio + 1, c.char_fim - c.char_inicio)
        """,
    ),
    Checagem(
        "offsets dentro da seção",
        "char_fim não pode passar do tamanho da seção",
        """
        SELECT count(*) FROM acordao_chunks c
          JOIN acordao_secoes s ON s.id = c.secao_id
         WHERE c.versao_pipeline = %(versao)s AND c.char_fim > s.n_chars
        """,
    ),
    Checagem(
        "sem conteúdo entre chunks",
        "o que fica entre um chunk e o seguinte só pode ser separador em branco",
        f"""
        SELECT count(*) FROM (
          SELECT c.secao_id, c.char_inicio,
                 lag(c.char_fim) OVER (PARTITION BY c.secao_id ORDER BY c.sequencia) AS anterior
            FROM acordao_chunks c WHERE c.versao_pipeline = %(versao)s) t
          JOIN acordao_secoes s ON s.id = t.secao_id
         WHERE t.anterior IS NOT NULL AND t.char_inicio > t.anterior
           AND btrim(substr(s.texto, t.anterior + 1, t.char_inicio - t.anterior),
                     E'{BRANCOS}') <> ''
        """,
    ),
    Checagem(
        "bordas cobertas",
        "o primeiro chunk começa em 0 e o último termina no fim da seção",
        """
        SELECT count(*) FROM (
          SELECT secao_id, min(char_inicio) AS primeiro, max(char_fim) AS ultimo
            FROM acordao_chunks WHERE versao_pipeline = %(versao)s
           GROUP BY secao_id) t
          JOIN acordao_secoes s ON s.id = t.secao_id
         WHERE t.primeiro <> 0 OR t.ultimo <> s.n_chars
        """,
    ),
    Checagem(
        "seção sem chunk",
        "toda seção com texto tem que ter pelo menos um chunk nesta versão",
        """
        SELECT count(*) FROM acordao_secoes s
         WHERE s.n_chars > 0
           AND NOT EXISTS (SELECT 1 FROM acordao_chunks c
                            WHERE c.secao_id = s.id AND c.versao_pipeline = %(versao)s)
        """,
    ),
    Checagem(
        "acórdão sem chunk",
        "todo acórdão com seção tem que aparecer na busca",
        """
        SELECT count(*) FROM acordaos a
         WHERE EXISTS (SELECT 1 FROM acordao_secoes s WHERE s.acordao_id = a.id)
           AND NOT EXISTS (SELECT 1 FROM acordao_chunks c
                            WHERE c.acordao_id = a.id AND c.versao_pipeline = %(versao)s)
        """,
    ),
    Checagem(
        "chunk dentro do teto",
        "nenhum chunk pode passar do máximo configurado",
        """
        SELECT count(*) FROM acordao_chunks
         WHERE versao_pipeline = %(versao)s AND char_fim - char_inicio > %(maximo)s
        """,
    ),
    Checagem(
        "sem borda em branco",
        "chunk não começa nem termina em espaço",
        f"""
        SELECT count(*) FROM acordao_chunks
         WHERE versao_pipeline = %(versao)s
           AND texto <> btrim(texto, E'{BRANCOS}')
        """,
    ),
    Checagem(
        "prefixo presente",
        "todo chunk carrega o prefixo contextual",
        """
        SELECT count(*) FROM acordao_chunks
         WHERE versao_pipeline = %(versao)s AND btrim(prefixo_contextual) = ''
        """,
    ),
    Checagem(
        "gold dentro da seção",
        "faixa de ouro não pode passar dos limites do texto da seção",
        """
        SELECT count(*) FROM avaliacao_gold g
          JOIN acordao_secoes s ON s.id = g.secao_id
         WHERE g.char_inicio < 0 OR g.char_fim > s.n_chars
           OR g.char_fim <= g.char_inicio
        """,
    ),
    Checagem(
        "gold é trecho do excerto",
        "secao.texto[ini:fim] do gold tem que aparecer literalmente no excerto da tese",
        """
        SELECT count(*) FROM avaliacao_gold g
          JOIN acordao_secoes s ON s.id = g.secao_id
          JOIN jurisprudencia_selecionada js ON js.id = g.tese_id
         WHERE strpos(js.excerto,
                      substr(s.texto, g.char_inicio + 1, g.char_fim - g.char_inicio)) = 0
        """,
    ),
    Checagem(
        "lexema_df atual",
        "a df tem que ter sido calculada sobre a contagem de chunks de agora",
        # §13, invariante 3. Uma df velha não quebra a busca: ela responde, com
        # números de outro corpus — a seleção por raridade de P-5 escolhe termos
        # errados e ninguém percebe. Por isso a checagem é sobre a contagem que a
        # tabela diz ter usado, e não sobre a existência das linhas.
        #
        # Devolve 1, não a tabela inteira: "a df está velha" é um fato só. E não
        # cobra df de uma versão de chunking que não tem chunk nenhum — é o caso
        # das versões experimentais que a etapa 8 vai criar e descartar.
        """
        SELECT CASE
          WHEN (SELECT count(*) FROM acordao_chunks
                 WHERE versao_pipeline = %(versao)s) = 0 THEN 0
          WHEN NOT EXISTS (SELECT 1 FROM lexema_df
                            WHERE versao_pipeline = %(versao)s) THEN 1
          WHEN EXISTS (SELECT 1 FROM lexema_df
                        WHERE versao_pipeline = %(versao)s
                          AND total_chunks <> (SELECT count(*) FROM acordao_chunks
                                                WHERE versao_pipeline = %(versao)s))
               THEN 1
          ELSE 0
        END
        """,
    ),
    Checagem(
        "embedding fora de P-3",
        "nenhum vetor pode existir para seção que a perna vetorial declarou não cobrir",
        # §13, invariante 2, primeira metade. P-3 é uma **declaração** — "o
        # QUORUM fica de fora" — e uma declaração sem conferência é intenção. Se
        # um dia alguém rodar `./teiu embeddar` com outro recorte, ou mudar
        # `SECOES_FORA` sem apagar o que já existe, o corpus vetorial deixa de
        # ser o que o relatório da fase diz que ele é. Vale para as duas
        # dimensões, porque as duas convivem (D-004).
        """
        SELECT (SELECT count(*) FROM chunk_embeddings_384 e
                  JOIN acordao_chunks c ON c.id = e.chunk_id
                 WHERE c.secao = ANY(%(fora)s))
             + (SELECT count(*) FROM chunk_embeddings_768 e
                  JOIN acordao_chunks c ON c.id = e.chunk_id
                 WHERE c.secao = ANY(%(fora)s))
        """,
    ),
    Checagem(
        "vetores de uma versão só",
        "o mesmo modelo não pode ter vetores de duas versões de chunking",
        # A tabela de embeddings não tem coluna de versão — o `chunk_id` já é de
        # uma versão só. Mas a etapa 8 vai pôr duas versões em `acordao_chunks`
        # ao mesmo tempo, e se as duas forem embeddadas sob o mesmo rótulo de
        # modelo elas passam a dividir o mesmo espaço vetorial e o mesmo índice
        # HNSW: metade dos vizinhos de qualquer consulta viria do experimento
        # errado. Não daria erro, daria recall pior — e a comparação entre as
        # duas versões, que é a razão de ser da etapa 8, mediria a mistura.
        """
        SELECT count(*) FROM (
          SELECT e.modelo, count(DISTINCT c.versao_pipeline) AS versoes
            FROM chunk_embeddings_384 e
            JOIN acordao_chunks c ON c.id = e.chunk_id
           GROUP BY e.modelo
          UNION ALL
          SELECT e.modelo, count(DISTINCT c.versao_pipeline)
            FROM chunk_embeddings_768 e
            JOIN acordao_chunks c ON c.id = e.chunk_id
           GROUP BY e.modelo) t
         WHERE t.versoes > 1
        """,
    ),
    Checagem(
        "cobertura vetorial",
        "chunks do recorte de P-3 sem vetor — rodada interrompida ou incompleta",
        # §13, invariante 2, segunda metade — e é **aviso**, não falha, porque
        # uma rodada interrompida é estado legítimo: a anti-junção de
        # `./teiu embeddar` a retoma de onde parou. O que não pode acontecer é
        # uma avaliação rodar sobre meia tabela sem ninguém saber, e este número
        # é exatamente o que falta embeddar.
        """
        SELECT coalesce(sum(faltam), 0)::bigint FROM (
          SELECT (SELECT count(*) FROM acordao_chunks c
                   WHERE c.versao_pipeline = %(versao)s
                     AND NOT (c.secao = ANY(%(fora)s))
                     AND NOT EXISTS (SELECT 1 FROM chunk_embeddings_384 e
                                      WHERE e.chunk_id = c.id
                                        AND e.modelo = m.modelo)) AS faltam
            FROM (SELECT DISTINCT modelo FROM chunk_embeddings_384) m
          UNION ALL
          SELECT (SELECT count(*) FROM acordao_chunks c
                   WHERE c.versao_pipeline = %(versao)s
                     AND NOT (c.secao = ANY(%(fora)s))
                     AND NOT EXISTS (SELECT 1 FROM chunk_embeddings_768 e
                                      WHERE e.chunk_id = c.id
                                        AND e.modelo = m.modelo))
            FROM (SELECT DISTINCT modelo FROM chunk_embeddings_768) m) t
        """,
    ),
    Checagem(
        "acórdão sem seção",
        "acórdão carregado sem nenhuma seção é registro sem texto — não é erro, é aviso",
        """
        SELECT count(*) FROM acordaos a
         WHERE NOT EXISTS (SELECT 1 FROM acordao_secoes s WHERE s.acordao_id = a.id)
        """,
    ),
]

# Informativas, não falhas: acórdão sem nenhum campo de texto existe no corpus, e
# uma rodada de embedding interrompida é estado legítimo — retomável por
# construção.
APENAS_AVISO = {"acórdão sem seção", "cobertura vetorial"}


def verificar(
    conn, versao: str, maximo: int, fora: Sequence[str] = ("QUORUM",)
) -> tuple[list[tuple[str, int]], bool]:
    """Roda todas as checagens. Devolve os resultados e se passou."""
    resultados: list[tuple[str, int]] = []
    ok = True
    for checagem in CHECAGENS:
        with conn.cursor() as cur:
            cur.execute(checagem.sql, {"versao": versao, "maximo": maximo,
                                       "fora": list(fora)})
            (quantidade,) = cur.fetchone()
        resultados.append((checagem.nome, quantidade))
        if quantidade and checagem.nome not in APENAS_AVISO:
            ok = False
    return resultados, ok


def formatar(resultados: list[tuple[str, int]], versao: str, ok: bool) -> str:
    largura = max(len(nome) for nome, _ in resultados)
    linhas = [f"VERIFICAÇÃO — versão de chunking {versao}", "-" * 60]
    explicacoes = {c.nome: c.explicacao for c in CHECAGENS}
    for nome, quantidade in resultados:
        if not quantidade:
            marca = "ok "
        elif nome in APENAS_AVISO:
            marca = "!! "
        else:
            marca = "FALHA"
        linhas.append(f"  {marca:<6} {nome.ljust(largura)}  {quantidade:>10,}")
        if quantidade:
            linhas.append(f"         {explicacoes[nome]}")
    linhas.append("-" * 60)
    linhas.append("TUDO CERTO" if ok else "HÁ INVARIANTE QUEBRADA")
    return "\n".join(linhas)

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
    """Uma invariante do corpus, e como conferi-la.

    Quase todas são uma consulta que conta o que não deveria existir — zero é
    passar. A da etapa 10 não cabe nessa forma: §13 exige que o trecho seja
    conferido **no caminho da API**, e o caminho da API não é uma consulta, é
    Python chamando `busca.hibrida`. Daí `funcao`, que recebe `(conn, versao)` e
    devolve o mesmo inteiro que um `count` devolveria.
    """

    nome: str
    explicacao: str
    sql: str = ""
    funcao: object = None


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
        "variante presa ao chunk",
        "a chave estrangeira composta que impede vetor de dizer de que chunking"
        " ele é e mentir",
        # Esta checagem mudou de natureza na etapa 8, e a mudança é a boa
        # notícia. Até a etapa 7 ela **contava** vetores de duas versões de
        # chunking sob o mesmo rótulo — uma varredura de 1,2 milhão de linhas
        # para descobrir depois do fato o que já tinha estragado a medição. A
        # migração 006 pôs `versao_pipeline` na tabela de embeddings e a
        # amarrou com uma FK composta contra `(id, versao_pipeline)` de
        # `acordao_chunks`: a mistura deixou de ser possível de escrever. O que
        # sobra a conferir é que a amarra continua no lugar — barato, e é o
        # único jeito de a invariante desaparecer.
        """
        SELECT 2 - count(*) FROM pg_constraint
         WHERE contype = 'f'
           AND conrelid IN ('chunk_embeddings_384'::regclass,
                            'chunk_embeddings_768'::regclass)
           AND (SELECT count(*) FROM unnest(conkey)) = 2
        """,
    ),
    Checagem(
        "índice isola a variante",
        "índice HNSW cujo predicado não separa chunking e prefixo serve vizinho"
        " do experimento errado",
        # O outro lado da mesma armadilha, e o lado que a FK **não** cobre. Um
        # índice parcial só em `modelo` — como o que a etapa 6 criou, quando só
        # havia um experimento por modelo — continua válido depois que uma
        # segunda variante entra na tabela, e passa a responder consultas com
        # vizinhos das duas. Sem erro, sem aviso: com recall pior. O predicado
        # do índice tem de nomear as três colunas da variante, que é o que
        # `embedding.Variante.predicado` produz para os dois lados.
        """
        SELECT count(*) FROM pg_index i
          JOIN pg_class ic ON ic.oid = i.indexrelid
          JOIN pg_class tc ON tc.oid = i.indrelid
          JOIN pg_am   am ON am.oid = ic.relam
         WHERE tc.relname LIKE 'chunk\_embeddings\_%%'
           AND am.amname = 'hnsw'
           AND (i.indpred IS NULL
                OR pg_get_expr(i.indpred, i.indrelid) NOT LIKE '%%versao_pipeline%%'
                OR pg_get_expr(i.indpred, i.indrelid) NOT LIKE '%%com_prefixo%%')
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
        #
        # Por **variante**, e cada uma contra a versão de chunking dela: a
        # etapa 8 tem três experimentos vivos, e cobrar do de 1.200 caracteres
        # os chunks do de 1.800 diria que falta metade do corpus em toda rodada.
        """
        SELECT coalesce(sum(faltam), 0)::bigint FROM (
          SELECT (SELECT count(*) FROM acordao_chunks c
                   WHERE c.versao_pipeline = m.versao_pipeline
                     AND NOT (c.secao = ANY(%(fora)s))
                     AND NOT EXISTS (SELECT 1 FROM chunk_embeddings_384 e
                                      WHERE e.chunk_id = c.id
                                        AND e.modelo = m.modelo
                                        AND e.com_prefixo = m.com_prefixo)) AS faltam
            FROM (SELECT DISTINCT modelo, versao_pipeline, com_prefixo
                    FROM chunk_embeddings_384) m
          UNION ALL
          SELECT (SELECT count(*) FROM acordao_chunks c
                   WHERE c.versao_pipeline = m.versao_pipeline
                     AND NOT (c.secao = ANY(%(fora)s))
                     AND NOT EXISTS (SELECT 1 FROM chunk_embeddings_768 e
                                      WHERE e.chunk_id = c.id
                                        AND e.modelo = m.modelo
                                        AND e.com_prefixo = m.com_prefixo))
            FROM (SELECT DISTINCT modelo, versao_pipeline, com_prefixo
                    FROM chunk_embeddings_768) m) t
        """,
    ),
    Checagem(
        "trecho servido é fatia literal",
        "o `trecho` que a API devolve tem que ser secao.texto[char_inicio:char_fim]",
        funcao=lambda conn, versao: _trecho_servido_e_fatia(conn, versao),
    ),
    Checagem(
        "destaque não altera o texto",
        "tirar as marcas do ts_headline tem que devolver o trecho literal",
        funcao=lambda conn, versao: _destaque_preserva_o_texto(conn, versao),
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

# ------------------------------------- a invariante 1 de §13, na etapa 10

# Três consultas, e as três passam por caminhos diferentes da busca: uma sem
# filtro nenhum, uma com o filtro que se resolve no chunk e uma com o filtro
# que exige a amarração com `acordaos` (D-036). Um único caminho conferido
# deixaria os outros dois sem conferência — e o modo de falha desta invariante é
# justamente montar a página com o offset de um chunk e o texto de outro, que só
# aparece quando a hidratação corre sobre um conjunto que ela não ordenou.
CONSULTAS_DA_API = (
    ("tomada de contas especial com débito solidário", (), None),
    ("dispensa de licitação emergencial", ("VOTO",), None),
    ("aposentadoria com proventos integrais", (), "Plenário"),
)

# A fatia que o banco diz, para os offsets que a API devolveu — numa consulta
# por página. `WITH ORDINALITY` preserva a ordem dos itens sem depender de o
# planner devolver as linhas na ordem do array.
SELECT_FATIAS = """
SELECT t.ord, substr(s.texto, t.ini + 1, t.fim - t.ini)
  FROM unnest(%(secoes)s::uuid[], %(inis)s::int[], %(fims)s::int[])
       WITH ORDINALITY AS t(secao_id, ini, fim, ord)
  JOIN acordao_secoes s ON s.id = t.secao_id
 ORDER BY t.ord
"""


def _trecho_servido_e_fatia(conn, versao: str) -> int:
    """Quantos trechos a API devolveria fora do lugar que ela mesma declara.

    A checagem "fatia literal" já garante isso **na tabela**, e ela não basta:
    §13 pede JUR07 conferido no caminho da API, porque entre a tabela e a
    resposta há uma recuperação, uma fusão e uma hidratação, e é ali que um
    trecho pode acabar apresentado com o offset de outro sem que nada na tabela
    esteja errado. Uma citação com o offset trocado é pior que uma citação
    ausente: ela aponta para um lugar que existe.

    Consulta que não devolve nada conta como divergência. Um zero vindo de
    "nenhum item foi conferido" é indistinguível de "todos passaram", e essa
    ambiguidade num número que aparece como `ok` é o pior resultado possível.
    """
    from . import busca as mod_busca
    from .filtros import Filtros

    divergentes = 0
    for consulta, secoes, colegiado in CONSULTAS_DA_API:
        resposta = mod_busca.hibrida(
            conn, consulta, versao=versao,
            filtros=Filtros(secao=secoes, colegiado=(colegiado,) if colegiado else ()),
            # Raso de propósito: a invariante é sobre a montagem da página, e
            # ela é a mesma com 60 candidatos ou com 200. Ler 200 aqui poria
            # três consultas caras dentro de `./teiu verificar` para conferir
            # exatamente a mesma coisa.
            recuperados=60, tamanho=20,
        )
        if not resposta.itens:
            divergentes += 1
            continue
        with conn.cursor() as cur:
            cur.execute(SELECT_FATIAS, {
                "secoes": [i.secao_id for i in resposta.itens],
                "inis": [i.char_inicio for i in resposta.itens],
                "fims": [i.char_fim for i in resposta.itens],
            })
            fatias = [texto for _, texto in cur.fetchall()]
        if len(fatias) != len(resposta.itens):
            divergentes += len(resposta.itens) - len(fatias)
        divergentes += sum(
            1 for item, fatia in zip(resposta.itens, fatias)
            if item.trecho != fatia
        )
    return divergentes


# ------------------------------ a invariante 19 da Fase 3 (§14), na etapa 2

# Quantos chunks a amostra confere. Dois mil sobre 1,2 milhão não é varredura, e
# a checagem não finge que é: o que pode quebrar aqui não é um chunk específico
# e sim a **opção** passada ao `ts_headline` — trocar `HighlightAll` por
# `MaxFragments` faria o destaque devolver fragmentos com elisão, e aí *todo*
# trecho da tela deixaria de ser a fatia que a âncora de JUR07 declara. Um
# defeito assim aparece nos dois mil primeiros; varrer 1,2 milhão custaria
# minutos para confirmar o que a amostra já disse.
AMOSTRA_DO_DESTAQUE = 2000

# Os lexemas mais frequentes da versão ativa, montados em `tsquery` pelo próprio
# banco. Vêm de `lexema_df` e não de uma lista escrita à mão porque uma lista
# escrita à mão envelhece com o corpus: bastaria o recorte mudar para a checagem
# passar a casar zero chunks e reportar "tudo certo" sem ter conferido nada.
SELECT_DESTAQUE_PRESERVA = """
WITH consulta AS (
  SELECT string_agg(quote_literal(lexema), ' | ')::tsquery AS q
    FROM (SELECT lexema FROM lexema_df
           WHERE versao_pipeline = %(versao)s
           ORDER BY ndoc DESC LIMIT 8) mais_comuns
), amostra AS (
  SELECT c.texto,
         ts_headline('pt_unaccent', c.texto, consulta.q, %(opcoes)s) AS marcado
    FROM acordao_chunks c, consulta
   WHERE c.versao_pipeline = %(versao)s AND c.tsv @@ consulta.q
   LIMIT %(amostra)s
)
SELECT count(*) FILTER (
         WHERE replace(replace(marcado, %(ini)s, ''), %(fim)s, '') <> texto)
     + CASE WHEN count(*) = 0 THEN 1 ELSE 0 END
  FROM amostra
"""


def _destaque_preserva_o_texto(conn, versao: str) -> int:
    """Quantos trechos o destaque alteraria — e a resposta tem de ser zero.

    O destaque é a única coisa nesta plataforma que **reescreve** o texto do
    acórdão antes de mostrá-lo. A invariante da Fase 1 diz que o trecho exibido
    é `secao.texto[char_inicio:char_fim]`, e ela vinha sendo conferida na tabela
    (etapa 1) e no caminho servido (etapa 10); nenhuma das duas cobre o último
    lugar onde ela ainda podia quebrar sem ninguém ver.

    Amostra vazia conta como uma divergência, pela mesma razão da checagem
    anterior: um zero de "nada foi conferido" é indistinguível de um zero de
    "tudo passou".
    """
    from . import busca as mod_busca

    with conn.cursor() as cur:
        cur.execute(SELECT_DESTAQUE_PRESERVA, {
            "versao": versao, "amostra": AMOSTRA_DO_DESTAQUE,
            "opcoes": mod_busca.OPCOES_DESTAQUE,
            "ini": mod_busca.MARCA_INICIO, "fim": mod_busca.MARCA_FIM,
        })
        return cur.fetchone()[0]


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
        if checagem.funcao is not None:
            quantidade = checagem.funcao(conn, versao)
        else:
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

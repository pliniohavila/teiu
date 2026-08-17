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
"""

from __future__ import annotations

from dataclasses import dataclass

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
        "acórdão sem seção",
        "acórdão carregado sem nenhuma seção é registro sem texto — não é erro, é aviso",
        """
        SELECT count(*) FROM acordaos a
         WHERE NOT EXISTS (SELECT 1 FROM acordao_secoes s WHERE s.acordao_id = a.id)
        """,
    ),
]

# A última é informativa: acórdão sem nenhum campo de texto existe no corpus.
APENAS_AVISO = {"acórdão sem seção"}


def verificar(conn, versao: str, maximo: int) -> tuple[list[tuple[str, int]], bool]:
    """Roda todas as checagens. Devolve os resultados e se passou."""
    resultados: list[tuple[str, int]] = []
    ok = True
    for checagem in CHECAGENS:
        with conn.cursor() as cur:
            cur.execute(checagem.sql, {"versao": versao, "maximo": maximo})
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

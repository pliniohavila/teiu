"""A perna lexical da busca — etapa 3 da Fase 2, implementa P-5.

O plano de desenvolvimento dizia "`ts_rank_cd` sobre o `tsv`", e §2.3 mediu que
isso não sobrevive ao corpus: os lexemas de uma tese em `OR` casam 97,7% dos
1.224.449 chunks, e ranquear o que casou leva 142 segundos. O motivo é
estrutural — **`ts_rank_cd` não tem suporte de índice**: o GIN resolve o `@@`, e
o ranqueamento é calculado linha a linha sobre tudo que passou. Ainda por cima,
o prefixo contextual de [D-002](../docs/DECISOES.md) põe "acórdão", "sessão" e
"TCU" em *todo* chunk, então qualquer consulta jurídica casa o corpus inteiro.

Este módulo troca a consulta ingênua por duas peças:

1. **Seleção por raridade.** Dos lexemas da consulta, ficam os mais raros
   segundo `lexema_df` — o que elimina sozinho os quatro lexemas que estão em
   100% dos chunks (§2.3 estimou sete numa amostra de 3%; a varredura completa
   achou quatro). É também o botão da latência: o corte em 1% do corpus deixa a
   mediana 10× menor que o de 5% que P-5 propôs, sem custo de recall que a
   amostra de 120 consultas consiga distinguir.
2. **Reintrodução de termos.** Se a seleção não casar nada, os termos cortados
   voltam do mais raro para o mais comum até casar. Consulta só de palavras
   comuns tem de devolver alguma coisa.

O plano tinha uma terceira peça, e ela foi **descartada pela medição da etapa 3**
([D-030](../docs/DECISOES.md)): o *teto de candidatos*, um `LIMIT` antes do
ranqueamento. Ele resolvia a latência (pior caso de 13,72 s para 0,45 s) e o
preço parecia ser "alguns dos melhores candidatos ficam de fora". Não é isso. O
`LIMIT` interrompe uma varredura em ordem de bloco, e os blocos estão em ordem
de carga — que é por ano de acórdão: com teto de 20.000, **19.990 dos candidatos
de uma consulta medida vinham de 2024**. O teto não amostra o corpus, recorta
ele, e não diz onde. Recall@20 de 16,7% contra 38,3% sem ele.

O parâmetro continua existindo, desligado por padrão, porque é o que permite
`sondar` remedir isso quando o corpus mudar de tamanho ou de ordem física.

A seleção é **função pura** (`selecionar`): recebe lexemas com df, devolve os
escolhidos. É onde mora a decisão, e ela é testável sem banco.

Uma armadilha que custou uma medição inteira ao escrever o plano, e por isso
está no código e não só na documentação: o `tsquery` é montado com os lexemas
**já radicalizados** e citados (`'licitaca' | 'concessa'`), nunca passando por
`to_tsquery`, que radicalizaria de novo. `'licitaca'::tsquery` casa 68.224
chunks; `to_tsquery('pt_unaccent','licitaca')` casa 51. O erro não dá erro — dá
um resultado plausível e pequeno.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Iterator, Sequence

from . import chunking, config, metricas
from .filtros import ESTRATEGIA, Amarracao, Filtros, amarrar

# Acima deste df um lexema é comum demais para servir de âncora. P-5 propôs 5%
# (~61 mil chunks), que basta para eliminar os lexemas universais do prefixo;
# a etapa 3 fechou em 1% porque é onde a mediana cai 11× — 2,50 s para 0,23 s —
# sem que o recall se mova além do ruído da amostra (D-030).
LIMIAR_DF = 0.01

# Quantos termos raros entram na consulta. §2.4 mediu 8, 12 e 20 com o mesmo
# recall; a etapa 3 mediu 4, 6 e 10 e confirmou que 10 é o melhor dos três, por
# pouco. Fica configurável: é um dos dois botões da latência desta perna.
TERMOS = 10

# Teto de candidatos antes do ranqueamento. **Desligado** — ver a nota no
# cabeçalho do módulo e D-030. O parâmetro fica para poder remedir.
TETO = None

# Quantos trechos a busca devolve por padrão.
K = 20

# Quantos trechos a avaliação traz por consulta. Precisa ser fundo o bastante
# para que os 20 primeiros acórdãos *distintos* apareçam: o ranking de acórdão é
# derivado do de chunks (P-6), e uma lista curta demais mede menos do que diz.
PROFUNDIDADE = 300

# Quantos termos da reserva voltam por tentativa quando a seleção não casa nada.
PASSO_REINTRODUCAO = 10

# Quando nenhum termo da consulta passa no limiar, o corte vira uma banda em
# torno do termo mais raro, com esta largura. Ver `selecionar`.
BANDA_DO_MAIS_RARO = 2

SELECT_LEXEMAS = """
SELECT u.lexeme, coalesce(d.ndoc, 0)
  FROM unnest(to_tsvector('pt_unaccent', %(consulta)s)) u
  LEFT JOIN lexema_df d
         ON d.lexema = u.lexeme AND d.versao_pipeline = %(versao)s
"""

# O `LIMIT` interno é o teto, e o padrão é não ter nenhum: `teto` nulo vira
# `LIMIT NULL`, que no Postgres é "sem limite". Fica no SQL porque `sondar` mede
# com e sem ele na mesma consulta, e porque a decisão de desligá-lo é uma
# medição sobre este corpus, que pode mudar de ordem física — não um teorema.
#
# `AS MATERIALIZED` é explícito porque, quando o teto está ligado, o recorte tem
# de acontecer antes de o ranqueamento existir; é isso que a medição observou.
# `count(*) OVER ()` sai de graça na mesma passada e conta os candidatos que
# chegaram ao ranqueamento — o número que revela quando o teto pegou.
#
# O desempate por `id` mantém a lista estável entre execuções: os escores de
# `ts_rank_cd` empatam muito (0,9 aparece dezenas de vezes), e sem desempate
# duas rodadas do mesmo teto trocariam de resultado por conta própria.
#
# `{junta}` e `{onde}` são os filtros de P-7, e o lugar deles é **dentro** da CTE
# `candidatos`: filtrar depois do `LIMIT %(k)s` devolve as sobras dos vinte
# primeiros sem filtro, que é a página vazia que P-7 existe para evitar.
# `{fora}` é justamente esse lugar errado, e só a medição da etapa 9 o usa.
SELECT_BUSCA = """
WITH candidatos AS MATERIALIZED (
  SELECT c.id, c.tsv
    FROM acordao_chunks c
   {junta}
   WHERE c.versao_pipeline = %(versao)s
     AND c.tsv @@ %(consulta)s::tsquery{onde}
   LIMIT %(teto)s
), ranqueados AS (
  SELECT id,
         ts_rank_cd(tsv, %(consulta)s::tsquery, 32) AS escore,
         count(*) OVER () AS candidatos
    FROM candidatos
   ORDER BY escore DESC, id
   LIMIT %(k)s
)
SELECT r.id, c.acordao_id, c.secao_id, c.secao, c.char_inicio, c.char_fim,
       r.escore, r.candidatos, {texto}
  FROM ranqueados r
  JOIN acordao_chunks c ON c.id = r.id
 WHERE true{fora}
 ORDER BY r.escore DESC, r.id
"""


# --------------------------------------------------------- seleção de termos

@dataclass(frozen=True)
class Termo:
    lexema: str
    ndoc: int

    def fracao(self, total: int) -> float:
        return self.ndoc / total if total else 0.0


@dataclass
class Selecao:
    """O que entrou na consulta, o que ficou de reserva, e o que não existe.

    Guardar as três listas, e não só a escolhida, é o que permite a `./teiu
    buscar` mostrar *por que* a busca procurou o que procurou — numa perna que
    joga fora a maior parte dos termos da consulta, isso é o mínimo.
    """

    escolhidos: list[Termo] = field(default_factory=list)
    reserva: list[Termo] = field(default_factory=list)
    ausentes: list[Termo] = field(default_factory=list)
    df_ausente: bool = False    # `lexema_df` vazia para esta versão
    so_comuns: bool = False     # nenhum termo passou no limiar; usados os menos comuns

    @property
    def lexemas(self) -> list[str]:
        return [t.lexema for t in self.escolhidos]


def selecionar(
    termos: Sequence[Termo],
    total_chunks: int,
    limiar: float = LIMIAR_DF,
    quantos: int = TERMOS,
) -> Selecao:
    """Os *K* lexemas mais raros da consulta, cortados pelo limiar de df.

    Três casos de borda decidem-se aqui, e nenhum devolve vazio em silêncio:

    **Lexema com df zero não entra.** Ele não está no corpus — num `OR` não casa
    nada e não ranqueia nada, só ocupa uma das K vagas. Fica em `ausentes`, para
    o relatório poder dizer "quatro dos termos da sua consulta não existem no
    corpus", que é informação útil e não um resultado ruim inexplicado.

    **Consulta só de palavras comuns** (nenhum termo abaixo do limiar) usa os
    que estiverem a até `BANDA_DO_MAIS_RARO` vezes o df do mais raro, e marca
    `so_comuns`. Devolver vazio seria devolver "nada encontrado" para uma
    consulta que casa meio corpus; usar *todos* os termos, que era a regra
    anterior, é pior ainda — ressuscita o `OR` ingênuo de §2.3 pela porta dos
    fundos. Medido numa consulta escrita à mão, "responsabilidade solidária de
    empresa contratada por sobrepreço em obra pública": o termo mais raro é
    `sobreprec`, com 1,79% do corpus, e o mais comum é `public`, com 41,3% —
    levar os dois juntos dá 788 mil candidatos e **15,4 segundos**. A banda
    mantém `sobreprec` e `solid`, e devolve em menos de um segundo.

    Nenhuma das 120 teses da sondagem da etapa 3 cai neste caso no limiar de 1%,
    e é por isso que ele passou pela grade inteira sem aparecer: **o gabarito é
    feito de enunciados, que são ricos em termo raro, e a consulta digitada por
    uma pessoa não é.** Fica registrado como limite do conjunto de avaliação.

    **`lexema_df` não calculada** devolve todos os termos e marca `df_ausente`.
    Sem df não há ordem de raridade, e sem ela não há como escolher: a busca
    degrada para o `OR` ingênuo de §2.3, que responde certo e pode levar dois
    minutos. **É o único caminho deste módulo sem garantia de latência**, e é de
    propósito que ele seja barulhento em vez de rápido — `./teiu buscar` avisa
    na primeira linha e `./teiu verificar` falha na invariante da df. Silenciar
    isso escolhendo dez termos ao acaso daria uma busca veloz e errada.
    """
    if total_chunks <= 0:
        return Selecao(escolhidos=list(termos), df_ausente=True)

    ausentes = [t for t in termos if t.ndoc <= 0]
    presentes = [t for t in termos if t.ndoc > 0]
    # Empate de df desempata pela ordem de entrada, que é a de `unnest` sobre o
    # tsvector (alfabética) — arbitrária, mas a mesma toda vez.
    ordenados = [t for _, t in sorted(enumerate(presentes),
                                      key=lambda par: (par[1].ndoc, par[0]))]
    corte = limiar * total_chunks
    raros = [t for t in ordenados if t.ndoc <= corte]

    so_comuns = not raros and bool(ordenados)
    if so_comuns:
        # O corte deixa de ser absoluto e vira relativo ao que a consulta tem
        # de mais raro. Não é a mesma coisa que baixar o limiar: aqui já se sabe
        # que nada passa nele, e a pergunta que sobra é quais destes termos
        # comuns ainda se distinguem do resto da consulta.
        corte = BANDA_DO_MAIS_RARO * ordenados[0].ndoc
        raros = [t for t in ordenados if t.ndoc <= corte]
    escolhidos = raros[:quantos]
    # `raros` é prefixo de `ordenados` (os dois estão em ordem crescente de df),
    # então a reserva é o resto da mesma lista — na ordem em que P-5 manda
    # reintroduzir, do mais raro para o mais comum.
    reserva = ordenados[len(escolhidos):]
    return Selecao(escolhidos, reserva, ausentes, so_comuns=so_comuns)


def tentativas(
    selecao: Selecao, passo: int = PASSO_REINTRODUCAO
) -> Iterator[list[str]]:
    """Os conjuntos de lexemas a tentar, em ordem — P-5, passo 6.

    A primeira tentativa é a seleção; as seguintes devolvem a reserva em blocos,
    do mais raro para o mais comum, até a consulta inteira. Só a primeira roda
    quando ela casa alguma coisa, que é o caso quase sempre.
    """
    if not selecao.escolhidos:
        return
    lexemas = selecao.lexemas
    yield lexemas
    for fim in range(passo, len(selecao.reserva) + passo, passo):
        yield lexemas + [t.lexema for t in selecao.reserva[:fim]]


def montar_tsquery(lexemas: Iterable[str]) -> str:
    """`'licitaca' | 'concessa'` — lexemas já radicalizados, citados, em OR.

    A citação não é estilo: sem ela, um lexema com hífen, dois-pontos ou
    parêntese (o corpus tem `8.443/1992`, `art`, `§`) quebraria o parse do
    `tsquery`. Aspa simples e contrabarra são escapadas na convenção do próprio
    tipo — dobrando a aspa, precedendo a contrabarra.
    """
    partes = []
    for lexema in lexemas:
        escapado = lexema.replace("\\", "\\\\").replace("'", "''")
        partes.append(f"'{escapado}'")
    return " | ".join(partes)


# ------------------------------------------------------------------- a busca

@dataclass(frozen=True)
class Trecho:
    """Um chunk recuperado, com o que JUR07 exige para citar: onde ele começa e
    termina dentro da seção. `texto` só vem quando pedido — na avaliação são 300
    trechos por consulta, e o texto seria transferido para nada."""

    chunk_id: object
    acordao_id: object
    secao_id: object
    secao: str
    char_inicio: int
    char_fim: int
    escore: float
    texto: str | None = None


@dataclass
class Busca:
    trechos: list[Trecho] = field(default_factory=list)
    selecao: Selecao = field(default_factory=Selecao)
    tsquery: str = ""
    candidatos: int = 0
    teto: int | None = None
    segundos: float = 0.0
    tentativas: int = 0
    # Que filtro foi aplicado, e por qual amarração (P-7, etapa 9). Fica na
    # resposta e não só no argumento porque a API da etapa 10 tem de poder
    # declarar o recorte que devolveu: "vazio" com filtro e "vazio" sem filtro
    # são diagnósticos diferentes para quem lê.
    filtros: Filtros | None = None
    estrategia: str = ESTRATEGIA

    @property
    def no_teto(self) -> bool:
        """A consulta bateu no teto — houve candidato descartado sem ser olhado."""
        return self.teto is not None and self.candidatos >= self.teto

    @property
    def acordaos(self) -> list:
        return agrupar_por_acordao(self.trechos)


def agrupar_por_acordao(trechos: Sequence[Trecho]) -> list:
    """Acórdãos distintos na ordem do melhor trecho de cada um (P-6).

    A fusão e o ranqueamento operam sobre chunks, porque é o chunk que carrega
    os offsets; o agrupamento por acórdão é apresentação. Como a lista de
    trechos já vem ordenada por escore, a primeira aparição de cada acórdão é o
    melhor trecho dele — e a ordem daqui é a ordem de acórdãos por melhor chunk.
    """
    vistos: dict = {}
    for trecho in trechos:
        vistos.setdefault(trecho.acordao_id, None)
    return list(vistos)


def total_chunks_da_df(conn, versao: str) -> int:
    """Quantos chunks a `lexema_df` desta versão diz ter contado. Zero se vazia."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT total_chunks FROM lexema_df WHERE versao_pipeline = %s LIMIT 1",
            (versao,),
        )
        linha = cur.fetchone()
    return linha[0] if linha else 0


def lexemas_da_consulta(conn, consulta: str, versao: str) -> list[Termo]:
    """Os lexemas da consulta com o df de cada um, numa ida só ao banco.

    A radicalização é a do Postgres, com a mesma configuração `pt_unaccent` que
    gerou o `tsv` dos chunks — se as duas divergissem, nada casaria.
    """
    with conn.cursor() as cur:
        cur.execute(SELECT_LEXEMAS, {"consulta": consulta, "versao": versao})
        return [Termo(lexema, ndoc) for lexema, ndoc in cur.fetchall()]


def montar(versao: str, tsquery: str, *, teto: int | None = TETO, k: int = K,
           com_texto: bool = False, amarra: Amarracao | None = None,
           filtros: Filtros | None = None, estrategia: str = ESTRATEGIA):
    """A consulta desta perna e os parâmetros dela, sem executar nada.

    Existe para que a medição da etapa 9 rode `EXPLAIN` **sobre a mesma string**
    que a busca executa. Montar a consulta uma segunda vez dentro do módulo de
    medição seria medir uma consulta parecida — e o dia em que as duas
    divergissem, o relatório continuaria saindo, com o plano de uma consulta que
    ninguém roda.
    """
    amarra = amarra if amarra is not None else amarrar(filtros, estrategia)
    sql = SELECT_BUSCA.format(
        texto="c.texto" if com_texto else "NULL",
        junta=amarra.junta, onde=amarra.onde, fora=amarra.fora,
    )
    return sql, {"versao": versao, "consulta": tsquery, "teto": teto, "k": k,
                 **amarra.params}


def buscar(
    conn,
    consulta: str | None = None,
    *,
    versao: str | None = None,
    lexemas: Sequence[str] | None = None,
    teto: int | None = TETO,
    k: int = K,
    limiar: float = LIMIAR_DF,
    quantos_termos: int = TERMOS,
    com_texto: bool = False,
    total_chunks: int | None = None,
    filtros: Filtros | None = None,
    estrategia: str = ESTRATEGIA,
) -> Busca:
    """A perna lexical inteira: seleciona termos, monta o `tsquery`, ranqueia.

    `lexemas` pula a seleção e usa os termos dados — é o que permite testar a
    parte SQL sem depender do estado de `lexema_df`, e o que a linha de comando
    usa para experimentar uma consulta à mão.

    `total_chunks` é aceito de fora porque a sondagem faz centenas de buscas
    seguidas e o número não muda entre elas.

    `filtros` entra **dentro** da CTE de candidatos (P-7): o `tsvector` e o
    recorte de acórdãos são resolvidos na mesma passada, e o `LIMIT k` já vê o
    conjunto filtrado. `estrategia` escolhe como a restrição se prende ao chunk
    — é o eixo que a etapa 9 mede, e fora dela ninguém precisa mexer nele.

    Um efeito colateral que vale enunciar: com filtro, a **reintrodução de
    termos** de P-5 passa a disparar mais. Ela existe para o caso de a seleção
    por raridade não casar nada, e um recorte estreito é uma segunda forma de
    não casar nada — as tentativas caem para termos mais comuns até achar algo
    *dentro do recorte*, que é o comportamento certo e não uma degradação.
    """
    versao = versao or chunking.versao()
    resultado = Busca(teto=teto, filtros=filtros, estrategia=estrategia)
    amarra = amarrar(filtros, estrategia)

    if lexemas is not None:
        resultado.selecao = Selecao(escolhidos=[Termo(l, 0) for l in lexemas])
    else:
        if total_chunks is None:
            total_chunks = total_chunks_da_df(conn, versao)
        termos = lexemas_da_consulta(conn, consulta or "", versao)
        resultado.selecao = selecionar(termos, total_chunks, limiar, quantos_termos)

    for termos_da_vez in tentativas(resultado.selecao):
        resultado.tentativas += 1
        resultado.tsquery = montar_tsquery(termos_da_vez)
        sql, params = montar(
            versao, resultado.tsquery, teto=teto, k=k, com_texto=com_texto,
            amarra=amarra,
        )
        inicio = time.monotonic()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            linhas = cur.fetchall()
        resultado.segundos += time.monotonic() - inicio
        if linhas:
            resultado.candidatos = linhas[0][7]
            resultado.trechos = [
                Trecho(chunk_id, acordao_id, secao_id, secao, ini, fim, escore, texto)
                for (chunk_id, acordao_id, secao_id, secao, ini, fim,
                     escore, _, texto) in linhas
            ]
            break
    return resultado


# ---------------------------------------------------------------- lexema_df

@dataclass
class ResultadoDF:
    lexemas: int = 0
    total_chunks: int = 0
    segundos: float = 0.0


def recalcular_df(conn, versao: str) -> ResultadoDF:
    """Reescreve `lexema_df` desta versão a partir de `ts_stat` sobre os chunks.

    Por que a tabela e não a estatística que o Postgres já mantém: `pg_stats`
    guarda `most_common_elems`, que são exatamente os lexemas que a seleção
    joga fora. O que ela precisa é do df dos **raros**, e disso o planner não
    guarda nada.

    Medido no corpus inteiro: 39 s de `ts_stat` mais a escrita, 1.235.169
    lexemas distintos, 123 MB. Não é caro, mas é caro o bastante para nunca
    rodar por consulta — roda ao fim do `chunkar`, que é quando o conteúdo
    muda, e por `./teiu lexemas --recalcular`.

    O `format(%%L)` compõe o SQL que `ts_stat` recebe como texto — é a única
    forma de parametrizá-lo, e a citação fica com o Postgres, não com uma
    interpolação nossa. O `::text` no parâmetro não é decoração: `format` é
    variádica sobre `any`, e sem o molde o servidor não infere o tipo.

    Apagar e reinserir na mesma transação: uma interrupção no meio não pode
    deixar a busca com meia tabela de df, que é pior do que nenhuma — meia
    tabela ainda parece calculada.
    """
    inicio = time.monotonic()
    resultado = ResultadoDF()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM acordao_chunks WHERE versao_pipeline = %s",
            (versao,),
        )
        resultado.total_chunks = cur.fetchone()[0]
        cur.execute("DELETE FROM lexema_df WHERE versao_pipeline = %s", (versao,))
        cur.execute(
            """
            INSERT INTO lexema_df (versao_pipeline, lexema, ndoc, total_chunks)
            SELECT %(versao)s, s.word, s.ndoc, %(total)s
              FROM ts_stat(format(
                     'SELECT tsv FROM acordao_chunks WHERE versao_pipeline = %%L',
                     %(versao)s::text)) s
            """,
            {"versao": versao, "total": resultado.total_chunks},
        )
        resultado.lexemas = cur.rowcount
    conn.commit()
    resultado.segundos = time.monotonic() - inicio
    return resultado


def estatisticas_df(conn, versao: str, limiar: float = LIMIAR_DF) -> dict:
    """O estado da `lexema_df`: tamanho, atualidade e onde o limiar corta."""
    dados: dict = {"versao": versao, "limiar": limiar}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), max(total_chunks), max(atualizado_em)"
            "  FROM lexema_df WHERE versao_pipeline = %s",
            (versao,),
        )
        dados["lexemas"], dados["total_chunks"], dados["atualizado_em"] = cur.fetchone()
        cur.execute(
            "SELECT count(*) FROM acordao_chunks WHERE versao_pipeline = %s",
            (versao,),
        )
        dados["chunks_agora"] = cur.fetchone()[0]
        if not dados["lexemas"]:
            return dados
        corte = limiar * (dados["total_chunks"] or 0)
        cur.execute(
            "SELECT count(*) FILTER (WHERE ndoc > %(corte)s),"
            "       count(*) FILTER (WHERE ndoc = 1),"
            "       count(*) FILTER (WHERE ndoc = total_chunks)"
            "  FROM lexema_df WHERE versao_pipeline = %(versao)s",
            {"corte": corte, "versao": versao},
        )
        dados["acima_do_limiar"], dados["hapax"], dados["universais"] = cur.fetchone()
        cur.execute(
            "SELECT lexema, ndoc FROM lexema_df WHERE versao_pipeline = %s"
            " ORDER BY ndoc DESC, lexema LIMIT 12",
            (versao,),
        )
        dados["mais_comuns"] = cur.fetchall()
    return dados


def relatorio_df(dados: dict) -> str:
    total = dados.get("total_chunks") or 0
    linhas = [
        "=" * 72,
        f"LEXEMA_DF — versão {dados['versao']}  {datetime.now():%Y-%m-%d %H:%M}",
        "=" * 72,
        "",
        f"  lexemas distintos . {dados.get('lexemas') or 0:,}",
        f"  chunks contados ... {total:,}",
        f"  chunks agora ...... {dados.get('chunks_agora') or 0:,}",
        f"  atualizada em ..... {dados.get('atualizado_em') or '—'}",
    ]
    if not dados.get("lexemas"):
        linhas += ["",
                   "  tabela vazia para esta versão — a seleção por raridade de P-5",
                   "  não tem como funcionar. Rode `./teiu lexemas --recalcular`.",
                   ""]
        return "\n".join(linhas)
    if total != dados.get("chunks_agora"):
        linhas += ["",
                   "  !! df VELHA: o corpus mudou desde o cálculo. A seleção de termos",
                   "     continua respondendo, com números de outro corpus."]
    linhas += [
        "",
        f"  acima do limiar de {dados['limiar']:.0%} .. {dados['acima_do_limiar']:,}"
        f"  (descartados na seleção)",
        f"  em 100% dos chunks .... {dados['universais']:,}"
        f"  (o prefixo de D-002, §2.3)",
        f"  em um chunk só ........ {dados['hapax']:,}",
        "",
        "Mais comuns — é contra estes que o limiar existe",
    ]
    for lexema, ndoc in dados.get("mais_comuns", []):
        linhas.append(f"  {lexema:<24} {ndoc:>10,}  {100 * ndoc / max(total, 1):>6.2f}%")
    linhas.append("")
    return "\n".join(linhas)


# ------------------------------------------- sondagem do teto (etapa 3 de §15)

@dataclass(frozen=True)
class Caso:
    """Uma tese da amostra: a consulta, o acórdão certo e as faixas de ouro."""

    tese_id: object
    acordao_id: object
    enunciado: str
    colegiado: str | None
    gold: tuple[tuple[object, int, int], ...]   # (secao_id, char_inicio, char_fim)


@dataclass(frozen=True)
class Configuracao:
    """Uma forma de limitar o conjunto de candidatos, para comparar com as outras.

    São dois caminhos, e a etapa 3 existe para escolher entre eles. O **teto**
    corta depois que o casamento aconteceu, em ordem física. O **limiar de df** e
    o **número de termos** cortam antes, decidindo o que sequer é procurado — em
    ordem de raridade, que é uma ordem que tem a ver com relevância.
    """

    teto: int | None = None
    limiar: float = LIMIAR_DF
    termos: int = TERMOS

    @property
    def rotulo(self) -> str:
        teto = f"{self.teto // 1000}k" if self.teto else "—"
        # Uma casa decimal: o limiar vai de 100% (sem limiar) a 0,2%, e duas
        # casas empurrariam a coluna de largura por causa de uma linha só.
        return f"{teto:>5} {self.limiar * 100:>5.1f}% {self.termos:>3}"


# A grade que a etapa 3 compara. A primeira é a referência — P-5 como escrito,
# sem teto —, e é contra ela que as outras perdem ou ganham consultas.
#
# As três últimas variam **um** parâmetro por vez de propósito. A primeira volta
# desta sondagem movia limiar e K juntos, e por isso não sabia dizer qual dos
# dois estava custando recall.
GRADE = (
    Configuracao(teto=None, limiar=0.05, termos=10),
    Configuracao(teto=20_000, limiar=0.05, termos=10),    # o teto de §2.4
    Configuracao(teto=100_000, limiar=0.05, termos=10),
    Configuracao(teto=None, limiar=1.00, termos=8),       # a linha K=8 de §2.4
    Configuracao(teto=None, limiar=0.02, termos=10),
    Configuracao(teto=None, limiar=0.01, termos=10),
    Configuracao(teto=None, limiar=0.005, termos=10),     # só o limiar muda
    Configuracao(teto=None, limiar=0.01, termos=6),       # só o K muda
    Configuracao(teto=None, limiar=0.01, termos=4),
)


@dataclass
class Rodada:
    """O que uma configuração produziu sobre a amostra inteira."""

    config: Configuracao
    latencias: list[float] = field(default_factory=list)
    candidatos: list[int] = field(default_factory=list)
    pos_acordao: list[int | None] = field(default_factory=list)
    pos_trecho: list[int | None] = field(default_factory=list)
    no_teto: int = 0        # consultas em que o teto pegou
    vazias: int = 0         # consultas sem nenhum resultado
    rasas: int = 0          # menos de k acórdãos distintos na profundidade lida
    reintroduzidas: int = 0  # precisaram de mais de uma tentativa (P-5, passo 6)
    perdidas: int = 0       # tinham o acórdão no top-k na referência, e perderam
    ganhas: int = 0         # não tinham, e ganharam
    sobreposicao: list[float] = field(default_factory=list)

    @property
    def consultas(self) -> int:
        return len(self.latencias)


def amostra(conn, quantas: int, ano_inicial: int | None = None) -> list[Caso]:
    """Teses sorteadas do recorte — as mesmas em toda execução.

    Só entram teses com acórdão casado **e com gold de trecho**: sem gold não há
    como medir o segundo nível, e medir os dois níveis em amostras diferentes
    tornaria as duas linhas do relatório incomparáveis. São 3 teses de 2.423 as
    que ficam de fora (D-029), e o relatório diz isso.

    O sorteio é `md5(chave_origem)`: determinístico, estável entre execuções e
    independente da ordem física da tabela — repetir a sondagem com outra
    configuração tem de cair exatamente na mesma amostra, senão a comparação
    não vale. Aumentar `quantas` estende a amostra sem trocá-la.
    """
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT js.id, js.acordao_id, js.enunciado, js.colegiado
              FROM jurisprudencia_selecionada js
             WHERE js.ano_acordao >= %s
               AND js.acordao_id IS NOT NULL
               AND EXISTS (SELECT 1 FROM avaliacao_gold g WHERE g.tese_id = js.id)
             ORDER BY md5(js.chave_origem)
             LIMIT %s
            """,
            (limite, quantas),
        )
        teses = cur.fetchall()
        if not teses:
            return []
        cur.execute(
            "SELECT tese_id, secao_id, char_inicio, char_fim FROM avaliacao_gold"
            " WHERE tese_id = ANY(%s)",
            ([t[0] for t in teses],),
        )
        faixas: dict = {}
        for tese_id, secao_id, ini, fim in cur.fetchall():
            faixas.setdefault(tese_id, []).append((secao_id, ini, fim))
    return [Caso(tid, aid, enunciado, colegiado, tuple(faixas.get(tid, ())))
            for tid, aid, enunciado, colegiado in teses]


def _acerto_de_trecho(trechos: Sequence[Trecho], caso: Caso) -> int | None:
    """Posição do primeiro trecho que encosta numa faixa de ouro.

    O critério é **sobreposição**, não contenção: um chunk que cobre metade da
    faixa recuperou o trecho que o TCU selecionou, e exigir contenção mediria o
    chunking em vez da busca. É o mesmo critério da junção de `gold.encaixe`.
    """
    for ordem, trecho in enumerate(trechos, start=1):
        for secao_id, ini, fim in caso.gold:
            if (trecho.secao_id == secao_id
                    and trecho.char_inicio < fim and trecho.char_fim > ini):
                return ordem
    return None


def sondar(
    conn,
    casos: Sequence[Caso],
    configuracoes: Sequence[Configuracao],
    versao: str,
    k: int = K,
    profundidade: int = PROFUNDIDADE,
    silencioso: bool = False,
) -> list[Rodada]:
    """Roda a mesma amostra sob cada configuração e compara com a primeira.

    A pergunta que a etapa 3 existe para responder está em §2.4: *o teto corta
    candidatos em ordem física, não em ordem de relevância* — o Postgres para de
    procurar depois de N acertos, sem olhar quais. A latência já estava medida;
    o que faltava era o preço, e ele só aparece contra uma referência que não
    corta nada. Daí a primeira configuração da grade ser sem teto.
    """
    total_chunks = total_chunks_da_df(conn, versao)
    rodadas: list[Rodada] = []
    referencia: list[list] = []

    for indice, config in enumerate(configuracoes):
        rodada = Rodada(config=config)
        listas: list[list] = []
        for ordem, caso in enumerate(casos, start=1):
            busca = buscar(
                conn, caso.enunciado, versao=versao, teto=config.teto,
                k=profundidade, limiar=config.limiar,
                quantos_termos=config.termos, total_chunks=total_chunks,
            )
            acordaos = busca.acordaos
            listas.append(acordaos[:k])
            rodada.latencias.append(busca.segundos)
            rodada.candidatos.append(busca.candidatos)
            rodada.no_teto += busca.no_teto
            rodada.vazias += not busca.trechos
            rodada.rasas += len(acordaos) < k
            rodada.reintroduzidas += busca.tentativas > 1
            rodada.pos_acordao.append(metricas.posicao(acordaos, {caso.acordao_id}))
            rodada.pos_trecho.append(_acerto_de_trecho(busca.trechos, caso))

            if indice:
                anterior = referencia[ordem - 1]
                rodada.sobreposicao.append(
                    metricas.sobreposicao(anterior, acordaos[:k])
                )
                antes = caso.acordao_id in anterior
                agora = caso.acordao_id in acordaos[:k]
                rodada.perdidas += antes and not agora
                rodada.ganhas += agora and not antes

            if not silencioso and ordem % 25 == 0:
                print(f"    [{config.rotulo}] {ordem}/{len(casos)} consultas, "
                      f"{sum(rodada.latencias):,.0f}s...", flush=True)

        if not indice:
            referencia = listas
        rodadas.append(rodada)
    return rodadas


def anos_dos_candidatos(conn, consulta: str, versao: str, teto: int) -> list[tuple]:
    """Em que anos caem os candidatos que o teto deixa passar.

    É o diagnóstico que transforma "o teto derruba o recall" em *por que*: o
    `LIMIT` interrompe uma varredura em ordem de bloco, e os blocos estão em
    ordem de carga — que é por ano. O número que sai daqui não é um detalhe de
    implementação, é a descrição do que a busca passa a enxergar.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH candidatos AS MATERIALIZED (
              SELECT c.acordao_id FROM acordao_chunks c
               WHERE c.versao_pipeline = %(versao)s
                 AND c.tsv @@ %(consulta)s::tsquery
               LIMIT %(teto)s
            )
            SELECT a.ano_acordao, count(*)
              FROM candidatos c JOIN acordaos a ON a.id = c.acordao_id
             GROUP BY 1 ORDER BY 1
            """,
            {"versao": versao, "consulta": consulta, "teto": teto},
        )
        return cur.fetchall()


def relatorio_sondagem(
    conn,
    rodadas: Sequence[Rodada],
    casos: Sequence[Caso],
    versao: str,
    k: int = K,
    profundidade: int = PROFUNDIDADE,
    ano_inicial: int | None = None,
    anos: Sequence[tuple] = (),
) -> str:
    from .avaliacao import procedencia, arquivo_carregado
    from .download import caminho_de

    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    url = arquivo_carregado(conn)
    proc = (procedencia(conn, url, caminho_de(url)) or {}) if url else {}
    dados = estatisticas_df(conn, versao, LIMIAR_DF)

    linhas = [
        "=" * 100,
        f"FASE 2 · ETAPA 3 — COMO LIMITAR OS CANDIDATOS DA PERNA LEXICAL (P-5)"
        f"  {datetime.now():%Y-%m-%d %H:%M}",
        "=" * 100,
        "",
        "Configuração",
        f"  versão do chunking .. {versao}",
        f"  chunks .............. {dados.get('chunks_agora') or 0:,}",
        f"  lexema_df ........... {dados.get('lexemas') or 0:,} lexemas, "
        f"calculada em {dados.get('atualizado_em') or '—'}",
        f"  profundidade ........ {profundidade} trechos por consulta",
        f"  recall medido em .... k = {k}",
        f"  consultas ........... {len(casos)} teses do recorte {limite}+, "
        "sorteadas por md5(chave), todas com gold de trecho",
        f"  gabarito ............ sha256 {str(proc.get('hash_arquivo', '?'))[:16]}…, "
        f"baixado em {proc.get('baixado_em', '?')}",
        "",
        "Mesma amostra em todas as linhas. A primeira é a referência: P-5 como",
        "escrito no plano, sem teto. As duas seguintes acrescentam o teto de §2.4;",
        "as últimas trocam o teto por uma seleção de termos mais estreita.",
        "",
        f"  {'teto':>5} {'limiar':>6} {'trm':>3} | {'candidatos':>10} {'no teto':>7}"
        f" | {'mediana':>8} {'p90':>8} {'p95':>8} {'pior':>8}"
        f" | {'r@1':>6} {'r@5':>6} {'r@' + str(k):>6} {'MRR':>6} {'trecho':>7}"
        f" | {'perdeu':>6} {'ganhou':>6} {'z':>5} {'igual':>6}",
    ]
    for indice, r in enumerate(rodadas):
        sobrep = (100 * sum(r.sobreposicao) / len(r.sobreposicao)
                  if r.sobreposicao else 100.0)
        linhas.append(
            f"  {r.config.rotulo} |"
            f" {metricas.percentil(r.candidatos, 0.5):>10,.0f}"
            f" {100 * r.no_teto / max(r.consultas, 1):>6.0f}% |"
            f" {metricas.percentil(r.latencias, 0.5):>7.2f}s"
            f" {metricas.percentil(r.latencias, 0.9):>7.2f}s"
            f" {metricas.percentil(r.latencias, 0.95):>7.2f}s"
            f" {metricas.percentil(r.latencias, 1.0):>7.2f}s |"
            f" {100 * metricas.recall(r.pos_acordao, 1):>5.1f}%"
            f" {100 * metricas.recall(r.pos_acordao, 5):>5.1f}%"
            f" {100 * metricas.recall(r.pos_acordao, k):>5.1f}%"
            f" {metricas.mrr(r.pos_acordao):>6.3f}"
            f" {100 * metricas.recall(r.pos_trecho, k):>6.1f}% |"
            f" {'—' if not indice else r.perdidas:>6}"
            f" {'—' if not indice else r.ganhas:>6}"
            f" {'—' if not indice else f'{metricas.mcnemar(r.perdidas, r.ganhas):.1f}':>5}"
            f" {'—' if not indice else f'{sobrep:.0f}%':>6}"
        )

    linhas += [
        "",
        "  trm ......... termos por consulta; limiar é o df acima do qual o lexema",
        "                é descartado (5% = 61.222 chunks; 100% = sem limiar)",
        "  p95 ......... é o número que P-5 usa como gatilho: acima de 300 ms, a",
        "                contingência declarada é trocar por uma extensão de BM25",
        "  candidatos .. mediana do conjunto que chega ao ranqueamento",
        "  no teto ..... % das consultas em que o teto pegou; onde ele não pega, o",
        "                resultado é idêntico ao da referência por construção",
        f"  r@k ......... o acórdão de origem está entre os {k} primeiros distintos",
        f"  trecho ...... algum chunk que encosta numa faixa de ouro (P-8) está",
        f"                entre os {k} primeiros trechos",
        f"  perdeu ...... consultas que tinham o acórdão certo no top-{k} da",
        "                referência e deixaram de ter; ganhou é o contrário",
        "  z ........... McNemar sobre essas duas colunas, que são as consultas em",
        "                que as duas configurações discordam. |z| > 2 é diferença",
        "                que não se explica pelo sorteio da amostra; abaixo disso as",
        "                duas empataram, e a escolha entre elas é por latência",
        f"  igual ....... sobreposição média do top-{k} de acórdãos com a referência",
        "",
    ]

    if anos:
        total = sum(n for _, n in anos) or 1
        linhas += [
            "Por que o teto custa recall — em que anos caem os candidatos que ele",
            "deixa passar, numa consulta qualquer da amostra:",
        ]
        for ano, n in anos:
            linhas.append(f"  {ano}  {n:>8,}  {100 * n / total:>5.1f}%")
        linhas += [
            "  O `LIMIT` interrompe uma varredura em ordem de bloco, e os blocos",
            "  estão em ordem de carga, que é por ano. O teto não amostra o corpus:",
            "  ele o recorta, sem dizer onde.",
            "",
        ]

    rasas = [r for r in rodadas if r.rasas]
    if rasas:
        linhas += [f"Consultas rasas — menos de {k} acórdãos distintos em "
                   f"{profundidade} trechos:"]
        for r in rasas:
            linhas.append(f"  {r.config.rotulo}: {r.rasas}")
        linhas.append("")

    reintroduzidas = [r for r in rodadas if r.reintroduzidas or r.vazias]
    if reintroduzidas:
        linhas += ["Reintrodução de termos (P-5, passo 6) — consultas que a primeira",
                   "seleção não casou, e as que ficaram vazias mesmo assim:"]
        for r in reintroduzidas:
            linhas.append(f"  {r.config.rotulo}: {r.reintroduzidas} reintroduzidas, "
                          f"{r.vazias} vazias")
        linhas.append("")

    referencia = rodadas[0]
    if referencia.candidatos:
        ordenados = sorted(referencia.candidatos)
        linhas += [
            "Candidatos por consulta na referência — é o tamanho do que se corta",
            f"  mínimo ....... {ordenados[0]:,}",
            f"  mediana ...... {metricas.percentil(ordenados, 0.5):,.0f}",
            f"  p90 .......... {metricas.percentil(ordenados, 0.9):,.0f}",
            f"  máximo ....... {ordenados[-1]:,}",
            "",
        ]
    return "\n".join(linhas)

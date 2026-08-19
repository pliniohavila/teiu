"""`EXPLAIN ANALYZE` das combinações de filtro — etapa 9, o que P-7 deixou para medir.

P-7 fecha com três frases em suspenso, e as três são perguntas sobre o planner
deste corpus, não sobre SQL em geral:

1. **qual amarração** — `IN`, `EXISTS` ou `JOIN` — o Postgres prefere, e se
   prefere a mesma em todas as seletividades;
2. **quando ignorar os índices compensa**: "se o filtro for seletivo o bastante,
   o caminho mais rápido é varrer os chunks daquele conjunto de acórdãos";
3. **se vale desnormalizar `data_sessao` e `colegiado`** para `acordao_chunks`,
   "ao custo de ~15 MB e de reescrever a tabela" — e a disciplina declarada é
   medir primeiro.

Este módulo é a medição das três, em quatro blocos que respondem uma pergunta
cada. Não é uma varredura de grade: cada bloco fixa tudo menos um eixo, porque
189 combinações misturadas não respondem nenhuma das três.

| bloco | eixo | responde |
|---|---|---|
| A · amarração | `semi` × `exists` × `junta` | a pergunta 1 |
| B · o erro de P-7 | filtro dentro × depois do `LIMIT` | o tamanho do estrago |
| C · varredura iterativa | `off` × `relaxed_order` × `strict_order` | o preço do filtro no HNSW |
| D · desnormalização | `secao` × datas de mesma seletividade | a pergunta 3, direto |

**O bloco D é o que dá à pergunta 3 uma resposta e não uma estimativa.** `secao`
já está desnormalizado em `acordao_chunks` desde a Fase 1: filtrar por ele é
exatamente a consulta que os outros seis filtros *teriam* se a desnormalização
fosse feita. Basta então comparar um filtro de `secao` com um filtro de data
**da mesma seletividade em chunks** — não em acórdãos, que é outro
denominador —, e a diferença entre os dois é o preço do join, medido em vez de
inferido. O plano também é lido pelo lado de dentro, somando o tempo da subárvore
de `acordaos`; as duas contas têm de concordar, e quando não concordam é o
relatório que diz isso.

**A primeira execução de cada consulta é anotada, e não descartada.** Com
`shared_buffers` de 128 MB contra 5.897 MB de `acordao_chunks` (§14), a
diferença entre frio e quente neste banco é de **3.282 ms para 163 ms** na mesma
consulta. Medir só o quente descreveria um sistema com o corpus todo em RAM, que
não é este; medir só o frio descreveria uma API que nunca recebeu duas buscas
seguidas, que também não é. As duas colunas ficam.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Sequence

from . import busca_lexical, busca_vetorial, chunking, config, embedding
from .filtros import ESTRATEGIAS, Filtros, amarrar, contar_acordaos

# Três consultas do domínio, não uma. Uma consulta só mediria o plano de uma
# seletividade lexical: "licitação deserta" casa 481 chunks e "sobrepreço em
# contrato" casa 21.891, e é entre esses dois extremos que o planner troca de
# ideia. São fixas de propósito — a etapa compara configurações, e sortear a
# consulta a cada execução tornaria duas rodadas incomparáveis.
CONSULTAS = (
    "sobrepreço em contrato de obra pública",
    "aposentadoria com proventos integrais e paridade",
    "licitação deserta e contratação direta por dispensa",
)

# Uma execução de aquecimento (anotada) e três medidas. Três porque a mediana de
# três já separa 40 ms de 160 ms, que é a ordem de grandeza que decide as
# perguntas deste módulo, e porque o custo aqui é multiplicado por ~80
# combinações.
REPETICOES = 3

K = 20


# ------------------------------------------------------------------ cenários

@dataclass(frozen=True)
class Cenario:
    """Um recorte, com a seletividade dele medida — não estimada.

    `fracao_chunks` é o denominador que importa: as duas pernas varrem chunks, e
    um filtro que deixa 1% dos acórdãos não deixa 1% dos chunks quando os
    acórdãos que ele deixa são os grandes.
    """

    nome: str
    filtros: Filtros
    acordaos: int = 0
    chunks: int = 0
    total_acordaos: int = 0
    total_chunks: int = 0
    nota: str = ""

    @property
    def fracao_acordaos(self) -> float:
        return self.acordaos / self.total_acordaos if self.total_acordaos else 0.0

    @property
    def fracao_chunks(self) -> float:
        return self.chunks / self.total_chunks if self.total_chunks else 0.0

    @property
    def so_no_chunk(self) -> bool:
        return self.filtros.sobre_chunk and not self.filtros.sobre_acordao


SQL_CHUNKS_DO_FILTRO = """
SELECT count(*) FROM acordao_chunks c
 {junta}
 WHERE c.versao_pipeline = %(versao)s{onde}
"""


def chunks_do_filtro(conn, filtros: Filtros, versao: str) -> int:
    """Quantos chunks o filtro deixa passar, sem consulta textual nenhuma.

    Custa uma varredura e roda uma vez por cenário. Sem este número o bloco D
    não existe: parear `secao = 'VOTO'` com um intervalo de datas exige saber
    que os dois deixam a mesma fatia do corpus, e "mesma fatia" só é verificável
    aqui.
    """
    amarra = amarrar(filtros, "semi")
    sql = SQL_CHUNKS_DO_FILTRO.format(junta=amarra.junta, onde=amarra.onde)
    with conn.cursor() as cur:
        cur.execute(sql, {"versao": versao, **amarra.params})
        return cur.fetchone()[0]


SQL_CORTE_EQUIVALENTE = """
WITH por_mes AS (
  SELECT date_trunc('month', a.data_sessao)::date AS mes, count(*) AS chunks
    FROM acordao_chunks c
    JOIN acordaos a ON a.id = c.acordao_id
   WHERE c.versao_pipeline = %(versao)s AND a.data_sessao IS NOT NULL
   GROUP BY 1
), acumulado AS (
  SELECT mes, chunks,
         sum(chunks) OVER (ORDER BY mes DESC) AS ate_aqui,
         sum(chunks) OVER () AS total
    FROM por_mes
)
SELECT mes, ate_aqui::float8 / total
  FROM acumulado
 ORDER BY abs(ate_aqui::float8 / total - %(alvo)s)
 LIMIT 1
"""


def corte_equivalente(conn, alvo: float, versao: str):
    """A data a partir da qual o corpus tem, em chunks, a fatia `alvo`.

    O par do bloco D. Escolher o corte por contagem de **acórdãos** daria dois
    filtros que parecem equivalentes e varrem quantidades diferentes de chunk —
    e a diferença medida seria o desequilíbrio, não o join.
    """
    with conn.cursor() as cur:
        cur.execute(SQL_CORTE_EQUIVALENTE, {"versao": versao, "alvo": alvo})
        linha = cur.fetchone()
    return (linha[0], linha[1]) if linha else (None, 0.0)


def _valores(conn):
    """Os valores reais que os cenários usam — o relator mais frequente, o
    processo com mais acórdãos, o colegiado mais estreito.

    Vêm do corpus e não de constantes porque um cenário escrito à mão que não
    casa nada mede o plano de um conjunto vazio, e o Postgres tem plano especial
    para isso. Se o corpus mudar, os cenários mudam junto e o relatório carimba
    quais foram."""
    with conn.cursor() as cur:
        cur.execute("SELECT processo FROM acordaos WHERE processo IS NOT NULL"
                    " GROUP BY processo ORDER BY count(*) DESC, processo LIMIT 1")
        processo = cur.fetchone()[0]
        cur.execute("SELECT relator FROM acordaos WHERE relator IS NOT NULL"
                    " GROUP BY relator ORDER BY count(*) DESC, relator LIMIT 1")
        relator = cur.fetchone()[0]
        cur.execute("SELECT max(data_sessao) FROM acordaos")
        ultima = cur.fetchone()[0]
    return processo, relator, ultima


def cenarios(conn, versao: str) -> list[Cenario]:
    """A escada de seletividade, do mais estreito ao mais largo, medida.

    Sete degraus, e os dois últimos existem para o bloco D: `secao = 'VOTO'`
    filtra sem sair de `acordao_chunks`, e o corte de data ao lado dele foi
    escolhido para deixar **a mesma fatia de chunks**.
    """
    processo, relator, ultima = _valores(conn)
    ano = ultima.year
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM acordaos")
        total_acordaos = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM acordao_chunks WHERE versao_pipeline = %s",
                    (versao,))
        total_chunks = cur.fetchone()[0]

    voto = Filtros(secao=("VOTO",))
    fatia_voto = chunks_do_filtro(conn, voto, versao) / total_chunks
    corte, fatia_corte = corte_equivalente(conn, fatia_voto, versao)

    crus = [
        ("um processo", Filtros(processo=processo),
         "o caso de JUR02: o filtro mais estreito que existe"),
        ("relator num ano", Filtros(relator=relator, de=date(ano, 1, 1), ate=ultima),
         "trigram mais intervalo — duas restrições de índices diferentes"),
        ("colegiado num mês", Filtros(colegiado=("Plenário",),
                                      de=date(ano, ultima.month, 1), ate=ultima),
         "o índice composto (colegiado, data_sessao) da Fase 0"),
        ("colegiado num ano", Filtros(colegiado=("Plenário",),
                                      de=date(ano, 1, 1), ate=ultima),
         "o ponto em que o HNSW ainda é usado **e** o filtro morde"),
        ("um colegiado inteiro", Filtros(colegiado=("Plenário",)),
         "13,1% dos acórdãos, sem recorte de data"),
        ("dois anos", Filtros(de=date(ano - 1, 1, 1), ate=ultima),
         "JUR03 no uso típico"),
        ("só a seção VOTO", voto,
         "**sem junção nenhuma** — já desnormalizado desde a Fase 1"),
        (f"datas equivalentes ao VOTO (≥ {corte})",
         Filtros(de=corte) if corte else Filtros(),
         f"mesma fatia de chunks do VOTO ({fatia_corte:.1%}), com junção — o par do bloco D"),
    ]

    saida = []
    for nome, filtros, nota in crus:
        saida.append(Cenario(
            nome=nome, filtros=filtros,
            acordaos=contar_acordaos(conn, filtros),
            chunks=chunks_do_filtro(conn, filtros, versao),
            total_acordaos=total_acordaos, total_chunks=total_chunks, nota=nota,
        ))
    return saida


# ------------------------------------------------------------ leitura do plano

ABREVIACOES = {
    "Seq Scan": "seq", "Index Scan": "idx", "Index Only Scan": "idxonly",
    "Bitmap Index Scan": "bmi", "Bitmap Heap Scan": "bmh",
    "Nested Loop": "nl", "Hash Join": "hash", "Merge Join": "merge",
    "Hash": "", "Materialize": "", "Sort": "", "Aggregate": "",
    "Gather": "", "Gather Merge": "", "Memoize": "memo",
}


def _nos(plano: dict):
    """Todos os nós do plano, do topo para as folhas, em ordem de leitura."""
    yield plano
    for filho in plano.get("Plans", []) or []:
        yield from _nos(filho)


def caminho(plano: dict) -> str:
    """O plano em uma linha: só os nós que decidem alguma coisa.

    Nós de plumbing — `Hash`, `Sort`, `Materialize` — saem, porque o que a etapa
    9 compara é *por onde a linha entrou*: se o GIN respondeu ao `@@`, se o HNSW
    respondeu ao `<=>`, se `acordaos` entrou por índice ou por varredura, e que
    junção costurou os dois.
    """
    partes = []
    for no in _nos(plano):
        tipo = no.get("Node Type", "")
        abrev = ABREVIACOES.get(tipo, tipo.lower())
        if not abrev:
            continue
        alvo = no.get("Index Name") or no.get("Relation Name") or ""
        junta = no.get("Join Type", "")
        if junta and junta != "Inner":
            abrev += f"[{junta.lower()}]"
        partes.append(f"{abrev} {alvo}".strip())
    return " · ".join(partes)


def _tempo(no: dict) -> float:
    """O tempo **inclusivo** deste nó, em ms. O `EXPLAIN` dá a média por laço; o
    total é ela vezes o número de laços, e esquecer isso subestima em 100× um
    nó dentro de um `Nested Loop`."""
    return no.get("Actual Total Time", 0.0) * max(no.get("Actual Loops", 1), 1)


def tempo_em(plano: dict, relacao: str) -> float:
    """Quanto tempo o plano gastou nos nós que leem `relacao`, sem contar duas
    vezes um nó que já está dentro de outro contado.

    É o número que dá o **teto** do que desnormalizar economizaria: o que a
    coluna copiada apaga é a leitura de `acordaos`. O que ela não apaga — a
    tabela de chunks ficar mais larga e caber menos em `shared_buffers` — não
    aparece aqui, e por isso o relatório trata este número como teto e não como
    previsão.
    """
    total, dentro = 0.0, []

    # Só `Relation Name`, nunca o nome do índice: no JSON do `EXPLAIN` todo nó
    # de índice já traz a relação dele, e casar por prefixo de nome faria
    # `acordao_chunks_pkey` contar como tempo de `acordaos` — o join sairia caro
    # exatamente no plano em que ele não existe.
    def visitar(no, sob_relacao: bool):
        e_dela = (no.get("Relation Name") or "") == relacao
        if e_dela and not sob_relacao:
            dentro.append(_tempo(no))
        for filho in no.get("Plans", []) or []:
            visitar(filho, sob_relacao or e_dela)

    visitar(plano, False)
    return sum(dentro)


def buffers(plano: dict) -> tuple[int, int]:
    """`(hit, read)` do plano inteiro — o nó de topo já acumula os filhos."""
    return (plano.get("Shared Hit Blocks", 0), plano.get("Shared Read Blocks", 0))


# --------------------------------------------------------------- a execução

@dataclass
class Medida:
    bloco: str
    cenario: str
    perna: str
    variante: str          # a estratégia, ou o modo iterativo
    consulta: str
    devolvidos: int = 0
    ms_frio: float = 0.0
    ms: float = 0.0         # mediana das repetições quentes
    ms_acordaos: float = 0.0
    caminho: str = ""
    hit: int = 0
    read: int = 0
    erro: str = ""

    @property
    def fracao_acordaos(self) -> float:
        return self.ms_acordaos / self.ms if self.ms else 0.0


def _cronometrar(conn, sql: str, params: dict, preparar=None,
                 repeticoes: int = REPETICOES):
    """Uma execução de aquecimento e `repeticoes` medidas. Devolve
    `(ms_frio, mediana, linhas_devolvidas)`.

    Sem instrumentação: `EXPLAIN ANALYZE` sai numa chamada à parte porque o
    contador dele custa, e o número que a fase orça (p50/p95 de §1.4) é o da
    consulta que a API vai rodar, não o da consulta medida por dentro.
    """
    tempos = []
    devolvidos = 0
    for i in range(repeticoes + 1):
        with conn.cursor() as cur:
            if preparar:
                preparar(cur)
            marca = time.monotonic()
            cur.execute(sql, params)
            linhas = cur.fetchall()
            tempos.append((time.monotonic() - marca) * 1000)
        devolvidos = len(linhas)
    return tempos[0], statistics.median(tempos[1:]), devolvidos


def _explicar(conn, sql: str, params: dict, preparar=None) -> dict:
    with conn.cursor() as cur:
        if preparar:
            preparar(cur)
        cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params)
        return cur.fetchone()[0][0]


def medir(conn, *, bloco: str, cenario: Cenario, perna: str, variante: str,
          consulta: str, sql: str, params: dict, preparar=None,
          repeticoes: int = REPETICOES) -> Medida:
    m = Medida(bloco=bloco, cenario=cenario.nome, perna=perna, variante=variante,
               consulta=consulta)
    try:
        m.ms_frio, m.ms, m.devolvidos = _cronometrar(
            conn, sql, params, preparar, repeticoes)
        explicado = _explicar(conn, sql, params, preparar)
        plano = explicado["Plan"]
        m.caminho = caminho(plano)
        m.ms_acordaos = tempo_em(plano, "acordaos")
        m.hit, m.read = buffers(plano)
    except Exception as exc:            # noqa: BLE001 — o relatório registra e segue
        conn.rollback()
        m.erro = f"{type(exc).__name__}: {exc}"[:200]
    return m


# ------------------------------------------------------------------ os blocos

@dataclass
class Rodada:
    """O resultado inteiro da etapa 9, com o que carimba a procedência dele."""

    versao: str = ""
    variante: str = ""
    indice: str | None = None
    ef_search: int = busca_vetorial.EF_SEARCH
    k: int = K
    repeticoes: int = REPETICOES
    consultas: tuple = CONSULTAS
    quando: str = ""
    shared_buffers: str = ""
    cenarios: list = field(default_factory=list)
    medidas: list = field(default_factory=list)
    puladas: list = field(default_factory=list)
    segundos: float = 0.0

    def de(self, **filtro) -> list:
        return [m for m in self.medidas
                if all(getattr(m, campo) == valor for campo, valor in filtro.items())
                and not m.erro]

    def mediana(self, **filtro) -> float:
        valores = [m.ms for m in self.de(**filtro)]
        return statistics.median(valores) if valores else 0.0


def _lexical(conn, cenario, consulta, estrategia, versao, k, termos, total_chunks):
    """A perna lexical montada como `busca_lexical.buscar` a montaria.

    A seleção de termos roda aqui, e não uma vez por consulta, porque ela é
    barata e porque o `tsquery` **não** depende do filtro — o que garante que as
    quatro amarrações estão explicando a mesma consulta textual, e que a
    diferença entre elas é só a amarração.
    """
    seleccao = busca_lexical.selecionar(
        busca_lexical.lexemas_da_consulta(conn, consulta, versao),
        total_chunks, busca_lexical.LIMIAR_DF, termos,
    )
    tsquery = busca_lexical.montar_tsquery(seleccao.lexemas)
    return busca_lexical.montar(
        versao, tsquery, teto=busca_lexical.TETO, k=k,
        filtros=cenario.filtros, estrategia=estrategia,
    )


def _vetorial(cenario, vetor, variante, k, estrategia):
    return busca_vetorial.montar(
        variante, vetor, k=k, filtros=cenario.filtros, estrategia=estrategia)


def _preparador(ef_search: int, modo: str = ""):
    def preparar(cur):
        busca_vetorial.preparar(cur, ef_search=ef_search, iterative_scan=modo)
    return preparar


def rodar(conn, *, versao: str | None = None, variante=None, embeddador=None,
          consultas: Sequence[str] = CONSULTAS, k: int = K,
          ef_search: int = busca_vetorial.EF_SEARCH,
          repeticoes: int = REPETICOES, progresso=None) -> Rodada:
    """Os quatro blocos, na ordem em que o relatório os lê."""
    inicio = time.monotonic()
    versao = versao or chunking.versao()
    variante = variante or embedding.Variante(config.MODELO_EMBEDDING, versao, True)
    fala = progresso or (lambda *_: None)

    rodada = Rodada(
        versao=versao, variante=variante.rotulo, k=k, ef_search=ef_search,
        repeticoes=repeticoes, consultas=tuple(consultas),
        quando=datetime.now().strftime("%Y-%m-%d %H:%M"),
        indice=busca_vetorial.existe_indice(conn, variante),
    )
    with conn.cursor() as cur:
        cur.execute("SHOW shared_buffers")
        rodada.shared_buffers = cur.fetchone()[0]

    fala("medindo a seletividade dos cenários...")
    rodada.cenarios = cenarios(conn, versao)
    total_chunks = busca_lexical.total_chunks_da_df(conn, versao)

    vetores = {}
    if embeddador is not None:
        for consulta in consultas:
            vetores[consulta] = embeddador.consulta(consulta)
    else:
        rodada.puladas.append(
            "perna vetorial inteira — sem embeddador não há vetor de consulta, e "
            "os blocos A(vetorial), B(vetorial) e C não rodaram")

    efetivo = busca_vetorial.ef_efetivo(ef_search, k)

    def lexical(bloco, cenario, consulta, estrategia, rotulo):
        sql, params = _lexical(conn, cenario, consulta, estrategia, versao, k,
                               busca_lexical.TERMOS, total_chunks)
        return medir(conn, bloco=bloco, cenario=cenario, perna="lexical",
                     variante=rotulo, consulta=consulta, sql=sql, params=params,
                     repeticoes=repeticoes)

    def vetorial(bloco, cenario, consulta, estrategia, modo, rotulo):
        if consulta not in vetores:
            return None
        sql, params = _vetorial(cenario, vetores[consulta], variante, k, estrategia)
        return medir(conn, bloco=bloco, cenario=cenario, perna="vetorial",
                     variante=rotulo, consulta=consulta, sql=sql, params=params,
                     preparar=_preparador(efetivo, modo), repeticoes=repeticoes)

    def guardar(m):
        if m is not None:
            rodada.medidas.append(m)

    # A linha de base: as duas pernas sem filtro nenhum, que é a régua contra a
    # qual todo custo deste relatório é lido.
    totais = (rodada.cenarios[0].total_acordaos, rodada.cenarios[0].total_chunks) \
        if rodada.cenarios else (0, 0)
    sem = Cenario(nome="sem filtro", filtros=Filtros(),
                  acordaos=totais[0], chunks=totais[1],
                  total_acordaos=totais[0], total_chunks=totais[1],
                  nota="a régua — o corpus inteiro")
    rodada.cenarios.insert(0, sem)
    fala("linha de base — as duas pernas sem filtro")
    for consulta in consultas:
        guardar(lexical("base", sem, consulta, "semi", "sem filtro"))
        guardar(vetorial("base", sem, consulta, "semi", "", "sem filtro"))

    com_junta = [c for c in rodada.cenarios if c.filtros.sobre_acordao]

    # ---- bloco A: qual amarração
    for cenario in com_junta:
        fala(f"bloco A · amarração · {cenario.nome}")
        for estrategia in ESTRATEGIAS:
            for consulta in consultas:
                guardar(lexical("A", cenario, consulta, estrategia, estrategia))
                guardar(vetorial("A", cenario, consulta, estrategia,
                                 busca_vetorial.ITERATIVE_SCAN, estrategia))

    # ---- bloco B: o erro de P-7, medido
    for cenario in com_junta:
        fala(f"bloco B · filtro depois do LIMIT · {cenario.nome}")
        for consulta in consultas:
            guardar(lexical("B", cenario, consulta, "pos", "pos"))
            guardar(vetorial("B", cenario, consulta, "pos", "", "pos"))

    # ---- bloco C: o modo iterativo do HNSW
    for cenario in com_junta:
        fala(f"bloco C · iterative_scan · {cenario.nome}")
        for modo in busca_vetorial.MODOS_ITERATIVOS:
            for consulta in consultas:
                guardar(vetorial("C", cenario, consulta, "semi", modo, modo))

    # ---- bloco D: o par de mesma seletividade
    pares = [c for c in rodada.cenarios if c.so_no_chunk or "equivalentes" in c.nome]
    if len(pares) < 2:
        rodada.puladas.append(
            "bloco D — não foi possível montar o par de mesma seletividade")
    for cenario in pares:
        fala(f"bloco D · desnormalização · {cenario.nome}")
        for consulta in consultas:
            guardar(lexical("D", cenario, consulta, "semi", "semi"))
            guardar(vetorial("D", cenario, consulta, "semi",
                             busca_vetorial.ITERATIVE_SCAN, "semi"))

    rodada.segundos = time.monotonic() - inicio
    return rodada


# ------------------------------------------------------------------ relatório

def _tabela(colunas: Sequence[str], linhas: Sequence[Sequence],
            direita: Sequence[int] = ()) -> str:
    corpo = [[str(v) for v in linha] for linha in linhas]
    larg = [len(c) for c in colunas]
    for linha in corpo:
        for i, valor in enumerate(linha):
            larg[i] = max(larg[i], len(valor))

    def formatar(celulas):
        return "  ".join(
            (c.rjust(larg[i]) if i in direita else c.ljust(larg[i]))
            for i, c in enumerate(celulas)
        ).rstrip()

    saida = [formatar(colunas), "-" * (sum(larg) + 2 * (len(colunas) - 1))]
    saida += [formatar(l) for l in corpo]
    return "\n".join(saida)


def _ms(valor: float) -> str:
    return f"{valor:,.1f}".replace(",", ".") if valor else "—"


def _caminho_dominante(rodada: Rodada, **filtro) -> str:
    """O plano que mais apareceu nesta fatia. As três consultas podem cair em
    planos diferentes — é justamente o que se quer ver —, e a coluna do resumo
    mostra o mais frequente, com um `+n` quando houve mais de um."""
    caminhos = [m.caminho for m in rodada.de(**filtro) if m.caminho]
    if not caminhos:
        return "—"
    distintos = {}
    for c in caminhos:
        distintos[c] = distintos.get(c, 0) + 1
    melhor = max(distintos, key=lambda c: distintos[c])
    extra = len(distintos) - 1
    return melhor + (f"   (+{extra} outro{'s' if extra > 1 else ''})" if extra else "")


def veredito_desnormalizar(rodada: Rodada) -> tuple[str, list[str]]:
    """A decisão da pergunta 3 de P-7, calculada dos números e não escrita à mão.

    Duas contas independentes, e elas têm de concordar:

    * **por dentro do plano** — quanto do tempo mediano de uma consulta filtrada
      está nos nós que leem `acordaos`. É o teto do que a coluna copiada
      apagaria;
    * **pelo par de mesma seletividade** (bloco D) — a diferença entre filtrar
      por `secao`, que não junta, e filtrar por data com a mesma fatia de
      chunks, que junta.

    O gatilho declarado: desnormalizar só se o join custar **mais de 20%** do
    tempo mediano da consulta filtrada *e* o par do bloco D confirmar a
    diferença. Vinte por cento porque abaixo disso a reescrita de 5.897 MB de
    `acordao_chunks` compra menos do que o ruído entre execução fria e quente
    deste mesmo banco — o que faria a otimização ser invisível no uso real.
    """
    linhas = []
    relativa = 0.0
    com_junta = [m for m in rodada.medidas
                 if not m.erro and m.bloco in ("A", "D") and m.variante == "semi"
                 and m.ms_acordaos > 0]
    fracoes = [m.fracao_acordaos for m in com_junta]
    fracao = statistics.median(fracoes) if fracoes else 0.0
    linhas.append(
        f"por dentro do plano: a subárvore de `acordaos` responde por "
        f"{fracao:.1%} do tempo mediano das consultas com junção "
        f"({len(com_junta)} medidas)")

    voto = [m for m in rodada.de(bloco="D", perna="lexical")
            if "VOTO" in m.cenario]
    datas = [m for m in rodada.de(bloco="D", perna="lexical")
             if "equivalentes" in m.cenario]
    diferenca = None
    if voto and datas:
        a = statistics.median([m.ms for m in voto])
        b = statistics.median([m.ms for m in datas])
        diferenca = b - a
        relativa = diferenca / b if b else 0.0
        linhas.append(
            f"par de mesma seletividade: sem junção {_ms(a)} ms, "
            f"com junção {_ms(b)} ms — o join custa {_ms(abs(diferenca))} ms, "
            f"{abs(relativa):.1%} da consulta"
            + ("" if diferenca > 0 else " (e com o sinal invertido: a versão com "
               "junção saiu mais rápida, ou seja, a diferença está no ruído)"))
    else:
        linhas.append("par de mesma seletividade: não medido")

    # A terceira conta, e ela decide quais das outras duas valem: o par do bloco
    # D é uma diferença entre **duas medidas de tempo**, e por isso carrega o
    # mesmo ruído de residência que a aferição mede. A fatia do plano não
    # carrega: ela é uma razão **dentro de uma única execução**, em que os dois
    # termos viveram o mesmo estado de cache. Quando a diferença do par cabe
    # dentro do piso de ruído, quem decide é o plano — e dizer isso é o que
    # impede o veredito de trocar de lado entre duas rodadas do mesmo comando.
    ruido = aferir_ruido(rodada)
    piso = max((float(l[3].rstrip("×")) for l in ruido), default=1.0)
    dentro_do_ruido = (diferenca is None
                       or (1 + abs(relativa)) < piso)
    linhas.append(
        f"piso de ruído da rodada: {piso:.1f}× — a diferença do par "
        + ("**cabe dentro dele**, e por isso não decide; quem decide é a fatia "
           "do plano, que é razão dentro de uma execução só"
           if dentro_do_ruido else
           "**está acima dele**, e as duas contas se sustentam"))

    passou = (fracao > 0.20 and not dentro_do_ruido
              and diferenca is not None and diferenca > 0 and relativa > 0.20)
    if passou:
        decisao = ("DESNORMALIZAR: o gatilho de 20% foi ultrapassado nas duas "
                   "contas, e a diferença do par está acima do ruído. Ver P-7.")
    elif fracao > 0.20:
        decisao = ("INCONCLUSIVO: o plano acusa mais de 20% em `acordaos` e o par "
                   "não confirma acima do ruído. Não se reescreve 5.897 MB com "
                   "duas contas que discordam — remeça com mais repetições.")
    else:
        decisao = ("NÃO DESNORMALIZAR: a subárvore de `acordaos` custa "
                   f"{fracao:.1%} do plano, contra o gatilho de 20%. A disciplina "
                   "de P-7 e de D-016 é medir primeiro, e a medição não pediu.")
    return decisao, linhas


def saliencias(rodada: Rodada) -> list[str]:
    """As três coisas que a matriz mostra e que uma tabela grande esconde.

    Um relatório de ~80 combinações tem um problema de leitura: o pior caso, que
    é o que dimensiona o orçamento de latência da fase, aparece como uma célula
    entre cinquenta. Estas linhas saem dos mesmos números das tabelas — não é um
    resumo escrito à mão que pode envelhecer separado delas.
    """
    saida = []
    for perna in ("lexical", "vetorial"):
        base = rodada.mediana(bloco="base", cenario="sem filtro", perna=perna)
        piores = [(c.nome, rodada.mediana(bloco="A", cenario=c.nome, perna=perna,
                                          variante="semi"))
                  for c in rodada.cenarios if c.filtros.sobre_acordao]
        piores = [(nome, ms) for nome, ms in piores if ms]
        if not piores or not base:
            continue
        nome, ms = max(piores, key=lambda par: par[1])
        saida.append(
            f"perna {perna}: o filtro custa no pior caso {_ms(ms)} ms contra "
            f"{_ms(base)} ms sem filtro — {ms / base:.1f}× —, e o pior caso é "
            f"'{nome}'")

    # Onde o planner largou o HNSW por conta própria: é a frase de P-7 sobre
    # ignorar os índices, e ela ou aconteceu ou não.
    largou = []
    for c in rodada.cenarios:
        if not c.filtros.sobre_acordao:
            continue
        cam = _caminho_dominante(rodada, bloco="A", cenario=c.nome,
                                 perna="vetorial", variante="semi")
        if cam != "—" and "hnsw" not in cam:
            largou.append(c.nome)
    if largou:
        saida.append(
            "o planner largou o índice HNSW sozinho em: " + ", ".join(largou)
            + " — é a frase de P-7 sobre varrer o conjunto filtrado, acontecendo")
    else:
        saida.append("o planner usou o índice HNSW em todos os cenários filtrados")

    ruido = aferir_ruido(rodada)
    if ruido:
        pior = max(ruido, key=lambda linha: float(linha[3].rstrip("×")))
        saida.append(
            f"o piso de ruído desta rodada é {pior[3]} (mesma consulta, mesma "
            f"configuração, medida duas vezes, em '{pior[0]}') — diferenças "
            f"menores que isso nas tabelas não são diferenças")

    # Onde `iterative_scan = off` devolveria menos que k.
    furados = []
    for c in rodada.cenarios:
        medidas = rodada.de(bloco="C", cenario=c.nome, variante="off")
        if medidas:
            menor = min(m.devolvidos for m in medidas)
            if menor < rodada.k:
                furados.append(f"{c.nome} ({menor} de {rodada.k})")
    if furados:
        saida.append(
            "com `iterative_scan = off` o índice devolveria menos que k em: "
            + ", ".join(furados) + " — é o que `relaxed_order` compra")
    return saida


def aferir_ruido(rodada: Rodada) -> list:
    """O piso de ruído da própria matriz, medido pela matriz.

    O bloco A com `semi` e o bloco C com `relaxed_order` são **a mesma consulta
    com a mesma configuração** — a única diferença é que rodaram em momentos
    diferentes da rodada. Comparar as duas não custa medição nenhuma e diz
    quanto desta tabela é sinal: uma diferença de 5% entre duas colunas do bloco
    A não quer dizer nada se as duas medidas da *mesma* coisa diferem em 2×.

    Não é um detalhe de método neste banco. Com `shared_buffers` de 128 MB
    contra 5.897 MB de chunks e 1.331 MB de índice, o que muda entre uma medida
    e outra não é o trabalho — é quanto dele estava em memória. As colunas de
    blocos ficam ao lado justamente para mostrar isso: quando o total (`hit` +
    `read`) é o mesmo e o tempo não é, a diferença é residência, não plano.
    """
    saida = []
    for c in rodada.cenarios:
        if not c.filtros.sobre_acordao:
            continue
        a = rodada.de(bloco="A", cenario=c.nome, perna="vetorial", variante="semi")
        b = rodada.de(bloco="C", cenario=c.nome, variante="relaxed_order")
        if not (a and b):
            continue
        ma = statistics.median([m.ms for m in a])
        mb = statistics.median([m.ms for m in b])
        blocos_a = sum(m.hit + m.read for m in a)
        blocos_b = sum(m.hit + m.read for m in b)
        razao = max(ma, mb) / min(ma, mb) if min(ma, mb) else 0.0
        saida.append((c.nome, _ms(ma), _ms(mb), f"{razao:.1f}×",
                      f"{blocos_a:,}".replace(",", "."),
                      f"{blocos_b:,}".replace(",", "."),
                      "residência" if abs(blocos_a - blocos_b) <= 0.02 * max(blocos_a, 1)
                      else "trabalho"))
    return saida


def relatorio(rodada: Rodada) -> str:
    p: list[str] = [
        "=" * 78,
        f"FILTROS E PLANO DO POSTGRES — Fase 2, etapa 9 (P-7)    ({rodada.quando})",
        "=" * 78,
        "",
        "PROCEDÊNCIA",
        f"  Versão de chunking ........ {rodada.versao}",
        f"  Variante de embedding ..... {rodada.variante}",
        f"  Índice HNSW ............... {rodada.indice or 'AUSENTE — a perna vetorial varre'}",
        f"  ef_search · k ............. {rodada.ef_search} · {rodada.k}",
        f"  shared_buffers ............ {rodada.shared_buffers}",
        f"  Repetições por combinação . 1 fria (anotada) + {rodada.repeticoes} medidas, mediana",
        f"  Duração da rodada ......... {rodada.segundos / 60:,.1f} min",
        "  Consultas:",
    ]
    p += [f"    · {c}" for c in rodada.consultas]

    p += ["", "", "O QUE SALTA", ""]
    p += [f"  · {linha}" for linha in saliencias(rodada)]

    p += ["", "", "SELETIVIDADE DOS CENÁRIOS (medida, não estimada)", ""]
    p.append(_tabela(
        ("cenário", "acórdãos", "%", "chunks", "%", "o que é"),
        [(c.nome, f"{c.acordaos:,}".replace(",", "."),
          f"{c.fracao_acordaos:.1%}", f"{c.chunks:,}".replace(",", "."),
          f"{c.fracao_chunks:.1%}", c.nota) for c in rodada.cenarios],
        direita=(1, 2, 3, 4),
    ))

    # ---------------------------------------------------------------- bloco A
    p += ["", "", "-" * 78,
          "BLOCO A — qual amarração o planner prefere",
          "-" * 78,
          "",
          "Mediana em ms sobre as três consultas. `semi` é `IN (SELECT ...)`, que é",
          "o que P-7 escreve; `exists` é a correlacionada; `junta` é o JOIN explícito.",
          ""]
    for perna in ("lexical", "vetorial"):
        linhas = []
        for c in rodada.cenarios:
            if not c.filtros.sobre_acordao:
                continue
            valores = [rodada.mediana(bloco="A", cenario=c.nome, perna=perna,
                                      variante=e) for e in ESTRATEGIAS]
            if not any(valores):
                continue
            linhas.append((c.nome, *[_ms(v) for v in valores]))
        if not linhas:
            p += [f"perna {perna}: não medida", ""]
            continue
        base = rodada.mediana(bloco="base", cenario="sem filtro", perna=perna)
        p += [f"perna {perna}   (sem filtro: {_ms(base)} ms)", "",
              _tabela(("cenário", *ESTRATEGIAS), linhas, direita=(1, 2, 3)), ""]

    p += ["", "PLANOS ESCOLHIDOS (o mais frequente entre as três consultas)", ""]
    for perna in ("lexical", "vetorial"):
        for c in rodada.cenarios:
            if not c.filtros.sobre_acordao:
                continue
            cam = _caminho_dominante(rodada, bloco="A", cenario=c.nome,
                                     perna=perna, variante="semi")
            if cam == "—":
                continue
            p.append(f"  {perna:9} · {c.nome}")
            p.append(f"      {cam}")
    p.append("")

    # ---------------------------------------------------------------- bloco B
    p += ["", "-" * 78,
          "BLOCO B — o erro de P-7, medido",
          "-" * 78,
          "",
          f"Filtrar depois do LIMIT {rodada.k}. A coluna que importa não é o tempo, é",
          f"quantos dos {rodada.k} trechos sobram — e quanto mais seletivo o filtro,",
          "mais perto de zero. É o resultado vazio que P-7 existe para evitar.",
          ""]
    linhas = []
    for c in rodada.cenarios:
        if not c.filtros.sobre_acordao:
            continue
        linha = [c.nome, f"{c.fracao_acordaos:.1%}"]
        for perna in ("lexical", "vetorial"):
            certos = {m.consulta: m.devolvidos
                      for m in rodada.de(bloco="A", cenario=c.nome, perna=perna,
                                         variante="semi")}
            errados = {m.consulta: m.devolvidos
                       for m in rodada.de(bloco="B", cenario=c.nome, perna=perna)}
            comuns = [q for q in certos if q in errados]
            # Só conta como perda o que a amarração certa **achou**: quando o
            # recorte não tem o que a consulta pede, as duas devolvem zero, e ler
            # isso como "o erro de P-7" seria creditar ao erro um vazio que é do
            # corpus. É a diferença entre a página vazia por engano e a página
            # vazia por não haver.
            perderam = [q for q in comuns if errados[q] < certos[q]]
            achou = [q for q in comuns if certos[q] > 0]
            linha.append(f"{min((certos[q] for q in comuns), default=0)}"
                         if comuns else "—")
            linha.append(f"{min((errados[q] for q in comuns), default=0)}"
                         if comuns else "—")
            linha.append(f"{len(perderam)}/{len(achou)}" if achou else "—")
        linhas.append(tuple(linha))
    p.append(_tabela(
        ("cenário", "% acórdãos", "lex dentro", "lex depois", "lex perdeu",
         "vet dentro", "vet depois", "vet perdeu"),
        linhas, direita=(1, 2, 3, 4, 5, 6, 7)))
    p += ["",
          "  'dentro' e 'depois' são o **pior caso** entre as três consultas — o que",
          "  o usuário veria na página, não a média que esconde a página vazia.",
          "  'perdeu' é em quantas das consultas que a amarração certa respondeu a",
          "  errada devolveu menos: um vazio que é do corpus não conta contra P-7.",
          ""]

    # ---------------------------------------------------------------- bloco C
    p += ["", "-" * 78,
          "BLOCO C — hnsw.iterative_scan: o que ele compra e o que ele cobra",
          "-" * 78,
          "",
          "Mediana em ms, e quantos dos k vizinhos o índice conseguiu entregar já",
          "filtrados. `off` é o pgvector anterior à 0.8, e é a razão de P-7 pedir",
          "`relaxed_order` por escrito.",
          ""]
    linhas = []
    for c in rodada.cenarios:
        if not c.filtros.sobre_acordao:
            continue
        linha = [c.nome]
        vazio = True
        for modo in busca_vetorial.MODOS_ITERATIVOS:
            medidas = rodada.de(bloco="C", cenario=c.nome, variante=modo)
            if medidas:
                vazio = False
                linha.append(_ms(statistics.median([m.ms for m in medidas])))
                linha.append(str(min(m.devolvidos for m in medidas)))
            else:
                linha += ["—", "—"]
        if not vazio:
            linhas.append(tuple(linha))
    if linhas:
        p.append(_tabela(
            ("cenário", "off ms", "off n", "relaxed ms", "relaxed n",
             "strict ms", "strict n"),
            linhas, direita=(1, 2, 3, 4, 5, 6)))
    else:
        p.append("  não medido — a perna vetorial não rodou nesta execução")
    p.append("")

    # ----------------------------------------------------- aferição do ruído
    ruido = aferir_ruido(rodada)
    if ruido:
        p += ["", "-" * 78,
              "AFERIÇÃO DO RUÍDO — o que esta matriz consegue distinguir",
              "-" * 78,
              "",
              "Bloco A com `semi` e bloco C com `relaxed_order` são a MESMA consulta com",
              "a MESMA configuração, medidas em momentos diferentes da rodada. A razão",
              "entre elas é o piso: diferenças menores que isso, em qualquer tabela",
              "acima, não são diferenças. Quando o total de blocos bate e o tempo não,",
              "o que mudou foi a residência em shared_buffers, não o plano.",
              ""]
        p.append(_tabela(
            ("cenário", "bloco A", "bloco C", "razão", "blocos A", "blocos C",
             "a diferença é"),
            ruido, direita=(1, 2, 3, 4, 5)))
        p.append("")

    # ---------------------------------------------------------------- bloco D
    decisao, contas = veredito_desnormalizar(rodada)
    p += ["", "-" * 78,
          "BLOCO D — desnormalizar `data_sessao` e `colegiado` para acordao_chunks?",
          "-" * 78,
          "",
          "`secao` já está desnormalizado desde a Fase 1: filtrar por ele é a consulta",
          "que os outros seis filtros teriam se a desnormalização fosse feita. O par",
          "abaixo tem a MESMA fatia de chunks, e a diferença entre os dois é o join.",
          ""]
    linhas = []
    for c in rodada.cenarios:
        if not (c.so_no_chunk or "equivalentes" in c.nome):
            continue
        for perna in ("lexical", "vetorial"):
            medidas = rodada.de(bloco="D", cenario=c.nome, perna=perna)
            if not medidas:
                continue
            linhas.append((
                c.nome, perna, f"{c.fracao_chunks:.1%}",
                _ms(statistics.median([m.ms for m in medidas])),
                _ms(statistics.median([m.ms_frio for m in medidas])),
                "não" if c.so_no_chunk else "sim",
            ))
    if linhas:
        p.append(_tabela(
            ("cenário", "perna", "% chunks", "quente ms", "frio ms", "junta?"),
            linhas, direita=(2, 3, 4)))
    p += ["", "  As duas contas:", ""]
    p += [f"    · {linha}" for linha in contas]
    p += ["", f"  >>> {decisao}", ""]

    # ------------------------------------------------------------- o que faltou
    erros = [m for m in rodada.medidas if m.erro]
    if rodada.puladas or erros:
        p += ["", "-" * 78, "O QUE NÃO FOI MEDIDO", "-" * 78, ""]
        p += [f"  · {t}" for t in rodada.puladas]
        for m in erros[:20]:
            p.append(f"  · {m.bloco}/{m.cenario}/{m.perna}/{m.variante}: {m.erro}")
        if len(erros) > 20:
            p.append(f"  · … e mais {len(erros) - 20} combinações com erro")
        p.append("")

    p.append("=" * 78)
    return "\n".join(p)


def salvar_medidas(rodada: Rodada, destino):
    """As medidas cruas em JSONL, ao lado do relatório.

    Mesma razão do material da etapa 7: o relatório é uma leitura, e uma leitura
    não se revarre. Quem quiser refazer a conta do bloco D com outro gatilho —
    ou olhar o plano de uma combinação que a tabela resumiu — precisa da linha.
    """
    with open(destino, "w", encoding="utf-8") as saida:
        cabecalho = {
            "_meta": True, "versao": rodada.versao, "variante": rodada.variante,
            "indice": rodada.indice, "ef_search": rodada.ef_search, "k": rodada.k,
            "repeticoes": rodada.repeticoes, "consultas": list(rodada.consultas),
            "quando": rodada.quando, "shared_buffers": rodada.shared_buffers,
            "cenarios": [
                {"nome": c.nome, "acordaos": c.acordaos, "chunks": c.chunks,
                 "fracao_chunks": c.fracao_chunks, "filtro": c.filtros.descricao}
                for c in rodada.cenarios
            ],
        }
        saida.write(json.dumps(cabecalho, ensure_ascii=False, default=str) + "\n")
        for m in rodada.medidas:
            saida.write(json.dumps(m.__dict__, ensure_ascii=False, default=str) + "\n")
    return destino

"""A perna vetorial — §7 do plano da Fase 2, etapa 6.

Simétrica a [`busca_lexical`](busca_lexical.py) de propósito: mesma classe
`Trecho`, mesmo agrupamento por acórdão de P-6, mesma forma de `Busca`. É o que
permite que a fusão da etapa 7 receba duas listas e não precise saber de onde
cada uma veio, e é o que faz a avaliação medir as duas com o mesmo código.

**O que ela mede que a lexical não mede.** A etapa 4 achou que 73% dos acórdãos
certos já estão no que o `tsvector` traz, mal ordenados
([D-031](../../docs/DECISOES.md)). A pergunta desta perna, então, não é "acha o
que falta" — é "ordena melhor o que já vinha". Por isso o relatório da etapa 6
compara MRR e nDCG@10 contra a régua, e não só recall@20.

Três detalhes que a consulta abaixo resolve, e que custam recall se forem
esquecidos:

1. **O `ORDER BY` fica sozinho numa CTE sobre a tabela de embeddings.** Juntar
   com `acordao_chunks` antes de ordenar tira o HNSW da jogada: o índice
   responde a "os k vizinhos mais próximos deste vetor", e não a "os k vizinhos
   que também satisfazem uma junção". Os metadados vêm depois, sobre k linhas.
2. **`ef_search` nunca é menor que o `k` pedido.** A profundidade da avaliação é
   300 trechos, e um `ef_search` de 40 não tem como devolver 300 vizinhos com
   qualidade — devolveria uma lista curta ou ruim, e o número apareceria como
   "a perna vetorial recupera pouco". O compromisso entre recall e latência do
   índice é varrido na etapa 7; aqui ele só não pode estar abaixo do piso.
3. **O nome do modelo entra no `WHERE` como literal.** O índice é parcial por
   modelo ([D-004](../../docs/DECISOES.md)), e o Postgres só usa índice parcial
   quando prova o predicado ao planejar. O valor vem de `embedding.MODELOS`.

**O que a busca procura é uma variante, não um modelo.** Até a etapa 7 o
predicado era `modelo = ...`, e isso bastava porque só havia um experimento por
modelo. A etapa 8 põe três vivos ao mesmo tempo — 768 dimensões, outro alvo de
chunk, e um sem prefixo contextual —, e os dois últimos não mudam o nome do
modelo. Sem o predicado completo, metade dos vizinhos de qualquer consulta viria
do experimento errado: não daria erro, daria recall pior. Por isso o `WHERE` sai
de `embedding.Variante.predicado`, exatamente a mesma string que construiu o
índice parcial — se as duas divergissem, o índice deixaria de ser usado em
silêncio, e a diferença apareceria como "a perna vetorial ficou lenta".
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Sequence

from . import chunking, config, embedding
from .busca_lexical import Trecho, agrupar_por_acordao
from .filtros import ESTRATEGIA, Filtros, amarrar

# Quantos acórdãos distintos a busca devolve, e quantos trechos ela lê para
# chegar neles. Os mesmos números da perna lexical, porque comparar duas pernas
# em profundidades diferentes seria comparar duas coisas diferentes.
K = 20
PROFUNDIDADE = 300

# O padrão do pgvector é 40; 100 era o ponto de partida da etapa 7, escolhido sem
# medição nenhuma. **1000 é medido, e a etapa 10 descobriu que ele nunca tinha
# chegado ao padrão.**
#
# A etapa 7 varreu o parâmetro e achou o número que importava: 300 → 1000 devolve
# 4,1 dos 5,7 pontos de recall@20 que o índice HNSW custava (42,8% → 46,9% na
# perna sozinha) por 11 ms de latência (24 → 35 ms). Todas as rodadas de
# avaliação das etapas 7 a 9 passaram `--ef-search 1000` explicitamente, e por
# isso ninguém notou que a constante continuava em 100 — a etapa 10 notou porque
# o caminho servido não passa parâmetro nenhum: ele usa o padrão, e o padrão
# entregava uma perna vetorial pior do que a que a fase adotou, sem sintoma.
#
# É o mesmo modo de falha do `k` do RRF na etapa 8, e a mesma correção: quando a
# medição escolhe um valor, ele vira o padrão. Ver D-034 e D-037.
EF_SEARCH = 1000

# Teto do pgvector para `hnsw.ef_search`.
EF_SEARCH_MAXIMO = 1000

def ef_efetivo(ef_search: int, k: int) -> int:
    """O `ef_search` que a busca de fato usa: nunca abaixo do `k`, nunca acima do
    teto do pgvector.

    Existe como função, e não como duas linhas dentro de `buscar`, porque o
    relatório de avaliação precisa carimbar o número **efetivo**. Carimbar o
    pedido — 100 — ao lado de uma rodada que rodou com 300 é registrar um
    parâmetro que ninguém usou, e a etapa 7 varre exatamente esse parâmetro.
    """
    return min(max(ef_search, k), EF_SEARCH_MAXIMO)


# **O filtro de P-7 entra dentro da CTE, e isso custa um `JOIN` que a perna sem
# filtro não paga.** `chunk_embeddings_384` não tem `acordao_id` — ela guarda
# `chunk_id`, `modelo`, `versao_pipeline` e `com_prefixo`, que é o que o índice
# parcial da migração 006 precisa e nada além. Filtrar por colegiado ou por data
# exige, então, dois saltos: embeddings → `acordao_chunks` → `acordaos`. É um
# fato do esquema, e é o que dá o tamanho real da desnormalização que P-7 põe em
# suspenso: pôr `data_sessao` em `acordao_chunks` remove o **segundo** salto e
# não o primeiro.
#
# O `{de}` é o `FROM` da CTE porque a junção só existe quando há filtro: sem
# ela, o `ORDER BY` fica sozinho sobre a tabela de embeddings, que é a condição
# de o HNSW responder (nota 1 do cabeçalho). Com ela, quem faz o índice
# continuar devolvendo `k` **depois** do filtro é `hnsw.iterative_scan`.
SELECT_BUSCA = """
WITH vizinhos AS (
  SELECT e.chunk_id, e.embedding <=> %(vetor)s::halfvec AS distancia
    FROM {de}
   WHERE {predicado}{onde}
   ORDER BY e.embedding <=> %(vetor)s::halfvec
   LIMIT %(k)s
)
SELECT c.id, c.acordao_id, c.secao_id, c.secao, c.char_inicio, c.char_fim,
       (1 - v.distancia)::float8 AS escore, {texto}
  FROM vizinhos v
  JOIN acordao_chunks c ON c.id = v.chunk_id
 WHERE true{fora}
 ORDER BY v.distancia, c.id
"""

# `relaxed_order` é o que P-7 prescreve: o índice continua varrendo até juntar
# `k` linhas que passem no filtro, em vez de devolver o que sobrou dos primeiros
# `ef_search` vizinhos. `strict_order` faz o mesmo garantindo a ordem exata e
# custa mais; `off` é o comportamento anterior ao pgvector 0.8, e está aqui
# porque é contra ele que se mede o que o modo iterativo compra.
ITERATIVE_SCAN = "relaxed_order"
MODOS_ITERATIVOS = ("off", "relaxed_order", "strict_order")


@dataclass(frozen=True)
class Configuracao:
    """Uma configuração da perna vetorial, para o relatório de avaliação.

    Simétrica a `busca_lexical.Configuracao`, e por isso as duas cabem no mesmo
    `Rodada` — é assim que uma rodada da etapa 6 e a rodada gravada da etapa 4
    entram na mesma tabela de resultados.
    """

    modelo: str = ""
    ef_search: int = EF_SEARCH
    perna: str = "vetorial"
    # A variante, que a etapa 8 acrescentou. Ficam aqui, e não só no cabeçalho
    # do relatório, porque a partir da etapa 8 duas linhas da **mesma** tabela
    # podem ser o mesmo modelo com outro chunking ou sem prefixo — e uma tabela
    # de comparação em que duas linhas não se distinguem não compara nada.
    versao: str = ""
    com_prefixo: bool = True
    # O índice que existia na hora da rodada. `None` é "não anotado"; a string
    # vazia é **busca exata**, que é uma medição legítima e não uma falta: sem
    # índice o pgvector varre a tabela e devolve o vizinho verdadeiro, ou seja,
    # o teto de recall do modelo. É contra esse teto que se sabe quanto o HNSW
    # custa — e sem ele "o índice está bom" é uma frase sem referência.
    indice: str | None = None

    @property
    def dimensao(self) -> int:
        modelo = embedding.MODELOS.get(self.modelo or config.MODELO_EMBEDDING)
        return modelo.dimensao if modelo else 0

    @property
    def variante(self) -> embedding.Variante:
        return embedding.Variante(
            self.modelo or config.MODELO_EMBEDDING,
            self.versao or chunking.versao(),
            self.com_prefixo,
        )

    @property
    def exata(self) -> bool:
        return self.indice == ""

    @property
    def rotulo(self) -> str:
        return f"{self.variante.tag} · " + (
            "exata" if self.exata else f"ef {self.ef_search}")

    @property
    def descricao(self) -> str:
        como = (
            "busca exata, sem índice — o teto do modelo" if self.exata
            else f"HNSW {self.indice}, ef_search {self.ef_search}"
            if self.indice else f"ef_search {self.ef_search}"
        )
        sem = "" if self.com_prefixo else ", sem prefixo contextual (D-002)"
        return (f"{self.modelo}, {self.dimensao} dim, halfvec, "
                f"chunking {self.versao or chunking.versao()}{sem}, {como}")


@dataclass
class Busca:
    trechos: list[Trecho] = field(default_factory=list)
    modelo: str = ""
    variante: str = ""
    ef_search: int = EF_SEARCH
    segundos: float = 0.0             # só o banco
    segundos_embedding: float = 0.0   # só o modelo
    # Vizinhos que o índice devolveu e não viraram trecho. Até a etapa 7 isto
    # contava o que caía no filtro de versão de chunking depois do JOIN; a
    # etapa 8 mudou a natureza do número, e para melhor: com o predicado
    # completo e a chave estrangeira composta da migração 006, vizinho de outro
    # experimento deixou de ser possível. O que resta aqui é "a variante tem
    # menos de `k` vetores" — rodada incompleta, não mistura.
    descartados: int = 0
    # O recorte aplicado, na resposta e não só no argumento — mesma razão da
    # perna lexical. Aqui há uma segunda: `descartados` muda de significado com
    # filtro. Sem filtro ele é "a variante tem menos de k vetores"; com filtro e
    # `iterative_scan = off` ele é o buraco que P-7 descreve, e o relatório da
    # etapa 9 precisa saber qual dos dois está lendo.
    filtros: Filtros | None = None
    estrategia: str = ESTRATEGIA
    iterative_scan: str = ""

    @property
    def acordaos(self) -> list:
        return agrupar_por_acordao(self.trechos)

    @property
    def total_segundos(self) -> float:
        return self.segundos + self.segundos_embedding


def vetor_para_texto(vetor: Sequence[float]) -> str:
    """A literal `halfvec` da consulta. Mesma resolução da escrita: o vetor
    consultado passa pelo mesmo `halfvec` que os guardados, e mandar mais
    dígitos do que a meia precisão guarda não muda distância nenhuma."""
    return "[" + ",".join(f"{float(v):.6g}" for v in vetor) + "]"


def montar(variante: embedding.Variante, vetor: Sequence[float], *, k: int = K,
           com_texto: bool = False, amarra=None,
           filtros: Filtros | None = None, estrategia: str = ESTRATEGIA):
    """A consulta desta perna e os parâmetros dela, sem executar nada. Mesma
    razão do gêmeo em `busca_lexical`: a etapa 9 explica a consulta que roda, e
    não uma reconstrução dela."""
    amarra = amarra if amarra is not None else amarrar(filtros, estrategia, chunk="c")
    de = f"{variante.tabela} e"
    if amarra.junta or amarra.onde:
        de += "\n    JOIN acordao_chunks c ON c.id = e.chunk_id"
        if amarra.junta:
            de += f"\n    {amarra.junta}"
    sql = SELECT_BUSCA.format(
        de=de, predicado=variante.predicado_em("e"), onde=amarra.onde,
        fora=amarra.fora, texto="c.texto" if com_texto else "NULL",
    )
    return sql, {"vetor": vetor_para_texto(vetor), "k": k, **amarra.params}


def preparar(cur, *, ef_search: int, iterative_scan: str = "",
             exata: bool = False) -> None:
    """Os três `set_config` locais que a perna vetorial precisa antes da
    consulta. Ficam numa função porque a medição da etapa 9 tem de rodar o
    `EXPLAIN` na **mesma sessão e com a mesma configuração** da busca: explicar
    um plano com `ef_search` diferente do que a busca usa é explicar o plano de
    outra busca, e o sintoma disso é um relatório coerente e errado."""
    cur.execute("SELECT set_config('hnsw.ef_search', %s, true)", (str(ef_search),))
    if iterative_scan:
        cur.execute("SELECT set_config('hnsw.iterative_scan', %s, true)",
                    (iterative_scan,))
    if exata:
        cur.execute("SELECT set_config('enable_indexscan', 'off', true)")


def buscar(
    conn,
    consulta: str | None = None,
    *,
    embeddador=None,
    vetor: Sequence[float] | None = None,
    versao: str | None = None,
    modelo: str | None = None,
    com_prefixo: bool = True,
    variante: embedding.Variante | None = None,
    k: int = K,
    ef_search: int = EF_SEARCH,
    com_texto: bool = False,
    exata: bool = False,
    filtros: Filtros | None = None,
    estrategia: str = ESTRATEGIA,
    iterative_scan: str | None = None,
) -> Busca:
    """Os `k` chunks mais próximos da consulta, pelo cosseno.

    `vetor` pula o modelo — é o que permite testar a parte SQL com um embeddador
    falso, e o que a etapa 7 vai usar para não embeddar a mesma consulta duas
    vezes ao rodar as duas pernas.

    `exata` desliga o índice **nesta sessão** e faz o Postgres varrer a tabela,
    devolvendo o vizinho verdadeiro. A etapa 6 mediu esse teto rodando *antes* de
    criar o índice, o que não é repetível depois — e a etapa 7 precisa dele como
    perna varrível, para saber se algum `ef_search` recupera os 5,7 pontos de
    recall@20 que o HNSW custou. Desligar por sessão mede a mesma coisa sem
    derrubar 1,3 GB de índice e reconstruí-lo em seguida. A latência que sai daí
    é a da varredura, e o relatório carimba isso.

    `filtros` põe o recorte de JUR03/JUR04 **dentro** da CTE dos vizinhos, que é
    o que P-7 exige e o que obriga a junção com `acordao_chunks` ali dentro.
    `iterative_scan` só é ajustado quando há filtro: sem filtro ele não faz
    diferença nenhuma e mexer nele seria mudar a linha de base das etapas 6 a 8
    de graça. O padrão com filtro é `relaxed_order`.
    """
    if variante is None:
        variante = embedding.Variante(
            modelo
            or (getattr(embeddador, "rotulo", None) if embeddador else None)
            or config.MODELO_EMBEDDING,
            versao or chunking.versao(),
            com_prefixo,
        )
    modelo = variante.modelo
    dimensao = variante.dimensao

    amarra = amarrar(filtros, estrategia, chunk="c")
    # A junção com `acordao_chunks` só entra quando o filtro precisa dela: o
    # `secao` mora no chunk e os outros seis exigem chegar a `acordaos` por ele.
    # Sem filtro, a CTE fica exatamente como estava nas etapas 6 a 8 — o que
    # mantém a linha de base comparável linha a linha.
    dentro = bool(amarra.junta or amarra.onde)
    # O modo iterativo só existe se houver filtro **dentro** da CTE: é ali que o
    # índice tem de continuar varrendo. Com `estrategia="pos"` o filtro está
    # fora, o `hnsw.iterative_scan` não participa de nada, e carimbá-lo assim
    # mesmo diria que a medição tinha um parâmetro que ela não tinha. String
    # vazia é "não se aplica", como o `indice` de `Configuracao` faz com a busca
    # exata.
    modo = (iterative_scan or ITERATIVE_SCAN) if (dentro and not exata) else ""
    if modo and modo not in MODOS_ITERATIVOS:
        raise ValueError(
            f"hnsw.iterative_scan não aceita {modo!r} — "
            f"os modos são {', '.join(MODOS_ITERATIVOS)}"
        )

    resultado = Busca(modelo=modelo, ef_search=ef_search, variante=variante.rotulo,
                      filtros=filtros, estrategia=estrategia, iterative_scan=modo)

    if vetor is None:
        if embeddador is None:
            raise ValueError("é preciso um embeddador ou um vetor pronto")
        marca = time.monotonic()
        vetor = embeddador.consulta(consulta or "")
        resultado.segundos_embedding = time.monotonic() - marca
    if len(vetor) != dimensao:
        raise ValueError(
            f"o vetor tem {len(vetor)} dimensões e {modelo} guarda {dimensao}"
        )

    # O piso: `ef_search` abaixo do `k` pedido não é uma configuração mais
    # rápida, é uma busca que não tem como responder o que foi perguntado.
    efetivo = ef_efetivo(ef_search, k)
    resultado.ef_search = efetivo

    sql, params = montar(variante, vetor, k=k, com_texto=com_texto, amarra=amarra)
    marca = time.monotonic()
    with conn.cursor() as cur:
        preparar(cur, ef_search=efetivo, iterative_scan=modo, exata=exata)
        cur.execute(sql, params)
        linhas = cur.fetchall()
    resultado.segundos = time.monotonic() - marca

    resultado.trechos = [
        Trecho(chunk_id, acordao_id, secao_id, secao, ini, fim, escore, texto)
        for (chunk_id, acordao_id, secao_id, secao, ini, fim, escore, texto) in linhas
    ]
    resultado.descartados = k - len(linhas)
    return resultado


def existe_indice(conn, variante: embedding.Variante) -> str | None:
    """O nome do índice HNSW desta variante, ou `None`.

    Sem índice a consulta **funciona** — o pgvector varre a tabela inteira e
    devolve os vizinhos exatos. É por isso que a checagem existe: uma rodada de
    avaliação sem índice não dá erro, dá uma latência absurda e um recall que é
    o teto do modelo, não o do índice. As duas coisas precisam ser ditas.

    Por variante e não por modelo, desde a etapa 8: o índice de 384 dimensões do
    chunking de 1.800 caracteres não responde nada sobre o de 1.200, e tratá-lo
    como se respondesse faria a rodada nova ser medida contra o índice velho.
    """
    from . import embeddar

    nome = embeddar.nome_do_indice(variante)
    return nome if embeddar.indice_existe(conn, nome) else None


def quantos_vetores(conn, variante: embedding.Variante) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {variante.tabela}"
                    f" WHERE {variante.predicado}")
        return cur.fetchone()[0]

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

**A versão de chunking é filtrada depois, e o descarte é contado.** A tabela de
embeddings não tem coluna de versão — o `chunk_id` já é de uma versão só. Mas a
etapa 8 vai pôr duas versões em `acordao_chunks` ao mesmo tempo, e se as duas
forem embeddadas sob o mesmo rótulo de modelo elas dividem o mesmo espaço
vetorial: metade dos vizinhos viria da versão errada. O filtro existe para que
isso não devolva trecho de outro experimento, `descartados` existe para que não
seja silencioso, e `./teiu verificar` tem a invariante que proíbe a mistura.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Sequence

from . import chunking, config, embedding
from .busca_lexical import Trecho, agrupar_por_acordao

# Quantos acórdãos distintos a busca devolve, e quantos trechos ela lê para
# chegar neles. Os mesmos números da perna lexical, porque comparar duas pernas
# em profundidades diferentes seria comparar duas coisas diferentes.
K = 20
PROFUNDIDADE = 300

# O padrão do pgvector é 40. 100 é o ponto de partida da etapa 7 — ele não é
# resultado de medição nenhuma ainda, e é por isso que o relatório o imprime.
EF_SEARCH = 100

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


SELECT_BUSCA = """
WITH vizinhos AS (
  SELECT e.chunk_id, e.embedding <=> %(vetor)s::halfvec AS distancia
    FROM {tabela} e
   WHERE e.modelo = '{modelo}'
   ORDER BY e.embedding <=> %(vetor)s::halfvec
   LIMIT %(k)s
)
SELECT c.id, c.acordao_id, c.secao_id, c.secao, c.char_inicio, c.char_fim,
       (1 - v.distancia)::float8 AS escore, {texto}
  FROM vizinhos v
  JOIN acordao_chunks c ON c.id = v.chunk_id
 WHERE c.versao_pipeline = %(versao)s
 ORDER BY v.distancia, c.id
"""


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
    def exata(self) -> bool:
        return self.indice == ""

    @property
    def rotulo(self) -> str:
        curto = self.modelo.rsplit("/", 1)[-1]
        return f"{curto} · " + ("exata" if self.exata else f"ef {self.ef_search}")

    @property
    def descricao(self) -> str:
        como = (
            "busca exata, sem índice — o teto do modelo" if self.exata
            else f"HNSW {self.indice}, ef_search {self.ef_search}"
            if self.indice else f"ef_search {self.ef_search}"
        )
        return f"{self.modelo}, {self.dimensao} dim, halfvec, {como}"


@dataclass
class Busca:
    trechos: list[Trecho] = field(default_factory=list)
    modelo: str = ""
    ef_search: int = EF_SEARCH
    segundos: float = 0.0             # só o banco
    segundos_embedding: float = 0.0   # só o modelo
    descartados: int = 0              # vizinhos de outra versão de chunking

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


def buscar(
    conn,
    consulta: str | None = None,
    *,
    embeddador=None,
    vetor: Sequence[float] | None = None,
    versao: str | None = None,
    modelo: str | None = None,
    k: int = K,
    ef_search: int = EF_SEARCH,
    com_texto: bool = False,
    exata: bool = False,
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
    """
    versao = versao or chunking.versao()
    modelo = modelo or (getattr(embeddador, "rotulo", None) if embeddador else None) \
        or config.MODELO_EMBEDDING
    if modelo not in embedding.MODELOS:
        raise ValueError(
            f"modelo desconhecido: {modelo!r}. O nome entra na SQL como literal "
            f"e por isso só sai de embedding.MODELOS."
        )
    dimensao = embedding.MODELOS[modelo].dimensao
    tabela = embedding.MODELOS[modelo].tabela

    resultado = Busca(modelo=modelo, ef_search=ef_search)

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

    sql = SELECT_BUSCA.format(
        tabela=tabela, modelo=modelo, texto="c.texto" if com_texto else "NULL"
    )
    marca = time.monotonic()
    with conn.cursor() as cur:
        cur.execute("SELECT set_config('hnsw.ef_search', %s, true)", (str(efetivo),))
        if exata:
            cur.execute("SELECT set_config('enable_indexscan', 'off', true)")
        cur.execute(sql, {"vetor": vetor_para_texto(vetor), "k": k, "versao": versao})
        linhas = cur.fetchall()
    resultado.segundos = time.monotonic() - marca

    resultado.trechos = [
        Trecho(chunk_id, acordao_id, secao_id, secao, ini, fim, escore, texto)
        for (chunk_id, acordao_id, secao_id, secao, ini, fim, escore, texto) in linhas
    ]
    resultado.descartados = k - len(linhas)
    return resultado


def existe_indice(conn, modelo: str | None = None) -> str | None:
    """O nome do índice HNSW deste modelo, ou `None`.

    Sem índice a consulta **funciona** — o pgvector varre a tabela inteira e
    devolve os vizinhos exatos. É por isso que a checagem existe: uma rodada de
    avaliação sem índice não dá erro, dá uma latência absurda e um recall que é
    o teto do modelo, não o do índice. As duas coisas precisam ser ditas.
    """
    from . import embeddar

    modelo = modelo or config.MODELO_EMBEDDING
    if modelo not in embedding.MODELOS:
        return None
    nome = embeddar.nome_do_indice(embedding.MODELOS[modelo].dimensao, modelo)
    return nome if embeddar.indice_existe(conn, nome) else None


def quantos_vetores(conn, modelo: str | None = None) -> int:
    modelo = modelo or config.MODELO_EMBEDDING
    if modelo not in embedding.MODELOS:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT count(*) FROM {embedding.MODELOS[modelo].tabela}"
            " WHERE modelo = %s",
            (modelo,),
        )
        return cur.fetchone()[0]

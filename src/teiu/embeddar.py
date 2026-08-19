"""Etapa 6 da Fase 2 — o corpus vira vetor, e o vetor vira índice.

Duas coisas moram aqui porque são a mesma coisa vista em dois momentos: pôr
1,2 milhão de vetores dentro do Postgres, e torná-los buscáveis. O cálculo do
vetor **não** mora aqui: ele é de [`embedding.py`](embedding.py), que é a única
porta pela qual texto vira número neste projeto (P-2). Este módulo lê chunk,
chama aquele serviço e escreve o resultado.

**A lista de trabalho é fechada antes da primeira escrita**, e a razão é
[D-025](../../docs/DECISOES.md) palavra por palavra — a mesma que o chunking da
Fase 1 aprendeu na marra. A anti-junção é contra `chunk_embeddings_384`, que é
justamente a tabela em que se está escrevendo: deixá-la viva enquanto o `COPY`
acontece põe o planner para escolher plano sobre uma tabela que muda por baixo
dele. Materializar os IDs primeiro custa ~80 MB de RAM (1,2 milhão de `UUID` em
lista) e tira o planner da jogada.

**Retomar é o caso normal, não a exceção.** Uma rodada de mais de uma hora será
interrompida em algum momento — pelo `Ctrl-C`, pela máquina, por um erro. A
anti-junção faz da retomada uma consequência do desenho e não uma
funcionalidade: o que já está gravado não é recalculado. Isso só é honesto por
causa de uma medição da etapa 5 — duas passadas do mesmo texto dão cosseno
**1,00000000**, inclusive em dispositivos diferentes —, então metade de um
corpus embeddada na placa e metade na CPU é um corpus só. É também por isso que
o rótulo gravado em `modelo` não carrega dispositivo nem precisão
([D-032](../../docs/DECISOES.md)).

**O `SIGINT` termina o lote corrente e sai limpo.** Matar no meio de um `COPY`
não corrompe nada — a transação cai inteira —, mas perde os segundos daquele
lote e, pior, deixa a mensagem de erro do Python no lugar do relatório de
progresso. O segundo `Ctrl-C` mata na hora, para quem tiver pressa.

**A conferência de ida e volta é o que separa "escreveu" de "escreveu certo".**
Um laço em lote que embaralhe IDs e vetores produz um banco inteiro plausível e
errado: todo chunk com um vetor de tamanho certo, apontando para outro texto. A
busca funcionaria, devolveria resultados, e o recall seria ruído. Nenhuma
invariante do banco pega isso — as chaves estrangeiras estão todas certas. O que
pega é reembeddar uma amostra do que foi escrito e conferir que o vetor guardado
para cada chunk é o mais próximo do vetor do **próprio** texto dele.
"""

from __future__ import annotations

import signal
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Sequence

from . import embedding, metricas

# Chunks por ida ao banco e por `COPY`. Não confundir com o lote da placa, que é
# `embedding.LOTE` (32) e vive dentro de `codificar` — este aqui é de I/O, e o
# que ele controla é o tamanho da transação e a granularidade da retomada.
# Interromper custa, no pior caso, um lote recalculado.
LOTE = 512

# De quantos em quantos chunks o progresso é impresso.
PASSO_DO_PROGRESSO = 10_000

# Tamanho da amostra da conferência de ida e volta. Ela reembedda esses chunks,
# o que custa segundos, e compara cada um contra todos (O(n²)) — 512 é folgado
# para detectar embaralhamento e barato o suficiente para rodar sempre.
AMOSTRA_DA_CONFERENCIA = 512

# Apelido curto por modelo, só para nomear o índice. O nome do índice é um
# identificador do Postgres (63 caracteres, sem barra), e `intfloat/multilingual
# -e5-small` não cabe nem é legal ali.
APELIDOS = {m.nome: m.apelido for m in embedding.MODELOS.values() if m.apelido}


def tabela_de(dimensao: int) -> str:
    """A tabela daquela dimensão, conferida contra a migração 004.

    O nome vai para dentro de SQL por interpolação de string — não há como
    parametrizar nome de tabela —, e é por isso que ele sai de um dicionário
    fechado e nunca do que o usuário digitou.
    """
    tabela = {m.dimensao: m.tabela for m in embedding.MODELOS.values()}.get(dimensao)
    if tabela is None:
        raise ValueError(
            f"não há tabela para {dimensao} dimensões na migração 004. "
            f"Existem: {sorted({m.dimensao for m in embedding.MODELOS.values()})}"
        )
    return tabela


def apelido_de(modelo: str) -> str:
    return APELIDOS.get(modelo, "".join(c for c in modelo if c.isalnum())[-12:])


def nome_do_indice(variante: embedding.Variante) -> str:
    """`chunk_emb_384_hnsw_e5s_c2a1800s1` — um índice por variante.

    §4 do plano escreveu `chunk_emb_384_hnsw_e5s`, com o modelo como único
    discriminante, e a etapa 8 mostrou que isso não fecha: a versão de chunking
    e o prefixo mudam o vetor sem mudar o modelo. O nome carrega a variante
    inteira porque **é** um índice por variante — o predicado parcial é
    `variante.predicado`, e dois experimentos com o mesmo nome de índice seriam
    dois experimentos com o mesmo índice.
    """
    return (f"chunk_emb_{variante.dimensao}_hnsw_"
            f"{apelido_de(variante.modelo)}_{variante.sufixo}")


def vetor_para_texto(vetor: Sequence[float], casas: int = 6) -> str:
    """`[0.0123,-0.4]` — a representação textual que o `halfvec` aceita no COPY.

    Seis dígitos significativos, e não a repr completa do float, por aritmética
    simples: o destino é meia precisão, que tem ~3,3 dígitos decimais de
    resolução. Mandar dezessete gastaria 8,4 GB de texto pelo socket para que o
    Postgres jogasse fora os últimos treze. Com seis, o payload cai para ~1/4 e
    nenhum bit do que é guardado muda — é o que a conferência de ida e volta
    mede, e não supõe.
    """
    return "[" + ",".join(f"{float(v):.{casas}g}" for v in vetor) + "]"


# ------------------------------------------------------------- interrupção

class Interrupcao:
    """Um `SIGINT` que pede parada em vez de matar no meio do lote.

    Separada do `signal` de propósito: a política — "o primeiro pede, o segundo
    mata" — é testável sem instalar tratador nenhum.
    """

    def __init__(self, aviso=None) -> None:
        self.pedida = False
        self.vezes = 0
        self.aviso = aviso

    def __call__(self, *_) -> None:
        self.vezes += 1
        if self.vezes > 1:
            raise KeyboardInterrupt
        self.pedida = True
        if self.aviso is not None:
            self.aviso()


@contextmanager
def capturar_sigint(interrupcao: Interrupcao):
    """Instala o tratador e devolve o anterior ao sair, aconteça o que acontecer."""
    anterior = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, interrupcao)
    try:
        yield interrupcao
    finally:
        signal.signal(signal.SIGINT, anterior)


# ------------------------------------------------------------ lista de trabalho

SELECT_PENDENTES = """
SELECT c.id
  FROM acordao_chunks c
 WHERE c.versao_pipeline = %(versao)s
   AND NOT (c.secao = ANY(%(fora)s))
   AND NOT EXISTS (SELECT 1 FROM {tabela} e
                    WHERE e.chunk_id = c.id AND {predicado})
"""
# O predicado entra aqui **qualificado por `e.`**, e não é preferência de
# estilo: `versao_pipeline` existe nas duas tabelas desta consulta. Sem o
# prefixo o Postgres resolve para o escopo interno — que é o certo — mas a
# leitura passa a depender de uma regra de resolução de nomes em vez de dizer o
# que quer. Numa anti-junção que decide o que vai ser embeddado, "está certo por
# acidente" e "está errado" são indistinguíveis para quem lê depois.

SELECT_TEXTOS = """
SELECT c.id, c.secao, c.prefixo_contextual, c.texto
  FROM acordao_chunks c
 WHERE c.id = ANY(%(ids)s)
"""


def pendentes(
    conn,
    variante: embedding.Variante,
    secoes_fora: Sequence[str] = embedding.SECOES_FORA,
) -> list:
    """Os chunks do recorte de P-3 que ainda não têm vetor **desta variante**.

    Sem `ORDER BY`, e isso é escolha: a ordem do heap é a ordem de carga, e ler
    os textos de volta por `id = ANY(...)` em blocos que já vêm agrupados na
    mesma região do arquivo é a diferença entre leitura sequencial e 1,2 milhão
    de sondagens aleatórias. Ordenar por `id` — que é UUID v4 — seria escolher a
    pior ordem possível de propósito. A retomada não depende de ordem: ela
    depende da anti-junção.
    """
    with conn.cursor() as cur:
        cur.execute(
            SELECT_PENDENTES.format(tabela=variante.tabela,
                                    predicado=variante.predicado_em("e")),
            {"versao": variante.versao, "fora": list(secoes_fora)},
        )
        return [linha[0] for linha in cur.fetchall()]


def ja_escritos(conn, variante: embedding.Variante) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {variante.tabela}"
                    f" WHERE {variante.predicado}")
        return cur.fetchone()[0]


def apagar(conn, variante: embedding.Variante) -> int:
    """Descarta os vetores de uma variante — o `DELETE` que D-004 previu para o
    perdedor da comparação de P-1, e o que `--refazer` usa."""
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM {variante.tabela} WHERE {variante.predicado}")
        removidos = cur.rowcount
    conn.commit()
    return removidos


def cobertura(conn, variante: embedding.Variante) -> list[tuple]:
    """Chunks com e sem vetor, por seção — é P-3 conferido no banco.

    O `QUORUM` tem de aparecer com zero embeddings e todos os chunks de fora: é
    a linha que mostra que o recorte declarado é o recorte executado.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT c.secao, count(*) AS chunks, count(e.chunk_id) AS com_vetor
              FROM acordao_chunks c
              LEFT JOIN {variante.tabela} e
                ON e.chunk_id = c.id AND {variante.predicado_em("e")}
             WHERE c.versao_pipeline = %(versao)s
             GROUP BY c.secao
             ORDER BY count(*) DESC
            """,
            {"versao": variante.versao},
        )
        return cur.fetchall()


# ---------------------------------------------------------------- a escrita

@dataclass
class IdaEVolta:
    """O que a conferência de alinhamento achou.

    `deslocados` é o número que importa e o que nenhuma chave estrangeira pega:
    chunks cujo vetor guardado **não** é o mais parecido com o vetor do próprio
    texto deles, dentro da amostra. Um único deslocado condena a rodada inteira,
    porque o embaralhamento não é local.
    """

    n: int = 0
    cosseno_minimo: float = 1.0
    cosseno_medio: float = 1.0
    deslocados: int = 0

    @property
    def aprovada(self) -> bool:
        # O piso de 0,99 é do `halfvec`, não do modelo: a ida e volta passa por
        # meia precisão de armazenamento, e 2^-11 de resolução por componente
        # move o cosseno na quarta casa. O que a conferência procura é ordem de
        # grandeza — um vetor trocado dá cosseno perto de zero.
        return self.deslocados == 0 and self.cosseno_minimo > 0.99


@dataclass
class Resultado:
    modelo: str = ""
    dimensao: int = 0
    versao: str = ""
    com_prefixo: bool = True
    dispositivo: str = ""
    precisao: str = ""
    lote_leitura: int = LOTE
    lote_placa: int = 0
    segundos_de_carga: float = 0.0
    total_no_recorte: int = 0
    ja_existiam: int = 0
    pendentes: int = 0        # depois do --limite; é o que esta rodada tentou
    a_fazer: int = 0          # antes do --limite; o que o recorte ainda deve
    escritos: int = 0
    lotes: int = 0
    segundos: float = 0.0
    segundos_leitura: float = 0.0
    segundos_modelo: float = 0.0
    segundos_escrita: float = 0.0
    segundos_lista: float = 0.0
    reducoes: int = 0
    pico_vram_mb: float | None = None
    interrompido: bool = False
    ida_e_volta: IdaEVolta | None = None
    caracteres: int = 0

    @property
    def por_segundo(self) -> float:
        return self.escritos / self.segundos if self.segundos else 0.0

    @property
    def completo(self) -> bool:
        """O recorte de P-3 inteiro tem vetor — não "a rodada terminou".

        A diferença é o `--limite`: uma rodada de fumaça termina inteira e deixa
        o corpus pela metade, e chamar isso de completo faria a avaliação
        seguinte medir um terço do corpus achando que mediu tudo.
        """
        return not self.interrompido and self.escritos == self.a_fazer


def _textos(conn, ids: Sequence, com_prefixo: bool) -> tuple[list, list[str]]:
    """Os textos de um lote, na ordem em que o banco devolveu.

    A ordem de saída é a do `SELECT`, e os IDs voltam junto com ela — nunca a
    ordem de entrada reaplicada por índice. É a diferença entre um par
    (id, vetor) que é verdade e um que é suposição.
    """
    with conn.cursor() as cur:
        cur.execute(SELECT_TEXTOS, {"ids": list(ids)})
        linhas = cur.fetchall()
    saida_ids = [linha[0] for linha in linhas]
    textos = [
        embedding.texto_do_chunk(linha[2], linha[3], com_prefixo) for linha in linhas
    ]
    return saida_ids, textos


def embeddar(
    conn,
    embeddador,
    variante: embedding.Variante,
    lote: int = LOTE,
    secoes_fora: Sequence[str] = embedding.SECOES_FORA,
    limite: int | None = None,
    silencioso: bool = False,
    interrupcao: Interrupcao | None = None,
) -> Resultado:
    """Escreve os vetores dos chunks pendentes desta variante. Retomável.

    `limite` existe para as rodadas de fumaça — embeddar mil chunks, conferir o
    caminho inteiro e o relatório, e só então gastar a hora e vinte.

    O `com_prefixo` que era argumento virou parte da **variante**, e não por
    arrumação: ele muda o vetor, então ele tem de estar carimbado no banco junto
    com o vetor. Enquanto era só um argumento, `--sem-prefixo` escrevia sob o
    mesmo rótulo do que já estava lá.
    """
    dimensao = variante.dimensao
    tabela = variante.tabela
    modelo = getattr(embeddador, "rotulo", None) or embeddador.nome
    com_prefixo = variante.com_prefixo
    dispositivo = getattr(embeddador, "dispositivo", None)

    resultado = Resultado(
        modelo=modelo, dimensao=dimensao, versao=variante.versao,
        com_prefixo=com_prefixo, lote_leitura=lote,
        dispositivo=dispositivo.nome if dispositivo else "?",
        precisao=getattr(embeddador, "precisao", "?"),
        lote_placa=getattr(embeddador, "lote", 0),
    )
    if modelo != variante.modelo:
        raise ValueError(
            f"o embeddador é {modelo!r} e a variante diz {variante.modelo!r} — "
            f"não são o mesmo experimento."
        )
    if embeddador.dimensao != dimensao:
        raise ValueError(
            f"o modelo devolve {embeddador.dimensao} dimensões e a tabela "
            f"{tabela} guarda {dimensao} — não são o mesmo experimento."
        )

    inicio_lista = time.monotonic()
    lista = pendentes(conn, variante, secoes_fora)
    resultado.segundos_lista = time.monotonic() - inicio_lista
    resultado.ja_existiam = ja_escritos(conn, variante)
    resultado.total_no_recorte = embedding.chunks_a_embeddar(
        conn, variante.versao, secoes_fora)
    resultado.a_fazer = len(lista)
    if limite is not None:
        lista = lista[:limite]
    resultado.pendentes = len(lista)
    if not lista:
        return resultado

    if not silencioso:
        print(f"    {len(lista):,} chunks pendentes de {resultado.total_no_recorte:,} "
              f"no recorte de P-3 ({resultado.ja_existiam:,} já escritos), "
              f"lista fechada em {resultado.segundos_lista:.1f}s", flush=True)

    # Carregar os pesos e passar um lote de mentira **antes** de ligar o
    # cronômetro, pela mesma razão que `medir_taxa` faz isso e que a etapa 4
    # descarta 50 consultas de aquecimento: a primeira chamada paga carga de
    # pesos, alocação de VRAM e compilação de kernel. Numa rodada de 1 h 17 min
    # isso é ruído, mas ele contamina justamente a projeção que alguém vai ler
    # nos primeiros minutos para decidir se vale esperar.
    marca = time.monotonic()
    carregar = getattr(embeddador, "carregar", None)
    if carregar is not None:
        carregar()
        _, aquecimento = _textos(conn, lista[:min(len(lista), 8)], com_prefixo)
        embeddador.documentos(aquecimento)
    resultado.segundos_de_carga = time.monotonic() - marca

    embedding.zerar_pico_de_vram()
    inicio = time.monotonic()
    interrupcao = interrupcao if interrupcao is not None else Interrupcao()

    for comeco in range(0, len(lista), lote):
        bloco = lista[comeco:comeco + lote]

        marca = time.monotonic()
        ids, textos = _textos(conn, bloco, com_prefixo)
        resultado.segundos_leitura += time.monotonic() - marca

        marca = time.monotonic()
        vetores = embeddador.documentos(textos)
        resultado.segundos_modelo += time.monotonic() - marca

        marca = time.monotonic()
        with conn.cursor() as cur:
            with cur.copy(
                f"COPY {tabela} (chunk_id, modelo, versao_pipeline, com_prefixo,"
                f" embedding) FROM STDIN"
            ) as copia:
                for chunk_id, vetor in zip(ids, vetores):
                    copia.write_row((chunk_id, modelo, variante.versao,
                                     com_prefixo, vetor_para_texto(vetor)))
        conn.commit()
        resultado.segundos_escrita += time.monotonic() - marca

        resultado.escritos += len(ids)
        resultado.lotes += 1
        resultado.caracteres += sum(len(t) for t in textos)

        if not silencioso and (
            resultado.escritos % PASSO_DO_PROGRESSO < lote
            or resultado.escritos == len(lista)
        ):
            decorrido = time.monotonic() - inicio
            taxa = resultado.escritos / decorrido if decorrido else 0
            falta = (len(lista) - resultado.escritos) / taxa if taxa else 0
            print(f"    {resultado.escritos:,}/{len(lista):,} — {taxa:,.0f} chunks/s, "
                  f"{decorrido / 60:,.0f} min, faltam ~{falta / 60:,.0f} min",
                  flush=True)

        if interrupcao.pedida:
            resultado.interrompido = True
            break

    resultado.segundos = time.monotonic() - inicio
    resultado.reducoes = getattr(embeddador, "reducoes", 0)
    resultado.lote_placa = getattr(embeddador, "lote", resultado.lote_placa)
    resultado.pico_vram_mb = embedding.pico_de_vram_mb()
    return resultado


# ------------------------------------------------------ ida e volta ao banco

# A amostra da conferência sai do que **foi escrito**, e não do corpus. Parece
# detalhe e não é: `embedding.amostra_de_chunks` sorteia sobre `acordao_chunks`,
# e numa rodada parcial quase nenhum dos sorteados teria vetor — a conferência
# aprovaria olhando um chunk só, que foi o que aconteceu na primeira rodada de
# fumaça desta etapa. `md5(chunk_id::text)` mantém o sorteio estável.
SELECT_AMOSTRA_ESCRITA = """
SELECT c.id, c.prefixo_contextual, c.texto, e.embedding::text
  FROM {tabela} e
  JOIN acordao_chunks c ON c.id = e.chunk_id
 WHERE {predicado}
   AND NOT (c.secao = ANY(%(fora)s))
 ORDER BY md5(e.chunk_id::text)
 LIMIT %(quantos)s
"""


def texto_para_vetor(texto: str) -> list[float]:
    return [float(x) for x in texto.strip("[]").split(",")]


def conferir_ida_e_volta(
    conn,
    embeddador,
    variante: embedding.Variante,
    quantos: int = AMOSTRA_DA_CONFERENCIA,
    secoes_fora: Sequence[str] = embedding.SECOES_FORA,
) -> IdaEVolta:
    """Reembedda uma amostra do que foi escrito e confere contra o banco.

    Mede duas coisas de uma vez, e a segunda é a que justifica o custo:

    1. **quanto o `halfvec` custa** — o cosseno entre o vetor calculado em
       `fp32`/`fp16` e o que voltou de meia precisão do disco. P-1 escolheu
       `halfvec` por memória (§2.6) e a etapa 5 mediu a meia precisão no
       *cálculo*; na *guarda* isto nunca tinha sido medido;
    2. **se o vetor está no chunk certo** — para cada chunk da amostra, o vetor
       guardado dele tem de ser o mais próximo do vetor do texto dele, contra
       todos os outros da amostra. É o único jeito de pegar IDs e vetores
       embaralhados num laço em lote, e nenhuma chave estrangeira reclamaria.
    """
    with conn.cursor() as cur:
        cur.execute(
            SELECT_AMOSTRA_ESCRITA.format(
                tabela=variante.tabela, predicado=variante.predicado_em("e")),
            {"fora": list(secoes_fora), "quantos": quantos},
        )
        linhas = cur.fetchall()
    if not linhas:
        return IdaEVolta()

    calculados = embeddador.documentos([
        embedding.texto_do_chunk(prefixo, texto, variante.com_prefixo)
        for _, prefixo, texto, _ in linhas
    ])
    do_banco = [texto_para_vetor(linha[3]) for linha in linhas]

    cossenos = []
    deslocados = 0
    for indice, calculado in enumerate(calculados):
        similaridades = [embedding.cosseno(calculado, g) for g in do_banco]
        cossenos.append(similaridades[indice])
        if max(range(len(similaridades)), key=similaridades.__getitem__) != indice:
            deslocados += 1

    return IdaEVolta(
        n=len(linhas),
        cosseno_minimo=min(cossenos),
        cosseno_medio=sum(cossenos) / len(cossenos),
        deslocados=deslocados,
    )


# ------------------------------------------------------------------- o índice

@dataclass
class Indice:
    nome: str = ""
    tabela: str = ""
    modelo: str = ""
    variante: str = ""
    m: int = 16
    ef_construction: int = 64
    linhas: int = 0
    segundos: float = 0.0
    tamanho: str = ""
    memoria: str = ""
    workers: int = 0
    ja_existia: bool = False


def indice_existe(conn, nome: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass(%s) IS NOT NULL", (nome,))
        return cur.fetchone()[0]


def criar_indice(
    conn,
    variante: embedding.Variante,
    m: int = 16,
    ef_construction: int = 64,
    memoria: str = "2GB",
    workers: int = 4,
    refazer: bool = False,
) -> Indice:
    """O HNSW de §4, criado depois da carga e com a memória elevada na sessão.

    Três decisões estão embutidas aqui, e as três são do plano:

    * **fora da migração**, por comando: manter o índice atualizado durante a
      inserção de 1,2 milhão de linhas custa mais do que construí-lo de uma vez
      — a mesma razão pela qual o GIN da Fase 1 nasceu depois do `COPY`;
    * **`maintenance_work_mem` elevado só nesta sessão** (§14.1, 2ª alavanca):
      sem isso o `CREATE INDEX` constrói em disco, e a construção em disco do
      HNSW não é um pouco mais lenta, é outra ordem de grandeza;
    * **índice parcial por variante** ([D-004](../../docs/DECISOES.md), estendido
      na etapa 8): modelo, versão de chunking e prefixo convivem na mesma tabela
      e cada experimento tem o seu, o perdedor sai com um `DELETE` mais um
      `DROP INDEX`.

    O predicado entra como **literal**, e não como parâmetro. Não é descuido: o
    Postgres só usa um índice parcial quando consegue provar o predicado na hora
    de planejar, e um parâmetro ligado pode não estar disponível ali. Com
    literal, a prova é trivial — e a string sai de `Variante.predicado`, a mesma
    que a busca usa, validada contra `embedding.MODELOS`.
    """
    tabela = variante.tabela
    nome = nome_do_indice(variante)
    indice = Indice(nome=nome, tabela=tabela, modelo=variante.modelo,
                    variante=variante.rotulo, m=m,
                    ef_construction=ef_construction, memoria=memoria,
                    workers=workers)

    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {tabela} WHERE {variante.predicado}")
        indice.linhas = cur.fetchone()[0]

    if indice_existe(conn, nome):
        if not refazer:
            indice.ja_existia = True
            with conn.cursor() as cur:
                cur.execute("SELECT pg_size_pretty(pg_relation_size(%s))", (nome,))
                indice.tamanho = cur.fetchone()[0]
            return indice
        with conn.cursor() as cur:
            cur.execute(f"DROP INDEX {nome}")
        conn.commit()

    with conn.cursor() as cur:
        # `SET` não aceita parâmetro; `set_config` aceita, e é a forma de não
        # montar o comando por concatenação de string.
        cur.execute("SELECT set_config('maintenance_work_mem', %s, false)", (memoria,))
        cur.execute("SELECT set_config('max_parallel_maintenance_workers', %s, false)",
                    (str(workers),))
        inicio = time.monotonic()
        cur.execute(
            f"CREATE INDEX {nome} ON {tabela}"
            f" USING hnsw (embedding halfvec_cosine_ops)"
            f" WITH (m = {int(m)}, ef_construction = {int(ef_construction)})"
            f" WHERE {variante.predicado}"
        )
        indice.segundos = time.monotonic() - inicio
    conn.commit()

    with conn.cursor() as cur:
        cur.execute(f"ANALYZE {tabela}")
        cur.execute("SELECT pg_size_pretty(pg_relation_size(%s))", (nome,))
        indice.tamanho = cur.fetchone()[0]
    conn.commit()
    return indice


# ------------------------------------------------------------------ relatório

def _minutos(segundos: float) -> str:
    if segundos < 90:
        return f"{segundos:.1f}s"
    horas, resto = divmod(segundos, 3600)
    if horas:
        return f"{int(horas)}h {int(resto // 60)}min"
    return f"{int(resto // 60)}min {int(resto % 60)}s"


def relatorio(resultado: Resultado, cobertura_: Sequence[tuple] = ()) -> str:
    linhas = [
        "=" * 96,
        "FASE 2 · ETAPA 6 — EMBEDDING DO CORPUS  "
        f"{time.strftime('%Y-%m-%d %H:%M')}",
        "=" * 96,
        "",
        f"  modelo .............. {resultado.modelo} — {resultado.dimensao} dimensões",
        f"  tabela .............. {tabela_de(resultado.dimensao)}  (halfvec, P-1/§2.6)",
        f"  dispositivo ......... {resultado.dispositivo} em {resultado.precisao}",
        f"  chunking ............ {resultado.versao}",
        f"  prefixo contextual .. "
        + ("sim (D-002)" if resultado.com_prefixo
           else "NÃO — esta variante mede D-002, e os vetores dela não são os"
                " mesmos da rodada com prefixo"),
        f"  recorte de P-3 ...... {resultado.total_no_recorte:,} chunks "
        f"(corpus menos {', '.join(embedding.SECOES_FORA)})",
        f"  já existiam ......... {resultado.ja_existiam:,}",
        f"  pendentes ........... {resultado.a_fazer:,} "
        f"(lista fechada em {resultado.segundos_lista:.1f}s, antes da 1ª escrita — D-025)"
        + (f" — esta rodada pegou {resultado.pendentes:,} por --limite"
           if resultado.pendentes != resultado.a_fazer else ""),
        f"  escritos agora ...... {resultado.escritos:,} em "
        f"{resultado.lotes:,} lotes de {resultado.lote_leitura}",
        f"  carga e aquecimento . {resultado.segundos_de_carga:.1f}s, "
        "fora do cronômetro (pesos, VRAM, kernels)",
        "  estado .............. "
        + ("INTERROMPIDO — o que falta está na anti-junção, `./teiu embeddar` retoma"
           if resultado.interrompido
           else "recorte de P-3 completo" if resultado.completo
           else f"parcial — faltam {resultado.a_fazer - resultado.escritos:,} chunks"),
        "",
        "Tempo — onde ele foi, que é a pergunta que a projeção de §14 não responde",
        f"  total ............... {_minutos(resultado.segundos)}  "
        f"({resultado.por_segundo:,.1f} chunks/s)",
    ]
    for nome, segundos in (
        ("modelo (a placa)", resultado.segundos_modelo),
        ("leitura dos textos", resultado.segundos_leitura),
        ("escrita (COPY)", resultado.segundos_escrita),
    ):
        fracao = 100 * segundos / resultado.segundos if resultado.segundos else 0
        linhas.append(f"  {nome:.<20} {_minutos(segundos):>10}  {fracao:>5.1f}%")

    if resultado.pico_vram_mb:
        linhas.append(f"  pico de VRAM ........ {resultado.pico_vram_mb:,.0f} MB "
                      f"(lote de {resultado.lote_placa}"
                      + (f", reduzido {resultado.reducoes}×" if resultado.reducoes else "")
                      + ")")
    if resultado.escritos and resultado.caracteres:
        linhas.append(f"  caracteres médios ... "
                      f"{resultado.caracteres / resultado.escritos:,.0f} por chunk")

    volta = resultado.ida_e_volta
    if volta and volta.n:
        linhas += [
            "",
            "Ida e volta ao banco — o halfvec custa quanto, e o vetor é do chunk certo",
            f"  amostra ............. {volta.n} chunks já escritos, reembeddados",
            f"  cosseno mínimo ...... {volta.cosseno_minimo:.8f}  "
            "(calculado × guardado em meia precisão)",
            f"  cosseno médio ....... {volta.cosseno_medio:.8f}",
            f"  deslocados .......... {volta.deslocados}  "
            "(vetor guardado que não é o do próprio chunk — tem de ser 0)",
            f"  veredito ............ {'ok' if volta.aprovada else 'REPROVADA'}",
        ]

    if cobertura_:
        linhas += [
            "",
            "Cobertura por seção — P-3 declarado contra P-3 executado",
            f"  {'seção':<22} {'chunks':>12} {'com vetor':>12} {'':>8}",
        ]
        for secao, chunks, com_vetor in cobertura_:
            marca = ("fora de P-3" if secao in embedding.SECOES_FORA
                     else "" if chunks == com_vetor else "incompleta")
            linhas.append(f"  {secao:<22} {chunks:>12,} {com_vetor:>12,} {marca:>12}")

    linhas += [
        "",
        "O que este relatório **não** diz: se o modelo recupera jurisprudência do",
        "TCU. Velocidade e integridade são propriedades da escrita; qualidade é",
        "`./teiu avaliar --so-vetorial`, contra os 39,7% da etapa 4 (D-031).",
        "",
    ]
    return "\n".join(linhas)


def relatorio_do_indice(indice: Indice) -> str:
    return "\n".join([
        "=" * 96,
        f"FASE 2 · ETAPA 6 — ÍNDICE HNSW  {time.strftime('%Y-%m-%d %H:%M')}",
        "=" * 96,
        "",
        f"  índice .............. {indice.nome}"
        + ("  (já existia; nada foi feito)" if indice.ja_existia else ""),
        f"  tabela .............. {indice.tabela}",
        f"  parcial em .......... {indice.variante or indice.modelo}",
        f"  parâmetros .......... m = {indice.m}, ef_construction = {indice.ef_construction}",
        f"  vetores indexados ... {indice.linhas:,}",
        f"  maintenance_work_mem  {indice.memoria} na sessão "
        f"(§14.1, 2ª alavanca), {indice.workers} workers",
        f"  construção .......... {_minutos(indice.segundos)}"
        if not indice.ja_existia else "  construção .......... —",
        f"  tamanho ............. {indice.tamanho}",
        "",
    ])

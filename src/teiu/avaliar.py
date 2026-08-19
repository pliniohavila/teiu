"""Avaliação automática — etapa 4 da Fase 2, e o comando de §11.

É a **régua da fase**. Tudo que vier depois — perna vetorial, fusão, outro alvo
de chunk — é julgado contra o número que sai daqui, e por isso ele é medido
sobre o recorte inteiro, não sobre amostra: 2.423 teses, todas as que a etapa 1
casou com o corpus.

O que a etapa existe para decidir está registrado como pendência desde a
sondagem de §2.4: **a perna lexical sozinha recupera 57% no top-20, ou não?**
Aquela sondagem viu 56,7% em 60 consultas; a grade da etapa 3, 40,8% na mesma
configuração sobre 120. As duas amostras são pequenas e a `lexema_df` de §2.4
era amostrada em 3% dos chunks, que ordena a raridade pior. Daí a rodada padrão
medir **duas configurações**, sobre as mesmas 2.423 consultas:

* **A régua** — limiar de 1%, 10 termos, sem teto: o padrão que D-030 adotou.
* **A reprodução** — sem limiar, 8 termos: a configuração literal de §2.4.

Três coisas que este módulo faz de propósito, e que a média esconderia:

1. **Guarda a medida de cada consulta, não só o agregado.** `Medida` traz as
   posições, a latência e o suficiente para recortar depois — os cortes de §11
   (colegiado, seção do gold, tamanho do acórdão) são filtros sobre a mesma
   lista, e não rodadas novas. É também o que permite McNemar entre duas
   configurações: elas viram exatamente as mesmas consultas.
2. **Separa os dois denominadores.** Recall de acórdão vale sobre as 2.423;
   recall de trecho, sobre as 2.420 que têm gold (D-029). As três sem gold
   entram no relatório, nunca no denominador errado, e nunca em silêncio.
3. **Mede o nDCG@10 do trecho contra o teto real.** Uma tese tem em média quatro
   faixas de ouro, que tocam mais de um chunk; o ideal contra o qual normalizar
   não é "um acerto na primeira posição", é "todos os chunks de ouro desta tese
   nas primeiras posições". O teto é contado no banco, por tese.

**O que este número não é**, e o relatório repete: o gabarito é feito de
enunciados — texto editorial denso, rico em termo raro — e a consulta que uma
pessoa digita não é isso (D-030, §16). Vale como régua de comparação entre
configurações, que é para o que existe; não vale como previsão do que JUR02 vai
entregar a um usuário.
"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Sequence

from . import busca_lexical, busca_vetorial, config, metricas
from .busca_lexical import Configuracao

# Os *k* em que o recall é reportado. O da fase é 20 — o último da lista —, e os
# outros existem porque §2.4 mediu que o perfil desta perna é "está no balaio,
# não está no topo": r@1 de 8% contra r@20 de 57%. Sem as colunas de cima, a
# fusão da etapa 7 não teria contra o que mostrar que melhorou o topo.
KS = (1, 5, 10, 20)

# nDCG é sempre em 10: é a medida sensível a ordem dentro do topo, e §11 a fixa
# nesse k para que as rodadas de todas as etapas sejam comparáveis entre si.
K_NDCG = 10

# A rodada padrão. A primeira é a referência de McNemar e é a régua da fase.
GRADE = (
    Configuracao(teto=None, limiar=busca_lexical.LIMIAR_DF,
                 termos=busca_lexical.TERMOS),
    Configuracao(teto=None, limiar=1.00, termos=8),
)

ROTULOS = {
    (None, busca_lexical.LIMIAR_DF, busca_lexical.TERMOS): "padrão D-030",
    (None, 1.00, 8): "§2.4 — a reprodução",
}

# Faixas de tamanho de acórdão, em chunks da versão ativa. Fixas, e não
# quartis da amostra, porque quartil muda de fronteira quando a amostra muda e
# duas rodadas deixariam de ser comparáveis. Os cortes são ordens de grandeza:
# o acórdão mediano do corpus tem ~6 chunks e o maior tem centenas.
FAIXAS_TAMANHO = ((0, 4), (5, 12), (13, 40), (41, 10 ** 9))


def _nome_da_faixa(minimo: int, maximo: int) -> str:
    return f"{minimo}–{maximo} chunks" if maximo < 10 ** 9 else f"{minimo}+ chunks"


NOMES_TAMANHO = tuple(_nome_da_faixa(a, b) for a, b in FAIXAS_TAMANHO)


# ------------------------------------------------------------------- o caso

@dataclass(frozen=True)
class Faixa:
    """Uma faixa de ouro (P-8), com a seção nomeada — é o corte de §11."""

    secao_id: object
    secao: str
    char_inicio: int
    char_fim: int


@dataclass(frozen=True)
class Caso:
    """Uma tese do gabarito e tudo de que os cortes de §11 precisam.

    `chunks_de_ouro` é quantos chunks da versão ativa encostam em alguma faixa
    desta tese — o teto do nDCG de trecho. Vem do banco porque é propriedade do
    chunking corrente, não do gold: rechunkar muda esse número sem mudar uma
    linha de `avaliacao_gold`, que é exatamente o que D-029 comprou.
    """

    tese_id: object
    acordao_id: object
    enunciado: str
    colegiado: str | None
    faixas: tuple[Faixa, ...] = ()
    secoes: tuple[str, ...] = ()
    chunks_acordao: int = 0
    chunks_de_ouro: int = 0

    @property
    def tem_gold(self) -> bool:
        # Pelas seções, e não pelas faixas: um caso relido de uma rodada gravada
        # tem os nomes das seções e não tem os offsets — e continua sendo, ou
        # não sendo, uma tese com gold. Inventar faixas para reler seria pior.
        return bool(self.secoes)

    @property
    def tamanho(self) -> str:
        for minimo, maximo in FAIXAS_TAMANHO:
            if minimo <= self.chunks_acordao <= maximo:
                return _nome_da_faixa(minimo, maximo)
        return "?"


def casos(
    conn,
    versao: str,
    ano_inicial: int | None = None,
    quantas: int | None = None,
) -> list[Caso]:
    """O conjunto de avaliação inteiro — ou uma amostra determinística dele.

    Entram **todas as teses do recorte com acórdão casado**, inclusive as três
    sem gold de trecho: elas contam no denominador do recall de acórdão, que é
    onde a resposta delas existe. A amostra da etapa 3 exigia gold porque media
    as duas coisas na mesma lista; aqui os denominadores são separados.

    A ordem é `md5(chave_origem)`, como em `busca_lexical.amostra`, e pela mesma
    razão: `--amostra 200` tem de cair sempre nas mesmas 200 teses, e ser prefixo
    do que uma rodada de 500 veria. Sem `quantas`, `LIMIT NULL` traz tudo.
    """
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT js.id, js.acordao_id, js.enunciado, js.colegiado
              FROM jurisprudencia_selecionada js
             WHERE js.ano_acordao >= %s
               AND js.acordao_id IS NOT NULL
             ORDER BY md5(js.chave_origem)
             LIMIT %s
            """,
            (limite, quantas),
        )
        teses = cur.fetchall()
        if not teses:
            return []
        ids = [t[0] for t in teses]
        acordaos = list({t[1] for t in teses})

        cur.execute(
            """
            SELECT g.tese_id, g.secao_id, s.secao, g.char_inicio, g.char_fim
              FROM avaliacao_gold g
              JOIN acordao_secoes s ON s.id = g.secao_id
             WHERE g.tese_id = ANY(%s)
             ORDER BY s.secao, g.char_inicio
            """,
            (ids,),
        )
        faixas: dict[object, list[Faixa]] = {}
        for tese_id, secao_id, secao, inicio, fim in cur.fetchall():
            faixas.setdefault(tese_id, []).append(
                Faixa(secao_id, secao, inicio, fim)
            )

        cur.execute(
            "SELECT acordao_id, count(*) FROM acordao_chunks"
            " WHERE versao_pipeline = %s AND acordao_id = ANY(%s) GROUP BY 1",
            (versao, acordaos),
        )
        tamanho = dict(cur.fetchall())

        # O teto do nDCG de trecho: chunks distintos que encostam no ouro.
        cur.execute(
            """
            SELECT g.tese_id, count(DISTINCT c.id)
              FROM avaliacao_gold g
              JOIN acordao_chunks c
                ON c.secao_id = g.secao_id
               AND c.versao_pipeline = %s
               AND c.char_inicio < g.char_fim AND c.char_fim > g.char_inicio
             WHERE g.tese_id = ANY(%s)
             GROUP BY 1
            """,
            (versao, ids),
        )
        de_ouro = dict(cur.fetchall())

    saida = []
    for tese_id, acordao_id, enunciado, colegiado in teses:
        do_caso = tuple(faixas.get(tese_id, ()))
        secoes: dict[str, None] = {}
        for faixa in do_caso:
            secoes.setdefault(faixa.secao, None)
        saida.append(Caso(
            tese_id, acordao_id, enunciado, colegiado, do_caso, tuple(secoes),
            tamanho.get(acordao_id, 0), de_ouro.get(tese_id, 0),
        ))
    return saida


# ---------------------------------------------------------------- a medição

@dataclass
class Medida:
    """O que uma consulta produziu sob uma configuração.

    Guardar posição, e não acerto, é o que permite recortar e recalcular depois
    sem repetir a rodada — e uma rodada destas custa uma hora.
    """

    caso: Caso
    posicao_acordao: int | None = None
    posicoes_trecho: tuple[int, ...] = ()
    por_secao: dict[str, int] = field(default_factory=dict)
    segundos: float = 0.0
    candidatos: int = 0
    trechos: int = 0
    acordaos: int = 0
    termos: int = 0
    tentativas: int = 1
    so_comuns: bool = False
    # Só a perna vetorial preenche: o tempo de transformar a consulta em vetor,
    # que é do modelo e não do banco. Fica separado de `segundos` porque é
    # `segundos` que se compara com a perna lexical — as duas medindo Postgres —
    # e porque a etapa 5 mediu que este custo é 8,7 ms na placa e 23,3 ms na
    # CPU, ou seja, muda com o hardware e não com a busca.
    segundos_embedding: float = 0.0

    @property
    def posicao_trecho(self) -> int | None:
        return self.posicoes_trecho[0] if self.posicoes_trecho else None


def secoes_de_ouro(trecho: busca_lexical.Trecho, caso: Caso) -> set[str]:
    """As seções de ouro desta tese em que **este** chunk encosta.

    Vazio quer dizer "não é acerto". Existe como função, e não como um bloco
    dentro de `acertos`, porque a etapa 7 precisa da mesma pergunta feita chunk a
    chunk — o material da varredura marca quais itens da união são de ouro, e não
    em que posição eles caíram. Duas definições de "toca o ouro" divergindo em
    silêncio seria o pior jeito de a fusão parecer melhor do que é.
    """
    return {
        faixa.secao for faixa in caso.faixas
        if trecho.secao_id == faixa.secao_id
        and trecho.char_inicio < faixa.char_fim
        and trecho.char_fim > faixa.char_inicio
    }


def acertos(
    trechos: Sequence[busca_lexical.Trecho], caso: Caso
) -> tuple[tuple[int, ...], dict[str, int]]:
    """Posições dos trechos que encostam no ouro, e a primeira de cada seção.

    O critério é **sobreposição**, não contenção, pelo mesmo motivo da etapa 3:
    um chunk que cobre metade da faixa recuperou o trecho que o TCU selecionou, e
    exigir contenção mediria o chunking em vez da busca.

    A segunda saída é o corte por seção de §11 — e ele é por seção *do gold*, não
    do trecho devolvido: a pergunta é "a busca acha o que o TCU selecionou no
    VOTO tão bem quanto o que ele selecionou no RELATÓRIO?".
    """
    posicoes: list[int] = []
    por_secao: dict[str, int] = {}
    for ordem, trecho in enumerate(trechos, start=1):
        tocadas = secoes_de_ouro(trecho, caso)
        if not tocadas:
            continue
        posicoes.append(ordem)
        for secao in tocadas:
            por_secao.setdefault(secao, ordem)
    return tuple(posicoes), por_secao


@dataclass
class Rodada:
    """Uma configuração medida sobre a lista inteira de casos.

    `config` é a da perna lexical ou a de `busca_vetorial`, e as duas cabem aqui
    de propósito: é o que põe a rodada da etapa 6 e a rodada gravada da etapa 4
    na mesma tabela de resultados, vistas pelo mesmo `resumir` e pareadas pelo
    mesmo McNemar. Uma perna que se medisse com código próprio se compararia
    consigo mesma.
    """

    config: object
    medidas: list[Medida] = field(default_factory=list)
    segundos: float = 0.0
    de_arquivo: str = ""      # quando a rodada foi relida em vez de medida

    @property
    def perna(self) -> str:
        return getattr(self.config, "perna", "lexical")

    @property
    def rotulo(self) -> str:
        if self.perna != "lexical":
            return self.config.rotulo
        return ROTULOS.get(
            (self.config.teto, self.config.limiar, self.config.termos), ""
        )

    @property
    def descricao(self) -> str:
        if self.perna != "lexical":
            return self.config.descricao
        limiar = ("sem limiar" if self.config.limiar >= 1
                  else f"limiar {self.config.limiar:.1%}".replace(".0%", "%"))
        teto = f"teto {self.config.teto:,}" if self.config.teto else "sem teto"
        return f"{limiar}, {self.config.termos} termos, {teto}"


def uma_busca(
    conn,
    configuracao,
    versao: str,
    profundidade: int = busca_lexical.PROFUNDIDADE,
    embeddador=None,
    total_chunks: int | None = None,
):
    """Devolve a função que mede **uma** consulta na perna de `configuracao`.

    As duas pernas produzem a mesma `Medida`, e é isso que faz o laço, o
    aquecimento, os cortes de §11 e o pareamento de McNemar serem código único.
    O que muda entre elas cabe nesta função.

    A função devolve o par `(Medida, Busca)`. A `Busca` é o que a etapa 7 precisa
    e a `Medida` não guarda: a **lista** que a perna trouxe, e não só onde o ouro
    caiu nela. Ela é consumida na hora pelo coletor de `fusao` e descartada — os
    300 `Trecho` de 2.423 consultas de cada perna não cabem vivos ao mesmo tempo.
    """
    if getattr(configuracao, "perna", "lexical") == "vetorial":
        if embeddador is None:
            raise ValueError("a perna vetorial precisa de um embeddador")

        def medir(caso: Caso):
            busca = busca_vetorial.buscar(
                conn, caso.enunciado, embeddador=embeddador,
                variante=configuracao.variante, k=profundidade,
                ef_search=configuracao.ef_search,
                # `indice=""` é "esta rodada é a busca exata". Na etapa 6 isso
                # era estado do banco — a rodada aconteceu antes de o índice
                # existir. Na etapa 7 é uma escolha da varredura, e por isso
                # precisa ser dita à busca, não só carimbada no relatório.
                exata=configuracao.exata,
            )
            lista = busca.acordaos
            posicoes, por_secao = acertos(busca.trechos, caso)
            return Medida(
                caso=caso,
                posicao_acordao=metricas.posicao(lista, {caso.acordao_id}),
                posicoes_trecho=posicoes,
                por_secao=por_secao,
                segundos=busca.segundos,
                segundos_embedding=busca.segundos_embedding,
                # A perna vetorial não tem "candidatos": o índice não casa e
                # depois ranqueia, ele devolve os k mais próximos. O que se lê é
                # a profundidade, sempre — e é por isso que a coluna sai igual em
                # toda linha, e não porque alguém esqueceu de preenchê-la.
                candidatos=len(busca.trechos),
                trechos=len(busca.trechos),
                acordaos=len(lista),
            ), busca
        return medir

    if total_chunks is None:
        total_chunks = busca_lexical.total_chunks_da_df(conn, versao)

    def medir(caso: Caso):
        busca = busca_lexical.buscar(
            conn, caso.enunciado, versao=versao, teto=configuracao.teto,
            k=profundidade, limiar=configuracao.limiar,
            quantos_termos=configuracao.termos, total_chunks=total_chunks,
        )
        lista = busca.acordaos
        posicoes, por_secao = acertos(busca.trechos, caso)
        return Medida(
            caso=caso,
            posicao_acordao=metricas.posicao(lista, {caso.acordao_id}),
            posicoes_trecho=posicoes,
            por_secao=por_secao,
            segundos=busca.segundos,
            candidatos=busca.candidatos,
            trechos=len(busca.trechos),
            acordaos=len(lista),
            termos=len(busca.selecao.escolhidos),
            tentativas=busca.tentativas,
            so_comuns=busca.selecao.so_comuns,
        ), busca
    return medir


@dataclass
class Aquecimento:
    """As consultas descartadas antes de medir — e a latência delas.

    Elas eram lixo na etapa 4 e deixam de ser aqui: §7 do plano pede que a perna
    vetorial seja medida **com cache frio e quente**, reportando as duas, porque
    o índice HNSW não cabe no `shared_buffers` e a latência dele é de I/O
    aleatório. O aquecimento já é a medida fria — só faltava não jogá-la fora.
    """

    quantas: int = 0
    latencias: list[float] = field(default_factory=list)

    @property
    def mediana(self) -> float:
        return metricas.percentil(self.latencias, 0.5) if self.latencias else 0.0

    @property
    def p95(self) -> float:
        return metricas.percentil(self.latencias, 0.95) if self.latencias else 0.0


def aquecer(
    conn,
    casos_: Sequence[Caso],
    configuracao,
    versao: str,
    quantas: int = 50,
    profundidade: int = busca_lexical.PROFUNDIDADE,
    embeddador=None,
) -> Aquecimento:
    """Consultas rodadas e jogadas fora, só para o banco esquentar.

    Sem isso a coluna de latência mede o disco, não a busca: medido nesta
    máquina, a mesma consulta leva **3,83 s** com o contêiner recém-iniciado e
    **0,23 s** na segunda vez — 16× de diferença, e o número frio é o que
    apareceria no relatório se a rodada começasse do zero. O corpus tem 6,78 GB
    contra 128 MB de `shared_buffers`, então o que decide é o cache de página do
    sistema, e ele se perde a cada `docker compose down`.

    As consultas do aquecimento são as primeiras da própria amostra, e o
    relatório declara quantas foram: elas ficam mais rápidas do que ficariam, e
    são 2% de uma rodada completa.
    """
    quantas = min(quantas, len(casos_))
    medir = uma_busca(conn, configuracao, versao, profundidade, embeddador)
    resultado = Aquecimento(quantas=quantas)
    for caso in casos_[:quantas]:
        resultado.latencias.append(medir(caso)[0].segundos)
    return resultado


def rodar(
    conn,
    casos_: Sequence[Caso],
    configuracao,
    versao: str,
    k: int = busca_lexical.K,
    profundidade: int = busca_lexical.PROFUNDIDADE,
    silencioso: bool = False,
    rotulo: str = "",
    embeddador=None,
    coletor=None,
    nome_no_material: str = "",
) -> Rodada:
    """Uma perna sobre cada consulta, uma configuração, uma passada.

    `coletor` é o da etapa 7: um `fusao.Coletor` que recebe a lista recuperada de
    cada consulta e a converte, no ato, para o índice local do material da
    varredura. Sem ele o laço é o da etapa 4, palavra por palavra — a passada de
    banco é a mesma, e o que a fusão custa a mais é a conversão, não a busca.
    """
    rodada = Rodada(config=configuracao)
    medir = uma_busca(conn, configuracao, versao, profundidade, embeddador)
    nome = nome_no_material or rotulo
    inicio = time.monotonic()

    for ordem, caso in enumerate(casos_, start=1):
        medida, busca = medir(caso)
        rodada.medidas.append(medida)
        if coletor is not None:
            coletor.registrar(nome, caso, busca.trechos, medida)
        if not silencioso and ordem % 100 == 0:
            decorrido = time.monotonic() - inicio
            falta = decorrido / ordem * (len(casos_) - ordem)
            print(f"    [{rotulo or rodada.rotulo}] {ordem:,}/{len(casos_):,} "
                  f"— {decorrido / 60:,.1f} min, faltam ~{falta / 60:,.0f} min",
                  flush=True)

    rodada.segundos = time.monotonic() - inicio
    return rodada


# ------------------------------------------------------------------ agregação

@dataclass
class Resumo:
    """As métricas de §11 sobre um conjunto qualquer de medidas.

    Um corte do relatório é isto aplicado a um filtro da mesma lista — nunca uma
    rodada nova. É o que garante que o número do corte e o número da média saiam
    da mesma execução da busca.
    """

    consultas: int = 0
    com_gold: int = 0
    recall: dict[int, float] = field(default_factory=dict)
    mrr: float = 0.0
    ndcg: float = 0.0
    recall_trecho: dict[int, float] = field(default_factory=dict)
    ndcg_trecho: float = 0.0
    mediana: float = 0.0
    p95: float = 0.0
    pior: float = 0.0
    candidatos: float = 0.0
    rasas: int = 0
    vazias: int = 0
    reintroduzidas: int = 0
    so_comuns: int = 0


def resumir(
    medidas: Sequence[Medida], k: int = busca_lexical.K, ks: Sequence[int] = KS
) -> Resumo:
    posicoes = [m.posicao_acordao for m in medidas]
    com_gold = [m for m in medidas if m.caso.tem_gold]
    trecho = [m.posicao_trecho for m in com_gold]
    latencias = [m.segundos for m in medidas]

    # O nDCG de trecho normaliza pelo teto de cada tese; uma tese cujo ouro não
    # cabe em chunk nenhum não tem ideal contra o que comparar e fica de fora.
    normalizaveis = [m for m in com_gold if m.caso.chunks_de_ouro]
    return Resumo(
        consultas=len(medidas),
        com_gold=len(com_gold),
        recall={j: metricas.recall(posicoes, j) for j in ks},
        mrr=metricas.mrr(posicoes),
        ndcg=(sum(metricas.ndcg([p], K_NDCG) for p in posicoes) / len(posicoes)
              if posicoes else 0.0),
        recall_trecho={j: metricas.recall(trecho, j) for j in ks},
        ndcg_trecho=(
            sum(metricas.ndcg(m.posicoes_trecho, K_NDCG, m.caso.chunks_de_ouro)
                for m in normalizaveis) / len(normalizaveis)
            if normalizaveis else 0.0
        ),
        mediana=metricas.percentil(latencias, 0.5),
        p95=metricas.percentil(latencias, 0.95),
        pior=metricas.percentil(latencias, 1.0),
        candidatos=metricas.percentil([m.candidatos for m in medidas], 0.5),
        rasas=sum(1 for m in medidas if m.acordaos < k),
        vazias=sum(1 for m in medidas if not m.trechos),
        reintroduzidas=sum(1 for m in medidas if m.tentativas > 1),
        so_comuns=sum(1 for m in medidas if m.so_comuns),
    )


def recall_profundo(medidas: Sequence[Medida], ks: Sequence[int]) -> list[tuple]:
    """Recall em *k* cada vez maior, até "em qualquer posição lida".

    Responde à pergunta que separa dois problemas diferentes com o mesmo
    sintoma: quando o acórdão certo não está no top-20, **ele está no conjunto
    recuperado e mal ordenado, ou não foi recuperado?** As duas coisas se
    consertam de maneiras opostas — a primeira com fusão e re-ranking, que é o
    que as etapas 6 e 7 fazem; a segunda, com outra forma de recuperar.

    A última linha é o teto desta perna na profundidade lida: nenhum
    re-ranqueamento, por melhor que seja, sobe o que não foi trazido.
    """
    posicoes = [m.posicao_acordao for m in medidas]
    total = len(posicoes) or 1
    saida = [(f"top-{j}", metricas.recall(posicoes, j)) for j in ks]
    saida.append(("qualquer posição lida",
                  sum(1 for p in posicoes if p) / total))
    return saida


def discordancias(
    referencia: Sequence[Medida], outra: Sequence[Medida], k: int
) -> tuple[int, int]:
    """(perdidas, ganhas) no top-*k* de acórdão, consulta a consulta.

    As duas rodadas viram as mesmas consultas, na mesma ordem — é o que torna o
    teste pareado de McNemar aplicável, e o que faz uma diferença de 2 pontos
    entre 2.423 consultas ser legível como diferença ou como sorteio.

    O pareamento é conferido em vez de suposto: duas listas fora de ordem dariam
    um z perfeitamente formatado e sem sentido nenhum, comparando a consulta de
    uma tese com a resposta de outra.

    A comparação é por `str` porque as duas rodadas podem não ter vindo do mesmo
    lugar: uma medida agora traz `UUID` do banco, e uma relida de um `.csv` traz
    texto. Comparar os objetos crus faria toda comparação entre uma rodada nova e
    uma gravada — que é exatamente o que a etapa 6 faz contra a etapa 4 — falhar
    dizendo que as consultas são outras.
    """
    if [str(m.caso.tese_id) for m in referencia] != [str(m.caso.tese_id) for m in outra]:
        raise ValueError(
            "as duas rodadas não viram as mesmas consultas na mesma ordem; "
            "McNemar pareado não se aplica"
        )
    perdidas = ganhas = 0
    for antes, agora in zip(referencia, outra):
        tinha = antes.posicao_acordao is not None and antes.posicao_acordao <= k
        tem = agora.posicao_acordao is not None and agora.posicao_acordao <= k
        perdidas += tinha and not tem
        ganhas += tem and not tinha
    return perdidas, ganhas


def _por(medidas: Sequence[Medida], chave) -> dict[str, list[Medida]]:
    grupos: dict[str, list[Medida]] = {}
    for medida in medidas:
        for valor in chave(medida):
            grupos.setdefault(valor, []).append(medida)
    return grupos


def por_colegiado(medidas: Sequence[Medida]) -> dict[str, list[Medida]]:
    return _por(medidas, lambda m: (m.caso.colegiado or "—",))


def por_tamanho(medidas: Sequence[Medida]) -> dict[str, list[Medida]]:
    return _por(medidas, lambda m: (m.caso.tamanho,))


def por_secao_do_gold(medidas: Sequence[Medida]) -> dict[str, list[Medida]]:
    """Uma tese cujo ouro está no RELATÓRIO **e** no VOTO conta nos dois grupos.

    Não é dupla contagem por descuido: é a pergunta certa. O padrão do TCU é o
    voto transcrever a instrução (D-029), e o que se quer saber é se a busca acha
    o trecho *naquela* seção — a resposta de cada seção é medida contra as faixas
    daquela seção, em `recall_por_secao`.
    """
    return _por(medidas, lambda m: m.caso.secoes)


def recall_por_secao(medidas: Sequence[Medida], secao: str, k: int) -> float:
    """Recall de trecho restrito às faixas de uma seção — o que testa P-3.

    Sem a restrição, uma tese com ouro nas duas seções seria contada como acerto
    de `RELATORIO` por causa de um chunk do `VOTO`, e o corte não mediria nada.
    """
    if not medidas:
        return 0.0
    acertos_ = sum(1 for m in medidas
                   if secao in m.por_secao and m.por_secao[secao] <= k)
    return acertos_ / len(medidas)


# ------------------------------------------------------------------- registro
#
# Uma rodada completa custa mais de uma hora de banco. O que ela produz não pode
# ser só um relatório em texto: a pergunta seguinte — "e se eu cortasse por
# outra coisa?" — não pode exigir remedir. Daí a execução ser gravada em dois
# arquivos de mesmo nome, ao lado do relatório:
#
#   .csv   uma linha por consulta e por configuração — o dado
#   .json  o que vale para a rodada inteira: parâmetros, tempos, carimbos
#
# `carregar_execucao` reconstrói as rodadas a partir dos dois e devolve o mesmo
# relatório, sem tocar na busca. O que **não** volta são os offsets das faixas de
# ouro (só os nomes das seções sobrevivem) e o enunciado da consulta: nada no
# relatório depende deles, e gravá-los seria copiar o gabarito para dentro do
# resultado.

CABECALHO_CSV = (
    "cfg", "configuracao", "tese_id", "acordao_id", "colegiado", "secoes_gold",
    "chunks_acordao", "chunks_de_ouro", "pos_acordao", "posicoes_trecho",
    "por_secao", "segundos", "candidatos", "trechos", "acordaos", "termos",
    "tentativas", "so_comuns", "segundos_embedding",
)


def _spec_da_config(rodada: Rodada, indice: int) -> dict:
    """Como a configuração de uma rodada é gravada no `.json`.

    Cada perna grava os seus parâmetros e nomeia a perna. A leitura é por nome —
    e não por posição ou por adivinhação de campo —, para que um `.json` da
    etapa 4 continue voltando inteiro depois de a etapa 6 acrescentar campos que
    ele não tem.
    """
    comum = {"cfg": chr(65 + indice), "perna": rodada.perna,
             "segundos": round(rodada.segundos, 3), "consultas": len(rodada.medidas)}
    if rodada.perna == "fusão":
        return {**comum, "pernas": list(rodada.config.pernas),
                "pesos": list(rodada.config.pesos), "k_rrf": rodada.config.k}
    if rodada.perna == "vetorial":
        return {**comum, "modelo": rodada.config.modelo,
                "versao_chunking": rodada.config.versao,
                "com_prefixo": rodada.config.com_prefixo,
                "ef_search": rodada.config.ef_search,
                "indice": rodada.config.indice}
    return {**comum, "limiar": rodada.config.limiar,
            "termos": rodada.config.termos, "teto": rodada.config.teto}


def _config_do_spec(spec: dict):
    if spec.get("perna") == "fusão":
        from . import fusao

        return fusao.Configuracao(
            pernas=tuple(spec["pernas"]), pesos=tuple(spec["pesos"]),
            k=spec["k_rrf"],
        )
    if spec.get("perna", "lexical") == "vetorial":
        # `versao_chunking` e `com_prefixo` só existem a partir da etapa 8. Um
        # `.json` das etapas 6 ou 7 volta com os padrões, que são os valores que
        # aquela rodada de fato usou — a leitura por nome com padrão é o que
        # permite a régua da fase continuar sendo relida sem ser reescrita.
        meta = spec.get("meta") or {}
        return busca_vetorial.Configuracao(
            modelo=spec["modelo"], ef_search=spec["ef_search"],
            indice=spec.get("indice"),
            versao=spec.get("versao_chunking") or meta.get("versao") or "",
            com_prefixo=spec.get("com_prefixo", True),
        )
    return Configuracao(teto=spec["teto"], limiar=spec["limiar"],
                        termos=spec["termos"])


def salvar_execucao(rodadas: Sequence[Rodada], destino: Path, meta: dict) -> Path:
    """Grava `destino.csv` e `destino.json`. Devolve o caminho do CSV."""
    caminho_csv = destino.with_suffix(".csv")
    with caminho_csv.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(CABECALHO_CSV)
        for indice, rodada in enumerate(rodadas):
            for m in rodada.medidas:
                escritor.writerow((
                    chr(65 + indice), rodada.descricao, m.caso.tese_id,
                    m.caso.acordao_id, m.caso.colegiado or "",
                    " ".join(m.caso.secoes), m.caso.chunks_acordao,
                    m.caso.chunks_de_ouro, m.posicao_acordao or "",
                    " ".join(str(p) for p in m.posicoes_trecho),
                    " ".join(f"{s}:{p}" for s, p in sorted(m.por_secao.items())),
                    f"{m.segundos:.4f}", m.candidatos, m.trechos, m.acordaos,
                    m.termos, m.tentativas, int(m.so_comuns),
                    f"{m.segundos_embedding:.4f}",
                ))
    destino.with_suffix(".json").write_text(
        json.dumps({
            **meta,
            "configuracoes": [_spec_da_config(r, i) for i, r in enumerate(rodadas)],
        }, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    return caminho_csv


def carregar_execucao(destino: Path) -> tuple[list[Rodada], dict]:
    """Relê uma execução gravada — as rodadas e os parâmetros dela.

    É o que permite acrescentar um corte ao relatório e reemitir sobre a medição
    que já existe, em vez de gastar outra hora de banco medindo de novo a mesma
    coisa. O caminho pode ser o `.csv`, o `.json` ou o nome sem extensão.
    """
    base = destino.with_suffix("")
    meta = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
    por_cfg: dict[str, Rodada] = {}
    for spec in meta["configuracoes"]:
        por_cfg[spec["cfg"]] = Rodada(
            # A versão de chunking da execução inteira desce para o spec: um
            # `.json` anterior à etapa 8 não a tem por configuração, mas a tem
            # no meta, e é dali que a variante daquela rodada se reconstrói.
            config=_config_do_spec({**spec, "meta": meta}),
            segundos=spec["segundos"],
            de_arquivo=base.name,
        )

    with base.with_suffix(".csv").open(encoding="utf-8", newline="") as f:
        for linha in csv.DictReader(f):
            secoes = tuple(linha["secoes_gold"].split()) if linha["secoes_gold"] else ()
            caso = Caso(
                linha["tese_id"], linha["acordao_id"], "",
                linha["colegiado"] or None, (), secoes,
                int(linha["chunks_acordao"]), int(linha["chunks_de_ouro"]),
            )
            por_secao = {}
            for par in linha["por_secao"].split():
                nome, _, posicao = par.rpartition(":")
                por_secao[nome] = int(posicao)
            por_cfg[linha["cfg"]].medidas.append(Medida(
                caso=caso,
                posicao_acordao=int(linha["pos_acordao"]) if linha["pos_acordao"] else None,
                posicoes_trecho=tuple(int(p) for p in linha["posicoes_trecho"].split()),
                por_secao=por_secao,
                segundos=float(linha["segundos"]),
                candidatos=int(linha["candidatos"]),
                trechos=int(linha["trechos"]),
                acordaos=int(linha["acordaos"]),
                termos=int(linha["termos"]),
                tentativas=int(linha["tentativas"]),
                so_comuns=linha["so_comuns"] == "1",
                # A coluna nasceu na etapa 6; um CSV da etapa 4 não a tem, e
                # relê inteiro sem ela.
                segundos_embedding=float(linha.get("segundos_embedding") or 0.0),
            ))
    return [por_cfg[spec["cfg"]] for spec in meta["configuracoes"]], meta


# ------------------------------------------------------------------ relatório

def cabecalho(conn, versao: str, ano_inicial: int | None = None,
              variantes: Sequence = ()) -> dict:
    """Os carimbos que §11 exige em todo relatório de avaliação.

    Data do corpus, procedência do gabarito, versão do chunking e estado da
    `lexema_df`. Os campos da perna vetorial e da fusão aparecem vazios até a
    etapa 6 — vazios e nomeados, para que uma rodada futura não seja confundida
    com esta.
    """
    from .avaliacao import arquivo_carregado, procedencia
    from .download import caminho_de

    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    dados: dict = {"versao": versao, "recorte": limite}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), min(data_sessao), max(data_sessao) FROM acordaos"
        )
        dados["acordaos"], dados["primeira"], dados["ultima"] = cur.fetchone()
        cur.execute(
            "SELECT max(baixado_em) FROM ingestao_arquivos WHERE base = 'Acórdãos'"
        )
        dados["corpus_baixado"] = cur.fetchone()[0]
    dados["df"] = busca_lexical.estatisticas_df(conn, versao)
    url = arquivo_carregado(conn)
    dados["gabarito"] = (
        (procedencia(conn, url, caminho_de(url)) or {}) if url else {}
    )

    # A perna vetorial carimba o que muda o resultado dela: qual modelo, quantos
    # vetores, e se existe índice. As três coisas são invisíveis na resposta —
    # uma tabela pela metade e uma busca sem índice devolvem listas plausíveis.
    from . import busca_vetorial as bv
    from . import embedding as emb

    # As variantes vêm das rodadas, e não da configuração padrão. Até a etapa 7
    # dava na mesma — havia uma só. A partir da etapa 8 o cabeçalho tem de dizer
    # quantos vetores e que índice **cada** experimento do relatório tinha, ou
    # ele estaria carimbando o estado de um e descrevendo os números de outro.
    if not variantes:
        variantes = (emb.Variante(config.MODELO_EMBEDDING, versao),)
    dados["vetores"] = []
    for variante in variantes:
        no_recorte = emb.chunks_a_embeddar(conn, variante.versao)
        vetores = bv.quantos_vetores(conn, variante)
        dados["vetores"].append({
            "modelo": variante.modelo,
            "rotulo": variante.rotulo,
            "dimensao": variante.dimensao,
            "vetores": vetores,
            "recorte": no_recorte,
            "completo": vetores >= no_recorte,
            "indice": bv.existe_indice(conn, variante),
            "fora": list(emb.SECOES_FORA),
        })
    return dados


# Largura da coluna de rótulo nas tabelas. Era 22 até a etapa 7, e a etapa 8 a
# alargou por necessidade, não por gosto: com três variantes de embedding no
# mesmo relatório, `multilingual-e5-small · ef 1000` e a mesma coisa com outro
# alvo de chunk truncavam para a **mesma** string. Duas linhas indistinguíveis
# numa tabela de comparação são pior do que uma tabela feia.
LARGURA_ROTULO = 26


def rotulo_curto(indice: int, rodada) -> str:
    """`A · e5s a1800 · ef 1000` — o nome de uma rodada na coluna da tabela.

    Existe como função por dois motivos, e o segundo custou uma rodada. O
    primeiro é que a etapa 8 pôs variantes no rótulo e a truncagem passou a
    poder apagar justamente o que distingue duas linhas. O segundo é que o corte
    estava escrito à mão em quatro lugares, com o número 22 repetido — e trocar
    o número por uma constante dentro de uma f-string aninha chaves, que o
    Python lê como conjunto e não como índice de fatia. O relatório inteiro
    morria na última tabela, depois da varredura já ter rodado.
    """
    return f"{chr(65 + indice)} · {rodada.rotulo or rodada.descricao}"[
        :LARGURA_ROTULO]


def _linha_metricas(nome: str, r: Resumo, ks: Sequence[int] = KS) -> str:
    recalls = " ".join(f"{100 * r.recall[j]:>5.1f}%" for j in ks)
    return (
        f"  {nome:<{LARGURA_ROTULO}} {r.consultas:>6,} | {recalls} {r.mrr:>6.3f} {r.ndcg:>7.3f}"
        f" | {100 * r.recall_trecho[ks[-1]]:>6.1f}% {r.ndcg_trecho:>7.3f}"
        f" | {r.mediana:>7.2f}s {r.p95:>7.2f}s {r.pior:>7.2f}s"
    )


def _cabecalho_metricas(ks: Sequence[int] = KS, k: int = busca_lexical.K) -> str:
    recalls = " ".join(f"{'r@' + str(j):>6}" for j in ks)
    return (
        f"  {'':<{LARGURA_ROTULO}} {'consul':>6} | {recalls} {'MRR':>6} {'nDCG10':>7}"
        f" | {'r@' + str(k):>7} {'nDCG10':>7} | {'mediana':>8} {'p95':>8} {'pior':>8}"
    )


def relatorio(
    conn,
    rodadas: Sequence[Rodada],
    versao: str,
    k: int = busca_lexical.K,
    profundidade: int = busca_lexical.PROFUNDIDADE,
    ano_inicial: int | None = None,
    total_recorte: int | None = None,
    aquecimento: Aquecimento | int = 0,
    reemitido_de: object = None,
    titulo: str = "",
    extra: str = "",
) -> str:
    # Uma entrada por variante distinta entre as rodadas vetoriais, na ordem em
    # que aparecem. `dict.fromkeys` porque cinco `ef_search` do mesmo
    # experimento são cinco rodadas e **uma** variante — repetir o bloco cinco
    # vezes seria ruído com cara de informação.
    variantes = tuple(dict.fromkeys(
        r.config.variante for r in rodadas
        if r.perna == "vetorial" and hasattr(r.config, "variante")
    ))
    dados = cabecalho(conn, versao, ano_inicial, variantes)
    df = dados["df"]
    gab = dados["gabarito"]
    principal = rodadas[0]
    medidas = principal.medidas
    resumo = resumir(medidas, k)
    sem_gold = [m for m in medidas if not m.caso.tem_gold]
    if isinstance(aquecimento, int):
        aquecimento = Aquecimento(quantas=aquecimento)
    vetoriais = [r for r in rodadas if r.perna == "vetorial"]

    linhas = [
        "=" * 104,
        (titulo or ("FASE 2 · ETAPA 7 — A FUSÃO RRF CONTRA A MELHOR PERNA SOZINHA"
                    if any(r.perna == "fusão" for r in rodadas) else
                    "FASE 2 · ETAPA 6 — A PERNA VETORIAL, SOZINHA, CONTRA A RÉGUA"
                    if vetoriais else
                    "FASE 2 · ETAPA 4 — A RÉGUA: RECALL DA PERNA LEXICAL SOBRE O "
                    "RECORTE INTEIRO"))
        + f"  {datetime.now():%Y-%m-%d %H:%M}",
        "=" * 104,
        "",
        "Cabeçalho obrigatório (§11)",
        f"  corpus .............. {dados['acordaos']:,} acórdãos, "
        f"{dados['primeira']} a {dados['ultima']}",
        f"  congelado em ........ {dados['corpus_baixado']}  (D-026)",
        f"  chunking ............ {versao} — {df.get('chunks_agora') or 0:,} chunks",
        f"  lexema_df ........... {df.get('lexemas') or 0:,} lexemas, "
        f"calculada em {df.get('atualizado_em') or '—'}",
        f"  gabarito ............ Jurisprudência Selecionada, sha256 "
        f"{str(gab.get('hash_arquivo', '?'))[:16]}…",
        f"  baixado em .......... {gab.get('baixado_em', '?')} "
        f"[{gab.get('origem_da_data', '?')}]",
        f"  consultas ........... {len(medidas):,}"
        + (f" de {total_recorte:,}" if total_recorte and total_recorte != len(medidas)
           else "")
        + f" teses do recorte {dados['recorte']}+ com acórdão casado",
        f"  com gold de trecho .. {resumo.com_gold:,}  "
        f"({len(sem_gold):,} sem — D-029, fora do denominador de trecho)",
        f"  aquecimento ......... {aquecimento.quantas:,} consultas rodadas e "
        "descartadas antes de medir (cache de página)"
        + (f" — mediana fria {aquecimento.mediana:.2f}s, p95 {aquecimento.p95:.2f}s"
           if aquecimento.latencias else ""),
    ]
    if vetoriais:
        for vetor in dados["vetores"]:
            indice = vetor["indice"] or (
                "AUSENTE — busca exata por varredura; a latência não é a do sistema"
            )
            linhas += [
                f"  variante ............ {vetor['rotulo']} — "
                f"{vetor['dimensao']} dim, halfvec (P-1/§2.6)",
                f"    vetores no banco .. {vetor['vetores']:,} de "
                f"{vetor['recorte']:,} chunks do recorte de P-3"
                + ("" if vetor["completo"] else "  !! COBERTURA INCOMPLETA"),
                f"    índice ............ {indice}",
            ]
        linhas += [
            "  ef_search ........... "
            # "exata" e não o número: a perna sem índice tem um `ef_search`
            # gravado, ele só não é usado por ninguém. Imprimir 300 ali seria
            # carimbar um parâmetro que aquela rodada não obedeceu.
            # `dict.fromkeys` e não `set`: a ordem é a das rodadas, e o mesmo
            # `ef_search` aparece duas vezes quando a etapa compara a variante
            # nova com a mesma perna relida de um material (etapa 8).
            + ", ".join(dict.fromkeys(
                "exata" if r.config.exata else str(r.config.ef_search)
                for r in vetoriais))
            + f"  (efetivo; o piso é o próprio k de leitura, {profundidade})",
            "  recorte de P-3 ...... corpus menos "
            + ", ".join(vetor["fora"])
            + " — a perna lexical continua cobrindo tudo",
        ]
    else:
        linhas += [
            "  variante ............ —  (perna vetorial: etapa 6)",
            "  precisão ............ —  (fp16/fp32: etapa 5)",
            "  recorte de P-3 ...... —  (a perna lexical cobre todas as seções)",
        ]
    fundidas = [r for r in rodadas if r.perna == "fusão"]
    if fundidas:
        cfg = fundidas[0].config
        pesos = ", ".join(f"{nome} {peso:g}"
                          for nome, peso in zip(cfg.pernas, cfg.pesos))
        linhas.append(f"  fusão ............... RRF k = {cfg.k}, pesos {pesos}")
    else:
        linhas.append(
            "  fusão ............... —  pesos —, k —, ef_search —  (etapa 7)"
        )
    linhas += [
        f"  recall medido em .... k = {k} acórdãos distintos, "
        f"profundidade de {profundidade} trechos por consulta",
    ]
    if reemitido_de:
        # Um relatório re-renderizado a partir das medidas gravadas não é uma
        # rodada nova, e não pode se parecer com uma: os números são os daquela
        # medição, e a data no topo é só a da impressão.
        linhas.append(f"  reemitido ........... de uma execução medida em "
                      f"{reemitido_de}; nenhuma busca rodou de novo")
    linhas += [
        "",
        "Configurações medidas, sobre exatamente as mesmas consultas",
    ]
    for indice, rodada in enumerate(rodadas):
        if rodada.de_arquivo:
            # Uma rodada relida do disco não foi medida agora, e dizer isso é o
            # que separa "comparação pareada" de "comparação com um número de
            # outro lugar". As consultas são as mesmas, na mesma ordem — é o que
            # `discordancias` confere antes de aplicar McNemar —, mas o banco
            # estava em outro estado e a latência é de outra tarde.
            marca = f"  <- relida de {rodada.de_arquivo}, não medida agora"
        elif not indice:
            marca = "  <- a rodada desta etapa"
        else:
            marca = ""
        linhas.append(f"  {chr(65 + indice)} · {rodada.descricao}"
                      f"{f' ({rodada.rotulo})' if rodada.rotulo else ''}"
                      f" · perna {rodada.perna}{marca}")
    linhas += [
        "",
        "Resultado — acórdão à esquerda, trecho à direita, latência do Postgres",
        _cabecalho_metricas(KS, k),
    ]
    for indice, rodada in enumerate(rodadas):
        linhas.append(_linha_metricas(
            rotulo_curto(indice, rodada),
            resumir(rodada.medidas, k),
        ))

    if len(rodadas) > 1:
        linhas += [
            "",
            "Diferença entre as configurações, pareada consulta a consulta (McNemar)",
            f"  {'':<{LARGURA_ROTULO}} {'perdeu':>7} {'ganhou':>7} {'z':>7}   leitura",
        ]
        for indice, rodada in enumerate(rodadas[1:], start=1):
            perdidas, ganhas = discordancias(medidas, rodada.medidas, k)
            z = metricas.mcnemar(perdidas, ganhas)
            leitura = ("diferença real" if abs(z) > 2
                       else "empate dentro do ruído")
            linhas.append(
                f"  {chr(65 + indice)} contra A{'':<12} {perdidas:>7,} {ganhas:>7,} "
                f"{z:>7.1f}   {leitura}"
            )

    linhas += [
        "",
        "Onde está o acórdão certo quando não está no topo — recuperação contra",
        "ordenação. A última linha é o teto desta perna na profundidade lida:",
        "nenhum re-ranqueamento sobe o que não foi trazido.",
        f"  {'':<{LARGURA_ROTULO}}" + "".join(f" {chr(65 + i):>8}" for i in range(len(rodadas))),
    ]
    profundos = [recall_profundo(r.medidas, (k, 50, 100)) for r in rodadas]
    for indice, (nome, _) in enumerate(profundos[0]):
        valores = "".join(f" {100 * p[indice][1]:>7.1f}%" for p in profundos)
        linhas.append(f"  {nome:<{LARGURA_ROTULO}}{valores}")

    linhas += [
        "",
        f"Corte por colegiado — o viés de §2.1 ({principal.rotulo or 'configuração A'})",
        _cabecalho_metricas(KS, k),
    ]
    grupos = por_colegiado(medidas)
    for nome, subconjunto in sorted(grupos.items(),
                                    key=lambda par: -len(par[1])):
        linhas.append(_linha_metricas(nome[:LARGURA_ROTULO], resumir(subconjunto, k)))

    linhas += [
        "",
        "Corte por seção do gold — o que testa P-3 diretamente",
        "  Uma tese com ouro em duas seções entra nas duas linhas; o recall de",
        "  trecho de cada linha só conta acertos nas faixas daquela seção.",
        f"  {'seção':<{LARGURA_ROTULO}} {'teses':>7} | {'r@' + str(k) + ' acórd':>10}"
        f" {'r@' + str(k) + ' trecho':>11} {'MRR':>7}",
    ]
    for secao, subconjunto in sorted(por_secao_do_gold(medidas).items(),
                                     key=lambda par: -len(par[1])):
        parcial = resumir(subconjunto, k)
        linhas.append(
            f"  {secao:<{LARGURA_ROTULO}} {len(subconjunto):>7,} | "
            f"{100 * parcial.recall[k]:>9.1f}% "
            f"{100 * recall_por_secao(subconjunto, secao, k):>10.1f}% "
            f"{parcial.mrr:>7.3f}"
        )

    linhas += [
        "",
        "Corte por tamanho do acórdão — em chunks da versão ativa",
        _cabecalho_metricas(KS, k),
    ]
    grupos_tamanho = por_tamanho(medidas)
    for nome in NOMES_TAMANHO:
        subconjunto = grupos_tamanho.get(nome)
        if subconjunto:
            linhas.append(_linha_metricas(nome, resumir(subconjunto, k)))

    lexicais = [(i, r) for i, r in enumerate(rodadas) if r.perna == "lexical"]
    if lexicais:
        linhas += [
            "",
            "Comportamento da perna lexical — o que cada configuração de fato procurou",
            f"  {'':<{LARGURA_ROTULO}} {'termos':>7} {'candidat':>9} {'rasas':>6} {'vazias':>7}"
            f" {'reintro':>8} {'comuns':>7} {'minutos':>8}",
        ]
        for indice, rodada in lexicais:
            parcial = resumir(rodada.medidas, k)
            termos = metricas.percentil([m.termos for m in rodada.medidas], 0.5)
            linhas.append(
                f"  {rotulo_curto(indice, rodada):<{LARGURA_ROTULO}}"
                f" {termos:>7.0f} {parcial.candidatos:>9,.0f} {parcial.rasas:>6,}"
                f" {parcial.vazias:>7,} {parcial.reintroduzidas:>8,}"
                f" {parcial.so_comuns:>7,} {rodada.segundos / 60:>8,.1f}"
            )
        linhas += [
            "  termos ...... mediana dos lexemas que sobraram da seleção por raridade",
            "  candidat .... mediana do conjunto que chega ao ranqueamento",
            f"  rasas ....... menos de {k} acórdãos distintos em {profundidade} trechos",
            "  reintro ..... precisaram reintroduzir termos da reserva (P-5, passo 6)",
            "  comuns ...... nenhum termo abaixo do limiar; banda em torno do mais raro",
            "",
        ]

    if vetoriais:
        linhas += [
            "",
            "Comportamento da perna vetorial — onde o tempo foi, e quanto o índice",
            "de fato entregou",
            f"  {'':<{LARGURA_ROTULO}} {'trechos':>8} {'acórdãos':>9} {'rasas':>6}"
            f" {'banco md':>9} {'embed md':>9} {'minutos':>8}",
        ]
        for indice, rodada in enumerate(rodadas):
            if rodada.perna != "vetorial":
                continue
            parcial = resumir(rodada.medidas, k)
            trechos = metricas.percentil([m.trechos for m in rodada.medidas], 0.5)
            acordaos = metricas.percentil([m.acordaos for m in rodada.medidas], 0.5)
            embed = metricas.percentil(
                [m.segundos_embedding for m in rodada.medidas], 0.5
            )
            linhas.append(
                f"  {rotulo_curto(indice, rodada):<{LARGURA_ROTULO}}"
                f" {trechos:>8,.0f} {acordaos:>9,.0f} {parcial.rasas:>6,}"
                f" {parcial.mediana * 1000:>8,.0f}ms {embed * 1000:>8,.1f}ms"
                f" {rodada.segundos / 60:>8,.1f}"
            )
        linhas += [
            f"  trechos ..... mediana dos chunks devolvidos; o pedido é {profundidade}",
            "                menos que isso é `ef_search` curto ou tabela incompleta",
            f"  rasas ....... menos de {k} acórdãos distintos em {profundidade} trechos",
            "                — um acórdão grande ocupa a lista inteira com ele mesmo",
            "  banco md .... mediana só do Postgres (a coluna comparável com a lexical)",
            "  embed md .... mediana só do modelo: a consulta virando vetor. Custo de",
            "                hardware, não de busca — 8,7 ms na placa, 23,3 ms na CPU",
            "",
        ]

    metades = _latencia_por_metade(medidas)
    if metades:
        linhas += [
            "Latência ao longo da rodada — o banco esquenta enquanto ela roda, e",
            "uma mediana única esconderia isso:",
            f"  {'trecho da rodada':<{LARGURA_ROTULO}} {'consultas':>9} {'mediana':>9} {'p95':>9}",
        ]
        for nome, quantas, mediana, p95 in metades:
            linhas.append(f"  {nome:<{LARGURA_ROTULO}} {quantas:>9,} {mediana:>8.2f}s {p95:>8.2f}s")
        linhas.append("")

    if sem_gold:
        linhas += [
            "Teses sem gold de trecho — reportadas, nunca descartadas (P-8, D-029)",
        ]
        for m in sem_gold:
            posicao = m.posicao_acordao or "—"
            linhas.append(
                f"  tese {str(m.caso.tese_id)[:8]}… {m.caso.colegiado or '—':<18} "
                f"acórdão na posição {posicao}"
            )
        linhas.append("")

    if vetoriais and len(rodadas) > 1:
        linhas += [
            "A pergunta da etapa 6, e por que ela não é sobre recall@20",
            "  A etapa 4 achou que 73% dos acórdãos certos já estão no que a perna",
            "  lexical traz, mal ordenados (D-031). Uma perna que recupere menos e",
            "  ordene melhor não é pior para a fusão — é complementar, e é isso que",
            "  MRR e nDCG@10 medem. Recall@20 sozinho responde à pergunta errada.",
            "  E a linha que importa para a etapa 7 não está em nenhuma coluna acima:",
            "  é quantas teses **uma** perna acha e a outra não — a tabela de McNemar",
            "  já a traz, em 'perdeu' e 'ganhou'.",
            "",
        ]

    if extra:
        linhas += [extra, ""]

    linhas += [
        "O que este número é, e o que ele não é",
        "  É régua de comparação entre configurações da busca, medida sobre o",
        "  recorte inteiro — e é contra ela que a perna vetorial da etapa 6 e a",
        "  fusão da etapa 7 terão de se justificar.",
        "  Não é previsão do que JUR02 entrega a um usuário: a consulta aqui é o",
        "  ENUNCIADO, texto editorial denso e rico em termo raro, e a consulta que",
        "  uma pessoa digita não é isso (D-030, §16). Corrigir exigiria consultas",
        "  escritas por gente, com julgamento humano.",
        "",
    ]
    return "\n".join(linhas)


def _latencia_por_metade(
    medidas: Sequence[Medida], partes: int = 4
) -> list[tuple[str, int, float, float]]:
    """Latência por quarto da rodada — o aquecimento do cache, em números."""
    if len(medidas) < partes * 10:
        return []
    tamanho = len(medidas) // partes
    saida = []
    for indice in range(partes):
        fatia = medidas[indice * tamanho:(indice + 1) * tamanho
                        if indice < partes - 1 else len(medidas)]
        latencias = [m.segundos for m in fatia]
        saida.append((
            f"{indice + 1}º quarto",
            len(fatia),
            metricas.percentil(latencias, 0.5),
            metricas.percentil(latencias, 0.95),
        ))
    return saida


def total_do_recorte(conn, ano_inicial: int | None = None) -> int:
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM jurisprudencia_selecionada WHERE ano_acordao >= %s",
            (limite,),
        )
        return cur.fetchone()[0]


def embeddings_existem(conn) -> bool:
    """Se qualquer perna vetorial tem material, em qualquer dimensão.

    A etapa 6 passou a perguntar isso com mais precisão — quantos vetores
    **deste** modelo, contra quantos chunks o recorte de P-3 tem
    (`cabecalho`) —, porque "existe alguma coisa" não distingue tabela cheia de
    tabela pela metade. Esta continua servindo à pergunta grossa: dá para pedir
    fusão, ou a etapa 6 ainda não rodou?
    """
    with conn.cursor() as cur:
        for tabela in ("chunk_embeddings_384", "chunk_embeddings_768"):
            cur.execute(f"SELECT EXISTS (SELECT 1 FROM {tabela})")
            if cur.fetchone()[0]:
                return True
    return False

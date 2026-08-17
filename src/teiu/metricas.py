"""Métricas de recuperação e de latência. Puras — nenhuma toca o banco.

Separadas de quem produz as listas porque a Fase 2 mede a mesma coisa várias
vezes: três configurações (só lexical, só vetorial, fundida), dois níveis de
gabarito (acórdão e trecho, P-8) e, na etapa 3, quatro tetos de candidatos. O
que muda é quem ranqueia; a régua é sempre esta.

A convenção é uma só e vale para todo o módulo: **posição é 1-based, e `None`
quer dizer "não apareceu na lista olhada"**. Guardar a posição, e não o acerto,
é o que permite calcular recall em qualquer *k* e MRR depois, sem refazer
consulta nenhuma.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence


def posicao(itens: Iterable, alvos) -> int | None:
    """Posição 1-based do primeiro item que está no gabarito; `None` se nenhum.

    `alvos` é um conjunto (ou qualquer coisa que responda a `in`): o gabarito de
    acórdão tem um alvo só, o de trecho tem uma faixa por sonda casada.
    """
    for ordem, item in enumerate(itens, start=1):
        if item in alvos:
            return ordem
    return None


def recall(posicoes: Sequence[int | None], k: int) -> float:
    """Fração das consultas cujo alvo apareceu até a posição *k*."""
    if not posicoes:
        return 0.0
    return sum(1 for p in posicoes if p is not None and p <= k) / len(posicoes)


def mrr(posicoes: Sequence[int | None]) -> float:
    """Média de 1/posição do primeiro acerto. Consulta sem acerto contribui zero.

    O denominador é o total de consultas, não o de consultas com acerto — senão
    uma configuração que erra tudo menos uma teria MRR perfeito.
    """
    if not posicoes:
        return 0.0
    return sum(1 / p for p in posicoes if p) / len(posicoes)


def ndcg(posicoes: Iterable[int | None], k: int, relevantes: int = 1) -> float:
    """nDCG@k com ganho binário — a métrica sensível a ordem dentro do topo.

    Recall@20 não distingue o acerto na primeira posição do acerto na vigésima, e
    §2.4 mediu que é exatamente aí que esta busca é fraca: 8% de recall@1 contra
    57% de recall@20. O ganho da fusão da etapa 7, se existir, aparece aqui e em
    MRR antes de aparecer em recall.

    `posicoes` são as posições 1-based dos itens relevantes que apareceram — uma
    só no gabarito de acórdão, várias no de trecho, onde uma tese tem em média
    quatro faixas de ouro tocando mais de um chunk.

    `relevantes` é o **teto real**: quantos itens relevantes existem para esta
    consulta. Normalizar por 1 quando existem seis chunks de ouro daria nDCG
    perfeito a quem achou um deles e ignorou os outros cinco — e o ideal é achar
    os seis, nas seis primeiras posições. O ideal satura em *k*: não há como pôr
    mais que *k* itens nas *k* primeiras posições.
    """
    ganho = sum(1 / math.log2(p + 1) for p in posicoes if p and p <= k)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(relevantes, k) + 1))
    return ganho / ideal if ideal else 0.0


def percentil(valores: Sequence[float], p: float) -> float:
    """Percentil por posto mais próximo, sem interpolação.

    Sem interpolação de propósito: o número devolvido é uma latência que de fato
    aconteceu numa consulta, não uma média entre duas. Para p=1 devolve o pior
    caso, que é a coluna que mais importa em §2.4.
    """
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    indice = max(0, math.ceil(p * len(ordenados)) - 1)
    return ordenados[min(indice, len(ordenados) - 1)]


def mcnemar(perdidas: int, ganhas: int) -> float:
    """Estatística de McNemar entre duas configurações, sobre as mesmas consultas.

    Existe para responder a uma pergunta que a tabela de recall sozinha não
    responde: **a diferença entre duas linhas é maior que o ruído da amostra?**
    Com 120 consultas, o erro padrão de um recall de 35% é de 4,3 pontos, e
    quase toda diferença desta fase é menor que isso — mas as consultas são as
    mesmas nas duas linhas, e é isso que o teste pareado aproveita. Só contam as
    consultas em que as duas discordam: as que uma acertou e a outra não.

    Devolve `z = (perdidas − ganhas) / √(perdidas + ganhas)`, positivo quando a
    configuração perdeu mais do que ganhou. |z| acima de ~2 é diferença que não
    se explica por sorteio; abaixo disso, as duas configurações empataram e
    escolher entre elas é escolher por outro critério — latência, no caso desta
    fase. Sem correção de continuidade, que com estes números muda a terceira
    casa e não muda nenhuma leitura.
    """
    discordantes = perdidas + ganhas
    if not discordantes:
        return 0.0
    return (perdidas - ganhas) / math.sqrt(discordantes)


def sobreposicao(a: Sequence, b: Sequence) -> float:
    """Fração dos itens de `a` que também estão em `b` — quanto duas listas de
    resultado se parecem. Usada para medir o estrago do teto sem depender de o
    gabarito ter acertado: duas listas podem divergir muito e errar as duas."""
    if not a:
        return 1.0 if not b else 0.0
    conjunto = set(b)
    return sum(1 for item in a if item in conjunto) / len(a)

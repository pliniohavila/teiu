"""Fusão RRF — P-6 e §8 do plano da Fase 2, etapa 7.

Duas coisas moram aqui, e a segunda existe por causa da primeira.

**A fusão** é a função pura de §8: recebe listas ordenadas, devolve uma lista
ordenada. Não sabe de banco, de chunk, de acórdão nem de gold — o que ela vê é
*posição*, e é justamente isso que torna o RRF adequado ao problema. `ts_rank_cd`
e distância de cosseno não são comparáveis em escala, e nenhuma normalização
entre as duas seria defensável: uma é uma contagem de casamentos ponderada, a
outra é um cosseno. Posição as duas têm.

**O material da varredura** é o que a etapa 7 descobriu que faltava. §15 promete
que a varredura de pesos e `k` roda "sobre as listas já recuperadas", e as
execuções gravadas das etapas 4 e 6 **não têm listas**: elas guardam a *posição
do ouro*, que é tudo de que a métrica de uma perna sozinha precisa e nada do que
a fusão precisa. Fundir exige saber quem está em cada lista — o item que sobe é o
que aparece nas duas, e "aparece nas duas" é uma pergunta sobre identidade, não
sobre acerto. Daí este módulo gravar um artefato próprio, e daí a varredura da
etapa 7 custar uma passada de banco antes de ficar de graça.

**Por que as listas são gravadas em índice local, e não em UUID.** São 2.423
consultas × 300 trechos × uma perna por `ef_search` varrido: perto de um milhão e
meio de identificadores. Em UUID isso é ~100 MB de hexadecimal de alta entropia,
e um dicionário de chunk para acórdão *maior que o próprio dado*. Mas a fusão não
precisa de identidade global — precisa saber, **dentro de uma consulta**, que o
chunk que a perna lexical trouxe na posição 12 é o mesmo que a vetorial trouxe na
posição 3. Então cada consulta guarda a sua própria união de chunks, numerada de
zero, e cada perna vira uma lista de inteiros pequenos. O material fica com um
sexto do tamanho, e — o que importa mais — vira **autossuficiente**: a varredura
é uma função pura do arquivo, sem banco, sem modelo e sem o corpus.

O que se perde: não dá para cruzar chunk entre dois materiais diferentes. Não é
uma pergunta da varredura, que compara *configurações sobre as mesmas consultas*.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Sequence

# O `k` do RRF, e ele deixou de ser 60 na etapa 8. O 60 é o valor do artigo
# original e era o ponto de partida de P-6: ele amortece a diferença entre as
# primeiras posições — com k = 60, a 1ª vale 1/61 e a 2ª vale 1/62, quase o
# mesmo. Um k pequeno faz o topo de cada perna dominar; um k grande achata tudo
# e a fusão vira união.
#
# **200 é medido, e a medição contradiz a etapa 7.** Nos pesos adotados (1/1),
# sobre as mesmas listas e sem uma ida ao banco, k = 200 ganha em tudo:
# MRR 0,296 → 0,299, nDCG@10 0,324 → 0,329, recall@20 52,5% → 53,8% e recall@20
# de trecho 33,5% → 35,5%, com McNemar de 67 ganhas contra 35 perdidas
# (z = −3,2). Depois de 200 a curva satura (0,297–0,298 até k = 20.000), então
# 200 é pico e não borda de grade. E o efeito se repete nos três braços da
# etapa 8, medidos de forma independente: z = −3,2 (384 com prefixo), −4,1 (768)
# e −3,7 (384 sem prefixo).
#
# Por que a etapa 7 não viu, já que tinha k = 200 na grade: ela escolhe o argmax
# **global** por MRR, que caiu em `w 3 · k 500` — um ponto que empata em MRR e
# perde meio ponto de recall —, comparou *esse* com o padrão, viu empate e
# manteve o padrão. O ponto `w 1 · k 200`, que é melhoria estrita nos pesos
# adotados, nunca foi isolado. A regra continua valendo; o que ela não faz é
# procurar ótimo local no eixo que ficou fixo. Ver D-035.
K_RRF = 200

# Pesos de partida de P-6: as duas pernas valem o mesmo até a medição dizer o
# contrário. Como o RRF é invariante a escala — multiplicar todos os pesos pela
# mesma constante não muda ordem nenhuma —, a varredura fixa o peso da lexical em
# 1,0 e varre só o da vetorial. Varrer os dois mediria a mesma razão várias vezes.
PESOS = (1.0, 1.0)


def fundir(
    listas: Sequence[Sequence],
    pesos: Sequence[float] | None = None,
    k: int = K_RRF,
) -> list:
    """Reciprocal Rank Fusion sobre listas ordenadas de chaves (P-6).

        rrf(c) = Σ_perna  peso_perna / (k + posicao_perna(c))

    Quatro comportamentos de borda, que são os testes de §13:

    * **Perna vazia não zera o resultado.** Uma consulta que a perna lexical não
      casa continua valendo o que a vetorial trouxe. Fundir não é interseção.
    * **Presença nas duas sobe.** É a única coisa que a fusão sabe fazer, e é
      toda a aposta da etapa: 377 teses só a vetorial acha, 303 só a lexical.
    * **Empate é estável.** A ordem de chegada desempata — varrendo as listas na
      ordem dada, posição a posição. Sem isso, duas execuções da mesma
      configuração trocariam de resultado por conta do hash do dicionário, e a
      varredura mediria ruído entre pontos vizinhos.
    * **Peso zero desliga a perna inteira**, e não só a contribuição dela. Um
      item que só aparece na perna desligada não entra na saída: peso zero tem
      de reproduzir *exatamente* a perna sozinha, incluindo quem está nela — do
      contrário a varredura não teria como conter a própria linha de base.
    """
    if pesos is None:
        pesos = [1.0] * len(listas)

    escores: dict = {}
    chegada: list = []
    for lista, peso in zip(listas, pesos):
        if not peso:
            continue
        for posicao, chave in enumerate(lista, start=1):
            if chave not in escores:
                escores[chave] = 0.0
                chegada.append(chave)
            escores[chave] += peso / (k + posicao)

    # `sorted` é estável: entre escores iguais, a ordem de chegada sobrevive.
    return sorted(chegada, key=lambda chave: -escores[chave])


# ------------------------------------------------------------- a configuração

@dataclass(frozen=True)
class Configuracao:
    """Uma configuração de fusão, na mesma forma das outras duas pernas.

    Simétrica a `busca_lexical.Configuracao` e `busca_vetorial.Configuracao` de
    propósito: é o que põe a rodada fundida na mesma tabela de resultados que as
    pernas sozinhas, vista pelo mesmo `resumir` e pareada pelo mesmo McNemar. As
    três configurações lado a lado que §11 exige são três linhas, não três
    relatórios.
    """

    pernas: tuple[str, ...] = ()
    pesos: tuple[float, ...] = PESOS
    k: int = K_RRF
    perna: str = "fusão"

    @property
    def razao(self) -> float:
        """O peso da segunda perna com o da primeira normalizado a 1,0.

        É o único grau de liberdade real dos pesos (o RRF é invariante a escala),
        e é o eixo da varredura.
        """
        if not self.pesos or not self.pesos[0]:
            return float("inf") if len(self.pesos) > 1 and self.pesos[1] else 0.0
        return self.pesos[1] / self.pesos[0] if len(self.pesos) > 1 else 0.0

    @property
    def rotulo(self) -> str:
        return f"RRF w {self.razao:g} · k {self.k}"

    @property
    def descricao(self) -> str:
        pesos = ", ".join(f"{nome} {peso:g}"
                          for nome, peso in zip(self.pernas, self.pesos))
        return f"fusão RRF k={self.k} — pesos {pesos}"


# ---------------------------------------------------------------- o material

@dataclass
class Consulta:
    """O material de uma consulta: a união dos chunks vistos e cada lista nela.

    Os campos do caso são os mesmos que a execução gravada guarda — sem as faixas
    de ouro, que já foram consumidas na montagem de `ouro`. É o bastante para
    remontar um `avaliar.Caso` e, com ele, todos os cortes de §11.
    """

    tese_id: str
    acordao_id: str
    colegiado: str | None = None
    secoes: tuple[str, ...] = ()
    chunks_acordao: int = 0
    chunks_de_ouro: int = 0

    # Por item da união: o índice local do acórdão dele. Local, e não UUID, pelo
    # mesmo motivo do chunk — a pergunta "estes dois trechos são do mesmo
    # acórdão?" só é feita dentro de uma consulta.
    acordaos: list[int] = field(default_factory=list)
    # Só os itens que encostam no ouro, mapeados para as seções que eles tocam.
    # Esparso porque é esparso: a mediana de uma consulta é meia dúzia de acertos
    # em 600 chunks lidos, e um vetor denso de 600 strings vazias seria o dobro
    # do arquivo.
    ouro: dict[int, str] = field(default_factory=dict)
    # O índice local do acórdão de ouro, ou -1 quando nenhuma perna o trouxe.
    ouro_acordao: int = -1
    listas: dict[str, list[int]] = field(default_factory=dict)
    segundos: dict[str, float] = field(default_factory=dict)
    segundos_embedding: dict[str, float] = field(default_factory=dict)
    # O que a perna fez, e não só o que ela achou: termos escolhidos,
    # candidatos, tentativas, banda de comuns. São quatro inteiros por perna e
    # existem para que a perna sozinha, reconstruída do material, seja a
    # **mesma** rodada que foi medida — inclusive na tabela "comportamento da
    # perna lexical" de §11. Sem eles ela sairia com zero termos e zero
    # candidatos, que é pior do que não sair.
    extras: dict[str, dict] = field(default_factory=dict)


@dataclass
class Material:
    """As listas de todas as pernas sobre as mesmas consultas, na mesma ordem.

    "Na mesma ordem" não é detalhe: é o que faz a fusão ser pareada consulta a
    consulta, e é a mesma propriedade que a etapa 6 conferiu antes de aplicar
    McNemar. Aqui ela sai de graça, porque todas as pernas rodam sobre a mesma
    lista de casos dentro de uma execução só.
    """

    pernas: list[dict] = field(default_factory=list)
    consultas: list[Consulta] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def nomes(self) -> list[str]:
        return [p["nome"] for p in self.pernas]

    def spec(self, nome: str) -> dict:
        for perna in self.pernas:
            if perna["nome"] == nome:
                return perna
        raise KeyError(nome)

    def vetoriais(self) -> list[str]:
        return [p["nome"] for p in self.pernas if p.get("perna") == "vetorial"]

    def lexicais(self) -> list[str]:
        return [p["nome"] for p in self.pernas if p.get("perna", "lexical") == "lexical"]


class Coletor:
    """Constrói o material enquanto as rodadas medem, sem guardar `Trecho`.

    Guardar os 300 `Trecho` de cada consulta de cada perna seria um milhão e meio
    de objetos vivos ao mesmo tempo, numa máquina de 7,6 GB (§2.6) que ainda
    precisa do Postgres e do modelo. O coletor converte cada lista para índices
    locais no ato e esquece o resto — o que sobrevive por consulta são alguns
    inteiros por trecho.
    """

    def __init__(self) -> None:
        self.consultas: list[Consulta] = []
        self._indice: dict[str, int] = {}
        self._chunks: list[dict] = []
        self._acordaos: list[dict] = []

    def registrar(self, nome: str, caso, trechos: Sequence, medida=None) -> None:
        """Grava a lista que uma perna trouxe para um caso, e o que ela custou."""
        from .avaliar import secoes_de_ouro

        chave = str(caso.tese_id)
        posicao = self._indice.get(chave)
        if posicao is None:
            posicao = self._indice[chave] = len(self.consultas)
            self.consultas.append(Consulta(
                tese_id=chave,
                acordao_id=str(caso.acordao_id),
                colegiado=caso.colegiado,
                secoes=tuple(caso.secoes),
                chunks_acordao=caso.chunks_acordao,
                chunks_de_ouro=caso.chunks_de_ouro,
            ))
            self._chunks.append({})
            self._acordaos.append({})

        consulta = self.consultas[posicao]
        chunks, acordaos = self._chunks[posicao], self._acordaos[posicao]
        lista: list[int] = []
        for trecho in trechos:
            item = chunks.get(trecho.chunk_id)
            if item is None:
                item = chunks[trecho.chunk_id] = len(consulta.acordaos)
                consulta.acordaos.append(
                    acordaos.setdefault(trecho.acordao_id, len(acordaos))
                )
                tocadas = secoes_de_ouro(trecho, caso)
                if tocadas:
                    consulta.ouro[item] = " ".join(sorted(tocadas))
            lista.append(item)

        consulta.listas[nome] = lista
        if medida is not None:
            consulta.segundos[nome] = medida.segundos
            if medida.segundos_embedding:
                consulta.segundos_embedding[nome] = medida.segundos_embedding
            consulta.extras[nome] = {
                "candidatos": medida.candidatos, "termos": medida.termos,
                "tentativas": medida.tentativas, "so_comuns": int(medida.so_comuns),
            }
        # Recalculado a cada perna: o acórdão de ouro pode ter aparecido só
        # agora, e o índice local dele é atribuído na primeira aparição.
        consulta.ouro_acordao = acordaos.get(caso.acordao_id, -1)


# ------------------------------------------------------------- a medida

def medir(consulta: Consulta, configuracao: Configuracao):
    """Funde as listas desta consulta e devolve a `Medida` correspondente.

    O retorno é a **mesma** `avaliar.Medida` que as pernas sozinhas produzem, e
    isso não é elegância: é o que faz o resumo, os cortes de §11 e o McNemar
    valerem para a fusão sem uma linha de código nova. Uma fusão que se medisse
    com código próprio se compararia consigo mesma.
    """
    from .avaliar import Caso, Medida
    from . import metricas

    ordem = fundir(
        [consulta.listas.get(nome, ()) for nome in configuracao.pernas],
        configuracao.pesos,
        configuracao.k,
    )

    posicoes: list[int] = []
    por_secao: dict[str, int] = {}
    vistos: dict[int, None] = {}
    for lugar, item in enumerate(ordem, start=1):
        vistos.setdefault(consulta.acordaos[item], None)
        tocadas = consulta.ouro.get(item)
        if tocadas:
            posicoes.append(lugar)
            for secao in tocadas.split():
                por_secao.setdefault(secao, lugar)

    lista_acordaos = list(vistos)
    usadas = [n for n, peso in zip(configuracao.pernas, configuracao.pesos) if peso]
    return Medida(
        caso=Caso(
            consulta.tese_id, consulta.acordao_id, "", consulta.colegiado,
            (), consulta.secoes, consulta.chunks_acordao, consulta.chunks_de_ouro,
        ),
        posicao_acordao=(
            metricas.posicao(lista_acordaos, {consulta.ouro_acordao})
            if consulta.ouro_acordao >= 0 else None
        ),
        posicoes_trecho=tuple(posicoes),
        por_secao=por_secao,
        # A latência da fusão é a **soma** das pernas que ela usou, e não o
        # máximo: as duas rodam em sequência na mesma conexão, que é como a API
        # da etapa 10 vai fazer até alguém medir que vale paralelizar. Reportar o
        # máximo seria reportar um sistema que não existe.
        segundos=sum(consulta.segundos.get(n, 0.0) for n in usadas),
        segundos_embedding=sum(
            consulta.segundos_embedding.get(n, 0.0) for n in usadas
        ),
        candidatos=len(ordem),
        trechos=len(ordem),
        acordaos=len(lista_acordaos),
    )


def rodada(material: Material, configuracao: Configuracao):
    """Uma `avaliar.Rodada` fundida, sobre o material inteiro."""
    from .avaliar import Rodada

    return Rodada(
        config=configuracao,
        medidas=[medir(c, configuracao) for c in material.consultas],
        segundos=sum(
            sum(c.segundos.get(n, 0.0) + c.segundos_embedding.get(n, 0.0)
                for n in configuracao.pernas)
            for c in material.consultas
        ),
    )


def configuracao_da_perna(material: Material, nome: str):
    """A `Configuracao` **original** daquela perna, remontada do material.

    Não uma fusão de uma lista só: a perna lexical volta como
    `busca_lexical.Configuracao` e a vetorial como `busca_vetorial.Configuracao`.
    É o que faz o relatório de §11 imprimir o bloco do modelo, do índice e do
    `ef_search` — que ele imprime quando vê uma rodada vetorial, e que sumiria se
    a linha de base se apresentasse como fusão.
    """
    from . import busca_lexical, busca_vetorial

    spec = material.spec(nome)
    if spec.get("perna") == "vetorial":
        # Como em `avaliar._config_do_spec`: a variante sai do spec quando ele a
        # tem (etapa 8 em diante) e do meta do material quando não (etapa 7),
        # que é o que faz o material da etapa 7 continuar sendo o termo de
        # comparação desta etapa sem ser reescrito.
        return busca_vetorial.Configuracao(
            modelo=spec["modelo"], ef_search=spec["ef_search"],
            indice=spec.get("indice"),
            versao=spec.get("versao_chunking") or material.meta.get("versao") or "",
            com_prefixo=spec.get("com_prefixo", True),
        )
    return busca_lexical.Configuracao(
        teto=spec["teto"], limiar=spec["limiar"], termos=spec["termos"]
    )


def rodada_de_perna(material: Material, nome: str):
    """A rodada de **uma** perna sozinha, reconstruída do material.

    É a linha de base contra a qual a fusão se justifica, e ela sai do mesmo
    arquivo e da mesma passada de banco — não de uma execução de outra tarde,
    com outro estado de cache. É o que torna a coluna de latência das três
    configurações de §11 comparável entre si pela primeira vez na fase: na etapa
    6 a comparação era com uma execução gravada, e a latência de cada linha era
    de um estado de cache diferente.

    Ela precisa ser **idêntica** à rodada medida diretamente, e não parecida: é a
    mesma lista, as mesmas posições e os mesmos contadores de comportamento.
    """
    from .avaliar import Rodada

    interna = Configuracao(pernas=(nome,), pesos=(1.0,))
    medidas = []
    for consulta in material.consultas:
        medida = medir(consulta, interna)
        extras = consulta.extras.get(nome, {})
        medida.candidatos = extras.get("candidatos", medida.candidatos)
        medida.termos = extras.get("termos", 0)
        medida.tentativas = extras.get("tentativas", 1)
        medida.so_comuns = bool(extras.get("so_comuns", 0))
        medidas.append(medida)
    return Rodada(
        config=configuracao_da_perna(material, nome),
        medidas=medidas,
        segundos=sum(c.segundos.get(nome, 0.0) + c.segundos_embedding.get(nome, 0.0)
                     for c in material.consultas),
    )


# ------------------------------------------------------------- a varredura

@dataclass(frozen=True)
class Ponto:
    """Um ponto da varredura: a configuração e o resumo que ela produziu."""

    configuracao: Configuracao
    resumo: object

    @property
    def vetorial(self) -> str:
        return self.configuracao.pernas[1] if len(self.configuracao.pernas) > 1 else ""


# A grade padrão. A razão de pesos varre a vetorial de desligada (0 — que é a
# perna lexical sozinha, a régua) a dominante (8), passando por 1,0, que é o
# ponto de partida de P-6. O `k` varre de 10 (o topo de cada perna manda) a 500
# (a fusão vira quase união). Os dois extremos estão na grade de propósito: sem
# eles não dá para dizer se o ótimo é um ótimo ou uma borda.
RAZOES = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 8.0)
KS_RRF = (10, 20, 30, 60, 100, 200, 500)


def varrer(
    material: Material,
    lexical: str,
    vetorial: str,
    razoes: Sequence[float] = RAZOES,
    ks: Sequence[int] = KS_RRF,
    k_metrica: int = 20,
) -> list[Ponto]:
    """Todas as combinações de peso e `k` sobre as listas já recuperadas.

    Nenhuma ida ao banco e nenhum embedding: o custo de um ponto é fundir 2.423
    listas de algumas centenas de itens. É o que §8 comprou ao exigir que
    `fundir` fosse pura, e é o que transforma "escolher pesos" de um experimento
    de horas num de segundos.
    """
    from .avaliar import resumir

    pontos: list[Ponto] = []
    for razao in razoes:
        for k in ks:
            configuracao = Configuracao(
                pernas=(lexical, vetorial), pesos=(1.0, float(razao)), k=k
            )
            pontos.append(Ponto(
                configuracao,
                resumir([medir(c, configuracao) for c in material.consultas],
                        k_metrica),
            ))
    return pontos


# Quanto de MRR é diferença, e quanto é a terceira casa decimal. A etapa 7 mediu
# isto em vez de arbitrar: o argmax da grade (w 3, k 500) bate o ponto de partida
# de P-6 (w 1, k 60) por **0,006 de MRR**, com intervalo de confiança pareado por
# reamostragem de [+0,001, +0,011] — e, no mesmo par, *perde* meio ponto de
# recall@20, com McNemar em z = 0,9. Abaixo de 0,01 de MRR a grade não distingue
# duas configurações; distingue duas amostras deste gabarito.
TOLERANCIA_MRR = 0.01


def escolher(
    pontos: Sequence[Ponto], por: str = "mrr", k: int = 20,
    tolerancia: float = TOLERANCIA_MRR,
) -> tuple[Ponto, Ponto]:
    """A configuração a adotar e o argmax da grade — nem sempre o mesmo ponto.

    A regra é a disciplina de [D-016] aplicada a hiperparâmetro: **não se troca o
    padrão por um ganho que não se sustenta**. Se o padrão (w = 1, `K_RRF`)
    estiver dentro da tolerância do melhor da grade, ele é o escolhido, e o
    argmax vai junto para o relatório — porque a diferença entre os dois é
    justamente o que o leitor precisa ver para julgar a regra.

    Uma varredura que sempre adota o próprio argmax não tem como reportar "não
    havia o que ajustar", que é um resultado tão legítimo quanto qualquer outro e
    o mais fácil de esconder.

    **O que a etapa 8 achou que ela não faz, e é limite conhecido.** A regra
    compara o padrão com o **argmax global** e com mais ninguém. Se existir um
    terceiro ponto que domina o padrão em todas as métricas sem ser o argmax por
    MRR, ele passa despercebido — foi exatamente o que aconteceu na etapa 7 com
    `w 1 · k 200`: o argmax era `w 3 · k 500`, empatava em MRR, perdia recall, e
    a regra manteve o `k` 60 corretamente *segundo o que ela olha*. A tolerância
    também é medida só em MRR, então um ganho de recall pareado e significativo
    não a sensibiliza. A saída da etapa 8 foi mudar o padrão (`K_RRF` = 200) em
    vez de mudar a regra: mexer no critério de seleção pede medição própria, e
    esta etapa já tinha três braços. Ver D-035.
    """
    campeao = melhor(pontos, por, k)
    alvo = (campeao.resumo.recall.get(k, 0.0) if por == "recall"
            else getattr(campeao.resumo, por, 0.0))
    # O padrão candidato é o da **mesma perna vetorial** do campeão. A grade tem
    # um (w = 1, `K_RRF`) por perna, e comparar o do `ef_search` 300 com o
    # campeão do 1000 mediria a diferença entre duas pernas, não entre dois pesos.
    for ponto in pontos:
        if (ponto.vetorial != campeao.vetorial
                or ponto.configuracao.razao != 1.0
                or ponto.configuracao.k != K_RRF):
            continue
        valor = (ponto.resumo.recall.get(k, 0.0) if por == "recall"
                 else getattr(ponto.resumo, por, 0.0))
        return (ponto if valor >= alvo - tolerancia else campeao), campeao
    return campeao, campeao


def plato(
    pontos: Sequence[Ponto], por: str = "mrr", k: int = 20,
    tolerancia: float = TOLERANCIA_MRR,
) -> list[Ponto]:
    """Os pontos da grade que empatam com o melhor dentro da tolerância.

    O tamanho deste conjunto é a leitura da varredura: um platô largo diz que a
    fusão é robusta à escolha de pesos — e que quem for reproduzir a fase não
    precisa acertar o parâmetro na mosca. Um ótimo isolado diria o contrário, e
    exigiria desconfiar dele.
    """
    campeao = melhor(pontos, por, k)
    alvo = (campeao.resumo.recall.get(k, 0.0) if por == "recall"
            else getattr(campeao.resumo, por, 0.0))
    return [p for p in pontos
            if (p.resumo.recall.get(k, 0.0) if por == "recall"
                else getattr(p.resumo, por, 0.0)) >= alvo - tolerancia]


def melhor(pontos: Sequence[Ponto], por: str = "mrr", k: int = 20) -> Ponto:
    """O ponto que maximiza a métrica pedida. Empate fica com o primeiro.

    O critério padrão é o MRR, e não o recall@20, pelo motivo que a etapa 6
    isolou: 73% dos acórdãos certos já entram no balaio da perna lexical
    (D-031), e o que a fusão tem para melhorar é a **ordem**. Otimizar recall@20
    escolheria a configuração que mais amplia a união — que é o `k` grande, e é
    o contrário do que se quer.
    """
    def chave(ponto: Ponto):
        if por == "recall":
            return ponto.resumo.recall.get(k, 0.0)
        return getattr(ponto.resumo, por, 0.0)

    return max(pontos, key=chave)


# ------------------------------------------------------------- persistência

def salvar(material: Material, destino: Path) -> Path:
    """Grava `destino.jsonl` (uma consulta por linha) e `destino.json` (as pernas).

    Uma linha por consulta, e não um JSON único, porque o arquivo tem dezenas de
    megabytes e um `json.load` de tudo de uma vez é o pico de memória que §2.6
    não tem para dar. Ler linha a linha custa o mesmo e não precisa de nada
    carregado ao mesmo tempo além do que se está montando.
    """
    caminho = destino.with_suffix(".jsonl")
    with caminho.open("w", encoding="utf-8") as f:
        for c in material.consultas:
            f.write(json.dumps({
                "tese": c.tese_id,
                "acordao": c.acordao_id,
                "colegiado": c.colegiado,
                "secoes": list(c.secoes),
                "chunks_acordao": c.chunks_acordao,
                "chunks_de_ouro": c.chunks_de_ouro,
                "acordaos": c.acordaos,
                "ouro": {str(i): s for i, s in sorted(c.ouro.items())},
                "ouro_acordao": c.ouro_acordao,
                "listas": c.listas,
                "segundos": {n: round(s, 4) for n, s in c.segundos.items()},
                "segundos_embedding": {n: round(s, 4)
                                       for n, s in c.segundos_embedding.items()},
                "extras": c.extras,
            }, ensure_ascii=False, separators=(",", ":")) + "\n")

    destino.with_suffix(".json").write_text(
        json.dumps({**material.meta, "pernas": material.pernas},
                   indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    return caminho


def carregar(destino: Path) -> Material:
    """Relê um material gravado. O caminho pode ser o `.jsonl`, o `.json` ou a base."""
    base = destino.with_suffix("")
    meta = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
    # O nome do arquivo entra no meta porque as rodadas remontadas dele precisam
    # dizer de onde vieram: o relatório de §11 marca "relida de ..." em toda
    # linha que não foi medida agora, e sem isso a comparação entre variantes
    # pareceria uma rodada só.
    meta.setdefault("arquivo", base.name)
    material = Material(pernas=meta.pop("pernas", []), meta=meta)
    with base.with_suffix(".jsonl").open(encoding="utf-8") as f:
        for linha in f:
            if not linha.strip():
                continue
            d = json.loads(linha)
            material.consultas.append(Consulta(
                tese_id=d["tese"],
                acordao_id=d["acordao"],
                colegiado=d["colegiado"],
                secoes=tuple(d["secoes"]),
                chunks_acordao=d["chunks_acordao"],
                chunks_de_ouro=d["chunks_de_ouro"],
                acordaos=d["acordaos"],
                ouro={int(i): s for i, s in d["ouro"].items()},
                ouro_acordao=d["ouro_acordao"],
                listas=d["listas"],
                segundos=d.get("segundos", {}),
                segundos_embedding=d.get("segundos_embedding", {}),
                extras=d.get("extras", {}),
            ))
    return material


def truncar(material: Material, quantos: int) -> Material:
    """O mesmo material lido mais raso — o que a etapa 10 precisa e a 7 não.

    A avaliação lê 300 trechos por perna de propósito, para poder dizer "o
    acórdão certo estava na posição 217, mal ordenado" (D-031). A API lê 200
    (P-10), e a pergunta da etapa 10 é o número que **ela** entrega, não o que o
    laboratório mede. Remedir com outra profundidade seriam duas passadas de
    banco; truncar é exato e custa milissegundos.

    **E é exato, não aproximado**, o que não seria verdade no sentido contrário.
    As duas pernas ordenam antes de cortar — `ORDER BY ts_rank_cd` numa,
    distância do vizinho na outra —, então os 200 primeiros de uma lista
    recuperada com `LIMIT 300` são os mesmos 200 que um `LIMIT 200` traria. No
    caso do HNSW isso depende de `ef_search` não mudar com o `k`, e não muda:
    `ef_efetivo(1000, 300)` e `ef_efetivo(1000, 200)` são os mesmos 1000, então
    o índice varre igual e devolve a mesma ordem. Ler **mais fundo** do que se
    recuperou é que seria inventar lista, e por isso não há caminho para isso.

    O que não se trunca é a união de chunks de cada consulta: os itens que
    sobraram fora das listas simplesmente deixam de ser visitados, e os índices
    de `ouro` e `acordaos` continuam apontando para onde apontavam. Reindexar a
    união economizaria memória que ninguém está pagando e introduziria a única
    classe de erro que este arquivo tem — trocar a identidade dentro da consulta.
    """
    if quantos <= 0:
        raise ValueError("a profundidade de leitura tem de ser positiva")
    recuperada = material.meta.get("profundidade")
    if recuperada and quantos > recuperada:
        raise ValueError(
            f"o material foi recuperado com {recuperada} trechos por perna e "
            f"não dá para ler {quantos}: as listas não existem. Remeça a "
            f"recuperação com --profundidade {quantos}."
        )
    cortado = Material(
        pernas=[dict(p) for p in material.pernas],
        meta={**material.meta, "profundidade": quantos,
              "profundidade_recuperada": recuperada},
    )
    for consulta in material.consultas:
        cortado.consultas.append(replace(
            consulta,
            listas={nome: lista[:quantos]
                    for nome, lista in consulta.listas.items()},
        ))
    return cortado


# ------------------------------------------------------------- o relatório

def relatorio_varredura(
    pontos: Sequence[Ponto],
    material: Material,
    lexical: str,
    k_metrica: int = 20,
    ks: Sequence[int] = KS_RRF,
    razoes: Sequence[float] = RAZOES,
) -> str:
    """A varredura inteira em texto — a grade, o ótimo e as bordas.

    A grade é impressa **completa**, e não só o vencedor, por uma razão que a
    etapa 3 já tinha aprendido com o teto de candidatos: um ótimo sem a
    vizinhança é indistinguível de um pico de ruído. Ver o MRR variar suavemente
    com o peso, e ver onde ele para de variar, é o que diz se a escolha é uma
    escolha ou um empate.
    """
    if not pontos:
        return ""

    vetoriais: list[str] = []
    for ponto in pontos:
        if ponto.vetorial not in vetoriais:
            vetoriais.append(ponto.vetorial)

    linhas = [
        "Varredura de pesos e k do RRF — sobre as listas já recuperadas",
        f"  {len(pontos):,} combinações × {len(material.consultas):,} consultas, "
        "sem uma ida ao banco: é o que §8 comprou ao exigir que `fundir` fosse",
        "  pura. w é o peso da perna vetorial com o da lexical fixo em 1,0 (o RRF",
        "  é invariante a escala, então só a razão tem significado). w = 0 é a",
        "  perna lexical sozinha, e ela tem de reproduzir a régua na vírgula.",
        "",
        "  Uma coisa que a tabela acima não diz, e que muda como ler o recall: a",
        "  fusão lê **mais chunks** que qualquer perna sozinha. Cada perna traz os",
        "  seus 300, e o conjunto que a fusão ordena é a união dos dois — até 600.",
        "  Parte do ganho de recall@20 é, portanto, pool maior, e não ordenação",
        "  melhor. O que separa as duas coisas é o MRR e o nDCG@10, que só se",
        "  movem quando o acerto sobe *dentro* do que já tinha sido trazido — e é",
        "  por isso que o campeão é escolhido por MRR. A linha 'qualquer posição",
        "  lida' do bloco anterior mostra o pool de cada configuração; a diferença",
        "  entre ela e o r@20 é o que sobrou para ordenar.",
        "",
    ]

    for vetorial in vetoriais:
        do_lado = [p for p in pontos if p.vetorial == vetorial]
        linhas += [
            f"  {lexical}  +  {vetorial}   —   MRR por (w, k)",
            f"    {'w':>6} " + "".join(f" {'k=' + str(k):>8}" for k in ks),
        ]
        for razao in razoes:
            fila = [p for p in do_lado if p.configuracao.razao == razao]
            if not fila:
                continue
            por_k = {p.configuracao.k: p for p in fila}
            valores = "".join(
                f" {por_k[k].resumo.mrr:>8.3f}" if k in por_k else f" {'—':>8}"
                for k in ks
            )
            linhas.append(f"    {razao:>6g}{valores}")

        campeao = melhor(do_lado, "mrr")
        por_ndcg = melhor(do_lado, "ndcg")
        por_recall = melhor(do_lado, "recall", k_metrica)
        largura = len(plato(do_lado, "mrr", k_metrica))
        linhas += [
            f"    melhor MRR ....... w {campeao.configuracao.razao:g}, "
            f"k {campeao.configuracao.k} → {campeao.resumo.mrr:.3f}  "
            f"(nDCG@10 {campeao.resumo.ndcg:.3f}, "
            f"r@{k_metrica} {100 * campeao.resumo.recall[k_metrica]:.1f}%)",
            f"    melhor nDCG@10 ... w {por_ndcg.configuracao.razao:g}, "
            f"k {por_ndcg.configuracao.k} → {por_ndcg.resumo.ndcg:.3f}",
            f"    melhor r@{k_metrica} ...... w {por_recall.configuracao.razao:g}, "
            f"k {por_recall.configuracao.k} → "
            f"{100 * por_recall.resumo.recall[k_metrica]:.1f}%",
            f"    platô ............ {largura} dos {len(do_lado)} pontos da grade "
            f"empatam com o melhor dentro de {TOLERANCIA_MRR:g} de MRR"
            + ("  — a fusão é robusta à escolha" if largura > len(do_lado) // 4
               else "  — o ótimo é estreito, desconfie dele"),
            "",
        ]

    if len(vetoriais) > 1:
        linhas += [
            "  A varredura de `ef_search` — o que o índice devolve quando se paga",
            "  por mais busca. Cada linha é a melhor fusão daquela perna vetorial:",
            f"    {'perna vetorial':<26} {'w':>4} {'k':>5} {'MRR':>8} "
            f"{'nDCG@10':>8} {'r@' + str(k_metrica):>8} {'mediana':>9}",
        ]
        for vetorial in vetoriais:
            campeao = melhor([p for p in pontos if p.vetorial == vetorial], "mrr")
            linhas.append(
                f"    {vetorial[:26]:<26} {campeao.configuracao.razao:>4g}"
                f" {campeao.configuracao.k:>5} {campeao.resumo.mrr:>8.3f}"
                f" {campeao.resumo.ndcg:>8.3f}"
                f" {100 * campeao.resumo.recall[k_metrica]:>7.1f}%"
                f" {campeao.resumo.mediana:>8.2f}s"
            )
        linhas.append("")

    return "\n".join(linhas)

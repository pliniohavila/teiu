"""A busca híbrida servível — §10 e P-10, etapa 10.

Este módulo é a peça que faltava entre as duas pernas e a API. Ele não inventa
recuperação nenhuma: a perna lexical é a de [`busca_lexical`](busca_lexical.py),
a vetorial é a de [`busca_vetorial`](busca_vetorial.py), os filtros entram dentro
de cada uma ([D-036](../../docs/DECISOES.md#d-036)) e a fusão é a função pura de
[`fusao.fundir`](fusao.py). O que ele acrescenta são as três coisas que só
aparecem quando alguém vai *servir* o resultado, e não medi-lo:

**1. A fusão sobre chunk, com a lista pronta para citar.** A avaliação funde
listas de índices locais e joga fora o resto — ela só precisa saber onde o ouro
caiu. Quem serve precisa do inverso: o `chunk_id` de verdade, o offset, o texto,
e a âncora de JUR07 do acórdão. A ordem que sai daqui é a mesma que
`fusao.medir` produz sobre as mesmas listas — é a mesma função —, e é por isso
que o número que a avaliação mede é o número que a API entrega.

**2. A paginação de P-10, que é dentro do conjunto recuperado.** As pernas
trazem `RECUPERADOS` candidatos cada, a fusão as junta, e a página é uma fatia
dessa lista. Pedir a página 40 devolve o fim da lista e o campo `recuperados`
diz qual foi o limite. Não é preguiça: com RRF o escore **não é uma ordem
estável sobre o corpus** — ele depende de quais candidatos cada perna trouxe —,
então paginação profunda por keyset seria uma promessa que o método não cumpre.
Um teto declarado é melhor que uma paginação que degrada em silêncio da terceira
página em diante. O caminho **sem consulta** de §9 é o oposto e continua sendo:
lá a ordem é por data, é estável sobre o corpus inteiro, e o keyset de
[`filtros.listar`](filtros.py) é honesto.

**3. A hidratação da página, e só dela.** As pernas rodam com `com_texto=False`:
trazer o texto de 400 chunks para devolver 20 é transferir vinte vezes o que se
usa. O texto, a sequência e os metadados do acórdão vêm numa consulta só, sobre
os `chunk_id` da página. Isso torna a página 10 tão barata quanto a 1 — a
diferença entre elas é a fatia de uma lista que já está na memória.

**Uma perna ausente não é um erro.** Sem embeddador — a máquina não tem torch, o
modelo não carregou, ninguém embeddou o corpus — a busca continua respondendo
com a perna lexical sozinha, e a resposta **diz** que respondeu com uma perna só.
Fundir não é interseção (§8), e uma API que devolve 500 porque a GPU está ocupada
é pior que uma que devolve o que tem e declara o que faltou. É a mesma disciplina
de `/saude` em §10.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from typing import Sequence

from . import busca_lexical, busca_vetorial, chunking, config, embedding, fusao
from .filtros import ESTRATEGIA, Filtros

# Quantos candidatos cada perna traz antes da fusão — o `N` de P-10, e o número
# que a resposta declara. 200 e não os 300 da avaliação: a avaliação lê fundo de
# propósito, para poder dizer "o acórdão certo estava na posição 217, mal
# ordenado" (D-031). Quem serve não pagina até a posição 217; o que ele precisa é
# que as dez primeiras estejam certas, e ler 300 para mostrar 20 custa latência
# nas duas pernas sem mudar o topo.
RECUPERADOS = 200

# Itens por página. O mesmo `filtros.PAGINA` da listagem sem consulta, porque um
# usuário que muda de um caminho para o outro não deveria ver o tamanho da
# página mudar debaixo dele.
PAGINA = 20

# Teto de página, porque `tamanho` vem da query string. Sem ele, `?tamanho=10000`
# é um pedido de hidratar dez mil chunks — que a fusão nem tem, mas o `LIMIT` da
# hidratação teria de descobrir isso da forma cara.
PAGINA_MAXIMA = 100


# ----------------------------------------------------------------- a resposta

@dataclass(frozen=True)
class Referencia:
    """A âncora de JUR07 do acórdão, em campos e não em texto.

    Em campos porque é o que a Fase 3 vai montar de outro jeito e o que a Fase 6
    vai citar em ABNT: uma string "Acórdão 2619/2024-Plenário" já pronta obriga
    quem consome a desmontá-la de volta, e desmontar por regex o que o banco tem
    em coluna é como se perde a rastreabilidade que o projeto inteiro existe para
    manter.
    """

    acordao_id: str
    tribunal: str | None = None
    num: int | None = None
    ano: int | None = None
    colegiado: str | None = None
    relator: str | None = None
    data_sessao: date | None = None
    processo: str | None = None
    tipo_processo: str | None = None
    url_processo: str | None = None


@dataclass(frozen=True)
class Posicao:
    """Onde uma perna pôs este chunk, e com que escore dela.

    Expor isso não é enfeite de depuração (§10): é o que responde "por que este
    resultado apareceu" e o que torna a fusão auditável quando alguém discordar
    do ranking. `escore` é `ts_rank_cd` na lexical e cosseno na vetorial — os
    dois não são comparáveis entre si, e é justamente por isso que a fusão usa
    posição e não escore.
    """

    posicao: int
    escore: float


@dataclass(frozen=True)
class Item:
    """Um resultado da busca híbrida: um chunk, com onde ele está e de onde veio."""

    chunk_id: str
    secao_id: str
    secao: str
    sequencia: int
    char_inicio: int
    char_fim: int
    trecho: str
    acordao: Referencia
    rrf: float
    lexico: Posicao | None = None
    vetorial: Posicao | None = None
    # O mesmo texto de `trecho`, com os termos que casaram cercados por
    # `MARCA_INICIO`/`MARCA_FIM` — `None` quando ninguém pediu destaque, e igual
    # a `trecho` (sem marca nenhuma) quando pediram e nada casou. As três coisas
    # são estados distintos, e §2.5 mediu que a terceira acontece em um quarto
    # dos trechos de uma página.
    destaque: str | None = None


@dataclass
class Perna:
    """O que uma perna fez nesta consulta — para o cabeçalho da resposta.

    Existe pelo mesmo motivo que `Busca.filtros` existe nas duas pernas desde a
    etapa 9: "vazio" tem diagnósticos diferentes, e quem lê a resposta precisa
    poder distinguir "a perna não casou nada" de "a perna não rodou".
    """

    nome: str
    trechos: int = 0
    segundos: float = 0.0
    segundos_embedding: float = 0.0
    detalhe: dict = field(default_factory=dict)


@dataclass
class Resposta:
    """Uma página da busca híbrida, e tudo que ela precisa declarar de si."""

    itens: list[Item] = field(default_factory=list)
    recuperados: int = 0
    acordaos: int = 0
    pagina: int = 1
    tamanho: int = PAGINA
    paginas: int = 0
    teto: int = RECUPERADOS
    pernas: list[Perna] = field(default_factory=list)
    filtros: Filtros | None = None
    versao: str = ""
    variante: str = ""
    k_rrf: int = fusao.K_RRF
    pesos: tuple[float, ...] = fusao.PESOS
    segundos: float = 0.0
    aviso: str = ""

    @property
    def no_teto(self) -> bool:
        """Alguma perna encheu — há candidato que ninguém trouxe.

        É a frase que P-10 obriga a dizer, e ela é diferente de `paginas`: a
        última página pode estar longe e ainda assim a lista ser tudo que existe.

        A pergunta é feita **a cada perna**, e não ao conjunto fundido, porque
        `teto` é o limite de cada uma e `recuperados` é o tamanho da **união**
        das duas — que vai até o dobro. Comparar um com o outro diria "no teto"
        sempre que a união passasse de 200, inclusive quando as duas pernas
        tivessem trazido tudo que havia. O teste é: alguma perna devolveu tantos
        trechos quantos pediu? Se sim, ela parou por limite e não por falta.
        """
        return any(perna.trechos >= self.teto for perna in self.pernas)


# --------------------------------------------------------------- o destaque

# O sentinela que o Postgres põe em volta do que casou. Dois caracteres de
# controle, e não `<mark>`: o texto do acórdão é escapado para HTML **depois**
# de o banco marcar, e um marcador feito de `<` e `>` seria escapado junto,
# aparecendo como texto na tela. Conferido no corpus: STX e ETX não ocorrem em
# nenhum dos 1.224.449 chunks.
MARCA_INICIO = "\x02"
MARCA_FIM = "\x03"

# `HighlightAll` é o que torna o destaque compatível com a invariante da Fase 1.
# O padrão do `ts_headline` é devolver **fragmentos** com elisões, e aí o texto
# na tela deixaria de ser `secao.texto[char_inicio:char_fim]` — a âncora de JUR07
# passaria a apontar para um recorte que a página não mostra inteiro. Com
# `HighlightAll`, tirar as marcas devolve o literal, byte a byte: conferido em
# 300 chunks, 300 iguais, e é o que a invariante 19 de `./teiu verificar` refaz.
OPCOES_DESTAQUE = (f"HighlightAll=TRUE, StartSel={MARCA_INICIO}, "
                   f"StopSel={MARCA_FIM}")

SELECT_DESTAQUE = f"""
SELECT c.id, ts_headline('pt_unaccent', c.texto, %(consulta)s::tsquery,
                         '{OPCOES_DESTAQUE}')
  FROM acordao_chunks c
 WHERE c.id = ANY(%(ids)s)
"""


def destacar(conn, chunk_ids: Sequence, tsquery: str) -> dict:
    """Marca, em cada trecho da página, o que a perna lexical de fato casou.

    **O mesmo analisador que casou é o que destaca** — P-3. Destacar por
    substring em Python marcaria "licitação" e não "licitações", que é
    justamente o que a radicalização do Postgres casou: o destaque estaria
    mentindo sobre o motivo do resultado, e o motivo do resultado é o que este
    projeto existe para conseguir mostrar.

    `%(consulta)s::tsquery` e **nunca** `to_tsquery`: os lexemas já vêm
    radicalizados da seleção por raridade. É a armadilha do topo de
    [`busca_lexical`](busca_lexical.py), e ela não dá erro — dá um destaque
    plausível e quase vazio.

    Custa 6 ms sobre os 20 chunks de uma página (§2.5), contra 574 ms se fosse
    aplicado à seção inteira. É por isso que ele é do chunk.
    """
    if not chunk_ids or not tsquery:
        return {}
    with conn.cursor() as cur:
        cur.execute(SELECT_DESTAQUE,
                    {"consulta": tsquery, "ids": [str(i) for i in chunk_ids]})
        return {chunk_id: marcado for chunk_id, marcado in cur.fetchall()}


# ------------------------------------------------------------- a hidratação

SELECT_PAGINA = """
SELECT c.id, c.secao_id, c.secao, c.sequencia, c.char_inicio, c.char_fim,
       c.texto,
       a.id, a.tribunal, a.num_acordao, a.ano_acordao, a.colegiado, a.relator,
       a.data_sessao, a.processo, a.tipo_processo, a.url_processo
  FROM acordao_chunks c
  JOIN acordaos a ON a.id = c.acordao_id
 WHERE c.id = ANY(%(ids)s)
"""


def hidratar(conn, chunk_ids: Sequence) -> dict:
    """Texto, sequência e âncora dos chunks de uma página, numa ida ao banco.

    Devolve um dicionário por `chunk_id` porque a ordem que importa é a da
    fusão, e não a que o Postgres escolher para devolver as linhas. Reordenar no
    Python sobre um dicionário é O(n) e não depende de `ORDER BY` nenhum — pôr um
    `array_position` na consulta só para preservar ordem seria trabalho de banco
    para resolver um problema que não é do banco.
    """
    if not chunk_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(SELECT_PAGINA, {"ids": [str(i) for i in chunk_ids]})
        linhas = cur.fetchall()

    hidratados = {}
    for linha in linhas:
        (chunk_id, secao_id, secao, sequencia, ini, fim, texto,
         acordao_id, tribunal, num, ano, colegiado, relator, data_sessao,
         processo, tipo_processo, url) = linha
        hidratados[chunk_id] = {
            "chunk_id": str(chunk_id), "secao_id": str(secao_id), "secao": secao,
            "sequencia": sequencia, "char_inicio": ini, "char_fim": fim,
            "trecho": texto,
            "acordao": Referencia(
                acordao_id=str(acordao_id), tribunal=tribunal, num=num, ano=ano,
                colegiado=colegiado, relator=relator, data_sessao=data_sessao,
                processo=processo, tipo_processo=tipo_processo, url_processo=url,
            ),
        }
    return hidratados


# ------------------------------------------------------------------- a busca

def hibrida(
    conn,
    consulta: str,
    *,
    embeddador=None,
    filtros: Filtros | None = None,
    pagina: int = 1,
    tamanho: int = PAGINA,
    recuperados: int = RECUPERADOS,
    versao: str | None = None,
    variante: embedding.Variante | None = None,
    ef_search: int = busca_vetorial.EF_SEARCH,
    pesos: Sequence[float] = fusao.PESOS,
    k_rrf: int = fusao.K_RRF,
    estrategia: str = ESTRATEGIA,
    iterative_scan: str | None = None,
    limiar: float = busca_lexical.LIMIAR_DF,
    quantos_termos: int = busca_lexical.TERMOS,
    teto: int | None = busca_lexical.TETO,
    total_chunks: int | None = None,
    destaque: bool = False,
) -> Resposta:
    """As duas pernas, a fusão e uma página dela — o caminho que a API serve.

    A ordem das pernas em `pesos` é (lexical, vetorial), a mesma de `fusao.PESOS`
    e a mesma que a avaliação varreu. Peso zero desliga uma perna inteira, e
    desligar aqui é mais barato que desligar na fusão: a perna nem roda.

    `pagina` é 1-based porque é o que aparece na query string de quem consome.

    Sem `embeddador`, a perna vetorial não roda e `aviso` diz isso. Não é caso de
    erro: é o estado de uma máquina sem GPU, ou de uma rodada de embedding que
    ainda não terminou, e nos dois a perna lexical continua respondendo.
    """
    inicio = time.monotonic()
    filtros = filtros or Filtros()
    versao = versao or chunking.versao()
    tamanho = max(1, min(int(tamanho), PAGINA_MAXIMA))
    pagina = max(1, int(pagina))

    peso_lexical = pesos[0] if len(pesos) > 0 else 1.0
    peso_vetorial = pesos[1] if len(pesos) > 1 else 1.0

    resposta = Resposta(
        pagina=pagina, tamanho=tamanho, teto=recuperados, filtros=filtros,
        versao=versao, k_rrf=k_rrf, pesos=(peso_lexical, peso_vetorial),
    )

    listas: list[list] = []
    pesos_usados: list[float] = []
    lexico: dict = {}
    vetorial: dict = {}
    tsquery = ""

    if peso_lexical:
        busca = busca_lexical.buscar(
            conn, consulta, versao=versao, teto=teto, k=recuperados,
            limiar=limiar, quantos_termos=quantos_termos, com_texto=False,
            total_chunks=total_chunks, filtros=filtros, estrategia=estrategia,
        )
        listas.append([t.chunk_id for t in busca.trechos])
        pesos_usados.append(peso_lexical)
        lexico = {t.chunk_id: Posicao(i, t.escore)
                  for i, t in enumerate(busca.trechos, start=1)}
        tsquery = busca.tsquery
        resposta.pernas.append(Perna(
            nome="lexical", trechos=len(busca.trechos), segundos=busca.segundos,
            detalhe={
                "termos": [t.lexema for t in busca.selecao.escolhidos],
                "tsquery": busca.tsquery,
                "candidatos": busca.candidatos,
                "no_teto": busca.no_teto,
                "tentativas": busca.tentativas,
                "so_comuns": busca.selecao.so_comuns,
                "df_ausente": busca.selecao.df_ausente,
            },
        ))

    if peso_vetorial and embeddador is not None:
        busca = busca_vetorial.buscar(
            conn, consulta, embeddador=embeddador, variante=variante,
            versao=versao, k=recuperados, ef_search=ef_search, com_texto=False,
            filtros=filtros, estrategia=estrategia, iterative_scan=iterative_scan,
        )
        listas.append([t.chunk_id for t in busca.trechos])
        pesos_usados.append(peso_vetorial)
        vetorial = {t.chunk_id: Posicao(i, t.escore)
                    for i, t in enumerate(busca.trechos, start=1)}
        resposta.variante = busca.variante
        resposta.pernas.append(Perna(
            nome="vetorial", trechos=len(busca.trechos), segundos=busca.segundos,
            segundos_embedding=busca.segundos_embedding,
            detalhe={
                "variante": busca.variante,
                "ef_search": busca.ef_search,
                "iterative_scan": busca.iterative_scan,
                "descartados": busca.descartados,
            },
        ))
    elif peso_vetorial:
        resposta.aviso = (
            "sem serviço de embedding: só a perna lexical respondeu. O ranking "
            "é o da régua de D-031, não o da fusão medida em D-034."
        )

    ordem = fusao.fundir(listas, pesos_usados, k_rrf) if listas else []
    # O escore de RRF de cada chave. `fundir` devolve só a ordem, e é a resposta
    # que precisa do número — recalculá-lo aqui custa uma passada sobre listas
    # que já estão na memória, e mantém `fundir` sendo a função pura de §8, que é
    # a que a varredura da etapa 7 roda milhares de vezes.
    escores: dict = {}
    for lista, peso in zip(listas, pesos_usados):
        for lugar, chave in enumerate(lista, start=1):
            escores[chave] = escores.get(chave, 0.0) + peso / (k_rrf + lugar)

    resposta.recuperados = len(ordem)
    resposta.paginas = (len(ordem) + tamanho - 1) // tamanho
    # Acórdãos distintos no conjunto **inteiro**, não na página: é a resposta a
    # "quantos acórdãos isto achou", e contar só os da página responderia "no
    # máximo 20", que não é informação.
    vistos: dict = {}
    for chave in ordem:
        vistos.setdefault(chave, None)

    fatia = ordem[(pagina - 1) * tamanho: pagina * tamanho]
    hidratados = hidratar(conn, fatia)
    # O destaque é da **página**, e depois da hidratação: marcar os 400
    # candidatos para mostrar 20 seria o mesmo erro que `com_texto=False` evita
    # nas pernas, com o `ts_headline` cobrando por cima.
    #
    # Sem perna lexical não há `tsquery`, e aí `marcados` fica vazio e todo item
    # sai com `destaque=None`. É o estado certo: "ninguém procurou termo neste
    # trecho" não é o mesmo que "procurou e não achou", e a tela diz coisas
    # diferentes nos dois casos (§2.5).
    marcados = destacar(conn, fatia, tsquery) if destaque else {}
    for chave in fatia:
        dados = hidratados.get(chave)
        if dados is None:
            # O chunk sumiu entre a recuperação e a hidratação — um `--refazer`
            # de chunking rodando por baixo. Pular é a única saída honesta:
            # devolver um item sem offset quebraria JUR07, que é o que a âncora
            # existe para não quebrar.
            continue
        resposta.itens.append(Item(
            rrf=escores.get(chave, 0.0),
            lexico=lexico.get(chave), vetorial=vetorial.get(chave),
            destaque=marcados.get(chave), **dados,
        ))

    # Quando a página **é** o conjunto inteiro, os acórdãos já estão hidratados e
    # contá-los é de graça. A condição tem de olhar a página e não só o tamanho
    # do conjunto: a página 40 de um conjunto de seis itens é vazia, e contar a
    # partir dela responderia zero acórdãos para uma busca que achou seis.
    if pagina == 1 and len(ordem) <= tamanho:
        resposta.acordaos = len({i.acordao.acordao_id for i in resposta.itens})
    else:
        resposta.acordaos = _acordaos_do_conjunto(conn, ordem)
    resposta.segundos = time.monotonic() - inicio
    return resposta


def _acordaos_do_conjunto(conn, chunk_ids: Sequence) -> int:
    """Quantos acórdãos distintos o conjunto recuperado toca.

    Uma consulta a mais, e ela se paga: sem esse número a resposta diria "200
    trechos" e quem lê não teria como saber se são 200 acórdãos ou um acórdão
    gigante ocupando a lista inteira — que é o viés que a etapa 6 mediu e a
    etapa 8 explicou pelo prefixo compartilhado (D-035).
    """
    if not chunk_ids:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(DISTINCT acordao_id) FROM acordao_chunks"
            " WHERE id = ANY(%s)",
            ([str(i) for i in chunk_ids],),
        )
        return cur.fetchone()[0]


# ----------------------------------------------------- o acórdão e as seções

SELECT_ACORDAO = """
SELECT a.id, a.tribunal, a.num_acordao, a.ano_acordao, a.colegiado, a.relator,
       a.data_sessao, a.processo, a.tipo_processo, a.url_processo,
       a.titulo, a.tipo, a.situacao, a.assunto, a.entidade, a.relator,
       a.unidade_tecnica, a.sumario
  FROM acordaos a
 WHERE a.id = %(id)s
"""

SELECT_SECOES = """
SELECT s.secao, s.ordem, s.n_chars,
       (SELECT count(*) FROM acordao_chunks c
         WHERE c.secao_id = s.id AND c.versao_pipeline = %(versao)s)
  FROM acordao_secoes s
 WHERE s.acordao_id = %(id)s
 ORDER BY s.ordem
"""


def acordao(conn, acordao_id: str, versao: str | None = None) -> dict | None:
    """Metadados do acórdão e a lista de seções dele — `GET /acordaos/{id}`.

    Devolve `None` quando o id não existe, e deixa o 404 para quem serve: este
    módulo não sabe de HTTP, e é o que permite testar o caminho inteiro sem
    subir servidor nenhum.
    """
    versao = versao or chunking.versao()
    with conn.cursor() as cur:
        cur.execute(SELECT_ACORDAO, {"id": str(acordao_id)})
        linha = cur.fetchone()
        if linha is None:
            return None
        cur.execute(SELECT_SECOES, {"id": str(acordao_id), "versao": versao})
        secoes = cur.fetchall()

    (ident, tribunal, num, ano, colegiado, relator, data_sessao, processo,
     tipo_processo, url, titulo, tipo, situacao, assunto, entidade, _relator,
     unidade, sumario) = linha
    return {
        "acordao": Referencia(
            acordao_id=str(ident), tribunal=tribunal, num=num, ano=ano,
            colegiado=colegiado, relator=relator, data_sessao=data_sessao,
            processo=processo, tipo_processo=tipo_processo, url_processo=url,
        ),
        "titulo": titulo, "tipo": tipo, "situacao": situacao,
        "assunto": assunto, "entidade": entidade, "unidade_tecnica": unidade,
        "sumario": sumario,
        "versao_chunking": versao,
        "secoes": [
            {"secao": secao, "ordem": ordem, "n_chars": n_chars, "chunks": chunks}
            for secao, ordem, n_chars, chunks in secoes
        ],
    }


SELECT_SECAO = """
SELECT s.id, s.secao, s.ordem, s.n_chars,
       substr(s.texto, %(de)s + 1, %(quanto)s)
  FROM acordao_secoes s
 WHERE s.acordao_id = %(id)s AND s.secao = %(secao)s
"""

# Quanto do documento vem de uma vez quando ninguém pede janela. Alto o
# bastante para que o caso mediano chegue inteiro (§2.2 mediu p50 de 33.051
# chars para a seção que contém um trecho sorteado) e baixo o bastante para que
# a cauda não venha junto: o p90 é 189.921 e o máximo é 2.151.868.
#
# O corte **não é do banco.** Ler os 2,1 MB da maior seção custa 10 ms, e a
# janela de 20.000 custa 17 ms — o Postgres é indiferente. Quem paga são a rede
# e o navegador, e é por eles que este número existe.
JANELA = 40000

SELECT_UM_CHUNK = """
SELECT c.id, c.acordao_id, c.secao_id, c.secao, c.sequencia,
       c.char_inicio, c.char_fim
  FROM acordao_chunks c
 WHERE c.id = %(id)s AND c.versao_pipeline = %(versao)s
"""


def posicao_do_chunk(conn, chunk_id: str, versao: str | None = None) -> dict | None:
    """Onde um trecho está — para centrar a janela de leitura nele (P-4).

    Uma busca por chave primária, e não a lista de chunks da seção: a pior seção
    do corpus tem 1.639 deles, e carregar 1.639 linhas para ler quatro inteiros
    de uma seria o mesmo erro de escala que a janela existe para corrigir.

    Devolve `None` quando o trecho não existe **nesta versão de chunking** — um
    link antigo depois de um `--refazer` cai aqui, e a página tem de dizer que o
    trecho sumiu em vez de abrir a seção no começo como se nada tivesse
    acontecido.
    """
    versao = versao or chunking.versao()
    with conn.cursor() as cur:
        cur.execute(SELECT_UM_CHUNK, {"id": str(chunk_id), "versao": versao})
        linha = cur.fetchone()
    if linha is None:
        return None
    cid, acordao_id, secao_id, secao_nome, sequencia, ini, fim = linha
    return {"chunk_id": str(cid), "acordao_id": str(acordao_id),
            "secao_id": str(secao_id), "secao": secao_nome,
            "sequencia": sequencia, "char_inicio": ini, "char_fim": fim}


SELECT_CHUNKS_DA_SECAO = """
SELECT c.id, c.sequencia, c.char_inicio, c.char_fim
  FROM acordao_chunks c
 WHERE c.secao_id = %(secao_id)s AND c.versao_pipeline = %(versao)s
 ORDER BY c.sequencia
"""


def secao(conn, acordao_id: str, nome: str, versao: str | None = None,
          de_char: int | None = None, ate_char: int | None = None) -> dict | None:
    """Uma seção, com as fronteiras dos chunks dela — inteira ou em janela (P-4).

    §10 da Fase 2 previu que a Fase 3 receberia o texto inteiro e pintaria os
    offsets em cima. **A medição derrubou esse desenho**: do ponto de vista de um
    trecho sorteado — que é o caminho real, alguém clica num resultado —, a
    seção que o contém tem p50 de 33 KB, p90 de 190 KB e máximo de 2,1 MB, e
    20,6% dos trechos vivem em seção acima de 100 KB (§2.2). Um em cada cinco
    cliques baixaria mais de 100 KB.

    Com `de_char`/`ate_char`, a resposta traz a janela pedida e **diz** que é
    janela; sem eles, traz até `JANELA` chars a partir do início e diz o mesmo
    quando a seção não coube. A resposta nunca finge estar completa.

    Os offsets são recortados contra `[0, n_chars]` em vez de virarem erro: uma
    janela pedida além do fim é o botão "mais 20 mil" na última tela, e responder
    400 ali seria transformar o fim do documento em falha de quem clicou.

    **As fronteiras dos chunks acompanham a janela, e não a seção.** §10 da Fase
    2 escreveu que mandá-las todas "custa alguns inteiros"; a etapa 3 mediu, e a
    frase está certa por chunk e errada por seção. A pior seção do corpus tem
    **1.639 chunks**, e a lista deles pesa **190 KB de JSON contra 41 KB de
    texto** — a estrutura que descreve o documento passou a ser cinco vezes o
    pedaço de documento que se pediu. Quando há janela, só vêm os chunks que a
    cruzam, e `chunks_na_secao` diz quantos existem ao todo. Sem janela, nada
    muda: todos cruzam.
    """
    versao = versao or chunking.versao()
    janela_pedida = de_char is not None or ate_char is not None

    with conn.cursor() as cur:
        # `n_chars` primeiro, porque é ele que limita a janela — e pedir o texto
        # antes de saber o tamanho é justamente o que P-4 evita.
        cur.execute("SELECT id, secao, ordem, n_chars FROM acordao_secoes"
                    " WHERE acordao_id = %(id)s AND secao = %(secao)s",
                    {"id": str(acordao_id), "secao": nome})
        linha = cur.fetchone()
        if linha is None:
            return None
        secao_id, secao_nome, ordem, n_chars = linha

        inicio = max(0, min(int(de_char or 0), n_chars))
        fim = n_chars if ate_char is None else max(inicio, min(int(ate_char), n_chars))
        if not janela_pedida:
            fim = min(n_chars, inicio + JANELA)

        cur.execute(SELECT_SECAO, {"id": str(acordao_id), "secao": nome,
                                   "de": inicio, "quanto": fim - inicio})
        texto = cur.fetchone()[4]
        cur.execute(SELECT_CHUNKS_DA_SECAO,
                    {"secao_id": secao_id, "versao": versao})
        chunks = cur.fetchall()

    em_janela = [
        {"chunk_id": str(cid), "sequencia": seq,
         "char_inicio": ini, "char_fim": fim_c}
        for cid, seq, ini, fim_c in chunks
        # Cruza a janela: começa antes do fim dela e termina depois do começo.
        # O trecho que só encosta na borda entra — é ele que a tela precisa
        # marcar quando alguém encolhe a margem até o limite.
        if ini <= fim and fim_c >= inicio
    ]
    dados = {
        "acordao_id": str(acordao_id),
        "secao_id": str(secao_id), "secao": secao_nome, "ordem": ordem,
        "n_chars": n_chars, "texto": texto,
        "versao_chunking": versao,
        "chunks": em_janela,
    }
    # As quatro chaves da janela só existem quando há janela — sem elas a
    # resposta é campo a campo a da etapa 10, que é o que §9 do plano promete
    # como acréscimo compatível.
    if inicio or fim < n_chars:
        dados["de_char"] = inicio
        dados["ate_char"] = fim
        dados["completa"] = False
        dados["chunks_na_secao"] = len(chunks)
    return dados


# -------------------------------------------------------- o vocabulário

# Os campos que viram lista na tela, e o motivo de a lista caber: §2.7 mediu
# `colegiado` com 3 valores, `tribunal` com 1, `secao` com 8, `relator` com 17 e
# `tipo_processo` com 36. `unidade_tecnica` tem 764 e fica de fora — não é
# vocabulário, é catálogo, e uma lista de 764 itens não responde nada antes do
# clique.
CAMPOS_DO_VOCABULARIO = ("tribunal", "colegiado", "tipo_processo", "relator")

# O maior vocabulário que ainda é lista. Um campo que passar disso volta a ser
# campo de texto na tela, e é melhor descobrir isso aqui do que na página.
TETO_DO_VOCABULARIO = 200


def vocabulario(conn, versao: str | None = None) -> dict:
    """Os valores possíveis de cada filtro fechado, com quantos acórdãos cada um.

    A contagem vem junto porque "Plenário (13.434)" responde antes do clique a
    pergunta que o clique faria — e porque um valor com contagem zero num
    vocabulário derivado do próprio corpus é sinal de que a derivação quebrou,
    não de que o valor é raro.

    **Calculado uma vez, na subida.** O corpus está congelado
    ([D-026](../../docs/DECISOES.md#d-026)), e é só por isso que isto é honesto.
    Se um dia descongelar, isto vira cache com invalidação — e a decisão fica
    escrita aqui, em vez de virar um `SELECT DISTINCT` escondido num template.
    """
    versao = versao or chunking.versao()
    saida: dict[str, list] = {}
    with conn.cursor() as cur:
        for campo in CAMPOS_DO_VOCABULARIO:
            cur.execute(
                f"SELECT {campo}, count(*) FROM acordaos"
                f" WHERE {campo} IS NOT NULL AND {campo} <> ''"
                f" GROUP BY 1 ORDER BY 2 DESC LIMIT %s",
                (TETO_DO_VOCABULARIO + 1,),
            )
            valores = cur.fetchall()
            saida[campo] = [{"valor": v, "acordaos": n}
                            for v, n in valores[:TETO_DO_VOCABULARIO]]
            saida[f"{campo}_truncado"] = len(valores) > TETO_DO_VOCABULARIO
        # `secao` mora no chunk e não no acórdão — é o único dos sete filtros
        # que é assim desde a Fase 1, e a contagem dele é de trechos, não de
        # acórdãos. Misturar as duas contagens numa coluna só faria "8.421" e
        # "8.421" quererem dizer coisas diferentes na mesma tela.
        cur.execute(
            "SELECT secao, count(*) FROM acordao_chunks"
            " WHERE versao_pipeline = %s GROUP BY 1 ORDER BY 2 DESC",
            (versao,),
        )
        saida["secao"] = [{"valor": v, "trechos": n} for v, n in cur.fetchall()]
        saida["secao_truncado"] = False
    return saida


# ------------------------------------------------------------------- a saúde

def saude(conn, variante: embedding.Variante | None = None,
          versao: str | None = None, modelo_carregado: str | None = None) -> dict:
    """O que `/saude` declara — §10.

    A frase de §10 que dá o motivo: é isto que impede o cenário mais chato da
    fase, "a API respondendo com meia perna vetorial porque a rodada de embedding
    caiu no meio, sem que nada apite". Por isso `cobertura` não é um booleano: é
    quantos chunks do recorte de P-3 têm vetor, contra quantos deveriam ter. Uma
    rodada interrompida é estado legítimo (a invariante 2 de §13 a trata como
    aviso), e o número é exatamente o que `./teiu embeddar` vai retomar.
    """
    versao = versao or chunking.versao()
    if variante is None:
        variante = embedding.Variante(config.MODELO_EMBEDDING, versao)

    estado = {
        "banco": False, "erro": None,
        "versao_chunking": versao,
        "variante": variante.rotulo,
        "modelo_carregado": modelo_carregado,
        "chunks": 0, "acordaos": 0,
        "recorte_vetorial": 0, "vetores": 0, "cobertura": 0.0,
        "indice": None, "lexema_df": 0,
    }
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM acordaos")
            estado["acordaos"] = cur.fetchone()[0]
            cur.execute(
                "SELECT count(*) FROM acordao_chunks WHERE versao_pipeline = %s",
                (versao,),
            )
            estado["chunks"] = cur.fetchone()[0]
            estado["vetores"] = busca_vetorial.quantos_vetores(conn, variante)
            estado["indice"] = busca_vetorial.existe_indice(conn, variante)
            estado["lexema_df"] = busca_lexical.total_chunks_da_df(conn, versao)
        # O denominador da cobertura sai de `embedding.chunks_a_embeddar`, e não
        # de um `count` escrito aqui: é a mesma função que `./teiu embeddar` usa
        # para saber o que falta. Se as duas divergissem, `/saude` diria
        # "completo" sobre um recorte que o comando ainda considera pendente —
        # e o sintoma seria exatamente o que este endpoint existe para evitar.
        estado["recorte_vetorial"] = embedding.chunks_a_embeddar(conn, versao)
        estado["banco"] = True
    except Exception as exc:                      # noqa: BLE001
        estado["erro"] = f"{type(exc).__name__}: {exc}"
        return estado

    if estado["recorte_vetorial"]:
        estado["cobertura"] = estado["vetores"] / estado["recorte_vetorial"]
    # Três frases, e as três são estados diferentes que a API precisa distinguir
    # de "está tudo bem": sem vetor nenhum a busca é a régua; com vetor parcial
    # ela é a fusão sobre meio corpus, que é pior que as duas coisas anteriores
    # porque parece certa; sem índice ela responde o vizinho exato e a latência
    # não é a do sistema.
    problemas = []
    if not estado["vetores"]:
        problemas.append("nenhum vetor desta variante: só a perna lexical responde")
    elif estado["cobertura"] < 0.999:
        problemas.append(
            f"cobertura vetorial em {estado['cobertura']:.1%} — "
            f"{estado['recorte_vetorial'] - estado['vetores']:,} chunks sem vetor; "
            "rode `./teiu embeddar` para retomar"
        )
    if estado["vetores"] and not estado["indice"]:
        problemas.append("sem índice HNSW: a busca varre a tabela e a latência "
                         "não é a do sistema")
    if estado["lexema_df"] != estado["chunks"]:
        problemas.append(
            f"lexema_df conta {estado['lexema_df']:,} chunks e a versão tem "
            f"{estado['chunks']:,}: a seleção por raridade está sobre df velha"
        )
    estado["problemas"] = problemas
    estado["ok"] = not problemas
    return estado

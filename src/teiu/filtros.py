"""Os filtros de JUR03 e JUR04, e onde eles entram na consulta — P-7, etapa 9.

**A regra é uma só: filtrar dentro de cada perna, nunca sobre o resultado
fundido.** O erro clássico que P-7 nomeia não é lentidão, é resultado vazio:
pedir "Plenário, 2026" e receber nada porque os 200 chunks que as pernas
recuperaram eram todos de outro colegiado. A fusão recebe listas já filtradas,
ou a fusão não tem o que fundir.

Este módulo existe para que essa regra tenha **um** lugar. Os sete filtros de §9
são os mesmos para a perna lexical, para a vetorial, para o caminho sem consulta
e para a API da etapa 10; escrevê-los quatro vezes é como três deles ficam certos
e o quarto passa a devolver um recorte diferente sem sintoma nenhum.

**Seis deles moram em `acordaos`, um mora no chunk.** `secao` já está
desnormalizado em `acordao_chunks` desde a Fase 1, e por isso é o único que
filtra sem tocar em outra tabela — o que faz dele, de quebra, o régua da medição
de desnormalização da etapa 9: ele é o que os outros seis *seriam* se a
desnormalização de P-7 fosse feita.

## As quatro amarrações

O que muda entre elas é só *como* a restrição de `acordaos` se prende ao chunk.
Três são corretas e disputam desempenho; a quarta é o erro, e está aqui porque
medir o erro é o que dá tamanho ao acerto.

| | forma | |
|---|---|---|
| `semi` | `c.acordao_id IN (SELECT id FROM acordaos WHERE …)` | o que P-7 escreve |
| `exists` | `EXISTS (SELECT 1 FROM acordaos a WHERE a.id = c.acordao_id AND …)` | correlacionada |
| `junta` | `JOIN acordaos a ON a.id = c.acordao_id AND …` | junção explícita |
| `pos` | a mesma restrição, **depois** do `LIMIT k` | o erro de P-7 |

As três primeiras são reescritas para a mesma coisa pelo planner em quase todo
caso — o Postgres normaliza `IN` e `EXISTS` para semi-junção. "Quase" é o motivo
de a etapa 9 medir em vez de afirmar: o `IN` sobre um conjunto muito seletivo e o
`EXISTS` sobre um muito largo não caem no mesmo plano, e é o `EXPLAIN` que diz
onde a fronteira fica neste corpus.

`pos` não é uma quarta opção: é a linha de base do estrago. Ela devolve **menos
que k** por construção, e quanto mais seletivo o filtro, mais perto de zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

# As três corretas, na ordem em que o relatório da etapa 9 as compara, mais o
# erro. `pos` fica fora de `ESTRATEGIAS` de propósito: nada além da medição deve
# poder escolhê-la por engano a partir de uma lista.
ESTRATEGIAS = ("semi", "exists", "junta")
ESTRATEGIA = "semi"
PLACEMENTS = ESTRATEGIAS + ("pos",)

# Quantos itens a listagem sem consulta devolve por página.
PAGINA = 20


def _tupla(valor) -> tuple:
    """`None` vira vazio, string vira tupla de uma, sequência vira tupla.

    Existe porque os filtros multivalorados (`colegiado`, `secao`,
    `tipo_processo`) chegam de três origens com três formas — `argparse` com
    `nargs`, query string da API, e chamada direta em teste — e um `str` passado
    onde se espera uma sequência viraria uma lista de letras sem dar erro.
    """
    if valor is None:
        return ()
    if isinstance(valor, str):
        return (valor,) if valor else ()
    return tuple(v for v in valor if v)


@dataclass(frozen=True)
class Filtros:
    """Os sete filtros de §9. Nenhum é obrigatório; todos combinam entre si.

    `de` e `ate` são **inclusivos nos dois extremos** e independentes: só `de` é
    "daí em diante", só `ate` é "até aí". É o que JUR03 pede ao proibir o
    "últimos N anos" — o intervalo é do usuário, não do sistema.
    """

    de: date | None = None
    ate: date | None = None
    colegiado: tuple[str, ...] = ()
    relator: str | None = None
    processo: str | None = None
    tipo_processo: tuple[str, ...] = ()
    tribunal: str | None = None
    secao: tuple[str, ...] = ()

    def __post_init__(self):
        # `frozen=True` e normalização convivem por `object.__setattr__`, que é
        # a saída que o próprio dataclasses documenta para isto.
        for campo in ("colegiado", "tipo_processo", "secao"):
            object.__setattr__(self, campo, _tupla(getattr(self, campo)))

    # ------------------------------------------------------------- perguntas

    @property
    def sobre_acordao(self) -> bool:
        """Precisa da tabela `acordaos` — ou seja, precisa de amarração."""
        return any((self.de, self.ate, self.colegiado, self.relator,
                    self.processo, self.tipo_processo, self.tribunal))

    @property
    def sobre_chunk(self) -> bool:
        """Resolve-se dentro de `acordao_chunks`, sem tocar em `acordaos`."""
        return bool(self.secao)

    @property
    def vazio(self) -> bool:
        return not (self.sobre_acordao or self.sobre_chunk)

    @property
    def descricao(self) -> str:
        partes = []
        if self.de and self.ate:
            partes.append(f"{self.de} a {self.ate}")
        elif self.de:
            partes.append(f"de {self.de}")
        elif self.ate:
            partes.append(f"até {self.ate}")
        if self.colegiado:
            partes.append("/".join(self.colegiado))
        if self.relator:
            partes.append(f"relator ~ {self.relator}")
        if self.processo:
            partes.append(f"processo {self.processo}")
        if self.tipo_processo:
            partes.append("/".join(self.tipo_processo))
        if self.tribunal:
            partes.append(self.tribunal)
        if self.secao:
            partes.append("seção " + "/".join(self.secao))
        return " · ".join(partes) or "sem filtro"

    # ----------------------------------------------------------------- o SQL

    def condicoes_acordao(self, alias: str = "a", prefixo: str = "f"):
        """Os predicados sobre `acordaos`, e os parâmetros deles.

        `relator` é `ILIKE %texto%` porque é assim que o índice trigram da Fase 0
        (`acordaos_relator_trgm_idx`) responde — e porque o nome do relator no
        dado do TCU é caixa alta sem acento padronizado, o que faz igualdade
        exata ser uma promessa que o corpus não cumpre.
        """
        cond: list[str] = []
        params: dict = {}
        if self.de:
            cond.append(f"{alias}.data_sessao >= %({prefixo}_de)s")
            params[f"{prefixo}_de"] = self.de
        if self.ate:
            cond.append(f"{alias}.data_sessao <= %({prefixo}_ate)s")
            params[f"{prefixo}_ate"] = self.ate
        if self.colegiado:
            cond.append(f"{alias}.colegiado = ANY(%({prefixo}_colegiado)s)")
            params[f"{prefixo}_colegiado"] = list(self.colegiado)
        if self.relator:
            cond.append(f"{alias}.relator ILIKE %({prefixo}_relator)s")
            params[f"{prefixo}_relator"] = f"%{self.relator}%"
        if self.processo:
            cond.append(f"{alias}.processo = %({prefixo}_processo)s")
            params[f"{prefixo}_processo"] = self.processo
        if self.tipo_processo:
            cond.append(f"{alias}.tipo_processo = ANY(%({prefixo}_tipo)s)")
            params[f"{prefixo}_tipo"] = list(self.tipo_processo)
        if self.tribunal:
            cond.append(f"{alias}.tribunal = %({prefixo}_tribunal)s")
            params[f"{prefixo}_tribunal"] = self.tribunal
        return cond, params

    def condicoes_chunk(self, alias: str = "c", prefixo: str = "f"):
        """O predicado que já se resolve no chunk. Hoje é só `secao`."""
        if not self.secao:
            return [], {}
        return ([f"{alias}.secao = ANY(%({prefixo}_secao)s)"],
                {f"{prefixo}_secao": list(self.secao)})


# --------------------------------------------------------------- amarração

@dataclass(frozen=True)
class Amarracao:
    """O que a perna precisa costurar na consulta dela: um `JOIN`, um `AND`, e
    os parâmetros. Três campos porque as três estratégias corretas ocupam
    lugares diferentes da mesma consulta, e a perna não deveria precisar saber
    qual delas está montando."""

    junta: str = ""
    onde: str = ""
    params: dict = None
    fora: str = ""     # o pedaço que `pos` empurra para depois do LIMIT

    def __post_init__(self):
        if self.params is None:
            object.__setattr__(self, "params", {})


def amarrar(filtros: Filtros | None, estrategia: str = ESTRATEGIA,
            chunk: str = "c", prefixo: str = "f") -> Amarracao:
    """O fragmento de SQL que prende os filtros ao chunk de alias `chunk`.

    Devolve as três peças separadas em vez de uma consulta pronta porque as
    pernas têm formas diferentes — a lexical filtra dentro de uma CTE sobre
    `acordao_chunks`, a vetorial dentro de uma CTE sobre a tabela de embeddings
    que **não tem `acordao_id`** e por isso já entra em `acordao_chunks` de
    qualquer jeito. O que é comum entre elas é exatamente isto: o predicado.

    `pos` devolve o predicado em `fora`, e nada em `onde`. Quem chama é que sabe
    onde fica o "depois do `LIMIT`"; o módulo só se recusa a fingir que os dois
    lugares são o mesmo.
    """
    if filtros is None or filtros.vazio:
        return Amarracao()
    if estrategia not in PLACEMENTS:
        raise ValueError(
            f"estratégia desconhecida: {estrategia!r} — "
            f"as que existem são {', '.join(PLACEMENTS)}"
        )

    cond_chunk, params = filtros.condicoes_chunk(chunk, prefixo)
    cond_acordao, p_acordao = filtros.condicoes_acordao("fa", prefixo)
    params = {**params, **p_acordao}

    # O filtro de seção nunca é "pós": ele já está no chunk, e adiá-lo seria
    # inventar um custo que a Fase 1 já tinha pago.
    onde = list(cond_chunk)
    fora: list[str] = []

    if cond_acordao:
        alvo = onde if estrategia != "pos" else fora
        junta = ""
        if estrategia == "semi":
            alvo.append(
                f"{chunk}.acordao_id IN (SELECT fa.id FROM acordaos fa"
                f" WHERE {' AND '.join(cond_acordao)})"
            )
        elif estrategia == "exists":
            alvo.append(
                f"EXISTS (SELECT 1 FROM acordaos fa"
                f" WHERE fa.id = {chunk}.acordao_id"
                f" AND {' AND '.join(cond_acordao)})"
            )
        elif estrategia == "junta":
            junta = f"JOIN acordaos fa ON fa.id = {chunk}.acordao_id"
            alvo.extend(cond_acordao)
        else:  # pos
            alvo.append(
                f"{chunk}.acordao_id IN (SELECT fa.id FROM acordaos fa"
                f" WHERE {' AND '.join(cond_acordao)})"
            )
    else:
        junta = ""

    return Amarracao(
        junta=junta,
        onde=("".join(f" AND {c}" for c in onde)),
        params=params,
        fora=("".join(f" AND {c}" for c in fora)),
    )


# ------------------------------------------------- o caminho sem consulta

# "Tudo do Plenário em março de 2026" não passa por perna nenhuma: não há texto
# a casar nem vetor a comparar, só um recorte de `acordaos` em ordem de data. É
# o único caminho da fase em que **paginação por keyset é honesta** — a ordem é
# estável sobre o corpus inteiro, ao contrário do escore de RRF (P-10).
#
# `NULLS LAST` não é enfeite: 31 dos 102.303 acórdãos não têm `data_sessao`, e o
# padrão do Postgres em `DESC` é pôr nulo **primeiro** — a primeira página do
# "mais recente primeiro" começaria pelos que não têm data.
SELECT_LISTAR = """
SELECT a.id, a.num_acordao, a.ano_acordao, a.colegiado, a.relator,
       a.data_sessao, a.processo, a.tipo_processo, a.url_processo
  FROM acordaos a
 WHERE {onde}
 ORDER BY a.data_sessao DESC NULLS LAST, a.id DESC
 LIMIT %(limite)s
"""


@dataclass(frozen=True)
class Acordao:
    """Um acórdão do caminho sem consulta. Não é `Trecho`: sem consulta não há
    trecho — não existe offset a citar porque nada casou em lugar nenhum. Dizer
    isso com outro tipo é mais barato que devolver um `Trecho` com offsets
    inventados e deixar JUR07 apoiado neles."""

    acordao_id: object
    num_acordao: int | None
    ano_acordao: int | None
    colegiado: str | None
    relator: str | None
    data_sessao: date | None
    processo: str | None
    tipo_processo: str | None
    url_processo: str | None

    @property
    def cursor(self) -> tuple:
        """A chave da próxima página: o par que a ordenação usa."""
        return (self.data_sessao, self.acordao_id)


def listar(conn, filtros: Filtros | None = None, *, limite: int = PAGINA,
           apos: tuple | None = None) -> list[Acordao]:
    """Os acórdãos que casam os filtros, do mais recente para o mais antigo.

    `apos` é o `cursor` do último item da página anterior. Duas formas porque o
    `NULLS LAST` parte a ordem em duas faixas, e uma comparação de tupla não
    atravessa a fronteira entre elas: dentro da faixa com data, `(data, id) <
    (cursor)`; na cauda sem data, `data IS NULL AND id < cursor_id`. Enquanto o
    cursor tem data, a cauda inteira ainda está por vir e entra por `OR`.

    O filtro de `secao` é ignorado aqui, e de propósito: seção é atributo de
    chunk, e este caminho não devolve chunk nenhum. Filtrar acórdão por "tem
    algum chunk de VOTO" responderia outra pergunta — todos têm.
    """
    filtros = filtros or Filtros()
    cond, params = filtros.condicoes_acordao("a")
    params["limite"] = limite

    if apos is not None:
        data, ident = apos
        if data is None:
            cond.append("(a.data_sessao IS NULL AND a.id < %(cursor_id)s)")
            params["cursor_id"] = ident
        else:
            cond.append("((a.data_sessao, a.id) < (%(cursor_data)s, %(cursor_id)s)"
                        " OR a.data_sessao IS NULL)")
            params["cursor_data"] = data
            params["cursor_id"] = ident

    sql = SELECT_LISTAR.format(onde=" AND ".join(cond) if cond else "true")
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [Acordao(*linha) for linha in cur.fetchall()]


def contar_acordaos(conn, filtros: Filtros | None) -> int:
    """Quantos acórdãos o filtro deixa passar — a seletividade, medida.

    É o número que decide o desenho da etapa 9: "o caminho mais rápido é ignorar
    os dois índices e varrer os chunks daquele conjunto" (P-7) é uma frase sobre
    *este* número, e sem ele o `EXPLAIN` não tem eixo.
    """
    filtros = filtros or Filtros()
    cond, params = filtros.condicoes_acordao("a")
    sql = ("SELECT count(*) FROM acordaos a WHERE "
           + (" AND ".join(cond) if cond else "true"))
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]

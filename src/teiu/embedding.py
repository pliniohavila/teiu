"""O serviço de embedding — etapa 5 da Fase 2. Implementa P-2 e P-11.

Este módulo é a única porta pela qual texto vira vetor no projeto. Ele não
escreve no banco e não sabe o que é um acórdão: recebe texto, devolve número.
Quem embedda o corpus é a etapa 6; quem embedda a consulta é a API, na etapa 10.

**Dois métodos, não um — e é a razão de ser de P-2.** A família E5 exige
`query: ` nas consultas e `passage: ` nos documentos. Trocar os dois não levanta
exceção nem devolve vazio: devolve vetores plausíveis, no espaço errado, e a
recuperação piora sem sintoma. Num sistema cuja premissa é medição, esse é o
pior modo de falha possível, e por isso a assimetria fica **dentro** da
implementação, onde ela é do modelo, em vez de espalhada por cada chamador que
um dia embeddar alguma coisa.

Cuidado com a palavra "prefixo", que neste projeto quer dizer duas coisas
diferentes:

* o **prefixo de tarefa** (`query: `, `passage: `) é do modelo, é P-2, e mora
  aqui;
* o **prefixo contextual** de [D-002](../../docs/DECISOES.md) é do documento —
  "TCU — Acórdão 123/2024, Plenário… Trecho da seção voto." — e vem colado em
  cada chunk desde a Fase 1. Se ele ajuda ou atrapalha a perna vetorial é
  pergunta em aberto, e a etapa 8 responde por medição; é para isso que
  `texto_do_chunk` tem o botão `com_prefixo`.

**Sobre P-11 — GPU, `fp16` e a CPU de reserva.** O dispositivo é escolhido por
configuração com detecção automática, e o rótulo gravado em
`chunk_embeddings.modelo` **não** inclui nem o dispositivo nem a precisão: §2.8
mediu que os vetores são os mesmos (cosseno mínimo de 0,999757 entre `fp16` e
`fp32`), e fingir que não são obrigaria a re-embeddar 1,2 milhão de chunks só
porque uma rodada foi retomada na CPU. O que o rótulo carrega é o que muda o
vetor: o nome do modelo.

Duas regras de borda que existem para não degradar em silêncio:

1. `--dispositivo cuda` numa máquina sem placa **levanta erro**. Só `auto` cai
   para a CPU, e dizendo por quê. Pedir explicitamente a GPU e receber 27× menos
   velocidade sem aviso é o mesmo tipo de falha que o prefixo trocado.
2. `fp16` na CPU não é suportado de verdade pelo PyTorch (roda, e roda mais
   devagar que `fp32`). Em CPU a precisão volta para `fp32`, e o relatório diz.

O `EmbeddadorFalso` — hash determinístico, sem pesos, sem torch — existe para
que teste de busca, de fusão e de contrato de API não carregue 470 MB de modelo.
Ele respeita os dois prefixos, então um teste consegue provar que consulta e
documento saem em pontos diferentes do espaço, que é a única propriedade de P-2
que dá para verificar sem o modelo real.
"""

from __future__ import annotations

import hashlib
import math
import os
import struct
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol, Sequence, runtime_checkable

from . import config, metricas

# Os prefixos de tarefa da família E5 (P-2). O espaço em branco depois dos dois
# pontos faz parte do prefixo — é assim que o modelo foi treinado.
PREFIXO_CONSULTA = "query: "
PREFIXO_DOCUMENTO = "passage: "


@dataclass(frozen=True)
class Modelo:
    """Um modelo candidato de P-1, com o que o projeto precisa saber dele antes
    de carregá-lo: a dimensão do vetor — que prende o tipo da coluna e, por
    tabela, a migração 004 — e o limite de tokens, que é onde §2.5 mora."""

    nome: str
    dimensao: int
    limite_tokens: int = 512
    pesos_mb: int = 0        # aproximado, só para o relatório dizer o que baixou
    # Apelido de três letras. Serve para nomear índice (identificador do
    # Postgres: 63 caracteres, sem barra) e para caber na coluna de rótulo das
    # tabelas de §11 — `multilingual-e5-small` sozinho já estoura os 26.
    apelido: str = ""

    @property
    def tabela(self) -> str:
        return f"chunk_embeddings_{self.dimensao}"


MODELOS: dict[str, Modelo] = {
    m.nome: m for m in (
        Modelo("intfloat/multilingual-e5-small", 384, pesos_mb=471, apelido="e5s"),
        Modelo("intfloat/multilingual-e5-base", 768, pesos_mb=1112, apelido="e5b"),
        # O de 1024 dimensões não tem tabela na migração 004, de propósito: P-1
        # só o admite "se os dois primeiros decepcionarem", e admiti-lo custaria
        # ~10 h de GPU e ~5,6 GB entre tabela e índice. Fica declarado para que
        # medi-lo seja uma decisão, e não um `--modelo` digitado por engano.
        Modelo("intfloat/multilingual-e5-large", 1024, pesos_mb=2240, apelido="e5l"),
    )
}

# A versão de chunking entra em SQL como **literal** — no predicado do índice
# parcial, que só é usado quando o planner consegue prová-lo — e por isso ela
# passa por aqui antes. O rótulo sai de `chunking.versao()`, mas nada impede
# alguém de digitar `--versao` na linha de comando.
_VERSAO_VALIDA = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,40}$")


@dataclass(frozen=True)
class Variante:
    """O experimento a que um vetor pertence: **tudo que muda o vetor**.

    A dimensão já era distinguida por tabela (D-004) e o modelo por rótulo. A
    etapa 8 acrescenta as outras duas coisas que mudam o vetor sem mudar nenhuma
    das duas: a **versão de chunking** (outro alvo, outro texto) e o **prefixo
    contextual** (D-002). Um vetor de 384 dimensões do `e5-small` pode ser de
    três experimentos diferentes, e antes desta classe os três moravam no mesmo
    espaço vetorial e no mesmo índice HNSW sem sintoma nenhum — metade dos
    vizinhos de uma consulta viria do experimento errado, e o resultado seria
    recall pior, não erro.

    Note o que **não** está aqui, e continua não estando: dispositivo e precisão.
    §2.8 mediu que os vetores são os mesmos, e carimbá-los obrigaria a
    re-embeddar o corpus toda vez que uma rodada fosse retomada na CPU. O
    critério é único e é este — entra o que muda o vetor.
    """

    modelo: str
    versao: str
    com_prefixo: bool = True

    def __post_init__(self) -> None:
        if self.modelo not in MODELOS:
            raise ValueError(
                f"modelo desconhecido: {self.modelo!r}. O nome entra na SQL como "
                f"literal e por isso só sai de embedding.MODELOS. "
                f"Conhecidos: {', '.join(sorted(MODELOS))}"
            )
        if not _VERSAO_VALIDA.match(self.versao or ""):
            raise ValueError(
                f"versão de chunking inválida: {self.versao!r}. Ela entra no "
                f"predicado do índice como literal; só letras, dígitos, ponto, "
                f"traço e sublinhado."
            )

    @property
    def dimensao(self) -> int:
        return MODELOS[self.modelo].dimensao

    @property
    def tabela(self) -> str:
        return MODELOS[self.modelo].tabela

    @property
    def predicado(self) -> str:
        """O `WHERE` que isola este experimento — literal, e por construção o
        mesmo no índice parcial e na busca.

        Ser a **mesma string** nos dois lugares não é economia de digitação: é o
        que garante que o predicado do índice case com o da consulta, que é a
        condição para o Postgres usar um índice parcial. Escrever os dois à mão
        em arquivos diferentes é como se perde um índice de 1,3 GB em silêncio.
        """
        return (f"modelo = '{self.modelo}'"
                f" AND versao_pipeline = '{self.versao}'"
                f" AND com_prefixo = {'true' if self.com_prefixo else 'false'}")

    def predicado_em(self, alias: str) -> str:
        """O mesmo predicado, qualificado por um alias de tabela."""
        return " AND ".join(f"{alias}.{parte}"
                            for parte in self.predicado.split(" AND "))

    @property
    def curto(self) -> str:
        return self.modelo.rsplit("/", 1)[-1]

    @property
    def apelido(self) -> str:
        return MODELOS[self.modelo].apelido or self.curto

    @property
    def tag(self) -> str:
        """O rótulo curto que distingue esta variante numa tabela: `e5s a1800`.

        Curto porque a coluna de §11 tem 26 caracteres e precisa caber junto do
        `ef_search`; completo porque duas linhas que truncam para a mesma string
        são duas linhas que o leitor não pode comparar — que é exatamente o que
        a etapa 8 pede da tabela.
        """
        alvo = self.versao.split("-")[1] if "-" in self.versao else self.versao
        return f"{self.apelido} {alvo}" + ("" if self.com_prefixo else "/sp")

    @property
    def rotulo(self) -> str:
        sem = "" if self.com_prefixo else " · sem prefixo"
        return f"{self.curto} · {self.versao}{sem}"

    @property
    def sufixo(self) -> str:
        """O pedaço que distingue esta variante no nome de um índice."""
        limpo = "".join(c for c in self.versao if c.isalnum())
        return limpo + ("" if self.com_prefixo else "_sp")


# Lote de codificação. §2.8 mediu com 32 — pico de 407 MB de VRAM em 384
# dimensões, contra 3,1 GB livres na placa. Há folga para subir, mas a placa
# divide os 4 GB com a tela do Windows: o padrão fica conservador e o comando
# reduz sozinho se faltar memória, em vez de morrer no meio de 1,2 milhão.
LOTE = 32

# Teto de textos na comparação fp16 × fp32. Os vizinhos são exatos e por força
# bruta (O(n²)): 256 é o tamanho da amostra de §2.5 e roda em menos de um
# segundo; 5.000 rodaria por horas e não diria nada que 256 não diga.
TETO_DA_CONCORDANCIA = 256

# Seções que a perna vetorial não cobre (P-3). O QUORUM são 28.751 chunks de
# lista de presença, mediana de 199 caracteres: não há tese ali para recuperar,
# e o que ele acrescenta ao espaço vetorial é ruído com forma de documento.
# Continua inteiramente buscável pela perna lexical.
SECOES_FORA = ("QUORUM",)


# ------------------------------------------------------------------ interface

@runtime_checkable
class Embeddador(Protocol):
    """A interface de P-2. Duas implementações: a real e a falsa."""

    nome: str
    dimensao: int

    def documentos(self, textos: Sequence[str]) -> list[list[float]]:
        """Vetores de trechos de acórdão — prefixo `passage: `."""
        ...

    def consulta(self, texto: str) -> list[float]:
        """Vetor de uma consulta de usuário — prefixo `query: `."""
        ...


# ------------------------------------------------------------ funções puras

def normalizar(vetor: Sequence[float]) -> list[float]:
    """Vetor unitário. Com norma zero devolve o próprio vetor, sem dividir.

    Tudo neste módulo sai normalizado, e não é detalhe de implementação: o
    índice HNSW é de cosseno (§4), e sobre vetores unitários cosseno e produto
    interno são a mesma conta. É também o que torna o `halfvec` de P-1 inofensivo
    — meia precisão em torno de 1,0 tem três casas decimais boas, que é mais do
    que ordenar vizinhos exige (§2.6).
    """
    norma = math.sqrt(sum(v * v for v in vetor))
    if not norma:
        return list(vetor)
    return [v / norma for v in vetor]


def cosseno(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosseno entre dois vetores. Não supõe que estejam normalizados."""
    if len(a) != len(b):
        raise ValueError(f"dimensões diferentes: {len(a)} e {len(b)}")
    produto = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if not na or not nb:
        return 0.0
    return produto / (na * nb)


def vizinhos_proximos(matriz: Sequence[Sequence[float]], k: int) -> list[list[int]]:
    """Para cada vetor, os índices dos *k* mais próximos — ele mesmo excluído.

    Força bruta, em Python puro, e é de propósito: a comparação de precisão de
    P-11 roda sobre algumas centenas de vetores, onde exatidão importa e
    velocidade não. Um índice aproximado aqui mediria o índice, não o modelo.
    """
    escores = [[cosseno(v, u) for u in matriz] for v in matriz]
    vizinhos = []
    for i, linha in enumerate(escores):
        ordem = sorted(range(len(linha)), key=lambda j: (-linha[j], j))
        vizinhos.append([j for j in ordem if j != i][:k])
    return vizinhos


@dataclass(frozen=True)
class Concordancia:
    """Quanto duas rodadas de embedding produzem o mesmo resultado.

    Duas medidas, porque uma só engana. O **cosseno** diz se os vetores são
    parecidos; a **sobreposição de vizinhos** diz se a *ordem* que eles produzem
    é a mesma — que é a única coisa que a busca consome. Vetores com cosseno
    0,9999 ainda podem trocar de vizinho quando a vizinhança é densa, e é essa
    troca, não a diferença de coordenada, que apareceria no recall.
    """

    n: int
    vizinhos: int
    cosseno_minimo: float
    cosseno_medio: float
    sobreposicao: float

    def aprovada(self, minimo: float = 0.999, minima_sobreposicao: float = 0.95) -> bool:
        """O critério de §13, escrito uma vez e usado pelo teste e pelo relatório."""
        return (self.cosseno_minimo > minimo
                and self.sobreposicao >= minima_sobreposicao)


def concordancia(
    a: Sequence[Sequence[float]],
    b: Sequence[Sequence[float]],
    vizinhos: int = 10,
) -> Concordancia:
    """Compara duas matrizes de embedding dos **mesmos textos, na mesma ordem**."""
    if len(a) != len(b):
        raise ValueError(f"matrizes de tamanhos diferentes: {len(a)} e {len(b)}")
    if not a:
        return Concordancia(0, vizinhos, 1.0, 1.0, 1.0)
    cossenos = [cosseno(x, y) for x, y in zip(a, b)]
    va, vb = vizinhos_proximos(a, vizinhos), vizinhos_proximos(b, vizinhos)
    sobreposicoes = [metricas.sobreposicao(x, y) for x, y in zip(va, vb)]
    return Concordancia(
        n=len(a),
        vizinhos=vizinhos,
        cosseno_minimo=min(cossenos),
        cosseno_medio=sum(cossenos) / len(cossenos),
        sobreposicao=sum(sobreposicoes) / len(sobreposicoes),
    )


def texto_do_chunk(prefixo_contextual: str, texto: str, com_prefixo: bool = True) -> str:
    """O que de fato vai para o modelo, a partir de um chunk do banco.

    O prefixo contextual de [D-002](../../docs/DECISOES.md) entra por padrão —
    é o que o `tsv` já indexa (com peso B) desde a Fase 1, e manter as duas
    pernas lendo o mesmo material é o que torna a fusão da etapa 7 comparável.
    O botão existe porque D-002 nunca foi medido: ele custa ~120 caracteres de
    um orçamento de 512 tokens que §2.5 mostrou já estourado em 38,3% dos
    chunks, e a etapa 8 é onde isso vira número.
    """
    if not com_prefixo:
        return texto
    return f"{prefixo_contextual}\n{texto}"


def eh_falta_de_memoria(exc: BaseException) -> bool:
    """Se a exceção é "a placa encheu" — e não outra coisa qualquer.

    Por nome e por texto, sem importar `torch`: este módulo é importável numa
    instalação de 54 MB, e o caminho de redução de lote precisa ser testável lá.
    """
    if type(exc).__name__ in ("OutOfMemoryError", "CudaOutOfMemoryError"):
        return True
    return "out of memory" in str(exc).lower()


@dataclass
class Reducao:
    """O que aconteceu com o lote durante uma chamada. Vai para o relatório."""

    lote: int
    tentativas: int = 1

    @property
    def reduziu(self) -> bool:
        return self.tentativas > 1


def com_reducao_de_lote(
    chamada: Callable[[int], object],
    lote: int,
    minimo: int = 1,
    aliviar: Callable[[], None] | None = None,
) -> tuple[object, Reducao]:
    """Executa `chamada(lote)`, cortando o lote pela metade a cada falta de VRAM.

    A placa tem 4 GB e divide com a tela do Windows: o pico medido de 407 MB tem
    folga confortável até alguém abrir um jogo no meio de uma rodada de 1 h 19
    min (§14). Morrer ali custaria a rodada; seguir com lote menor custa alguns
    minutos. Qualquer erro que não seja falta de memória sobe intacto — reduzir
    lote não conserta bug.
    """
    tentativas = 0
    while True:
        tentativas += 1
        try:
            return chamada(lote), Reducao(lote, tentativas)
        except Exception as exc:
            if not eh_falta_de_memoria(exc) or lote <= minimo:
                raise
            lote = max(minimo, lote // 2)
            if aliviar is not None:
                aliviar()


# ------------------------------------------------------------ embeddador falso

class EmbeddadorFalso:
    """Vetor determinístico a partir do texto, sem modelo e sem torch.

    Não se parece com um embedding de verdade e não deve parecer: textos
    parecidos saem em pontos não relacionados do espaço. O que ele garante é o
    que o teste precisa — dimensão certa, mesmo texto sempre no mesmo ponto,
    norma 1 — e os dois prefixos de P-2 aplicados, para que "consulta" e
    "documento" sejam de fato dois métodos com dois resultados.
    """

    def __init__(self, dimensao: int = 384, nome: str = "falso") -> None:
        self.dimensao = dimensao
        self.nome = nome

    def _vetor(self, texto: str) -> list[float]:
        semente = hashlib.blake2b(texto.encode("utf-8"), digest_size=32).digest()
        bruto = bytearray()
        bloco = 0
        while len(bruto) < self.dimensao * 4:
            bruto += hashlib.blake2b(
                semente + bloco.to_bytes(4, "big"), digest_size=64
            ).digest()
            bloco += 1
        valores = [
            struct.unpack_from(">I", bruto, i * 4)[0] / 2**31 - 1.0
            for i in range(self.dimensao)
        ]
        return normalizar(valores)

    def documentos(self, textos: Sequence[str]) -> list[list[float]]:
        return [self._vetor(PREFIXO_DOCUMENTO + t) for t in textos]

    def consulta(self, texto: str) -> list[float]:
        return self._vetor(PREFIXO_CONSULTA + texto)


# -------------------------------------------------------------- dispositivo

@dataclass(frozen=True)
class Dispositivo:
    nome: str            # 'cuda' ou 'cpu'
    motivo: str
    placa: str = ""
    vram_mb: int = 0

    @property
    def eh_gpu(self) -> bool:
        return self.nome == "cuda"


def escolher_dispositivo(preferido: str | None = None) -> Dispositivo:
    """Resolve `auto`/`cuda`/`cpu` contra o que a máquina tem (P-11).

    `cuda` explícito sem placa levanta erro. É a diferença entre "use a GPU se
    houver" e "use a GPU": quem digitou o segundo está prestes a esperar 36 horas
    achando que espera uma, e o silêncio custa mais que a exceção.
    """
    pedido = (preferido or config.DISPOSITIVO or "auto").strip().lower()
    if pedido not in ("auto", "cuda", "cpu"):
        raise ValueError(f"dispositivo desconhecido: {pedido!r} (auto|cuda|cpu)")

    if pedido == "cpu":
        return Dispositivo("cpu", "pedido na configuração")

    try:
        import torch
    except ImportError as exc:
        if pedido == "cuda":
            raise RuntimeError(
                "--dispositivo cuda, mas o torch não está instalado. "
                "Rode `pip install -r requirements-ml.txt`."
            ) from exc
        return Dispositivo("cpu", "torch não instalado")

    if not torch.cuda.is_available():
        if pedido == "cuda":
            raise RuntimeError(
                "--dispositivo cuda, mas torch.cuda.is_available() é falso. "
                "Ou a compilação do torch é a de CPU (ver requirements-ml.txt), "
                "ou o WSL não está enxergando a placa."
            )
        return Dispositivo("cpu", "nenhuma GPU visível para o torch")

    propriedades = torch.cuda.get_device_properties(0)
    return Dispositivo(
        "cuda",
        "detectada" if pedido == "auto" else "pedida na configuração",
        placa=propriedades.name,
        vram_mb=round(propriedades.total_memory / 1024**2),
    )


def _liberar_vram() -> None:
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def pico_de_vram_mb() -> float | None:
    try:
        import torch
        if not torch.cuda.is_available():
            return None
        return torch.cuda.max_memory_allocated() / 1024**2
    except ImportError:
        return None


def zerar_pico_de_vram() -> None:
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
    except ImportError:
        pass


# --------------------------------------------------------------- embeddador E5

class EmbeddadorE5:
    """A implementação real: `sentence-transformers` sobre um modelo da família E5.

    Carga preguiçosa — construir o objeto não baixa 470 MB nem toca a placa, o
    que permite que a linha de comando valide argumentos e reclame de
    `--dispositivo cuda` sem placa antes de qualquer download.
    """

    def __init__(
        self,
        nome: str | None = None,
        dispositivo: str | None = None,
        lote: int = LOTE,
        meia_precisao: bool | None = None,
    ) -> None:
        self.nome = nome or config.MODELO_EMBEDDING
        self.modelo = MODELOS.get(self.nome)
        if self.modelo is None:
            raise ValueError(
                f"modelo desconhecido: {self.nome!r}. "
                f"Conhecidos: {', '.join(sorted(MODELOS))}"
            )
        self.dimensao = self.modelo.dimensao
        self.dispositivo = escolher_dispositivo(dispositivo)
        # fp16 na CPU roda e roda *mais devagar* que fp32 — o PyTorch não tem
        # kernels de meia precisão para a maior parte das operações em x86, e
        # cai numa emulação. Meia precisão é ganho de placa, e só (P-11).
        self.meia_precisao = (
            self.dispositivo.eh_gpu if meia_precisao is None
            else (meia_precisao and self.dispositivo.eh_gpu)
        )
        self.lote = lote
        self.segundos_de_carga = 0.0
        self.reducoes = 0
        self._st = None

    @property
    def precisao(self) -> str:
        return "fp16" if self.meia_precisao else "fp32"

    @property
    def dtype_dos_pesos(self) -> str:
        """O tipo real dos pesos carregados — `torch.float16` ou `torch.float32`.

        Existe para fechar um buraco que o teste de regressão de §13 tem
        sozinho: se um dia `.half()` deixar de pegar — outra versão do
        `sentence-transformers`, um `encode` que recasteia por dentro —, o teste
        compararia `fp32` com `fp32`, passaria com folga e não estaria medindo
        nada. Comparar dois números iguais é o modo de falha de um teste de
        igualdade, e ele não avisa.
        """
        st = self.carregar()
        for parametro in st.parameters():
            return str(parametro.dtype)
        return "?"

    @property
    def rotulo(self) -> str:
        """O que vai para `chunk_embeddings.modelo`.

        É o nome do modelo, e nada mais: nem dispositivo, nem precisão. §2.8
        mediu que os vetores são os mesmos, e carimbar o hardware no rótulo
        obrigaria a re-embeddar o corpus toda vez que uma rodada fosse retomada
        na CPU — ou impediria a máquina de destino de aproveitar o que já existe.
        """
        return self.nome

    def carregar(self):
        """Carrega os pesos. Idempotente; devolve o modelo do sentence-transformers."""
        if self._st is not None:
            return self._st
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers não está instalado. "
                "Rode `pip install -r requirements-ml.txt` "
                "(veja o comentário do --index-url lá dentro)."
            ) from exc
        inicio = time.perf_counter()
        st = SentenceTransformer(self.nome, device=self.dispositivo.nome)
        if self.meia_precisao:
            st = st.half()
        self.segundos_de_carga = time.perf_counter() - inicio

        # O rótulo diz 384; o modelo carregado tem de concordar. Divergir aqui
        # seria escrever vetor de um tamanho numa coluna declarada de outro, e o
        # erro apareceria no COPY da etapa 6, longe da causa.
        #
        # (`get_sentence_embedding_dimension` virou `get_embedding_dimension` na
        # versão 5 do sentence-transformers; o nome antigo ainda responde, com
        # aviso. Aceitar os dois é o que permite ao requirements-ml.txt manter
        # `>=3.0` sem quebrar numa instalação mais velha.)
        medir = getattr(st, "get_embedding_dimension", None) or \
            st.get_sentence_embedding_dimension
        real = medir()
        if real != self.dimensao:
            raise RuntimeError(
                f"{self.nome} devolve {real} dimensões, e MODELOS declara "
                f"{self.dimensao} — a tabela {self.modelo.tabela} está errada."
            )
        self._st = st
        return st

    def codificar(self, textos: Sequence[str], prefixo: str) -> list[list[float]]:
        """O núcleo: aplica o prefixo de tarefa, codifica e devolve normalizado.

        `documentos` e `consulta` são fachadas disto. É aqui que o lote encolhe
        sozinho se a VRAM acabar, e o encolhimento é **permanente na instância**:
        se 32 não coube uma vez, provavelmente não vai caber na próxima, e voltar
        a tentar 32 a cada lote transformaria uma rodada de 1 h 19 min numa
        sucessão de exceções capturadas.
        """
        if not textos:
            return []
        st = self.carregar()
        entradas = [prefixo + t for t in textos]

        def chamada(lote: int):
            return st.encode(
                entradas,
                batch_size=lote,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )

        vetores, reducao = com_reducao_de_lote(
            chamada, self.lote, aliviar=_liberar_vram
        )
        if reducao.reduziu:
            self.reducoes += 1
            self.lote = reducao.lote
        return [[float(x) for x in linha] for linha in vetores]

    def documentos(self, textos: Sequence[str]) -> list[list[float]]:
        return self.codificar(textos, PREFIXO_DOCUMENTO)

    def consulta(self, texto: str) -> list[float]:
        return self.codificar([texto], PREFIXO_CONSULTA)[0]

    def tokens(self, textos: Sequence[str]) -> list[int]:
        """Quantos tokens cada texto ocupa, pelo tokenizador do próprio modelo.

        É a medida de §2.5 feita no lugar certo: o alvo de chunk de D-019 foi
        escolhido em caracteres e o modelo cobra em tokens, e a diferença entre
        as duas moedas é o que trunca **40,3% dos chunks** do recorte em
        silêncio — que custa 4,4% dos tokens, medido na etapa 5.

        Nenhuma truncagem acontece aqui: o tokenizador é chamado sem `truncation`
        de propósito, porque o que se quer saber é o tamanho real, e não o
        tamanho depois do corte. O aviso do `transformers` sobre sequência maior
        que o máximo é esperado, e é literalmente o fenômeno sendo medido.
        """
        st = self.carregar()
        tokenizador = st.tokenizer
        return [
            len(tokenizador(t, add_special_tokens=True)["input_ids"])
            for t in textos
        ]


def criar(
    nome: str | None = None,
    dispositivo: str | None = None,
    lote: int = LOTE,
    meia_precisao: bool | None = None,
) -> Embeddador:
    """A fábrica que o resto do projeto chama. `nome='falso'` devolve o falso."""
    if (nome or "").lower() in ("falso", "fake"):
        return EmbeddadorFalso()
    return EmbeddadorE5(nome, dispositivo, lote, meia_precisao)


# -------------------------------------------------------------------- aferição

@dataclass(frozen=True)
class Taxa:
    """Velocidade de codificação, medida — nunca estimada de outra máquina."""

    dispositivo: str
    precisao: str
    lote: int
    n: int
    segundos: float
    pico_vram_mb: float | None = None
    dtype: str = ""

    @property
    def por_segundo(self) -> float:
        return self.n / self.segundos if self.segundos else 0.0

    def horas(self, chunks: int) -> float:
        return chunks / self.por_segundo / 3600 if self.por_segundo else float("inf")


@dataclass(frozen=True)
class Tokens:
    """O orçamento de tokens do modelo contra o tamanho real dos chunks.

    Duas medidas de truncagem, e a segunda é a que faltava. `truncados` é a
    fração de *chunks* que passa do limite — 38,3% em §2.5, e o número que pôs o
    alvo de [D-019](../../docs/DECISOES.md) de volta em discussão. `perdidos` é a
    fração de *tokens* que fica além do corte, somada sobre a amostra: é ela que
    diz de quanto é a assimetria entre as duas pernas, porque um chunk que
    estoura por dez tokens e um que estoura por quinhentos contam igual na
    primeira e não na segunda.
    """

    n: int
    limite: int
    caracteres_por_token: float
    mediana: int
    truncados: float
    perdidos: float = 0.0
    maximo: int = 0


@dataclass(frozen=True)
class Latencia:
    n: int
    mediana_ms: float
    p90_ms: float


def medir_taxa(embeddador: EmbeddadorE5, textos: Sequence[str]) -> Taxa:
    """Chunks por segundo, com o modelo já carregado e a placa já aquecida.

    Descarta uma primeira passada de propósito, pelo mesmo motivo que a etapa 4
    descarta 50 consultas: a primeira chamada paga alocação de VRAM, compilação
    de kernels e cache frio, e mede isso em vez de medir o modelo.
    """
    embeddador.carregar()
    embeddador.documentos(textos[: min(len(textos), embeddador.lote)])
    zerar_pico_de_vram()
    inicio = time.perf_counter()
    embeddador.documentos(textos)
    segundos = time.perf_counter() - inicio
    return Taxa(
        dispositivo=embeddador.dispositivo.nome,
        precisao=embeddador.precisao,
        lote=embeddador.lote,
        n=len(textos),
        segundos=segundos,
        # Só faz sentido na placa: numa rodada de CPU o contador de VRAM
        # devolveria o pico que sobrou de uma medição anterior, e uma coluna
        # com "8 MB" ao lado de "cpu" seria mentira com cara de dado.
        pico_vram_mb=pico_de_vram_mb() if embeddador.dispositivo.eh_gpu else None,
        dtype=embeddador.dtype_dos_pesos,
    )


def medir_tokens(embeddador: EmbeddadorE5, textos: Sequence[str]) -> Tokens:
    contagens = embeddador.tokens(textos)
    caracteres = sum(len(t) for t in textos)
    limite = embeddador.modelo.limite_tokens
    ordenadas = sorted(contagens)
    total = sum(contagens)
    return Tokens(
        n=len(textos),
        limite=limite,
        caracteres_por_token=caracteres / total if total else 0.0,
        mediana=ordenadas[len(ordenadas) // 2] if ordenadas else 0,
        truncados=sum(1 for c in contagens if c > limite) / len(contagens)
        if contagens else 0.0,
        perdidos=sum(max(0, c - limite) for c in contagens) / total if total else 0.0,
        maximo=ordenadas[-1] if ordenadas else 0,
    )


def medir_latencia(
    embeddador: EmbeddadorE5, consultas: Sequence[str], repeticoes: int = 30
) -> Latencia:
    """Latência de embeddar **uma** consulta — o único caminho quente do modelo.

    §2.7 mediu 20,1 ms na CPU e §2.8, 8,9 ms na placa. Os dois cabem no orçamento
    da busca, que é gasto no Postgres; medir de novo aqui é para que a API da
    etapa 10 possa escolher o dispositivo sabendo o preço.
    """
    embeddador.carregar()
    embeddador.consulta(consultas[0])
    tempos = []
    for i in range(repeticoes):
        inicio = time.perf_counter()
        embeddador.consulta(consultas[i % len(consultas)])
        tempos.append((time.perf_counter() - inicio) * 1000)
    return Latencia(
        n=len(tempos),
        mediana_ms=metricas.percentil(tempos, 0.5),
        p90_ms=metricas.percentil(tempos, 0.9),
    )


def comparar_precisoes(
    nome: str | None = None,
    textos: Sequence[str] = (),
    vizinhos: int = 10,
    lote: int = LOTE,
) -> Concordancia:
    """`fp16` contra `fp32`, os mesmos textos, na mesma placa (P-11).

    É a conferência que transforma "meia precisão deve dar na mesma" em número,
    e ela vira teste de regressão em §13. Os dois modelos são carregados **em
    sequência**, não juntos: são 4 GB de VRAM divididos com a tela do Windows, e
    a versão `fp32` do modelo de 768 dimensões sozinha já pede 1,7 GB.
    """
    fp16 = EmbeddadorE5(nome, dispositivo="cuda", lote=lote, meia_precisao=True)
    a = fp16.documentos(textos)
    del fp16
    _liberar_vram()

    fp32 = EmbeddadorE5(nome, dispositivo="cuda", lote=lote, meia_precisao=False)
    b = fp32.documentos(textos)
    del fp32
    _liberar_vram()

    return concordancia(a, b, vizinhos)


def ha_gpu() -> bool:
    """Se dá para rodar o que depende de placa. Usado pelo `skipif` de §13."""
    try:
        return escolher_dispositivo("auto").eh_gpu
    except Exception:
        return False


# ------------------------------------------------------------------- amostra

@dataclass(frozen=True)
class Chunk:
    id: object
    secao: str
    prefixo_contextual: str
    texto: str

    def para_embeddar(self, com_prefixo: bool = True) -> str:
        return texto_do_chunk(self.prefixo_contextual, self.texto, com_prefixo)


def amostra_de_chunks(
    conn, versao: str, quantos: int = 256, secoes_fora: Sequence[str] = SECOES_FORA
) -> list[Chunk]:
    """Chunks reais do corpus, os mesmos em toda execução.

    `md5(id::text)` pelo mesmo motivo da amostra da etapa 3: sorteio estável,
    independente da ordem física da tabela — que nesta base é ordem de carga, ou
    seja, por ano (D-030). Uma amostra que mudasse entre execuções tornaria duas
    aferições incomparáveis, que é justamente o que esta função existe para
    permitir.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, secao, prefixo_contextual, texto
              FROM acordao_chunks
             WHERE versao_pipeline = %(versao)s
               AND NOT (secao = ANY(%(fora)s))
             ORDER BY md5(id::text)
             LIMIT %(quantos)s
            """,
            {"versao": versao, "fora": list(secoes_fora), "quantos": quantos},
        )
        return [Chunk(*linha) for linha in cur.fetchall()]


def chunks_a_embeddar(conn, versao: str, secoes_fora: Sequence[str] = SECOES_FORA) -> int:
    """Quantos chunks o recorte de P-3 tem — o denominador de toda projeção."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM acordao_chunks"
            " WHERE versao_pipeline = %s AND NOT (secao = ANY(%s))",
            (versao, list(secoes_fora)),
        )
        return cur.fetchone()[0]


# ------------------------------------------------ a aferição (etapa 5 de §15)

@dataclass
class Afericao:
    """O que a etapa 5 tem a mostrar: o serviço existe e foi medido *nesta*
    máquina. Nenhum número deste relatório vem de §2.8 — a sondagem que escreveu
    o plano rodou num ambiente descartável, e o ponto da etapa é que ela se
    reproduz no ambiente do projeto."""

    modelo: Modelo
    dispositivo: Dispositivo
    n: int
    caracteres_medios: float
    total_chunks: int
    lote: int
    segundos_de_carga: float = 0.0
    taxas: list[Taxa] = field(default_factory=list)
    tokens: Tokens | None = None
    latencias: list[tuple[str, Latencia]] = field(default_factory=list)
    concordancia: Concordancia | None = None
    determinismo: float | None = None
    cosseno_entre_prefixos: float | None = None
    reducoes: int = 0
    dtype_fp16: str = ""
    dtype_fp32: str = ""

    @property
    def taxa_principal(self) -> Taxa | None:
        return self.taxas[0] if self.taxas else None


def aferir(
    chunks: Sequence[Chunk],
    consultas: Sequence[str],
    nome: str | None = None,
    dispositivo: str | None = None,
    lote: int = LOTE,
    com_cpu: bool = True,
    total_chunks: int = 0,
    vizinhos: int = 10,
    com_prefixo: bool = True,
) -> Afericao:
    """Mede o serviço de ponta a ponta sobre chunks reais do corpus.

    A ordem das medidas não é arbitrária: o dispositivo principal vem primeiro,
    porque é o que decide se a etapa 6 leva uma hora ou um dia e é o único número
    que ninguém quer esperar a CPU para ver.
    """
    textos = [c.para_embeddar(com_prefixo) for c in chunks]
    consultas = list(consultas) or ["responsabilidade solidária por sobrepreço"]

    principal = EmbeddadorE5(nome, dispositivo=dispositivo, lote=lote)
    principal.carregar()
    afericao = Afericao(
        modelo=principal.modelo,
        dispositivo=principal.dispositivo,
        n=len(textos),
        caracteres_medios=sum(len(t) for t in textos) / len(textos) if textos else 0.0,
        total_chunks=total_chunks,
        lote=lote,
        segundos_de_carga=principal.segundos_de_carga,
    )
    afericao.taxas.append(medir_taxa(principal, textos))
    afericao.tokens = medir_tokens(principal, textos)
    afericao.latencias.append(
        (principal.dispositivo.nome, medir_latencia(principal, consultas))
    )

    # Duas passadas do mesmo texto no mesmo dispositivo têm de dar o mesmo
    # vetor. Não é obviedade: é o que autoriza a etapa 6 a retomar uma rodada
    # interrompida sem que a metade nova fique num espaço ligeiramente diferente
    # da metade velha.
    amostra = textos[: min(len(textos), 32)]
    a, b = principal.documentos(amostra), principal.documentos(amostra)
    afericao.determinismo = min(cosseno(x, y) for x, y in zip(a, b))

    # E o prefixo de tarefa de P-2 tem de mudar alguma coisa. Se `query:` e
    # `passage:` levassem o mesmo texto ao mesmo ponto, a decisão inteira seria
    # decorativa — e o número diz de quanto é a diferença que se perde ao trocar
    # os dois.
    como_consulta = principal.codificar(amostra, PREFIXO_CONSULTA)
    afericao.cosseno_entre_prefixos = sum(
        cosseno(x, y) for x, y in zip(a, como_consulta)
    ) / len(amostra)
    afericao.reducoes = principal.reducoes
    afericao.lote = principal.lote

    if principal.dispositivo.eh_gpu:
        # fp32 na mesma placa: o denominador do ganho de meia precisão, e a
        # matriz que a concordância de §13 compara. Os dois modelos são
        # carregados em sequência, nunca juntos — são 4 GB de VRAM divididos com
        # a tela do Windows, e a versão fp32 do modelo de 768 já pede 1,7 GB.
        #
        # A concordância roda sobre no máximo `TETO_DA_CONCORDANCIA` textos, e
        # não sobre a amostra inteira: os vizinhos são exatos e por força bruta,
        # o que é O(n²), e passar de algumas centenas mediria a paciência de
        # quem esperou. A velocidade e a tokenização continuam usando a amostra
        # toda — só a comparação de precisão é recortada.
        comparados = textos[:TETO_DA_CONCORDANCIA]
        vetores_fp16 = principal.documentos(comparados)
        afericao.dtype_fp16 = principal.dtype_dos_pesos
        del principal
        _liberar_vram()
        fp32 = EmbeddadorE5(nome, dispositivo="cuda", lote=lote, meia_precisao=False)
        afericao.taxas.append(medir_taxa(fp32, textos))
        vetores_fp32 = fp32.documentos(comparados)
        afericao.dtype_fp32 = fp32.dtype_dos_pesos
        del fp32
        _liberar_vram()
        afericao.concordancia = concordancia(vetores_fp16, vetores_fp32, vizinhos)

    if com_cpu:
        cpu = EmbeddadorE5(nome, dispositivo="cpu", lote=lote)
        afericao.taxas.append(medir_taxa(cpu, textos))
        afericao.latencias.append(("cpu", medir_latencia(cpu, consultas)))

    return afericao


def _linha_de_taxa(taxa: Taxa, total_chunks: int, referencia: Taxa | None) -> str:
    corpus = (f"{taxa.horas(total_chunks):>6.2f} h" if total_chunks else "     —  ")
    ganho = ""
    if referencia is not None and referencia.por_segundo:
        ganho = f"{taxa.por_segundo / referencia.por_segundo:>6.1f}×"
    vram = (f"{taxa.pico_vram_mb:>7.0f} MB" if taxa.pico_vram_mb is not None
            else "         —")
    return (f"  {taxa.dispositivo + ' ' + taxa.precisao:<12} "
            f"{taxa.por_segundo:>8.1f} /s  {corpus}  {vram}  {ganho}")


def relatorio(afericao: Afericao, versao: str = "") -> str:
    a = afericao
    linhas = [
        "=" * 72,
        f"AFERIÇÃO DO SERVIÇO DE EMBEDDING — {time.strftime('%Y-%m-%d %H:%M')}",
        "=" * 72,
        "",
        f"  modelo ............ {a.modelo.nome}",
        f"  dimensão .......... {a.modelo.dimensao}  →  {a.modelo.tabela}",
        f"  dispositivo ....... {a.dispositivo.nome} ({a.dispositivo.motivo})",
    ]
    if a.dispositivo.placa:
        linhas.append(f"  placa ............. {a.dispositivo.placa}, "
                      f"{a.dispositivo.vram_mb:,} MB")
    linhas += [
        f"  carga dos pesos ... {a.segundos_de_carga:,.1f}s",
        f"  amostra ........... {a.n} chunks reais"
        + (f" da versão {versao}" if versao else "")
        + f", média de {a.caracteres_medios:,.0f} caracteres",
    ]
    if a.total_chunks:
        linhas.append(f"  recorte de P-3 .... {a.total_chunks:,} chunks "
                      f"(corpus menos {', '.join(SECOES_FORA)})")
    linhas += [
        "",
        "VELOCIDADE — medida aqui, não herdada de §2.8",
        "",
        f"  {'dispositivo':<12} {'taxa':>8}      {'corpus':>8}  {'pico VRAM':>10}"
        f"  {'ganho':>6}",
    ]
    referencia = next((t for t in a.taxas if t.dispositivo == "cpu"), None)
    for taxa in a.taxas:
        linhas.append(_linha_de_taxa(taxa, a.total_chunks, referencia))
    if a.reducoes:
        linhas += ["",
                   f"  !! a VRAM faltou {a.reducoes}× e o lote caiu de {LOTE} para "
                   f"{a.lote}. A rodada seguiu; a velocidade acima é a do lote menor."]

    if a.tokens:
        t = a.tokens
        linhas += [
            "",
            f"TOKENIZAÇÃO — o limite de {t.limite} tokens do modelo, contra o alvo",
            "de chunk de D-019, que foi escolhido em caracteres",
            "",
            f"  caracteres por token .. {t.caracteres_por_token:,.2f}",
            f"  mediana de tokens ..... {t.mediana:,}   (máximo: {t.maximo:,})",
            f"  CHUNKS truncados ...... {t.truncados:.1%}",
            f"  TOKENS perdidos ....... {t.perdidos:.1%}  ← invisíveis para a perna",
            "                                  vetorial, visíveis para a lexical",
            "",
            "  As duas linhas medem coisas diferentes, e a segunda é a que dá tamanho",
            "  à assimetria: um chunk que estoura por dez tokens e um que estoura por",
            "  quinhentos contam igual na primeira, e não na segunda.",
        ]

    if a.latencias:
        linhas += ["", "LATÊNCIA DE UMA CONSULTA — o único caminho quente do modelo", ""]
        for onde, lat in a.latencias:
            linhas.append(f"  {onde:<12} mediana {lat.mediana_ms:>6.1f} ms   "
                          f"p90 {lat.p90_ms:>6.1f} ms   ({lat.n} execuções)")

    if a.concordancia:
        c = a.concordancia
        veredito = "APROVADO" if c.aprovada() else "REPROVADO"
        linhas += [
            "",
            f"fp16 CONTRA fp32 — a conferência de P-11, sobre {c.n} textos iguais",
            "",
            f"  pesos comparados ...... {a.dtype_fp16} contra {a.dtype_fp32}",
            f"  cosseno mínimo ........ {c.cosseno_minimo:.8f}  (critério: > 0,999)",
            f"  cosseno médio ......... {c.cosseno_medio:.8f}",
            f"  top-{c.vizinhos} coincidente ..... {c.sobreposicao:.1%}"
            "  (critério: ≥ 95%)",
            f"  veredito .............. {veredito}",
            "",
            "  É a medida que impede a meia precisão de degradar sem ninguém ver.",
            "  O cosseno diz que os vetores são parecidos; a sobreposição diz que a",
            "  ordem que eles produzem é a mesma — que é a única coisa que a busca",
            "  consome. Vira teste de regressão em §13.",
            "",
            "  A linha dos pesos existe porque um teste de igualdade não avisa quando",
            "  passa a comparar duas coisas idênticas: se `.half()` deixasse de pegar,",
            "  isto aqui seria fp32 contra fp32, aprovado, e sem sentido.",
        ]

    if a.determinismo is not None:
        distancia = 1 - (a.cosseno_entre_prefixos or 0)
        linhas += [
            "",
            "DUAS INVARIANTES QUE A ETAPA 6 VAI PRECISAR",
            "",
            f"  duas passadas do mesmo texto .. cosseno {a.determinismo:.8f}",
            "     (retomar uma rodada interrompida na CPU, ou na semana que vem,",
            "      não muda o espaço vetorial — é o que autoriza a anti-junção)",
            f"  'query:' contra 'passage:' .... cosseno "
            f"{a.cosseno_entre_prefixos:.4f}  (distância {distancia:.4f})",
            "     (o prefixo de tarefa move o vetor pouco — e move MUITO mais que a",
            "      meia precisão, que é o ponto: trocar os dois prefixos de P-2 é um",
            "      erro real, e ele não levanta exceção nenhuma)",
        ]

    linhas += [
        "",
        "-" * 72,
        "O que esta aferição NÃO diz: se o modelo recupera bem jurisprudência do",
        "TCU. Velocidade e precisão numérica são propriedades do serviço; a",
        "qualidade da recuperação é a etapa 6, medida contra os 39,7% da etapa 4.",
        "",
    ]
    return "\n".join(l for l in linhas if l is not None)

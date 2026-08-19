"""Divisão de uma seção em chunks, com offsets exatos.

O chunk é sempre definido como uma **fatia** da seção, `texto[inicio:fim]`, nunca
como remontagem dos pedaços. É isso que faz a invariante de JUR07 valer por
construção em vez de por esperança: `chunk.texto == secao.texto[ini:fim]`.

A fronteira preferida é o parágrafo, porque a medição diz que ela cabe: em
RELATORIO/VOTO a mediana de parágrafo é 115 caracteres e apenas 0,07% passam de
1.800. Quando não cabe — tabelas achatadas pela limpeza de HTML, com parágrafos de
até 80 mil caracteres — desce por níveis: quebra de linha, fim de sentença e,
por último, corte duro em fronteira de espaço.

Ver docs/plano-fase-1.md §5.
"""

from __future__ import annotations

import re

# Versão do algoritmo. Muda quando o comportamento muda — inclusive `MINIMO` e
# `MAXIMO`, que não entram na string de versão. `alvo` e `sobrepor` entram, para
# que comparar dois alvos seja só rodar `chunkar` duas vezes (P-1).
ALGORITMO = "c2"

ALVO = 1800
MINIMO = 250
MAXIMO = 2600
SOBREPOR = 1


def versao(
    alvo: int = ALVO, sobrepor: int = SOBREPOR, maximo: int = MAXIMO
) -> str:
    """O rótulo da versão de chunking, que é a chave de `versao_pipeline`.

    `maximo` entra **só quando difere do padrão**, e isso é deliberado. O teto é
    o que decide a truncagem do modelo — um chunk de 2.600 caracteres passa dos
    512 tokens do E5 por construção, e é ele, não o alvo, que a etapa 8 mexe
    para medir [D-019](../../docs/DECISOES.md). Mas o rótulo `c2-a1800-s1` está
    carimbado em 1,2 milhão de linhas, em `lexema_df` e em todos os relatórios
    da fase; reescrevê-lo para ganhar um `-m2600` que nunca variou tornaria
    incomparável tudo que já foi medido. Então o padrão fica mudo e a exceção
    fala: `c2-a1200-m1800-s1`.
    """
    teto = f"-m{maximo}" if maximo != MAXIMO else ""
    return f"{ALGORITMO}-a{alvo}{teto}-s{sobrepor}"


_PARAGRAFO = re.compile(r"\n{2,}")
_LINHA = re.compile(r"\n")
_SENTENCA = re.compile(r"(?<=[.!?;])\s+(?=\S)")

# Abreviaturas jurídicas comuns: o ponto não termina a frase.
_ABREVIATURA = re.compile(
    r"(?:^|[\s(])(?:art|arts|inc|incs|al|n|no|nos|num|fl|fls|sr|sra|srs|min|dr|dra"
    r"|proc|ac|cf|p|pp|ss|obs|ed|vol|cap|par|item|itens|sec|seg|segs|jr|prof|adv"
    r"|cia|ltda|esp|op|cit|jan|fev|mar|abr|jun|jul|ago|set|out|nov|dez)\.$",
    re.IGNORECASE,
)
# Inicial isolada em nome próprio: "J. Silva".
_INICIAL = re.compile(r"(?:^|[\s(])[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]\.$")


def _fatias(texto: str, ini: int, fim: int, separadores) -> list[tuple[int, int]]:
    """Parte [ini, fim) nos separadores dados, aparando e descartando vazios."""
    pedacos: list[tuple[int, int]] = []
    pos = ini
    for sep_ini, sep_fim in separadores:
        pedacos.append((pos, sep_ini))
        pos = sep_fim
    pedacos.append((pos, fim))

    saida: list[tuple[int, int]] = []
    for i, f in pedacos:
        while i < f and texto[i].isspace():
            i += 1
        while f > i and texto[f - 1].isspace():
            f -= 1
        if f > i:
            saida.append((i, f))
    return saida


def _por_padrao(texto: str, ini: int, fim: int, padrao) -> list[tuple[int, int]]:
    seps = [(m.start(), m.end()) for m in padrao.finditer(texto, ini, fim)]
    return _fatias(texto, ini, fim, seps)


def _por_sentenca(texto: str, ini: int, fim: int) -> list[tuple[int, int]]:
    seps = []
    for m in _SENTENCA.finditer(texto, ini, fim):
        anterior = texto[max(ini, m.start() - 12):m.start()]
        if _ABREVIATURA.search(anterior) or _INICIAL.search(anterior):
            continue
        seps.append((m.start(), m.end()))
    return _fatias(texto, ini, fim, seps)


def _corte_duro(texto: str, ini: int, fim: int, maximo: int) -> list[tuple[int, int]]:
    """Último recurso: corta no espaço mais próximo do limite, ou no limite."""
    saida: list[tuple[int, int]] = []
    while fim - ini > maximo:
        limite = ini + maximo
        corte = texto.rfind(" ", ini + maximo // 2, limite)
        if corte <= ini:
            corte = limite
        saida.append((ini, corte))
        ini = corte
        while ini < fim and texto[ini].isspace():
            ini += 1
    if fim > ini:
        saida.append((ini, fim))
    return saida


def _subdividir(texto: str, ini: int, fim: int, maximo: int) -> list[tuple[int, int]]:
    if fim - ini <= maximo:
        return [(ini, fim)]
    for quebrar in (
        lambda: _por_padrao(texto, ini, fim, _LINHA),
        lambda: _por_sentenca(texto, ini, fim),
    ):
        partes = quebrar()
        if len(partes) > 1:
            saida: list[tuple[int, int]] = []
            for i, f in partes:
                saida.extend(_subdividir(texto, i, f, maximo))
            return saida
    return _corte_duro(texto, ini, fim, maximo)


def blocos(texto: str, maximo: int = MAXIMO) -> list[tuple[int, int]]:
    """Unidades atômicas do empacotamento: parágrafos, subdivididos se preciso.

    Nenhum bloco excede `maximo`, e todos são disjuntos e crescentes.
    """
    saida: list[tuple[int, int]] = []
    for i, f in _por_padrao(texto, 0, len(texto), _PARAGRAFO):
        saida.extend(_subdividir(texto, i, f, maximo))
    return saida


def chunkar(
    texto: str,
    alvo: int = ALVO,
    minimo: int = MINIMO,
    maximo: int = MAXIMO,
    sobrepor: int = SOBREPOR,
) -> list[tuple[int, int]]:
    """Devolve os offsets `(char_inicio, char_fim)` dos chunks da seção.

    Garantias, todas verificadas por teste e por `./teiu verificar`:

    - todo bloco de conteúdo está inteiramente dentro de pelo menos um chunk;
    - nenhum chunk excede `maximo`;
    - os chunks são crescentes, e o que fica entre um e o seguinte é só
      separador em branco — nenhum caractere de conteúdo escapa;
    - nenhum chunk tem tamanho zero, nem começa ou termina em espaço.
    """
    # O primeiro bloco de um chunk entra sem passar pelo teste do alvo, então o
    # teto real de um chunk é `maximo`. Pedir alvo maior que o teto seria pedir
    # coisas incompatíveis: o alvo ganha.
    maximo = max(maximo, alvo)

    unidades = blocos(texto, maximo)
    if not unidades:
        return []

    chunks: list[tuple[int, int]] = []
    i = 0
    while i < len(unidades):
        ini = unidades[i][0]
        fim = unidades[i][1]
        j = i + 1
        while j < len(unidades) and unidades[j][1] - ini <= alvo:
            fim = unidades[j][1]
            j += 1

        # Um parágrafo curto seguido de um longo — o título antes do argumento —
        # fecharia um chunk de dezenas de caracteres, inútil para recuperar e
        # caro para embeddar. Nesse caso o alvo cede e o bloco seguinte entra,
        # até o teto. Medido sobre 4.000 seções multi-chunk reais: 0,16% de
        # chunks abaixo do mínimo sem isto, 0,01% com. Seção curta que cabe
        # inteira num chunk continua curta, e deve mesmo — não é o mesmo caso.
        while (fim - ini < minimo and j < len(unidades)
               and unidades[j][1] - ini <= maximo):
            fim = unidades[j][1]
            j += 1

        chunks.append((ini, fim))
        if j >= len(unidades):
            break
        # `max` garante avanço mesmo quando um bloco sozinho já estoura o alvo.
        i = max(i + 1, j - sobrepor)

    # Rabo curto demais para valer um chunk próprio: funde no anterior.
    if len(chunks) > 1:
        penultimo, ultimo = chunks[-2], chunks[-1]
        if ultimo[1] - ultimo[0] < minimo and ultimo[1] - penultimo[0] <= maximo:
            chunks[-2:] = [(penultimo[0], ultimo[1])]

    return chunks

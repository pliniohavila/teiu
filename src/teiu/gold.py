"""Localização do gold de trecho — etapa 2 da Fase 2, implementa P-8.

O gabarito de [D-011] casa uma consulta (`ENUNCIADO`) com um acórdão. Isso mede
se a busca acha o *documento* certo; não mede se o chunking é bom. Para medir a
segunda coisa é preciso saber **onde**, dentro do acórdão, está o trecho que o
TCU selecionou — e é isso que este módulo produz.

O `EXCERTO` não serve como âncora direta: §2.2 mediu que ele é montagem
editorial, com rótulos ("Voto:"), elisões e trechos costurados de pontos
distintos do documento — nenhum dos 300 excertos sondados era fatia contígua do
inteiro teor. O que casa é *pedaço*. Daí as sondas: quatro janelas literais de
80 caracteres, tiradas a 20%, 40%, 60% e 80% do excerto limpo, procuradas
caractere a caractere no texto das seções. Onde uma sonda cai, há trecho de
ouro.

**O gold é gravado em offsets de seção, não em ids de chunk**, e essa é a
propriedade que o faz valer para o que ele existe: rechunkar o corpus com outro
alvo não invalida uma linha de `avaliacao_gold`. Se o gold apontasse chunks, ele
mudaria junto com a coisa que deveria julgar, e [D-019](../docs/DECISOES.md) —
o alvo de 1.800 caracteres — nunca poderia ser respondido por medição.

A localização é função pura sobre texto (`localizar`), testável sem banco. A
varredura completa das 2.423 teses do recorte leva ~3 s, então não há estado
incremental a manter: o comando recalcula tudo e reescreve a tabela.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Sequence

from . import config

# Quatro sondas de 80 caracteres, nas posições de §2.2. O tamanho é o parâmetro
# que decide a taxa de localização: sonda curta demais casa em qualquer lugar
# (ambiguidade), longa demais não sobrevive a uma elisão editorial no meio.
TAMANHO_SONDA = 80
POSICOES = (0.2, 0.4, 0.6, 0.8)

# Guarda contra texto patológico: a busca é por ocorrências *sobrepostas*, e uma
# sonda tirada de um trecho repetitivo — uma linha de pontilhado, uma tabela de
# "R$ 0,00" — casa em cada deslocamento possível. No recorte, o teto dispara em
# 6 faixas de 9.835, todas assim; as ocorrências que ele corta são vizinhas das
# que ficaram e caem na mesma faixa depois da fusão. O relatório conta quantas
# vezes ele disparou: teto que corta em silêncio é o modo de falha desta fase.
LIMITE_OCORRENCIAS = 20

# Quantas não-localizadas o relatório diagnostica uma a uma. Se forem muitas, o
# problema não é caso a caso e o diagnóstico individual não ajudaria.
LIMITE_DIAGNOSTICO = 20


@dataclass(frozen=True)
class Faixa:
    """Um trecho de ouro: onde, em que seção, e por quantas sondas distintas.

    `sondas` conta sondas, não ocorrências: uma janela que casa vinte vezes
    seguidas num pontilhado é uma sonda só. Duas sondas na mesma faixa é gold
    mais forte — duas janelas independentes do excerto caíram no mesmo ponto.
    """

    chave_secao: Any
    char_inicio: int
    char_fim: int
    sondas: int


@dataclass
class Localizacao:
    """O resultado de uma tese — as faixas e o que se gastou para achá-las."""

    faixas: list[Faixa] = field(default_factory=list)
    extraidas: int = 0
    casadas: int = 0
    ambiguas: int = 0      # sondas que casaram em mais de um ponto do acórdão
    no_teto: int = 0       # sondas cujas ocorrências bateram em LIMITE_OCORRENCIAS


# --------------------------------------------------------------- funções puras

def sondas(
    excerto: str,
    tamanho: int = TAMANHO_SONDA,
    posicoes: Sequence[float] = POSICOES,
) -> list[str]:
    """As janelas literais a procurar no inteiro teor.

    Excerto curto demais para uma janela vira uma sonda só, o texto inteiro:
    é o caso degenerado, e devolver lista vazia perderia a tese sem dizer.
    Janelas idênticas — que acontecem quando o excerto é pouco maior que o
    tamanho da sonda — são deduplicadas, senão a mesma sonda contaria quatro
    vezes nas estatísticas.
    """
    if not excerto:
        return []
    if len(excerto) <= tamanho:
        return [excerto]
    saida: list[str] = []
    for posicao in posicoes:
        # O `min` prende a janela dentro do texto: a 80% de um excerto de 100
        # caracteres, uma janela de 80 começaria em 80 e sairia pela direita.
        inicio = min(int(len(excerto) * posicao), len(excerto) - tamanho)
        janela = excerto[inicio:inicio + tamanho]
        if janela not in saida:
            saida.append(janela)
    return saida


def ocorrencias(agulha: str, palheiro: str, limite: int = LIMITE_OCORRENCIAS) -> list[int]:
    """Todas as posições onde a sonda aparece, até o teto."""
    achados: list[int] = []
    if not agulha:
        return achados
    posicao = palheiro.find(agulha)
    while posicao != -1 and len(achados) < limite:
        achados.append(posicao)
        posicao = palheiro.find(agulha, posicao + 1)
    return achados


def localizar(
    excerto: str,
    secoes: Sequence[tuple[Any, str]],
    tamanho: int = TAMANHO_SONDA,
    posicoes: Sequence[float] = POSICOES,
    limite: int = LIMITE_OCORRENCIAS,
) -> Localizacao:
    """Onde o excerto desta tese aparece nas seções deste acórdão.

    `secoes` é uma sequência de `(chave, texto)` — a chave é opaca aqui, e do
    lado do banco é o `secao_id`. É o que mantém a função testável com strings.

    **Toda ocorrência é gravada, inclusive as ambíguas.** Medido no recorte
    inteiro: 15% das sondas que casam, casam em mais de um lugar, e 90% dessas
    são o mesmo trecho aparecendo em `RELATORIO` *e* em `VOTO` — o padrão do
    TCU, em que o voto transcreve a instrução. As duas cópias existem
    literalmente no documento, e recuperar qualquer uma delas é resposta certa
    para "ache o trecho". Descartar as ambíguas deixaria 2,3% das teses sem
    gold nenhum, em troca de nada.
    """
    texto_de = dict(secoes)
    intervalos: dict[Any, list[tuple[int, int, int]]] = {}
    resultado = Localizacao()

    for ordem, sonda in enumerate(sondas(excerto, tamanho, posicoes)):
        resultado.extraidas += 1
        achados = 0
        for chave, texto in secoes:
            posicoes_achadas = ocorrencias(sonda, texto, limite)
            if len(posicoes_achadas) >= limite:
                resultado.no_teto += 1
            for posicao in posicoes_achadas:
                intervalos.setdefault(chave, []).append(
                    (posicao, posicao + len(sonda), ordem)
                )
                achados += 1
        if achados:
            resultado.casadas += 1
            if achados > 1:
                resultado.ambiguas += 1

    for chave, lista in intervalos.items():
        for inicio, fim, quantas in _fundir(sorted(lista), texto_de[chave], excerto):
            resultado.faixas.append(Faixa(chave, inicio, fim, quantas))
    resultado.faixas.sort(key=lambda f: (str(f.chave_secao), f.char_inicio))
    return resultado


def _fundir(
    intervalos: list[tuple[int, int, int]], texto: str, excerto: str
) -> list[tuple[int, int, int]]:
    """Junta faixas que se tocam na mesma seção; devolve (início, fim, sondas).

    A fusão é rara — 28 faixas de 9.835 no recorte —, porque as sondas nascem a
    20% de distância umas das outras e a mediana entre faixas vizinhas é de
    1.853 caracteres. Ela existe para dois motivos pequenos e reais: a chave
    primária de `avaliacao_gold` é `(tese, seção, char_inicio)`, e contar duas
    vezes o mesmo trecho inflaria o gold. Sem ela, as 20 ocorrências que uma
    sonda tirada de um pontilhado casa em deslocamentos vizinhos seriam 20
    linhas de ouro para uma tese só.

    A fusão só acontece se o texto resultante continuar sendo fatia literal do
    excerto. Sem essa condição, juntar duas sondas separadas por uma elisão
    editorial produziria uma faixa de ouro contendo texto que o TCU não
    selecionou — e quebraria a invariante que `./teiu verificar` confere.
    """
    saida: list[tuple[int, int, int]] = []
    inicio, fim, primeira = intervalos[0]
    distintas = {primeira}
    for proximo_inicio, proximo_fim, ordem in intervalos[1:]:
        candidato = max(fim, proximo_fim)
        if proximo_inicio <= fim and texto[inicio:candidato] in excerto:
            fim = candidato
            distintas.add(ordem)
        else:
            saida.append((inicio, fim, len(distintas)))
            inicio, fim, distintas = proximo_inicio, proximo_fim, {ordem}
    saida.append((inicio, fim, len(distintas)))
    return saida


def diagnosticar(sonda: str, textos: Sequence[str]) -> tuple[int, int]:
    """Do que faltou: maior prefixo e maior sufixo da sonda presentes no texto.

    Serve às não-localizadas. Prefixo de 47 e sufixo de 30 numa sonda de 80 diz
    que o texto *está* no acórdão e que a janela caiu em cima de uma edição do
    editor — anonimização (`[contratada]`) ou elisão (`[...]`) — e não que o
    trecho sumiu do corpus. É a diferença entre um problema de sonda e um
    problema de dado, e ela precisa aparecer no relatório.
    """
    def maior(candidatos) -> int:
        # Busca binária sobre o comprimento: `find` é barato, e a propriedade
        # "prefixo maior não casa se o menor não casou" torna a busca válida.
        baixo, alto = 0, len(sonda)
        while baixo < alto:
            meio = (baixo + alto + 1) // 2
            if any(candidatos(meio) in texto for texto in textos):
                baixo = meio
            else:
                alto = meio - 1
        return baixo

    return maior(lambda n: sonda[:n]), maior(lambda n: sonda[len(sonda) - n:])


# ------------------------------------------------------------------ contra o banco

@dataclass
class NaoLocalizada:
    num_acordao: int | None
    ano_acordao: int | None
    colegiado: str | None
    chars_excerto: int
    chars_acordao: int
    maior_prefixo: int
    maior_sufixo: int
    amostra: str


@dataclass
class Resultado:
    teses: int = 0                    # teses do recorte
    sem_par: int = 0                  # sem acórdão casado: não há onde procurar
    localizadas: int = 0
    faixas: int = 0
    extraidas: int = 0
    casadas: int = 0
    ambiguas: int = 0
    no_teto: int = 0
    por_tese: Counter = field(default_factory=Counter)
    nao_localizadas: list[NaoLocalizada] = field(default_factory=list)
    segundos: float = 0.0

    @property
    def com_par(self) -> int:
        return self.teses - self.sem_par

    @property
    def taxa_localizacao(self) -> float:
        return 100 * self.localizadas / self.com_par if self.com_par else 0.0


def localizar_recorte(
    conn, ano_inicial: int | None = None, silencioso: bool = False
) -> Resultado:
    """Recalcula o gold de todas as teses do recorte e reescreve a tabela.

    Sem estado incremental de propósito: a varredura inteira custa segundos, e
    um marcador de "já processada" só criaria a dúvida de sempre — tese sem
    faixa é tese não-localizada ou tese ainda não olhada? Aqui, depois de rodar,
    ausência de faixa quer dizer não-localizada, e o relatório diz quantas são.

    A escrita é uma transação só: ou o gold inteiro é substituído, ou nada é.
    Uma interrupção no meio não deixa metade do gabarito no banco.
    """
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    resultado = Resultado()
    inicio = time.monotonic()

    with conn.cursor() as cur:
        # Ordenado por acórdão para que o cache de seções valha: 2.423 teses
        # citam 2.169 acórdãos, e o maior tem 668 mil caracteres.
        cur.execute(
            "SELECT id, acordao_id, excerto, num_acordao, ano_acordao, colegiado"
            "  FROM jurisprudencia_selecionada"
            " WHERE ano_acordao >= %s"
            " ORDER BY acordao_id, chave_origem",
            (limite,),
        )
        teses = cur.fetchall()

    linhas: list[tuple] = []
    cache_id: Any = None
    cache_secoes: list[tuple[Any, str]] = []

    for tese_id, acordao_id, excerto, num, ano, colegiado in teses:
        resultado.teses += 1
        if acordao_id is None:
            # Tese do recorte cujo acórdão não está no corpus. Hoje são zero
            # (D-028 mediu 100% de casamento), mas o caso é possível se o
            # gabarito andar à frente da carga.
            resultado.sem_par += 1
            continue

        if acordao_id != cache_id:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, texto FROM acordao_secoes WHERE acordao_id = %s"
                    " ORDER BY ordem",
                    (acordao_id,),
                )
                cache_secoes = cur.fetchall()
            cache_id = acordao_id

        local = localizar(excerto, cache_secoes)
        resultado.extraidas += local.extraidas
        resultado.casadas += local.casadas
        resultado.ambiguas += local.ambiguas
        resultado.no_teto += local.no_teto
        resultado.por_tese[len(local.faixas)] += 1

        if local.faixas:
            resultado.localizadas += 1
            resultado.faixas += len(local.faixas)
            for faixa in local.faixas:
                linhas.append((tese_id, faixa.chave_secao, faixa.char_inicio,
                               faixa.char_fim, faixa.sondas))
        elif len(resultado.nao_localizadas) < LIMITE_DIAGNOSTICO:
            textos = [t for _, t in cache_secoes]
            pedacos = [diagnosticar(sonda, textos) for sonda in sondas(excerto)]
            resultado.nao_localizadas.append(NaoLocalizada(
                num, ano, colegiado, len(excerto), sum(len(t) for t in textos),
                max((p for p, _ in pedacos), default=0),
                max((s for _, s in pedacos), default=0),
                excerto[:120].replace("\n", " "),
            ))

        if not silencioso and resultado.teses % 500 == 0:
            print(f"    {resultado.teses:,} teses, {resultado.faixas:,} faixas...",
                  flush=True)

    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM avaliacao_gold g USING jurisprudencia_selecionada js"
            " WHERE js.id = g.tese_id AND js.ano_acordao >= %s",
            (limite,),
        )
        with cur.copy(
            "COPY avaliacao_gold (tese_id, secao_id, char_inicio, char_fim, sondas)"
            " FROM STDIN"
        ) as copia:
            for linha in linhas:
                copia.write_row(linha)
    conn.commit()

    resultado.segundos = time.monotonic() - inicio
    return resultado


def por_secao(conn, versao: str, ano_inicial: int | None = None) -> list[tuple]:
    """Faixas de ouro por seção, contra a participação da seção nos chunks.

    É a tabela de §2.2 refeita na varredura completa, e §11 obriga a repetir em
    todo relatório: 78% do que o TCU seleciona está no `VOTO`, que é 18% dos
    chunks. O gabarito mede a busca no voto muito melhor do que no resto do
    documento — não porque a busca seja melhor lá, mas porque é de lá que se
    extrai tese.

    A comparação é contra **chunks**, não contra seções, porque chunk é o que a
    busca devolve: uma seção de 200 mil caracteres e uma de 300 pesam igual na
    contagem de seções e não pesam igual na de candidatos.
    """
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    with conn.cursor() as cur:
        cur.execute(
            "SELECT secao, count(*) FROM acordao_chunks"
            " WHERE versao_pipeline = %s GROUP BY secao",
            (versao,),
        )
        chunks = dict(cur.fetchall())
        cur.execute(
            """
            SELECT s.secao,
                   count(*) AS faixas,
                   count(DISTINCT g.tese_id) AS teses
              FROM avaliacao_gold g
              JOIN acordao_secoes s ON s.id = g.secao_id
              JOIN jurisprudencia_selecionada js ON js.id = g.tese_id
             WHERE js.ano_acordao >= %s
             GROUP BY s.secao
             ORDER BY faixas DESC
            """,
            (limite,),
        )
        linhas = [(secao, faixas, teses, chunks.pop(secao, 0))
                  for secao, faixas, teses in cur.fetchall()]
    # As seções que sobraram não têm uma faixa de ouro sequer, e continuam na
    # tabela: `QUORUM` com 2,3% dos chunks e zero ouro é a medida do que P-3
    # decidiu deixar fora da perna vetorial.
    linhas += [(secao, 0, 0, n) for secao, n in
               sorted(chunks.items(), key=lambda par: -par[1])]
    return linhas


def encaixe(conn, versao: str, ano_inicial: int | None = None) -> dict | None:
    """A faixa de ouro cabe inteira dentro de um chunk, ou é partida por um corte?

    É a primeira olhada no que [D-019](../docs/DECISOES.md) pergunta, e a
    pergunta tem de ser feita assim. A tentação é medir "que fração do chunk é
    ouro" — mas a faixa tem 80 caracteres por construção, então essa fração é o
    inverso do tamanho do chunk e não mede qualidade nenhuma: dá 5% num chunk de
    1.600 porque 80/1.600 = 5%.

    O que mede é **contenção**: se nenhum chunk contém a faixa inteira, o trecho
    que o TCU selecionou foi partido no meio por um corte, e nenhuma das duas
    metades é recuperável por si. Aqui é descrição; o veredito é recall, e vem
    na etapa 8.
    """
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH por_faixa AS (
              SELECT g.tese_id, g.secao_id, g.char_inicio,
                     count(*) AS chunks,
                     bool_or(c.char_inicio <= g.char_inicio
                             AND c.char_fim >= g.char_fim) AS contida,
                     avg(c.char_fim - c.char_inicio) AS tamanho_medio
                FROM avaliacao_gold g
                JOIN jurisprudencia_selecionada js ON js.id = g.tese_id
                JOIN acordao_chunks c
                  ON c.secao_id = g.secao_id
                 AND c.versao_pipeline = %(versao)s
                 AND c.char_inicio < g.char_fim AND c.char_fim > g.char_inicio
               WHERE js.ano_acordao >= %(limite)s
               GROUP BY 1, 2, 3
            )
            SELECT count(*), count(*) FILTER (WHERE contida), avg(tamanho_medio)
              FROM por_faixa
            """,
            {"versao": versao, "limite": limite},
        )
        linha = cur.fetchone()
        if linha is None or not linha[0]:
            return None
        dados = dict(zip(("faixas", "contidas", "tamanho_medio"), linha))
        cur.execute(
            """
            SELECT chunks, count(*) FROM (
              SELECT count(*) AS chunks
                FROM avaliacao_gold g
                JOIN jurisprudencia_selecionada js ON js.id = g.tese_id
                JOIN acordao_chunks c
                  ON c.secao_id = g.secao_id
                 AND c.versao_pipeline = %(versao)s
                 AND c.char_inicio < g.char_fim AND c.char_fim > g.char_inicio
               WHERE js.ano_acordao >= %(limite)s
               GROUP BY g.tese_id, g.secao_id, g.char_inicio) t
             GROUP BY chunks ORDER BY chunks
            """,
            {"versao": versao, "limite": limite},
        )
        dados["chunks_por_faixa"] = cur.fetchall()
        cur.execute(
            """
            SELECT count(*) FROM avaliacao_gold g
              JOIN jurisprudencia_selecionada js ON js.id = g.tese_id
             WHERE js.ano_acordao >= %(limite)s
               AND NOT EXISTS (SELECT 1 FROM acordao_chunks c
                                WHERE c.secao_id = g.secao_id
                                  AND c.versao_pipeline = %(versao)s
                                  AND c.char_inicio < g.char_fim
                                  AND c.char_fim > g.char_inicio)
            """,
            {"versao": versao, "limite": limite},
        )
        dados["sem_chunk"] = cur.fetchone()[0]
    return dados


def relatorio(
    conn,
    resultado: Resultado,
    versao: str,
    arquivo_url: str | None = None,
    caminho=None,
    ano_inicial: int | None = None,
) -> str:
    from .avaliacao import procedencia  # import tardio: evita ciclo entre os dois

    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    proc = (procedencia(conn, arquivo_url, caminho) or {}) if arquivo_url else {}

    linhas = [
        "=" * 72,
        f"FASE 2 · ETAPA 2 — GOLD DE TRECHO (P-8)  {datetime.now():%Y-%m-%d %H:%M}",
        "=" * 72,
        "",
        "Procedência do gabarito",
        f"  sha256 ............ {proc.get('hash_arquivo', '?')}",
        f"  baixado em ........ {proc.get('baixado_em', '?')}"
        f"  [{proc.get('origem_da_data', '?')}]",
        f"  recorte ........... {limite}+",
        f"  sondas ............ {len(POSICOES)} de {TAMANHO_SONDA} caracteres, "
        f"a {', '.join(f'{p:.0%}' for p in POSICOES)} do excerto limpo",
        "",
        "Localização",
        f"  teses no recorte .. {resultado.teses:,}",
        f"  sem par no corpus . {resultado.sem_par:,}  (não há onde procurar)",
        f"  localizadas ....... {resultado.localizadas:,}  "
        f"({resultado.taxa_localizacao:.2f}% das que têm par)",
        f"  não-localizadas ... {resultado.com_par - resultado.localizadas:,}",
        f"  faixas de ouro .... {resultado.faixas:,}  "
        f"(média {resultado.faixas / max(resultado.localizadas, 1):.2f} por tese localizada)",
        f"  tempo ............. {resultado.segundos:,.1f}s",
        "",
        "Sondas",
        f"  extraídas ......... {resultado.extraidas:,}",
        f"  casadas ........... {resultado.casadas:,}  "
        f"({100 * resultado.casadas / max(resultado.extraidas, 1):.1f}%)",
        f"  ambíguas .......... {resultado.ambiguas:,}  "
        f"({100 * resultado.ambiguas / max(resultado.casadas, 1):.1f}% das casadas — "
        "toda ocorrência vira gold; ver D-029)",
        f"  no teto ........... {resultado.no_teto:,}  "
        f"(bateram em {LIMITE_OCORRENCIAS} ocorrências: texto repetitivo, "
        "as cortadas caem na mesma faixa)",
        "",
        "Faixas por tese",
    ]
    for quantas in sorted(resultado.por_tese):
        n = resultado.por_tese[quantas]
        linhas.append(f"  {quantas:>3}: {n:>6,}  {100 * n / max(resultado.teses, 1):>5.1f}%")

    linhas += [
        "",
        "Por seção — o viés de §2.2, que §11 manda repetir em todo relatório",
        f"  {'seção':<22} {'faixas':>8} {'%':>7}   {'teses':>7}   "
        f"{'chunks':>10} {'%':>7}",
    ]
    dist = por_secao(conn, versao, limite)
    total_faixas = sum(f for _, f, _, _ in dist) or 1
    total_chunks = sum(c for *_, c in dist) or 1
    for secao, faixas, teses, chunks in dist:
        linhas.append(
            f"  {secao:<22} {faixas:>8,} {100 * faixas / total_faixas:>6.1f}%"
            f"   {teses:>7,}   {chunks:>10,} {100 * chunks / total_chunks:>6.1f}%"
        )

    dados = encaixe(conn, versao, limite)
    if dados:
        partidas = dados["faixas"] - dados["contidas"]
        linhas += [
            "",
            f"Encaixe no chunking corrente ({versao}) — descrição, não veredito de D-019",
            f"  faixas com chunk .. {dados['faixas']:,}",
            f"  sem chunk nenhum .. {dados['sem_chunk']:,}",
            f"  contidas inteiras . {dados['contidas']:,}  "
            f"({100 * dados['contidas'] / max(dados['faixas'], 1):.2f}% — "
            "algum chunk contém a faixa toda)",
            f"  partidas por corte  {partidas:,}  "
            f"({100 * partidas / max(dados['faixas'], 1):.2f}%)",
            f"  chunk médio ....... {dados['tamanho_medio']:,.0f} caracteres",
            "  chunks que tocam a faixa (2 quase sempre é a sobreposição de "
            "D-019, não corte):",
        ]
        total = sum(n for _, n in dados["chunks_por_faixa"]) or 1
        for quantos, n in dados["chunks_por_faixa"]:
            linhas.append(f"    {quantos:>3}: {n:>6,}  {100 * n / total:>5.1f}%")

    if resultado.nao_localizadas:
        linhas += [
            "",
            "Não-localizadas — reportadas, nunca descartadas em silêncio (P-8)",
            "  'prefixo' e 'sufixo' são o maior pedaço da sonda presente no acórdão:",
            "  perto de 80 quer dizer que o texto está lá e a janela caiu sobre uma",
            "  edição do editor (anonimização, elisão), não que o trecho sumiu.",
        ]
        for nl in resultado.nao_localizadas:
            linhas.append(
                f"\n  Acórdão {nl.num_acordao}/{nl.ano_acordao} {nl.colegiado} — "
                f"excerto {nl.chars_excerto:,} chars, acórdão {nl.chars_acordao:,} chars"
            )
            linhas.append(
                f"    maior prefixo {nl.maior_prefixo}/{TAMANHO_SONDA}, "
                f"maior sufixo {nl.maior_sufixo}/{TAMANHO_SONDA}"
            )
            linhas.append(f"    {nl.amostra!r}")
    linhas.append("")
    return "\n".join(linhas)

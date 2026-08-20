"""A latência do caminho que a API serve, medida — etapa 10.

§11 pede "latência p50/p95 por perna e da fusão", e até a etapa 9 esse número
não existia de verdade. O que o relatório de avaliação traz é a latência de cada
perna medida isoladamente e a da fusão como **soma** das duas
(`fusao.medir`) — o que é a conta certa para comparar configurações e a conta
errada para prometer um tempo de resposta. Falta tudo que só existe quando
alguém serve: a conexão, a hidratação da página, a contagem de acórdãos do
conjunto, a serialização, o HTTP.

Este módulo mede o caminho inteiro, e ele mede em dois lugares:

* **em processo**, chamando `busca.hibrida` com uma conexão nova por requisição
  — que é o que a API faz — e decompondo o tempo em conexão, perna lexical,
  perna vetorial, embedding da consulta e montagem;
* **por HTTP**, batendo no servidor de verdade com `httpx`. Aí o relógio de fora
  é a promessa ao usuário, e a resposta ainda traz a decomposição do servidor
  dentro dela — a diferença entre os dois é exatamente o custo de FastAPI mais
  a serialização, que é um número que ninguém tinha.

**Cinco cenários, e quatro deles foram escolhidos por medição anterior.** Os
dois piores casos da perna vetorial já têm nome desde a etapa 9 — "relator num
ano" e "colegiado num ano", as duas faixas em que o filtro não é seletivo o
bastante para o planner largar o HNSW nem largo o bastante para o índice não ter
de varrer muito. §18 os deixou anotados com a frase "são o primeiro lugar a
olhar se o p95 da etapa 10 decepcionar", e é isso que esta medição faz. A página
5 está aqui porque P-10 promete que ela custa o mesmo que a página 1, e promessa
sem medição é enfeite.

**O aquecimento não é opcional aqui.** A diferença entre frio e quente é o maior
número deste banco (§18: 3.282 ms contra 163 ms na mesma consulta lexical), e
uma mediana única de uma rodada que começa fria descreve um sistema que não
existe nem no melhor nem no pior caso. A rodada aquece e reporta as duas
colunas.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Sequence

from . import busca as mod_busca
from . import filtros as mod_filtros

# Quantas consultas cada cenário mede, e quantas ele descarta antes. Os padrões
# são pequenos de propósito: são cinco cenários e a perna lexical custa
# décimos de segundo por consulta, então a rodada inteira cabe em minutos — o
# suficiente para um p95 com sentido e pouco para não virar uma etapa de duas
# horas por causa de latência.
CONSULTAS = 60
AQUECIMENTO = 20


@dataclass(frozen=True)
class Cenario:
    """Um recorte a medir, com o motivo pelo qual ele está na lista."""

    nome: str
    porque: str
    filtros: mod_filtros.Filtros = field(default_factory=mod_filtros.Filtros)
    pagina: int = 1


def cenarios(ano: int = 2025, colegiado: str = "Plenário",
             relator: str = "VITAL DO RÊGO") -> list[Cenario]:
    """Os cinco cenários da etapa, com as datas presas ao corpus congelado.

    `ano` é parâmetro e não constante porque o corpus se move: um ano cravado no
    código vira, uma atualização depois, um filtro que não casa nada — e um
    cenário que não casa nada mede a latência de não achar, que é rápida e
    inútil.
    """
    de, ate = date(ano, 1, 1), date(ano, 12, 31)
    return [
        Cenario("sem filtro",
                "a busca de JUR02 como ela chega na maioria das vezes"),
        Cenario("sem filtro · página 5",
                "P-10 promete que a página funda custa o mesmo que a primeira",
                pagina=5),
        Cenario("colegiado num ano",
                "um dos dois piores casos da perna vetorial na etapa 9",
                mod_filtros.Filtros(de=de, ate=ate, colegiado=(colegiado,))),
        Cenario("relator num ano",
                "o outro pior caso — trigram mais faixa de data",
                mod_filtros.Filtros(de=de, ate=ate, relator=relator)),
        Cenario("só o VOTO",
                "o único filtro que se resolve no chunk, sem tocar em acordaos",
                mod_filtros.Filtros(secao=("VOTO",))),
    ]


# ------------------------------------------------------------------ a medida

@dataclass
class Medida:
    """Uma requisição, decomposta. Tudo em segundos."""

    total: float = 0.0            # o relógio de fora: o que o usuário espera
    conectar: float = 0.0
    lexical: float = 0.0
    vetorial: float = 0.0
    embedding: float = 0.0
    servidor: float = 0.0         # o que o servidor diz que gastou
    itens: int = 0
    recuperados: int = 0
    acordaos: int = 0
    bytes_: int = 0               # o tamanho da resposta, quando medida por HTTP

    @property
    def montagem(self) -> float:
        """Fusão, hidratação e contagem de acórdãos — o que sobra das pernas.

        Sai por subtração e não por cronômetro próprio porque cronometrar cada
        pedaço dentro de `busca.hibrida` poria relógio no caminho servido para
        responder a uma pergunta de medição. O resíduo é pequeno e é justamente
        isso que a medição precisa mostrar.
        """
        return max(0.0, self.servidor - self.lexical - self.vetorial
                   - self.embedding)

    @property
    def rede(self) -> float:
        """O que ficou fora do servidor: conexão, FastAPI, JSON, socket."""
        return max(0.0, self.total - self.servidor - self.conectar)


def _quantil(valores: Sequence[float], q: float) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    # `statistics.quantiles` precisa de dois pontos e interpola; com 60 medidas
    # a diferença para o índice direto é irrelevante, e o índice direto sempre
    # devolve um valor **observado** — que é o que se quer num p95 de latência.
    posicao = min(len(ordenados) - 1, int(round(q * (len(ordenados) - 1))))
    return ordenados[posicao]


@dataclass
class Rodada:
    """Um cenário medido: as medidas quentes, e as frias que foram descartadas."""

    cenario: Cenario
    medidas: list[Medida] = field(default_factory=list)
    frias: list[float] = field(default_factory=list)
    onde: str = "processo"        # "processo" ou a URL
    erros: int = 0

    def coluna(self, campo: str) -> list[float]:
        return [getattr(m, campo) for m in self.medidas]

    def p50(self, campo: str = "total") -> float:
        return _quantil(self.coluna(campo), 0.50)

    def p95(self, campo: str = "total") -> float:
        return _quantil(self.coluna(campo), 0.95)

    def pior(self, campo: str = "total") -> float:
        coluna = self.coluna(campo)
        return max(coluna) if coluna else 0.0

    @property
    def mediana_fria(self) -> float:
        return statistics.median(self.frias) if self.frias else 0.0

    @property
    def itens(self) -> float:
        return statistics.median(m.itens for m in self.medidas) if self.medidas else 0

    @property
    def recuperados(self) -> float:
        return (statistics.median(m.recuperados for m in self.medidas)
                if self.medidas else 0)

    @property
    def acordaos(self) -> float:
        return (statistics.median(m.acordaos for m in self.medidas)
                if self.medidas else 0)

    @property
    def kb(self) -> float:
        """O tamanho mediano da resposta, em KB. Zero em processo, que não
        serializa nada."""
        return (statistics.median(m.bytes_ for m in self.medidas) / 1024
                if self.medidas else 0.0)


# -------------------------------------------------------- medir em processo

def medir_em_processo(
    conectar,
    consultas: Sequence[str],
    cenario: Cenario,
    *,
    embeddador=None,
    aquecimento: int = AQUECIMENTO,
    **opcoes,
) -> Rodada:
    """O caminho servido, sem HTTP: conexão nova por consulta, como a API faz.

    A conexão entra na conta porque ela entra na conta da API — §10 escolheu uma
    conexão por requisição, e essa escolha só é defensável se o custo dela
    estiver medido ao lado das duas pernas em vez de suposto.
    """
    rodada = Rodada(cenario=cenario)
    for indice, consulta in enumerate(consultas):
        marca = time.monotonic()
        try:
            with conectar() as conn:
                depois_da_conexao = time.monotonic()
                resposta = mod_busca.hibrida(
                    conn, consulta, embeddador=embeddador,
                    filtros=cenario.filtros, pagina=cenario.pagina, **opcoes,
                )
        except Exception:                          # noqa: BLE001
            rodada.erros += 1
            continue
        total = time.monotonic() - marca
        if indice < aquecimento:
            rodada.frias.append(total)
            continue
        pernas = {p.nome: p for p in resposta.pernas}
        rodada.medidas.append(Medida(
            total=total,
            conectar=depois_da_conexao - marca,
            lexical=pernas["lexical"].segundos if "lexical" in pernas else 0.0,
            vetorial=pernas["vetorial"].segundos if "vetorial" in pernas else 0.0,
            embedding=sum(p.segundos_embedding for p in resposta.pernas),
            servidor=resposta.segundos,
            itens=len(resposta.itens), recuperados=resposta.recuperados,
            acordaos=resposta.acordaos,
        ))
    return rodada


# ---------------------------------------------------------------- por HTTP

def medir_por_http(
    url: str,
    consultas: Sequence[str],
    cenario: Cenario,
    *,
    aquecimento: int = AQUECIMENTO,
    tamanho: int = mod_busca.PAGINA,
    recuperados: int = mod_busca.RECUPERADOS,
    cliente=None,
) -> Rodada:
    """O mesmo, batendo no servidor de verdade.

    O que este modo mede e o outro não: FastAPI, a serialização de uma página de
    20 itens com texto, e o socket. A decomposição do servidor continua vindo de
    dentro da resposta, e é isso que faz a subtração `rede` ter sentido — o
    servidor mede o próprio tempo com o mesmo relógio, no mesmo processo.
    """
    import httpx

    f = cenario.filtros
    params: dict = {"tamanho": tamanho, "recuperados": recuperados,
                    "pagina": cenario.pagina}
    if f.de:
        params["de"] = f.de.isoformat()
    if f.ate:
        params["ate"] = f.ate.isoformat()
    if f.colegiado:
        params["colegiado"] = list(f.colegiado)
    if f.relator:
        params["relator"] = f.relator
    if f.processo:
        params["processo"] = f.processo
    if f.tipo_processo:
        params["tipo_processo"] = list(f.tipo_processo)
    if f.tribunal:
        params["tribunal"] = f.tribunal
    if f.secao:
        params["secao"] = list(f.secao)

    rodada = Rodada(cenario=cenario, onde=url)
    fechar = cliente is None
    cliente = cliente or httpx.Client(base_url=url, timeout=120.0)
    try:
        for indice, consulta in enumerate(consultas):
            marca = time.monotonic()
            try:
                resposta = cliente.get("/busca", params={**params, "q": consulta})
                dados = resposta.json()
                resposta.raise_for_status()
            except Exception:                      # noqa: BLE001
                rodada.erros += 1
                continue
            total = time.monotonic() - marca
            if indice < aquecimento:
                rodada.frias.append(total)
                continue
            pernas = {p["nome"]: p for p in dados.get("pernas", [])}
            rodada.medidas.append(Medida(
                total=total, bytes_=len(resposta.content),
                lexical=pernas.get("lexical", {}).get("segundos", 0.0),
                vetorial=pernas.get("vetorial", {}).get("segundos", 0.0),
                embedding=sum(p.get("segundos_embedding", 0.0)
                              for p in dados.get("pernas", [])),
                servidor=dados.get("segundos", 0.0),
                itens=len(dados.get("itens", [])),
                recuperados=dados.get("recuperados", 0),
                acordaos=dados.get("acordaos", 0),
            ))
    finally:
        if fechar:
            cliente.close()
    return rodada


# ------------------------------------- a página, e não o JSON — Fase 3

def medir_par_por_http(
    url: str,
    consultas: Sequence[str],
    cenario: Cenario,
    *,
    aquecimento: int = AQUECIMENTO,
    tamanho: int = mod_busca.PAGINA,
    recuperados: int = mod_busca.RECUPERADOS,
    cliente=None,
) -> tuple[Rodada, Rodada]:
    """JSON e HTML na mesma consulta, **alternando quem vai primeiro**.

    A primeira versão desta medição rodava as duas em sequência — a rodada de
    JSON inteira, depois a de HTML — e o resultado foi limpo, consistente e
    errado: o HTML apareceu **mais rápido** que o JSON em quatro dos cinco
    cenários, até 2×. Não é a interface sendo mais barata que a serialização; é
    a segunda rodada encontrando no `shared_buffers` exatamente as páginas que a
    primeira acabou de trazer, sobre exatamente as mesmas 33 consultas.

    É o mesmo piso de ruído que a etapa 9 da Fase 2 mediu e o mesmo remédio: o
    trabalho é idêntico, o que muda é quanto dele já estava em cache. Alternando
    a ordem por consulta, os dois modos veem a mesma mistura de frio e quente, e
    a diferença entre as duas colunas volta a ser o que a pergunta pede — o custo
    do `ts_headline` mais o do render, e nada mais.
    """
    json_ = Rodada(cenario=cenario, onde=f"{url} (JSON)")
    html = Rodada(cenario=cenario, onde=f"{url} (HTML)")
    fechar = cliente is None
    if cliente is None:
        import httpx
        cliente = httpx.Client(base_url=url, timeout=180.0)
    try:
        for indice, consulta in enumerate(consultas):
            uma = [(_uma_json, json_), (_uma_html, html)]
            if indice % 2:
                uma.reverse()
            for medir, rodada in uma:
                medir(cliente, consulta, cenario, rodada,
                      frio=indice < aquecimento, tamanho=tamanho,
                      recuperados=recuperados)
    finally:
        if fechar:
            cliente.close()
    return json_, html


def _params(cenario: Cenario, tamanho: int, recuperados: int) -> dict:
    f = cenario.filtros
    params: dict = {"tamanho": tamanho, "recuperados": recuperados,
                    "pagina": cenario.pagina}
    if f.de:
        params["de"] = f.de.isoformat()
    if f.ate:
        params["ate"] = f.ate.isoformat()
    if f.colegiado:
        params["colegiado"] = list(f.colegiado)
    if f.relator:
        params["relator"] = f.relator
    if f.processo:
        params["processo"] = f.processo
    if f.tipo_processo:
        params["tipo_processo"] = list(f.tipo_processo)
    if f.tribunal:
        params["tribunal"] = f.tribunal
    if f.secao:
        params["secao"] = list(f.secao)
    return params


def _uma_json(cliente, consulta, cenario, rodada, *, frio, tamanho, recuperados):
    params = _params(cenario, tamanho, recuperados)
    marca = time.monotonic()
    try:
        resposta = cliente.get("/busca", params={**params, "q": consulta})
        resposta.raise_for_status()
        dados = resposta.json()
    except Exception:                              # noqa: BLE001
        rodada.erros += 1
        return
    total = time.monotonic() - marca
    if frio:
        rodada.frias.append(total)
        return
    pernas = {p["nome"]: p for p in dados.get("pernas", [])}
    rodada.medidas.append(Medida(
        total=total, bytes_=len(resposta.content),
        lexical=pernas.get("lexical", {}).get("segundos", 0.0),
        vetorial=pernas.get("vetorial", {}).get("segundos", 0.0),
        embedding=sum(p.get("segundos_embedding", 0.0)
                      for p in dados.get("pernas", [])),
        servidor=dados.get("segundos", 0.0),
        itens=len(dados.get("itens", [])),
        recuperados=dados.get("recuperados", 0),
        acordaos=dados.get("acordaos", 0),
    ))


def _uma_html(cliente, consulta, cenario, rodada, *, frio, tamanho, recuperados):
    params = _params(cenario, tamanho, recuperados)
    marca = time.monotonic()
    try:
        resposta = cliente.get("/", params={**params, "q": consulta})
        resposta.raise_for_status()
    except Exception:                              # noqa: BLE001
        rodada.erros += 1
        return
    total = time.monotonic() - marca
    if frio:
        rodada.frias.append(total)
        return
    rodada.medidas.append(Medida(
        total=total, bytes_=len(resposta.content),
        itens=resposta.text.count('class="resultado"'),
    ))


# --------------------------------------------------------------- relatório

ORCAMENTO = 0.300      # o gatilho de P-5, em segundos


def relatorio(rodadas: Sequence[Rodada], cabecalho: Sequence[str] = ()) -> str:
    """A tabela da etapa: o que o usuário espera, e onde o tempo foi."""
    linhas = ["=" * 100,
              "FASE 2 · ETAPA 10 — A LATÊNCIA DO CAMINHO SERVIDO  "
              f"{time.strftime('%Y-%m-%d %H:%M')}",
              "=" * 100, ""]
    linhas += list(cabecalho)
    linhas += [
        "",
        "O relógio de fora — o que quem chama a API espera",
        f"{'cenário':<26} {'onde':<12} {'consul':>6} {'p50':>9} {'p95':>9}"
        f" {'pior':>9} {'fria md':>9} {'itens':>6} {'KB':>7}",
    ]
    for r in rodadas:
        linhas.append(
            f"  {r.cenario.nome:<24} {r.onde.split('/')[-1][:12]:<12} "
            f"{len(r.medidas):>6} "
            f"{r.p50():>8.3f}s {r.p95():>8.3f}s {r.pior():>8.3f}s "
            f"{r.mediana_fria:>8.3f}s {r.itens:>6.0f} {r.kb:>7.1f}"
            + ("  !! ACIMA DO ORÇAMENTO DE P-5" if r.p95() > ORCAMENTO else "")
        )
    linhas += [
        "",
        "Onde o tempo foi — medianas dos componentes, na mesma rodada",
        f"{'cenário':<26} {'conectar':>9} {'lexical':>9} {'vetorial':>9}"
        f" {'embedar':>9} {'montagem':>9} {'fora':>9}",
    ]
    for r in rodadas:
        linhas.append(
            f"  {r.cenario.nome:<24} {r.p50('conectar'):>8.3f}s "
            f"{r.p50('lexical'):>8.3f}s {r.p50('vetorial'):>8.3f}s "
            f"{r.p50('embedding'):>8.3f}s {r.p50('montagem'):>8.3f}s "
            f"{r.p50('rede'):>8.3f}s"
        )
    linhas += [
        "  conectar ... abrir a conexão com o Postgres; §10 escolheu uma por",
        "               requisição, e este é o custo dessa escolha",
        "  montagem ... a fusão, a hidratação da página e a contagem de",
        "               acórdãos do conjunto — o que só existe ao servir",
        "  fora ....... o que o servidor não mede: FastAPI, JSON e socket.",
        "               Zero na medição em processo, que não tem nenhum dos três",
        "",
        "Por que estes cenários",
    ]
    for r in rodadas:
        linhas.append(f"  {r.cenario.nome:<24} {r.cenario.porque}")
        if not r.cenario.filtros.vazio:
            linhas.append(f"  {'':<24} filtro: {r.cenario.filtros.descricao}")
    erros = sum(r.erros for r in rodadas)
    if erros:
        linhas.append("")
        linhas.append(f"  !! {erros} requisições falharam e ficaram fora das medidas")
    linhas.append("")
    return "\n".join(linhas)

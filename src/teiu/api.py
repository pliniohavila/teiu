"""A API de §10 — JUR02, JUR03 e JUR04 sobre HTTP. Etapa 10.

FastAPI, um processo, sem frontend: a Fase 3 monta a interface sobre estes
mesmos endpoints, e é por isso que a resposta devolve **campos** e não texto
pronto (ver `busca.Referencia`).

Quatro rotas, e cada uma existe por um motivo escrito no plano:

| rota | o que responde |
|---|---|
| `GET /busca` | a híbrida de P-6, com os sete filtros de §9 e a paginação de P-10 |
| `GET /acordaos/{id}` | metadados e a lista de seções |
| `GET /acordaos/{id}/secoes/{secao}` | o inteiro teor da seção — o que a Fase 3 destaca |
| `GET /saude` | banco, modelo, versão de chunking e cobertura de embeddings |

**Onde a lógica não está.** Nenhuma destas funções sabe buscar: elas leem a
query string, chamam [`busca`](busca.py) e serializam. Isso não é gosto de
camada — é o que permite que o teste do contrato de §13 rode com o embeddador
falso e sem servidor, e é o que faz `./teiu avaliar --api` medir *a mesma coisa*
que o HTTP serve, sem o HTTP no meio. Se a montagem da resposta morasse no
endpoint, medir a busca exigiria subir um servidor, e o que se mediria seria
outra coisa.

**Uma conexão por requisição, e a etapa 10 mediu que ela não é de graça.** O
`connect` em si custa **7 ms** — ruído contra o orçamento de 300 ms de P-5, e é
o que a coluna `conectar` de `./teiu servir --aferir` mostra. O que essa coluna
**não** mostra é o resto da conta: um backend novo tem os caches dele frios, e a
primeira consulta k-NN nele custa **230 ms de mediana contra 40 ms** numa
conexão reusada. Os 190 ms de diferença caem dentro do tempo da consulta, não do
`connect`, e por isso a leitura ingênua da tabela é otimista demais.

A escolha fica assim mesmo nesta etapa — é a mais simples, ela funciona, e não é
ela a maior fatia da latência: a perna lexical custa 2,2 s no mesmo cenário. Mas
o número está registrado, e um pool passa a ser uma alavanca com tamanho medido
em vez de uma otimização por instinto. Ver [D-037](../../docs/DECISOES.md#d-037).

**O modelo carrega uma vez, na subida, e a falta dele não derruba a API.** Sem
torch, sem GPU ou sem vetores no banco, `/busca` responde com a perna lexical
sozinha e diz isso no campo `aviso`; `/saude` diz o mesmo em `problemas`. É a
degradação que §10 pede ao exigir que `/saude` declare a cobertura: o cenário a
evitar não é a API cair, é ela responder com meia perna vetorial **sem que nada
apite**.
"""

from __future__ import annotations

import os
import time
from dataclasses import asdict
from datetime import date

from fastapi import FastAPI, HTTPException, Query, Request

from . import busca as mod_busca
from . import (busca_vetorial, chunking, config, db, embedding,
               filtros as mod_filtros, fusao)

TITULO = "Teiú — jurisprudência do TCU"


# --------------------------------------------------------- a serialização

def _json(valor):
    """Datas viram ISO; o resto passa. `date` é o único tipo do domínio que o
    JSON não tem, e `data_sessao` está em toda âncora de JUR07."""
    return valor.isoformat() if isinstance(valor, date) else valor


def referencia_json(ref: mod_busca.Referencia) -> dict:
    return {chave: _json(valor) for chave, valor in asdict(ref).items()}


def item_json(item: mod_busca.Item) -> dict:
    """Um resultado, na forma que §10 escreve.

    `escore` reúne a fusão e as duas pernas num objeto só porque as três coisas
    respondem à mesma pergunta — "por que este resultado apareceu, e nesta
    posição" —, e porque `null` numa das pernas é informação: quer dizer que
    aquela perna não trouxe este chunk, que é diferente de tê-lo trazido com
    escore baixo.
    """
    return {
        "chunk_id": item.chunk_id,
        "secao_id": item.secao_id,
        "secao": item.secao,
        "sequencia": item.sequencia,
        "char_inicio": item.char_inicio,
        "char_fim": item.char_fim,
        "trecho": item.trecho,
        "acordao": referencia_json(item.acordao),
        "escore": {
            "rrf": item.rrf,
            "lexico": ({"posicao": item.lexico.posicao,
                        "ts_rank_cd": item.lexico.escore}
                       if item.lexico else None),
            "vetorial": ({"posicao": item.vetorial.posicao,
                          "cosseno": item.vetorial.escore}
                         if item.vetorial else None),
        },
    }


def filtros_json(f: mod_filtros.Filtros) -> dict:
    dados = {chave: _json(valor) for chave, valor in asdict(f).items()}
    dados["descricao"] = f.descricao
    return dados


def resposta_json(resposta: mod_busca.Resposta) -> dict:
    """A página inteira, com tudo que P-10 obriga a declarar.

    `recuperados` e `teto` juntos, e não só o primeiro: "recuperei 200" é ambíguo
    entre "achei exatamente 200" e "parei em 200", e `no_teto` desfaz a
    ambiguidade sem obrigar quem lê a saber qual é o default do servidor.
    """
    return {
        "modo": "hibrida",
        "consulta_atendida": True,
        "itens": [item_json(item) for item in resposta.itens],
        "pagina": resposta.pagina,
        "tamanho": resposta.tamanho,
        "paginas": resposta.paginas,
        "recuperados": resposta.recuperados,
        "teto": resposta.teto,
        "no_teto": resposta.no_teto,
        "acordaos": resposta.acordaos,
        "filtros": filtros_json(resposta.filtros or mod_filtros.Filtros()),
        "fusao": {
            "k": resposta.k_rrf,
            "pesos": {"lexical": resposta.pesos[0],
                      "vetorial": resposta.pesos[1]},
        },
        "pernas": [
            {"nome": p.nome, "trechos": p.trechos,
             "segundos": p.segundos,
             "segundos_embedding": p.segundos_embedding,
             **p.detalhe}
            for p in resposta.pernas
        ],
        "versao_chunking": resposta.versao,
        "variante": resposta.variante,
        "segundos": resposta.segundos,
        "aviso": resposta.aviso or None,
    }


def listagem_json(acordaos, quantos: int, f: mod_filtros.Filtros,
                  tamanho: int, segundos: float) -> dict:
    """O caminho sem consulta de §9 — e ele tem forma própria, de propósito.

    Devolver `Acordao` disfarçado de resultado de busca obrigaria a inventar
    `char_inicio`, `char_fim` e `trecho` para itens que não têm trecho nenhum:
    sem consulta, nada casou em lugar nenhum. `modo` é o campo que diz a quem
    consome qual das duas formas chegou, e `proxima_pagina` é o keyset — que aqui
    é honesto porque a ordem por data é estável sobre o corpus inteiro, e é
    justamente o que P-10 nega à busca híbrida.
    """
    proxima = None
    if len(acordaos) == tamanho and acordaos:
        data, ident = acordaos[-1].cursor
        proxima = f"{data.isoformat() if data else ''},{ident}"
    return {
        "modo": "listagem",
        "consulta_atendida": False,
        "itens": [
            {"acordao": referencia_json(mod_busca.Referencia(
                acordao_id=str(a.acordao_id), num=a.num_acordao,
                ano=a.ano_acordao, colegiado=a.colegiado, relator=a.relator,
                data_sessao=a.data_sessao, processo=a.processo,
                tipo_processo=a.tipo_processo, url_processo=a.url_processo,
            ))}
            for a in acordaos
        ],
        "total": quantos,
        "tamanho": tamanho,
        "proxima_pagina": proxima,
        "ordem": "data_sessao DESC, id DESC — keyset estável (P-10, §9)",
        "filtros": filtros_json(f),
        "segundos": segundos,
    }


def acordao_json(dados: dict) -> dict:
    saida = dict(dados)
    saida["acordao"] = referencia_json(dados["acordao"])
    return saida


# ----------------------------------------------------------------- o estado

class Estado:
    """O que a API carrega uma vez e reusa — o modelo, a variante, a versão.

    O embeddador é `None` quando torch não está instalado, quando a placa está
    fora ou quando `TEIU_SEM_VETORIAL` diz para não carregar. Nos três a API
    sobe: o que muda é que `/busca` responde com uma perna e diz que respondeu
    com uma perna. A alternativa — recusar a subir — transformaria um problema de
    ranking num problema de disponibilidade.
    """

    def __init__(self, embeddador=None, versao: str | None = None,
                 variante: embedding.Variante | None = None,
                 conectar=None) -> None:
        self.versao = versao or chunking.versao()
        self.variante = variante or embedding.Variante(
            config.MODELO_EMBEDDING, self.versao)
        self.embeddador = embeddador
        self.erro_do_modelo: str | None = None
        self.conectar = conectar or db.conectar

    def carregar_modelo(self) -> None:
        """Carrega os pesos, e guarda o motivo quando não dá.

        Guardar o motivo importa: "sem perna vetorial" com `ImportError: torch` e
        "sem perna vetorial" com `CUDA out of memory` pedem coisas diferentes de
        quem opera, e `/saude` é o lugar onde essa diferença tem de aparecer.
        """
        try:
            from .embedding import EmbeddadorE5
            self.embeddador = EmbeddadorE5(self.variante.modelo)
            self.embeddador.carregar()
        except Exception as exc:                  # noqa: BLE001
            self.embeddador = None
            self.erro_do_modelo = f"{type(exc).__name__}: {exc}"

    @property
    def modelo_carregado(self) -> str | None:
        if self.embeddador is None:
            return None
        return getattr(self.embeddador, "rotulo", self.variante.modelo)


# ------------------------------------------------------------------ o app

def criar(estado: Estado | None = None, carregar_modelo: bool = True) -> FastAPI:
    """Monta o app. `estado` pronto é o que o teste de contrato injeta.

    `carregar_modelo=False` sobe sem tocar em torch — é o que o teste usa junto
    com um embeddador falso, e o que `TEIU_SEM_VETORIAL=1` faz em produção
    quando alguém quer a régua lexical de propósito.
    """
    estado = estado or Estado()
    if carregar_modelo and estado.embeddador is None:
        estado.carregar_modelo()

    app = FastAPI(
        title=TITULO,
        version=config.VERSAO_PIPELINE,
        summary="Busca híbrida sobre a jurisprudência do TCU, com âncora "
                "completa em todo resultado (JUR07).",
    )
    app.state.teiu = estado

    def em_conexao(funcao):
        with estado.conectar() as conn:
            return funcao(conn)

    @app.get("/saude")
    def saude() -> dict:
        try:
            dados = em_conexao(lambda conn: mod_busca.saude(
                conn, variante=estado.variante, versao=estado.versao,
                modelo_carregado=estado.modelo_carregado,
            ))
        except Exception as exc:                  # noqa: BLE001
            # Um `/saude` que devolve 500 quando o banco cai é um `/saude` que
            # não serve para nada: é exatamente aí que alguém o consulta.
            return {"ok": False, "banco": False,
                    "erro": f"{type(exc).__name__}: {exc}",
                    "modelo_carregado": estado.modelo_carregado,
                    "erro_do_modelo": estado.erro_do_modelo,
                    "problemas": ["sem conexão com o banco"]}
        dados["erro_do_modelo"] = estado.erro_do_modelo
        if estado.embeddador is None:
            dados.setdefault("problemas", []).append(
                "serviço de embedding não carregado: a perna vetorial não roda"
                + (f" — {estado.erro_do_modelo}" if estado.erro_do_modelo else "")
            )
            dados["ok"] = False
        return dados

    @app.get("/busca")
    def buscar(
        request: Request,
        q: str | None = Query(None, description="a consulta; sem ela, é a "
                                                "listagem por data de §9"),
        de: date | None = Query(None, description="data de sessão, inclusiva"),
        ate: date | None = Query(None, description="data de sessão, inclusiva"),
        colegiado: list[str] | None = Query(None),
        relator: str | None = Query(None, description="casa por trecho do nome"),
        processo: str | None = Query(None),
        tipo_processo: list[str] | None = Query(None),
        tribunal: str | None = Query(None),
        secao: list[str] | None = Query(None, description="só na busca com "
                                                          "consulta"),
        pagina: int = Query(1, ge=1),
        tamanho: int = Query(mod_busca.PAGINA, ge=1,
                             le=mod_busca.PAGINA_MAXIMA),
        recuperados: int = Query(mod_busca.RECUPERADOS, ge=1, le=1000),
        apos: str | None = Query(None, description="sem consulta: o cursor de "
                                                   "keyset 'AAAA-MM-DD,uuid'"),
        ef_search: int = Query(busca_vetorial.EF_SEARCH, ge=1),
        peso_lexical: float = Query(fusao.PESOS[0], ge=0),
        peso_vetorial: float = Query(fusao.PESOS[1], ge=0),
        k_rrf: int = Query(fusao.K_RRF, ge=1),
    ) -> dict:
        filtros = mod_filtros.Filtros(
            de=de, ate=ate, colegiado=colegiado or (), relator=relator,
            processo=processo, tipo_processo=tipo_processo or (),
            tribunal=tribunal, secao=secao or (),
        )
        if not (q or "").strip():
            if filtros.vazio:
                raise HTTPException(
                    400, "sem consulta e sem filtro não há o que buscar: dê `q`, "
                         "ou um filtro de §9 para listar por data")
            return _listar(filtros, tamanho, apos)
        return resposta_json(em_conexao(lambda conn: mod_busca.hibrida(
            conn, q, embeddador=estado.embeddador, filtros=filtros,
            pagina=pagina, tamanho=tamanho, recuperados=recuperados,
            versao=estado.versao, variante=estado.variante,
            ef_search=ef_search, pesos=(peso_lexical, peso_vetorial),
            k_rrf=k_rrf,
        )))

    def _listar(filtros: mod_filtros.Filtros, tamanho: int, apos: str | None):
        cursor = None
        if apos:
            parte_data, _, parte_id = apos.partition(",")
            if not parte_id.strip():
                raise HTTPException(400, "o cursor de `apos` é 'AAAA-MM-DD,uuid'")
            try:
                cursor = (date.fromisoformat(parte_data)
                          if parte_data.strip() else None, parte_id.strip())
            except ValueError as exc:
                raise HTTPException(400, f"cursor inválido: {exc}") from exc
        inicio = time.monotonic()
        # `secao` some aqui e o campo continua no eco dos filtros: é atributo de
        # chunk, e este caminho devolve acórdão. Filtrar por "tem algum chunk de
        # VOTO" responderia outra pergunta — todos têm.
        sem_secao = mod_filtros.Filtros(
            de=filtros.de, ate=filtros.ate, colegiado=filtros.colegiado,
            relator=filtros.relator, processo=filtros.processo,
            tipo_processo=filtros.tipo_processo, tribunal=filtros.tribunal,
        )

        def trabalho(conn):
            return (mod_filtros.contar_acordaos(conn, sem_secao),
                    mod_filtros.listar(conn, sem_secao, limite=tamanho,
                                       apos=cursor))

        quantos, pagina = em_conexao(trabalho)
        dados = listagem_json(pagina, quantos, filtros, tamanho,
                              time.monotonic() - inicio)
        if filtros.secao:
            dados["aviso"] = ("`secao` é atributo de chunk e não se aplica à "
                              "listagem sem consulta: ignorado")
        return dados

    @app.get("/acordaos/{acordao_id}")
    def um_acordao(acordao_id: str) -> dict:
        try:
            dados = em_conexao(lambda conn: mod_busca.acordao(
                conn, acordao_id, versao=estado.versao))
        except Exception as exc:                  # noqa: BLE001
            # Um uuid malformado é erro de quem chamou, não do servidor: o
            # Postgres levanta `invalid input syntax for type uuid`, e devolver
            # 500 nisso esconderia um 400 atrás de um alarme de infraestrutura.
            raise HTTPException(400, f"id inválido: {exc}") from exc
        if dados is None:
            raise HTTPException(404, f"acórdão {acordao_id} não encontrado")
        return acordao_json(dados)

    @app.get("/acordaos/{acordao_id}/secoes/{secao}")
    def uma_secao(acordao_id: str, secao: str) -> dict:
        try:
            dados = em_conexao(lambda conn: mod_busca.secao(
                conn, acordao_id, secao, versao=estado.versao))
        except Exception as exc:                  # noqa: BLE001
            raise HTTPException(400, f"id inválido: {exc}") from exc
        if dados is None:
            raise HTTPException(
                404, f"o acórdão {acordao_id} não tem seção {secao}")
        return dados

    return app


def servir(porta: int = 8000, host: str = "127.0.0.1",
           sem_vetorial: bool = False) -> None:
    """Sobe a API — o que `./teiu servir` chama."""
    import uvicorn

    sem_vetorial = sem_vetorial or os.environ.get("TEIU_SEM_VETORIAL") == "1"
    app = criar(carregar_modelo=not sem_vetorial)
    uvicorn.run(app, host=host, port=porta, log_level="info")

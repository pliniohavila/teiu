"""As rotas HTML — o irmão de [`api.py`](../api.py). Fase 3, etapa 1.

O que cada função faz é sempre a mesma coisa, e é de propósito: recebe os
`Parametros` que [`parametros`](parametros.py) leu — os **mesmos** que a rota
JSON recebe —, chama `busca.hibrida`, e entrega os dataclasses ao Jinja2. Não há
uma linha de SQL aqui, nem uma decisão de ranking, nem uma montagem de resposta
que a API não faça igual (P-2 e P-11).

**Por que a interface não chama a própria API por HTTP.** Seria uma segunda
serialização, um segundo socket e — o que custa de verdade — uma segunda leitura
da query string. É ali que os dois divergiriam, e a divergência não daria erro:
daria duas respostas diferentes para a mesma pergunta.

**Por que `/acordaos/{id}/ler` e não negociação por `Accept`.** A mesma URL
devolvendo JSON ou HTML conforme o cabeçalho transforma "cole este link para
alguém" numa promessa condicional. Endereços diferentes para coisas diferentes.
"""

from __future__ import annotations

import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import busca as mod_busca
from .. import filtros as mod_filtros
from . import apresentacao
from .parametros import ParametroInvalido, Parametros, parametros_de_busca

AQUI = Path(__file__).resolve().parent
TEMPLATES = AQUI / "templates"
ESTATICO = AQUI / "estatico"

# `Disallow: /` não protege nada — quem quiser ler, lê. Ele existe porque expor
# por engano e ser indexado são dois acidentes diferentes, e só o segundo é
# irreversível. Ver P-8, e §12 do plano: a LGPD continua sendo decisão do dono.
ROBOTS = "User-agent: *\nDisallow: /\n"

# Quanto de contexto vem de cada lado do trecho quando alguém abre o inteiro
# teor. Seis mil para cada lado é escolha apoiada em §2.2 e em nada mais: com a
# margem dos dois lados mais o trecho, a janela fica em torno de 13 KB, o que é
# a mesma ordem do que a página de resultados já carrega — e é a fatia da
# mediana de 33 KB que contém o parágrafo em volta. Está listado em §12 do plano
# como decisão do dono, porque quanto contexto uma leitura jurídica exige não é
# coisa que a medição responda.
MARGEM = 6000


def montar(app, estado) -> None:
    """Prega a interface num app que já tem a API. Chamado por `api.criar`."""
    templates = Jinja2Templates(directory=str(TEMPLATES))
    # Os módulos de apresentação viram globais do Jinja2 em vez de serem passados
    # em todo `render`: são funções puras sem estado, e repetir `ap=apresentacao`
    # em cada rota é como uma delas fica de fora e o template quebra só naquela
    # página.
    templates.env.globals["ap"] = apresentacao
    templates.env.globals["estado"] = estado

    app.mount("/estatico", StaticFiles(directory=str(ESTATICO)), name="estatico")
    app.include_router(_rotas(templates, estado))
    _erros_em_html(app, templates)


# Como cada código vira frase. O texto é do produto e não do protocolo: "404"
# não é uma resposta para quem não fala HTTP, e a promessa da fase é
# exatamente essa pessoa.
TITULOS = {
    400: "O endereço tem alguma coisa errada",
    404: "Isto não está aqui",
    422: "Um dos valores do endereço não serve",
    500: "Alguma coisa quebrou do nosso lado",
}


def _e_interface(caminho: str) -> bool:
    """Se este endereço é uma página, e não uma rota de JSON.

    Por caminho e não por `Accept`: a mesma escolha de §5 do plano. Um navegador
    manda `Accept: text/html` e um `curl` não, e fazer o formato do erro depender
    disso significaria que o erro que a pessoa vê e o erro que se reproduz na
    linha de comando são objetos diferentes.
    """
    return caminho == "/" or caminho == "/robots.txt" or "/ler" in caminho


def _erros_em_html(app, templates: Jinja2Templates) -> None:
    """404 e 400 viram página nas rotas de página, e continuam JSON nas de JSON.

    Sem isto, "o acórdão não existe" chega a quem clicou num link velho como
    `{"detail":"..."}` na tela — que é literalmente falar HTTP com quem a fase
    prometeu não obrigar a falar HTTP.
    """
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as ErroHTTP

    anterior_http = app.exception_handlers.get(ErroHTTP)
    anterior_validacao = app.exception_handlers.get(RequestValidationError)

    def pagina(request: Request, codigo: int, detalhe: str):
        return templates.TemplateResponse(
            request, "erro.html",
            {"codigo": codigo,
             "titulo": TITULOS.get(codigo, "Não deu"),
             "detalhe": detalhe},
            status_code=codigo)

    async def http(request: Request, exc):
        if _e_interface(request.url.path):
            return pagina(request, exc.status_code, str(exc.detail))
        return await anterior_http(request, exc)

    async def validacao(request: Request, exc):
        if _e_interface(request.url.path):
            # Os erros do Pydantic são uma lista de dicionários com `loc` e
            # `msg`. Na tela vira uma frase; o detalhe estruturado continua
            # inteiro na rota de JSON, para quem o usa como contrato.
            quais = ", ".join(
                str(e.get("loc", ["?"])[-1]) for e in exc.errors()) or "?"
            return pagina(request, 422,
                          f"O valor de `{quais}` no endereço não é aceito. "
                          "Volte e tente de novo pela própria página.")
        return await anterior_validacao(request, exc)

    app.add_exception_handler(ErroHTTP, http)
    app.add_exception_handler(RequestValidationError, validacao)


def _rotas(templates: Jinja2Templates, estado) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    def em_conexao(funcao):
        with estado.conectar() as conn:
            return funcao(conn)

    @router.get("/robots.txt", response_class=PlainTextResponse)
    def robots() -> str:
        return ROBOTS

    def _vocabulario():
        """Os valores dos filtros, ou `None` se o banco não respondeu.

        `None` faz o formulário cair para campos de texto em vez de a página
        cair — a mesma degradação declarada que a etapa 10 da Fase 2 aplicou ao
        modelo ausente. Uma tela de busca que se recusa a existir porque a
        contagem de colegiados falhou seria pior do que uma sem as listas.
        """
        try:
            return estado.vocabulario()
        except Exception:                         # noqa: BLE001
            return None

    @router.get("/", response_class=HTMLResponse)
    def busca(request: Request, p: Parametros = Depends(parametros_de_busca)):
        """A página inicial **é** a página de resultados, em outro estado.

        Separá-las duplicaria o formulário — e o formulário é o lugar onde a
        interface e a API combinam de aceitar as mesmas coisas.

        Três estados, e são os mesmos três de `GET /busca`: sem consulta e sem
        filtro, a tela inicial; com consulta, a busca híbrida; sem consulta e com
        filtro, a listagem por data de §9. A API responde 400 no primeiro porque
        um cliente que chamou sem nada errou; a tela não, porque é assim que
        alguém chega nela.
        """
        contexto = {"p": p, "resposta": None, "ordinais": {},
                    "vocab": _vocabulario()}
        if p.tem_consulta:
            # `destaque=True` fixo e não vindo da query string: uma tela sem
            # destaque não é uma opção que alguém queira, e deixá-la
            # configurável poria na URL um parâmetro que só serviria para
            # produzir uma página pior. Na API ele é opcional porque lá o
            # padrão tem de continuar sendo o da etapa 10.
            resposta = em_conexao(lambda conn: mod_busca.hibrida(
                conn, p.consulta, **p.com(destaque=True).argumentos(estado)))
            contexto["resposta"] = resposta
            contexto["ordinais"] = apresentacao.ordinais(resposta.itens)
        elif not p.filtros.vazio:
            contexto.update(_listagem(p))
            return templates.TemplateResponse(request, "listagem.html", contexto)
        return templates.TemplateResponse(request, "busca.html", contexto)

    def _listagem(p: Parametros) -> dict:
        """O caminho sem consulta de §9 — o mesmo que a API serve, com keyset."""
        try:
            cursor = p.cursor()
        except ParametroInvalido as exc:
            raise HTTPException(400, str(exc)) from exc
        sem_secao = p.filtros_da_listagem
        inicio = time.monotonic()

        def trabalho(conn):
            return (mod_filtros.contar_acordaos(conn, sem_secao),
                    mod_filtros.listar(conn, sem_secao, limite=p.tamanho,
                                       apos=cursor))

        total, acordaos = em_conexao(trabalho)
        proxima = None
        if len(acordaos) == p.tamanho and acordaos:
            data, ident = acordaos[-1].cursor
            proxima = f"{data.isoformat() if data else ''},{ident}"
        return {
            "total": total,
            # `Referencia` e não o `Acordao` cru: é o que `apresentacao` sabe
            # rotular, e é o que faz a ausência de link permanente (P-7) ser
            # tratada aqui do mesmo jeito que na lista de trechos.
            "acordaos": [mod_busca.Referencia(
                acordao_id=str(a.acordao_id), num=a.num_acordao,
                ano=a.ano_acordao, colegiado=a.colegiado, relator=a.relator,
                data_sessao=a.data_sessao, processo=a.processo,
                tipo_processo=a.tipo_processo, url_processo=a.url_processo)
                for a in acordaos],
            "proxima": proxima,
            "segundos": time.monotonic() - inicio,
            "aviso": ("`seção` é atributo de trecho e não se aplica a uma "
                      "listagem de acórdãos: ignorado" if p.filtros.secao
                      else None),
        }

    @router.get("/acordaos/{acordao_id}/ler", response_class=HTMLResponse)
    def ler_acordao(request: Request, acordao_id: str):
        """Os metadados do acórdão e as seções dele, com o tamanho de cada uma.

        O tamanho ao lado do nome da seção é P-4 aplicado um passo antes: quem
        vai clicar em "Relatório" merece saber que ele tem 743 mil caracteres
        **antes** de clicar, e não depois.
        """
        dados = _ou_404(lambda conn: mod_busca.acordao(
            conn, acordao_id, versao=estado.versao),
            f"acórdão {acordao_id} não encontrado")
        return templates.TemplateResponse(
            request, "acordao.html", {"dados": dados})

    @router.get("/acordaos/{acordao_id}/ler/{secao}", response_class=HTMLResponse)
    def ler_secao(
        request: Request, acordao_id: str, secao: str,
        chunk: str | None = Query(None, description="o trecho a localizar"),
        de_char: int | None = Query(None, ge=0),
        ate_char: int | None = Query(None, ge=0),
        margem: int = Query(MARGEM, ge=0),
        tudo: bool = Query(False, description="a seção inteira, com o tamanho "
                                              "já declarado na tela anterior"),
    ):
        """A janela do inteiro teor, com o trecho marcado dentro dela (P-4).

        Três formas de dizer o que se quer ver, em ordem de precedência:
        `tudo=1` traz a seção inteira; `de_char`/`ate_char` trazem o pedaço
        pedido — é o que os botões de ampliar usam; e `chunk=<id>` centra a
        janela no trecho, que é o caminho que vem da lista de resultados.

        Sem nenhum dos três, vem o começo da seção. É o caso de quem chegou pela
        página do acórdão, e ali não há trecho para centrar.
        """
        if chunk and de_char is None and ate_char is None and not tudo:
            posicao = _ou_404(lambda conn: mod_busca.posicao_do_chunk(
                conn, chunk, versao=estado.versao),
                f"o trecho {chunk} não existe na versão de chunking corrente")
            if (posicao["acordao_id"] != acordao_id
                    or posicao["secao"] != secao):
                # O trecho existe e é de outro lugar. Abrir a seção pedida no
                # começo esconderia o erro atrás de uma página plausível — e uma
                # página plausível com a âncora errada é o pior resultado que
                # esta interface pode produzir.
                raise HTTPException(
                    404, f"o trecho {chunk} não está nesta seção deste acórdão")
            de_char = max(0, posicao["char_inicio"] - margem)
            ate_char = posicao["char_fim"] + margem

        if tudo:
            de_char, ate_char = 0, None

        dados = _ou_404(lambda conn: mod_busca.secao(
            conn, acordao_id, secao, versao=estado.versao,
            de_char=de_char, ate_char=ate_char),
            f"o acórdão {acordao_id} não tem seção {secao}")
        cabecalho = _ou_404(lambda conn: mod_busca.acordao(
            conn, acordao_id, versao=estado.versao),
            f"acórdão {acordao_id} não encontrado")

        inicio = dados.get("de_char", 0)
        alvo = next((c for c in dados["chunks"] if c["chunk_id"] == chunk), None)
        return templates.TemplateResponse(request, "secao.html", {
            "dados": dados, "acordao": cabecalho["acordao"], "alvo": alvo,
            "inicio": inicio, "fim": inicio + len(dados["texto"]),
            "chunk": chunk, "margem": margem,
        })

    def _ou_404(trabalho, mensagem: str):
        try:
            dados = em_conexao(trabalho)
        except HTTPException:
            raise
        except Exception as exc:                  # noqa: BLE001
            # Um uuid malformado é erro de quem chamou, não do servidor — a
            # mesma leitura que `api.py` faz desde a etapa 10.
            raise HTTPException(400, f"id inválido: {exc}") from exc
        if dados is None:
            raise HTTPException(404, mensagem)
        return dados

    return router


__all__ = ["montar", "MARGEM", "ParametroInvalido"]

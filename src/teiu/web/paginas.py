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

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import busca as mod_busca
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


def _rotas(templates: Jinja2Templates, estado) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    def em_conexao(funcao):
        with estado.conectar() as conn:
            return funcao(conn)

    @router.get("/robots.txt", response_class=PlainTextResponse)
    def robots() -> str:
        return ROBOTS

    @router.get("/", response_class=HTMLResponse)
    def busca(request: Request, p: Parametros = Depends(parametros_de_busca)):
        """A página inicial **é** a página de resultados, em outro estado.

        Separá-las duplicaria o formulário — e o formulário é o lugar onde a
        interface e a API combinam de aceitar as mesmas coisas.
        """
        contexto = {"p": p, "resposta": None, "ordinais": {}}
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
        return templates.TemplateResponse(request, "busca.html", contexto)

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

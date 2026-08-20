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

from fastapi import APIRouter, Depends, Request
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

    return router


__all__ = ["montar", "ParametroInvalido"]

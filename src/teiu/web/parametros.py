"""A leitura da query string — uma só, para a API e para a interface (P-2).

Este módulo existe pelo mesmo motivo que [`filtros`](../filtros.py) existe: os
sete filtros de §9 escritos em quatro lugares é como três ficam certos e o
quarto passa a devolver outro recorte sem sintoma nenhum. Aqui o risco é mais
estreito e mais desagradável — **a interface e a API concordando em quase tudo**.
Um `recuperados` que vale 200 no JSON e 100 no HTML não daria erro em lugar
nenhum: daria duas respostas diferentes para a mesma pergunta, e o critério nº 6
da fase cairia sem sintoma.

A forma é uma dependência do FastAPI. `parametros_de_busca` tem a assinatura com
todos os `Query(...)` — defaults, limites e descrições —, e as duas rotas a
recebem por `Depends`. Consequência que importa: os limites (`ge`, `le`) e o
`/docs` gerado pelo OpenAPI passam a descrever exatamente o que a interface
aceita, porque é a mesma função.

**O que este módulo não faz:** não converte erro em HTTP. `cursor()` levanta
`ParametroInvalido`, e cada adaptador decide se isso vira um 400 em JSON ou uma
página de erro — que é a única diferença legítima entre os dois.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from fastapi import Query

from .. import busca as mod_busca
from .. import busca_vetorial, filtros as mod_filtros, fusao


class ParametroInvalido(ValueError):
    """Parâmetro que o FastAPI não pega e que o adaptador tem de traduzir."""


@dataclass(frozen=True)
class Parametros:
    """O que uma requisição de busca pediu, já normalizado.

    Congelado porque é entrada: uma rota que corrigisse `pagina` no meio do
    caminho faria a resposta declarar um número e ter usado outro — que é
    exatamente o tipo de divergência silenciosa que a etapa 10 encontrou três
    vezes na Fase 2.
    """

    consulta: str = ""
    filtros: mod_filtros.Filtros = mod_filtros.Filtros()
    pagina: int = 1
    tamanho: int = mod_busca.PAGINA
    recuperados: int = mod_busca.RECUPERADOS
    apos: str | None = None
    ef_search: int = busca_vetorial.EF_SEARCH
    pesos: tuple[float, float] = fusao.PESOS
    k_rrf: int = fusao.K_RRF
    # Fora por padrão na API e sempre ligado na interface — e é acréscimo, não
    # mudança: sem o parâmetro, a resposta JSON é campo a campo a da etapa 10.
    destaque: bool = False

    @property
    def tem_consulta(self) -> bool:
        """Há texto para buscar. Sem ele o caminho é a listagem por data de §9."""
        return bool(self.consulta.strip())

    @property
    def vazio(self) -> bool:
        """Nem consulta nem filtro — não há o que buscar, e não é erro de servidor."""
        return not self.tem_consulta and self.filtros.vazio

    def cursor(self) -> tuple | None:
        """O keyset da listagem sem consulta, `'AAAA-MM-DD,uuid'`.

        Data vazia é legítima: os 31 acórdãos sem `data_sessao` (§2.3) ordenam
        depois de todos os outros, e o cursor que os atravessa não tem data para
        carregar. O que não é legítimo é cursor sem id, porque aí a ordem deixa
        de ser total e a página seguinte pode repetir ou pular.
        """
        if not self.apos:
            return None
        parte_data, _, parte_id = self.apos.partition(",")
        if not parte_id.strip():
            raise ParametroInvalido("o cursor de `apos` é 'AAAA-MM-DD,uuid'")
        try:
            return (date.fromisoformat(parte_data) if parte_data.strip() else None,
                    parte_id.strip())
        except ValueError as exc:
            raise ParametroInvalido(f"cursor inválido: {exc}") from exc

    @property
    def filtros_da_listagem(self) -> mod_filtros.Filtros:
        """Os filtros sem `secao`, que é o que o caminho sem consulta aceita.

        `secao` é atributo de chunk e este caminho devolve acórdão. Filtrar por
        "tem algum chunk de VOTO" responderia outra pergunta — todos têm.
        """
        return mod_filtros.Filtros(
            de=self.filtros.de, ate=self.filtros.ate,
            colegiado=self.filtros.colegiado, relator=self.filtros.relator,
            processo=self.filtros.processo,
            tipo_processo=self.filtros.tipo_processo,
            tribunal=self.filtros.tribunal,
        )

    def argumentos(self, estado) -> dict:
        """Os `kwargs` de `busca.hibrida` — o outro lugar onde os dois adaptadores
        tinham como divergir, e agora não têm."""
        return {
            "embeddador": estado.embeddador,
            "filtros": self.filtros,
            "pagina": self.pagina,
            "tamanho": self.tamanho,
            "recuperados": self.recuperados,
            "versao": estado.versao,
            "variante": estado.variante,
            "ef_search": self.ef_search,
            "pesos": self.pesos,
            "k_rrf": self.k_rrf,
            "destaque": self.destaque,
        }

    def com(self, **mudancas) -> "Parametros":
        """Uma cópia com alguns campos trocados — é como a interface monta o link
        da página seguinte sem remontar a query string à mão."""
        from dataclasses import replace
        return replace(self, **mudancas)


def parametros_de_busca(
    q: str | None = Query(None, description="a consulta; sem ela, é a listagem "
                                            "por data de §9"),
    de: date | None = Query(None, description="data de sessão, inclusiva"),
    ate: date | None = Query(None, description="data de sessão, inclusiva"),
    colegiado: list[str] | None = Query(None),
    relator: str | None = Query(None, description="casa por trecho do nome"),
    processo: str | None = Query(None),
    tipo_processo: list[str] | None = Query(None),
    tribunal: str | None = Query(None),
    secao: list[str] | None = Query(None, description="só na busca com consulta"),
    pagina: int = Query(1, ge=1),
    tamanho: int = Query(mod_busca.PAGINA, ge=1, le=mod_busca.PAGINA_MAXIMA),
    recuperados: int = Query(mod_busca.RECUPERADOS, ge=1, le=1000),
    apos: str | None = Query(None, description="sem consulta: o cursor de keyset "
                                               "'AAAA-MM-DD,uuid'"),
    ef_search: int = Query(busca_vetorial.EF_SEARCH, ge=1),
    peso_lexical: float = Query(fusao.PESOS[0], ge=0),
    peso_vetorial: float = Query(fusao.PESOS[1], ge=0),
    k_rrf: int = Query(fusao.K_RRF, ge=1),
    destaque: bool = Query(False, description="acrescenta a cada item o trecho "
                                              "com os termos casados marcados"),
) -> Parametros:
    """A dependência que as duas rotas recebem. **O único lugar** que sabe o nome
    de um parâmetro de busca."""
    return Parametros(
        consulta=q or "",
        filtros=mod_filtros.Filtros(
            de=de, ate=ate, colegiado=colegiado or (), relator=relator,
            processo=processo, tipo_processo=tipo_processo or (),
            tribunal=tribunal, secao=secao or (),
        ),
        pagina=pagina, tamanho=tamanho, recuperados=recuperados, apos=apos,
        ef_search=ef_search, pesos=(peso_lexical, peso_vetorial), k_rrf=k_rrf,
        destaque=destaque,
    )

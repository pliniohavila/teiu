"""O que a tela mostra, em funções puras — Fase 3, P-11.

Nada aqui toca no banco, no FastAPI ou no Jinja2. São as decisões de
apresentação que a fase tomou, escritas como funções sobre os dataclasses de
[`busca`](../busca.py), e é por isso que §14 concentra os testes da interface
neste módulo: dá para provar que um acórdão sem `url_processo` não gera link sem
subir servidor nenhum.

Três dessas decisões vieram de medição e estão anotadas onde ficam:

* **a repetição, e não o agrupamento** (P-5, §2.4) — `ordinais`;
* **a ausência dita, e não escondida** (P-7, §2.3) — `ausencias`;
* **procedência e destaque são coisas separadas** (§2.5) — `procedencia`.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable, Sequence
from urllib.parse import urlencode

from ..busca import MARCA_FIM, MARCA_INICIO, Item, Referencia

# Como cada seção nativa do TCU se chama para quem não trabalha no tribunal. A
# tabela é de apresentação e fica aqui, não em `config.SECOES`: aquela lista é a
# ordem lógica do documento e é usada pela ingestão, que não deve mudar porque
# alguém achou um rótulo melhor.
NOMES_DE_SECAO = {
    "SUMARIO": "Sumário",
    "RELATORIO": "Relatório",
    "VOTO": "Voto",
    "DECLARACAOVOTO": "Declaração de voto",
    "VOTOCOMPLEMENTAR": "Voto complementar",
    "VOTOMINISTROREVISOR": "Voto do ministro revisor",
    "ACORDAO": "Acórdão",
    "DECISAO": "Decisão",
    "QUORUM": "Quórum",
}


def nome_da_secao(secao: str | None) -> str:
    return NOMES_DE_SECAO.get((secao or "").upper(), secao or "—")


def data_br(valor: date | None) -> str:
    """`None` vira vazio e não `01/01/1970`.

    Trinta e um acórdãos do corpus não têm `data_sessao` (§2.3). Um default
    silencioso ali seria uma data inventada dentro de uma âncora de JUR07, que é
    o único tipo de erro que este projeto não pode cometer.
    """
    return valor.strftime("%d/%m/%Y") if valor else ""


def rotulo(ref: Referencia) -> str:
    """"Acórdão 2619/2024" — a forma como o tribunal se refere ao próprio ato.

    O colegiado fica fora de propósito: ele aparece como campo ao lado, e
    grudá-lo aqui produziria a string pronta que `Referencia` existe para não
    produzir (ver o docstring dela).
    """
    if ref.num and ref.ano:
        return f"Acórdão {ref.num}/{ref.ano}"
    if ref.num:
        return f"Acórdão {ref.num}"
    return "Acórdão sem número"


def link_permanente(ref: Referencia) -> str | None:
    """A âncora de JUR07, ou `None` — nunca um `href` que não abre (P-7)."""
    url = (ref.url_processo or "").strip()
    return url or None


def ausencias(ref: Referencia) -> list[str]:
    """O que falta nesta âncora, em português, para a tela dizer em vez de omitir.

    São 185 acórdãos sem processo e 31 sem data em 102.303 (§2.3) — pouco o
    bastante para nunca aparecer num teste feito à mão, e frequente o bastante
    para aparecer em uso.
    """
    faltando = []
    if not (ref.processo or "").strip():
        faltando.append("sem número de processo no dado do TCU")
    if ref.data_sessao is None:
        faltando.append("sem data de sessão no dado do TCU")
    if not (ref.relator or "").strip():
        faltando.append("sem relator no dado do TCU")
    return faltando


def ordinais(itens: Sequence[Item]) -> dict[str, int]:
    """Qual é a n-ésima aparição do acórdão de cada item **nesta página** (P-5).

    O primeiro trecho de um acórdão recebe 1 e não é marcado na tela; do segundo
    em diante a marca aparece. É o que substitui o agrupamento que P-6 da Fase 2
    adiou: §2.4 mediu 16 acórdãos distintos em 20 itens de mediana, então a
    estrutura de grupo seria caixa em volta de item solitário em quase toda
    página — mas o máximo medido foi 7 trechos de um acórdão só, e esse caso
    precisava de resposta.
    """
    vistos: dict[str, int] = {}
    saida: dict[str, int] = {}
    for item in itens:
        chave = item.acordao.acordao_id
        vistos[chave] = vistos.get(chave, 0) + 1
        saida[item.chunk_id] = vistos[chave]
    return saida


def procedencia(item: Item) -> dict:
    """Por que este resultado apareceu, e em que posição de cada perna.

    Separado do destaque de propósito (§2.5): um trecho pode ter vindo só da
    perna vetorial e ainda assim conter o termo, e pode ter vindo da lexical e
    não mostrar marca porque o fragmento escolhido foi outro. Colapsar as duas
    coisas numa frase só é a mentira mais fácil desta fase.
    """
    if item.lexico and item.vetorial:
        resumo = "as duas pernas"
    elif item.lexico:
        resumo = "só a busca por termos"
    elif item.vetorial:
        resumo = "só a busca por semelhança"
    else:
        resumo = "—"
    return {
        "resumo": resumo,
        "rrf": item.rrf,
        "lexico": item.lexico,
        "vetorial": item.vetorial,
    }


# -------------------------------------------------------------- o destaque

def partes_do_destaque(item: Item) -> list[tuple[str, bool]]:
    """O trecho quebrado em pedaços `(texto, casou)` — P-3, §6 do plano.

    **Nenhum HTML é montado em Python.** A função devolve texto puro e um
    booleano; quem põe o `<mark>` é o template, que escapa cada pedaço pelo
    caminho normal do Jinja2. A alternativa — devolver uma string com `<mark>`
    já dentro e marcá-la `|safe` — obrigaria este módulo a escapar o texto do
    acórdão na mão, e o texto do acórdão é conteúdo de terceiro. Um `|safe` no
    lugar errado é a falha mais barata de cometer e a mais cara de encontrar.

    Sem destaque pedido (`destaque is None`), devolve o trecho literal inteiro
    como um pedaço não marcado — a tela não muda, e é o estado de quem chamou
    sem pedir marca.
    """
    texto = item.destaque if item.destaque is not None else item.trecho
    partes: list[tuple[str, bool]] = []
    for i, bloco in enumerate(texto.split(MARCA_INICIO)):
        if i == 0:
            if bloco:
                partes.append((bloco, False))
            continue
        casado, sep, resto = bloco.partition(MARCA_FIM)
        # Sem `MARCA_FIM` a marca ficou aberta — não deveria acontecer, e se
        # acontecer o texto tem de aparecer inteiro em vez de sumir. Perder
        # caractere de acórdão na tela quebraria a invariante 19 de propósito.
        partes.append((casado, bool(sep)))
        if resto:
            partes.append((resto, False))
    return partes or [("", False)]


def tem_marca(item: Item) -> bool:
    """Se algum termo casou **neste trecho**.

    Diferente de "veio da perna lexical", e §2.5 mediu a diferença: o destaque
    cobre 75% dos trechos de uma página e apenas 62,5% deles vieram da perna
    lexical, o que quer dizer que há trecho com o termo dentro que não estava no
    top-200 lexical. A tela precisa das duas frases separadas, porque juntá-las
    produziria a mentira mais fácil desta fase.
    """
    return item.destaque is not None and MARCA_INICIO in item.destaque


# --------------------------------------------------------------- a janela

def partes_da_janela(texto: str, inicio: int, char_inicio: int,
                     char_fim: int) -> list[tuple[str, bool]]:
    """A janela do inteiro teor quebrada em `(texto, é_o_trecho)` — P-4.

    Mesma disciplina de `partes_do_destaque`: texto puro e um booleano, o
    `<mark>` fica no template. Aqui não há analisador nenhum no meio — o recorte
    é aritmética sobre os offsets que a busca devolveu, e é exata por
    construção.

    O trecho pode estar parcialmente fora da janela (alguém encolheu a margem, ou
    pediu um pedaço à mão). Recortar em vez de errar é o que mantém a página
    funcionando na borda; o que ela **não** pode fazer é marcar o pedaço errado,
    e por isso o recorte é contra a janela e não contra o comprimento do trecho.
    """
    fim = inicio + len(texto)
    marca_ini = max(inicio, min(char_inicio, fim))
    marca_fim = max(marca_ini, min(char_fim, fim))
    antes = texto[:marca_ini - inicio]
    meio = texto[marca_ini - inicio:marca_fim - inicio]
    depois = texto[marca_fim - inicio:]
    return [(parte, marcado) for parte, marcado
            in ((antes, False), (meio, True), (depois, False)) if parte]


def em_caracteres(n: int) -> str:
    """"2.151.868 caracteres" — o tamanho escrito **antes** do clique (P-4, §7).

    Em caracteres e não em MB porque é o que o banco mede e o que a âncora de
    JUR07 conta: converter para bytes exigiria supor uma codificação e produzir
    um número aproximado onde há um exato. O ponto do rótulo é que ninguém peça
    2,1 milhões de caracteres sem saber que são 2,1 milhões.
    """
    return f"{n:,}".replace(",", ".") + " caracteres"


# ------------------------------------------------------------ os endereços

# Os parâmetros que a interface reescreve num link, com o valor que o
# `parametros_de_busca` usaria se eles não viessem. O que está no default **não
# entra na URL**: uma barra de endereço com dezesseis parâmetros iguais aos
# padrões é ilegível, e a URL da busca é para ser colada num e-mail.
def query(p, **mudancas) -> str:
    """A query string desta busca, com alguns campos trocados.

    Tem de fechar o ciclo com `parametros_de_busca`: o que sai daqui, relido por
    ela, precisa dar os mesmos `Parametros`. Sem isso a "próxima página" seria
    outra busca — e §14 tem teste de ida e volta exatamente por isso.
    """
    from .parametros import Parametros

    if mudancas:
        p = p.com(**mudancas)
    padrao = Parametros()
    partes: list[tuple[str, str]] = []

    if p.consulta.strip():
        partes.append(("q", p.consulta))
    f = p.filtros
    if f.de:
        partes.append(("de", f.de.isoformat()))
    if f.ate:
        partes.append(("ate", f.ate.isoformat()))
    for valor in f.colegiado:
        partes.append(("colegiado", valor))
    if f.relator:
        partes.append(("relator", f.relator))
    if f.processo:
        partes.append(("processo", f.processo))
    for valor in f.tipo_processo:
        partes.append(("tipo_processo", valor))
    if f.tribunal:
        partes.append(("tribunal", f.tribunal))
    for valor in f.secao:
        partes.append(("secao", valor))
    if p.pagina != padrao.pagina:
        partes.append(("pagina", str(p.pagina)))
    if p.tamanho != padrao.tamanho:
        partes.append(("tamanho", str(p.tamanho)))
    if p.recuperados != padrao.recuperados:
        partes.append(("recuperados", str(p.recuperados)))
    if p.apos:
        partes.append(("apos", p.apos))
    if p.ef_search != padrao.ef_search:
        partes.append(("ef_search", str(p.ef_search)))
    if p.pesos[0] != padrao.pesos[0]:
        partes.append(("peso_lexical", str(p.pesos[0])))
    if p.pesos[1] != padrao.pesos[1]:
        partes.append(("peso_vetorial", str(p.pesos[1])))
    if p.k_rrf != padrao.k_rrf:
        partes.append(("k_rrf", str(p.k_rrf)))
    return urlencode(partes)


def paginacao(pagina: int, paginas: int, janela: int = 2) -> list[int | None]:
    """Os números de página a mostrar, com `None` onde há salto.

    A busca híbrida pagina dentro do conjunto recuperado (P-10 da Fase 2), então
    `paginas` é pequeno — 10 com os padrões da fase. A janela existe para o caso
    de alguém pedir `tamanho=1`, que dá 200 páginas.
    """
    if paginas <= 1:
        return []
    marcados = {1, paginas} | {
        n for n in range(pagina - janela, pagina + janela + 1)
        if 1 <= n <= paginas
    }
    saida: list[int | None] = []
    anterior = 0
    for n in sorted(marcados):
        if anterior and n > anterior + 1:
            saida.append(None)
        saida.append(n)
        anterior = n
    return saida


def resumo_das_pernas(pernas: Iterable) -> list[dict]:
    """O rodapé de P-10: quanto cada perna custou nesta busca.

    Aparece em toda busca de propósito. §2.6 mediu p50 de 3,46 s e p95 de 7,70 s,
    e a etapa 10 da Fase 2 mediu que 78% disso é a perna lexical; deixar o número
    à vista mantém a pressão no lugar certo em vez de transformar a lentidão em
    sensação.
    """
    return [
        {"nome": {"lexical": "por termos", "vetorial": "por semelhança"}.get(
            p.nome, p.nome),
         "trechos": p.trechos, "segundos": p.segundos,
         "segundos_embedding": p.segundos_embedding}
        for p in pernas
    ]

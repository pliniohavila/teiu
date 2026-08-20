"""A interface web — Fase 3, §14.

Dois tipos de teste, e a divisão é a mesma das fases anteriores. O primeiro é
sobre [`apresentacao`](../src/teiu/web/apresentacao.py), que é função pura sobre
os dataclasses de `busca`: dá para provar que um acórdão sem `url_processo` não
gera link sem banco, sem servidor e sem navegador. O segundo é o teste que a
fase inteira existe para poder escrever — **a interface e a API concordam** —, e
esse precisa do corpus sintético, porque a única forma honesta de compará-las é
fazer as duas responderem à mesma pergunta sobre os mesmos dados.

O que este arquivo **não** prova é aparência. Não há teste de CSS, de layout nem
de "o botão está no lugar certo": isso não é verificável por comando, e um teste
que afirmasse verificá-lo estaria mentindo no lugar mais caro — a suíte que dá o
sinal verde.
"""

from __future__ import annotations

import re
import uuid
from datetime import date

import pytest

from teiu import busca as mod_busca

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("jinja2")

from teiu import api                                          # noqa: E402
from teiu.web import apresentacao as ap                       # noqa: E402
from teiu.web import parametros as par                        # noqa: E402

from test_busca import (MODELO, VERSAO, _corpus, _embeddar,   # noqa: E402,F401
                        _limpar, conn, embeddador)


def _ref(**kw):
    base = dict(acordao_id="a1", tribunal="TCU", num=2619, ano=2024,
                colegiado="Plenário", relator="JHONATAN DE JESUS",
                data_sessao=date(2024, 12, 4), processo="012.031/2026-7",
                tipo_processo="TC",
                url_processo="https://contas.tcu.gov.br/x")
    base.update(kw)
    return mod_busca.Referencia(**base)


def _item(chunk_id="c1", ref=None, **kw):
    base = dict(chunk_id=chunk_id, secao_id="s1", secao="VOTO", sequencia=12,
                char_inicio=100, char_fim=200, trecho="…",
                acordao=ref or _ref(), rrf=0.03,
                lexico=mod_busca.Posicao(3, 0.42),
                vetorial=mod_busca.Posicao(7, 0.81))
    base.update(kw)
    return mod_busca.Item(**base)


# --------------------------------------------- a apresentação, sem nada

def test_a_ausencia_do_link_permanente_e_dita_e_nao_inventada():
    """São 185 acórdãos sem `processo`/`url_processo` em 102.303 (§2.3) — pouco
    para aparecer num teste feito à mão, e frequente para aparecer em uso.

    O erro que este teste impede não é o `href` vazio: é ele apontar para uma
    página de erro do TCU, que aparece para quem lê como falha do tribunal
    quando é ausência no dado de origem.
    """
    completo = _ref()
    assert ap.link_permanente(completo) == "https://contas.tcu.gov.br/x"
    assert ap.ausencias(completo) == []

    sem = _ref(url_processo=None, processo=None)
    assert ap.link_permanente(sem) is None
    assert "sem número de processo no dado do TCU" in ap.ausencias(sem)

    assert ap.link_permanente(_ref(url_processo="   ")) is None, (
        "string em branco no banco não é link")


def test_data_ausente_nao_vira_data_inventada():
    """Trinta e um acórdãos não têm `data_sessao`, e um default silencioso
    poria uma data falsa dentro de uma âncora de JUR07."""
    assert ap.data_br(date(2024, 12, 4)) == "04/12/2024"
    assert ap.data_br(None) == ""
    assert "sem data de sessão no dado do TCU" in ap.ausencias(
        _ref(data_sessao=None))


def test_o_rotulo_do_acordao_sobrevive_a_numero_ausente():
    assert ap.rotulo(_ref()) == "Acórdão 2619/2024"
    assert ap.rotulo(_ref(ano=None)) == "Acórdão 2619"
    assert ap.rotulo(_ref(num=None, ano=None)) == "Acórdão sem número"


def test_a_repeticao_e_marcada_do_segundo_trecho_em_diante():
    """P-5, e é o que substitui o agrupamento que P-6 da Fase 2 adiou.

    §2.4 mediu 16 acórdãos distintos em 20 itens de mediana — o agrupamento
    seria caixa em volta de item solitário quase sempre. Mas o máximo medido foi
    7 trechos de um acórdão só, e é esse caso que a marca resolve.
    """
    x, y = _ref(acordao_id="x"), _ref(acordao_id="y")
    itens = [_item("c1", x), _item("c2", y), _item("c3", x), _item("c4", x)]
    assert ap.ordinais(itens) == {"c1": 1, "c2": 1, "c3": 2, "c4": 3}


def test_procedencia_distingue_as_tres_origens():
    """§2.5: a procedência é uma coisa e o destaque é outra. Este teste cuida da
    primeira — a segunda é da etapa 2."""
    assert ap.procedencia(_item()).get("resumo") == "as duas pernas"
    assert ap.procedencia(_item(vetorial=None))["resumo"] == "só a busca por termos"
    assert ap.procedencia(_item(lexico=None))["resumo"] == (
        "só a busca por semelhança")


def test_a_paginacao_marca_o_salto_e_some_quando_ha_uma_pagina_so():
    assert ap.paginacao(1, 1) == []
    assert ap.paginacao(1, 3) == [1, 2, 3]
    assert ap.paginacao(10, 40) == [1, None, 8, 9, 10, 11, 12, None, 40]


# ----------------------------------------------- o destaque (P-3, etapa 2)

def _marcado(texto: str) -> str:
    """O mesmo formato que o `ts_headline` devolve, sem precisar do Postgres."""
    return texto.replace("[", mod_busca.MARCA_INICIO).replace(
        "]", mod_busca.MARCA_FIM)


def test_o_destaque_quebrado_em_pedacos_remonta_o_trecho_literal():
    """A metade em Python da invariante 19: montar a tela não pode perder nem
    acrescentar caractere.

    A outra metade — que o `ts_headline` devolve o texto inteiro — é a checagem
    "destaque não altera o texto" de `./teiu verificar`. As duas juntas cobrem o
    caminho: banco → marcação → pedaços → tela.
    """
    trecho = "houve sobrepreco no contrato"
    item = _item(trecho=trecho, destaque=_marcado("houve [sobrepreco] no contrato"))
    partes = ap.partes_do_destaque(item)
    assert "".join(texto for texto, _ in partes) == trecho
    assert [texto for texto, casou in partes if casou] == ["sobrepreco"]


def test_marca_aberta_nao_engole_texto():
    """Não deveria acontecer, e se acontecer o texto tem de aparecer inteiro.

    Perder caractere de acórdão na tela quebraria a invariante 19 de propósito —
    e o modo de falha de um parser de marcação é justamente comer o resto da
    string quando o fechamento não vem.
    """
    item = _item(trecho="aberta sem fim",
                 destaque=mod_busca.MARCA_INICIO.join(["aberta ", "sem fim"]))
    assert "".join(t for t, _ in ap.partes_do_destaque(item)) == "aberta sem fim"


def test_sem_destaque_pedido_o_trecho_sai_inteiro_e_sem_marca():
    """Três estados distintos, e §2.5 mediu que o terceiro é um quarto da
    página: ninguém pediu marca; pediram e casou; pediram e não casou."""
    assert ap.partes_do_destaque(_item(destaque=None)) == [("…", False)]
    assert not ap.tem_marca(_item(destaque=None))
    assert not ap.tem_marca(_item(trecho="nada", destaque="nada")), (
        "pediu e não casou não é o mesmo que não pediu, mas também não é marca")
    assert ap.tem_marca(_item(trecho="x", destaque=_marcado("[x]")))


def test_o_destaque_marca_na_tela_e_nao_deixa_html_passar(cliente, conn):
    """O caminho inteiro de P-3, com o Postgres marcando de verdade.

    O `<b>` no corpus é o caso que o destaque poderia soltar: o texto é escapado
    **depois** de o banco marcar, e um marcador feito de `<` e `>` sairia
    escapado junto — ou, pior, o escape sairia depois da troca por `<mark>` e o
    HTML do acórdão passaria.
    """
    from test_busca import _acordao
    _acordao(conn, "Z", colegiado="Plenário Teste", data=date(2098, 6, 1),
             textos=["<b>sobrepreco</b> apurado em obra"])
    html = cliente.get("/", params={"q": "sobrepreco"}).text
    assert "<mark>sobrepreco</mark>" in html
    assert "<b>sobrepreco" not in html
    assert "&lt;b&gt;" in html


def test_a_api_so_devolve_destaque_a_pedido(cliente, conn):
    """§9 do plano: acréscimo compatível é a afirmação que mais fácil se quebra
    sem ninguém ver. Sem o parâmetro, a resposta é a da etapa 10 — campo a
    campo, e não "campo a campo se você ignorar um campo novo"."""
    _corpus(conn)
    sem = cliente.get("/busca", params={"q": "sobrepreco", "tamanho": 2}).json()
    com = cliente.get("/busca", params={"q": "sobrepreco", "tamanho": 2,
                                        "destaque": 1}).json()
    assert sem["itens"] and com["itens"]
    assert all("destaque" not in item for item in sem["itens"])
    assert all("destaque" in item for item in com["itens"])
    for a, b in zip(sem["itens"], com["itens"]):
        assert set(b) - set(a) == {"destaque"}
        assert b["destaque"].replace(mod_busca.MARCA_INICIO, "").replace(
            mod_busca.MARCA_FIM, "") == a["trecho"]


# ------------------------------------ a query string fecha o ciclo (P-2)

def _reler(query: str) -> par.Parametros:
    """A query string relida pela **mesma** função que a API usa."""
    from urllib.parse import parse_qs
    campos = parse_qs(query)
    um = lambda nome, conv=str: (            # noqa: E731
        conv(campos[nome][0]) if nome in campos else None)
    padrao = par.Parametros()
    return par.parametros_de_busca(
        q=um("q"), de=um("de", date.fromisoformat),
        ate=um("ate", date.fromisoformat),
        colegiado=campos.get("colegiado"), relator=um("relator"),
        processo=um("processo"), tipo_processo=campos.get("tipo_processo"),
        tribunal=um("tribunal"), secao=campos.get("secao"),
        pagina=um("pagina", int) or padrao.pagina,
        tamanho=um("tamanho", int) or padrao.tamanho,
        recuperados=um("recuperados", int) or padrao.recuperados,
        apos=um("apos"),
        ef_search=um("ef_search", int) or padrao.ef_search,
        peso_lexical=(um("peso_lexical", float) if "peso_lexical" in campos
                      else padrao.pesos[0]),
        peso_vetorial=(um("peso_vetorial", float) if "peso_vetorial" in campos
                       else padrao.pesos[1]),
        k_rrf=um("k_rrf", int) or padrao.k_rrf,
    )


def test_o_link_da_proxima_pagina_e_a_mesma_busca():
    """Se a ida e volta não fechar, "próxima página" é outra busca — e a página
    2 deixaria de ser a continuação da mesma ordem, que é justamente o que a
    etapa 10 da Fase 2 provou para o JSON."""
    p = par.parametros_de_busca(
        q="sobrepreço em obra", de=date(2024, 1, 1), ate=None,
        colegiado=["Plenário", "Primeira Câmara"], relator="VITAL",
        processo=None, tipo_processo=None, tribunal=None, secao=["VOTO"],
        pagina=1, tamanho=20, recuperados=200, apos=None,
        ef_search=1000, peso_lexical=1.0, peso_vetorial=1.0, k_rrf=200)
    volta = _reler(ap.query(p, pagina=3))
    assert volta == p.com(pagina=3)


def test_a_query_string_nao_carrega_o_que_e_padrao():
    """A URL da busca é para ser colada num e-mail. Dezesseis parâmetros iguais
    aos defaults tornam isso pior sem tornar nada mais correto."""
    query = ap.query(par.parametros_de_busca(
        q="teste", de=None, ate=None, colegiado=None, relator=None,
        processo=None, tipo_processo=None, tribunal=None, secao=None,
        pagina=1, tamanho=20, recuperados=200, apos=None, ef_search=1000,
        peso_lexical=1.0, peso_vetorial=1.0, k_rrf=200))
    assert query == "q=teste"


# ----------------------------------------- a interface, contra o banco

@pytest.fixture
def cliente(conn):
    """O mesmo app que `test_api` monta, com a interface ligada."""
    from contextlib import contextmanager
    from starlette.testclient import TestClient

    @contextmanager
    def conectar():
        try:
            yield conn
        except Exception:
            conn.rollback()
            raise

    estado = api.Estado(versao=VERSAO, conectar=conectar)
    return TestClient(api.criar(estado, carregar_modelo=False))


def _ids_do_html(html: str) -> list[str]:
    """Os acórdãos da página, na ordem em que aparecem.

    Casa pelo rótulo e pelos offsets em vez de por um `data-chunk-id` escondido
    no HTML: o teste tem de comparar **o que a página mostra**, e um atributo que
    só existe para o teste ler pode estar certo com a tela errada.
    """
    return re.findall(r'chars (\d+)–(\d+) da seção', html)


def test_a_interface_e_a_api_devolvem_a_mesma_pagina(cliente, conn):
    """O critério de pronto nº 6 da fase, e o teste que impede P-2 de virar
    promessa.

    A comparação é por offset e não por `chunk_id` porque offset é o que a tela
    mostra: se um dia a página passar a exibir outra coisa, este teste falha —
    que é o comportamento certo, porque "a interface mostra o que a API devolve"
    deixou de ser verdade.
    """
    _corpus(conn)
    html = cliente.get("/", params={"q": "sobrepreco", "tamanho": 3}).text
    dados = cliente.get("/busca", params={"q": "sobrepreco", "tamanho": 3}).json()

    do_json = [(str(i["char_inicio"]), str(i["char_fim"])) for i in dados["itens"]]
    assert _ids_do_html(html) == do_json
    assert do_json, "corpus vazio faria este teste passar sem comparar nada"


def test_a_pagina_2_da_interface_continua_a_ordem_da_1(cliente, conn):
    _corpus(conn)
    def pagina(n):
        return _ids_do_html(
            cliente.get("/", params={"q": "sobrepreco", "tamanho": 2,
                                     "pagina": n}).text)
    assert pagina(1) and pagina(2)
    assert not set(pagina(1)) & set(pagina(2))


def test_sem_consulta_a_pagina_inicial_nao_busca(cliente):
    """A página inicial e a de resultados são a mesma em dois estados (§5), e o
    estado sem consulta não pode disparar uma busca de 3,5 s por engano."""
    html = cliente.get("/").text
    # `contagem` e `resultado` só existem quando alguma coisa foi buscada: a
    # primeira é o "N trechos em M acórdãos", a segunda é o cartão de cada item.
    assert 'class="contagem"' not in html
    assert 'class="resultado"' not in html
    assert "costuma levar de 3 a 8 segundos" in html


def test_o_html_do_corpus_e_escapado(cliente, conn):
    """O acórdão é texto de terceiro renderizado numa página nossa.

    O corpus vem de HTML limpo na Fase 1, então uma tag sobrevivente é
    improvável — e "improvável" não é a garantia que se quer num campo que vai
    parar dentro de um `<blockquote>`.
    """
    from test_busca import _acordao
    _acordao(conn, "X", colegiado="Plenário Teste", data=date(2098, 6, 1),
             textos=["<script>alert('sobrepreco')</script> sobrepreco"])
    html = cliente.get("/", params={"q": "sobrepreco"}).text
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html


# ---------------------------- os filtros e o caminho sem consulta (etapa 4)

def test_o_filtro_sem_consulta_cai_na_listagem_por_data(cliente, conn):
    """§9 da Fase 2 na tela: filtrou e não escreveu nada, é a lista de acórdãos.

    Forma própria e não a lista de trechos com campos em branco — sem consulta
    nada casou em lugar nenhum, e inventar `char_inicio` para um item sem trecho
    diria que a busca respondeu quando ela nem rodou.
    """
    _corpus(conn)
    html = cliente.get("/", params={"colegiado": "Camara Teste"}).text
    assert "acórdãos no recorte" in html or "acórdão no recorte" in html
    assert "próximos" in html or 'class="resultado"' in html
    assert "da seção</span>" not in html, (
        "listagem não tem offset porque não tem trecho")


def test_a_secao_e_ignorada_na_listagem_e_a_tela_diz(cliente, conn):
    """O mesmo aviso que a API dá desde a etapa 10, e pelo mesmo motivo: `secao`
    é atributo de trecho, e "tem algum chunk de VOTO" é verdade para todos."""
    _corpus(conn)
    html = cliente.get("/", params={"colegiado": "Camara Teste",
                                    "secao": "VOTO"}).text
    assert "não se aplica a uma listagem de acórdãos" in html


def test_o_formulario_traz_o_vocabulario_com_a_contagem(cliente, conn):
    """P-6: "Plenário (13.434)" responde antes do clique a pergunta que o clique
    faria — e o valor vem do corpus, não de uma lista escrita à mão."""
    _corpus(conn)
    html = cliente.get("/").text
    assert '<select name="relator">' in html
    assert "FULANO DE TAL" in html and "SICRANO DE TAL" in html
    assert 'name="colegiado" value="Plenário Teste"' in html
    # `tribunal` tem um valor só (§2.7): um filtro que não recorta nada não
    # ocupa espaço na tela, mesmo continuando na API.
    assert 'name="tribunal"' not in html


def test_o_filtro_aplicado_volta_marcado_no_formulario(cliente, conn):
    """Sem isso, aplicar um filtro e paginar limparia a tela do recorte que
    ainda está valendo — a pessoa veria o resultado de um filtro que o
    formulário diz não estar aplicado."""
    _corpus(conn)
    html = cliente.get("/", params={"q": "sobrepreco",
                                    "colegiado": "Camara Teste"}).text
    assert 'value="Camara Teste" checked>' in html
    assert 'value="Plenário Teste" checked>' not in html
    assert '<details class="filtros" open>' in html, (
        "com filtro aplicado o bloco abre sozinho")


def test_a_tela_funciona_sem_javascript(cliente, conn):
    """P-9: buscar, filtrar, paginar e ler são navegações comuns.

    O teste não roda JavaScript nenhum — o `TestClient` não tem motor de JS —, e
    é justamente isso que o torna a prova: tudo que ele consegue exercitar é o
    caminho sem JS. Se algum passo dependesse do HTMX, ele falharia aqui.
    """
    _corpus(conn)
    assert cliente.get("/", params={"q": "sobrepreco"}).status_code == 200
    assert cliente.get("/", params={"q": "sobrepreco", "pagina": 2,
                                    "tamanho": 2}).status_code == 200
    assert cliente.get("/", params={"colegiado": "Camara Teste"}).status_code == 200
    assert cliente.get("/estatico/htmx.min.js").status_code == 200, (
        "vendorizado, e não de CDN")


def test_o_erro_e_pagina_na_tela_e_json_na_api(cliente):
    """"Produto utilizável por quem não fala HTTP" inclui o dia em que dá
    errado. `{"detail":"..."}` na tela é literalmente falar HTTP com quem a fase
    prometeu não obrigar a falar HTTP.

    E o contrário também: a rota de JSON continua devolvendo JSON, porque quem a
    consome trata o corpo do erro como contrato.
    """
    vazio = "00000000-0000-0000-0000-000000000000"
    for endereco, codigo in ((f"/acordaos/{vazio}/ler", 404),
                             ("/acordaos/nao-e-uuid/ler", 400),
                             ("/?pagina=0", 422)):
        resposta = cliente.get(endereco)
        assert resposta.status_code == codigo
        assert "<html" in resposta.text, endereco
        assert "voltar para a busca" in resposta.text

    for endereco, codigo in ((f"/acordaos/{vazio}", 404),
                             ("/busca?q=x&pagina=0", 422)):
        resposta = cliente.get(endereco)
        assert resposta.status_code == codigo
        assert "<html" not in resposta.text, endereco
        assert resposta.json(), "o corpo estruturado continua sendo o contrato"


def test_a_interface_nao_e_indexavel(cliente):
    """P-8: expor por engano e ser indexado são acidentes diferentes, e só o
    segundo é irreversível."""
    robots = cliente.get("/robots.txt")
    assert robots.status_code == 200
    assert "Disallow: /" in robots.text
    assert 'name="robots" content="noindex' in cliente.get("/").text


# ------------------------------------ o inteiro teor em janela (etapa 3)

def test_a_janela_marca_o_trecho_e_recorta_nas_bordas():
    """P-4, a metade pura: o recorte é aritmética sobre os offsets.

    A borda importa porque ela existe em uso: encolher a margem até o limite, ou
    pedir um pedaço à mão, põe o trecho parcialmente fora da janela. Recortar
    mantém a página funcionando; marcar o pedaço errado seria pior que não
    marcar nada, porque uma âncora errada aponta para um lugar que existe.
    """
    assert ap.partes_da_janela("abcdefghij", 100, 103, 106) == [
        ("abc", False), ("def", True), ("ghij", False)]
    assert ap.partes_da_janela("abcdefghij", 100, 90, 105) == [
        ("abcde", True), ("fghij", False)], "trecho começando antes da janela"
    assert ap.partes_da_janela("abcdefghij", 100, 108, 130) == [
        ("abcdefgh", False), ("ij", True)], "trecho terminando depois"
    assert "".join(t for t, _ in ap.partes_da_janela("abcdefghij", 100, 103, 106)
                   ) == "abcdefghij", "a janela inteira aparece"


def test_o_tamanho_e_dito_em_caracteres_e_nao_estimado_em_bytes():
    """§7: converter para MB exigiria supor uma codificação e produzir um número
    aproximado onde o banco tem um exato."""
    assert ap.em_caracteres(2151868) == "2.151.868 caracteres"


def test_a_janela_encolhe_o_texto_e_a_lista_de_chunks(conn):
    """A etapa 3 mediu que §10 da Fase 2 errou por seção o que acertou por
    chunk: a pior do corpus tem 1.639 trechos, e a lista deles pesava 190 KB
    contra 41 KB de texto."""
    from teiu import busca
    from test_busca import _acordao
    acordao_id, chunks = _acordao(
        conn, "J", colegiado="Plenário Teste", data=date(2098, 6, 1),
        textos=[f"parte {i} do relatorio " + "x" * 200 for i in range(12)])

    inteira = busca.secao(conn, acordao_id, "VOTO", versao=VERSAO)
    assert inteira["texto"] and len(inteira["chunks"]) == 12
    assert "de_char" not in inteira, (
        "sem janela, a resposta é campo a campo a da etapa 10")

    janela = busca.secao(conn, acordao_id, "VOTO", versao=VERSAO,
                         de_char=0, ate_char=400)
    assert janela["texto"] == inteira["texto"][:400]
    assert janela["n_chars"] == inteira["n_chars"]
    assert janela["completa"] is False
    assert janela["chunks_na_secao"] == 12
    assert 0 < len(janela["chunks"]) < 12, "a lista acompanha a janela"
    assert all(c["char_inicio"] <= 400 for c in janela["chunks"])


def test_a_janela_fora_dos_limites_e_recortada_e_nao_erro(conn):
    """Pedir além do fim é o botão "mais 20 mil" na última tela. Responder 400
    ali transformaria o fim do documento em falha de quem clicou."""
    from teiu import busca
    from test_busca import _acordao
    acordao_id, _ = _acordao(conn, "K", colegiado="Plenário Teste",
                             data=date(2098, 6, 1), textos=["curto"])
    fora = busca.secao(conn, acordao_id, "VOTO", versao=VERSAO,
                       de_char=99999, ate_char=999999)
    assert fora is not None and fora["texto"] == ""
    assert fora["de_char"] == fora["ate_char"] == fora["n_chars"]


def test_a_leitura_centra_no_trecho_e_recusa_trecho_de_outro_lugar(cliente, conn):
    """O caminho da lista de resultados até o documento, e a recusa que o
    protege: um trecho de outra seção abriria uma página plausível com a âncora
    errada, que é o pior resultado que esta interface pode produzir."""
    from test_busca import _acordao
    acordao_id, chunks = _acordao(
        conn, "L", colegiado="Plenário Teste", data=date(2098, 6, 1),
        textos=["primeiro trecho sobre sobrepreco",
                "segundo trecho sobre outra coisa"])
    alvo = str(chunks[1])
    html = cliente.get(f"/acordaos/{acordao_id}/ler/VOTO",
                       params={"chunk": alvo}).text
    assert '<mark class="alvo">segundo trecho sobre outra coisa</mark>' in html

    outro, _ = _acordao(conn, "M", colegiado="Plenário Teste",
                        data=date(2098, 6, 1), textos=["de outro acórdão"])
    resposta = cliente.get(f"/acordaos/{outro}/ler/VOTO", params={"chunk": alvo})
    assert resposta.status_code == 404


def test_a_pagina_do_acordao_declara_o_tamanho_antes_do_clique(cliente, conn):
    """P-4 um passo antes: quem vai clicar em "Relatório" merece saber que ele
    tem 743 mil caracteres antes de clicar."""
    from test_busca import _acordao
    acordao_id, _ = _acordao(conn, "N", colegiado="Plenário Teste",
                             data=date(2098, 6, 1), textos=["um texto qualquer"])
    html = cliente.get(f"/acordaos/{acordao_id}/ler").text
    assert "caracteres" in html
    assert f"/acordaos/{acordao_id}/ler/VOTO" in html


def test_o_vocabulario_vem_do_corpus_e_e_calculado_uma_vez(cliente, conn):
    """P-6: um valor novo no corpus aparece sem editar código. Uma lista escrita
    à mão passaria a mentir no dia em que o recorte mudasse — e mentiria em
    silêncio, porque filtro por valor inexistente devolve zero, não erro."""
    _corpus(conn)
    dados = cliente.get("/vocabulario").json()
    colegiados = {v["valor"] for v in dados["colegiado"]}
    assert {"Plenário Teste", "Camara Teste"} <= colegiados
    assert all("acordaos" in v for v in dados["colegiado"])
    assert dados["colegiado_truncado"] is False
    # `secao` conta trechos e não acórdãos: misturar as duas contagens numa
    # coluna faria o mesmo número querer dizer coisas diferentes na tela.
    assert all("trechos" in v for v in dados["secao"])


def test_a_ausencia_aparece_na_tela_e_nao_so_no_modulo(cliente, conn):
    """O caminho inteiro de P-7: banco sem `url_processo` → nada de `href`."""
    from test_busca import _acordao
    acordao_id, _ = _acordao(
        conn, "Y", colegiado="Plenário Teste", data=date(2098, 6, 1),
        textos=["sobrepreco sem processo nenhum"])
    with conn.cursor() as cur:
        cur.execute("UPDATE acordaos SET url_processo = NULL, processo = NULL"
                    " WHERE id = %s", (acordao_id,))
    conn.commit()
    html = cliente.get("/", params={"q": "sobrepreco"}).text
    assert "sem link permanente" in html
    assert "sem número de processo no dado do TCU" in html

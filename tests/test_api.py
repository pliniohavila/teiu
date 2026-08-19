"""O contrato da API — §13, etapa 10.

O que este arquivo prova é **forma**, não recuperação: que todo campo da âncora
de JUR07 chega ao JSON, que os dois modos de `/busca` se distinguem, e que a
falta da perna vetorial aparece na resposta em vez de sumir. O que a busca acha
é assunto de [`test_busca`](test_busca.py) e da avaliação.

A serialização é testada **sem servidor** onde dá: `item_json` e companhia são
funções puras sobre os dataclasses de `busca`, e um teste que precisasse subir
FastAPI para conferir o nome de um campo estaria medindo o framework. O
`TestClient` entra só onde a pergunta é de HTTP — código de status, query
string, 404.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from teiu import busca as mod_busca
from teiu import filtros as mod_filtros

fastapi = pytest.importorskip("fastapi")
from teiu import api                                          # noqa: E402

# Reusa o corpus sintético e as fixtures de test_busca: o contrato da API é
# sobre os mesmos dados, e montar um segundo corpus com outros valores tornaria
# as duas famílias de teste incomparáveis quando uma quebrasse.
from test_busca import (MODELO, VERSAO, _corpus, _embeddar,   # noqa: E402,F401
                        _limpar, conn, embeddador)


# ------------------------------------------------- a forma, sem servidor

def _item():
    return mod_busca.Item(
        chunk_id="c1", secao_id="s1", secao="VOTO", sequencia=12,
        char_inicio=18234, char_fim=19901, trecho="…",
        acordao=mod_busca.Referencia(
            acordao_id="a1", tribunal="TCU", num=2619, ano=2024,
            colegiado="Plenário", relator="JHONATAN DE JESUS",
            data_sessao=date(2024, 12, 4), processo="012.031/2026-7",
            tipo_processo="TC", url_processo="https://contas.tcu.gov.br/x"),
        rrf=0.0312,
        lexico=mod_busca.Posicao(3, 0.42),
        vetorial=mod_busca.Posicao(7, 0.81),
    )


def test_o_item_tem_todos_os_campos_da_ancora_de_jur07():
    """A lista é a de §10, campo a campo. Um campo que some daqui some da
    citação — e uma citação incompleta é a única forma de erro que este projeto
    não pode ter."""
    dados = api.item_json(_item())
    assert set(dados) == {"chunk_id", "secao_id", "secao", "sequencia",
                          "char_inicio", "char_fim", "trecho", "acordao",
                          "escore"}
    assert set(dados["acordao"]) == {
        "acordao_id", "tribunal", "num", "ano", "colegiado", "relator",
        "data_sessao", "processo", "tipo_processo", "url_processo"}
    assert dados["acordao"]["data_sessao"] == "2024-12-04"
    assert dados["escore"]["rrf"] == 0.0312
    assert dados["escore"]["lexico"] == {"posicao": 3, "ts_rank_cd": 0.42}
    assert dados["escore"]["vetorial"] == {"posicao": 7, "cosseno": 0.81}


def test_perna_ausente_vira_null_e_nao_some():
    """`null` é informação: quer dizer que aquela perna não trouxe este chunk,
    que é diferente de tê-lo trazido com escore baixo."""
    from dataclasses import replace
    dados = api.item_json(replace(_item(), vetorial=None))
    assert dados["escore"]["vetorial"] is None
    assert dados["escore"]["lexico"] is not None


def test_a_resposta_declara_o_teto_da_paginacao():
    """P-10 em três campos: quanto veio, qual era o limite, e se bateu nele."""
    resposta = mod_busca.Resposta(
        recuperados=375, teto=200, paginas=19,
        pernas=[mod_busca.Perna("lexical", trechos=200)],
        filtros=mod_filtros.Filtros())
    dados = api.resposta_json(resposta)
    assert dados["modo"] == "hibrida"
    assert (dados["recuperados"], dados["teto"], dados["no_teto"]) == (375, 200, True)
    assert dados["fusao"]["k"] and set(dados["fusao"]["pesos"]) == {
        "lexical", "vetorial"}


def test_o_eco_dos_filtros_traz_os_sete_e_a_descricao():
    dados = api.filtros_json(mod_filtros.Filtros(
        de=date(2026, 1, 1), colegiado=("Plenário",), secao=("VOTO",)))
    assert set(dados) == {"de", "ate", "colegiado", "relator", "processo",
                          "tipo_processo", "tribunal", "secao", "descricao"}
    assert dados["de"] == "2026-01-01"
    assert "Plenário" in dados["descricao"]


# ------------------------------------------------------------ sobre HTTP

@pytest.fixture
def cliente(conn):
    """Um app apontado para a conexão do teste, sem carregar modelo nenhum.

    A conexão é a mesma do fixture porque o corpus sintético vive numa
    transação que só ela enxerga até o commit — e porque abrir uma segunda
    conexão faria o teste depender da ordem de commit em vez de do código.
    """
    from contextlib import contextmanager
    from starlette.testclient import TestClient

    @contextmanager
    def conectar():
        """Roda o `rollback` que o gerenciador de contexto do psycopg roda.

        Sem ele, o teste do uuid torto deixaria a transação abortada e os
        seguintes falhariam por arrasto — o que diria "a API quebrou" quando o
        que aconteceu foi um fixture não fazer o que a conexão de verdade faz.
        Em produção cada requisição abre e fecha a sua, e o `with` do psycopg já
        desfaz a transação ao sair por exceção.
        """
        try:
            yield conn
        except Exception:
            conn.rollback()
            raise

    estado = api.Estado(versao=VERSAO, conectar=conectar)
    return TestClient(api.criar(estado, carregar_modelo=False))


def test_busca_devolve_a_pagina_e_declara_a_perna_que_faltou(cliente, conn):
    _corpus(conn)
    dados = cliente.get("/busca", params={"q": "sobrepreco", "tamanho": 2}).json()
    assert dados["modo"] == "hibrida"
    assert len(dados["itens"]) == 2
    assert [p["nome"] for p in dados["pernas"]] == ["lexical"]
    assert dados["aviso"]
    assert dados["itens"][0]["escore"]["vetorial"] is None


def test_pagina_2_nao_repete_a_1_sobre_http(cliente, conn):
    _corpus(conn)
    def ids(pagina):
        return [i["chunk_id"] for i in cliente.get(
            "/busca", params={"q": "sobrepreco", "tamanho": 2,
                              "pagina": pagina}).json()["itens"]]
    assert not set(ids(1)) & set(ids(2))


def test_sem_consulta_e_com_filtro_cai_na_listagem_por_data(cliente, conn):
    """Os dois caminhos de §9 têm formas diferentes de propósito: sem consulta
    não há trecho, e devolver `char_inicio` inventado quebraria JUR07."""
    _corpus(conn)
    dados = cliente.get("/busca", params={"colegiado": "Camara Teste"}).json()
    assert dados["modo"] == "listagem"
    assert dados["total"] == 2
    assert "acordao" in dados["itens"][0] and "trecho" not in dados["itens"][0]
    assert "keyset" in dados["ordem"]


def test_a_listagem_pagina_por_keyset(cliente, conn):
    _corpus(conn)
    primeira = cliente.get("/busca", params={"relator": "DE TAL",
                                             "tamanho": 1}).json()
    assert primeira["proxima_pagina"]
    segunda = cliente.get("/busca", params={"relator": "DE TAL", "tamanho": 1,
                                            "apos": primeira["proxima_pagina"]}).json()
    assert (primeira["itens"][0]["acordao"]["acordao_id"]
            != segunda["itens"][0]["acordao"]["acordao_id"])


def test_secao_na_listagem_e_ignorada_e_a_resposta_diz(cliente, conn):
    """Filtrar acórdão por 'tem algum chunk de VOTO' responderia outra pergunta
    — todos têm. Ignorar calado seria pior que ignorar dizendo."""
    _corpus(conn)
    dados = cliente.get("/busca", params={"relator": "DE TAL",
                                          "secao": "VOTO"}).json()
    assert dados["modo"] == "listagem" and dados["total"] == 3
    assert "secao" in dados["aviso"]


def test_sem_consulta_e_sem_filtro_e_400(cliente):
    assert cliente.get("/busca").status_code == 400


def test_acordao_e_secao_devolvem_a_ancora_e_o_inteiro_teor(cliente, conn):
    (a, _, _), _ = _corpus(conn)
    dados = cliente.get(f"/acordaos/{a}").json()
    assert dados["acordao"]["num"] == 7777
    assert [s["secao"] for s in dados["secoes"]] == ["VOTO"]
    inteiro = cliente.get(f"/acordaos/{a}/secoes/VOTO").json()
    assert inteiro["n_chars"] == len(inteiro["texto"])
    assert len(inteiro["chunks"]) == 3


def test_acordao_inexistente_e_404_e_id_torto_e_400(cliente):
    assert cliente.get(f"/acordaos/{uuid.uuid4()}").status_code == 404
    assert cliente.get("/acordaos/nao-e-uuid").status_code == 400


def test_saude_responde_e_lista_os_problemas(cliente):
    dados = cliente.get("/saude").json()
    assert dados["banco"] is True
    assert dados["versao_chunking"] == VERSAO
    assert any("embedding" in p for p in dados["problemas"])
    assert dados["ok"] is False

"""Testes da perna vetorial — §7 do plano, etapa 6.

O que dá para provar sem banco e sem modelo: as regras de borda que custam
recall em silêncio (o piso do `ef_search`, a dimensão do vetor contra a da
tabela, o nome do modelo que entra em SQL como literal) e a simetria com a perna
lexical, que é o que permite as duas serem medidas pelo mesmo código.
"""

from __future__ import annotations

import pytest

from teiu import busca_vetorial
from teiu.busca_lexical import Trecho
from teiu.busca_vetorial import Busca, Configuracao


class ConexaoFalsa:
    """O suficiente para ver que SQL saiu, e com quais parâmetros."""

    def __init__(self, linhas=()):
        self.linhas = list(linhas)
        self.executadas: list[tuple] = []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, parametros=None):
        self.executadas.append((sql, parametros))

    def fetchall(self):
        return self.linhas

    def fetchone(self):
        return (None,)


def _vetor(dimensao: int = 384) -> list[float]:
    return [0.1] * dimensao


# ------------------------------------------------------------ regras de borda

def test_ef_search_nunca_fica_abaixo_do_k():
    """Um `ef_search` menor que o `k` pedido não é uma configuração mais rápida:
    é uma busca que não tem como devolver o que foi perguntado. A avaliação lê
    300 trechos, e o padrão do pgvector é 40."""
    conexao = ConexaoFalsa()
    busca = busca_vetorial.buscar(
        conexao, vetor=_vetor(), k=300, ef_search=40, versao="c2-a1800-s1",
        modelo="intfloat/multilingual-e5-small",
    )
    assert busca.ef_search == 300
    definidos = [p for sql, p in conexao.executadas if "set_config" in sql]
    assert definidos and definidos[0] == ("300",)


def test_ef_search_maior_que_o_k_e_respeitado():
    conexao = ConexaoFalsa()
    busca = busca_vetorial.buscar(
        conexao, vetor=_vetor(), k=20, ef_search=200, versao="v",
        modelo="intfloat/multilingual-e5-small",
    )
    assert busca.ef_search == 200


def test_ef_search_nao_passa_do_teto_do_pgvector():
    conexao = ConexaoFalsa()
    busca = busca_vetorial.buscar(
        conexao, vetor=_vetor(), k=20, ef_search=99_999, versao="v",
        modelo="intfloat/multilingual-e5-small",
    )
    assert busca.ef_search == busca_vetorial.EF_SEARCH_MAXIMO


def test_modelo_desconhecido_nao_chega_a_montar_sql():
    """O nome do modelo entra no `WHERE` como literal, para que o Postgres prove
    o predicado do índice parcial. Literal significa que ele não pode vir de
    fora — e a porta é `embedding.MODELOS`."""
    conexao = ConexaoFalsa()
    with pytest.raises(ValueError, match="desconhecido"):
        busca_vetorial.buscar(conexao, vetor=_vetor(), modelo="'; DROP TABLE --")
    assert conexao.executadas == []


def test_vetor_de_outra_dimensao_e_erro_e_nao_um_cast_no_banco():
    """768 dimensões numa coluna de 384 daria erro do Postgres, longe da causa —
    e no meio de uma rodada de avaliação de milhares de consultas."""
    conexao = ConexaoFalsa()
    with pytest.raises(ValueError, match="768|dimensões"):
        busca_vetorial.buscar(
            conexao, vetor=_vetor(768), versao="v",
            modelo="intfloat/multilingual-e5-small",
        )


def test_sem_vetor_e_sem_embeddador_e_erro():
    with pytest.raises(ValueError, match="embeddador"):
        busca_vetorial.buscar(ConexaoFalsa(), "consulta qualquer", versao="v",
                              modelo="intfloat/multilingual-e5-small")


def test_o_modelo_vai_para_o_where_como_literal():
    conexao = ConexaoFalsa()
    busca_vetorial.buscar(conexao, vetor=_vetor(), versao="v",
                          modelo="intfloat/multilingual-e5-small")
    sql = [s for s, _ in conexao.executadas if "vizinhos" in s][0]
    assert "e.modelo = 'intfloat/multilingual-e5-small'" in sql
    assert "chunk_embeddings_384" in sql


def test_a_variante_inteira_entra_no_where_do_vizinho():
    """A etapa 8 tem três experimentos vivos ao mesmo tempo, e dois deles não
    mudam o nome do modelo: outro alvo de chunk e o sem prefixo contextual. Se o
    predicado parasse em `modelo`, metade dos vizinhos de qualquer consulta
    viria do experimento errado — sem erro, com recall pior.

    O predicado tem de estar na CTE dos vizinhos, e não depois do JOIN: filtrar
    depois devolveria menos de `k` trechos e faria a perna parecer rasa; e o
    índice parcial, que é por variante, deixaria de ser provável."""
    for versao, com_prefixo in (("c2-a1800-s1", True),
                                ("c2-a1200-m1800-s1", True),
                                ("c2-a1800-s1", False)):
        conexao = ConexaoFalsa(linhas=[
            ("c1", "a1", "s1", "VOTO", 0, 100, 0.9, None),
        ])
        busca = busca_vetorial.buscar(
            conexao, vetor=_vetor(), k=5, versao=versao,
            modelo="intfloat/multilingual-e5-small", com_prefixo=com_prefixo,
        )
        assert len(busca.trechos) == 1 and busca.descartados == 4
        sql = [s for s, _ in conexao.executadas if "vizinhos" in s][0]
        vizinhos = sql.split("FROM vizinhos")[0]
        assert f"e.versao_pipeline = '{versao}'" in vizinhos
        assert f"e.com_prefixo = {'true' if com_prefixo else 'false'}" in vizinhos


# --------------------------------------------------- simetria com a lexical

def test_o_agrupamento_por_acordao_e_o_mesmo_da_perna_lexical():
    """P-6: o ranqueamento é por chunk, o agrupamento por acórdão é
    apresentação — e é a mesma função nas duas pernas, senão a fusão da etapa 7
    compararia listas construídas por regras diferentes."""
    busca = Busca(trechos=[
        Trecho("c1", "a1", "s1", "VOTO", 0, 10, 0.9),
        Trecho("c2", "a2", "s2", "VOTO", 0, 10, 0.8),
        Trecho("c3", "a1", "s3", "RELATORIO", 0, 10, 0.7),
    ])
    assert busca.acordaos == ["a1", "a2"]


def test_o_tempo_do_modelo_fica_separado_do_tempo_do_banco():
    """A coluna comparável com a perna lexical é a do Postgres. O que o modelo
    gasta para transformar a consulta em vetor é custo de hardware — 8,7 ms na
    placa, 23,3 ms na CPU (etapa 5) — e some se a API mudar de máquina."""
    busca = Busca(segundos=0.05, segundos_embedding=0.009)
    assert busca.segundos == 0.05
    assert round(busca.total_segundos, 4) == 0.059


# ------------------------------------------------------------ configuração

def test_a_configuracao_se_descreve_com_o_que_muda_o_resultado():
    config = Configuracao(modelo="intfloat/multilingual-e5-small", ef_search=300,
                          indice="chunk_emb_384_hnsw_e5s")
    assert config.dimensao == 384
    assert "384" in config.descricao and "300" in config.descricao
    assert "chunk_emb_384_hnsw_e5s" in config.descricao
    assert config.perna == "vetorial"


def test_a_busca_sem_indice_e_outro_experimento_e_se_chama_assim():
    """Sem índice o pgvector varre a tabela e devolve o vizinho verdadeiro: é o
    teto de recall do modelo, e não uma rodada estragada. As duas têm de conviver
    no mesmo relatório com nomes diferentes, senão a diferença entre elas — que é
    o que o HNSW custa — não tem onde aparecer."""
    exata = Configuracao(modelo="intfloat/multilingual-e5-small", indice="")
    com_indice = Configuracao(modelo="intfloat/multilingual-e5-small",
                              indice="chunk_emb_384_hnsw_e5s")
    assert exata.exata and not com_indice.exata
    assert exata.rotulo != com_indice.rotulo
    assert "teto do modelo" in exata.descricao


def test_configuracao_sem_indice_anotado_nao_se_declara_exata():
    """`None` é 'ninguém anotou', e é diferente de 'não havia índice'. Confundir
    os dois transformaria toda rodada antiga numa afirmação de busca exata."""
    assert not Configuracao(modelo="intfloat/multilingual-e5-small").exata


def test_a_configuracao_cabe_numa_rodada_ao_lado_da_lexical():
    """É o que põe a rodada da etapa 6 e a rodada gravada da etapa 4 na mesma
    tabela, vistas pelo mesmo `resumir` e pareadas pelo mesmo McNemar."""
    from teiu import avaliar
    from teiu.busca_lexical import Configuracao as Lexical

    vetorial = avaliar.Rodada(config=Configuracao(
        modelo="intfloat/multilingual-e5-small", ef_search=100))
    lexical = avaliar.Rodada(config=Lexical(teto=None, limiar=0.01, termos=10))
    assert vetorial.perna == "vetorial" and lexical.perna == "lexical"
    assert vetorial.descricao and lexical.descricao


def test_o_ef_search_padrao_e_o_que_a_medicao_escolheu():
    """Regressão de um defeito que ficou três etapas escondido.

    A etapa 7 mediu que `ef_search` 1000 devolve 4,1 dos 5,7 pontos de recall@20
    que o índice custa, por 11 ms — e a constante continuou em 100 porque toda
    rodada de avaliação passava o valor na linha de comando. O caminho servido
    da etapa 10 não passa: ele usa o padrão. Um padrão que discorda da
    configuração adotada não dá erro, dá recall pior.
    """
    assert busca_vetorial.EF_SEARCH == 1000
    assert busca_vetorial.ef_efetivo(busca_vetorial.EF_SEARCH, 200) == 1000, (
        "o piso do k não pode empurrar o ef_search para além do adotado"
    )

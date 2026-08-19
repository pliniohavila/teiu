"""Testes da escrita dos vetores e do índice — etapa 6 da Fase 2.

Mesma disciplina do resto: puro por padrão, banco só onde é inevitável. O que dá
para provar sem torch e sem placa é quase tudo — a formatação do `halfvec`, a
política do `SIGINT`, a conferência de alinhamento e os nomes que vão para dentro
de SQL. O que exige banco exige banco, e se pula sozinho sem ele.
"""

from __future__ import annotations

import pytest

from teiu import embeddar, embedding
from teiu.embeddar import (IdaEVolta, Interrupcao, nome_do_indice, tabela_de,
                           texto_para_vetor, vetor_para_texto)


# ------------------------------------------------------------------- halfvec

def test_vetor_vira_o_texto_que_o_halfvec_aceita():
    assert vetor_para_texto([0.5, -0.25, 0.0]) == "[0.5,-0.25,0]"


def test_a_ida_e_volta_pelo_texto_preserva_o_que_a_meia_precisao_guarda():
    """Seis dígitos significativos não é economia à toa: é mais resolução do que
    o `halfvec` tem para guardar. O que o teste prova é que o corte de dígitos
    não é o que perde informação — a meia precisão é, e ela perderia igual."""
    original = [0.0123456789, -0.98765432, 1e-7, 0.3333333333]
    voltou = texto_para_vetor(vetor_para_texto(original))
    assert len(voltou) == len(original)
    for antes, depois in zip(original, voltou):
        # Seis dígitos significativos erram no máximo 5×10⁻⁶ relativos. A meia
        # precisão erra 2⁻¹¹ ≈ 4,9×10⁻⁴: cinquenta vezes mais. O piso da
        # travessia é o `halfvec`, e não o texto — que é o que o teste afirma.
        assert abs(antes - depois) <= abs(antes) * 1e-5 + 1e-12


def test_vetor_de_uma_dimensao_so_nao_vira_lista_vazia():
    assert texto_para_vetor(vetor_para_texto([0.25])) == [0.25]


def _variante(modelo: str = "intfloat/multilingual-e5-small",
              versao: str | None = None, com_prefixo: bool = True):
    from teiu import chunking

    return embedding.Variante(modelo, versao or chunking.versao(), com_prefixo)


# ------------------------------------------------------- nomes dentro de SQL

def test_a_tabela_sai_de_um_dicionario_fechado():
    assert tabela_de(384) == "chunk_embeddings_384"
    assert tabela_de(768) == "chunk_embeddings_768"


def test_dimensao_sem_tabela_na_migracao_e_erro_e_nao_sql_montada():
    """O nome da tabela entra em SQL por interpolação — não há como
    parametrizá-lo. Por isso ele só pode sair de `embedding.MODELOS`, e uma
    dimensão desconhecida tem de morrer antes de virar string."""
    with pytest.raises(ValueError, match="1024|migração"):
        tabela_de(4096)


def test_o_nome_do_indice_carrega_a_variante_inteira():
    """§4 nomeou o índice pelo modelo, e a etapa 8 mostrou que não fecha: a
    versão de chunking e o prefixo mudam o vetor sem mudar o modelo. Dois
    experimentos com o mesmo nome de índice são dois experimentos com o mesmo
    índice — e o segundo mede o primeiro."""
    small = embedding.Variante("intfloat/multilingual-e5-small", "c2-a1800-s1")
    base = embedding.Variante("intfloat/multilingual-e5-base", "c2-a1800-s1")
    assert nome_do_indice(small) == "chunk_emb_384_hnsw_e5s_c2a1800s1"
    assert nome_do_indice(base) == "chunk_emb_768_hnsw_e5b_c2a1800s1"

    outros = [
        embedding.Variante("intfloat/multilingual-e5-small", "c2-a1200-m1800-s1"),
        embedding.Variante("intfloat/multilingual-e5-small", "c2-a1800-s1",
                           com_prefixo=False),
        base,
    ]
    nomes = {nome_do_indice(v) for v in [small] + outros}
    assert len(nomes) == 4, "duas variantes dividiriam o mesmo índice"
    assert all(len(n) <= 63 for n in nomes), "identificador do Postgres"


def test_modelo_desconhecido_nao_vira_indice():
    with pytest.raises(ValueError, match="desconhecido"):
        embedding.Variante("modelo/inventado", "c2-a1800-s1")


def test_versao_de_chunking_estranha_nao_vira_predicado():
    """A versão entra no predicado do índice como literal — não há como
    parametrizar predicado de índice parcial. Então ela morre antes de virar
    string, como o nome da tabela e o do modelo."""
    with pytest.raises(ValueError, match="inválida"):
        embedding.Variante("intfloat/multilingual-e5-small", "c2'; DROP TABLE --")


def test_o_predicado_e_o_mesmo_no_indice_e_na_busca():
    """A garantia que faz o índice parcial ser usado: o Postgres só o escolhe
    quando prova o predicado ao planejar, e ele prova comparando com o da
    consulta. Se as duas strings fossem escritas à mão em arquivos diferentes,
    divergir custaria 1,3 GB de índice em silêncio — e apareceria como "a perna
    vetorial ficou lenta", não como erro."""
    from teiu import busca_vetorial

    variante = embedding.Variante("intfloat/multilingual-e5-small", "c2-a1800-s1")
    do_indice = variante.predicado
    # Por `montar`, e não pelo `SELECT_BUSCA` cru: desde a etapa 9 a consulta
    # tem uma junção condicional e dois lugares de filtro, e formatar o gabarito
    # à mão aqui conferiria uma string que a busca não executa — que é o mesmo
    # descuido de duas fontes de verdade que este teste existe para pegar.
    da_busca, _ = busca_vetorial.montar(variante, [0.0] * variante.dimensao)
    assert all(parte.strip() in da_busca.replace("e.", "")
               for parte in do_indice.split(" AND "))


def test_o_predicado_da_variante_sobrevive_ao_filtro():
    """E continua o mesmo quando a etapa 9 põe uma junção dentro da CTE: é ali
    que o índice parcial ou é escolhido, ou a perna vetorial passa a varrer."""
    from datetime import date

    from teiu import busca_vetorial
    from teiu.filtros import Filtros

    variante = embedding.Variante("intfloat/multilingual-e5-small", "c2-a1800-s1")
    da_busca, _ = busca_vetorial.montar(
        variante, [0.0] * variante.dimensao,
        filtros=Filtros(de=date(2026, 1, 1), colegiado=("Plenário",)),
    )
    assert all(parte.strip() in da_busca.replace("e.", "")
               for parte in variante.predicado.split(" AND "))
    # A junção entra **dentro** da CTE, antes do ORDER BY — se ela caísse
    # depois, o LIMIT k veria o conjunto sem filtro (P-7).
    dentro = da_busca.split("ORDER BY")[0]
    assert "JOIN acordao_chunks c ON c.id = e.chunk_id" in dentro
    assert "acordao_id IN (SELECT" in dentro


# ---------------------------------------------------------------- interrupção

def test_o_primeiro_sigint_pede_e_nao_mata():
    interrupcao = Interrupcao()
    assert not interrupcao.pedida
    interrupcao()
    assert interrupcao.pedida and interrupcao.vezes == 1


def test_o_segundo_sigint_mata():
    """Quem apertou duas vezes não quer terminar o lote corrente."""
    interrupcao = Interrupcao()
    interrupcao()
    with pytest.raises(KeyboardInterrupt):
        interrupcao()


def test_o_aviso_sai_uma_vez_so():
    avisos = []
    interrupcao = Interrupcao(aviso=lambda: avisos.append(1))
    interrupcao()
    assert avisos == [1]


# --------------------------------------------------- conferência de alinhamento

def test_ida_e_volta_reprova_com_um_deslocado_so():
    """Embaralhamento não é local: um par (id, vetor) trocado significa que o
    laço em lote está errado, e o resto do corpus está errado junto."""
    assert not IdaEVolta(n=512, cosseno_minimo=1.0, deslocados=1).aprovada


def test_ida_e_volta_reprova_com_cosseno_baixo():
    assert not IdaEVolta(n=512, cosseno_minimo=0.7, deslocados=0).aprovada


def test_ida_e_volta_aprova_o_que_a_meia_precisao_produz():
    assert IdaEVolta(n=512, cosseno_minimo=0.9999, deslocados=0).aprovada


def test_amostra_vazia_nao_aprova_nem_reprova_por_engano():
    """Zero chunks conferidos tem `deslocados = 0` e cosseno 1: aprovaria por
    vacuidade. Quem chama tem de olhar o `n`, e o relatório só imprime o bloco
    quando ele existe."""
    assert IdaEVolta().n == 0


# ------------------------------------------------------ o relatório não mente

def test_o_relatorio_diz_quando_a_rodada_foi_interrompida():
    resultado = embeddar.Resultado(
        modelo="intfloat/multilingual-e5-small", dimensao=384,
        versao="c2-a1800-s1", pendentes=1000, a_fazer=1000, escritos=512,
        segundos=2.0, interrompido=True,
    )
    texto = embeddar.relatorio(resultado)
    assert "INTERROMPIDO" in texto and "retoma" in texto


def test_uma_rodada_de_fumaca_nao_se_declara_completa():
    """`--limite` termina inteiro e deixa o corpus pela metade. Chamar isso de
    completo faria a avaliação seguinte medir um terço do corpus achando que
    mediu tudo — e o número sairia com cara de resultado da fase."""
    resultado = embeddar.Resultado(
        modelo="intfloat/multilingual-e5-small", dimensao=384,
        a_fazer=1_187_698, pendentes=2_000, escritos=2_000, segundos=8.0,
    )
    assert not resultado.completo
    texto = embeddar.relatorio(resultado)
    assert "faltam 1,185,698" in texto and "--limite" in texto


def test_o_recorte_completo_se_declara_completo():
    resultado = embeddar.Resultado(
        modelo="intfloat/multilingual-e5-small", dimensao=384,
        a_fazer=100, pendentes=100, escritos=100, segundos=1.0,
    )
    assert resultado.completo
    assert "recorte de P-3 completo" in embeddar.relatorio(resultado)


def test_o_relatorio_marca_o_quorum_como_fora_de_p3():
    resultado = embeddar.Resultado(
        modelo="intfloat/multilingual-e5-small", dimensao=384, escritos=10,
        pendentes=10, segundos=1.0,
    )
    texto = embeddar.relatorio(resultado, [("QUORUM", 28_751, 0),
                                           ("VOTO", 100, 100)])
    assert "fora de P-3" in texto
    assert "incompleta" not in texto


def test_o_relatorio_aponta_a_secao_incompleta():
    resultado = embeddar.Resultado(
        modelo="intfloat/multilingual-e5-small", dimensao=384, escritos=1,
        pendentes=1, segundos=1.0,
    )
    texto = embeddar.relatorio(resultado, [("VOTO", 100, 40)])
    assert "incompleta" in texto


# ---------------------------------------------------------- contra o banco

@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    from teiu import config
    try:
        conexao = psycopg.connect(config.DSN, connect_timeout=3)
    except Exception as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conexao.cursor() as cur:
        cur.execute("SELECT to_regclass('chunk_embeddings_384')")
        if cur.fetchone()[0] is None:
            conexao.close()
            pytest.skip("migração 004 não aplicada")
    yield conexao
    conexao.close()


def test_a_lista_de_pendentes_exclui_o_recorte_de_p3(conn):
    """P-3 conferido na fonte: nenhum chunk de `QUORUM` entra na lista de
    trabalho, e portanto nenhum vetor de `QUORUM` chega a existir."""
    from teiu import chunking

    lista = embeddar.pendentes(conn, _variante())
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM acordao_chunks"
            " WHERE id = ANY(%s) AND secao = 'QUORUM'",
            (lista[:5000],),
        )
        assert cur.fetchone()[0] == 0


def test_a_anti_juncao_nao_devolve_o_que_ja_foi_escrito(conn):
    """A retomada não é uma funcionalidade, é uma consequência: o que já tem
    vetor sai da lista, e por isso uma rodada interrompida continua de onde
    parou — inclusive em outro dispositivo (D-032)."""
    from teiu import chunking

    versao = chunking.versao()
    variante = _variante()
    escritos = embeddar.ja_escritos(conn, variante)
    if not escritos:
        pytest.skip("nenhum vetor no banco ainda")
    faltam = len(embeddar.pendentes(conn, variante))
    no_recorte = embedding.chunks_a_embeddar(conn, versao)
    assert faltam + escritos == no_recorte


def test_a_cobertura_mostra_o_quorum_com_zero_vetores(conn):
    linhas = embeddar.cobertura(conn, _variante())
    por_secao = {secao: (chunks, com_vetor) for secao, chunks, com_vetor in linhas}
    if not por_secao.get("QUORUM"):
        pytest.skip("corpus sem QUORUM neste banco")
    chunks, com_vetor = por_secao["QUORUM"]
    assert chunks and com_vetor == 0

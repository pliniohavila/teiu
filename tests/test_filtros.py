"""Os filtros de §9 e a leitura do plano — etapa 9, P-7.

Mesma disciplina dos outros: o que é função pura roda sempre, o que precisa de
banco monta um corpus sintético próprio e apaga o que criou. O corpus daqui tem
**dois acórdãos**, e não um, porque tudo que este módulo prova é que um filtro
separa um do outro — um corpus de um acórdão não distingue "o filtro pegou" de
"o filtro não fez nada".
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from teiu import explicacao
from teiu import filtros as f

URL_TESTE = "teste://sintetico/filtros.csv"
CHAVE = "TESTE-FILTROS"
VERSAO = "teste-filtros"


# ------------------------------------------------------------- normalização

def test_string_solta_nao_vira_lista_de_letras():
    """O modo de falha silencioso: `colegiado='Plenário'` virando oito filtros
    de uma letra cada, que casam zero acórdãos sem dar erro nenhum."""
    assert f.Filtros(colegiado="Plenário").colegiado == ("Plenário",)
    assert f.Filtros(secao="VOTO").secao == ("VOTO",)


def test_vazios_somem_e_none_vira_tupla_vazia():
    assert f.Filtros(colegiado=None).colegiado == ()
    assert f.Filtros(colegiado=["Plenário", "", None]).colegiado == ("Plenário",)


def test_sem_nada_e_vazio():
    vazio = f.Filtros()
    assert vazio.vazio and not vazio.sobre_acordao and not vazio.sobre_chunk
    assert vazio.descricao == "sem filtro"


def test_secao_nao_precisa_de_acordaos():
    """É a assimetria que sustenta o bloco D da etapa 9: `secao` já está no
    chunk desde a Fase 1, os outros seis não."""
    so_secao = f.Filtros(secao=("VOTO",))
    assert so_secao.sobre_chunk and not so_secao.sobre_acordao
    so_data = f.Filtros(de=date(2026, 1, 1))
    assert so_data.sobre_acordao and not so_data.sobre_chunk


def test_intervalo_e_inclusivo_nos_dois_extremos():
    """JUR03 pede intervalo do usuário, e `>=`/`<=` é o que faz 'de 1º a 31 de
    março' devolver o dia 31."""
    cond, params = f.Filtros(de=date(2026, 3, 1), ate=date(2026, 3, 31)).condicoes_acordao()
    assert cond == ["a.data_sessao >= %(f_de)s", "a.data_sessao <= %(f_ate)s"]
    assert params == {"f_de": date(2026, 3, 1), "f_ate": date(2026, 3, 31)}


def test_relator_casa_por_trecho_porque_o_indice_e_trigram():
    cond, params = f.Filtros(relator="ZYMLER").condicoes_acordao()
    assert cond == ["a.relator ILIKE %(f_relator)s"]
    assert params["f_relator"] == "%ZYMLER%"


# ---------------------------------------------------------------- amarração

def test_sem_filtro_nao_amarra_nada():
    amarra = f.amarrar(f.Filtros(), "semi")
    assert (amarra.junta, amarra.onde, amarra.fora, amarra.params) == ("", "", "", {})


def test_as_tres_amarracoes_ocupam_lugares_diferentes():
    filtro = f.Filtros(de=date(2026, 1, 1))
    semi = f.amarrar(filtro, "semi")
    exists = f.amarrar(filtro, "exists")
    junta = f.amarrar(filtro, "junta")

    assert "c.acordao_id IN (SELECT" in semi.onde and not semi.junta
    assert "EXISTS (SELECT 1" in exists.onde and not exists.junta
    assert junta.junta == "JOIN acordaos fa ON fa.id = c.acordao_id"
    assert "fa.data_sessao >= %(f_de)s" in junta.onde
    # As três dizem a mesma coisa, e é isso que faz compará-las ser legítimo.
    assert semi.params == exists.params == junta.params


def test_pos_empurra_so_a_parte_de_acordao_para_fora():
    """O filtro de seção nunca é adiado: ele já está no chunk, e adiá-lo seria
    inventar um custo que a Fase 1 já pagou."""
    amarra = f.amarrar(f.Filtros(de=date(2026, 1, 1), secao=("VOTO",)), "pos")
    assert "c.secao = ANY" in amarra.onde
    assert "c.acordao_id IN (SELECT" in amarra.fora
    assert "data_sessao" not in amarra.onde


def test_estrategia_desconhecida_morre_antes_do_banco():
    with pytest.raises(ValueError, match="estratégia desconhecida"):
        f.amarrar(f.Filtros(de=date(2026, 1, 1)), "chute")


def test_pos_nao_esta_na_lista_de_estrategias():
    """`pos` é o erro que P-7 nomeia. Ele é montável — a etapa 9 o mede — e não
    pode ser escolhível a partir da lista que a CLI e a API oferecem."""
    assert "pos" not in f.ESTRATEGIAS and "pos" in f.PLACEMENTS
    assert f.ESTRATEGIA in f.ESTRATEGIAS


def test_alias_do_chunk_atravessa_ate_o_sql():
    """A perna vetorial junta `acordao_chunks` dentro da CTE com outro alias que
    a lexical; se `amarrar` ignorasse o alias, o predicado apontaria para uma
    tabela que não está no escopo — e o erro sairia no banco, não aqui."""
    amarra = f.amarrar(f.Filtros(processo="123"), "exists", chunk="ch")
    assert "fa.id = ch.acordao_id" in amarra.onde


# ------------------------------------------------------- leitura do plano

def test_tempo_inclusivo_multiplica_pelos_lacos():
    """`Actual Total Time` é média por laço. Esquecer os laços subestima em 100×
    um nó dentro de um Nested Loop, que é exatamente onde `acordaos` cai."""
    assert explicacao._tempo(
        {"Actual Total Time": 0.5, "Actual Loops": 100}) == 50.0


def test_indice_de_outra_tabela_nao_conta_como_acordaos():
    """Regressão: casar por prefixo de nome de índice fazia
    `acordao_chunks_pkey` contar como tempo de `acordaos` — o join sairia caro
    justamente no plano em que ele não existe, e o veredito do bloco D sairia
    invertido."""
    plano = {
        "Node Type": "Index Scan", "Relation Name": "acordao_chunks",
        "Index Name": "acordao_chunks_pkey",
        "Actual Total Time": 10.0, "Actual Loops": 1,
    }
    assert explicacao.tempo_em(plano, "acordaos") == 0.0


def test_subarvore_de_acordaos_nao_e_contada_duas_vezes():
    """Um Bitmap Heap Scan de `acordaos` tem um Bitmap Index Scan de `acordaos`
    dentro, e o tempo do pai já inclui o do filho."""
    plano = {
        "Node Type": "Nested Loop", "Actual Total Time": 90.0, "Actual Loops": 1,
        "Plans": [
            {"Node Type": "Bitmap Heap Scan", "Relation Name": "acordaos",
             "Actual Total Time": 12.0, "Actual Loops": 2,
             "Plans": [{"Node Type": "Bitmap Index Scan",
                        "Relation Name": "acordaos",
                        "Index Name": "acordaos_data_sessao_idx",
                        "Actual Total Time": 5.0, "Actual Loops": 2}]},
        ],
    }
    assert explicacao.tempo_em(plano, "acordaos") == 24.0


def test_caminho_omite_plumbing_e_mantem_o_que_decide():
    plano = {
        "Node Type": "Nested Loop", "Join Type": "Semi",
        "Plans": [
            {"Node Type": "Sort", "Plans": [
                {"Node Type": "Bitmap Heap Scan", "Relation Name": "acordao_chunks",
                 "Plans": [{"Node Type": "Bitmap Index Scan",
                            "Index Name": "chunks_tsv_idx"}]}]},
            {"Node Type": "Index Scan", "Relation Name": "acordaos",
             "Index Name": "acordaos_colegiado_data_idx"},
        ],
    }
    caminho = explicacao.caminho(plano)
    assert caminho == ("nl[semi] · bmh acordao_chunks · bmi chunks_tsv_idx · "
                       "idx acordaos_colegiado_data_idx")
    assert "sort" not in caminho


# --------------------------------------------------------------- com banco

def _limpar(conexao):
    with conexao.cursor() as cur:
        cur.execute("DELETE FROM acordaos WHERE chave_origem LIKE %s", (CHAVE + "%",))
        cur.execute("DELETE FROM ingestao_arquivos WHERE arquivo_url = %s", (URL_TESTE,))
    conexao.commit()


@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    from teiu import config
    try:
        conexao = psycopg.connect(config.DSN, connect_timeout=3)
    except Exception as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    _limpar(conexao)
    yield conexao
    _limpar(conexao)
    conexao.close()


def _acordao(conn, sufixo, *, colegiado, data, relator, processo, texto,
             secao="VOTO"):
    acordao_id = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ingestao_arquivos (arquivo_url, base, status)"
            " VALUES (%s, 'teste', 'concluido') ON CONFLICT DO NOTHING",
            (URL_TESTE,),
        )
        cur.execute(
            "INSERT INTO acordaos (id, tribunal, chave_origem, num_acordao,"
            " ano_acordao, colegiado, data_sessao, relator, processo,"
            " tipo_processo, arquivo_origem, hash_conteudo)"
            " VALUES (%s,'TCU',%s,7777,2098,%s,%s,%s,%s,'TESTE (TST)',%s,%s)",
            (acordao_id, f"{CHAVE}-{sufixo}", colegiado, data, relator, processo,
             URL_TESTE, "0" * 64),
        )
        cur.execute(
            "INSERT INTO acordao_secoes (acordao_id, secao, ordem, texto, n_chars)"
            " VALUES (%s, %s, 0, %s, %s) RETURNING id",
            (acordao_id, secao, texto, len(texto)),
        )
        secao_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO acordao_chunks (acordao_id, secao_id, secao,"
            " versao_pipeline, sequencia, texto, char_inicio, char_fim,"
            " prefixo_contextual) VALUES (%s,%s,%s,%s,0,%s,0,%s,'Acórdão de teste')",
            (acordao_id, secao_id, secao, VERSAO, texto, len(texto)),
        )
    conn.commit()
    return acordao_id


def _dois(conn):
    """Um do Plenário em 2098, um da Primeira Câmara em 2097.

    O termo buscado está nos dois, e **A ranqueia acima de B** porque o repete:
    o que separa os resultados passa a ser só o filtro, e a ordem entre eles é
    conhecida em vez de sorteada pelo desempate por `id`. O teste do erro de P-7
    depende disso — sem ordem fixa ele passaria por acidente metade das vezes.
    """
    a = _acordao(conn, "A", colegiado="Plenário Teste", data=date(2098, 6, 1),
                 relator="FULANO DE TAL", processo="001.001/2098-1",
                 texto="sobrepreco sobrepreco sobrepreco apurado em contrato de obra")
    b = _acordao(conn, "B", colegiado="Câmara Teste", data=date(2097, 6, 1),
                 relator="SICRANO DE TAL", processo="002.002/2097-2",
                 texto="sobrepreco apurado em contrato de obra publica",
                 secao="RELATORIO")
    return a, b


def _buscar(conn, filtros=None, estrategia=f.ESTRATEGIA):
    from teiu import busca_lexical as bl
    busca = bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], k=10,
                      filtros=filtros, estrategia=estrategia)
    return {t.acordao_id for t in busca.trechos}


def test_filtro_reduz_o_conjunto(conn):
    a, b = _dois(conn)
    assert _buscar(conn) == {a, b}
    assert _buscar(conn, f.Filtros(colegiado=("Plenário Teste",))) == {a}
    assert _buscar(conn, f.Filtros(de=date(2098, 1, 1))) == {a}
    assert _buscar(conn, f.Filtros(ate=date(2097, 12, 31))) == {b}
    assert _buscar(conn, f.Filtros(relator="SICRANO")) == {b}
    assert _buscar(conn, f.Filtros(processo="001.001/2098-1")) == {a}
    assert _buscar(conn, f.Filtros(secao=("RELATORIO",))) == {b}


def test_as_tres_amarracoes_devolvem_o_mesmo_conjunto(conn):
    """O que a etapa 9 compara é desempenho. Se elas não devolvessem o mesmo
    conjunto, comparar tempo entre elas seria comparar duas buscas."""
    a, _ = _dois(conn)
    filtro = f.Filtros(colegiado=("Plenário Teste",), de=date(2098, 1, 1))
    conjuntos = [_buscar(conn, filtro, e) for e in f.ESTRATEGIAS]
    assert conjuntos == [{a}, {a}, {a}]


def test_filtros_combinam_entre_si(conn):
    """Critério de pronto nº 2 da fase: os filtros combinam entre si. Combinar é
    conjunção — o acórdão tem de satisfazer todos, e não algum."""
    a, _ = _dois(conn)
    assert _buscar(conn, f.Filtros(colegiado=("Plenário Teste",),
                                   relator="FULANO", de=date(2098, 1, 1),
                                   secao=("VOTO",))) == {a}
    # Uma condição incompatível com as outras zera, em vez de ser ignorada.
    assert _buscar(conn, f.Filtros(colegiado=("Plenário Teste",),
                                   relator="SICRANO")) == set()


def test_filtro_sem_consulta_lista_por_data(conn):
    a, b = _dois(conn)
    achados = f.listar(conn, f.Filtros(processo="001.001/2098-1"))
    assert [x.acordao_id for x in achados] == [a]

    ambos = f.listar(conn, f.Filtros(relator="DE TAL"))
    # Mais recente primeiro, que é o que §9 promete.
    assert [x.acordao_id for x in ambos] == [a, b]
    assert f.contar_acordaos(conn, f.Filtros(relator="DE TAL")) == 2


def test_pagina_2_nao_repete_a_1(conn):
    a, b = _dois(conn)
    filtro = f.Filtros(relator="DE TAL")
    primeira = f.listar(conn, filtro, limite=1)
    segunda = f.listar(conn, filtro, limite=1, apos=primeira[-1].cursor)
    assert [x.acordao_id for x in primeira] == [a]
    assert [x.acordao_id for x in segunda] == [b]
    # E a terceira acaba, em vez de girar na última.
    assert f.listar(conn, filtro, limite=1, apos=segunda[-1].cursor) == []


def test_secao_nao_filtra_a_listagem_de_acordaos(conn):
    """Seção é atributo de chunk. Aplicá-la aqui responderia 'tem algum chunk de
    VOTO', que todos têm — um filtro que parece funcionar e não filtra nada."""
    a, b = _dois(conn)
    achados = f.listar(conn, f.Filtros(relator="DE TAL", secao=("VOTO",)))
    assert {x.acordao_id for x in achados} == {a, b}


def test_filtro_depois_do_limite_perde_resultado(conn):
    """O erro de P-7, no menor corpus em que ele aparece: com k = 1, o filtro
    aplicado depois do corte devolve zero, enquanto dentro da perna devolve um.
    É a página vazia que a etapa 9 mede em escala."""
    from teiu import busca_lexical as bl
    a, b = _dois(conn)
    filtro = f.Filtros(colegiado=("Câmara Teste",))

    # Sem filtro, o primeiro colocado é A — é ele que o `LIMIT 1` guarda.
    assert [t.acordao_id for t in
            bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], k=1).trechos] == [a]

    dentro = bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], k=1,
                       filtros=filtro, estrategia="semi")
    depois = bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], k=1,
                       filtros=filtro, estrategia="pos")
    assert [t.acordao_id for t in dentro.trechos] == [b], "o filtro dentro acha B"
    assert depois.trechos == [], "o filtro depois do LIMIT devolve a página vazia"

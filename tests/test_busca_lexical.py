"""A perna lexical (P-5): seleção por raridade, tsquery, teto e agrupamento.

Mesma disciplina dos outros: a seleção de termos é função pura e roda sempre; o
que toca o banco pula se o Postgres não estiver de pé, trabalha numa versão de
chunking sintética e limpa o que criou.

**Nenhum teste escreve em `lexema_df`.** A tabela real custa um minuto para
reconstruir e a busca depende dela; um teste que a reescrevesse para uma versão
de brinquedo deixaria o banco de desenvolvimento com a df errada e sem sintoma
até alguém rodar `./teiu verificar`. Por isso `recalcular_df` foi partida: a
contagem por `ts_stat` é conferida pelo lado que só lê.
"""

from __future__ import annotations

import uuid

import pytest

from teiu import busca_lexical as bl
from teiu import metricas

TOTAL = 1_000_000
URL_TESTE = "teste://sintetico/busca-lexical.csv"
CHAVE_ACORDAO = "TESTE-BUSCA-ACORDAO"
VERSAO = "teste-lexical"
ANO = 2098


def termos(*pares) -> list[bl.Termo]:
    return [bl.Termo(lexema, ndoc) for lexema, ndoc in pares]


# ------------------------------------------------------------ seleção de termos

def test_limiar_corta_o_lexema_universal():
    """Os lexemas do prefixo de D-002 estão em 100% dos chunks (§2.3), e são
    exatamente o que a perna lexical ingênua não conseguia evitar."""
    selecao = bl.selecionar(
        termos(("acorda", TOTAL), ("tcu", TOTAL), ("sobreprec", 900)), TOTAL
    )
    assert selecao.lexemas == ["sobreprec"]
    assert [t.lexema for t in selecao.reserva] == ["acorda", "tcu"]


def test_ordem_e_por_raridade_crescente():
    # Limiar explícito: o padrão é decisão de D-030 e pode voltar a mudar; o que
    # este teste prova é a ordenação, não o valor do corte.
    selecao = bl.selecionar(
        termos(("comum", 40_000), ("raro", 12), ("medio", 3_000)), TOTAL,
        limiar=0.05,
    )
    assert selecao.lexemas == ["raro", "medio", "comum"]


def test_limiar_default_e_o_de_d030():
    assert (bl.LIMIAR_DF, bl.TERMOS, bl.TETO) == (0.01, 10, None)


def test_k_respeitado_e_o_resto_vira_reserva():
    entrada = termos(*[(f"l{i}", i + 1) for i in range(20)])
    selecao = bl.selecionar(entrada, TOTAL, quantos=10)
    assert len(selecao.escolhidos) == 10
    assert selecao.lexemas == [f"l{i}" for i in range(10)]
    assert [t.lexema for t in selecao.reserva] == [f"l{i}" for i in range(10, 20)]


def test_consulta_so_de_palavras_comuns_nao_devolve_vazio():
    """Devolver vazio para uma consulta que casa meio corpus seria mentira."""
    selecao = bl.selecionar(
        termos(("acorda", TOTAL), ("processo", 800_000), ("sessa", 700_000)),
        TOTAL, quantos=2,
    )
    assert selecao.so_comuns
    assert selecao.lexemas == ["sessa", "processo"]   # os menos comuns que havia


def test_so_comuns_nao_arrasta_o_termo_universal_junto():
    """A consulta que achou o defeito: nenhum termo abaixo de 1%, e levar todos
    junto dá 788 mil candidatos e 15,4 s — o `OR` ingênuo de §2.3 de volta.

    Os números são os do corpus real, em fração de 1.224.449 chunks.
    """
    selecao = bl.selecionar(
        termos(("sobreprec", 21_891), ("solid", 32_554), ("obra", 60_722),
               ("respons", 145_365), ("empres", 200_527), ("contrat", 255_021),
               ("public", 505_552)),
        total_chunks=1_224_449, limiar=0.01, quantos=10,
    )
    assert selecao.so_comuns
    # A banda é o dobro do mais raro: 43.782. `obra` fica de fora por pouco, e
    # `public` — que sozinho traz 41% do corpus — nem chega perto.
    assert selecao.lexemas == ["sobreprec", "solid"]
    assert [t.lexema for t in selecao.reserva[:2]] == ["obra", "respons"]


def test_lexema_fora_do_corpus_nao_ocupa_vaga():
    selecao = bl.selecionar(
        termos(("xyzabc", 0), ("naoexiste", 0), ("sobreprec", 900)), TOTAL, quantos=2
    )
    assert selecao.lexemas == ["sobreprec"]
    assert [t.lexema for t in selecao.ausentes] == ["xyzabc", "naoexiste"]


def test_df_ausente_degrada_para_todos_os_termos():
    """Sem df não há raridade. A busca continua funcionando — e limitada pelo
    teto, então o estrago é em relevância, não em latência."""
    entrada = termos(("a", 0), ("b", 0))
    selecao = bl.selecionar(entrada, total_chunks=0)
    assert selecao.df_ausente and selecao.lexemas == ["a", "b"]


def test_empate_de_df_desempata_de_forma_estavel():
    entrada = termos(("beta", 50), ("alfa", 50), ("gama", 50))
    assert bl.selecionar(entrada, TOTAL).lexemas == ["beta", "alfa", "gama"]


def test_consulta_sem_lexema_nenhum():
    selecao = bl.selecionar([], TOTAL)
    assert selecao.lexemas == [] and list(bl.tentativas(selecao)) == []


# ---------------------------------------------------------------- reintrodução

def test_tentativas_reintroduzem_do_mais_raro_ao_mais_comum():
    selecao = bl.selecionar(
        termos(*[(f"l{i}", (i + 1) * 1000) for i in range(9)]), TOTAL, quantos=3
    )
    tentativas = list(bl.tentativas(selecao, passo=3))
    assert tentativas[0] == ["l0", "l1", "l2"]
    assert tentativas[1] == ["l0", "l1", "l2", "l3", "l4", "l5"]
    assert tentativas[-1] == [f"l{i}" for i in range(9)]


def test_sem_reserva_ha_uma_tentativa_so():
    selecao = bl.selecionar(termos(("raro", 10)), TOTAL)
    assert list(bl.tentativas(selecao)) == [["raro"]]


# -------------------------------------------------------------------- tsquery

def test_tsquery_cita_lexemas_ja_radicalizados():
    """`to_tsquery` radicalizaria de novo: 'licitaca' casa 68.224 chunks e
    to_tsquery('pt_unaccent','licitaca') casa 51 — e não dá erro (§6)."""
    assert bl.montar_tsquery(["licitaca", "concessa"]) == "'licitaca' | 'concessa'"


def test_tsquery_escapa_o_que_quebraria_o_parse():
    assert bl.montar_tsquery(["8.443/1992"]) == "'8.443/1992'"
    assert bl.montar_tsquery(["d'agua"]) == "'d''agua'"
    assert bl.montar_tsquery(["a\\b"]) == "'a\\\\b'"


# ------------------------------------------------------------------ apresentação

def _trecho(acordao: str, escore: float, secao_id="s", ini=0, fim=100) -> bl.Trecho:
    return bl.Trecho(uuid.uuid4(), acordao, secao_id, "VOTO", ini, fim, escore)


def test_agrupar_por_acordao_preserva_a_ordem_do_melhor_trecho():
    trechos = [_trecho("A", 0.9), _trecho("B", 0.8), _trecho("A", 0.7),
               _trecho("C", 0.6)]
    assert bl.agrupar_por_acordao(trechos) == ["A", "B", "C"]


def test_acerto_de_trecho_e_por_sobreposicao():
    caso = bl.Caso("t", "A", "consulta", "Plenário", (("s1", 500, 580),))
    # Encosta pela borda: o chunk cobre parte da faixa, e recuperou o trecho.
    assert bl._acerto_de_trecho([_trecho("A", 1.0, "s1", 400, 520)], caso) == 1
    # Mesmos offsets, outra seção: não é o trecho que o TCU selecionou.
    assert bl._acerto_de_trecho([_trecho("A", 1.0, "s2", 400, 520)], caso) is None
    # Encosta só depois do primeiro; a posição tem de ser a segunda.
    assert bl._acerto_de_trecho(
        [_trecho("A", 1.0, "s1", 0, 100), _trecho("A", 0.9, "s1", 560, 700)], caso
    ) == 2


# -------------------------------------------------------------------- métricas

def test_posicao_recall_e_mrr():
    assert metricas.posicao(["a", "b", "c"], {"b"}) == 2
    assert metricas.posicao(["a"], {"z"}) is None
    posicoes = [1, 3, None, 20]
    assert metricas.recall(posicoes, 1) == 0.25
    assert metricas.recall(posicoes, 5) == 0.5
    assert metricas.recall(posicoes, 20) == 0.75
    assert metricas.mrr([1, 2, None, None]) == pytest.approx(0.375)


def test_percentil_devolve_valor_que_aconteceu():
    valores = [0.1, 0.2, 0.3, 10.0]
    assert metricas.percentil(valores, 0.5) == 0.2
    assert metricas.percentil(valores, 1.0) == 10.0
    assert metricas.percentil([], 0.5) == 0.0


def test_mcnemar_so_conta_as_discordantes():
    """Duas configurações que erram e acertam as mesmas consultas empataram,
    por mais consultas que a amostra tenha."""
    assert metricas.mcnemar(0, 0) == 0.0
    assert metricas.mcnemar(12, 12) == 0.0
    # Os números da etapa 3: o teto perdeu 34 e ganhou 8 — não é sorteio.
    assert metricas.mcnemar(34, 8) == pytest.approx(4.011, abs=0.01)
    # E a seleção mais estreita perdeu 15 e ganhou 12, que é ruído.
    assert abs(metricas.mcnemar(15, 12)) < 2


def test_sobreposicao():
    assert metricas.sobreposicao(["a", "b"], ["b", "c"]) == 0.5
    assert metricas.sobreposicao([], []) == 1.0


# ---------------------------------------------------------------- contra o banco

def _limpar(conexao) -> None:
    with conexao.cursor() as cur:
        cur.execute("DELETE FROM acordao_chunks WHERE versao_pipeline = %s", (VERSAO,))
        cur.execute("DELETE FROM acordaos WHERE chave_origem = %s", (CHAVE_ACORDAO,))
        cur.execute("DELETE FROM ingestao_arquivos WHERE arquivo_url = %s", (URL_TESTE,))
        cur.execute("DELETE FROM lexema_df WHERE versao_pipeline = %s", (VERSAO,))
    conexao.commit()


@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    from teiu import config
    try:
        conexao = psycopg.connect(config.DSN, connect_timeout=3)
    except Exception as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conexao.cursor() as cur:
        cur.execute("SELECT to_regclass('lexema_df')")
        if cur.fetchone()[0] is None:
            conexao.close()
            pytest.skip("migração 004 não aplicada")
        cur.execute("SELECT count(*) FROM information_schema.columns"
                    " WHERE table_name = 'lexema_df' AND column_name = 'versao_pipeline'")
        if not cur.fetchone()[0]:
            conexao.close()
            pytest.skip("migração 005 não aplicada")
    _limpar(conexao)
    yield conexao
    _limpar(conexao)
    conexao.close()


def _montar_corpus(conn, textos: list[str]) -> list[uuid.UUID]:
    """Um acórdão sintético de uma seção, cujos chunks são fatias literais dela.

    Fatias de verdade, e não textos soltos, porque é assim que o corpus é
    (D-020) e porque os offsets que a busca devolve são os que JUR07 cita. A
    seção é uma só: `acordao_secoes` é única por `(acordao_id, secao)`.
    """
    separador = "\n\n"
    offsets, cursor = [], 0
    for texto in textos:
        offsets.append((cursor, cursor + len(texto)))
        cursor += len(texto) + len(separador)
    corpo = separador.join(textos)

    acordao_id = uuid.uuid4()
    ids = []
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ingestao_arquivos (arquivo_url, base, status)"
            " VALUES (%s, 'teste', 'concluido') ON CONFLICT DO NOTHING",
            (URL_TESTE,),
        )
        cur.execute(
            "INSERT INTO acordaos (id, tribunal, chave_origem, num_acordao,"
            " ano_acordao, colegiado, arquivo_origem, hash_conteudo)"
            " VALUES (%s, 'TCU', %s, 8888, %s, 'Plenário de Teste', %s, %s)",
            (acordao_id, CHAVE_ACORDAO, ANO, URL_TESTE, "0" * 64),
        )
        cur.execute(
            "INSERT INTO acordao_secoes (acordao_id, secao, ordem, texto, n_chars)"
            " VALUES (%s, 'VOTO', 0, %s, %s) RETURNING id",
            (acordao_id, corpo, len(corpo)),
        )
        secao_id = cur.fetchone()[0]
        for sequencia, (inicio, fim) in enumerate(offsets):
            chunk_id = uuid.uuid4()
            cur.execute(
                "INSERT INTO acordao_chunks (id, acordao_id, secao_id, secao,"
                " versao_pipeline, sequencia, texto, char_inicio, char_fim,"
                " prefixo_contextual) VALUES (%s, %s, %s, 'VOTO', %s, %s, %s, %s, %s,"
                " 'Acórdão de teste')",
                (chunk_id, acordao_id, secao_id, VERSAO, sequencia,
                 corpo[inicio:fim], inicio, fim),
            )
            ids.append(chunk_id)
    conn.commit()
    return ids


def test_lexemas_da_consulta_traz_df_da_versao(conn):
    _montar_corpus(conn, ["contrato de sobrepreço apurado", "contrato de fiscalização"])
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO lexema_df (versao_pipeline, lexema, ndoc, total_chunks)"
            " VALUES (%s, 'contrat', 2, 2), (%s, 'sobreprec', 1, 2)",
            (VERSAO, VERSAO),
        )
    conn.commit()

    assert bl.total_chunks_da_df(conn, VERSAO) == 2
    achados = {t.lexema: t.ndoc
               for t in bl.lexemas_da_consulta(conn, "contrato com sobrepreço", VERSAO)}
    assert achados["contrat"] == 2 and achados["sobreprec"] == 1
    # Lexema que a df não conhece vem com zero, e a seleção o põe em `ausentes`.
    achados = {t.lexema: t.ndoc
               for t in bl.lexemas_da_consulta(conn, "quorum inexistente", VERSAO)}
    assert set(achados.values()) == {0}


def test_df_de_outra_versao_nao_vaza(conn):
    """O que a migração 005 existe para impedir: a df de um alvo de chunking
    servindo de seleção para outro, sem sintoma."""
    _montar_corpus(conn, ["sobrepreço"])
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO lexema_df (versao_pipeline, lexema, ndoc, total_chunks)"
            " VALUES (%s, 'sobreprec', 1, 2)", (VERSAO,),
        )
    conn.commit()
    assert bl.total_chunks_da_df(conn, "outra-versao") == 0
    achados = {t.lexema: t.ndoc
               for t in bl.lexemas_da_consulta(conn, "sobrepreço", "outra-versao")}
    assert achados == {"sobreprec": 0}


def test_busca_ranqueia_e_devolve_offsets(conn):
    ids = _montar_corpus(conn, [
        "sobrepreço em obra de pavimentação com sobrepreço apurado pela unidade",
        "licitação deserta sem qualquer relação com o tema",
        "sobrepreço mencionado uma vez só neste trecho",
    ])
    busca = bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], k=10,
                      com_texto=True)
    assert [t.chunk_id for t in busca.trechos] == [ids[0], ids[2]]
    assert busca.candidatos == 2
    assert not busca.no_teto
    primeiro = busca.trechos[0]
    assert primeiro.escore > busca.trechos[1].escore
    assert primeiro.secao == "VOTO" and primeiro.char_inicio == 0
    assert primeiro.texto.startswith("sobrepreço em obra")


def test_teto_corta_antes_do_ranqueamento(conn):
    """O ponto de §2.4: o corte é em ordem física, e o melhor candidato pode
    ficar de fora. É por isso que a etapa 3 mede o preço em recall."""
    _montar_corpus(conn, [f"sobrepreço {i} " * (i + 1) for i in range(5)])
    busca = bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], teto=2, k=10)
    assert len(busca.trechos) == 2
    assert busca.candidatos == 2 and busca.no_teto


def test_busca_sem_teto(conn):
    _montar_corpus(conn, [f"sobrepreço {i}" for i in range(5)])
    busca = bl.buscar(conn, versao=VERSAO, lexemas=["sobreprec"], teto=None, k=10)
    assert len(busca.trechos) == 5 and not busca.no_teto


def test_busca_reintroduz_termos_quando_nao_casa(conn):
    """A seleção escolheu o termo raro, que não existe no corpus desta versão;
    o comum volta da reserva e a consulta deixa de sair vazia (P-5, passo 6)."""
    _montar_corpus(conn, ["contrato administrativo de fiscalização"])
    selecao = bl.Selecao(escolhidos=[bl.Termo("inexistentissim", 1)],
                         reserva=[bl.Termo("contrat", 900)])
    tentativas = list(bl.tentativas(selecao))
    assert tentativas == [["inexistentissim"], ["inexistentissim", "contrat"]]

    busca = bl.buscar(conn, versao=VERSAO, lexemas=["inexistentissim"], k=10)
    assert busca.trechos == [] and busca.tentativas == 1


def test_amostra_e_deterministica(conn):
    from teiu import config
    primeira = bl.amostra(conn, 5, config.ANO_INICIAL)
    segunda = bl.amostra(conn, 5, config.ANO_INICIAL)
    if not primeira:
        pytest.skip("gabarito não carregado neste banco")
    assert [c.tese_id for c in primeira] == [c.tese_id for c in segunda]
    assert all(c.gold and c.acordao_id for c in primeira)

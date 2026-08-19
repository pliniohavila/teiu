"""A busca híbrida servível e a paginação de P-10 — etapa 10.

Mesma disciplina dos outros: o que é função pura roda sempre, o que precisa de
banco monta um corpus sintético e apaga o que criou.

O corpus daqui tem **três acórdãos e uma perna vetorial falsa**, e os dois
números são o mínimo para o que se prova. Três, porque a paginação só se
distingue de "devolveu tudo" com mais itens que uma página, e a fusão só se
distingue de "copiou uma perna" com um item que as duas trazem e outro que só
uma traz. Vetorial falsa porque o `EmbeddadorFalso` é determinístico: os vetores
que ele produz não têm sentido semântico nenhum, mas a lista que a perna
devolve é sempre a mesma — e o que se testa aqui é a **montagem**, não o
ranking.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from teiu import busca, embedding
from teiu import filtros as f

URL_TESTE = "teste://sintetico/busca.csv"
CHAVE = "TESTE-BUSCA"
VERSAO = "teste-busca"
MODELO = "intfloat/multilingual-e5-small"


# ------------------------------------------------------- sem banco nenhum

def test_pagina_e_limitada_e_nunca_zero():
    """`tamanho` vem da query string, e `?tamanho=0` não é uma página vazia — é
    uma divisão por zero na conta de páginas."""
    assert busca.PAGINA_MAXIMA >= busca.PAGINA
    r = busca.Resposta(tamanho=busca.PAGINA)
    assert r.paginas == 0 and not r.no_teto


def test_no_teto_pergunta_a_cada_perna_e_nao_a_uniao():
    """P-10 obriga a declarar o limite, e `recuperados` sozinho é ambíguo entre
    'achei 200' e 'parei em 200'.

    A pergunta é por perna: `recuperados` é a **união** das duas listas e vai
    até o dobro do teto, então compará-lo com o teto responderia "no teto"
    sempre que as duas pernas discordassem bastante — inclusive quando cada uma
    tivesse trazido tudo que havia.
    """
    cheia = busca.Resposta(recuperados=375, teto=200, pernas=[
        busca.Perna("lexical", trechos=200), busca.Perna("vetorial", trechos=200)])
    assert cheia.no_teto

    folgada = busca.Resposta(recuperados=210, teto=200, pernas=[
        busca.Perna("lexical", trechos=118), busca.Perna("vetorial", trechos=137)])
    assert not folgada.no_teto, (
        "a união passou de 200 e nenhuma perna encheu — não é teto")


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


def _acordao(conn, sufixo, *, colegiado, data, textos, secao="VOTO",
             relator="FULANO DE TAL"):
    """Um acórdão com uma seção e um chunk por texto, com offsets encadeados.

    Os offsets são encadeados de verdade — cada chunk é a fatia literal da seção
    — porque é isso que a invariante de JUR07 confere no caminho da API, e um
    corpus de teste com offsets inventados faria o teste do trecho passar sem
    provar nada.
    """
    acordao_id = uuid.uuid4()
    texto_da_secao = "\n".join(textos)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ingestao_arquivos (arquivo_url, base, status)"
            " VALUES (%s, 'teste', 'concluido') ON CONFLICT DO NOTHING",
            (URL_TESTE,),
        )
        cur.execute(
            "INSERT INTO acordaos (id, tribunal, chave_origem, num_acordao,"
            " ano_acordao, colegiado, data_sessao, relator, processo,"
            " tipo_processo, url_processo, arquivo_origem, hash_conteudo)"
            " VALUES (%s,'TCU',%s,7777,2098,%s,%s,%s,%s,'TESTE (TST)',%s,%s,%s)",
            (acordao_id, f"{CHAVE}-{sufixo}", colegiado, data, relator,
             f"00{sufixo and 1}.001/2098-1", f"https://exemplo/{sufixo}",
             URL_TESTE, "0" * 64),
        )
        cur.execute(
            "INSERT INTO acordao_secoes (acordao_id, secao, ordem, texto, n_chars)"
            " VALUES (%s, %s, 0, %s, %s) RETURNING id",
            (acordao_id, secao, texto_da_secao, len(texto_da_secao)),
        )
        secao_id = cur.fetchone()[0]
        inicio = 0
        chunks = []
        for sequencia, texto in enumerate(textos):
            fim = inicio + len(texto)
            cur.execute(
                "INSERT INTO acordao_chunks (acordao_id, secao_id, secao,"
                " versao_pipeline, sequencia, texto, char_inicio, char_fim,"
                " prefixo_contextual) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'Acórdão de teste')"
                " RETURNING id",
                (acordao_id, secao_id, secao, VERSAO, sequencia, texto,
                 inicio, fim),
            )
            chunks.append(cur.fetchone()[0])
            inicio = fim + 1                      # o "\n" entre os chunks
    conn.commit()
    return acordao_id, chunks


def _corpus(conn):
    """Três acórdãos; o termo buscado aparece em quantidades diferentes.

    A repetição do termo em A faz `ts_rank_cd` pôr A acima, e isso dá **ordem
    conhecida** em vez de sorteada — sem ela, um teste de paginação passaria
    metade das vezes por acidente.
    """
    a, chunks_a = _acordao(
        conn, "A", colegiado="Plenário Teste", data=date(2098, 6, 1),
        textos=["sobrepreco sobrepreco sobrepreco apurado em contrato de obra",
                "sobrepreco sobrepreco reconhecido pela unidade tecnica",
                "sobrepreco confirmado em diligencia posterior"])
    b, chunks_b = _acordao(
        conn, "B", colegiado="Camara Teste", data=date(2097, 6, 1),
        textos=["sobrepreco apurado em contrato de obra publica",
                "irregularidade formal sem sobrepreco no aditivo"],
        secao="RELATORIO", relator="SICRANO DE TAL")
    c, chunks_c = _acordao(
        conn, "C", colegiado="Camara Teste", data=date(2096, 6, 1),
        textos=["mero sobrepreco indiciario em planilha"])
    return (a, b, c), chunks_a + chunks_b + chunks_c


def _embeddar(conn, chunks, embeddador):
    """Vetores falsos para os chunks do corpus sintético.

    Escritos sob a variante completa da migração 006 — modelo, versão de
    chunking e prefixo — porque é assim que a busca os procura. Escrevê-los sem
    isso faria a perna vetorial devolver zero, e o teste da fusão viraria um
    teste da perna lexical com nome errado.
    """
    with conn.cursor() as cur:
        for chunk_id in chunks:
            cur.execute("SELECT texto FROM acordao_chunks WHERE id = %s", (chunk_id,))
            (texto,) = cur.fetchone()
            vetor = embeddador.documentos([texto])[0]
            cur.execute(
                "INSERT INTO chunk_embeddings_384 (chunk_id, modelo, embedding,"
                " versao_pipeline, com_prefixo) VALUES (%s,%s,%s,%s,true)",
                (chunk_id, MODELO, "[" + ",".join(f"{v:.6g}" for v in vetor) + "]",
                 VERSAO),
            )
    conn.commit()


@pytest.fixture
def embeddador():
    return embedding.EmbeddadorFalso(dimensao=384, nome=MODELO)


def _hibrida(conn, consulta="sobrepreco", **kw):
    kw.setdefault("versao", VERSAO)
    kw.setdefault("recuperados", 20)
    return busca.hibrida(conn, consulta, **kw)


# --------------------------------------------------------- o que ela devolve

def test_todo_item_traz_a_ancora_completa_de_jur07(conn):
    """Sem um destes campos não há como citar o resultado, que é o requisito
    inteiro de JUR07 — e a Fase 3 depende deles em coluna, não em texto."""
    _corpus(conn)
    resposta = _hibrida(conn)
    assert resposta.itens
    for item in resposta.itens:
        assert item.chunk_id and item.secao_id and item.secao
        assert item.char_fim > item.char_inicio
        assert item.trecho
        assert item.acordao.acordao_id and item.acordao.num == 7777
        assert item.acordao.ano == 2098 and item.acordao.colegiado
        assert item.acordao.data_sessao and item.acordao.url_processo
        assert item.rrf > 0


def test_o_trecho_e_a_fatia_literal_da_secao(conn):
    """A invariante 1 de §13, no caminho da API: uma citação com o offset
    trocado é pior que uma citação ausente — ela aponta para um lugar que
    existe."""
    _corpus(conn)
    for item in _hibrida(conn).itens:
        with conn.cursor() as cur:
            cur.execute("SELECT texto FROM acordao_secoes WHERE id = %s",
                        (item.secao_id,))
            (texto,) = cur.fetchone()
        assert item.trecho == texto[item.char_inicio:item.char_fim]


def test_sem_embeddador_a_perna_lexical_responde_e_a_resposta_avisa(conn):
    """Uma API que devolve 500 porque a GPU está ocupada é pior que uma que
    devolve o que tem e declara o que faltou."""
    _corpus(conn)
    resposta = _hibrida(conn)
    assert [p.nome for p in resposta.pernas] == ["lexical"]
    assert resposta.aviso
    assert all(item.vetorial is None for item in resposta.itens)
    assert all(item.lexico is not None for item in resposta.itens)


def test_a_fusao_usa_as_duas_pernas_e_a_posicao_de_cada_uma_fica_na_resposta(
        conn, embeddador):
    """Expor a posição de cada perna é o que torna a fusão auditável (§10)."""
    _, chunks = _corpus(conn)
    _embeddar(conn, chunks, embeddador)
    resposta = _hibrida(conn, embeddador=embeddador)
    assert {p.nome for p in resposta.pernas} == {"lexical", "vetorial"}
    assert resposta.variante
    assert any(item.vetorial is not None for item in resposta.itens)
    for item in resposta.itens:
        for posicao in (item.lexico, item.vetorial):
            if posicao is not None:
                assert posicao.posicao >= 1


def test_o_item_das_duas_pernas_sobe_acima_do_de_uma_so(conn, embeddador):
    """A única coisa que a fusão sabe fazer, agora no caminho servido e não só
    na função pura de §8.

    `recuperados=3` e não o padrão: com o corpus inteiro cabendo nas duas pernas
    não existe item de uma perna só, e o teste passaria sem comparar nada — o
    modo de falha clássico de um teste de fusão. Três candidatos por perna sobre
    seis chunks é o menor recorte em que as duas listas discordam.
    """
    _, chunks = _corpus(conn)
    _embeddar(conn, chunks, embeddador)
    resposta = _hibrida(conn, embeddador=embeddador, recuperados=3, tamanho=20)
    posicoes = {i.chunk_id: n for n, i in enumerate(resposta.itens)}
    nas_duas = [i for i in resposta.itens if i.lexico and i.vetorial]
    numa_so = [i for i in resposta.itens if not (i.lexico and i.vetorial)]
    assert nas_duas and numa_so, "o recorte deixou de separar as duas listas"
    assert (max(posicoes[i.chunk_id] for i in nas_duas)
            < min(posicoes[i.chunk_id] for i in numa_so))
    assert min(i.rrf for i in nas_duas) > max(i.rrf for i in numa_so)


def test_peso_zero_desliga_a_perna_e_ela_nem_roda(conn, embeddador):
    """Desligar antes de buscar, e não depois de fundir: a diferença é uma
    consulta ao banco por requisição."""
    _, chunks = _corpus(conn)
    _embeddar(conn, chunks, embeddador)
    so_vetorial = _hibrida(conn, embeddador=embeddador, pesos=(0.0, 1.0))
    assert [p.nome for p in so_vetorial.pernas] == ["vetorial"]
    assert all(i.lexico is None for i in so_vetorial.itens)
    so_lexical = _hibrida(conn, embeddador=embeddador, pesos=(1.0, 0.0))
    assert [p.nome for p in so_lexical.pernas] == ["lexical"]


# ------------------------------------------------------- a paginação de P-10

def test_pagina_2_nao_repete_a_1(conn):
    _corpus(conn)
    primeira = _hibrida(conn, tamanho=2, pagina=1)
    segunda = _hibrida(conn, tamanho=2, pagina=2)
    assert len(primeira.itens) == 2
    ids_1 = {i.chunk_id for i in primeira.itens}
    ids_2 = {i.chunk_id for i in segunda.itens}
    assert ids_1 and ids_2 and not (ids_1 & ids_2)
    assert primeira.recuperados == segunda.recuperados


def test_a_pagina_e_uma_fatia_da_mesma_ordem(conn):
    """Paginar não pode reordenar: a página 2 é a continuação da 1, e não outra
    busca com outro recorte."""
    _corpus(conn)
    inteira = _hibrida(conn, tamanho=10, pagina=1)
    p1 = _hibrida(conn, tamanho=2, pagina=1)
    p2 = _hibrida(conn, tamanho=2, pagina=2)
    servidos = [i.chunk_id for i in p1.itens] + [i.chunk_id for i in p2.itens]
    assert servidos == [i.chunk_id for i in inteira.itens][:len(servidos)]


def test_pagina_depois_do_fim_e_vazia_e_o_limite_continua_declarado(conn):
    """P-10: pedir a página 40 devolve o fim da lista, e o campo `recuperados`
    diz qual foi o limite. Não é erro, e não é uma lista infinita."""
    _corpus(conn)
    longe = _hibrida(conn, tamanho=2, pagina=40)
    assert longe.itens == []
    assert longe.recuperados > 0
    assert longe.paginas == (longe.recuperados + 1) // 2


def test_o_teto_do_conjunto_recuperado_e_declarado(conn):
    """Recuperar 2 candidatos por perna tem de dizer que recuperou 2 — senão a
    página parece o corpus."""
    _corpus(conn)
    resposta = _hibrida(conn, recuperados=2, tamanho=20)
    assert resposta.teto == 2
    assert resposta.pernas[0].trechos == 2
    assert resposta.no_teto
    # E com o corpus inteiro cabendo nas duas pernas, o teto não pegou.
    folgada = _hibrida(conn, recuperados=100, tamanho=20)
    assert not folgada.no_teto


def test_acordaos_conta_o_conjunto_e_nao_a_pagina(conn):
    """Contar só os da página responderia 'no máximo 20', que não é
    informação."""
    _corpus(conn)
    resposta = _hibrida(conn, tamanho=1)
    assert len(resposta.itens) == 1
    assert resposta.acordaos == 3
    # E numa página vazia depois do fim, onde o atalho de "o conjunto cabe na
    # página" é verdadeiro sobre o tamanho e falso sobre a página servida.
    vazia = _hibrida(conn, tamanho=20, pagina=40)
    assert vazia.itens == [] and vazia.acordaos == 3


# ----------------------------------------------------- os filtros, no caminho

def test_o_filtro_entra_dentro_da_perna_e_nao_esvazia_a_pagina(conn):
    """O erro que D-036 nomeia, agora no caminho servido: filtrar depois do
    `LIMIT` devolveria a página vazia."""
    (a, b, c), _ = _corpus(conn)
    resposta = _hibrida(conn, filtros=f.Filtros(colegiado=("Camara Teste",)),
                        recuperados=2, tamanho=20)
    assert resposta.itens
    assert {i.acordao.acordao_id for i in resposta.itens} <= {str(b), str(c)}


def test_filtro_de_secao_recorta_por_chunk(conn):
    _corpus(conn)
    resposta = _hibrida(conn, filtros=f.Filtros(secao=("RELATORIO",)))
    assert resposta.itens
    assert {i.secao for i in resposta.itens} == {"RELATORIO"}


# --------------------------------------------------- o acórdão e as seções

def test_acordao_traz_metadados_e_secoes(conn):
    (a, _, _), _ = _corpus(conn)
    dados = busca.acordao(conn, a, versao=VERSAO)
    assert dados["acordao"].num == 7777
    assert [s["secao"] for s in dados["secoes"]] == ["VOTO"]
    assert dados["secoes"][0]["chunks"] == 3
    assert busca.acordao(conn, uuid.uuid4(), versao=VERSAO) is None


def test_secao_traz_o_inteiro_teor_e_as_fronteiras_dos_chunks(conn):
    """É o que a Fase 3 destaca: o texto inteiro mais os offsets, para pintar um
    sobre o outro sem uma requisição por trecho."""
    (a, _, _), _ = _corpus(conn)
    dados = busca.secao(conn, a, "VOTO", versao=VERSAO)
    assert dados["n_chars"] == len(dados["texto"])
    assert len(dados["chunks"]) == 3
    for pedaco in dados["chunks"]:
        fatia = dados["texto"][pedaco["char_inicio"]:pedaco["char_fim"]]
        assert fatia and not fatia.startswith("\n")
    assert busca.secao(conn, a, "QUORUM", versao=VERSAO) is None


# ------------------------------------------------------------------- saúde

def test_saude_declara_cobertura_e_versao(conn):
    dados = busca.saude(conn, versao=VERSAO)
    assert dados["banco"] and dados["versao_chunking"] == VERSAO
    assert "cobertura" in dados and "problemas" in dados
    # Sem vetor nenhum desta versão, a API responde com uma perna — e tem de
    # dizer isso, que é a razão de `/saude` existir em §10.
    assert any("perna lexical" in p for p in dados["problemas"])

"""Localização do gold de trecho (P-8): sondas, offsets, fusão e ambiguidade.

Mesma disciplina dos outros: a localização é função pura sobre texto e roda
sempre; o que toca o banco pula se o Postgres não estiver de pé, trabalha num
acórdão sintético de 2099 e limpa o que criou — o gabarito de verdade (2.423
teses, 10.688 faixas) tem de sobreviver intacto a rodar a suíte.
"""

from __future__ import annotations

import uuid

import pytest

from teiu import gold

URL_TESTE = "teste://sintetico/gold-teste.csv"
CHAVE_ACORDAO = "TESTE-GOLD-ACORDAO"
ANO = 2099


# ------------------------------------------------------------- sondas

def test_sondas_saem_das_quatro_posicoes():
    texto = "".join(f"{i:04d}." for i in range(200))   # 1.000 caracteres
    janelas = gold.sondas(texto)
    assert len(janelas) == 4
    for posicao, janela in zip(gold.POSICOES, janelas):
        assert len(janela) == gold.TAMANHO_SONDA
        assert texto[int(1000 * posicao):int(1000 * posicao) + 80] == janela


def test_sonda_nao_sai_pela_direita():
    """A 80% de um texto de 100, uma janela de 80 começaria em 80 e estouraria."""
    texto = "x" * 60 + "".join(f"{i:02d}" for i in range(20))   # 100 caracteres
    for janela in gold.sondas(texto):
        assert len(janela) == gold.TAMANHO_SONDA
        assert janela in texto


def test_excerto_curto_vira_uma_sonda_so():
    assert gold.sondas("tese curtíssima") == ["tese curtíssima"]
    assert gold.sondas("") == []


def test_janelas_identicas_sao_deduplicadas():
    # Texto de 81 caracteres: as quatro posições produzem quase a mesma janela.
    janelas = gold.sondas("a" * 81)
    assert len(janelas) == 1, "a mesma janela não pode contar quatro vezes"


# ------------------------------------------------------------- localização

def _secao(marcador: str, tamanho: int = 3000) -> str:
    """Texto sintético com marcador embutido — determinístico e sem repetição."""
    return "".join(f"{marcador}{i:05d} palavra{i} " for i in range(tamanho // 20))


def test_localiza_excerto_montado_com_elisao():
    """O caso real: o excerto é montagem, não fatia contígua (§2.2)."""
    texto = _secao("V")
    # Duas passagens distantes, costuradas com rótulo e elisão no meio — que é
    # exatamente o que o editor do TCU faz.
    primeira, segunda = texto[400:700], texto[2000:2300]
    excerto = f"Voto:\n\n{primeira}\n\n[...]\n\n{segunda}"

    local = gold.localizar(excerto, [("voto", texto)])
    assert local.faixas, "as sondas de dentro das passagens tinham de casar"
    for faixa in local.faixas:
        assert faixa.chave_secao == "voto"
        # A invariante que `./teiu verificar` confere no banco.
        assert texto[faixa.char_inicio:faixa.char_fim] in excerto
    # A costura em si não vira ouro: nenhuma faixa cobre o vão entre as passagens.
    assert not any(f.char_inicio < 700 < f.char_fim for f in local.faixas)


def test_sonda_que_cai_sobre_edicao_editorial_nao_casa():
    """A anonimização do TCU (`[contratada]`) quebra a janela — e é o motivo
    medido das três teses não-localizadas do recorte."""
    texto = _secao("R")
    trecho = texto[500:900]
    excerto = trecho[:200] + "[contratada]" + trecho[212:]

    local = gold.localizar(excerto, [("relatorio", texto)])
    assert local.extraidas == 4
    assert local.casadas < 4, "a sonda que cruza a substituição não pode casar"


def test_ambiguidade_grava_todas_as_ocorrencias():
    """Trecho que aparece no RELATORIO e no VOTO: as duas cópias são ouro.

    90% da ambiguidade medida é este padrão — o voto transcreve a instrução —,
    e recuperar qualquer uma das cópias é resposta certa (D-029).
    """
    texto = _secao("X")
    excerto = texto[600:1400]
    local = gold.localizar(excerto, [("relatorio", texto), ("voto", texto)])

    assert local.ambiguas == local.casadas > 0
    assert {f.chave_secao for f in local.faixas} == {"relatorio", "voto"}


def test_sondas_vizinhas_viram_uma_faixa_so():
    """Excerto curto e contíguo: as quatro janelas se sobrepõem na seção."""
    texto = _secao("C")
    excerto = texto[1000:1300]              # 300 chars: as janelas se tocam
    local = gold.localizar(excerto, [("voto", texto)])

    assert len(local.faixas) == 1, "faixas que se tocam não podem virar quatro linhas"
    faixa = local.faixas[0]
    assert (faixa.char_inicio, faixa.char_fim) == (1060, 1300)
    assert faixa.sondas == 4
    assert texto[faixa.char_inicio:faixa.char_fim] in excerto


def test_fusao_nao_atravessa_texto_que_o_excerto_nao_traz():
    """A guarda que mantém a invariante do `verificar` verdadeira por construção.

    Duas faixas que se tocam na seção, mas cujo texto entre elas foi elidido no
    excerto, não podem virar uma faixa só — a faixa fundida conteria trecho que
    o TCU não selecionou.
    """
    texto = "0123456789" * 10
    # Os intervalos são (início, fim, ordem da sonda que os produziu).
    excerto = "não contém a emenda das duas"
    fundidas = gold._fundir([(0, 20, 0), (10, 30, 1)], texto, excerto)
    assert fundidas == [(0, 20, 1), (10, 30, 1)]

    fundidas = gold._fundir([(0, 20, 0), (10, 30, 1)], texto, f"pré {texto[0:30]} pós")
    assert fundidas == [(0, 30, 2)]

    # Ocorrências sobrepostas da MESMA sonda viram uma faixa de uma sonda só —
    # é o que impede o pontilhado repetitivo de virar gold com peso vinte.
    fundidas = gold._fundir([(0, 20, 0), (5, 25, 0)], texto, texto[0:25])
    assert fundidas == [(0, 25, 1)]


def test_teto_de_ocorrencias():
    local = gold.localizar("ab" * 60, [("s", "ab" * 4000)], limite=5)
    assert len(local.faixas) <= 5


def test_diagnosticar_acha_a_borda_da_edicao():
    texto = "início " + "P" * 200 + " fim"
    sonda = "P" * 40 + "[anonimizado]" + "P" * 27
    prefixo, sufixo = gold.diagnosticar(sonda, [texto])
    assert prefixo >= 40 and sufixo >= 27
    # Sem nada em comum, o diagnóstico tem de ser pequeno — e não zero, porque
    # um caractere solto quase sempre aparece em qualquer texto. É a distância
    # entre "a janela caiu sobre uma edição" e "o trecho não está aqui".
    perdido = gold.diagnosticar("zzz-qqq-www", [texto])
    assert max(perdido) <= 2


# ------------------------------------------------------------- contra o banco

def _limpar(conexao) -> None:
    with conexao.cursor() as cur:
        cur.execute("DELETE FROM jurisprudencia_selecionada WHERE arquivo_origem = %s",
                    (URL_TESTE,))
        cur.execute("DELETE FROM acordaos WHERE chave_origem = %s", (CHAVE_ACORDAO,))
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
    with conexao.cursor() as cur:
        cur.execute("SELECT to_regclass('avaliacao_gold')")
        if cur.fetchone()[0] is None:
            conexao.close()
            pytest.skip("migração 004 não aplicada")
    _limpar(conexao)
    yield conexao
    _limpar(conexao)
    conexao.close()


def _montar_acordao(conn, texto_voto: str, texto_relatorio: str) -> uuid.UUID:
    acordao_id = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ingestao_arquivos (arquivo_url, base, status)"
            " VALUES (%s, 'teste', 'concluido') ON CONFLICT DO NOTHING",
            (URL_TESTE,),
        )
        cur.execute(
            "INSERT INTO acordaos (id, tribunal, chave_origem, num_acordao,"
            " ano_acordao, colegiado, arquivo_origem, hash_conteudo)"
            " VALUES (%s, 'TCU', %s, 7777, %s, 'Plenário de Teste', %s, %s)",
            (acordao_id, CHAVE_ACORDAO, ANO, URL_TESTE, "0" * 64),
        )
        for ordem, (secao, texto) in enumerate(
            [("RELATORIO", texto_relatorio), ("VOTO", texto_voto)]
        ):
            cur.execute(
                "INSERT INTO acordao_secoes (acordao_id, secao, ordem, texto, n_chars)"
                " VALUES (%s, %s, %s, %s, %s)",
                (acordao_id, secao, ordem, texto, len(texto)),
            )
    conn.commit()
    return acordao_id


def _inserir_tese(conn, acordao_id, chave: str, excerto: str) -> uuid.UUID:
    tese_id = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO jurisprudencia_selecionada (id, chave_origem, num_acordao,"
            " ano_acordao, colegiado, enunciado, excerto, acordao_id, arquivo_origem,"
            " hash_conteudo) VALUES (%s, %s, 7777, %s, 'Plenário de Teste', %s, %s,"
            " %s, %s, %s)",
            (tese_id, chave, ANO, f"consulta de {chave}", excerto, acordao_id,
             URL_TESTE, "0" * 64),
        )
    conn.commit()
    return tese_id


def test_gold_gravado_e_reescrito(conn):
    voto = _secao("V")
    relatorio = _secao("R")
    acordao_id = _montar_acordao(conn, voto, relatorio)
    achavel = _inserir_tese(conn, acordao_id, "G-1",
                            f"Voto:\n\n{voto[400:700]}\n\n[...]\n\n{voto[2000:2300]}")
    perdida = _inserir_tese(conn, acordao_id, "G-2",
                            "texto que não existe em lugar nenhum deste acórdão " * 20)

    resultado = gold.localizar_recorte(conn, ano_inicial=ANO, silencioso=True)
    assert (resultado.teses, resultado.localizadas, resultado.sem_par) == (2, 1, 0)
    assert resultado.nao_localizadas and resultado.nao_localizadas[0].num_acordao == 7777

    with conn.cursor() as cur:
        cur.execute(
            "SELECT g.char_inicio, g.char_fim, g.sondas, s.secao"
            "  FROM avaliacao_gold g JOIN acordao_secoes s ON s.id = g.secao_id"
            " WHERE g.tese_id = %s ORDER BY g.char_inicio", (achavel,),
        )
        faixas = cur.fetchall()
        cur.execute("SELECT count(*) FROM avaliacao_gold WHERE tese_id = %s", (perdida,))
        assert cur.fetchone()[0] == 0

    assert faixas, "a tese localizada tinha de deixar faixa no banco"
    for inicio, fim, sondas, secao in faixas:
        assert secao == "VOTO"
        assert voto[inicio:fim] in achavel_excerto(conn, achavel)
        assert 1 <= sondas <= 4

    # Recalcular é idempotente e não duplica: a chave primária é
    # (tese, seção, char_inicio), e a tabela é reescrita, não acrescida.
    de_novo = gold.localizar_recorte(conn, ano_inicial=ANO, silencioso=True)
    assert de_novo.faixas == resultado.faixas
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM avaliacao_gold WHERE tese_id = %s", (achavel,))
        assert cur.fetchone()[0] == len(faixas)


def achavel_excerto(conn, tese_id) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT excerto FROM jurisprudencia_selecionada WHERE id = %s",
                    (tese_id,))
        return cur.fetchone()[0]


def test_recorte_do_gold_nao_passa_do_ano_pedido(conn):
    """Reescrever o gold de 2099 não pode encostar no gold real de 2022+."""
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM avaliacao_gold g"
                    " JOIN jurisprudencia_selecionada js ON js.id = g.tese_id"
                    " WHERE js.ano_acordao < %s", (ANO,))
        antes = cur.fetchone()[0]

    voto = _secao("V")
    acordao_id = _montar_acordao(conn, voto, _secao("R"))
    _inserir_tese(conn, acordao_id, "G-3", voto[1000:1300])
    gold.localizar_recorte(conn, ano_inicial=ANO, silencioso=True)

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM avaliacao_gold g"
                    " JOIN jurisprudencia_selecionada js ON js.id = g.tese_id"
                    " WHERE js.ano_acordao < %s", (ANO,))
        assert cur.fetchone()[0] == antes

"""Carga do gabarito da Fase 2: diff por registro, casamento e descartes.

Mesma disciplina do teste de ingestão — as funções puras rodam sempre, e o que
toca o banco pula se o Postgres não estiver de pé. Trabalha num `arquivo_origem`
sintético e num acórdão sintético, e limpa os dois: o gabarito de verdade
(17.754 teses) tem de sobreviver intacto a rodar a suíte.
"""

from __future__ import annotations

import csv
from datetime import date

import pytest

from teiu import avaliacao
from teiu.manifesto import ArquivoManifesto

URL_TESTE = "teste://sintetico/jurisprudencia-selecionada-teste.csv"
CHAVE_ACORDAO = "TESTE-JS-ACORDAO"


# ------------------------------------------------------------ funções puras

def test_arquivo_do_manifesto():
    arquivos = [
        ArquivoManifesto("Acórdãos", 2024, "1 GB", "http://x/acordao-2024.csv"),
        ArquivoManifesto(avaliacao.BASE, None, "111.58 MB", "http://x/js.csv"),
        ArquivoManifesto("Súmulas", None, "800 KB", "http://x/sumula.csv"),
    ]
    escolhido = avaliacao.arquivo_do_manifesto(arquivos)
    assert escolhido is not None and escolhido.url == "http://x/js.csv"
    assert avaliacao.arquivo_do_manifesto(arquivos[:1]) is None


def test_colunas_esperadas_sao_as_21_do_tcu():
    # O layout é o contrato com o TCU: mudou, a carga tem de parar em vez de
    # gravar campo trocado. O teste guarda o número e a ordem.
    assert len(avaliacao.COLUNAS_ESPERADAS) == 21
    assert avaliacao.COLUNAS_ESPERADAS[0] == "KEY"
    assert avaliacao.COLUNAS_ESPERADAS[7:9] == ["ENUNCIADO", "EXCERTO"]


# ------------------------------------------------------------- contra o banco

def _linha(chave: str, enunciado: str, **campos) -> dict:
    valores = {nome: "" for nome in avaliacao.COLUNAS_ESPERADAS}
    valores.update({
        "KEY": chave,
        "NUMACORDAO": "9998",
        "ANOACORDAO": "2099",
        "COLEGIADO": "Plenário de Teste",
        "AREA": "Direito Processual",
        "ENUNCIADO": enunciado,
        "EXCERTO": f"<p><b>Voto:</b> {enunciado}</p>",
        "DATASESSAOFORMATADA": "20/03/2099",
        "AUTORTESE": "MINISTRO DE TESTE",
        "PARADIGMATICO": "CONSULTA",
    })
    valores.update(campos)
    return valores


def _escrever_csv(caminho, linhas: list[dict]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f, delimiter="|", quotechar='"',
                              quoting=csv.QUOTE_ALL, lineterminator="\n")
        escritor.writerow(avaliacao.COLUNAS_ESPERADAS)
        for linha in linhas:
            escritor.writerow([linha[nome] for nome in avaliacao.COLUNAS_ESPERADAS])


def _limpar(conexao) -> None:
    with conexao.cursor() as cur:
        # Ordem importa: as duas tabelas referenciam `ingestao_arquivos`.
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
        cur.execute("SELECT to_regclass('jurisprudencia_selecionada')")
        if cur.fetchone()[0] is None:
            conexao.close()
            pytest.skip("migração 004 não aplicada")
    _limpar(conexao)
    yield conexao
    _limpar(conexao)
    conexao.close()


@pytest.fixture
def arquivo():
    return ArquivoManifesto(base=avaliacao.BASE, ano=None,
                            tamanho_texto="1 KB", url=URL_TESTE)


def _carregar(conn, arquivo, caminho, linhas):
    _escrever_csv(caminho, linhas)
    return avaliacao.carregar_arquivo(conn, arquivo, caminho, "hash-fake", silencioso=True)


def test_diff_incremental(conn, arquivo, tmp_path):
    caminho = tmp_path / "js.csv"

    est = _carregar(conn, arquivo, caminho, [
        _linha("T-1", "primeira tese"),
        _linha("T-2", "segunda tese"),
        _linha("T-3", "terceira tese"),
    ])
    assert (est.novos, est.alterados, est.intactos, est.removidos) == (3, 0, 0, 0)

    with conn.cursor() as cur:
        cur.execute("SELECT chave_origem, criado_em FROM jurisprudencia_selecionada"
                    " WHERE arquivo_origem = %s", (URL_TESTE,))
        criadas = dict(cur.fetchall())
    assert set(criadas) == {"T-1", "T-2", "T-3"}

    # Mesmo conteúdo: nada é tocado — é o que preserva o gold de trecho (P-8).
    est = _carregar(conn, arquivo, caminho, [
        _linha("T-1", "primeira tese"),
        _linha("T-2", "segunda tese"),
        _linha("T-3", "terceira tese"),
    ])
    assert (est.novos, est.alterados, est.intactos, est.removidos) == (0, 0, 3, 0)

    est = _carregar(conn, arquivo, caminho, [
        _linha("T-1", "primeira tese REVISTA"),
        _linha("T-3", "terceira tese"),
        _linha("T-4", "quarta tese"),
    ])
    assert (est.novos, est.alterados, est.intactos, est.removidos) == (1, 1, 1, 1)

    with conn.cursor() as cur:
        cur.execute("SELECT chave_origem, enunciado, criado_em"
                    "  FROM jurisprudencia_selecionada WHERE arquivo_origem = %s",
                    (URL_TESTE,))
        agora = {chave: (enunciado, criado) for chave, enunciado, criado in cur.fetchall()}

    assert set(agora) == {"T-1", "T-3", "T-4"}, "T-2 devia ter sumido"
    assert agora["T-1"][0] == "primeira tese REVISTA"
    assert agora["T-1"][1] == criadas["T-1"], "criado_em da alterada devia ser preservado"
    assert agora["T-3"][1] == criadas["T-3"], "intacta não podia ser reescrita"


def test_reconciliacao_nao_passa_do_arquivo(conn, arquivo, tmp_path):
    """Um CSV vazio deste arquivo não pode levar o gabarito de verdade junto."""
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM jurisprudencia_selecionada"
                    " WHERE arquivo_origem <> %s", (URL_TESTE,))
        outras = cur.fetchone()[0]

    caminho = tmp_path / "js.csv"
    _carregar(conn, arquivo, caminho, [_linha("T-7", "tese que vai sumir")])
    est = _carregar(conn, arquivo, caminho, [])
    assert est.removidos == 1

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM jurisprudencia_selecionada"
                    " WHERE arquivo_origem <> %s", (URL_TESTE,))
        assert cur.fetchone()[0] == outras


def test_campos_convertidos_e_html_removido(conn, arquivo, tmp_path):
    caminho = tmp_path / "js.csv"
    _carregar(conn, arquivo, caminho, [
        _linha("T-8", "tese com marcação", NUMSUMULA="", PARADIGMATICO=""),
    ])
    with conn.cursor() as cur:
        cur.execute(
            "SELECT enunciado, excerto, data_sessao, num_acordao, ano_acordao,"
            "       paradigmatico, num_sumula"
            "  FROM jurisprudencia_selecionada WHERE chave_origem = 'T-8'"
        )
        (enunciado, excerto, data_sessao, num, ano, paradigmatico,
         sumula) = cur.fetchone()

    assert "<" not in excerto and "Voto:" in excerto, "o HTML do EXCERTO tem de sair"
    assert enunciado == "tese com marcação"
    assert data_sessao == date(2099, 3, 20)
    assert (num, ano) == (9998, 2099)
    # PARADIGMATICO é categoria, não marca: vazio vira NULL, e não `false`.
    assert paradigmatico is None and sumula is None


def test_tese_sem_texto_nao_entra_mas_e_contada(conn, arquivo, tmp_path):
    caminho = tmp_path / "js.csv"
    est = _carregar(conn, arquivo, caminho, [
        _linha("T-10", "tese boa"),
        _linha("T-11", "tese sem excerto", EXCERTO=""),
        _linha("T-12", "", ENUNCIADO=""),
    ])
    assert (est.novos, est.sem_texto) == (1, 2)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM jurisprudencia_selecionada"
                    " WHERE arquivo_origem = %s", (URL_TESTE,))
        assert cur.fetchone()[0] == 1


def test_casamento_pela_tripla(conn, arquivo, tmp_path):
    import uuid

    caminho = tmp_path / "js.csv"
    _carregar(conn, arquivo, caminho, [
        _linha("T-20", "tese que casa"),
        _linha("T-21", "tese de outro colegiado", COLEGIADO="Câmara Inexistente"),
    ])

    # O acórdão entra depois das teses de propósito: é a ordem que o comando
    # enfrenta quando o corpus cresce e uma tese que não tinha par passa a ter.
    acordao_id = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO acordaos (id, tribunal, chave_origem, num_acordao,"
            " ano_acordao, colegiado, arquivo_origem, hash_conteudo)"
            " VALUES (%s, 'TCU', %s, 9998, 2099, 'Plenário de Teste', %s, %s)",
            (acordao_id, CHAVE_ACORDAO, URL_TESTE, "0" * 64),
        )
    conn.commit()

    assert avaliacao.casar_com_corpus(conn) == 1
    with conn.cursor() as cur:
        cur.execute("SELECT chave_origem, acordao_id FROM jurisprudencia_selecionada"
                    " WHERE arquivo_origem = %s", (URL_TESTE,))
        vinculos = dict(cur.fetchall())
    assert vinculos["T-20"] == acordao_id
    assert vinculos["T-21"] is None, "colegiado diferente não pode casar"

    # Idempotente: rodar de novo não reescreve nada.
    assert avaliacao.casar_com_corpus(conn) == 0

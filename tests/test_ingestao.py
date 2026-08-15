"""Classificação de registros e o diff incremental de D-022.

As funções puras rodam sempre. O teste do diff usa o Postgres de verdade — é o
que prova o critério de pronto nº 3 da Fase 1 — e pula se o banco não estiver de
pé. Trabalha num `arquivo_origem` sintético, e limpa o que criou.
"""

from __future__ import annotations

import csv
from datetime import date, datetime

import pytest

from teiu import ingestao
from teiu.manifesto import ArquivoManifesto

URL_TESTE = "teste://sintetico/acordao-completo-teste.csv"


# ------------------------------------------------------------ funções puras

def test_classificar():
    conhecidos = {"A": ("hash-a", datetime.now()), "B": ("hash-b", datetime.now())}
    assert ingestao.classificar("A", "hash-a", conhecidos) == "INTACTO"
    assert ingestao.classificar("A", "outro", conhecidos) == "ALTERADO"
    assert ingestao.classificar("Z", "qualquer", conhecidos) == "NOVO"


def test_sigiloso():
    assert ingestao._eh_sigiloso("SIGILOSO")
    assert ingestao._eh_sigiloso("processo sigiloso")
    assert not ingestao._eh_sigiloso("PÚBLICO")
    assert not ingestao._eh_sigiloso(None)


def test_conversoes():
    assert ingestao._data("20/03/2024") == date(2024, 3, 20)
    assert ingestao._data("2024-03-20") is None
    assert ingestao._data("") is None
    assert ingestao._inteiro(" 1234 ") == 1234
    assert ingestao._inteiro("12/34") is None
    assert ingestao._txt("  x  ") == "x"
    assert ingestao._txt("   ") is None


# ------------------------------------------------------- diff contra o banco

def _linha(chave: str, sumario: str, situacao: str = "PÚBLICO") -> dict:
    valores = {nome: "" for nome in ingestao.COLUNAS_ESPERADAS}
    valores.update({
        "KEY": chave,
        "TIPO": "ACÓRDÃO",
        "NUMACORDAO": "9999",
        "ANOACORDAO": "2099",
        "COLEGIADO": "Plenário",
        "DATASESSAO": "20/03/2099",
        "RELATOR": "Ministro de Teste",
        "SITUACAO": situacao,
        "PROC": "000.000/2099-0",
        "SUMARIO": f"<p>{sumario}</p>",
        "ACORDAO": f"<p>ACORDAM os Ministros: {sumario}</p>",
    })
    return valores


def _escrever_csv(caminho, linhas: list[dict]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f, delimiter="|", quotechar='"',
                              quoting=csv.QUOTE_ALL, lineterminator="\n")
        escritor.writerow(ingestao.COLUNAS_ESPERADAS)
        for linha in linhas:
            escritor.writerow([linha[nome] for nome in ingestao.COLUNAS_ESPERADAS])


@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    from teiu import config
    try:
        conexao = psycopg.connect(config.DSN, connect_timeout=3)
    except Exception as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conexao.cursor() as cur:
        cur.execute("DELETE FROM acordaos WHERE arquivo_origem = %s", (URL_TESTE,))
        cur.execute("DELETE FROM ingestao_arquivos WHERE arquivo_url = %s", (URL_TESTE,))
    conexao.commit()
    yield conexao
    with conexao.cursor() as cur:
        cur.execute("DELETE FROM acordaos WHERE arquivo_origem = %s", (URL_TESTE,))
        cur.execute("DELETE FROM ingestao_arquivos WHERE arquivo_url = %s", (URL_TESTE,))
    conexao.commit()
    conexao.close()


@pytest.fixture
def arquivo():
    return ArquivoManifesto(base="Teste", ano=2099, tamanho_texto="1 KB", url=URL_TESTE)


def _carregar(conn, arquivo, caminho, linhas):
    _escrever_csv(caminho, linhas)
    return ingestao.carregar_arquivo(conn, arquivo, caminho, "hash-fake", silencioso=True)


def test_diff_incremental(conn, arquivo, tmp_path):
    caminho = tmp_path / "teste.csv"

    # 1. Carga inicial: tudo novo.
    est = _carregar(conn, arquivo, caminho, [
        _linha("T-1", "primeiro"),
        _linha("T-2", "segundo"),
        _linha("T-3", "terceiro"),
    ])
    assert (est.novos, est.alterados, est.intactos, est.removidos) == (3, 0, 0, 0)

    with conn.cursor() as cur:
        cur.execute("SELECT chave_origem, criado_em FROM acordaos"
                    " WHERE arquivo_origem = %s ORDER BY chave_origem", (URL_TESTE,))
        criados = dict(cur.fetchall())
    assert set(criados) == {"T-1", "T-2", "T-3"}

    # 2. Mesmo conteúdo: nada é tocado.
    est = _carregar(conn, arquivo, caminho, [
        _linha("T-1", "primeiro"),
        _linha("T-2", "segundo"),
        _linha("T-3", "terceiro"),
    ])
    assert (est.novos, est.alterados, est.intactos, est.removidos) == (0, 0, 3, 0)

    # 3. Um alterado, um removido, um novo, um intacto.
    est = _carregar(conn, arquivo, caminho, [
        _linha("T-1", "primeiro RETIFICADO"),
        _linha("T-3", "terceiro"),
        _linha("T-4", "quarto"),
    ])
    assert (est.novos, est.alterados, est.intactos, est.removidos) == (1, 1, 1, 1)

    with conn.cursor() as cur:
        cur.execute("SELECT chave_origem, sumario, criado_em FROM acordaos"
                    " WHERE arquivo_origem = %s ORDER BY chave_origem", (URL_TESTE,))
        linhas = {chave: (sumario, criado) for chave, sumario, criado in cur.fetchall()}

    assert set(linhas) == {"T-1", "T-3", "T-4"}, "T-2 devia ter sumido"
    assert linhas["T-1"][0] == "primeiro RETIFICADO"
    assert linhas["T-1"][1] == criados["T-1"], "criado_em do alterado devia ser preservado"
    assert linhas["T-3"][1] == criados["T-3"], "intacto não podia ser reescrito"


def test_sigiloso_carregado_antes_e_removido_depois(conn, arquivo, tmp_path):
    caminho = tmp_path / "teste.csv"

    est = _carregar(conn, arquivo, caminho, [_linha("T-9", "público")])
    assert est.novos == 1

    # O TCU marcou o processo como sigiloso: some do banco (D-013).
    est = _carregar(conn, arquivo, caminho,
                    [_linha("T-9", "público", situacao="SIGILOSO")])
    assert (est.sigilosos, est.removidos) == (1, 1)

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM acordaos WHERE arquivo_origem = %s", (URL_TESTE,))
        assert cur.fetchone()[0] == 0


def test_secoes_cascateiam_no_alterado(conn, arquivo, tmp_path):
    caminho = tmp_path / "teste.csv"
    _carregar(conn, arquivo, caminho, [_linha("T-5", "antes")])

    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM acordao_secoes s JOIN acordaos a ON a.id = s.acordao_id"
            " WHERE a.arquivo_origem = %s", (URL_TESTE,))
        antes = cur.fetchone()[0]
    assert antes == 2  # SUMARIO e ACORDAO

    _carregar(conn, arquivo, caminho, [_linha("T-5", "depois")])
    with conn.cursor() as cur:
        cur.execute(
            "SELECT s.texto FROM acordao_secoes s JOIN acordaos a ON a.id = s.acordao_id"
            " WHERE a.arquivo_origem = %s AND s.secao = 'SUMARIO'", (URL_TESTE,))
        assert cur.fetchone()[0] == "depois"

"""O prefixo contextual precisa degradar sem deixar rastro de campo ausente."""

from __future__ import annotations

from datetime import date

from teiu import prefixo

COMPLETO = dict(
    secao="VOTO",
    num_acordao=1234,
    ano_acordao=2024,
    colegiado="Plenário",
    relator="Ministro Fulano de Tal",
    data_sessao=date(2024, 3, 20),
    processo="012.031/2024-7",
    tipo_processo="Tomada de Contas Especial",
    assunto="Licitação. Inexigibilidade.",
)


def test_completo():
    texto = prefixo.montar(**COMPLETO)
    assert "Acórdão 1234/2024" in texto
    assert "Plenário" in texto
    assert "Rel. Ministro Fulano de Tal" in texto
    assert "sessão de 20/03/2024" in texto
    assert "Processo 012.031/2024-7 — Tomada de Contas Especial." in texto
    assert "Licitação. Inexigibilidade." in texto
    assert texto.endswith("Trecho da seção voto.")


def test_acordao_de_relacao_sem_assunto_nem_tipo():
    # Perfil dos 73% do corpus: metadados mínimos.
    texto = prefixo.montar(
        secao="ACORDAO",
        num_acordao=99,
        ano_acordao=2024,
        colegiado="Primeira Câmara",
        relator="Ministra Beltrana",
        data_sessao=date(2024, 5, 2),
        processo="001.002/2024-1",
    )
    assert "—" in texto
    assert texto.count("\n") == 2
    assert texto.endswith("Trecho da seção acórdão.")


def test_nenhum_campo_alem_da_secao():
    texto = prefixo.montar(secao="SUMARIO")
    assert texto == "Trecho da seção sumário."


def test_nunca_vaza_none_ou_vazio():
    for campos in (
        dict(secao="VOTO", relator=None, colegiado="", assunto="   "),
        dict(secao="VOTO", num_acordao=None, ano_acordao=2024),
        dict(secao="VOTO", processo="", tipo_processo="Representação"),
    ):
        texto = prefixo.montar(**campos)
        assert "None" not in texto
        assert ", ," not in texto
        assert "  " not in texto
        assert not any(linha.strip() == "" for linha in texto.splitlines())


def test_secao_desconhecida_nao_quebra():
    assert prefixo.montar(secao="ANEXO").endswith("Trecho da seção anexo.")


def test_e_deterministico():
    assert prefixo.montar(**COMPLETO) == prefixo.montar(**COMPLETO)

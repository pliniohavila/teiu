"""A limpeza sustenta os offsets: o que ela produz é o que vira fatia de chunk."""

from __future__ import annotations

from teiu.limpeza import limpar, tem_html


def test_paragrafo_sobrevive():
    bruto = "<p>VISTOS, relatados e discutidos.</p><p>ACORDAM os Ministros.</p>"
    assert limpar(bruto) == "VISTOS, relatados e discutidos.\n\nACORDAM os Ministros."


def test_entidades_viram_caractere():
    assert limpar("<p>a&nbsp;b &amp; c</p>") == "a b & c"


def test_html_malformado_nao_perde_o_registro():
    bruto = "<p>texto <b>sem fechar <<< e com lixo</p>"
    resultado = limpar(bruto)
    assert "texto" in resultado
    assert "<b>" not in resultado


def test_espacos_colapsam_mas_paragrafo_nao():
    assert limpar("<p>a   \t b</p>\n\n\n\n<p>c</p>") == "a b\n\nc"


def test_vazio():
    assert limpar(None) == ""
    assert limpar("") == ""
    assert limpar("<p></p>") == ""


def test_sem_borda_de_espaco():
    # O chunker depende disso: a seção começa em 0 e termina em len(texto).
    resultado = limpar("  <p>  conteúdo  </p>  ")
    assert resultado == resultado.strip()


def test_deteccao_de_html():
    assert tem_html("<p>x</p>")
    assert not tem_html("texto puro")
    assert not tem_html(None)

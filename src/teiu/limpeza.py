"""Remoção de HTML preservando estrutura de parágrafos.

Os campos de texto do CSV do TCU vêm marcados em HTML (`<p>VISTOS, relatados
e discutidos estes autos...`). A estrutura de parágrafos precisa sobreviver:
é ela que sustenta os offsets de citação (JUR07) na Fase 1.

Usa html.parser da stdlib em vez de lxml/BeautifulSoup — o markup é simples e
não vale uma dependência nativa.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

# Tags que implicam quebra de bloco no texto resultante.
_BLOCO = {
    "p", "div", "br", "li", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "section", "article", "ul", "ol", "hr",
}

_ESPACOS = re.compile(r"[ \t\xa0]+")
_QUEBRAS = re.compile(r"\n{3,}")


class _Extrator(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in _BLOCO:
            self.partes.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCO:
            self.partes.append("\n")

    def handle_data(self, data: str) -> None:
        self.partes.append(data)

    def texto(self) -> str:
        return "".join(self.partes)


def limpar(bruto: str | None) -> str:
    """Converte um campo HTML do TCU em texto limpo e normalizado."""
    if not bruto:
        return ""
    extrator = _Extrator()
    try:
        extrator.feed(bruto)
        extrator.close()
        texto = extrator.texto()
    except Exception:
        # HTML malformado: cai para remoção bruta de tags em vez de perder o registro.
        texto = re.sub(r"<[^>]*>", " ", bruto)

    texto = _ESPACOS.sub(" ", texto)
    texto = "\n".join(linha.strip() for linha in texto.split("\n"))
    texto = _QUEBRAS.sub("\n\n", texto)
    return texto.strip()


def tem_html(bruto: str | None) -> bool:
    return bool(bruto) and "<" in bruto and ">" in bruto

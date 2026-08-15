"""Leitura do manifesto de arquivos do TCU.

O manifesto é o ponto de entrada obrigatório da ingestão: as URLs de download
não existem no HTML da página (são renderizadas por JavaScript). Ver
docs/referencias-externas.md §1.1.

Formato irregular, e é preciso respeitá-lo:
  linha 1  -> apenas a data de atualização, fora do formato tabular
  linha 2  -> cabeçalho BASE|ANO|TAMANHO|ARQUIVO
  linha 3+ -> dados, delimitados por '|', todos os campos entre aspas
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

import httpx

from . import config

BASE_ACORDAOS = "Acórdãos"


@dataclass(frozen=True)
class ArquivoManifesto:
    base: str
    ano: int | None
    tamanho_texto: str
    url: str

    @property
    def eh_acordao_anual(self) -> bool:
        return self.base == BASE_ACORDAOS and self.ano is not None


def baixar_manifesto() -> tuple[str, list[ArquivoManifesto]]:
    """Devolve (data_atualizacao, arquivos).

    `Accept-Encoding: identity` é obrigatório, não uma preferência. O CDN do TCU
    mantém variantes de cache separadas por codificação, e a variante comprimida
    estava servindo um manifesto de uma semana antes — mesmo status 200, mesmo
    corpo bem-formado, `last-modified` sete dias mais velho. Ver docs/DECISOES.md
    D-005. Os arquivos de dados não têm esse problema (mesmo ETag nas duas
    variantes), então só o manifesto precisa da precaução.
    """
    with httpx.Client(
        timeout=60, follow_redirects=True,
        headers={
            "User-Agent": config.USER_AGENT,
            "Accept-Encoding": "identity",
        },
    ) as cliente:
        resposta = cliente.get(config.MANIFESTO_URL)
        resposta.raise_for_status()
        texto = resposta.text
        ultima_modificacao = resposta.headers.get("last-modified", "?")

    linhas = texto.splitlines()
    if not linhas:
        raise RuntimeError("Manifesto vazio.")

    data_atualizacao = linhas[0].strip().strip('"')

    leitor = csv.reader(io.StringIO("\n".join(linhas[1:])), delimiter="|", quotechar='"')
    cabecalho = next(leitor, None)
    if cabecalho is None or cabecalho[:4] != ["BASE", "ANO", "TAMANHO", "ARQUIVO"]:
        raise RuntimeError(
            f"Cabeçalho inesperado no manifesto: {cabecalho!r}. "
            "O formato do TCU pode ter mudado — revisar antes de prosseguir."
        )

    arquivos: list[ArquivoManifesto] = []
    for linha in leitor:
        if len(linha) < 4:
            continue
        base, ano_txt, tamanho, url = (c.strip() for c in linha[:4])
        if not url:
            continue
        arquivos.append(
            ArquivoManifesto(
                base=base,
                ano=int(ano_txt) if ano_txt.isdigit() else None,
                tamanho_texto=tamanho,
                url=url,
            )
        )
    print(f"  manifesto: {data_atualizacao} (last-modified: {ultima_modificacao})")
    return data_atualizacao, arquivos


def acordaos_do_recorte(
    arquivos: list[ArquivoManifesto], ano_inicial: int | None = None
) -> list[ArquivoManifesto]:
    """Filtra os arquivos anuais de acórdãos dentro do recorte temporal."""
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    selecao = [a for a in arquivos if a.eh_acordao_anual and a.ano >= limite]
    return sorted(selecao, key=lambda a: a.ano)

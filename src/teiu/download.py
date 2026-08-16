"""Download dos CSVs do TCU, com cache em disco.

Baixa apenas o que está no manifesto — nunca varre o site. Ver a nota de
conformidade em docs/referencias-externas.md §1.4.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from . import config
from .manifesto import ArquivoManifesto


def caminho_de(url: str) -> Path:
    """O caminho em cache de uma URL do manifesto — sem precisar do manifesto.

    Quem já tem o registro em `ingestao_arquivos` tem a URL e não precisa de
    rede só para achar o arquivo que já está em disco.
    """
    return config.CACHE_DIR / url.rsplit("/", 1)[-1]


def caminho_local(arquivo: ArquivoManifesto) -> Path:
    return caminho_de(arquivo.url)


def baixar(arquivo: ArquivoManifesto, forcar: bool = False) -> tuple[Path, dict | None]:
    """Baixa o arquivo se ainda não estiver em cache.

    Devolve `(caminho, cabecalhos)`. `cabecalhos` é `None` quando o arquivo veio
    do cache — nesse caso não sabemos o ETag dos bytes que temos em mão, e gravar
    um obtido depois abriria a janela de registrar o ETag de um conteúdo que não
    é o nosso. O ETag da própria resposta do GET não tem esse problema.
    """
    destino = caminho_local(arquivo)
    destino.parent.mkdir(parents=True, exist_ok=True)

    if destino.exists() and not forcar:
        print(f"  cache: {destino.name} ({destino.stat().st_size / 1024**2:,.1f} MB)")
        return destino, None

    parcial = destino.with_suffix(destino.suffix + ".parcial")
    print(f"  baixando {arquivo.url.rsplit('/', 1)[-1]} ({arquivo.tamanho_texto})...")

    with httpx.Client(
        timeout=httpx.Timeout(30.0, read=300.0),
        follow_redirects=True,
        headers={"User-Agent": config.USER_AGENT},
    ) as cliente:
        with cliente.stream("GET", arquivo.url) as resposta:
            resposta.raise_for_status()
            cabecalhos = {
                "etag": resposta.headers.get("etag"),
                "last_modified": resposta.headers.get("last-modified"),
            }
            total = int(resposta.headers.get("content-length", 0))
            baixado = 0
            marco = 0
            with parcial.open("wb") as saida:
                for bloco in resposta.iter_bytes(chunk_size=1 << 20):
                    saida.write(bloco)
                    baixado += len(bloco)
                    if total and baixado * 100 // total >= marco + 10:
                        marco = baixado * 100 // total
                        print(f"    {marco}%", flush=True)

    parcial.replace(destino)
    print(f"  ok: {destino.stat().st_size / 1024**2:,.1f} MB")
    return destino, cabecalhos

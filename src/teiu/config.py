"""Configuração lida de variáveis de ambiente, com fallback para um .env local.

Não usa python-dotenv de propósito: a Fase 0 se compromete a rodar com o mínimo
de dependências possível.
"""

from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _carregar_env(caminho: Path) -> None:
    if not caminho.is_file():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        os.environ.setdefault(chave.strip(), valor.strip())


_carregar_env(RAIZ / ".env")

MANIFESTO_URL = (
    "https://sites.tcu.gov.br/dados-abertos/jurisprudencia/arquivos/"
    "jurisprudencia-arquivos.csv"
)

USER_AGENT = os.environ.get(
    "TEIU_USER_AGENT", "Teiu/0.1 (pesquisa jurisprudencial)"
)

CACHE_DIR = Path(os.environ.get("TEIU_CACHE_DIR", RAIZ / "dados")).expanduser()
RELATORIOS_DIR = RAIZ / "relatorios"

ANO_INICIAL = int(os.environ.get("TEIU_ANO_INICIAL", "2022"))

DSN = (
    f"host={os.environ.get('POSTGRES_HOST', 'localhost')} "
    f"port={os.environ.get('POSTGRES_PORT', '5434')} "
    f"user={os.environ.get('POSTGRES_USER', 'teiu')} "
    f"password={os.environ.get('POSTGRES_PASSWORD', 'teiu')} "
    f"dbname={os.environ.get('POSTGRES_DB', 'teiu')}"
)

VERSAO_PIPELINE = "0.1.0"

# Serviço de embedding (Fase 2, P-2 e P-11). O modelo é o candidato de 384
# dimensões de P-1; trocá-lo por `intfloat/multilingual-e5-base` é o que a etapa
# 8 faz para fechar a dimensão do vetor por medição.
#
# `auto` escolhe a GPU quando ela existe e cai para a CPU quando não —
# **dizendo** que caiu. `cuda` explícito numa máquina sem placa levanta erro em
# vez de degradar 27× em silêncio; ver `embedding.escolher_dispositivo`.
MODELO_EMBEDDING = os.environ.get(
    "TEIU_MODELO_EMBEDDING", "intfloat/multilingual-e5-small"
)
DISPOSITIVO = os.environ.get("TEIU_DISPOSITIVO", "auto")

# Ordem em que as seções nativas do acórdão são armazenadas. A ordem importa:
# é a sequência lógica do documento, e será a base do chunking na Fase 1.
SECOES = [
    "SUMARIO",
    "RELATORIO",
    "VOTO",
    "DECLARACAOVOTO",
    "VOTOCOMPLEMENTAR",
    "VOTOMINISTROREVISOR",
    "ACORDAO",
    "DECISAO",
    "QUORUM",
]

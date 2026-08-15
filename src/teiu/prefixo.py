"""Prefixo contextual determinístico (D-002).

Montado por template a partir dos metadados do próprio CSV, sem LLM. É indexado
junto com o texto do chunk — com peso menor, ver a coluna `tsv` da migração 003 —
para que um trecho isolado nunca perca a referência de origem.

Regra de degradação: 73% do corpus é acórdão de relação, e vários campos vêm
vazios. Cada pedaço some inteiro quando falta o campo; nada de `None` vazando
para dentro do índice.
"""

from __future__ import annotations

from datetime import date

NOMES_SECAO = {
    "SUMARIO": "sumário",
    "RELATORIO": "relatório",
    "VOTO": "voto",
    "DECLARACAOVOTO": "declaração de voto",
    "VOTOCOMPLEMENTAR": "voto complementar",
    "VOTOMINISTROREVISOR": "voto do ministro revisor",
    "ACORDAO": "acórdão",
    "DECISAO": "decisão",
    "QUORUM": "quórum",
}


def _limpo(valor) -> str:
    return str(valor).strip() if valor is not None and str(valor).strip() else ""


def montar(
    *,
    secao: str,
    num_acordao: int | None = None,
    ano_acordao: int | None = None,
    colegiado: str | None = None,
    relator: str | None = None,
    data_sessao: date | None = None,
    processo: str | None = None,
    tipo_processo: str | None = None,
    assunto: str | None = None,
    tribunal: str = "TCU",
) -> str:
    """Devolve o prefixo de um chunk. Função pura: mesma entrada, mesma saída."""
    linhas: list[str] = []

    identificacao: list[str] = []
    if num_acordao and ano_acordao:
        identificacao.append(f"Acórdão {num_acordao}/{ano_acordao}")
    elif ano_acordao:
        identificacao.append(f"Acórdão de {ano_acordao}")
    if _limpo(colegiado):
        identificacao.append(_limpo(colegiado))
    if _limpo(relator):
        identificacao.append(f"Rel. {_limpo(relator)}")
    if isinstance(data_sessao, date):
        identificacao.append(f"sessão de {data_sessao:%d/%m/%Y}")
    if identificacao:
        linhas.append(f"{_limpo(tribunal)} — " + ", ".join(identificacao) + ".")

    contexto = ""
    if _limpo(processo):
        contexto = f"Processo {_limpo(processo)}"
        if _limpo(tipo_processo):
            contexto += f" — {_limpo(tipo_processo)}"
        contexto += "."
    elif _limpo(tipo_processo):
        contexto = f"{_limpo(tipo_processo)}."
    if _limpo(assunto):
        contexto = f"{contexto} {_limpo(assunto)}".strip()
        if not contexto.endswith("."):
            contexto += "."
    if contexto:
        linhas.append(contexto)

    nome = NOMES_SECAO.get(secao, secao.lower())
    linhas.append(f"Trecho da seção {nome}.")

    return "\n".join(linhas)

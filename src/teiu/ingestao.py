"""Parsing dos CSVs de acórdãos e carga no Postgres.

Idempotência (Fase 0): a carga de um arquivo apaga primeiro os acórdãos já
vindos daquele arquivo e recarrega. É simples e correto — reprocessar um ano
inteiro custa minutos. A carga incremental por `hash_conteudo` fica para a
Fase 1, quando o cron diário passar a rodar sobre os cinco anos do recorte.
"""

from __future__ import annotations

import csv
import hashlib
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import config
from .limpeza import limpar, tem_html
from .manifesto import ArquivoManifesto

# Campos de texto do acórdão são grandes; o limite padrão do csv estoura.
csv.field_size_limit(min(sys.maxsize, 1 << 31 - 1))

COLUNAS_ESPERADAS = [
    "KEY", "TIPO", "TITULO", "NUMACORDAO", "ANOACORDAO", "NUMATA", "COLEGIADO",
    "DATASESSAO", "RELATOR", "SITUACAO", "PROC", "ACORDAOSRELACIONADOS",
    "TIPOPROCESSO", "INTERESSADOS", "ENTIDADE", "RELATORDELIBERACAORECORRIDA",
    "MINISTROREVISOR", "MINISTROAUTORVOTOVENCEDOR", "REPRESENTANTEMP",
    "UNIDADETECNICA", "ADVOGADO", "ASSUNTO", "SUMARIO", "ACORDAO", "DECISAO",
    "QUORUM", "MINISTROALEGOUIMPEDIMENTOSESSAO", "RECURSOS", "RELATORIO",
    "VOTO", "DECLARACAOVOTO", "VOTOCOMPLEMENTAR", "VOTOMINISTROREVISOR",
]

URL_PROCESSO = "https://contas.tcu.gov.br/juris/SvlProcesso?num={}"

LOTE = 2000


@dataclass
class Estatisticas:
    """Medições coletadas durante a ingestão — o produto principal da Fase 0."""

    registros_lidos: int = 0
    registros_carregados: int = 0
    sigilosos: int = 0
    duplicados: int = 0
    sem_chave: int = 0
    aridade_errada: int = 0
    bytes_brutos: int = 0
    bytes_limpos: int = 0
    campos_com_html: int = 0
    campos_texto: int = 0
    secoes_criadas: int = 0
    tamanhos: list[int] = field(default_factory=list)  # bytes limpos por acórdão

    @property
    def overhead_markup(self) -> float:
        if not self.bytes_brutos:
            return 0.0
        return 100 * (1 - self.bytes_limpos / self.bytes_brutos)


def _inteiro(valor: str | None) -> int | None:
    valor = (valor or "").strip()
    return int(valor) if valor.isdigit() else None


def _data(valor: str | None) -> date | None:
    valor = (valor or "").strip()
    if len(valor) != 10:
        return None
    try:
        d, m, a = valor.split("/")
        return date(int(a), int(m), int(d))
    except (ValueError, TypeError):
        return None


def _txt(valor: str | None) -> str | None:
    valor = (valor or "").strip()
    return valor or None


def _eh_sigiloso(situacao: str | None) -> bool:
    return "SIGILOS" in (situacao or "").upper()


def carregar_arquivo(
    conn, arquivo: ArquivoManifesto, caminho: Path, hash_arquivo: str
) -> Estatisticas:
    est = Estatisticas()
    vistos: set[str] = set()

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ingestao_arquivos
                (arquivo_url, base, ano, tamanho_texto, tamanho_bytes, hash_arquivo, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'processando')
            ON CONFLICT (arquivo_url) DO UPDATE SET
                tamanho_bytes = EXCLUDED.tamanho_bytes,
                hash_arquivo  = EXCLUDED.hash_arquivo,
                status        = 'processando',
                erro          = NULL,
                visto_em      = now()
            """,
            (arquivo.url, arquivo.base, arquivo.ano, arquivo.tamanho_texto,
             caminho.stat().st_size, hash_arquivo),
        )
        # Recarga limpa deste arquivo (cascateia para acordao_secoes).
        cur.execute("DELETE FROM acordaos WHERE arquivo_origem = %s", (arquivo.url,))

    lote_acordaos: list[tuple] = []
    lote_secoes: list[tuple] = []

    def descarregar() -> None:
        if not lote_acordaos:
            return
        with conn.cursor() as cur:
            with cur.copy(
                "COPY acordaos (id, tribunal, chave_origem, tipo, titulo, num_acordao,"
                " ano_acordao, num_ata, colegiado, data_sessao, relator, situacao,"
                " processo, tipo_processo, entidade, interessados, unidade_tecnica,"
                " representante_mp, advogado, assunto, sumario, acordaos_relacionados,"
                " url_processo, arquivo_origem, hash_conteudo) FROM STDIN"
            ) as copia:
                for linha in lote_acordaos:
                    copia.write_row(linha)
            if lote_secoes:
                with cur.copy(
                    "COPY acordao_secoes (id, acordao_id, secao, ordem, texto, n_chars)"
                    " FROM STDIN"
                ) as copia:
                    for linha in lote_secoes:
                        copia.write_row(linha)
        lote_acordaos.clear()
        lote_secoes.clear()

    with caminho.open(encoding="utf-8", errors="replace", newline="") as f:
        leitor = csv.reader(f, delimiter="|", quotechar='"')
        cabecalho = next(leitor, None)
        if cabecalho != COLUNAS_ESPERADAS:
            faltando = set(COLUNAS_ESPERADAS) - set(cabecalho or [])
            extras = set(cabecalho or []) - set(COLUNAS_ESPERADAS)
            raise RuntimeError(
                f"Colunas inesperadas em {caminho.name}. "
                f"Faltando: {sorted(faltando)} | Extras: {sorted(extras)}. "
                "O layout do TCU pode ter mudado — revisar antes de prosseguir."
            )
        indice = {nome: i for i, nome in enumerate(cabecalho)}

        for linha in leitor:
            est.registros_lidos += 1
            if len(linha) != len(cabecalho):
                est.aridade_errada += 1
                continue

            def campo(nome: str) -> str:
                return linha[indice[nome]]

            chave = campo("KEY").strip()
            if not chave:
                est.sem_chave += 1
                continue
            if chave in vistos:
                est.duplicados += 1
                continue
            if _eh_sigiloso(campo("SITUACAO")):
                est.sigilosos += 1
                continue
            vistos.add(chave)

            acordao_id = uuid.uuid4()
            processo = _txt(campo("PROC"))

            bruto_registro = "|".join(linha)
            hash_conteudo = hashlib.sha256(bruto_registro.encode("utf-8")).hexdigest()

            secoes: list[tuple] = []
            limpos_total = 0
            for ordem, nome_secao in enumerate(config.SECOES):
                bruto = campo(nome_secao) if nome_secao in indice else ""
                if not bruto or not bruto.strip():
                    continue
                est.campos_texto += 1
                est.bytes_brutos += len(bruto)
                if tem_html(bruto):
                    est.campos_com_html += 1
                texto = limpar(bruto)
                est.bytes_limpos += len(texto)
                if not texto:
                    continue
                limpos_total += len(texto)
                secoes.append(
                    (uuid.uuid4(), acordao_id, nome_secao, ordem, texto, len(texto))
                )

            lote_acordaos.append((
                acordao_id,
                "TCU",
                chave,
                _txt(campo("TIPO")),
                _txt(campo("TITULO")),
                _inteiro(campo("NUMACORDAO")),
                _inteiro(campo("ANOACORDAO")),
                _txt(campo("NUMATA")),
                _txt(campo("COLEGIADO")),
                _data(campo("DATASESSAO")),
                _txt(campo("RELATOR")),
                _txt(campo("SITUACAO")),
                processo,
                _txt(campo("TIPOPROCESSO")),
                _txt(campo("ENTIDADE")),
                _txt(campo("INTERESSADOS")),
                _txt(campo("UNIDADETECNICA")),
                _txt(campo("REPRESENTANTEMP")),
                _txt(campo("ADVOGADO")),
                _txt(campo("ASSUNTO")),
                limpar(campo("SUMARIO")) or None,
                _txt(campo("ACORDAOSRELACIONADOS")),
                URL_PROCESSO.format(processo) if processo else None,
                arquivo.url,
                hash_conteudo,
            ))
            lote_secoes.extend(secoes)
            est.secoes_criadas += len(secoes)
            est.registros_carregados += 1
            est.tamanhos.append(limpos_total)

            if len(lote_acordaos) >= LOTE:
                descarregar()
                print(f"    {est.registros_carregados:,} acórdãos...", flush=True)

    descarregar()

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestao_arquivos
               SET status = 'concluido', registros = %s, processado_em = now()
             WHERE arquivo_url = %s
            """,
            (est.registros_carregados, arquivo.url),
        )
    conn.commit()
    return est

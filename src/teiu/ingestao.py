"""Parsing dos CSVs de acórdãos e carga incremental no Postgres.

Idempotência por registro (D-022, revisando D-012). A Fase 0 apagava tudo que
viera de um arquivo e recarregava — simples, correto e barato enquanto o banco só
tinha texto. A partir da Fase 2 isso deixa de ser barato: apagar um acórdão
cascateia para seus chunks e para seus embeddings, e recarregar 2022 porque um
acórdão foi retificado jogaria fora horas de CPU de 20 mil acórdãos intactos.

O diff é por `hash_conteudo`, que a Fase 0 já gravava justamente para isto:

    chave ausente do banco   -> NOVO       insere
    hash igual               -> INTACTO    não toca em nada
    hash diferente           -> ALTERADO   apaga e reinsere (cascateia chunks)
    sumiu do CSV             -> REMOVIDO   apaga

Um registro intacto não recebe nem `UPDATE` de `atualizado_em`. É todo o objetivo.
"""

from __future__ import annotations

import csv
import hashlib
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from . import config
from .limpeza import limpar, tem_html
from .manifesto import ArquivoManifesto

# Campos de texto do acórdão são grandes; o limite padrão do csv estoura.
csv.field_size_limit(min(sys.maxsize, 1 << 30))

COLUNAS_ESPERADAS = [
    "KEY", "TIPO", "TITULO", "NUMACORDAO", "ANOACORDAO", "NUMATA", "COLEGIADO",
    "DATASESSAO", "RELATOR", "SITUACAO", "PROC", "ACORDAOSRELACIONADOS",
    "TIPOPROCESSO", "INTERESSADOS", "ENTIDADE", "RELATORDELIBERACAORECORRIDA",
    "MINISTROREVISOR", "MINISTROAUTORVOTOVENCEDOR", "REPRESENTANTEMP",
    "UNIDADETECNICA", "ADVOGADO", "ASSUNTO", "SUMARIO", "ACORDAO", "DECISAO",
    "QUORUM", "MINISTROALEGOUIMPEDIMENTOSESSAO", "RECURSOS", "RELATORIO",
    "VOTO", "DECLARACAOVOTO", "VOTOCOMPLEMENTAR", "VOTOMINISTROREVISOR",
]

COLUNAS_COPY = (
    "id, tribunal, chave_origem, tipo, titulo, num_acordao, ano_acordao, num_ata,"
    " colegiado, data_sessao, relator, situacao, processo, tipo_processo, entidade,"
    " interessados, unidade_tecnica, representante_mp, advogado, assunto, sumario,"
    " acordaos_relacionados, url_processo, arquivo_origem, hash_conteudo, criado_em"
)

URL_PROCESSO = "https://contas.tcu.gov.br/juris/SvlProcesso?num={}"

LOTE = 2000


@dataclass
class Estatisticas:
    """O que a execução fez — e, no caso do cron, o que ela deixou de fazer."""

    registros_lidos: int = 0
    novos: int = 0
    alterados: int = 0
    intactos: int = 0
    removidos: int = 0
    sigilosos: int = 0
    duplicados: int = 0
    sem_chave: int = 0
    aridade_errada: int = 0
    bytes_brutos: int = 0
    bytes_limpos: int = 0
    campos_com_html: int = 0
    campos_texto: int = 0
    secoes_criadas: int = 0
    tamanhos: list[int] = field(default_factory=list)  # chars limpos por acórdão

    @property
    def registros_carregados(self) -> int:
        return self.novos + self.alterados

    @property
    def houve_mudanca(self) -> bool:
        return bool(self.novos or self.alterados or self.removidos)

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


def classificar(chave: str, hash_novo: str, conhecidos: dict[str, tuple[str, datetime]]) -> str:
    """NOVO, INTACTO ou ALTERADO. Isolada porque é o coração de D-022."""
    anterior = conhecidos.get(chave)
    if anterior is None:
        return "NOVO"
    return "INTACTO" if anterior[0] == hash_novo else "ALTERADO"


def registro_do_arquivo(conn, arquivo_url: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT hash_arquivo, status, tamanho_bytes, etag FROM ingestao_arquivos"
            " WHERE arquivo_url = %s",
            (arquivo_url,),
        )
        linha = cur.fetchone()
    if linha is None:
        return None
    return dict(zip(("hash_arquivo", "status", "tamanho_bytes", "etag"), linha))


def _conhecidos(conn, arquivo_url: str) -> dict[str, tuple[str, datetime]]:
    """{chave_origem: (hash_conteudo, criado_em)} do que já veio deste arquivo."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT chave_origem, hash_conteudo, criado_em FROM acordaos"
            " WHERE arquivo_origem = %s",
            (arquivo_url,),
        )
        return {chave: (h, criado) for chave, h, criado in cur.fetchall()}


def carregar_arquivo(
    conn,
    arquivo: ArquivoManifesto,
    caminho: Path,
    hash_arquivo: str,
    silencioso: bool = False,
) -> Estatisticas:
    est = Estatisticas()
    agora = datetime.now()
    conhecidos = _conhecidos(conn, arquivo.url)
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
    conn.commit()

    lote_acordaos: list[tuple] = []
    lote_secoes: list[tuple] = []
    lote_chaves: list[str] = []

    def descarregar() -> None:
        if not lote_acordaos:
            return
        with conn.cursor() as cur:
            # Apaga por chave, sem escopo de arquivo: cobre tanto o acórdão
            # alterado quanto o que migrou de um arquivo anual para outro — que
            # de outro modo derrubaria o COPY na restrição de unicidade.
            cur.execute(
                "DELETE FROM acordaos WHERE tribunal = %s AND chave_origem = ANY(%s)",
                ("TCU", lote_chaves),
            )
            with cur.copy(f"COPY acordaos ({COLUNAS_COPY}) FROM STDIN") as copia:
                for linha in lote_acordaos:
                    copia.write_row(linha)
            if lote_secoes:
                with cur.copy(
                    "COPY acordao_secoes (id, acordao_id, secao, ordem, texto, n_chars)"
                    " FROM STDIN"
                ) as copia:
                    for linha in lote_secoes:
                        copia.write_row(linha)
        conn.commit()
        lote_acordaos.clear()
        lote_secoes.clear()
        lote_chaves.clear()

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
            # Sigiloso não entra no banco (D-013). Também não entra em `vistos`,
            # então um acórdão que passou a sigiloso é removido na reconciliação.
            if _eh_sigiloso(campo("SITUACAO")):
                est.sigilosos += 1
                continue
            vistos.add(chave)

            bruto_registro = "|".join(linha)
            hash_conteudo = hashlib.sha256(bruto_registro.encode("utf-8")).hexdigest()
            situacao = classificar(chave, hash_conteudo, conhecidos)
            if situacao == "INTACTO":
                est.intactos += 1
                continue
            if situacao == "NOVO":
                est.novos += 1
                criado_em = agora
            else:
                est.alterados += 1
                criado_em = conhecidos[chave][1]  # preserva quando vimos primeiro

            acordao_id = uuid.uuid4()
            processo = _txt(campo("PROC"))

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
                criado_em,
            ))
            lote_chaves.append(chave)
            lote_secoes.extend(secoes)
            est.secoes_criadas += len(secoes)
            est.tamanhos.append(limpos_total)

            if len(lote_acordaos) >= LOTE:
                descarregar()
                if not silencioso:
                    print(f"    {est.registros_carregados:,} gravados, "
                          f"{est.intactos:,} intactos...", flush=True)

    descarregar()

    # Reconciliação. O escopo por `arquivo_origem` é o que evita apagar um
    # acórdão que apenas migrou para outro arquivo anual e já foi reatribuído.
    sumidos = [chave for chave in conhecidos if chave not in vistos]
    if sumidos:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM acordaos WHERE arquivo_origem = %s AND chave_origem = ANY(%s)",
                (arquivo.url, sumidos),
            )
            est.removidos = cur.rowcount

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestao_arquivos
               SET status = 'concluido',
                   registros = (SELECT count(*) FROM acordaos WHERE arquivo_origem = %s),
                   registros_novos = %s, registros_alterados = %s,
                   registros_removidos = %s, registros_intactos = %s,
                   processado_em = now()
             WHERE arquivo_url = %s
            """,
            (arquivo.url, est.novos, est.alterados, est.removidos, est.intactos,
             arquivo.url),
        )
    conn.commit()
    return est

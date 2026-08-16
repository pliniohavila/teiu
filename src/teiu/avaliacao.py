"""Carga da Jurisprudência Selecionada — o conjunto de avaliação da Fase 2.

Por que a base entra no banco em vez de ser lida do CSV a cada avaliação (P-9,
D-036): comparar a rodada de terça com a de quinta exige que o gabarito não tenha
mudado no meio, do mesmo jeito que o corpus está congelado por D-026. A data de
download e o sha256 ficam em `ingestao_arquivos`, e vão para o cabeçalho de todo
relatório de avaliação.

O diff é o mesmo de D-022, por `hash_conteudo` de registro, e pela mesma razão de
lá — só que aqui o que se protege não é tempo de CPU de chunking, é o gold de
trecho (P-8): `avaliacao_gold` cascateia da tese, e recarregar as 17.754 teses
porque uma foi reescrita jogaria fora a localização de todas as outras.

O casamento com o corpus é a tripla `(num_acordao, ano_acordao, colegiado)`, que
§2.1 mediu como identificador sem ambiguidade — 2.169 de 2.169 acórdãos citados
pelo recorte 2022+. Teses anteriores a 2022 ficam com `acordao_id` nulo: o
acórdão que elas citam está fora do recorte, não sumiu.
"""

from __future__ import annotations

import csv
import hashlib
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import config
from .ingestao import _data, _inteiro, _txt  # mesmas conversões do CSV do TCU
from .limpeza import limpar
from .manifesto import ArquivoManifesto

# O EXCERTO tem mediana de 7.452 caracteres e cauda longa; o limite padrão estoura.
csv.field_size_limit(min(sys.maxsize, 1 << 30))

BASE = "Jurisprudência Selecionada"

COLUNAS_ESPERADAS = [
    "KEY", "NUMACORDAO", "ANOACORDAO", "COLEGIADO", "AREA", "TEMA", "SUBTEMA",
    "ENUNCIADO", "EXCERTO", "NUMSUMULA", "DATASESSAOFORMATADA", "AUTORTESE",
    "FUNCAOAUTORTESE", "TIPOPROCESSO", "TIPORECURSO", "INDEXACAO",
    "INDEXADORESCONSOLIDADOS", "PARAGRAFOLC", "REFERENCIALEGAL",
    "PUBLICACAOAPRESENTACAO", "PARADIGMATICO",
]

COLUNAS_COPY = (
    "id, chave_origem, num_acordao, ano_acordao, colegiado, area, tema, subtema,"
    " enunciado, excerto, num_sumula, data_sessao, autor_tese, tipo_processo,"
    " indexacao, referencia_legal, paradigmatico, arquivo_origem, hash_conteudo,"
    " criado_em"
)

LOTE = 2000


@dataclass
class Estatisticas:
    """O que a carga fez, e o que ela deixou de lado — nada some em silêncio."""

    registros_lidos: int = 0
    novos: int = 0
    alterados: int = 0
    intactos: int = 0
    removidos: int = 0
    duplicados: int = 0
    sem_chave: int = 0
    sem_texto: int = 0          # enunciado ou excerto vazios: a tese não é usável
    aridade_errada: int = 0

    @property
    def registros_carregados(self) -> int:
        return self.novos + self.alterados


@dataclass
class Cobertura:
    """O estado da tabela depois da carga — os números que a etapa 1 promete."""

    teses: int = 0              # o arquivo inteiro, 1992–2026
    no_recorte: int = 0         # daqui para baixo, tudo é sobre o recorte
    casadas: int = 0
    acordaos_distintos: int = 0
    sem_par: int = 0            # no recorte, mas sem acórdão correspondente
    paradigmaticas: int = 0
    com_sumula: int = 0

    @property
    def taxa_casamento(self) -> float:
        return 100 * self.casadas / self.no_recorte if self.no_recorte else 0.0


def arquivo_do_manifesto(arquivos: list[ArquivoManifesto]) -> ArquivoManifesto | None:
    """A base é arquivo único, sem partição por ano — diferente dos acórdãos."""
    for a in arquivos:
        if a.base == BASE:
            return a
    return None


def _conhecidas(conn, arquivo_url: str) -> dict[str, tuple[str, datetime]]:
    """{chave_origem: (hash_conteudo, criado_em)} do que já veio deste arquivo.

    O escopo por `arquivo_origem` existe pela mesma razão que em `acordaos`: a
    reconciliação apaga o que sumiu do CSV, e sem escopo o alcance dela seria a
    tabela inteira — um arquivo truncado levaria o gabarito junto.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT chave_origem, hash_conteudo, criado_em FROM jurisprudencia_selecionada"
            " WHERE arquivo_origem = %s",
            (arquivo_url,),
        )
        return {chave: (h, criado) for chave, h, criado in cur.fetchall()}


def teses_do_arquivo(conn, arquivo_url: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM jurisprudencia_selecionada WHERE arquivo_origem = %s",
            (arquivo_url,),
        )
        return cur.fetchone()[0]


def arquivo_carregado(conn) -> str | None:
    """De qual arquivo vieram as teses que estão no banco.

    É o que dá procedência a um relatório sem passar pelo manifesto — e
    portanto sem rede. Se houver mais de um (o do TCU e algum sintético de
    teste), vence o que tem mais teses.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT arquivo_origem FROM jurisprudencia_selecionada"
            " GROUP BY arquivo_origem ORDER BY count(*) DESC LIMIT 1"
        )
        linha = cur.fetchone()
    return linha[0] if linha else None


def carregar_arquivo(
    conn,
    arquivo: ArquivoManifesto,
    caminho: Path,
    hash_arquivo: str,
    silencioso: bool = False,
) -> Estatisticas:
    est = Estatisticas()
    agora = datetime.now()
    conhecidas = _conhecidas(conn, arquivo.url)
    vistas: set[str] = set()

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

    lote: list[tuple] = []
    lote_chaves: list[str] = []

    def descarregar() -> None:
        if not lote:
            return
        with conn.cursor() as cur:
            # Apaga por chave, sem escopo de arquivo — a chave é única na tabela,
            # e uma tese que trocasse de arquivo derrubaria o COPY na unicidade.
            cur.execute(
                "DELETE FROM jurisprudencia_selecionada WHERE chave_origem = ANY(%s)",
                (lote_chaves,),
            )
            with cur.copy(
                f"COPY jurisprudencia_selecionada ({COLUNAS_COPY}) FROM STDIN"
            ) as copia:
                for linha in lote:
                    copia.write_row(linha)
        conn.commit()
        lote.clear()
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
            if chave in vistas:
                est.duplicados += 1
                continue

            # A limpeza é a mesma da Fase 1, e isso não é economia de código: §2.2
            # mediu que o EXCERTO casa caractere a caractere com o texto das
            # seções justamente porque as duas passam por `limpar`. O gold de
            # trecho de P-8 depende disso.
            enunciado = limpar(campo("ENUNCIADO"))
            excerto = limpar(campo("EXCERTO"))
            if not enunciado or not excerto:
                # Sem consulta ou sem trecho de origem não há par a avaliar. Fica
                # de fora da tabela, mas contada: o denominador da fase é o que
                # entrou, e a diferença precisa aparecer no relatório.
                est.sem_texto += 1
                continue
            vistas.add(chave)

            hash_conteudo = hashlib.sha256("|".join(linha).encode("utf-8")).hexdigest()
            anterior = conhecidas.get(chave)
            if anterior is None:
                est.novos += 1
                criado_em = agora
            elif anterior[0] == hash_conteudo:
                est.intactos += 1
                continue
            else:
                est.alterados += 1
                criado_em = anterior[1]  # preserva quando vimos a tese pela primeira vez

            lote.append((
                uuid.uuid4(),
                chave,
                _inteiro(campo("NUMACORDAO")),
                _inteiro(campo("ANOACORDAO")),
                _txt(campo("COLEGIADO")),
                _txt(campo("AREA")),
                _txt(campo("TEMA")),
                _txt(campo("SUBTEMA")),
                enunciado,
                excerto,
                _txt(campo("NUMSUMULA")),
                _data(campo("DATASESSAOFORMATADA")),
                _txt(campo("AUTORTESE")),
                _txt(campo("TIPOPROCESSO")),
                _txt(campo("INDEXACAO")),
                _txt(campo("REFERENCIALEGAL")),
                _txt(campo("PARADIGMATICO")),
                arquivo.url,
                hash_conteudo,
                criado_em,
            ))
            lote_chaves.append(chave)

            if len(lote) >= LOTE:
                descarregar()
                if not silencioso:
                    print(f"    {est.registros_carregados:,} gravadas, "
                          f"{est.intactos:,} intactas...", flush=True)

    descarregar()

    sumidas = [chave for chave in conhecidas if chave not in vistas]
    if sumidas:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM jurisprudencia_selecionada"
                " WHERE arquivo_origem = %s AND chave_origem = ANY(%s)",
                (arquivo.url, sumidas),
            )
            est.removidos = cur.rowcount

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestao_arquivos
               SET status = 'concluido',
                   registros = (SELECT count(*) FROM jurisprudencia_selecionada
                                 WHERE arquivo_origem = %s),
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


def casar_com_corpus(conn) -> int:
    """Preenche `acordao_id` pela tripla número/ano/colegiado. Devolve quantas mudaram.

    A tripla é única em `acordaos` (conferido: zero duplicatas em 102.303), então
    não há como um `UPDATE ... FROM` escolher em silêncio entre dois candidatos.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE jurisprudencia_selecionada js
               SET acordao_id = a.id
              FROM acordaos a
             WHERE a.tribunal    = 'TCU'
               AND a.num_acordao = js.num_acordao
               AND a.ano_acordao = js.ano_acordao
               AND a.colegiado   = js.colegiado
               AND js.acordao_id IS DISTINCT FROM a.id
            """
        )
        mudadas = cur.rowcount
    conn.commit()
    return mudadas


def cobertura(conn, ano_inicial: int | None = None) -> Cobertura:
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    c = Cobertura()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE no_recorte),
                   count(*) FILTER (WHERE no_recorte AND acordao_id IS NOT NULL),
                   count(DISTINCT acordao_id),
                   count(*) FILTER (WHERE no_recorte AND paradigmatico IS NOT NULL),
                   count(*) FILTER (WHERE no_recorte AND num_sumula IS NOT NULL)
              FROM (SELECT *, ano_acordao >= %s AS no_recorte
                      FROM jurisprudencia_selecionada) t
            """,
            (limite,),
        )
        (c.teses, c.no_recorte, c.casadas, c.acordaos_distintos,
         c.paradigmaticas, c.com_sumula) = cur.fetchone()
    c.sem_par = c.no_recorte - c.casadas
    return c


def distribuicao_por_colegiado(conn, ano_inicial: int | None = None) -> list[tuple]:
    """Teses e acórdãos do corpus por colegiado — o viés de §2.1, em números.

    O Plenário está ~4× sobre-representado no gabarito, e §11 obriga a repetir
    isso em todo relatório: recall medido aqui é recall em jurisprudência
    editorialmente selecionada, não em qualquer acórdão do TCU.
    """
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT js.colegiado,
                   count(*) AS teses,
                   (SELECT count(*) FROM acordaos a
                     WHERE a.colegiado = js.colegiado AND a.ano_acordao >= %s) AS acordaos
              FROM jurisprudencia_selecionada js
             WHERE js.ano_acordao >= %s
             GROUP BY js.colegiado
             ORDER BY teses DESC
            """,
            (limite, limite),
        )
        return cur.fetchall()


def procedencia(conn, arquivo_url: str, caminho: Path | None = None) -> dict | None:
    """Sha256 e data de download do arquivo de teses — cabeçalho de §11.

    `baixado_em` é nulo quando o arquivo veio do cache: a Fase 1 só grava
    cabeçalhos do GET que escreveu os bytes (ver `download.baixar`). Como P-9
    exige a data no cabeçalho de toda avaliação, cai para o mtime do arquivo em
    disco — que é o mesmo que foi lido e hasheado — e diz que a origem é essa.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT hash_arquivo, baixado_em, tamanho_bytes, processado_em"
            "  FROM ingestao_arquivos WHERE arquivo_url = %s",
            (arquivo_url,),
        )
        linha = cur.fetchone()
    if linha is None:
        return None
    proc = dict(zip(
        ("hash_arquivo", "baixado_em", "tamanho_bytes", "processado_em"), linha
    ))
    proc["origem_da_data"] = "GET"
    if proc["baixado_em"] is None and caminho is not None and caminho.is_file():
        proc["baixado_em"] = datetime.fromtimestamp(caminho.stat().st_mtime)
        proc["origem_da_data"] = "mtime do arquivo em cache"
    return proc


def relatorio(
    conn,
    est: Estatisticas | None,
    arquivo_url: str,
    caminho: Path | None = None,
    ano_inicial: int | None = None,
) -> str:
    limite = config.ANO_INICIAL if ano_inicial is None else ano_inicial
    c = cobertura(conn, limite)
    proc = procedencia(conn, arquivo_url, caminho) or {}
    linhas = [
        "=" * 68,
        f"FASE 2 · ETAPA 1 — CARGA DA JURISPRUDÊNCIA SELECIONADA  {datetime.now():%Y-%m-%d %H:%M}",
        "=" * 68,
        "",
        "Procedência do gabarito (vai para o cabeçalho de todo relatório de avaliação)",
        f"  arquivo ........... {arquivo_url}",
        f"  sha256 ............ {proc.get('hash_arquivo', '?')}",
        f"  baixado em ........ {proc.get('baixado_em', '?')}"
        f"  [{proc.get('origem_da_data', '?')}]",
        f"  tamanho ........... {(proc.get('tamanho_bytes') or 0) / 1024**2:,.2f} MB",
        "",
    ]
    if est is not None:
        linhas += [
            "Carga",
            f"  registros lidos ... {est.registros_lidos:,}",
            f"  novas ............. {est.novos:,}",
            f"  alteradas ......... {est.alterados:,}",
            f"  intactas .......... {est.intactos:,}",
            f"  removidas ......... {est.removidos:,}",
            f"  sem texto ......... {est.sem_texto:,}  (enunciado ou excerto vazios)",
            f"  duplicadas ........ {est.duplicados:,}",
            f"  sem chave ......... {est.sem_chave:,}",
            f"  aridade errada .... {est.aridade_errada:,}",
            "",
        ]
    linhas += [
        "Cobertura",
        f"  teses no banco .... {c.teses:,}",
        f"  no recorte {limite}+ .. {c.no_recorte:,}",
        f"  casadas ........... {c.casadas:,}  ({c.taxa_casamento:.1f}% do recorte)",
        f"  sem par ........... {c.sem_par:,}",
        f"  acórdãos citados .. {c.acordaos_distintos:,}",
        f"  paradigmáticas .... {c.paradigmaticas:,}  (no recorte)",
        f"  com súmula ........ {c.com_sumula:,}  (no recorte — âncora da Fase 5)",
        "",
        "Distribuição por colegiado (viés de §2.1 — repetir em todo relatório)",
        f"  {'colegiado':<18} {'teses':>8} {'%':>7}   {'acórdãos':>9} {'%':>7}",
    ]
    dist = distribuicao_por_colegiado(conn, limite)
    total_teses = sum(t for _, t, _ in dist) or 1
    total_acordaos = sum(a for _, _, a in dist) or 1
    for colegiado, teses, acordaos in dist:
        linhas.append(
            f"  {(colegiado or '—'):<18} {teses:>8,} {100 * teses / total_teses:>6.1f}%"
            f"   {acordaos:>9,} {100 * acordaos / total_acordaos:>6.1f}%"
        )
    linhas.append("")
    return "\n".join(linhas)

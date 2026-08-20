"""Interface de linha de comando do Teiú.

  python -m teiu migrar
  python -m teiu manifesto
  python -m teiu construir              # do zero ao recorte pronto
  python -m teiu ingerir --ano 2024
  python -m teiu chunkar
  python -m teiu atualizar              # o que o cron chama
  python -m teiu verificar
  python -m teiu medir
  python -m teiu avaliacao carregar     # gabarito da Fase 2
  python -m teiu avaliacao gold         # localiza o trecho de ouro (P-8)
  python -m teiu avaliacao teto         # o efeito do teto sobre o recall
  python -m teiu lexemas --recalcular   # frequência de documento por lexema
  python -m teiu buscar "texto"         # a busca híbrida — a mesma que a API serve
  python -m teiu avaliar --so-lexical   # a régua da fase (§11)
  python -m teiu embedding aferir       # o serviço de embedding (P-2, P-11)
  python -m teiu embeddar               # o corpus vira vetor (etapa 6)
  python -m teiu indexar                # o índice HNSW sobre os vetores
  python -m teiu buscar "texto" --colegiado Plenário --de 2026-01-01
  python -m teiu explicar               # o plano do Postgres com filtro (etapa 9)
  python -m teiu servir                 # a interface e a API, no mesmo processo
  python -m teiu servir --aferir        # a latência do caminho servido
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from . import (atualizacao, avaliacao, avaliar, busca as mod_busca,
               busca_lexical, busca_vetorial,
               explicacao, filtros as mod_filtros, fusao, latencia,
               chunking, config, db, download, embeddar, embedding, gold,
               indexacao, ingestao, manifesto, medicao, metricas,
               verificacao)


# ---------------------------------------------------------------- utilidades

def _registrar_manifesto(conn, arquivos) -> None:
    with conn.cursor() as cur:
        for a in arquivos:
            cur.execute(
                """
                INSERT INTO ingestao_arquivos (arquivo_url, base, ano, tamanho_texto, status)
                VALUES (%s, %s, %s, %s, 'pendente')
                ON CONFLICT (arquivo_url) DO UPDATE SET
                    tamanho_texto = EXCLUDED.tamanho_texto,
                    visto_em = now()
                """,
                (a.url, a.base, a.ano, a.tamanho_texto),
            )
    conn.commit()


def _variante_de(args, versao: str | None = None):
    """A variante de embedding pedida na linha de comando.

    Um lugar só, para os cinco comandos que a constroem: o que distingue um
    experimento de outro é modelo + versão de chunking + prefixo (etapa 8), e
    montar isso à mão em cada comando é como dois deles acabam apontando para
    espaços vetoriais diferentes achando que apontam para o mesmo.
    """
    return embedding.Variante(
        getattr(args, "modelo", None) or config.MODELO_EMBEDDING,
        versao or _versao_de(args),
        com_prefixo=not getattr(args, "sem_prefixo", False),
    )


def _versao_de(args) -> str:
    return getattr(args, "versao", None) or chunking.versao(
        args.alvo, args.sobrepor, getattr(args, "maximo", chunking.MAXIMO)
    )


def _carregar(conn, arquivo, forcar_download: bool, carregador=None):
    """Baixa e carrega um arquivo. Devolve None se o conteúdo não mudou.

    O curto-circuito por sha256 do arquivo inteiro é o que faz a segunda execução
    seguida não abrir sequer o CSV. `carregador` troca o parser: os acórdãos têm
    33 colunas, a Jurisprudência Selecionada tem 21, e o resto do caminho —
    download com cache, ETag, hash, registro em `ingestao_arquivos` — é o mesmo.
    """
    carregador = carregador or ingestao.carregar_arquivo
    caminho, cabecalhos = download.baixar(arquivo, forcar=forcar_download)
    if cabecalhos:
        # Vem do GET que acabou de escrever o arquivo: descreve exatamente os
        # bytes que temos. É o que faz a execução de amanhã poder pular por ETag.
        atualizacao.registrar_download(
            conn, arquivo.url, cabecalhos, caminho.stat().st_size
        )

    print("  calculando sha256 do arquivo...", flush=True)
    hash_arquivo = db.sha256_arquivo(caminho)

    registro = ingestao.registro_do_arquivo(conn, arquivo.url)
    if (registro and registro["status"] == "concluido"
            and registro["hash_arquivo"] == hash_arquivo):
        print("  conteúdo idêntico ao da última carga — nada a fazer")
        return None

    inicio = datetime.now()
    try:
        est = carregador(conn, arquivo, caminho, hash_arquivo)
    except Exception as exc:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE ingestao_arquivos SET status='erro', erro=%s WHERE arquivo_url=%s",
                (str(exc)[:2000], arquivo.url),
            )
        conn.commit()
        raise
    decorrido = (datetime.now() - inicio).total_seconds()
    print(f"  {est.novos:,} novos, {est.alterados:,} alterados, "
          f"{est.removidos:,} removidos, {est.intactos:,} intactos "
          f"em {decorrido:,.0f}s")
    return est


def _chunkar(args, ano: int | None = None, silencioso: bool = False) -> indexacao.Resultado:
    versao = _versao_de(args)
    with db.conectar() as conn:
        resultado = indexacao.chunkar_pendentes(
            conn, versao, ano=ano, alvo=args.alvo, minimo=args.minimo,
            maximo=args.maximo, sobrepor=args.sobrepor, silencioso=silencioso,
        )
        # A df é função do conteúdo dos chunks (P-5), e acabou de mudar. Deixar
        # para depois é deixar a seleção de termos respondendo com números de
        # outro corpus — sem sintoma, que é o modo de falha desta fase (§13).
        if resultado.chunks:
            if not silencioso:
                print("    recalculando lexema_df...", flush=True)
            df = busca_lexical.recalcular_df(conn, versao)
            if not silencioso:
                print(f"    {df.lexemas:,} lexemas em {df.segundos:,.0f}s")
    return resultado


def _filtros_de(args) -> mod_filtros.Filtros:
    """Os filtros de §9 vindos da linha de comando, num lugar só.

    Um lugar só porque `buscar` e `explicar` os leem, e a API da etapa 10 vai ler
    os mesmos sete de uma query string — três leituras do mesmo recorte é como
    duas delas concordam e a terceira devolve outra coisa."""
    return mod_filtros.Filtros(
        de=getattr(args, "de", None),
        ate=getattr(args, "ate", None),
        colegiado=getattr(args, "colegiado", None),
        relator=getattr(args, "relator", None),
        processo=getattr(args, "processo", None),
        tipo_processo=getattr(args, "tipo_processo", None),
        tribunal=getattr(args, "tribunal", None),
        secao=getattr(args, "secao", None),
    )


def _opcoes_de_filtro(p) -> None:
    """Os sete filtros de §9 — JUR02, JUR03 e JUR04 — como opções."""
    p.add_argument("--de", type=date.fromisoformat, metavar="AAAA-MM-DD",
                   help="data de sessão a partir de (inclusive) — JUR03")
    p.add_argument("--ate", type=date.fromisoformat, metavar="AAAA-MM-DD",
                   help="data de sessão até (inclusive) — JUR03")
    p.add_argument("--colegiado", nargs="+", metavar="NOME",
                   help="Plenário, Primeira Câmara, Segunda Câmara — JUR04")
    p.add_argument("--relator", help="trecho do nome; casa por trigram — JUR02")
    p.add_argument("--processo", help="número do processo, exato — JUR02")
    p.add_argument("--tipo-processo", nargs="+", metavar="TIPO", help="JUR04")
    p.add_argument("--tribunal", help="JUR04 — hoje só 'TCU', e o filtro já existe")
    p.add_argument("--secao", nargs="+", metavar="SECAO",
                   help="VOTO, RELATORIO, ACORDAO… — resolve no chunk, sem junção")


def _salvar_relatorio(texto: str, nome: str):
    """Grava o relatório carimbado pelo minuto, e **nunca por cima de outro**.

    O carimbo tem granularidade de minuto porque é assim que os relatórios são
    citados na documentação da fase, e trocá-lo por segundos renomearia uma
    convenção inteira para resolver um caso de borda. O caso de borda, porém, é
    real e a etapa 10 caiu nele: `--varrer --ler 200` roda em segundos e saiu no
    mesmo minuto do `--fundir` que o produziu, apagando o relatório da rodada de
    39 minutos. O `.csv` e o `.json` sobreviveram porque têm outro sufixo, e por
    isso o estrago foi recuperável — mas o modo de falha é perda silenciosa de
    medição, que é a única coisa que este projeto não pode ter.
    """
    config.RELATORIOS_DIR.mkdir(parents=True, exist_ok=True)
    base = f"{nome}-{datetime.now():%Y%m%d-%H%M}"
    destino = config.RELATORIOS_DIR / f"{base}.txt"
    repeticao = 1
    while destino.exists():
        repeticao += 1
        destino = config.RELATORIOS_DIR / f"{base}-{repeticao}.txt"
    destino.write_text(texto, encoding="utf-8")
    print(f"\nrelatório salvo em {destino.relative_to(config.RAIZ)}")
    return destino


# ------------------------------------------------------------------ comandos

def cmd_migrar(_args) -> int:
    aplicadas = db.migrar()
    for nome in aplicadas:
        print(f"aplicada: {nome}")
    if not aplicadas:
        print("nenhuma migração pendente")
    return 0


def cmd_manifesto(args) -> int:
    data_atualizacao, arquivos = manifesto.baixar_manifesto()
    print(f"Manifesto atualizado em: {data_atualizacao}")
    print(f"Arquivos declarados:     {len(arquivos)}")

    recorte = manifesto.acordaos_do_recorte(arquivos, args.ano_inicial)
    print(f"\nRecorte de acórdãos a partir de {args.ano_inicial or config.ANO_INICIAL}:")
    for a in recorte:
        print(f"  {a.ano}  {a.tamanho_texto:>12}  {a.url.rsplit('/', 1)[-1]}")

    with db.conectar() as conn:
        _registrar_manifesto(conn, arquivos)
    print(f"\n{len(arquivos)} arquivos registrados em ingestao_arquivos.")
    return 0


def cmd_ingerir(args) -> int:
    _, arquivos = manifesto.baixar_manifesto()
    alvos = [a for a in arquivos if a.eh_acordao_anual and a.ano == args.ano]
    if not alvos:
        print(f"erro: ano {args.ano} não encontrado no manifesto", file=sys.stderr)
        return 1
    arquivo = alvos[0]

    print(f"Ingerindo acórdãos de {arquivo.ano} ({arquivo.tamanho_texto})")
    with db.conectar() as conn:
        _registrar_manifesto(conn, [arquivo])
        with atualizacao.trava_exclusiva(conn):
            est = _carregar(conn, arquivo, forcar_download=args.forcar_download)
    if est is None:
        return 0

    if not args.sem_chunk:
        print("\nChunking do que entrou...")
        resultado = _chunkar(args, ano=args.ano)
        print(f"  {resultado.chunks:,} chunks de {resultado.secoes:,} seções")

    with db.conectar() as conn:
        texto = medicao.relatorio(conn, est, versao=_versao_de(args))
    print(texto)
    _salvar_relatorio(texto, f"fase1-ingestao-{args.ano}")
    return 0


def cmd_construir(args) -> int:
    """Do banco vazio ao recorte pronto. Retomável: pula o que já está concluído."""
    print("== migrações")
    for nome in db.migrar():
        print(f"  aplicada: {nome}")

    print("\n== manifesto")
    _, arquivos = manifesto.baixar_manifesto()
    recorte = manifesto.acordaos_do_recorte(arquivos, args.ano_inicial)
    if not recorte:
        print("erro: nenhum arquivo de acórdão no recorte", file=sys.stderr)
        return 1
    print(f"  {len(recorte)} arquivos: {', '.join(str(a.ano) for a in recorte)}")

    with db.conectar() as conn:
        _registrar_manifesto(conn, arquivos)
        with atualizacao.trava_exclusiva(conn):
            for arquivo in recorte:
                print(f"\n== {arquivo.ano} ({arquivo.tamanho_texto})")
                _carregar(conn, arquivo, forcar_download=False)

            if not args.sem_chunk:
                print(f"\n== chunking (versão {_versao_de(args)})")
                inicio = datetime.now()
                resultado = _chunkar(args)
                decorrido = (datetime.now() - inicio).total_seconds()
                print(f"  {resultado.chunks:,} chunks de {resultado.secoes:,} seções "
                      f"em {decorrido:,.0f}s")

    print("\n== medição")
    with db.conectar() as conn:
        texto = medicao.relatorio(conn, versao=_versao_de(args))
    print(texto)
    _salvar_relatorio(texto, "fase1-construcao")
    return 0


# Chunks por segundo medidos na etapa 6, com o modelo de 384 dimensões na placa
# (1.195.698 chunks em 1 h 21 min). Serve para a simulação projetar horas a
# partir de chunks; o número não é do modelo de 768, e por isso ele é argumento.
TAXA_MEDIDA = 243.7


def _alvos_simulados(texto: str) -> list[tuple[int, int]]:
    """`"1800,1200:1800"` vira `[(1800, 2600), (1200, 1800)]`.

    O teto é opcional e, quando omitido, sai do padrão de D-019 na mesma
    proporção do alvo (2.600/1.800 = 1,44). É o teto, e não o alvo, que decide a
    truncagem: um chunk pode chegar ao máximo sempre que um bloco sozinho
    estoura o alvo, e é lá que estão os chunks que passam de 512 tokens.
    """
    razao = chunking.MAXIMO / chunking.ALVO
    saida: list[tuple[int, int]] = []
    for pedaco in str(texto).split(","):
        pedaco = pedaco.strip()
        if not pedaco:
            continue
        alvo, _, maximo = pedaco.partition(":")
        saida.append((int(alvo), int(maximo) if maximo else round(int(alvo) * razao)))
    return saida


def _simular_alvos(args) -> int:
    """A medição que escolhe o alvo da etapa 8, antes de gastar GPU nenhuma.

    D-019 fixou 1.800 caracteres olhando a distribuição de parágrafos, sem
    tokenizador — o modelo ainda não existia. §2.5 mediu depois que 40,3% dos
    chunks passam dos 512 tokens do E5, e a etapa 5 mediu que isso custa 4,4%
    dos tokens. O que nunca foi medido é o outro lado da conta: **quanto um alvo
    menor custaria em chunks** — que é tempo de placa, espaço de tabela e
    diluição do pool de leitura — e **quanto de truncagem ele compraria de
    volta**. Esta simulação chunka seções reais nos alvos candidatos e passa o
    resultado pelo tokenizador do próprio modelo, que é a única régua que vale.

    Nada é escrito no banco: é leitura de amostra mais CPU.
    """
    nome = args.modelo or config.MODELO_EMBEDDING
    if nome not in embedding.MODELOS:
        print(f"erro: modelo desconhecido: {nome!r}", file=sys.stderr)
        return 1
    candidatos = _alvos_simulados(args.simular)
    if not candidatos:
        print("erro: nenhum alvo em --simular", file=sys.stderr)
        return 1

    embeddador = embedding.criar(nome, dispositivo=args.dispositivo)
    with db.conectar() as conn:
        secoes = indexacao.amostra_de_secoes(conn, args.amostra)
        no_corpus = embedding.chunks_a_embeddar(conn, _versao_de(args))
    if not secoes:
        print("erro: nenhuma seção no banco", file=sys.stderr)
        return 1

    caracteres = sum(len(s.texto) for s in secoes)
    linhas = [
        f"SIMULAÇÃO DE ALVO DE CHUNK — {len(secoes):,} seções, "
        f"{caracteres / 1e6:,.1f} mi de caracteres",
        f"{nome}, limite de {embedding.MODELOS[nome].limite_tokens} tokens; "
        f"o texto medido é o que vai para o modelo, com prefixo contextual",
        "-" * 78,
        f"{'alvo':>6} {'máx':>6} | {'chunks':>8} {'×base':>7} | "
        f"{'mediana':>8} {'p95':>6} {'máx':>6} | {'>lim':>6} {'perdido':>8} | "
        f"{'no corpus':>10} {'horas':>6}",
    ]
    base = None
    medidas = []
    for alvo, maximo in candidatos:
        textos = indexacao.simular(
            secoes, alvo=alvo, minimo=args.minimo, maximo=maximo,
            sobrepor=args.sobrepor, com_prefixo=not args.sem_prefixo,
        )
        contagens = sorted(embeddador.tokens(textos))
        tokens = embedding.medir_tokens(embeddador, textos)
        base = base or len(textos)
        projetados = round(no_corpus * len(textos) / base) if base else 0
        medidas.append((alvo, maximo, len(textos), tokens, projetados))
        linhas.append(
            f"{alvo:>6} {maximo:>6} | {len(textos):>8,} {len(textos)/base:>6.2f}× | "
            f"{tokens.mediana:>8,} {metricas.percentil(contagens, 0.95):>6,.0f} "
            f"{tokens.maximo:>6,} | {tokens.truncados:>5.1%} {tokens.perdidos:>7.1%} | "
            f"{projetados/1e6:>9,.2f}mi {projetados/args.taxa/3600:>5.2f}h"
        )
    linhas += [
        "-" * 78,
        f"  × base ..... chunks relativos ao primeiro candidato da lista",
        f"  >lim ....... fração de chunks que o modelo trunca",
        f"  perdido .... fração dos tokens da amostra que fica além do corte",
        f"  horas ...... a {args.taxa:,.1f} chunks/s — a taxa medida na etapa 6 em "
        f"384 dimensões,\n               não a deste modelo se ele for outro",
    ]
    texto = "\n".join(linhas)
    print(texto)
    _salvar_relatorio(texto, "fase2-alvos")
    return 0


def cmd_chunkar(args) -> int:
    if getattr(args, "simular", None):
        return _simular_alvos(args)
    versao = _versao_de(args)
    if args.refazer:
        with db.conectar() as conn:
            removidos = indexacao.apagar_versao(conn, versao, args.ano)
        print(f"  {removidos:,} chunks da versão {versao} removidos")

    print(f"Chunking versão {versao} "
          f"(alvo {args.alvo}, mín {args.minimo}, máx {args.maximo}, "
          f"sobreposição {args.sobrepor})")
    inicio = datetime.now()
    resultado = _chunkar(args, ano=args.ano)
    decorrido = (datetime.now() - inicio).total_seconds()
    print(f"\n  {resultado.chunks:,} chunks de {resultado.secoes:,} seções "
          f"em {decorrido:,.0f}s")
    if resultado.chunks:
        print(f"  {resultado.chunks / max(decorrido, 1):,.0f} chunks/s")
    return 0


def cmd_atualizar(args) -> int:
    """Ponto de entrada do cron. Idempotente por construção."""
    hoje = date.today()
    _, arquivos = manifesto.baixar_manifesto()
    recorte = manifesto.acordaos_do_recorte(arquivos, args.ano_inicial)

    totais = {"novos": 0, "alterados": 0, "removidos": 0, "intactos": 0}
    falhas: list[tuple[int | None, str]] = []
    with db.conectar() as conn:
        _registrar_manifesto(conn, arquivos)
        with atualizacao.trava_exclusiva(conn):
            urls = [a.url for a in recorte]
            completo = args.completo or atualizacao.varredura_completa_devida(conn, urls)
            print(f"Modo: {'varredura completa' if completo else 'incremental'}")

            for arquivo in recorte:
                # Cada arquivo é isolado: numa execução de cron, uma falha de
                # rede no terceiro dos cinco não pode impedir que os outros dois
                # sejam olhados. O erro fica registrado e o comando sai != 0.
                try:
                    cabecalho = atualizacao.cabecalhos(arquivo.url)
                    registro = ingestao.registro_do_arquivo(conn, arquivo.url)
                    baixar, forcar, motivo = atualizacao.decidir(
                        arquivo, registro, cabecalho, hoje, completo
                    )
                    print(f"\n== {arquivo.ano}: "
                          f"{'baixar' if baixar else 'pular'} — {motivo}")
                    if not baixar:
                        continue
                    est = _carregar(conn, arquivo, forcar_download=forcar)
                    if est is not None:
                        for chave in totais:
                            totais[chave] += getattr(est, chave)
                except Exception as exc:
                    conn.rollback()
                    falhas.append((arquivo.ano, f"{type(exc).__name__}: {exc}"))
                    print(f"\n== {arquivo.ano}: FALHOU — {type(exc).__name__}: {exc}",
                          file=sys.stderr)
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE ingestao_arquivos SET erro = %s, visto_em = now()"
                            " WHERE arquivo_url = %s",
                            (str(exc)[:2000], arquivo.url),
                        )
                    conn.commit()

            resultado = _chunkar(args, silencioso=True)

    print("\n" + "=" * 60)
    print(f"ATUALIZAÇÃO {datetime.now():%Y-%m-%d %H:%M}")
    print(f"  novos ........ {totais['novos']:,}")
    print(f"  alterados .... {totais['alterados']:,}")
    print(f"  removidos .... {totais['removidos']:,}")
    print(f"  intactos ..... {totais['intactos']:,}")
    print(f"  chunks novos . {resultado.chunks:,}")
    if falhas:
        print(f"  FALHAS ....... {len(falhas)}")
        for ano, mensagem in falhas:
            print(f"    {ano}: {mensagem}")
    print("=" * 60)
    return 1 if falhas else 0


def cmd_verificar(args) -> int:
    versao = _versao_de(args)
    print(f"Verificando invariantes da versão {versao} — varredura completa, "
          "pode levar alguns minutos.\n", flush=True)
    with db.conectar() as conn:
        resultados, ok = verificacao.verificar(conn, versao, args.maximo)
    texto = verificacao.formatar(resultados, versao, ok)
    print(texto)
    _salvar_relatorio(texto, "fase1-verificacao")
    return 0 if ok else 1


def cmd_medir(args) -> int:
    with db.conectar() as conn:
        texto = medicao.relatorio(conn, versao=_versao_de(args))
    print(texto)
    _salvar_relatorio(texto, "fase1-medicao")
    return 0


def cmd_avaliacao_carregar(args) -> int:
    """Baixa e carrega o gabarito da Fase 2 (P-9), e o casa com o corpus."""
    _, arquivos = manifesto.baixar_manifesto()
    arquivo = avaliacao.arquivo_do_manifesto(arquivos)
    if arquivo is None:
        print(f"erro: base {avaliacao.BASE!r} não está no manifesto", file=sys.stderr)
        return 1

    print(f"Jurisprudência Selecionada ({arquivo.tamanho_texto})")
    with db.conectar() as conn:
        _registrar_manifesto(conn, [arquivo])
        with atualizacao.trava_exclusiva(conn):
            # O curto-circuito de `_carregar` confia no sha256 gravado em
            # `ingestao_arquivos`. Se a tabela de teses estiver vazia — uma
            # migração recriou o esquema, alguém truncou —, esse registro
            # sozinho faria o comando pular a carga que falta: o arquivo só
            # está 'concluido' enquanto o conteúdo dele estiver no banco.
            if avaliacao.teses_do_arquivo(conn, arquivo.url) == 0:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE ingestao_arquivos SET status = 'pendente'"
                        " WHERE arquivo_url = %s AND status = 'concluido'",
                        (arquivo.url,),
                    )
                conn.commit()

            est = _carregar(
                conn, arquivo, forcar_download=args.forcar_download,
                carregador=avaliacao.carregar_arquivo,
            )
            # O casamento roda mesmo quando o CSV não mudou: quem pode ter mudado
            # do outro lado é o corpus, e uma tese sem par hoje pode ter par
            # depois que o acórdão citado entrar.
            mudadas = avaliacao.casar_com_corpus(conn)
            print(f"  casamento com o corpus: {mudadas:,} teses (re)vinculadas")

        texto = avaliacao.relatorio(
            conn, est, arquivo.url, download.caminho_local(arquivo), args.ano_inicial
        )
    print(texto)
    _salvar_relatorio(texto, "fase2-avaliacao-carga")

    # O gold de trecho vem junto (§12): ele é função do excerto e do corpus, e
    # os dois acabam de ser mexidos. Custa segundos, e deixar para depois é
    # deixar o gabarito meio pronto sem nada dizendo isso.
    print("\n== gold de trecho")
    return cmd_avaliacao_gold(args)


def cmd_avaliacao_gold(args) -> int:
    """Localiza o trecho de ouro de cada tese e reescreve `avaliacao_gold` (P-8)."""
    versao = _versao_de(args)
    with db.conectar() as conn:
        with atualizacao.trava_exclusiva(conn):
            resultado = gold.localizar_recorte(conn, args.ano_inicial)
        # A procedência vem do banco, não do manifesto: localizar gold é
        # trabalho local, e não deve exigir rede para carimbar o relatório.
        url = avaliacao.arquivo_carregado(conn)
        texto = gold.relatorio(
            conn, resultado, versao, url,
            download.caminho_de(url) if url else None,
            args.ano_inicial,
        )
    print(texto)
    _salvar_relatorio(texto, "fase2-gold")
    return 0


def cmd_lexemas(args) -> int:
    """Mostra — e opcionalmente recalcula — a frequência de documento (P-5)."""
    versao = _versao_de(args)
    with db.conectar() as conn:
        if args.recalcular:
            print(f"Recalculando lexema_df da versão {versao} — "
                  "ts_stat sobre os chunks, cerca de um minuto.", flush=True)
            with atualizacao.trava_exclusiva(conn):
                df = busca_lexical.recalcular_df(conn, versao)
            print(f"  {df.lexemas:,} lexemas distintos sobre {df.total_chunks:,} "
                  f"chunks em {df.segundos:,.0f}s\n")
        texto = busca_lexical.relatorio_df(
            busca_lexical.estatisticas_df(conn, versao, args.limiar)
        )
    print(texto)
    return 0


def _embeddador_aquecido(nome: str, dispositivo=None):
    """Carrega os pesos e passa uma consulta de mentira antes de medir.

    Sem isso a primeira consulta carrega 471 MB de pesos e compila kernel, e o
    "tempo de embeddar a consulta" que o comando imprime sai em **10 segundos**
    em vez dos 8,7 ms que a etapa 5 mediu. O número estaria certo e diria a
    coisa errada — quem lê quer saber o custo por consulta de um processo já de
    pé, que é o que a API vai ter.
    """
    embeddador = embedding.criar(nome, dispositivo=dispositivo)
    embeddador.consulta("aquecimento")
    return embeddador


def _acordaos_de(conn, trechos) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, num_acordao, ano_acordao, colegiado FROM acordaos"
            " WHERE id = ANY(%s)",
            ([t.acordao_id for t in trechos],),
        )
        return {linha[0]: linha[1:] for linha in cur.fetchall()}


def _imprimir_trechos(trechos, acordaos) -> None:
    for posicao, trecho in enumerate(trechos, start=1):
        num, ano, colegiado = acordaos.get(trecho.acordao_id, ("?", "?", "?"))
        corpo = " ".join((trecho.texto or "").split())
        # Os offsets vão na linha do cabeçalho porque é o que JUR07 cita: não é
        # "veio deste acórdão", é "está exatamente aqui dentro desta seção".
        print(f"{posicao:>3}. {trecho.escore:.4f}  Acórdão {num}/{ano} "
              f"{colegiado} · {trecho.secao} "
              f"[{trecho.char_inicio}:{trecho.char_fim}]")
        print(f"     {corpo[:220]}{'…' if len(corpo) > 220 else ''}")


def cmd_buscar_vetorial(args) -> int:
    """A perna vetorial pela linha de comando.

    Existe pela lição da etapa 3: a grade inteira daquela sondagem passou por
    cima de um caminho de 15,4 segundos que uma única consulta escrita à mão
    achou em dois minutos. Uma perna que só é exercitada por 2.423 enunciados de
    gabarito tem o mesmo ponto cego.
    """
    try:
        variante = _variante_de(args)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    nome = variante.modelo
    embeddador = _embeddador_aquecido(nome, args.dispositivo)
    with db.conectar() as conn:
        indice = busca_vetorial.existe_indice(conn, variante)
        vetores = busca_vetorial.quantos_vetores(conn, variante)
        if not vetores:
            print(f"erro: nenhum vetor de {variante.rotulo} no banco — rode "
                  "`./teiu embeddar`", file=sys.stderr)
            return 1
        if not indice:
            print("!! sem índice HNSW: a busca varre a tabela inteira. O resultado\n"
                  "   é o vizinho exato, e a latência não é a do sistema.\n"
                  "   Rode `./teiu indexar`.\n")
        busca = busca_vetorial.buscar(
            conn, args.consulta, embeddador=embeddador, variante=variante,
            k=args.k, ef_search=args.ef_search, com_texto=True,
            filtros=_filtros_de(args), estrategia=args.estrategia,
            iterative_scan=args.iterative_scan,
        )
        acordaos = _acordaos_de(conn, busca.trechos)

    print(f"{variante.rotulo} · {vetores:,} vetores · "
          f"índice {indice or 'AUSENTE'} · ef_search {busca.ef_search}"
          + (f" · iterative_scan {busca.iterative_scan}" if busca.iterative_scan else ""))
    if busca.filtros and not busca.filtros.vazio:
        print(f"filtro: {busca.filtros.descricao}  (amarração {busca.estrategia})")
    print(f"\n{len(busca.trechos)} trechos de {len(busca.acordaos)} acórdãos "
          f"em {busca.segundos:,.3f}s de banco "
          f"(+ {busca.segundos_embedding * 1000:,.1f} ms para embeddar a consulta"
          f"{f'; {busca.descartados} vizinhos sem trecho' if busca.descartados else ''})\n")
    _imprimir_trechos(busca.trechos, acordaos)
    return 0


def _cursor_de(texto: str | None):
    """`AAAA-MM-DD,uuid` — o cursor de keyset da listagem sem consulta.

    Uma data vazia (`,uuid`) é legítima e não é erro: é a cauda dos 31 acórdãos
    sem `data_sessao`, que o `NULLS LAST` põe no fim. Ver `filtros.listar`."""
    if not texto:
        return None
    parte_data, _, parte_id = texto.partition(",")
    if not parte_id:
        raise ValueError("o cursor é 'AAAA-MM-DD,uuid' — falta o uuid")
    data = date.fromisoformat(parte_data) if parte_data.strip() else None
    return (data, parte_id.strip())


def cmd_listar(args) -> int:
    """Filtro sem consulta textual — o caminho que não passa por perna nenhuma.

    §9 o separa dos outros de propósito: "tudo do Plenário em março de 2026" não
    tem texto a casar nem vetor a comparar. E é o **único** caminho da fase em
    que a paginação por keyset é honesta, porque a ordem por data é estável
    sobre o corpus inteiro — o escore de RRF não é, e P-10 diz isso.
    """
    filtros = _filtros_de(args)
    if filtros.secao:
        print("!! --secao é atributo de chunk e não se aplica à listagem sem\n"
              "   consulta: ela devolve acórdãos, não trechos. Ignorado.\n")
    try:
        apos = _cursor_de(args.apos)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1

    with db.conectar() as conn:
        quantos = mod_filtros.contar_acordaos(conn, filtros)
        pagina = mod_filtros.listar(conn, filtros, limite=args.k, apos=apos)

    print(f"filtro: {filtros.descricao}")
    print(f"{quantos:,} acórdãos casam o filtro; "
          f"mostrando {len(pagina)}, do mais recente para o mais antigo\n")
    for posicao, a in enumerate(pagina, start=1):
        print(f"{posicao:>3}. Acórdão {a.num_acordao}/{a.ano_acordao} "
              f"{a.colegiado} · {a.data_sessao} · {a.relator}")
        print(f"     {a.processo or 'sem processo'} · "
              f"{a.tipo_processo or 'sem tipo'}")
    if len(pagina) == args.k:
        data, ident = pagina[-1].cursor
        print(f"\npróxima página: --apos '{data or ''},{ident}'")
    return 0


def cmd_buscar_hibrida(args) -> int:
    """A busca de verdade pela linha de comando — a mesma que `GET /busca` serve.

    O critério de pronto nº 1 da fase exige que o comando e o endpoint devolvam
    "exatamente o mesmo", e até a etapa 9 isso não era verdade: a CLI rodava uma
    perna por vez. Não era um jeito diferente de fundir, era ausência de fusão —
    e a saída que um humano usa para conferir a busca mostrava um ranking que
    ninguém serve. Agora os dois chamam `busca.hibrida`, e o que muda entre eles
    é só a formatação.
    """
    versao = _versao_de(args)
    variante = _variante_de(args, versao)
    embeddador = None
    if not args.sem_vetorial:
        embeddador = _embeddador_aquecido(variante.modelo, args.dispositivo)

    with db.conectar() as conn:
        resposta = mod_busca.hibrida(
            conn, args.consulta, embeddador=embeddador,
            filtros=_filtros_de(args), pagina=args.pagina, tamanho=args.k,
            recuperados=args.recuperados, versao=versao, variante=variante,
            ef_search=args.ef_search, estrategia=args.estrategia,
            iterative_scan=args.iterative_scan, teto=args.teto or None,
            limiar=args.limiar, quantos_termos=args.termos,
        )

    if resposta.aviso:
        print(f"!! {resposta.aviso}\n")
    if resposta.filtros and not resposta.filtros.vazio:
        print(f"filtro: {resposta.filtros.descricao}\n")
    for perna in resposta.pernas:
        detalhe = perna.detalhe
        extra = (f"termos {', '.join(detalhe['termos'])} · "
                 f"{detalhe['candidatos']:,} candidatos"
                 if perna.nome == "lexical"
                 else f"ef_search {detalhe['ef_search']} · "
                      f"iterative_scan {detalhe['iterative_scan'] or '—'}")
        print(f"  {perna.nome:<9} {perna.trechos:>4} trechos em "
              f"{perna.segundos:,.2f}s — {extra}")
    print(f"\n{resposta.recuperados} trechos de {resposta.acordaos} acórdãos no "
          f"conjunto recuperado{' — NO TETO' if resposta.no_teto else ''}; "
          f"página {resposta.pagina} de {resposta.paginas} "
          f"({resposta.segundos:,.2f}s)\n")

    for posicao, item in enumerate(
            resposta.itens, start=(resposta.pagina - 1) * resposta.tamanho + 1):
        a = item.acordao
        # As duas posições ao lado do RRF: é o que responde "por que este
        # resultado apareceu", e é o que a API devolve em `escore`. Um traço quer
        # dizer que aquela perna não trouxe este chunk, que é diferente de tê-lo
        # trazido lá embaixo.
        lex = f"L{item.lexico.posicao:>3}" if item.lexico else "L  —"
        vet = f"V{item.vetorial.posicao:>3}" if item.vetorial else "V  —"
        corpo = " ".join((item.trecho or "").split())
        print(f"{posicao:>3}. {item.rrf:.5f} [{lex} {vet}]  "
              f"Acórdão {a.num}/{a.ano} {a.colegiado} · {item.secao} "
              f"[{item.char_inicio}:{item.char_fim}]")
        print(f"     {corpo[:200]}{'…' if len(corpo) > 200 else ''}")
    if resposta.pagina < resposta.paginas:
        print(f"\npróxima página: --pagina {resposta.pagina + 1}")
    return 0


def cmd_buscar(args) -> int:
    """O despachante dos quatro caminhos de busca da linha de comando.

    Sem consulta é a listagem de §9; `--vetorial` e `--so-lexical` são as pernas
    sozinhas, que continuam existindo porque é com elas que se depura uma delas;
    e o padrão é a **fusão**, que é o que a API serve.
    """
    filtros = _filtros_de(args)
    if not args.consulta:
        if filtros.vazio:
            print("erro: sem consulta e sem filtro não há o que buscar — dê um "
                  "texto, ou um filtro de §9 para listar", file=sys.stderr)
            return 1
        return cmd_listar(args)
    if args.vetorial:
        return cmd_buscar_vetorial(args)
    if not args.so_lexical:
        return cmd_buscar_hibrida(args)
    versao = _versao_de(args)
    with db.conectar() as conn:
        busca = busca_lexical.buscar(
            conn, args.consulta, versao=versao, teto=args.teto or None, k=args.k,
            limiar=args.limiar, quantos_termos=args.termos, com_texto=True,
            filtros=filtros, estrategia=args.estrategia,
        )
        acordaos = _acordaos_de(conn, busca.trechos)
        total = busca_lexical.total_chunks_da_df(conn, versao)

    if not filtros.vazio:
        print(f"filtro: {filtros.descricao}  (amarração {busca.estrategia})\n")

    selecao = busca.selecao
    if selecao.df_ausente:
        print("!! lexema_df vazia para esta versão: sem seleção por raridade.")
        print("   Rode `./teiu lexemas --recalcular`.\n")
    if selecao.so_comuns:
        print("!! nenhum termo abaixo do limiar; usados os menos comuns.\n")
    print("Termos escolhidos (lexema · chunks em que aparece)")
    for termo in selecao.escolhidos:
        print(f"  {termo.lexema:<24} {termo.ndoc:>10,}  {termo.fracao(total):>6.2%}")
    if selecao.reserva:
        print(f"  reserva: {', '.join(t.lexema for t in selecao.reserva)}")
    if selecao.ausentes:
        print(f"  fora do corpus: {', '.join(t.lexema for t in selecao.ausentes)}")

    print(f"\n{len(busca.trechos)} trechos de {len(busca.acordaos)} acórdãos "
          f"em {busca.segundos:,.2f}s "
          f"({busca.candidatos:,} candidatos{' — NO TETO' if busca.no_teto else ''}"
          f"{f', {busca.tentativas} tentativas' if busca.tentativas > 1 else ''})\n")

    _imprimir_trechos(busca.trechos, acordaos)
    return 0


def cmd_explicar(args) -> int:
    """Etapa 9 de §15: o plano do Postgres para cada combinação de filtro (P-7).

    Carrega o modelo porque a perna vetorial faz parte da pergunta — o filtro
    dentro da CTE do k-NN é justamente o caso em que o índice pode parar de
    responder. `--sem-vetorial` roda só a lexical, e o relatório declara o que
    ficou de fora em vez de omitir.
    """
    versao = _versao_de(args)
    variante = _variante_de(args, versao)
    embeddador = None
    if not args.sem_vetorial:
        embeddador = _embeddador_aquecido(variante.modelo, args.dispositivo)

    consultas = args.consulta or list(explicacao.CONSULTAS)
    with db.conectar() as conn:
        rodada = explicacao.rodar(
            conn, versao=versao, variante=variante, embeddador=embeddador,
            consultas=consultas, k=args.k, ef_search=args.ef_search,
            repeticoes=args.repeticoes,
            progresso=lambda texto: print(f"  {texto}", flush=True),
        )
    texto = explicacao.relatorio(rodada)
    print("\n" + texto)
    destino = _salvar_relatorio(texto, "fase2-filtros")
    explicacao.salvar_medidas(rodada, destino.with_suffix(".jsonl"))
    print(f"medidas cruas em {destino.with_suffix('.jsonl').relative_to(config.RAIZ)}")
    return 0


def cmd_servir(args) -> int:
    """Sobe a API de §10 — ou mede o caminho que ela serve, com `--aferir`.

    Os dois no mesmo comando de propósito: o que `--aferir` mede é exatamente o
    que `servir` entrega, e um comando separado convidaria os dois a divergirem.
    """
    if args.aferir:
        return _aferir_api(args)

    from . import api

    print(f"{api.TITULO} — versão {config.VERSAO_PIPELINE}")
    with db.conectar() as conn:
        estado = mod_busca.saude(
            conn, variante=_variante_de(args, _versao_de(args)),
            versao=_versao_de(args),
        )
    for problema in estado.get("problemas", []):
        print(f"!! {problema}")
    print(f"   chunking {estado['versao_chunking']} · "
          f"{estado['chunks']:,} chunks · {estado['vetores']:,} vetores "
          f"({estado['cobertura']:.1%} do recorte de P-3)")
    base = f"http://{args.host}:{args.porta}"
    if args.so_api:
        print(f"\n{base}/saude   {base}/docs\n")
    else:
        print(f"\n   a interface   {base}/")
        print(f"   a mesma em JSON  {base}/docs   {base}/saude\n")
    api.servir(porta=args.porta, host=args.host,
               sem_vetorial=args.sem_vetorial, so_api=args.so_api)
    return 0


def _aferir_api(args) -> int:
    """A latência do caminho servido — o número de entrega da etapa 10.

    Em processo por padrão, e por HTTP com `--url`. Os dois medem a mesma busca;
    o que o segundo acrescenta é FastAPI, a serialização e o socket, e a
    diferença entre as duas colunas é o tamanho desse acréscimo. Rodar os dois
    na mesma leva é o que permite dizer se vale mexer em algum deles.
    """
    if args.html and not args.url:
        print("erro: --html mede a página servida e precisa de --url; suba o "
              "servidor com `./teiu servir` primeiro", file=sys.stderr)
        return 1
    versao = _versao_de(args)
    variante = _variante_de(args, versao)
    embeddador = None
    if not args.sem_vetorial and not args.url:
        embeddador = _embeddador_aquecido(variante.modelo, args.dispositivo)

    with db.conectar() as conn:
        casos = busca_lexical.amostra(
            conn, args.consultas + args.aquecer, args.ano_inicial)
        estado = mod_busca.saude(conn, variante=variante, versao=versao)
    if not casos:
        print("erro: nenhuma tese no gabarito — rode `./teiu avaliacao carregar`",
              file=sys.stderr)
        return 1
    consultas = [c.enunciado for c in casos]

    lista = latencia.cenarios(ano=args.ano_dos_filtros,
                              colegiado=args.colegiado_do_filtro,
                              relator=args.relator_do_filtro)
    rodadas = []
    for cenario in lista:
        print(f"  {cenario.nome} …", flush=True)
        if args.url:
            rodada = latencia.medir_por_http(
                args.url, consultas, cenario, aquecimento=args.aquecer,
                recuperados=args.recuperados)
            if args.html:
                # Intercaladas por consulta, alternando quem vai primeiro. A
                # primeira versão rodava as duas em sequência e mediu o cache:
                # o HTML saiu mais rápido que o JSON em quatro dos cinco
                # cenários, porque encontrava quentes as mesmas páginas que a
                # rodada anterior acabara de trazer.
                rodada, html = latencia.medir_par_por_http(
                    args.url, consultas, cenario, aquecimento=args.aquecer,
                    recuperados=args.recuperados)
                rodadas.append(rodada)
                rodada = html
        else:
            rodada = latencia.medir_em_processo(
                db.conectar, consultas, cenario, embeddador=embeddador,
                aquecimento=args.aquecer, recuperados=args.recuperados,
                versao=versao, variante=variante, ef_search=args.ef_search)
        rodadas.append(rodada)
        print(f"    p50 {rodada.p50():.3f}s · p95 {rodada.p95():.3f}s "
              f"· {len(rodada.medidas)} medidas", flush=True)

    cabecalho = [
        "Cabeçalho (§11)",
        f"  onde ................ {args.url or 'em processo, sem HTTP'}"
        + ("  ·  JSON e HTML lado a lado (Fase 3, etapa 4)" if args.html else ""),
        f"  chunking ............ {versao} — {estado['chunks']:,} chunks",
        f"  variante ............ {estado['variante']}",
        f"  vetores ............. {estado['vetores']:,} de "
        f"{estado['recorte_vetorial']:,} ({estado['cobertura']:.1%} do recorte "
        "de P-3)",
        f"  índice .............. {estado['indice'] or 'AUSENTE'}",
        f"  perna vetorial ...... "
        + ("desligada nesta aferição" if not embeddador and not args.url
           else f"ef_search {busca_vetorial.ef_efetivo(args.ef_search, args.recuperados)}"),
        f"  recuperados ......... {args.recuperados} candidatos por perna (P-10)",
        f"  consultas ........... {args.consultas} por cenário, "
        f"{args.aquecer} de aquecimento descartadas antes",
        "  as consultas ........ enunciados da Jurisprudência Selecionada. São",
        "                        enunciados, não perguntas de gente — o risco de",
        "                        §16 vale aqui como vale no recall",
    ]
    texto = latencia.relatorio(rodadas, cabecalho)
    print("\n" + texto)
    _salvar_relatorio(texto, "fase2-latencia")
    return 0


def _configuracao(texto: str) -> busca_lexical.Configuracao:
    """`teto:limiar:termos` — `0` ou `-` no teto quer dizer sem teto."""
    partes = (texto.split(":") + ["", "", ""])[:3]
    teto = None if partes[0] in ("", "0", "-", "sem") else int(partes[0])
    return busca_lexical.Configuracao(
        teto=teto,
        limiar=float(partes[1]) if partes[1] else busca_lexical.LIMIAR_DF,
        termos=int(partes[2]) if partes[2] else busca_lexical.TERMOS,
    )


def cmd_avaliacao_teto(args) -> int:
    """Etapa 3 de §15: como limitar o conjunto de candidatos da perna lexical.

    A latência do teto já estava medida em §2.4 (0,28 s de mediana contra
    13,72 s de pior caso sem teto). O que faltava é o preço: o teto corta em
    ordem física, e nada garante que os melhores candidatos estivessem nos
    primeiros N. A sondagem compara o teto com a alternativa que corta em ordem
    de raridade — limiar de df e número de termos.
    """
    versao = _versao_de(args)
    configuracoes = ([_configuracao(t) for t in args.configuracoes.split(",")]
                     if args.configuracoes else list(busca_lexical.GRADE))
    with db.conectar() as conn:
        casos = busca_lexical.amostra(conn, args.amostra, args.ano_inicial)
        if not casos:
            print("erro: nenhuma tese com gold no recorte — rode "
                  "`./teiu avaliacao carregar`", file=sys.stderr)
            return 1
        if not busca_lexical.total_chunks_da_df(conn, versao):
            print("erro: lexema_df vazia para esta versão — rode "
                  "`./teiu lexemas --recalcular`", file=sys.stderr)
            return 1

        print(f"{len(casos)} consultas × {len(configuracoes)} configurações, "
              f"versão {versao}\n", flush=True)
        rodadas = busca_lexical.sondar(
            conn, casos, configuracoes, versao, k=args.k,
            profundidade=args.profundidade,
        )
        # O diagnóstico do teto: uma consulta qualquer da amostra, mostrando de
        # onde vieram os candidatos que ele deixou passar.
        com_teto = next((c for c in configuracoes if c.teto), None)
        anos: list[tuple] = []
        if com_teto is not None:
            exemplo = busca_lexical.buscar(
                conn, casos[0].enunciado, versao=versao, teto=com_teto.teto,
                k=1, limiar=com_teto.limiar, quantos_termos=com_teto.termos,
            )
            anos = busca_lexical.anos_dos_candidatos(
                conn, exemplo.tsquery, versao, com_teto.teto
            )
        texto = busca_lexical.relatorio_sondagem(
            conn, rodadas, casos, versao, k=args.k,
            profundidade=args.profundidade, ano_inicial=args.ano_inicial,
            anos=anos,
        )
    print(texto)
    _salvar_relatorio(texto, "fase2-teto")
    return 0


def cmd_avaliar(args) -> int:
    """A avaliação de §11 — as duas pernas sozinhas e a fusão delas.

    Nenhum modo é padrão, e isso é de propósito: um relatório de busca que não
    diga qual perna mediu é um número sem referência. `--so-lexical` é a régua da
    etapa 4, `--so-vetorial` é a etapa 6, `--fundir` é a etapa 7 — e o relatório
    carimba a escolha no cabeçalho de §11.
    """
    versao = _versao_de(args)
    if args.reemitir:
        return _reemitir(args)
    if args.varrer:
        return _varrer(args)
    if not (args.so_lexical or args.so_vetorial or args.fundir):
        print("erro: escolha a perna. `--so-lexical` é a régua (D-031), "
              "`--so-vetorial` é a etapa 6 e `--fundir` é a etapa 7.",
              file=sys.stderr)
        return 1
    if args.fundir:
        return _avaliar_fundir(args, versao)
    if args.so_vetorial:
        return _avaliar_vetorial(args, versao)

    configuracoes = ([_configuracao(t) for t in args.configuracoes.split(",")]
                     if args.configuracoes else list(avaliar.GRADE))
    with db.conectar() as conn:
        if not busca_lexical.total_chunks_da_df(conn, versao):
            print("erro: lexema_df vazia para esta versão — rode "
                  "`./teiu lexemas --recalcular`", file=sys.stderr)
            return 1
        conjunto = avaliar.casos(conn, versao, args.ano_inicial, args.amostra)
        if not conjunto:
            print("erro: nenhuma tese casada no recorte — rode "
                  "`./teiu avaliacao carregar`", file=sys.stderr)
            return 1
        total = avaliar.total_do_recorte(conn, args.ano_inicial)
        com_gold = sum(1 for c in conjunto if c.tem_gold)
        print(f"{len(conjunto):,} consultas de {total:,} teses do recorte "
              f"({com_gold:,} com gold de trecho) × {len(configuracoes)} "
              f"{'configuração' if len(configuracoes) == 1 else 'configurações'}, "
              f"versão {versao}\n", flush=True)

        # O aquecimento vem antes da primeira medida e não depois: com o cache
        # frio a mesma consulta leva 3,83 s em vez de 0,23 s, e a coluna de
        # latência estaria medindo o disco.
        aquecidas = avaliar.aquecer(
            conn, conjunto, configuracoes[0], versao, args.aquecer,
            profundidade=args.profundidade,
        )
        if aquecidas.quantas:
            print(f"  {aquecidas.quantas} consultas de aquecimento, descartadas "
                  f"(mediana fria {aquecidas.mediana:.2f}s)\n", flush=True)

        rodadas = []
        for indice, configuracao in enumerate(configuracoes):
            rodadas.append(avaliar.rodar(
                conn, conjunto, configuracao, versao, k=args.k,
                profundidade=args.profundidade, rotulo=chr(65 + indice),
            ))
        texto = avaliar.relatorio(
            conn, rodadas, versao, k=args.k, profundidade=args.profundidade,
            ano_inicial=args.ano_inicial, total_recorte=total,
            aquecimento=aquecidas,
        )
    return _fechar_avaliacao(texto, rodadas, args, versao, total, aquecidas)


def _fechar_avaliacao(texto, rodadas, args, versao, total, aquecidas) -> int:
    """Imprime, salva o relatório e grava a execução ao lado dele.

    O dado bruto ao lado da leitura: a rodada inteira custa mais de uma hora, e
    recortar de outro jeito depois não pode exigir repeti-la. Rodadas relidas do
    disco não são regravadas — elas já existem no arquivo de onde vieram, e
    copiá-las para dentro desta execução faria duas cópias do mesmo dado com dois
    carimbos de tempo diferentes.
    """
    print(texto)
    destino = _salvar_relatorio(texto, "fase2-avaliacao")
    medidas_novas = [r for r in rodadas if not r.de_arquivo]
    medidas = avaliar.salvar_execucao(medidas_novas, destino, {
        "versao": versao, "k": args.k, "profundidade": args.profundidade,
        "ano_inicial": args.ano_inicial, "aquecimento": aquecidas.quantas,
        "aquecimento_mediana": round(aquecidas.mediana, 4),
        "aquecimento_p95": round(aquecidas.p95, 4),
        "total_recorte": total, "emitido_em": datetime.now(),
        "pareada_com": [r.de_arquivo for r in rodadas if r.de_arquivo],
    })
    print(f"medidas por consulta em {medidas.relative_to(config.RAIZ)}")
    return 0


def _avaliar_vetorial(args, versao: str) -> int:
    """Etapa 6 de §15: a perna vetorial sozinha, contra a régua da etapa 4.

    `--contra` é o que torna a comparação pareada sem custar outra rodada de 76
    minutos: a execução da etapa 4 está gravada em `relatorios/`, viu exatamente
    as mesmas consultas na mesma ordem — `casos()` ordena por `md5(chave_origem)`
    — e `discordancias` confere esse pareamento antes de aplicar McNemar. O que
    **não** é comparável entre as duas é latência: são duas tardes e dois estados
    de cache, e o relatório diz isso na linha da rodada relida.
    """
    try:
        variante = _variante_de(args, versao)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    nome = variante.modelo

    # Cada execução contribui com a **primeira** rodada dela, que é a de
    # referência daquele relatório: a execução da etapa 4 gravou duas
    # configurações lexicais, e a régua é a A (D-031). Trazer as duas encheria a
    # tabela com uma comparação que já foi feita e publicada.
    relidas = _rodadas_de_contra(args.contra)

    embeddador = _embeddador_aquecido(nome, args.dispositivo)
    with db.conectar() as conn:
        vetores = busca_vetorial.quantos_vetores(conn, variante)
        no_recorte = embedding.chunks_a_embeddar(conn, versao)
        if not vetores:
            print(f"erro: nenhum vetor de {variante.rotulo} no banco — rode "
                  "`./teiu embeddar` (etapa 6)", file=sys.stderr)
            return 1
        if vetores < no_recorte:
            print(f"!! cobertura incompleta: {vetores:,} vetores de {no_recorte:,} "
                  "chunks do recorte de P-3.\n   O recall medido é o desta cobertura, "
                  "e o relatório carimba os dois números.\n", flush=True)

        # O índice entra na configuração, e não só no cabeçalho: sem ele a busca
        # é exata — outro experimento, com outro nome na tabela de resultados. É
        # o que permite as duas rodadas conviverem num relatório só e a diferença
        # entre elas ser lida como "o que o HNSW custa".
        indice = busca_vetorial.existe_indice(conn, variante) or ""
        configuracao = busca_vetorial.Configuracao(
            modelo=nome, versao=variante.versao,
            com_prefixo=variante.com_prefixo,
            # O efetivo, não o pedido: com profundidade 300 e `--ef-search 100`,
            # quem rodou foi 300, e é 300 que tem de ficar gravado na execução.
            ef_search=busca_vetorial.ef_efetivo(
                _ef_searches(args.ef_search)[0][0], args.profundidade
            ),
            indice=indice,
        )
        if not indice:
            print("!! sem índice HNSW: a busca é exata e varre a tabela inteira.\n"
                  "   O recall é o teto do modelo; a latência não é a do sistema.\n"
                  "   Rode `./teiu indexar`.\n", flush=True)

        conjunto = avaliar.casos(conn, versao, args.ano_inicial, args.amostra)
        if not conjunto:
            print("erro: nenhuma tese casada no recorte — rode "
                  "`./teiu avaliacao carregar`", file=sys.stderr)
            return 1
        total = avaliar.total_do_recorte(conn, args.ano_inicial)
        com_gold = sum(1 for c in conjunto if c.tem_gold)
        print(f"{len(conjunto):,} consultas de {total:,} teses do recorte "
              f"({com_gold:,} com gold de trecho), perna vetorial, "
              f"{variante.rotulo}, ef_search {configuracao.ef_search}\n",
              flush=True)

        aquecidas = avaliar.aquecer(
            conn, conjunto, configuracao, versao, args.aquecer,
            profundidade=args.profundidade, embeddador=embeddador,
        )
        if aquecidas.quantas:
            print(f"  {aquecidas.quantas} consultas de aquecimento, descartadas "
                  f"(mediana fria {aquecidas.mediana:.3f}s — é a medida de cache "
                  f"frio que §7 pede)\n", flush=True)

        rodada = avaliar.rodar(
            conn, conjunto, configuracao, versao, k=args.k,
            profundidade=args.profundidade, rotulo="A", embeddador=embeddador,
        )
        pareaveis = [r for r in relidas if _pareavel(r, conjunto)]
        rodadas = [rodada] + pareaveis
        if len(pareaveis) < len(relidas):
            print(f"!! {len(relidas) - len(pareaveis)} execução(ões) de --contra não "
                  "viram as mesmas consultas na mesma ordem; McNemar não se aplica "
                  "e elas ficaram de fora.\n", file=sys.stderr)
        texto = avaliar.relatorio(
            conn, rodadas, versao, k=args.k, profundidade=args.profundidade,
            ano_inicial=args.ano_inicial, total_recorte=total,
            aquecimento=aquecidas,
        )
    return _fechar_avaliacao(texto, rodadas, args, versao, total, aquecidas)


def _ef_searches(texto: str) -> list[tuple[int, bool]]:
    """`"300,1000,exata"` vira `[(300, False), (1000, False), (0, True)]`.

    Cada item é uma perna vetorial da varredura. `exata` é a busca sem índice —
    o teto do modelo —, e ela entra como valor de `ef_search` porque é
    exatamente isso que a etapa 7 varre: quanto do que o HNSW cortou volta se a
    busca ficar mais cara.
    """
    saida: list[tuple[int, bool]] = []
    for pedaco in str(texto).split(","):
        pedaco = pedaco.strip().lower()
        if not pedaco:
            continue
        saida.append((0, True) if pedaco in ("exata", "exato")
                     else (int(pedaco), False))
    return saida or [(busca_vetorial.EF_SEARCH, False)]


def _nome_da_perna(configuracao, exata: bool) -> str:
    """O nome de uma perna vetorial **dentro do material**.

    Carrega a variante desde a etapa 8, e isso não é cosmético: o nome é a chave
    pela qual a fusão pede a lista daquela perna, e é por ele que o relatório
    junta duas pernas de materiais diferentes. Duas variantes chamadas
    `vetorial ef 1000` seriam a mesma perna para todo o resto do código.
    """
    fim = "exata" if exata else f"ef {configuracao.ef_search}"
    return f"vetorial {configuracao.variante.tag} {fim}"


def _grade_da_varredura(args) -> tuple[tuple[float, ...], tuple[int, ...]]:
    razoes = (tuple(float(x) for x in args.razoes.split(",") if x.strip())
              if args.razoes else fusao.RAZOES)
    ks = (tuple(int(x) for x in args.k_rrf.split(",") if x.strip())
          if args.k_rrf else fusao.KS_RRF)
    return razoes, ks


def _rodadas_de_contra(caminhos: str | None, conjunto=None) -> list:
    """As rodadas já gravadas contra as quais esta etapa se compara.

    Dois formatos, e a diferença importa. Um `.csv/.json` é uma **execução**:
    guarda a posição do ouro por consulta, que basta para McNemar e não basta
    para fundir nada — dela entra a primeira rodada, que é a de referência
    daquele relatório. Um `.jsonl` é um **material** de fusão: guarda as listas,
    e dele entram a fusão vencedora e as pernas que a compõem, remontadas sem
    tocar no banco.

    É este segundo caminho que a etapa 8 usa: o material da etapa 7 é o termo de
    comparação de toda variante nova, e reemiti-lo custa segundos de CPU em vez
    de mais uma passada de banco de meia hora.
    """
    saida: list = []
    for pedaco in (caminhos or "").split(","):
        if not pedaco.strip():
            continue
        caminho = Path(pedaco.strip())
        if not caminho.is_absolute():
            caminho = config.RAIZ / caminho
        if caminho.suffix == ".jsonl" or (caminho.with_suffix(".jsonl").is_file()
                                          and not caminho.suffix):
            saida += _rodadas_do_material(
                fusao.carregar(caminho.with_suffix(".jsonl")))
        else:
            do_arquivo, _ = avaliar.carregar_execucao(caminho)
            saida += do_arquivo[:1]
    if conjunto is not None:
        saida = [r for r in saida if _pareavel(r, conjunto)]
    return saida


def _rodadas_do_material(material, k: int = busca_lexical.K):
    """A fusão adotada e as pernas de um material gravado, sem banco.

    **O ponto padrão de P-6, e não o argmax de uma varredura nova.** A etapa 7
    varreu 350 pontos para descobrir que a superfície satura — 24 dos 70 pontos
    da grade empatam dentro de 0,01 de MRR — e a regra que ficou no código é que
    o padrão vence o argmax quando eles empatam. Rodar a grade inteira de novo
    aqui custaria minutos de CPU por material relido para reencontrar a mesma
    resposta; e, pior, compararia a variante nova contra um argmax que a etapa
    de origem não adotou. O que se relê é a configuração que aquela etapa
    publicou.

    Entre as pernas vetoriais do material, ganha a de melhor MRR **com índice**:
    a busca exata é teto de referência, não configuração servível.
    """
    lexical = material.lexicais()[0]
    pontos = [
        fusao.varrer(material, lexical, vetorial, (1.0,), (fusao.K_RRF,), k)[0]
        for vetorial in material.vetoriais()
    ]
    com_indice = [p for p in pontos
                  if not fusao.configuracao_da_perna(material, p.vetorial).exata]
    escolhido = fusao.melhor(com_indice or pontos, "mrr", k)
    # A fusão adotada e as **duas pernas dela** — não as cinco `ef_search` que o
    # material guarda. A varredura de `ef_search` é resultado da etapa 7 e já
    # está publicada; repeti-la em toda tabela desta etapa encheria a comparação
    # com sete linhas de contexto para três de conteúdo.
    rodadas = [
        fusao.rodada(material, escolhido.configuracao),
        fusao.rodada_de_perna(material, lexical),
        fusao.rodada_de_perna(material, escolhido.vetorial),
    ]
    nome_do_arquivo = material.meta.get("arquivo", "material")
    for rodada in rodadas:
        rodada.de_arquivo = nome_do_arquivo
    return rodadas


def _relatorio_da_fusao(conn, material, k, profundidade, ano_inicial, total,
                        aquecidas, razoes, ks, extras=()):
    """A varredura, as pernas sozinhas e a fusão vencedora — um relatório só.

    As três configurações que §11 exige lado a lado saem **da mesma passada de
    banco**, e essa é a diferença de desenho em relação à etapa 6. Lá a
    comparação era com uma execução de outra tarde (`--contra`), e a coluna de
    latência não era comparável entre as linhas — dois estados de cache. Aqui as
    pernas sozinhas são reconstruídas do mesmo material que a fusão usa, então a
    latência de cada linha foi medida no mesmo banco, no mesmo minuto.
    """
    lexical = material.lexicais()[0]
    pontos: list = []
    for vetorial in material.vetoriais():
        pontos += fusao.varrer(material, lexical, vetorial, razoes, ks, k)

    # O campeão sai de entre as pernas que **usam o índice**, e a busca exata
    # fica na tabela como teto. Não é timidez: sem índice o pgvector varre 1,2
    # milhão de vetores por consulta, e isso não é uma configuração que a API da
    # etapa 10 possa servir. Pôr o teto no cabeçalho como "a fusão desta fase"
    # seria carimbar um sistema que ninguém vai rodar.
    com_indice = [p for p in pontos
                  if not fusao.configuracao_da_perna(material, p.vetorial).exata]
    escolhido, campeao = fusao.escolher(com_indice or pontos, "mrr", k)
    rodadas: list = [fusao.rodada(material, escolhido.configuracao)]
    if escolhido is not campeao:
        # O argmax entra como linha própria, e não como nota de rodapé: é o
        # McNemar entre ele e o escolhido que mostra se a regra de "não trocar o
        # padrão por ruído" custou alguma coisa. Escondê-lo seria pedir que o
        # leitor confiasse na regra em vez de conferi-la.
        rodadas.append(fusao.rodada(material, campeao.configuracao))
    rodadas += [fusao.rodada_de_perna(material, lexical)] + [
        fusao.rodada_de_perna(material, nome) for nome in material.vetoriais()
    ]
    # As rodadas relidas entram **depois** das desta passada, e marcadas: a
    # primeira linha da tabela é sempre a rodada da etapa corrente, e é contra
    # ela que o McNemar de §11 pareia as outras. Como as consultas são as mesmas
    # e na mesma ordem — `casos()` ordena por `md5(chave_origem)`, que não
    # depende de chunking nem de modelo —, o pareamento vale entre variantes.
    rodadas += list(extras)
    texto = avaliar.relatorio(
        conn, rodadas, material.meta.get("versao", ""), k=k,
        profundidade=profundidade, ano_inicial=ano_inicial, total_recorte=total,
        aquecimento=aquecidas,
        extra=fusao.relatorio_varredura(pontos, material, lexical, k, ks, razoes),
    )
    return texto, rodadas


def _avaliar_fundir(args, versao: str) -> int:
    """Etapa 7 de §15: as duas pernas numa passada, e a varredura em cima delas.

    O que a etapa descobriu ao começar: §15 promete varrer "sobre as listas já
    recuperadas", e as execuções gravadas das etapas 4 e 6 **não têm listas** —
    elas guardam a posição do ouro, que basta para medir uma perna sozinha e não
    basta para fundir duas (ver o cabeçalho de `fusao.py`). Por isso este comando
    recupera de novo: uma passada por perna, com o coletor montando o material da
    varredura no caminho. Depois disso, milhares de combinações custam segundos —
    e `--varrer` as refaz de graça, sem banco.
    """
    try:
        variante = _variante_de(args, versao)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    nome = variante.modelo
    razoes, ks = _grade_da_varredura(args)
    pedidas = _ef_searches(args.ef_search)

    embeddador = _embeddador_aquecido(nome, args.dispositivo)
    with db.conectar() as conn:
        if not busca_lexical.total_chunks_da_df(conn, versao):
            print("erro: lexema_df vazia para esta versão — rode "
                  "`./teiu lexemas --recalcular`", file=sys.stderr)
            return 1
        vetores = busca_vetorial.quantos_vetores(conn, variante)
        if not vetores:
            print(f"erro: nenhum vetor de {variante.rotulo} no banco — rode "
                  "`./teiu embeddar` (etapa 6)", file=sys.stderr)
            return 1
        indice = busca_vetorial.existe_indice(conn, variante) or ""
        if not indice and any(not exata for _, exata in pedidas):
            print("!! sem índice HNSW: toda perna vetorial desta rodada é exata,\n"
                  "   e o `ef_search` pedido não muda nada. Rode `./teiu indexar`.\n",
                  flush=True)

        conjunto = avaliar.casos(conn, versao, args.ano_inicial, args.amostra)
        if not conjunto:
            print("erro: nenhuma tese casada no recorte — rode "
                  "`./teiu avaliacao carregar`", file=sys.stderr)
            return 1
        total = avaliar.total_do_recorte(conn, args.ano_inicial)
        com_gold = sum(1 for c in conjunto if c.tem_gold)
        print(f"{len(conjunto):,} consultas de {total:,} teses do recorte "
              f"({com_gold:,} com gold de trecho), fusão RRF, "
              f"{1 + len(pedidas)} pernas, {variante.rotulo}\n", flush=True)

        lexical = avaliar.GRADE[0]
        aquecidas = avaliar.aquecer(
            conn, conjunto, lexical, versao, args.aquecer,
            profundidade=args.profundidade,
        )
        if aquecidas.quantas:
            print(f"  {aquecidas.quantas} consultas de aquecimento, descartadas "
                  f"(mediana fria {aquecidas.mediana:.2f}s)\n", flush=True)

        coletor = fusao.Coletor()
        material = fusao.Material()

        # A perna lexical primeiro, e uma só: a régua de D-031. Varrer
        # configurações lexicais aqui multiplicaria a passada de banco mais cara
        # da fase por nada — a etapa 4 já mediu que a diferença entre elas é
        # ruído.
        rodada = avaliar.rodar(
            conn, conjunto, lexical, versao, k=args.k,
            profundidade=args.profundidade, rotulo="lexical",
            coletor=coletor, nome_no_material="lexical",
        )
        material.pernas.append({
            "nome": "lexical", "perna": "lexical", "limiar": lexical.limiar,
            "termos": lexical.termos, "teto": lexical.teto,
            "segundos": round(rodada.segundos, 3),
        })

        vistas: set = set()
        for ef_search, exata in pedidas:
            configuracao = busca_vetorial.Configuracao(
                modelo=nome, versao=variante.versao,
                com_prefixo=variante.com_prefixo,
                ef_search=busca_vetorial.ef_efetivo(ef_search or args.profundidade,
                                                    args.profundidade),
                indice="" if exata else indice,
            )
            rotulo = _nome_da_perna(configuracao, exata)
            if rotulo in vistas:
                # O piso de `ef_efetivo` faz 100 e 200 aterrissarem os dois em
                # 300 quando a profundidade é 300. São a mesma perna, e medi-la
                # duas vezes gastaria uma passada de banco para sobrescrever a
                # anterior no material.
                print(f"  ({rotulo} já foi medida — `ef_search` {ef_search} cai no "
                      f"piso do k de leitura, {args.profundidade})", flush=True)
                continue
            vistas.add(rotulo)
            rodada = avaliar.rodar(
                conn, conjunto, configuracao, versao, k=args.k,
                profundidade=args.profundidade, rotulo=rotulo,
                embeddador=embeddador, coletor=coletor, nome_no_material=rotulo,
            )
            material.pernas.append({
                "nome": rotulo, "perna": "vetorial", "modelo": nome,
                "versao_chunking": variante.versao,
                "com_prefixo": variante.com_prefixo,
                "ef_search": configuracao.ef_search,
                "indice": configuracao.indice,
                "segundos": round(rodada.segundos, 3),
            })

        material.consultas = coletor.consultas
        material.meta = {
            "versao": versao, "k": args.k, "profundidade": args.profundidade,
            "ano_inicial": args.ano_inicial, "consultas": len(conjunto),
            "total_recorte": total, "emitido_em": datetime.now(),
        }
        # O material é gravado **antes** do relatório, e não depois: as passadas
        # de banco acima são a parte cara e irrepetível da etapa, e a varredura
        # que vem a seguir é minutos de CPU que `--varrer` refaz de graça. Se
        # algo estourar na montagem do relatório, o que custou meia hora já está
        # no disco.
        caminho = fusao.salvar(
            material,
            config.RELATORIOS_DIR / f"fase2-fusao-{datetime.now():%Y%m%d-%H%M}",
        )
        texto, rodadas = _relatorio_da_fusao(
            conn, material, args.k, args.profundidade, args.ano_inicial,
            total, aquecidas, razoes, ks,
            extras=_rodadas_de_contra(args.contra, conjunto),
        )

    codigo = _fechar_avaliacao(texto, rodadas, args, versao, total, aquecidas)
    tamanho = caminho.stat().st_size / 1024 ** 2
    print(f"material da varredura em {caminho.relative_to(config.RAIZ)} "
          f"({tamanho:,.1f} MB) — `./teiu avaliar --varrer "
          f"{caminho.relative_to(config.RAIZ)}` revarre sem banco")
    return codigo


def _varrer(args) -> int:
    """Revarre um material gravado. Nenhuma busca roda, nenhum modelo carrega.

    É o que a varredura existe para permitir: mudar a grade de pesos, apertar o
    `k` em torno do ótimo ou acrescentar uma métrica não pode custar as duas
    passadas de banco de novo.
    """
    caminho = Path(args.varrer)
    if not caminho.is_absolute():
        caminho = config.RAIZ / caminho
    material = fusao.carregar(caminho)
    razoes, ks = _grade_da_varredura(args)
    print(f"revarrendo {caminho.with_suffix('').name}: "
          f"{len(material.pernas)} pernas × {len(material.consultas):,} consultas, "
          f"recuperadas em {material.meta.get('emitido_em', '?')}\n")
    if args.ler:
        try:
            material = fusao.truncar(material, args.ler)
        except ValueError as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 1
        print(f"lendo {args.ler} trechos por perna em vez dos "
              f"{material.meta['profundidade_recuperada']} recuperados — "
              f"é a profundidade que a API serve (P-10)\n")
    # Os parâmetros de leitura vêm do **material**, e não da linha de comando:
    # revarrer não pode reinterpretar com outro `k` uma lista que foi recuperada
    # com o `k` de lá. O que a linha de comando escolhe é a grade da fusão.
    meta = material.meta
    with db.conectar() as conn:
        texto, rodadas = _relatorio_da_fusao(
            conn, material, meta.get("k", args.k),
            meta.get("profundidade", args.profundidade), meta.get("ano_inicial"),
            meta.get("total_recorte"), avaliar.Aquecimento(quantas=0), razoes, ks,
            extras=_rodadas_de_contra(args.contra),
        )
    print(texto)
    _salvar_relatorio(texto, "fase2-avaliacao")
    return 0


def _pareavel(rodada, conjunto) -> bool:
    """Se a rodada relida viu as mesmas consultas, na mesma ordem."""
    return [str(m.caso.tese_id) for m in rodada.medidas] == [
        str(c.tese_id) for c in conjunto
    ]


def _reemitir(args) -> int:
    """Reemite o relatório de uma execução já gravada, sem medir de novo.

    O cabeçalho continua vindo do banco — ele carimba o corpus e o gabarito, que
    é o que dá sentido aos números —, mas nenhuma busca roda. É assim que um
    corte novo entra num relatório de uma hora sem custar outra hora.
    """
    caminho = Path(args.reemitir)
    if not caminho.is_absolute():
        caminho = config.RAIZ / caminho
    rodadas, meta = avaliar.carregar_execucao(caminho)
    print(f"reemitindo {caminho.with_suffix('').name}: "
          f"{len(rodadas)} configurações × {len(rodadas[0].medidas):,} consultas, "
          f"medidas em {meta.get('emitido_em', '?')}\n")
    with db.conectar() as conn:
        texto = avaliar.relatorio(
            conn, rodadas, meta["versao"], k=meta["k"],
            profundidade=meta["profundidade"], ano_inicial=meta["ano_inicial"],
            total_recorte=meta.get("total_recorte"),
            aquecimento=meta.get("aquecimento", 0),
            reemitido_de=meta.get("emitido_em"),
        )
    print(texto)
    _salvar_relatorio(texto, "fase2-avaliacao")
    return 0


def cmd_embedding_aferir(args) -> int:
    """Etapa 5 de §15: o serviço de embedding existe, e é medido nesta máquina.

    A sondagem de §2.8 rodou num ambiente descartável, com o torch instalado à
    mão fora do projeto — é o que a pendência "a GPU não está configurada no
    projeto" dizia. Este comando é o que fecha essa pendência: os mesmos números,
    pelo `requirements-ml.txt` versionado, sobre chunks reais do corpus.

    Nada é escrito no banco. Embeddar o corpus é a etapa 6.
    """
    versao = _versao_de(args)
    with db.conectar() as conn:
        chunks = embedding.amostra_de_chunks(conn, versao, args.amostra)
        if not chunks:
            print(f"erro: nenhum chunk da versão {versao} — rode `./teiu chunkar`",
                  file=sys.stderr)
            return 1
        total = embedding.chunks_a_embeddar(conn, versao)
        # As consultas de latência saem do próprio gabarito: enunciado não é
        # consulta de gente (D-030), mas é o texto que a etapa 6 vai embeddar
        # 2.423 vezes, e medir com ele é medir o que vai acontecer.
        casos = busca_lexical.amostra(conn, 10, args.ano_inicial)
    consultas = [c.enunciado for c in casos] or [
        "responsabilidade solidária de empresa contratada por sobrepreço"
    ]

    try:
        dispositivo = embedding.escolher_dispositivo(args.dispositivo)
    except (RuntimeError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(f"{len(chunks)} chunks da versão {versao}, modelo "
          f"{args.modelo or config.MODELO_EMBEDDING} em {dispositivo.nome} "
          f"({dispositivo.motivo}).")
    if not dispositivo.eh_gpu:
        print("  !! sem GPU: a comparação fp16 × fp32 de P-11 não roda, e a\n"
              "     projeção do corpus é a de CPU — 36,5 h em §2.5.")
    print("  a primeira execução baixa os pesos do modelo (~470 MB).\n", flush=True)

    afericao = embedding.aferir(
        chunks, consultas, nome=args.modelo, dispositivo=args.dispositivo,
        lote=args.lote, com_cpu=not args.sem_cpu, total_chunks=total,
        vizinhos=args.vizinhos, com_prefixo=not args.sem_prefixo,
    )
    texto = embedding.relatorio(afericao, versao)
    print(texto)
    _salvar_relatorio(texto, "fase2-embedding")
    concordancia = afericao.concordancia
    return 0 if (concordancia is None or concordancia.aprovada()) else 1


def cmd_embeddar(args) -> int:
    """Etapa 6 de §15: o corpus inteiro vira vetor no banco.

    São 1 h 17 min de placa pelo que a etapa 5 mediu, e a rodada é retomável por
    construção — a anti-junção é a retomada. O `Ctrl-C` termina o lote corrente e
    sai limpo; o segundo mata na hora.
    """
    versao = _versao_de(args)
    try:
        variante = _variante_de(args, versao)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    nome = variante.modelo

    try:
        dispositivo = embedding.escolher_dispositivo(args.dispositivo)
    except (RuntimeError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1

    with db.conectar() as conn:
        # A trava de D-024, e ela vale mais aqui do que em qualquer outro
        # comando: duas rodadas simultâneas fechariam a mesma lista de pendentes
        # e embeddariam tudo duas vezes, gastando duas horas de placa para o
        # segundo COPY morrer na chave primária.
        with atualizacao.trava_exclusiva(conn):
            if args.refazer:
                removidos = embeddar.apagar(conn, variante)
                print(f"  --refazer: {removidos:,} vetores apagados\n", flush=True)

            embeddador = embedding.criar(
                nome, dispositivo=args.dispositivo, lote=args.lote
            )
            print(f"{variante.rotulo} em {dispositivo.nome} "
                  f"({dispositivo.motivo}), lote de {args.lote}.")
            print("  a primeira execução baixa os pesos do modelo.\n", flush=True)

            interrupcao = embeddar.Interrupcao(
                aviso=lambda: print("\n  !! interrupção pedida — terminando o lote "
                                    "corrente e saindo limpo (Ctrl-C de novo mata)\n",
                                    flush=True)
            )
            try:
                with embeddar.capturar_sigint(interrupcao):
                    resultado = embeddar.embeddar(
                        conn, embeddador, variante, lote=args.lote_escrita,
                        limite=args.limite, interrupcao=interrupcao,
                    )
            except KeyboardInterrupt:
                # O segundo Ctrl-C. A transação do lote em curso cai inteira e o
                # banco fica consistente; o que se perde são os segundos dele.
                conn.rollback()
                print("\n  interrompido no meio do lote — nada corrompido, "
                      "`./teiu embeddar` retoma pela anti-junção.", file=sys.stderr)
                return 130

            if resultado.escritos or resultado.ja_existiam:
                resultado.ida_e_volta = embeddar.conferir_ida_e_volta(
                    conn, embeddador, variante, quantos=args.conferir,
                )
            cobertura = embeddar.cobertura(conn, variante)

    texto = embeddar.relatorio(resultado, cobertura)
    print(texto)
    _salvar_relatorio(texto, "fase2-embeddar")
    if resultado.ida_e_volta and not resultado.ida_e_volta.aprovada:
        print("erro: a conferência de ida e volta reprovou — ver acima.",
              file=sys.stderr)
        return 1
    return 0 if not resultado.interrompido else 130


def cmd_indexar(args) -> int:
    """O índice HNSW, com `maintenance_work_mem` elevado só nesta sessão."""
    try:
        variante = _variante_de(args)
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1

    with db.conectar() as conn:
        with atualizacao.trava_exclusiva(conn):
            vetores = embeddar.ja_escritos(conn, variante)
            if not vetores:
                print(f"erro: nenhum vetor de {variante.rotulo} no banco — rode "
                      "`./teiu embeddar`", file=sys.stderr)
                return 1
            print(f"Indexando {vetores:,} vetores de {variante.rotulo} — "
                  f"{args.memoria} de maintenance_work_mem, "
                  f"{args.workers} workers.\n", flush=True)
            try:
                indice = embeddar.criar_indice(
                    conn, variante, m=args.m,
                    ef_construction=args.ef_construction, memoria=args.memoria,
                    workers=args.workers, refazer=args.refazer,
                )
            except Exception as exc:
                conn.rollback()
                print(f"erro: {type(exc).__name__}: {exc}", file=sys.stderr)
                if "shared memory" in str(exc):
                    # O erro fala em disco e o problema é RAM: a construção
                    # paralela aloca o maintenance_work_mem inteiro no /dev/shm
                    # do contêiner. Sem esta linha, a mensagem do Postgres manda
                    # procurar espaço em disco, que é o que não falta aqui.
                    print(
                        f"\n  A construção paralela quer {args.memoria} em memória "
                        "compartilhada, e o /dev/shm do contêiner é menor que isso.\n"
                        "  Dois caminhos: subir `shm_size` no docker-compose.yml "
                        "(e `docker compose up -d`),\n"
                        "  ou `./teiu indexar --workers 0` — a construção serial "
                        "usa memória do próprio processo.",
                        file=sys.stderr,
                    )
                return 1
    texto = embeddar.relatorio_do_indice(indice)
    print(texto)
    _salvar_relatorio(texto, "fase2-indice")
    return 0


# --------------------------------------------------------------------- parser

def _opcoes_de_chunking(p) -> None:
    p.add_argument("--alvo", type=int, default=chunking.ALVO)
    p.add_argument("--minimo", type=int, default=chunking.MINIMO)
    p.add_argument("--maximo", type=int, default=chunking.MAXIMO)
    p.add_argument("--sobrepor", type=int, default=chunking.SOBREPOR)
    p.add_argument("--versao", default=None,
                   help="rótulo da versão; por padrão é derivado de --alvo e --sobrepor")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="teiu", description="Teiú — jurisprudência do TCU")
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("migrar", help="aplica migrações pendentes").set_defaults(func=cmd_migrar)

    p = sub.add_parser("manifesto", help="lê o manifesto do TCU e registra os arquivos")
    p.add_argument("--ano-inicial", type=int, default=None)
    p.set_defaults(func=cmd_manifesto)

    p = sub.add_parser("construir", help="do zero ao recorte carregado e chunkado")
    p.add_argument("--ano-inicial", type=int, default=None)
    p.add_argument("--sem-chunk", action="store_true")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_construir)

    p = sub.add_parser("ingerir", help="baixa e carrega um ano de acórdãos")
    p.add_argument("--ano", type=int, required=True)
    p.add_argument("--forcar-download", action="store_true")
    p.add_argument("--sem-chunk", action="store_true")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_ingerir)

    p = sub.add_parser("chunkar", help="gera chunks a partir das seções já carregadas")
    p.add_argument("--ano", type=int, default=None)
    p.add_argument("--refazer", action="store_true",
                   help="apaga os chunks desta versão antes de gerar")
    p.add_argument("--simular", default=None, metavar="ALVO[:MAX][,...]",
                   help="não escreve nada: chunka uma amostra de seções nos alvos "
                        "dados e mede a truncagem pelo tokenizador do modelo "
                        "(etapa 8, D-019)")
    p.add_argument("--amostra", type=int, default=1500,
                   help="seções da amostra de --simular")
    p.add_argument("--modelo", default=None, help="com --simular")
    p.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"])
    p.add_argument("--sem-prefixo", action="store_true",
                   help="com --simular: mede sem o prefixo contextual (D-002)")
    p.add_argument("--taxa", type=float, default=TAXA_MEDIDA,
                   help="chunks/s para projetar horas em --simular")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_chunkar)

    p = sub.add_parser("atualizar", help="relê o manifesto e reprocessa só o que mudou")
    p.add_argument("--ano-inicial", type=int, default=None)
    p.add_argument("--completo", action="store_true",
                   help="força a varredura completa em vez de esperar o ciclo de 7 dias")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_atualizar)

    p = sub.add_parser("verificar", help="confere as invariantes do corpus")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_verificar)

    p = sub.add_parser("medir", help="relatório de medição sobre o que está no banco")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_medir)

    p = sub.add_parser("avaliacao", help="o conjunto de avaliação da Fase 2")
    sub_aval = p.add_subparsers(dest="subcomando", required=True)
    q = sub_aval.add_parser("carregar",
                            help="baixa a Jurisprudência Selecionada, casa com o "
                                 "corpus e localiza o gold")
    q.add_argument("--ano-inicial", type=int, default=None)
    q.add_argument("--forcar-download", action="store_true")
    _opcoes_de_chunking(q)   # a carga termina no gold, e o relatório dele mede diluição
    q.set_defaults(func=cmd_avaliacao_carregar)

    q = sub_aval.add_parser("gold",
                            help="localiza o trecho de ouro de cada tese (P-8)")
    q.add_argument("--ano-inicial", type=int, default=None)
    _opcoes_de_chunking(q)
    q.set_defaults(func=cmd_avaliacao_gold)

    q = sub_aval.add_parser("teto",
                            help="mede o efeito do teto de candidatos no recall")
    q.add_argument("--ano-inicial", type=int, default=None)
    q.add_argument("--amostra", type=int, default=120,
                   help="quantas teses sortear (padrão: 120)")
    q.add_argument("--configuracoes", default=None,
                   help="'teto:limiar:termos' separadas por vírgula; a primeira é "
                        "a referência. Padrão: a grade de busca_lexical.GRADE")
    q.add_argument("--k", type=int, default=busca_lexical.K)
    q.add_argument("--profundidade", type=int, default=busca_lexical.PROFUNDIDADE)
    _opcoes_de_chunking(q)
    q.set_defaults(func=cmd_avaliacao_teto)

    p = sub.add_parser("avaliar", help="recall e MRR contra a Jurisprudência "
                                       "Selecionada (§11)")
    p.add_argument("--so-lexical", action="store_true",
                   help="mede só a perna lexical — a régua da fase (D-031)")
    p.add_argument("--so-vetorial", action="store_true",
                   help="mede só a perna vetorial (etapa 6)")
    p.add_argument("--fundir", action="store_true",
                   help="a etapa 7: mede as duas pernas numa passada só, grava o "
                        "material e varre pesos e k do RRF sobre as listas "
                        "recuperadas")
    p.add_argument("--varrer", default=None, metavar="ARQUIVO",
                   help="revarre um material já gravado (o .jsonl/.json de uma "
                        "rodada --fundir), sem tocar no banco")
    p.add_argument("--ler", type=int, default=None, metavar="N",
                   help="com --varrer: funde só os N primeiros trechos de cada "
                        "perna, em vez dos recuperados. É como se mede o que a "
                        f"API entrega, que lê {mod_busca.RECUPERADOS} (P-10). "
                        "Ler mais fundo que o recuperado não existe")
    p.add_argument("--razoes", default=None, metavar="W[,W...]",
                   help="pesos da perna vetorial a varrer, com a lexical em 1,0; "
                        f"padrão: {','.join(f'{r:g}' for r in fusao.RAZOES)}")
    p.add_argument("--k-rrf", default=None, metavar="K[,K...]",
                   help="valores de k do RRF a varrer; padrão: "
                        f"{','.join(str(k) for k in fusao.KS_RRF)}")
    p.add_argument("--contra", default=None, metavar="ARQUIVOS",
                   help="pareia com rodadas já gravadas e aplica McNemar sem "
                        "remedir: execuções (.csv/.json — entra a primeira "
                        "rodada) ou materiais de fusão (.jsonl — entram a fusão "
                        "vencedora e as pernas). Separados por vírgula. É como a "
                        "etapa 8 compara variantes de embedding entre si")
    p.add_argument("--modelo", default=None,
                   help=f"padrão: {config.MODELO_EMBEDDING}")
    p.add_argument("--sem-prefixo", action="store_true",
                   help="mede a variante embeddada sem prefixo contextual (D-002)")
    p.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"])
    p.add_argument("--ef-search", default=str(busca_vetorial.EF_SEARCH),
                   metavar="N[,N...|exata]",
                   help=f"padrão: {busca_vetorial.EF_SEARCH}, nunca abaixo do k de "
                        "leitura. Com --fundir aceita uma lista separada por "
                        "vírgula — cada valor é uma perna vetorial da varredura — "
                        "e `exata` acrescenta a busca sem índice, que é o teto do "
                        "modelo")
    p.add_argument("--ano-inicial", type=int, default=None)
    p.add_argument("--amostra", type=int, default=None,
                   help="quantas teses medir; o padrão é o recorte inteiro")
    p.add_argument("--configuracoes", default=None,
                   help="'teto:limiar:termos' separadas por vírgula; a primeira é "
                        "a referência. Padrão: avaliar.GRADE")
    p.add_argument("--k", type=int, default=busca_lexical.K)
    p.add_argument("--profundidade", type=int, default=busca_lexical.PROFUNDIDADE)
    p.add_argument("--aquecer", type=int, default=50,
                   help="consultas rodadas e descartadas antes de medir; 0 desliga")
    p.add_argument("--reemitir", default=None, metavar="ARQUIVO",
                   help="reemite o relatório de uma execução gravada (o .csv/.json "
                        "ao lado do relatório), sem medir de novo")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_avaliar)

    p = sub.add_parser("lexemas", help="frequência de documento por lexema (P-5)")
    p.add_argument("--recalcular", action="store_true",
                   help="reescreve a tabela a partir de ts_stat sobre os chunks")
    p.add_argument("--limiar", type=float, default=busca_lexical.LIMIAR_DF)
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_lexemas)

    p = sub.add_parser("embedding", help="o serviço de embedding da Fase 2 (P-2, P-11)")
    sub_emb = p.add_subparsers(dest="subcomando", required=True)
    q = sub_emb.add_parser("aferir",
                           help="mede velocidade, tokenização e fp16 × fp32 "
                                "nesta máquina")
    q.add_argument("--modelo", default=None,
                   help=f"padrão: {config.MODELO_EMBEDDING}")
    q.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"],
                   help="padrão: TEIU_DISPOSITIVO (auto). 'cuda' sem placa é erro,"
                        " não queda silenciosa para a CPU")
    q.add_argument("--amostra", type=int, default=256,
                   help="chunks reais sorteados do corpus (padrão: 256, como §2.5)")
    q.add_argument("--lote", type=int, default=embedding.LOTE)
    q.add_argument("--vizinhos", type=int, default=10,
                   help="profundidade da sobreposição na comparação fp16 × fp32")
    q.add_argument("--sem-cpu", action="store_true",
                   help="pula a coluna de CPU, que é a demorada")
    q.add_argument("--sem-prefixo", action="store_true",
                   help="embedda o chunk sem o prefixo contextual de D-002")
    q.add_argument("--ano-inicial", type=int, default=None)
    _opcoes_de_chunking(q)
    q.set_defaults(func=cmd_embedding_aferir)

    p = sub.add_parser("embeddar", help="embedda o corpus e grava os vetores (etapa 6)")
    p.add_argument("--modelo", default=None, help=f"padrão: {config.MODELO_EMBEDDING}")
    p.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"])
    p.add_argument("--lote", type=int, default=embedding.LOTE,
                   help=f"lote da placa (padrão: {embedding.LOTE}); reduz sozinho "
                        "se faltar VRAM")
    p.add_argument("--lote-escrita", type=int, default=embeddar.LOTE,
                   help=f"chunks por COPY e por ida ao banco (padrão: {embeddar.LOTE})")
    p.add_argument("--limite", type=int, default=None,
                   help="embedda no máximo N chunks — para rodada de fumaça")
    p.add_argument("--conferir", type=int, default=embeddar.AMOSTRA_DA_CONFERENCIA,
                   help="tamanho da amostra da conferência de ida e volta")
    p.add_argument("--refazer", action="store_true",
                   help="apaga os vetores deste modelo antes de começar")
    p.add_argument("--sem-prefixo", action="store_true",
                   help="embedda o chunk sem o prefixo contextual de D-002")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_embeddar)

    p = sub.add_parser("indexar", help="cria o índice HNSW sobre os vetores (§4)")
    p.add_argument("--sem-prefixo", action="store_true",
                   help="indexa a variante sem prefixo contextual (D-002)")
    p.add_argument("--modelo", default=None, help=f"padrão: {config.MODELO_EMBEDDING}")
    p.add_argument("--m", type=int, default=16)
    p.add_argument("--ef-construction", type=int, default=64)
    p.add_argument("--memoria", default="2GB",
                   help="maintenance_work_mem na sessão do CREATE INDEX (§14.1)")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--refazer", action="store_true",
                   help="derruba o índice existente e constrói de novo")
    # A versão de chunking entra no predicado do índice desde a etapa 8: sem
    # estas opções, `./teiu indexar` construiria sempre sobre o alvo padrão,
    # inclusive quando os vetores recém-escritos são de outro.
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_indexar)

    p = sub.add_parser("explicar",
                       help="EXPLAIN ANALYZE das combinações de filtro (etapa 9, P-7)")
    p.add_argument("--consulta", action="append",
                   help="repetível; o padrão são as três consultas fixas de §18")
    p.add_argument("--sem-vetorial", action="store_true",
                   help="só a perna lexical; não carrega o modelo")
    p.add_argument("--sem-prefixo", action="store_true")
    p.add_argument("--modelo", default=None, help=f"padrão: {config.MODELO_EMBEDDING}")
    p.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"])
    p.add_argument("--k", type=int, default=explicacao.K)
    p.add_argument("--ef-search", type=int, default=busca_vetorial.EF_SEARCH)
    p.add_argument("--repeticoes", type=int, default=explicacao.REPETICOES,
                   help="execuções quentes por combinação; a fria é sempre 1")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_explicar)

    p = sub.add_parser("buscar", help="busca lexical, vetorial ou listagem, "
                                      "com os filtros de §9 (P-5, P-7)")
    p.add_argument("--sem-prefixo", action="store_true",
                   help="com --vetorial: a variante sem prefixo contextual (D-002)")
    # Opcional desde a etapa 9: filtro sem consulta é caso legítimo de §9, e
    # cai na listagem por data com keyset de verdade.
    p.add_argument("consulta", nargs="?", default=None)
    p.add_argument("--vetorial", action="store_true",
                   help="só a perna vetorial (§7), sem fundir")
    p.add_argument("--so-lexical", action="store_true",
                   help="só a perna lexical (P-5), sem fundir e sem carregar o "
                        "modelo — é a régua de D-031")
    p.add_argument("--sem-vetorial", action="store_true",
                   help="funde só o que houver: responde sem a perna vetorial e "
                        "diz que respondeu, como a API faz sem o modelo")
    p.add_argument("--pagina", type=int, default=1,
                   help="a página dentro do conjunto recuperado (P-10)")
    p.add_argument("--recuperados", type=int, default=mod_busca.RECUPERADOS,
                   help=f"candidatos por perna antes da fusão; padrão "
                        f"{mod_busca.RECUPERADOS} (P-10)")
    p.add_argument("--modelo", default=None, help=f"padrão: {config.MODELO_EMBEDDING}")
    p.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"])
    p.add_argument("--ef-search", type=int, default=busca_vetorial.EF_SEARCH,
                   help=f"padrão: {busca_vetorial.EF_SEARCH}; nunca fica abaixo do k")
    p.add_argument("--k", type=int, default=busca_lexical.K)
    p.add_argument("--teto", type=int, default=busca_lexical.TETO,
                   help="teto de candidatos; 0 desliga, que é o padrão (D-030)")
    p.add_argument("--limiar", type=float, default=busca_lexical.LIMIAR_DF)
    p.add_argument("--termos", type=int, default=busca_lexical.TERMOS)
    p.add_argument("--estrategia", default=mod_filtros.ESTRATEGIA,
                   choices=list(mod_filtros.ESTRATEGIAS),
                   help="como o filtro se prende ao chunk (P-7); medido na etapa 9")
    p.add_argument("--iterative-scan", default=None,
                   choices=list(busca_vetorial.MODOS_ITERATIVOS),
                   help=f"com --vetorial e filtro; padrão {busca_vetorial.ITERATIVE_SCAN}")
    p.add_argument("--apos", metavar="AAAA-MM-DD,uuid",
                   help="sem consulta: a próxima página da listagem (keyset)")
    _opcoes_de_filtro(p)
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_buscar)

    p = sub.add_parser("servir", help="sobe a API de §10 (etapa 10)")
    p.add_argument("--porta", type=int, default=8000)
    p.add_argument("--host", default="127.0.0.1",
                   help="padrão local; 0.0.0.0 expõe na rede, e a LGPD de §17 "
                        "ainda não foi resolvida")
    p.add_argument("--sem-vetorial", action="store_true",
                   help="não carrega o modelo: a API responde só com a perna "
                        "lexical e declara isso em /saude")
    p.add_argument("--so-api", action="store_true",
                   help="sem a interface da Fase 3: só as rotas de JSON")
    p.add_argument("--aferir", action="store_true",
                   help="não sobe nada: mede a latência do caminho servido e "
                        "escreve o relatório da etapa 10")
    p.add_argument("--url", default=None,
                   help="com --aferir: mede por HTTP contra um servidor já no "
                        "ar, em vez de em processo")
    p.add_argument("--html", action="store_true",
                   help="com --aferir --url: mede também a página da interface "
                        "em cada cenário, lado a lado com o JSON (Fase 3)")
    p.add_argument("--consultas", type=int, default=latencia.CONSULTAS,
                   help=f"com --aferir: medidas por cenário (padrão {latencia.CONSULTAS})")
    p.add_argument("--aquecer", type=int, default=latencia.AQUECIMENTO,
                   help="com --aferir: consultas descartadas antes de medir")
    p.add_argument("--recuperados", type=int, default=mod_busca.RECUPERADOS,
                   help=f"candidatos por perna antes da fusão (P-10); padrão "
                        f"{mod_busca.RECUPERADOS}")
    p.add_argument("--ef-search", type=int, default=busca_vetorial.EF_SEARCH)
    p.add_argument("--modelo", default=None, help=f"padrão: {config.MODELO_EMBEDDING}")
    p.add_argument("--dispositivo", default=None, choices=["auto", "cuda", "cpu"])
    p.add_argument("--ano-inicial", type=int, default=None)
    p.add_argument("--ano-dos-filtros", type=int, default=2025,
                   help="o ano usado nos cenários com filtro de data")
    p.add_argument("--colegiado-do-filtro", default="Plenário")
    p.add_argument("--relator-do-filtro", default="VITAL DO RÊGO")
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_servir)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

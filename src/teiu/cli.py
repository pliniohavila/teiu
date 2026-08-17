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
  python -m teiu buscar "texto"         # perna lexical (P-5)
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime

from . import (atualizacao, avaliacao, busca_lexical, chunking, config, db,
               download, gold, indexacao, ingestao, manifesto, medicao,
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


def _versao_de(args) -> str:
    return getattr(args, "versao", None) or chunking.versao(args.alvo, args.sobrepor)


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


def _salvar_relatorio(texto: str, nome: str) -> None:
    config.RELATORIOS_DIR.mkdir(parents=True, exist_ok=True)
    destino = config.RELATORIOS_DIR / f"{nome}-{datetime.now():%Y%m%d-%H%M}.txt"
    destino.write_text(texto, encoding="utf-8")
    print(f"\nrelatório salvo em {destino.relative_to(config.RAIZ)}")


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


def cmd_chunkar(args) -> int:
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


def cmd_buscar(args) -> int:
    """A perna lexical pela linha de comando. Sem fusão e sem filtros — eles são
    das etapas 7 e 9; aqui é P-5 sozinho, que é o que existe hoje."""
    versao = _versao_de(args)
    with db.conectar() as conn:
        busca = busca_lexical.buscar(
            conn, args.consulta, versao=versao, teto=args.teto or None, k=args.k,
            limiar=args.limiar, quantos_termos=args.termos, com_texto=True,
        )
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, num_acordao, ano_acordao, colegiado FROM acordaos"
                " WHERE id = ANY(%s)",
                ([t.acordao_id for t in busca.trechos],),
            )
            acordaos = {linha[0]: linha[1:] for linha in cur.fetchall()}
        total = busca_lexical.total_chunks_da_df(conn, versao)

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

    for posicao, trecho in enumerate(busca.trechos, start=1):
        num, ano, colegiado = acordaos.get(trecho.acordao_id, ("?", "?", "?"))
        corpo = " ".join((trecho.texto or "").split())
        # Os offsets vão na linha do cabeçalho porque é o que JUR07 cita: não é
        # "veio deste acórdão", é "está exatamente aqui dentro desta seção".
        print(f"{posicao:>3}. {trecho.escore:.4f}  Acórdão {num}/{ano} "
              f"{colegiado} · {trecho.secao} "
              f"[{trecho.char_inicio}:{trecho.char_fim}]")
        print(f"     {corpo[:220]}{'…' if len(corpo) > 220 else ''}")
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

    p = sub.add_parser("lexemas", help="frequência de documento por lexema (P-5)")
    p.add_argument("--recalcular", action="store_true",
                   help="reescreve a tabela a partir de ts_stat sobre os chunks")
    p.add_argument("--limiar", type=float, default=busca_lexical.LIMIAR_DF)
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_lexemas)

    p = sub.add_parser("buscar", help="busca lexical pela linha de comando (P-5)")
    p.add_argument("consulta")
    p.add_argument("--k", type=int, default=busca_lexical.K)
    p.add_argument("--teto", type=int, default=busca_lexical.TETO,
                   help="teto de candidatos; 0 desliga, que é o padrão (D-030)")
    p.add_argument("--limiar", type=float, default=busca_lexical.LIMIAR_DF)
    p.add_argument("--termos", type=int, default=busca_lexical.TERMOS)
    _opcoes_de_chunking(p)
    p.set_defaults(func=cmd_buscar)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

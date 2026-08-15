"""Interface de linha de comando do Teiú.

  python -m teiu migrar
  python -m teiu manifesto
  python -m teiu ingerir --ano 2024
  python -m teiu medir
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from . import config, db, download, ingestao, manifesto, medicao


def cmd_migrar(_args) -> int:
    aplicadas = db.migrar()
    if aplicadas:
        for nome in aplicadas:
            print(f"aplicada: {nome}")
    else:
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
        with conn.cursor() as cur:
            for a in arquivos:
                cur.execute(
                    """
                    INSERT INTO ingestao_arquivos
                        (arquivo_url, base, ano, tamanho_texto, status)
                    VALUES (%s, %s, %s, %s, 'pendente')
                    ON CONFLICT (arquivo_url) DO UPDATE SET
                        tamanho_texto = EXCLUDED.tamanho_texto,
                        visto_em = now()
                    """,
                    (a.url, a.base, a.ano, a.tamanho_texto),
                )
        conn.commit()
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
    caminho = download.baixar(arquivo, forcar=args.forcar_download)

    print("  calculando sha256 do arquivo...")
    hash_arquivo = db.sha256_arquivo(caminho)

    inicio = datetime.now()
    with db.conectar() as conn:
        try:
            est = ingestao.carregar_arquivo(conn, arquivo, caminho, hash_arquivo)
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
        print(f"\n  {est.registros_carregados:,} acórdãos em {decorrido:,.0f}s "
              f"({est.registros_carregados / max(decorrido, 1):,.0f}/s)")

        texto = medicao.relatorio(conn, est)
    print(texto)
    _salvar_relatorio(texto, f"fase0-ingestao-{args.ano}")
    return 0


def cmd_medir(_args) -> int:
    with db.conectar() as conn:
        texto = medicao.relatorio(conn)
    print(texto)
    _salvar_relatorio(texto, "fase0-medicao")
    return 0


def _salvar_relatorio(texto: str, nome: str) -> None:
    config.RELATORIOS_DIR.mkdir(parents=True, exist_ok=True)
    destino = config.RELATORIOS_DIR / f"{nome}-{datetime.now():%Y%m%d-%H%M}.txt"
    destino.write_text(texto, encoding="utf-8")
    print(f"\nrelatório salvo em {destino.relative_to(config.RAIZ)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="teiu", description="Teiú — jurisprudência do TCU")
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("migrar", help="aplica migrações pendentes").set_defaults(func=cmd_migrar)

    p = sub.add_parser("manifesto", help="lê o manifesto do TCU e registra os arquivos")
    p.add_argument("--ano-inicial", type=int, default=None)
    p.set_defaults(func=cmd_manifesto)

    p = sub.add_parser("ingerir", help="baixa e carrega um ano de acórdãos")
    p.add_argument("--ano", type=int, required=True)
    p.add_argument("--forcar-download", action="store_true")
    p.set_defaults(func=cmd_ingerir)

    sub.add_parser("medir", help="relatório de medição sobre o que está no banco").set_defaults(
        func=cmd_medir
    )

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

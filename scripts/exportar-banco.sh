#!/usr/bin/env bash
# Exporta o banco inteiro para um arquivo único, transportável para outra máquina.
#
#   ./scripts/exportar-banco.sh                      # dumps/teiu-AAAAMMDD-HHMM.dump
#   ./scripts/exportar-banco.sh /outro/caminho.dump
#
# O que sai daqui é `pg_dump -Fc`: **o dado, não os índices**. São 2,89 GB contra
# os 9.570 MB do banco e os 11,5 GB do volume do Docker, porque os ~2,1 GB de
# índice (1.408 MB só do HNSW) viram uma linha de `CREATE INDEX` que o import
# reconstrói do outro lado. Ver D-038.
#
# O banco continua servindo durante a exportação — `pg_dump` roda numa transação
# REPEATABLE READ e não bloqueia leitura nem escrita. Medido nesta máquina:
# **7 min 15 s**. Não é preciso parar nada, e é essa a diferença para a cópia do
# volume, que exige `docker compose stop` antes.
set -euo pipefail
cd "$(dirname "$0")/.."

# O .env **não é sourceable**: `TEIU_USER_AGENT=Teiu/0.1 (pesquisa jurisprudencial)`
# tem parêntese sem aspas, e `source .env` morre com erro de sintaxe do bash. Daí
# ler chave por chave, em vez de carregar o arquivo inteiro.
valor_env() {
  [[ -f .env ]] || return 0
  sed -n "s/^[[:space:]]*$1=[[:space:]]*//p" .env | tail -n 1
}

CONTEINER="${TEIU_CONTEINER:-teiu-postgres}"
USUARIO="${POSTGRES_USER:-$(valor_env POSTGRES_USER)}"; USUARIO="${USUARIO:-teiu}"
BANCO="${POSTGRES_DB:-$(valor_env POSTGRES_DB)}";       BANCO="${BANCO:-teiu}"

SAIDA=""
FORCAR=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --forcar) FORCAR=1; shift ;;
    -h|--help) awk 'NR>1 && /^#/ { sub(/^# ?/, ""); print; next } NR>1 { exit }' "$0"; exit 0 ;;
    -*) echo "erro: opção desconhecida: $1" >&2; exit 2 ;;
    *)  SAIDA="$1"; shift ;;
  esac
done

if [[ -z "$SAIDA" ]]; then
  mkdir -p dumps
  SAIDA="dumps/teiu-$(date +%Y%m%d-%H%M).dump"
fi

if [[ -e "$SAIDA" && $FORCAR -eq 0 ]]; then
  echo "erro: $SAIDA já existe — use --forcar para sobrescrever" >&2
  exit 1
fi

if [[ "$(docker inspect -f '{{.State.Running}}' "$CONTEINER" 2>/dev/null)" != "true" ]]; then
  echo "erro: o contêiner $CONTEINER não está no ar — \`docker compose up -d\`" >&2
  exit 1
fi

TOTAL=$(docker exec "$CONTEINER" psql -U "$USUARIO" -d "$BANCO" -tAc \
        "SELECT pg_size_pretty(pg_database_size('$BANCO'))")
echo "Exportando $BANCO ($TOTAL no disco) de $CONTEINER para $SAIDA"
echo "  O banco continua respondendo. Leva alguns minutos."
echo

INICIO=$SECONDS

# Dump interrompido não deixa lixo com cara de dump: o .parcial some se a coisa
# morrer no meio, por erro ou por Ctrl-C.
trap 'rm -f "$SAIDA.parcial"' ERR INT TERM

# Escreve em .parcial e só renomeia no fim: um dump interrompido não pode ficar
# com o nome de um dump inteiro — é o mesmo cuidado que a ingestão toma com o
# arquivo baixado pela metade.
docker exec "$CONTEINER" pg_dump -U "$USUARIO" -d "$BANCO" \
    --format=custom --no-owner --no-privileges > "$SAIDA.parcial"
mv "$SAIDA.parcial" "$SAIDA"

DECORRIDO=$(( SECONDS - INICIO ))

# Conferência barata de que o arquivo é um archive legível de ponta a ponta, e
# não 2,9 GB de nada: `pg_restore -l` **sem nome de arquivo** lê o archive por
# stdin e imprime o índice interno dele. (Com `-` no lugar do nome ele não
# entende que é stdin: reclama de arquivo inexistente chamado `-`.) Falhar aqui
# vale muito mais do que falhar do outro lado do scp.
ITENS=$(docker exec -i "$CONTEINER" pg_restore -l < "$SAIDA" | grep -c '^[0-9]' || true)
if [[ "$ITENS" -lt 1 ]]; then
  echo "erro: $SAIDA não é um dump legível — arquivo mantido para diagnóstico" >&2
  exit 1
fi

# O sha256 acompanha o arquivo para que a conferência do outro lado seja sobre o
# que foi transferido, e não sobre o que se espera dele. `importar-banco.sh` usa
# este arquivo sozinho, se ele estiver junto.
sha256sum "$SAIDA" > "$SAIDA.sha256"

echo
echo "Pronto — $(du -h "$SAIDA" | cut -f1) em $(( DECORRIDO / 60 )) min $(( DECORRIDO % 60 )) s, $ITENS itens no archive."
echo "  $SAIDA"
echo "  $SAIDA.sha256"
echo
echo "Na outra máquina, com o repositório no mesmo commit:"
echo "  docker compose up -d"
echo "  ./scripts/importar-banco.sh $(basename "$SAIDA")"

#!/usr/bin/env bash
# Importa um arquivo .dump para o banco desta máquina.
#
#   ./scripts/importar-banco.sh                       # acha o .dump em dumps/ ou na raiz
#   ./scripts/importar-banco.sh teiu-20260819-2055.dump
#   ./scripts/importar-banco.sh ARQ --banco teiu_rascunho
#
# O dump traz o dado; os índices são **reconstruídos aqui**, e é por isso que a
# importação demora mais que a exportação: medida nesta máquina, **12 min 51 s**
# contra os 5 a 7 min do export. O caro é o índice — o HNSW da perna vetorial em
# primeiro lugar —, com a memória de manutenção elevada aos mesmos 2 GB que
# `./teiu indexar` usa. Ver D-038.
#
# A restauração é **serial de propósito**. `pg_restore -j N` construiria vários
# índices ao mesmo tempo, cada um querendo o `maintenance_work_mem` inteiro em
# memória compartilhada, contra os 3 GB de `/dev/shm` que o docker-compose.yml
# reserva — que é exatamente o modo de falha que o comentário de lá descreve, com
# o Postgres reclamando de disco quando o que faltou foi RAM. Serial também
# dispensa copiar 2,9 GB para dentro do contêiner: o arquivo entra por stdin.
set -euo pipefail
cd "$(dirname "$0")/.."

# Ver o comentário gêmeo em exportar-banco.sh: o .env não é sourceable.
valor_env() {
  [[ -f .env ]] || return 0
  sed -n "s/^[[:space:]]*$1=[[:space:]]*//p" .env | tail -n 1
}

CONTEINER="${TEIU_CONTEINER:-teiu-postgres}"
USUARIO="${POSTGRES_USER:-$(valor_env POSTGRES_USER)}"; USUARIO="${USUARIO:-teiu}"
BANCO="${POSTGRES_DB:-$(valor_env POSTGRES_DB)}";       BANCO="${BANCO:-teiu}"

ARQUIVO=""
MEMORIA="2GB"
WORKERS=4
LIMPAR=0
VERBOSO=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --banco)    BANCO="$2"; shift 2 ;;
    --memoria)  MEMORIA="$2"; shift 2 ;;   # maintenance_work_mem do CREATE INDEX
    --workers)  WORKERS="$2"; shift 2 ;;   # 0 = construção serial do índice
    --limpar)   LIMPAR=1; shift ;;
    --verboso)  VERBOSO=1; shift ;;
    -h|--help)  awk 'NR>1 && /^#/ { sub(/^# ?/, ""); print; next } NR>1 { exit }' "$0"; exit 0 ;;
    -*) echo "erro: opção desconhecida: $1" >&2; exit 2 ;;
    *)  ARQUIVO="$1"; shift ;;
  esac
done

# 1. Achar o arquivo. Sem argumento, procura em dumps/ e na raiz — que é onde ele
#    cai quando alguém copia o dump para a pasta do projeto. Vários candidatos
#    não viram "o mais recente": viram uma pergunta, porque restaurar o dump
#    errado é caro de descobrir.
if [[ -z "$ARQUIVO" ]]; then
  mapfile -t CANDIDATOS < <(ls -1 dumps/*.dump ./*.dump 2>/dev/null || true)
  case "${#CANDIDATOS[@]}" in
    0) echo "erro: nenhum .dump em dumps/ ou na raiz do projeto — passe o caminho" >&2; exit 1 ;;
    1) ARQUIVO="${CANDIDATOS[0]}" ;;
    *) echo "erro: mais de um .dump encontrado; diga qual:" >&2
       printf '  %s\n' "${CANDIDATOS[@]}" >&2; exit 1 ;;
  esac
fi
[[ -f "$ARQUIVO" ]] || { echo "erro: $ARQUIVO não existe" >&2; exit 1; }

if [[ "$(docker inspect -f '{{.State.Running}}' "$CONTEINER" 2>/dev/null)" != "true" ]]; then
  echo "erro: o contêiner $CONTEINER não está no ar — \`docker compose up -d\`" >&2
  exit 1
fi

echo "Importando $ARQUIVO ($(du -h "$ARQUIVO" | cut -f1)) para $BANCO em $CONTEINER"

# 2. O sha256, se ele veio junto. Transferência de 2,9 GB é onde a corrupção
#    silenciosa acontece, e conferir custa segundos.
if [[ -f "$ARQUIVO.sha256" ]]; then
  echo -n "  sha256 do arquivo... "
  if (cd "$(dirname "$ARQUIVO")" && sha256sum -c --status "$(basename "$ARQUIVO").sha256"); then
    echo "confere."
  else
    echo "NÃO confere." >&2
    echo "erro: o arquivo mudou entre a exportação e agora — transfira de novo" >&2
    exit 1
  fi
else
  echo "  aviso: sem $ARQUIVO.sha256 ao lado; seguindo sem conferir a transferência."
fi

# 3. A extensão, que é o requisito que não se vê. `halfvec` exige pgvector 0.7+ e
#    o `hnsw.iterative_scan` de D-036 exige 0.8+. A imagem pgvector/pgvector:pg16
#    do docker-compose.yml entrega isso; outra imagem de Postgres, não.
VECTOR=$(docker exec "$CONTEINER" psql -U "$USUARIO" -d postgres -tAc \
         "SELECT default_version FROM pg_available_extensions WHERE name = 'vector'")
if [[ -z "$VECTOR" ]]; then
  echo "erro: esta imagem de Postgres não tem pgvector — use pgvector/pgvector:pg16" >&2
  exit 1
fi
if [[ "$(printf '%s\n0.8\n' "$VECTOR" | sort -V | head -1)" != "0.8" ]]; then
  echo "erro: pgvector $VECTOR é anterior a 0.8 — halfvec e iterative_scan exigem 0.8+" >&2
  exit 1
fi
echo "  pgvector $VECTOR disponível."

# 4. O banco de destino. Criado se não existir — é o caso do `--banco` de teste.
EXISTE=$(docker exec "$CONTEINER" psql -U "$USUARIO" -d postgres -tAc \
         "SELECT 1 FROM pg_database WHERE datname = '$BANCO'")
if [[ -z "$EXISTE" ]]; then
  echo "  banco $BANCO não existe; criando."
  docker exec "$CONTEINER" createdb -U "$USUARIO" "$BANCO"
fi

# 5. Destino vazio, ou consentimento explícito. Restaurar por cima de um banco
#    com dado é o único jeito de este script destruir alguma coisa, então ele não
#    faz isso sozinho: pede --limpar, e diz antes o que vai apagar.
TABELAS=$(docker exec "$CONTEINER" psql -U "$USUARIO" -d "$BANCO" -tAc \
          "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
if [[ "$TABELAS" -gt 0 ]]; then
  if [[ $LIMPAR -eq 0 ]]; then
    echo >&2
    echo "erro: $BANCO já tem $TABELAS tabelas em public." >&2
    echo "      Restaurar por cima mistura dois bancos e não avisa." >&2
    echo "      Para apagar o conteúdo atual e importar no lugar:" >&2
    echo "        $0 $ARQUIVO --banco $BANCO --limpar" >&2
    exit 1
  fi
  echo "  --limpar: APAGANDO as $TABELAS tabelas de public em $BANCO."
  docker exec "$CONTEINER" psql -U "$USUARIO" -d "$BANCO" -v ON_ERROR_STOP=1 \
      -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public" > /dev/null
fi

# 6. A restauração. O PGOPTIONS é o que faz o CREATE INDEX do HNSW caber em
#    memória em vez de rastejar em disco: sem ele o `maintenance_work_mem` é o
#    padrão do servidor, 64 MB, contra os 2 GB que `./teiu indexar` pede.
echo
echo "Restaurando — $MEMORIA de maintenance_work_mem, $WORKERS workers de manutenção."
echo "  A parte longa é o índice HNSW da perna vetorial, no fim. Alguns minutos."
echo
INICIO=$SECONDS
ARGS=(--dbname "$BANCO" --no-owner --no-privileges)
[[ $VERBOSO -eq 1 ]] && ARGS+=(--verbose)

set +e
docker exec -i \
  -e PGOPTIONS="-c maintenance_work_mem=$MEMORIA -c max_parallel_maintenance_workers=$WORKERS" \
  "$CONTEINER" pg_restore -U "$USUARIO" "${ARGS[@]}" < "$ARQUIVO"
CODIGO=$?
set -e
DECORRIDO=$(( SECONDS - INICIO ))

if [[ $CODIGO -ne 0 ]]; then
  echo >&2
  echo "erro: pg_restore terminou com código $CODIGO — houve item que não restaurou." >&2
  echo "      O banco pode estar pela metade; releia a saída acima antes de usar." >&2
  echo "      Se a queixa foi memória compartilhada, o índice não coube no /dev/shm:" >&2
  echo "        $0 $ARQUIVO --workers 0    # construção serial, sem /dev/shm" >&2
  exit 1
fi

# 7. Estatísticas. `pg_restore` traz o dado e os índices, mas não o que o planner
#    usa para escolher entre eles — sem ANALYZE, a primeira busca é lenta por um
#    motivo que não tem nada a ver com a Fase 2.
echo
echo "Coletando estatísticas (ANALYZE)..."
docker exec "$CONTEINER" psql -U "$USUARIO" -d "$BANCO" -q -c "ANALYZE" > /dev/null

echo
echo "Pronto — $(( DECORRIDO / 60 )) min $(( DECORRIDO % 60 )) s."
docker exec "$CONTEINER" psql -U "$USUARIO" -d "$BANCO" -c "
  SELECT (SELECT count(*) FROM acordaos)              AS acordaos,
         (SELECT count(*) FROM acordao_chunks)        AS chunks,
         (SELECT count(*) FROM chunk_embeddings_384)  AS vetores,
         (SELECT count(*) FROM lexema_df)             AS lexemas,
         (SELECT count(*) FROM pg_indexes
           WHERE schemaname = 'public' AND indexdef ILIKE '%hnsw%') AS indices_hnsw,
         pg_size_pretty(pg_database_size('$BANCO'))   AS tamanho" \
  || echo "  (o resumo falhou: o dump não tem o esquema desta versão do projeto)"

echo "Confira as invariantes antes de usar:"
echo "  ./teiu verificar"

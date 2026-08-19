-- Fase 2, etapa 8: índice HNSW parcial só em `modelo` sai de circulação.
--
-- A etapa 6 criou `chunk_emb_384_hnsw_e5s` com predicado `modelo = '...'`, e
-- naquele momento isso isolava um experimento porque só havia um por modelo. A
-- migração 006 acabou com essa coincidência: o mesmo modelo passa a ter vetores
-- de mais de uma versão de chunking e com/sem prefixo, e um índice cujo
-- predicado não menciona essas colunas continua **válido** — e passa a servir
-- vizinhos das duas variantes na mesma consulta. Não dá erro. Dá recall pior.
--
-- Derrubar é a única saída segura: o predicado de um índice não se altera. O
-- índice novo, com o predicado completo, nasce por `./teiu indexar` — que é
-- onde o `maintenance_work_mem` elevado mora (§4). Em 384 dimensões isso custou
-- 2 min 55 s na etapa 6.
--
-- `./teiu verificar` ganhou a invariante "índice isola a variante", que reprova
-- exatamente o que esta migração remove — para o caso de alguém recriar um à
-- mão.

DO $$
DECLARE alvo record;
BEGIN
  FOR alvo IN
    SELECT ic.relname AS nome
      FROM pg_index i
      JOIN pg_class ic ON ic.oid = i.indexrelid
      JOIN pg_class tc ON tc.oid = i.indrelid
      JOIN pg_am   am ON am.oid = ic.relam
     WHERE tc.relname LIKE 'chunk\_embeddings\_%'
       AND am.amname = 'hnsw'
       AND (i.indpred IS NULL
            OR pg_get_expr(i.indpred, i.indrelid) NOT LIKE '%versao_pipeline%'
            OR pg_get_expr(i.indpred, i.indrelid) NOT LIKE '%com_prefixo%')
  LOOP
    RAISE NOTICE 'derrubando índice que não isola a variante: %', alvo.nome;
    EXECUTE format('DROP INDEX %I', alvo.nome);
  END LOOP;
END $$;

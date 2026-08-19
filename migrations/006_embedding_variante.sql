-- Fase 2, etapa 8: o vetor passa a dizer de que experimento ele é.
--
-- A etapa 8 põe três embeddings do mesmo corpus vivos ao mesmo tempo — 768
-- dimensões, um alvo de chunk menor e um sem prefixo contextual — e até aqui a
-- única coisa que os distinguia na tabela era `modelo`. Isso basta para a
-- dimensão (tabelas separadas, D-004) e **não basta** para as outras duas:
--
-- * duas versões de chunking sob o mesmo rótulo de modelo dividem o mesmo
--   espaço vetorial e o mesmo índice HNSW. Metade dos vizinhos de qualquer
--   consulta viria do experimento errado. Não dá erro: dá recall pior.
-- * `./teiu embeddar --sem-prefixo` já existia e escrevia sob o mesmo rótulo,
--   contra os **mesmos** `chunk_id` — ou seja, colidia na chave primária ou
--   misturava, dependendo da ordem. É bug vivo, não risco futuro.
--
-- Por que as colunas ficam **aqui**, denormalizadas, em vez de saírem de um
-- JOIN com `acordao_chunks`: o índice HNSW é parcial (D-004), e o predicado de
-- um índice parcial só enxerga colunas da própria tabela. Sem `versao_pipeline`
-- nesta tabela não há como construir um índice que contenha um experimento e
-- só ele.
--
-- E, porque é dado denormalizado que pode divergir, ele não fica no fiado: a
-- chave estrangeira passa a ser **composta**, contra `(id, versao_pipeline)` de
-- `acordao_chunks`. A consistência vira invariante do banco em vez de checagem
-- de aplicação. Ver docs/plano-fase-2.md §18 (etapa 8).

-- O alvo da chave estrangeira composta. `id` sozinho já é único; o índice extra
-- existe para que o par também seja declarado único, que é o que o Postgres
-- exige de um alvo de FK.
ALTER TABLE acordao_chunks
  ADD CONSTRAINT acordao_chunks_id_versao_key UNIQUE (id, versao_pipeline);

-- O DEFAULT preenche as 1.195.698 linhas da etapa 6 sem reescrever a tabela
-- (Postgres 11+ guarda o default no catálogo) e sai em seguida: a partir daqui
-- quem escreve tem de dizer de que experimento o vetor é. Se o valor estivesse
-- errado, a FK composta abaixo reprovaria na validação — o backfill se confere.
ALTER TABLE chunk_embeddings_384
  ADD COLUMN versao_pipeline text    NOT NULL DEFAULT 'c2-a1800-s1',
  ADD COLUMN com_prefixo     boolean NOT NULL DEFAULT true;
ALTER TABLE chunk_embeddings_384
  ALTER COLUMN versao_pipeline DROP DEFAULT,
  ALTER COLUMN com_prefixo     DROP DEFAULT;

ALTER TABLE chunk_embeddings_768
  ADD COLUMN versao_pipeline text    NOT NULL DEFAULT 'c2-a1800-s1',
  ADD COLUMN com_prefixo     boolean NOT NULL DEFAULT true;
ALTER TABLE chunk_embeddings_768
  ALTER COLUMN versao_pipeline DROP DEFAULT,
  ALTER COLUMN com_prefixo     DROP DEFAULT;

-- `versao_pipeline` **não** entra na chave primária: `chunk_id` já a determina,
-- e a FK composta garante isso. `com_prefixo` entra, porque o mesmo chunk tem
-- dois vetores legítimos — é essa a medição de D-002.
ALTER TABLE chunk_embeddings_384
  DROP CONSTRAINT chunk_embeddings_384_pkey,
  ADD PRIMARY KEY (chunk_id, modelo, com_prefixo),
  DROP CONSTRAINT chunk_embeddings_384_chunk_id_fkey,
  ADD FOREIGN KEY (chunk_id, versao_pipeline)
      REFERENCES acordao_chunks (id, versao_pipeline) ON DELETE CASCADE;

ALTER TABLE chunk_embeddings_768
  DROP CONSTRAINT chunk_embeddings_768_pkey,
  ADD PRIMARY KEY (chunk_id, modelo, com_prefixo),
  DROP CONSTRAINT chunk_embeddings_768_chunk_id_fkey,
  ADD FOREIGN KEY (chunk_id, versao_pipeline)
      REFERENCES acordao_chunks (id, versao_pipeline) ON DELETE CASCADE;

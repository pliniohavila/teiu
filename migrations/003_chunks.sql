-- Fase 1: chunks com offsets, e o que a política de atualização precisa saber
-- sobre cada arquivo do manifesto.
--
-- `chunk_embeddings` continua de fora: a dimensão do vetor depende do modelo de
-- embedding, escolhido só na Fase 2 (D-003/D-004).

-- Controle de atualização. O ETag do TCU muda a cada republicação em bloco,
-- mesmo sem mudança de conteúdo — por isso `tamanho_bytes` é o gatilho e o ETag
-- só serve para o 304 dentro do mesmo dia. Ver docs/plano-fase-1.md §2.1.
ALTER TABLE ingestao_arquivos
  ADD COLUMN IF NOT EXISTS etag                text,
  ADD COLUMN IF NOT EXISTS last_modified       text,
  ADD COLUMN IF NOT EXISTS baixado_em          timestamptz,
  ADD COLUMN IF NOT EXISTS registros_novos     integer,
  ADD COLUMN IF NOT EXISTS registros_alterados integer,
  ADD COLUMN IF NOT EXISTS registros_removidos integer,
  ADD COLUMN IF NOT EXISTS registros_intactos  integer;

CREATE TABLE IF NOT EXISTS acordao_chunks (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acordao_id         uuid NOT NULL REFERENCES acordaos(id) ON DELETE CASCADE,
  secao_id           uuid NOT NULL REFERENCES acordao_secoes(id) ON DELETE CASCADE,
  secao              text NOT NULL,      -- desnormalizado: filtrar RELATORIO/VOTO sem JOIN
  versao_pipeline    text NOT NULL,      -- estratégia de chunking; versões coexistem
  sequencia          integer NOT NULL,
  texto              text NOT NULL,      -- fatia literal de acordao_secoes.texto
  char_inicio        integer NOT NULL,
  char_fim           integer NOT NULL,
  prefixo_contextual text NOT NULL,
  criado_em          timestamptz NOT NULL DEFAULT now(),

  -- Prefixo com peso B e corpo com peso A: o prefixo continua buscável sem
  -- dominar o ranqueamento dos ~15 chunks que compartilham o mesmo acórdão.
  tsv tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('pt_unaccent', prefixo_contextual), 'B') ||
        setweight(to_tsvector('pt_unaccent', texto), 'A')
      ) STORED,

  UNIQUE (secao_id, versao_pipeline, sequencia),
  CHECK (char_fim > char_inicio),
  CHECK (char_inicio >= 0)
);

CREATE INDEX IF NOT EXISTS chunks_tsv_idx     ON acordao_chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_acordao_idx ON acordao_chunks (acordao_id);
CREATE INDEX IF NOT EXISTS chunks_versao_idx  ON acordao_chunks (versao_pipeline, secao);

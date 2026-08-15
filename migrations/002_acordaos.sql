-- Modelo de dados da Fase 0/1: controle de ingestão, acórdãos e seções nativas.
-- Chunks e embeddings ficam para as Fases 1 e 2 — a dimensão do vetor depende
-- do modelo de embedding, que ainda não foi escolhido.

CREATE TABLE IF NOT EXISTS ingestao_arquivos (
  arquivo_url     text PRIMARY KEY,
  base            text NOT NULL,
  ano             integer,
  tamanho_texto   text,                 -- como declarado no manifesto, ex.: "401.92 MB"
  tamanho_bytes   bigint,               -- medido após o download
  hash_arquivo    char(64),
  status          text NOT NULL DEFAULT 'pendente'
                  CHECK (status IN ('pendente','baixado','processando','concluido','erro')),
  registros       integer,
  erro            text,
  visto_em        timestamptz NOT NULL DEFAULT now(),
  processado_em   timestamptz
);

CREATE TABLE IF NOT EXISTS acordaos (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tribunal              text NOT NULL DEFAULT 'TCU',
  chave_origem          text NOT NULL,       -- KEY: "ACORDAO-COMPLETO-2776797"
  tipo                  text,                -- ACÓRDÃO | ACÓRDÃO DE RELAÇÃO
  titulo                text,
  num_acordao           integer,
  ano_acordao           integer,
  num_ata               text,
  colegiado             text,
  data_sessao           date,
  relator               text,
  situacao              text,
  processo              text,
  tipo_processo         text,
  entidade              text,
  interessados          text,
  unidade_tecnica       text,
  representante_mp      text,
  advogado              text,
  assunto               text,
  sumario               text,
  acordaos_relacionados text,
  url_processo          text,               -- âncora permanente (JUR07)
  arquivo_origem        text NOT NULL REFERENCES ingestao_arquivos(arquivo_url),
  hash_conteudo         char(64) NOT NULL,  -- sha256 do registro bruto
  criado_em             timestamptz NOT NULL DEFAULT now(),
  atualizado_em         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tribunal, chave_origem)
);

-- Segmentação nativa do TCU. Nível "parent" da recuperação.
CREATE TABLE IF NOT EXISTS acordao_secoes (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acordao_id uuid NOT NULL REFERENCES acordaos(id) ON DELETE CASCADE,
  secao      text NOT NULL,
  ordem      smallint NOT NULL,
  texto      text NOT NULL,        -- já limpo de HTML
  n_chars    integer NOT NULL,
  UNIQUE (acordao_id, secao)
);

CREATE INDEX IF NOT EXISTS acordaos_data_sessao_idx     ON acordaos (data_sessao);
CREATE INDEX IF NOT EXISTS acordaos_colegiado_data_idx  ON acordaos (colegiado, data_sessao);
CREATE INDEX IF NOT EXISTS acordaos_num_ano_idx         ON acordaos (ano_acordao, num_acordao);
CREATE INDEX IF NOT EXISTS acordaos_processo_idx        ON acordaos (processo);
CREATE INDEX IF NOT EXISTS acordaos_relator_trgm_idx    ON acordaos USING gin (relator gin_trgm_ops);
CREATE INDEX IF NOT EXISTS secoes_acordao_idx           ON acordao_secoes (acordao_id);

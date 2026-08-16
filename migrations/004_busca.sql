-- Fase 2: o que a busca híbrida e a avaliação precisam ter no banco.
-- Ver docs/plano-fase-2.md §4. O índice HNSW não entra aqui: é criado por
-- comando, depois da carga dos vetores, com maintenance_work_mem elevado.

-- Embeddings. halfvec por P-1/§2.6; tabelas separadas dos chunks por D-004, e
-- uma por dimensão porque o tipo da coluna prende o tamanho do vetor. Nascem as
-- duas: com a GPU, comparar 384 contra 768 deixou de ser hipótese (P-1).
CREATE TABLE IF NOT EXISTS chunk_embeddings_384 (
  chunk_id  uuid NOT NULL REFERENCES acordao_chunks(id) ON DELETE CASCADE,
  modelo    text NOT NULL,
  embedding halfvec(384) NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, modelo)
);

CREATE TABLE IF NOT EXISTS chunk_embeddings_768 (
  chunk_id  uuid NOT NULL REFERENCES acordao_chunks(id) ON DELETE CASCADE,
  modelo    text NOT NULL,
  embedding halfvec(768) NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, modelo)
);

-- Frequência de documento por lexema (P-5). Preenchida por ts_stat ao fim do chunkar.
CREATE TABLE IF NOT EXISTS lexema_df (
  lexema        text PRIMARY KEY,
  ndoc          integer NOT NULL,
  total_chunks  integer NOT NULL,
  atualizado_em timestamptz NOT NULL DEFAULT now()
);

-- Conjunto de avaliação (P-9). As colunas do CSV do TCU que esta fase usa; das 21,
-- ficam de fora TIPORECURSO, FUNCAOAUTORTESE, INDEXADORESCONSOLIDADOS,
-- PARAGRAFOLC e PUBLICACAOAPRESENTACAO — nenhuma entra em métrica.
--
-- `paradigmatico` é text, e não o boolean que §4 do plano previa: o campo do TCU
-- não é uma marca, é uma categoria — vem vazio na maioria e traz CONSULTA,
-- INCIDENTE ou OUTROS quando preenchido. "É paradigmático" continua exprimível
-- (`paradigmatico IS NOT NULL`) sem jogar fora qual dos três. Ver D-036.
CREATE TABLE IF NOT EXISTS jurisprudencia_selecionada (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  chave_origem  text NOT NULL UNIQUE,     -- KEY: JURISPRUDENCIA-SELECIONADA-178049
  num_acordao   integer,
  ano_acordao   integer,
  colegiado     text,
  area          text, tema text, subtema text,
  enunciado     text NOT NULL,            -- a consulta; já sem HTML
  excerto       text NOT NULL,            -- o trecho de origem; já sem HTML
  num_sumula    text,
  data_sessao   date,
  autor_tese    text,
  tipo_processo text,
  indexacao     text,
  referencia_legal text,
  paradigmatico text,
  acordao_id    uuid REFERENCES acordaos(id) ON DELETE SET NULL,  -- casado na carga
  arquivo_origem text NOT NULL REFERENCES ingestao_arquivos(arquivo_url),  -- como em acordaos
  hash_conteudo char(64) NOT NULL,
  criado_em     timestamptz NOT NULL DEFAULT now()
);

-- Gold de trecho (P-8): onde as sondas do excerto casaram na seção.
CREATE TABLE IF NOT EXISTS avaliacao_gold (
  tese_id     uuid NOT NULL REFERENCES jurisprudencia_selecionada(id) ON DELETE CASCADE,
  secao_id    uuid NOT NULL REFERENCES acordao_secoes(id) ON DELETE CASCADE,
  char_inicio integer NOT NULL,
  char_fim    integer NOT NULL,
  sondas      smallint NOT NULL,          -- quantas das 4 casaram nesta faixa
  PRIMARY KEY (tese_id, secao_id, char_inicio)
);

CREATE INDEX IF NOT EXISTS js_acordao_idx ON jurisprudencia_selecionada (acordao_id);
CREATE INDEX IF NOT EXISTS js_ano_idx     ON jurisprudencia_selecionada (ano_acordao);
CREATE INDEX IF NOT EXISTS js_arquivo_idx ON jurisprudencia_selecionada (arquivo_origem);

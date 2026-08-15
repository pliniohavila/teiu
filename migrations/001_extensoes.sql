-- Extensões e configuração de busca textual.
-- pgvector entra aqui já, embora só seja usado na Fase 2, para que a imagem
-- e as permissões sejam validadas desde o início.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Busca textual em português ignorando acentos. Necessária porque a grafia
-- de termos jurídicos varia entre acórdãos (ex.: "orgão" por "órgão").
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = 'pt_unaccent') THEN
    CREATE TEXT SEARCH CONFIGURATION pt_unaccent ( COPY = portuguese );
    ALTER TEXT SEARCH CONFIGURATION pt_unaccent
      ALTER MAPPING FOR hword, hword_part, word
      WITH unaccent, portuguese_stem;
  END IF;
END
$$;

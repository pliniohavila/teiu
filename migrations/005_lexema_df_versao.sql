-- Fase 2, etapa 3: `lexema_df` passa a ser por versão de chunking.
--
-- §4 do plano desenhou a tabela com `lexema` como chave primária, supondo uma
-- versão de chunking por vez. Mas a etapa 8 da fase existe justamente para
-- comparar dois alvos de chunk (D-019), e as duas versões convivem em
-- `acordao_chunks` — a df de uma serviria de seleção de termos para a outra, sem
-- sintoma nenhum. É o modo de falha que §13 nomeia como o desta fase: "df velha
-- degrada a busca em silêncio".
--
-- As linhas existentes não sabem de que versão vieram; a tabela é recalculada
-- por `./teiu lexemas --recalcular` em ~1 minuto.

TRUNCATE lexema_df;

ALTER TABLE lexema_df
  DROP CONSTRAINT IF EXISTS lexema_df_pkey,
  ADD COLUMN IF NOT EXISTS versao_pipeline text NOT NULL,
  ADD PRIMARY KEY (versao_pipeline, lexema);

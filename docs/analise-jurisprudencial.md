# Análise Jurisprudencial

## O que é

Plataforma de análise centralizada de jurisprudência (TCU, TCE/MG, TJMG, STJ, STF) com rastreabilidade
total — toda citação é verificável (acórdão completo, relator, data, link, trecho literal). Pensada como
**projeto/serviço próprio, desenhado para ser consumido via Aplicação Web/API**.

## 1. Indexação e busca

- **JUR01:** Indexação de acórdãos por tribunal e órgão colegiado.
- **JUR02:** Busca full-text + busca por metadados (processo, relator, data, turma).
- **JUR03:** Filtro temporal parametrizável (não fixo em N anos — qualquer intervalo).
- **JUR04:** Filtro por tribunal, turma, câmara, especialidade.

## 2. Organização de entendimento jurisprudencial

- **JUR05:** Linhas de entendimento por assunto (ex.: "reajuste de contratos administrativos").
- **JUR06:** Agrupamento por tribunal + colegiado (turma específica em cada tribunal).
- **JUR07:** Âncora de citações — cada assertiva vinculada a um acórdão específico (número do processo,
  relator, data da sessão, link ao PDF/texto completo, trecho literal/quote).
- **JUR08:** Rastreabilidade — qual acórdão originou qual tese.

## 3. Análise comparativa

- **JUR09:** Detecção de divergência **dentro do mesmo tribunal** (câmaras/turmas divergentes) — não
  entre tribunais distintos (escopo removido em discussão). Ex.: Turma A do STJ entende X, Turma B do
  STJ entende Y.
- **JUR10:** Mapeamento de quais turmas divergem em quais temas.

## 4. Precedentes e supersedência

- **JUR11:** Identificação de precedentes supersedidos — acórdão posterior reverte entendimento
  anterior? Validação em corpus.
- **JUR12:** Timeline visual da evolução de jurisprudência por período.
- **JUR13:** Alerta de precedente cancelado ao consultar uma opinião antiga.

## 5. Validação de teses jurídicas (MVP)

- **JUR15:** Input: descrição de tese (texto livre). Output: `consolidado`, `divergente`, `inovador` — com ligação aos acórdãos que sustentam a classificação.

## 6. Corpus e legislação

- **JUR17:** Base de legislação atualizada.
- **JUR18:** Cross-reference — Lei X foi citada em quantos acórdãos? Em qual contexto?
- **JUR19:** Histórico de alterações em legislação (vigência, revogações).

## 7. Exportação e citação

- **JUR20:** Exportação de pesquisa com todas as citações verificáveis (DOCX, PDF, JSON) — cada citação
  com link permanente ao acórdão.
- **JUR21:** Geração automática de referências bibliográficas (ABNT).

## 8. Arquitetura técnica — RAG híbrido + long-context

### Modelo de recuperação
- **Primário:** PostgreSQL + `pgvector` (embeddings semânticos).
- **Secundário:** índice BM25 (busca lexical).
- **Hybrid score:** combinação ponderada de relevância semântica + lexical.
- **Contextual Retrieval (Anthropic):** prepend de contexto gerado por LLM a cada chunk antes de
  indexar — melhora o contexto local de cada segmento a custo baixo. Ver
  [pipeline-rag-economia-tokens.md](pipeline-rag-economia-tokens.md) para o detalhe de chunking/custo.

### Por que RAG, não só long-context
- Corpus grande e crescente (10k+ acórdãos só de TCU; TCE/MG indefinido).
- Rastreabilidade obrigatória — cada tese precisa linkar ao acórdão original.
- Vocabulário jurídico disperso — termos legais não consolidados num único documento.
- SLA esperado ~20s de latência — long-context único não atende nesse orçamento.
- Exceção reconhecida na discussão original: um artigo (Fabio Akita, "long-context torna RAG obsoleto")
  identifica que casos como este ainda favorecem a abordagem híbrida.

### Chunking e indexação
- Chunk: segmento de acórdão (~500–1000 tokens).
- Metadados por chunk: `{tribunal, turma, numero_processo, relator, data_decisao,
  linha_jurisprudencia_id}`.
- Embedding via Claude Embeddings ou provedor externo.
- Re-ranking dos top-K resultados antes de passar ao LLM.

## 9. Fontes de dados e viabilidade

| Fonte | Viabilidade | Notas |
|---|---|---|
| **TCU** | ✅ Alta | API REST aberta + downloads em bulk (CSV anual). Atualização diária. Sem bloqueio de `robots.txt`. Pronto para integração imediata — primeira iteração não bloqueada. "Acórdão completo" (full text) presumido; requer validação empírica. |
| **TCE/MG** | ⚠️ Baixa (automática) | Jurisprudência não exposta em dados abertos (interfaces TCJuris/MapJuris, web-only). URLs bloqueadas por `robots.txt` — scraping violaria política declarada. Recomendação: solicitar acesso institucional formal (há precedente em TCU/TCE-PR/TCE-GO). Pendência: pesquisa de viabilidade institucional ainda não feita. |
| **TJMG, STJ, STF** | Não detalhado | Assumido viabilidade similar a TCU (APIs abertas esperadas) — confirmar antes de desenhar. |

Opções de sequenciamento discutidas: (A) incluir TCE/MG já no MVP, aceitando risco de timeline externo;
(B) MVP com TCU + legislação, integrar TCE/MG quando os dados institucionais estiverem disponíveis
(schema já unificado desde o início). Proposta original: opção B (TCU primeiro).

## 10. Rascunho de schema conceitual

```sql
acordaos
- id (UUID PK)
- tribunal (Enum: TCU, TCE_MG, TJMG, STJ, STF)
- numero_processo (VARCHAR, unique por tribunal)
- relator (VARCHAR)
- data_decisao (DATE)
- colegiado (VARCHAR) — turma/câmara específica
- texto_completo (TEXT)
- pdf_url (VARCHAR) — link permanente ao PDF oficial
- linhas_jurisprudencia_ids (UUID[]) — FK para linhas de entendimento

linhas_jurisprudencia
- id (UUID PK)
- titulo (VARCHAR) — "Reajuste de contrato administrativo"
- tribunal (Enum)
- colegiado (VARCHAR) — restrição por turma
- area_assunto (VARCHAR) — especialidade (licitações, contratos, admin)
- status_consenso (Enum: consolidado, divergente, inovador)
- descricao (TEXT)
- criado_em, atualizado_em

acordao_chunks (para RAG)
- id (UUID PK)
- acordao_id (FK acordaos)
- sequencia (INTEGER) — ordem no documento
- segmento_texto (TEXT) — ~500–1000 tokens
- embedding (pgvector)
- conceitos_juridicos (TEXT[])
- confianca_extracao (FLOAT)
- criado_em

citacoes_jurisprudencia
- id (UUID PK)
- acordao_id (FK acordaos)
- linha_jurisprudencia_id (FK linhas_jurisprudencia)
- citacao_literal (TEXT) — trecho do acórdão
- contexto (TEXT) — parágrafo contendo a citação
- criado_em

legislacao
- id (UUID PK)
- nome (VARCHAR) — "Lei 8.666"
- slug (VARCHAR) — "lei-8666"
- texto_completo (TEXT)
- data_vigencia (DATE)
- data_revogacao (DATE, nullable)
- url_origem (VARCHAR) — link ao texto oficial
- criado_em, atualizado_em

legislacao_versoes (histórico)
- id (UUID PK)
- legislacao_id (FK)
- numero_versao (INTEGER)
- texto (TEXT)
- data_vigencia (DATE)
- resumo_mudancas (TEXT)
- criado_em

legislacao_citacoes_em_acordaos
- id (UUID PK)
- acordao_id (FK acordaos)
- legislacao_id (FK legislacao)
- numero_citacoes (INTEGER)
- contexto (TEXT)
- criado_em

divergencias_tribunal
- id (UUID PK)
- tribunal (Enum)
- linha_jurisprudencia_id (FK linhas_jurisprudencia)
- colegiado_a (VARCHAR) — "Turma 1"
- colegiado_b (VARCHAR) — "Turma 2"
- acordao_a_id (FK acordaos)
- acordao_b_id (FK acordaos)
- descricao_divergencia (TEXT)
- detectado_em (TIMESTAMP)
```
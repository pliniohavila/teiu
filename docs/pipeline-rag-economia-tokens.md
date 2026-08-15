# Pipeline RAG / Economia de Tokens


> **Onde isso se aplica de fato:** é a arquitetura de recuperação que
> [analise-jurisprudencial.md](analise-jurisprudencial.md) vai precisar (corpus grande, chunking,
> citação rastreável).
>
> **Notas de origem:** discussão que motivou este levantamento, em
> https://www.kimi.com/chat/19feda52-b6f2-8e9a-8000-0959ca2de830 e
> https://www.kimi.com/chat/19ff1e24-2502-8085-8000-0959f386b8e4.

## Ideia central

Documentos jurídicos brasileiros (processos, editais, petições.) contêm 30–60% de conteúdo irrelevante.
Enviar o documento bruto para a LLM desperdiça a maior parte do orçamento de tokens em página
irrelevante. A arquitetura proposta economiza 70–85% dos tokens via 4 camadas — nunca enviar o documento
bruto direto para a LLM:

```
┌─────────────┐    ┌──────────────┐    ┌─────────────┐    ┌─────────────┐
│  INGESTÃO   │───▶│ PROCESSAMENTO│───▶│  INDEXAÇÃO  │───▶│  CONSULTA   │
│  (Upload)   │    │ (OCR+Limpeza)│    │  (Chunks+   │    │  (RAG+LLM)  │
│  S3/MinIO   │    │ Filtro+Lixo  │    │  Embeddings)│    │  Citações   │
└─────────────┘    └──────────────┘    └─────────────┘    └─────────────┘
       │                   │                   │                  │
       ▼                   ▼                   ▼                  ▼
   trace_id           ocr_score          metadata JSON      grounding_score
   checksum           boilerplate        dense_vector       custo_usd
   dedup_hash         classificação      full-text index    cache_hit
```

**Regra de ouro:** cada chunk que chega à LLM deve carregar metadados que respondam "qual documento,
qual página, qual parágrafo?" — sem isso não há citação verificável.

## 1. Ingestão e armazenamento

- Object storage (MinIO/S3) para documentos brutos.
- Checksum SHA-256 por arquivo, para deduplicação.
- Trace ID único por documento, que percorre toda a pipeline.

Metadados sugeridos no upload: `documento_id`, `tipo_documento`, `nome_arquivo`, `processo_id`,
`fase_processo`, `enviado_por`, `checksum_sha256`, `url_origem`.

## 2. Processamento e limpeza — onde se evita o "lixo"

Camada mais importante para economia de tokens.

### 2.1 OCR e extração por tipo de arquivo

| Tipo | Ferramenta sugerida |
|---|---|
| PDF escaneado | Tesseract (self-hosted) ou AWS Textract/Azure Document Intelligence |
| PDF nativo | pdfplumber / PyMuPDF (texto direto, sem OCR) |
| Imagem (JPG/PNG) | Tesseract ou Textract |
| XLSX | pandas / openpyxl → JSON estruturado (não como texto corrido) |
| DOCX | python-docx (já é dependência do projeto) |
| TXT/MD | leitura direta |

Métrica de qualidade: `ocr_confidence_score` — alertar se < 0.85.

### 2.2 Filtros de "lixo" (nesta ordem)

| Filtro | Remove | Como | Economia estimada |
|---|---|---|---|
| Boilerplate | Cabeçalhos/rodapés de tribunal, numeração de página, carimbos | Regex + templates por tribunal | 10–20% |
| Deduplicação | Documentos repetidos em fases diferentes | Fuzzy hashing (ssdeep) + checksum | 15–30% |
| Classificação de relevância | Classifica em `essencial`/`referência`/`descartável` | Classificador simples (regras ou modelo pequeno) | 20–40% |
| Extração estruturada | Tabelas de valores/cronogramas viram JSON, não texto | Extração dedicada | 50–70% |

Exemplo de classificação: edital → `essencial`; publicação no DOU → `referência`; certidão de
nascimento do licitante → `descartável` (indexa, não vai pro contexto da LLM); capa do processo →
`descartável`.

### 2.3 Normalização

Unificar quebras de linha, remover espaços múltiplos, padronizar datas/valores monetários (ver
invariantes 4 e 5 do `CLAUDE.md` — número puro, ISO), manter estrutura de parágrafos (necessária para
rastreabilidade).

## 3. Chunking com rastreabilidade total

### 3.1 Estratégia hierárquica (parent-child)

Para documentos de 200+ páginas, dois níveis:

```
Nível 1 (parent): resumo de cada seção/capítulo
  └── metadados: documento_id, pagina_inicial, pagina_final, tipo_secao

Nível 2 (child): chunks detalhados de 512–1024 tokens
  └── metadados: documento_id, pagina, paragrafo, parent_id, checksum
```

Fluxo de consulta: busca vetorial encontra parents relevantes → só busca os children se a LLM precisar
de mais detalhe → economia de 60–80% de tokens.

### 3.2 Metadados obrigatórios por chunk

```json
{
  "chunk_id": "chunk_7429",
  "parent_id": "parent_1205",
  "texto": "...",
  "fonte": {
    "documento_id": "proc_2024_00123",
    "pagina": 47,
    "paragrafo": 3,
    "checksum_sha256": "a3f5...",
    "url_origem": "s3://bucket/..."
  },
  "classificacao": "essencial",
  "processamento": {
    "data_extracao": "2026-08-11T14:32:00Z",
    "modelo_embedding": "text-embedding-3-large",
    "versao_pipeline": "2.1.0"
  }
}
```

### 3.3 Tamanho de chunk

512–1024 tokens para texto corrido; 256 para documentos muito densos (contratos, editais); sobreposição
de 10–20% entre chunks para não quebrar contexto.

## 4. Indexação e busca

**Elasticsearch 8+/OpenSearch 2.x** com `dense_vector` + `knn` — busca **híbrida** (vetorial semântica +
BM25 textual), essencial pra jurídico; filtros por metadados (`processo_id`, `classificacao`);
alternativas: Qdrant, Weaviate, Pinecone.

Busca híbrida sugerida:
1. Filtro prévio obrigatório por `processo_id` — nunca misturar processos.
2. Busca vetorial (kNN) para relevância semântica.
3. Re-ranking BM25 por palavras-chave jurídicas.
4. Threshold de relevância — só incluir chunks com score > 0.75 (ajustável).

## 5. Consulta e geração

Nunca enviar o documento inteiro:

```
Pergunta → busca híbrida (top 5–10 chunks) → montagem de contexto (≤ 4000–6000 tokens)
        → prompt com instrução de citação → LLM responde com citações estruturadas
```

Prompt obrigatório de citação (adaptar ao domínio):

```
Responda baseado APENAS nos documentos fornecidos.
Para cada afirmação, cite a fonte: [documento: "nome", página: X, parágrafo: Y]
Se não houver informação suficiente, diga que não encontrou.
Não invente informações nem cite documentos fora do contexto.
```

Resposta estruturada (grounding) — parsear pra validar se as citações existem de fato nos chunks
enviados; se não, marcar `alucinacao_detectada`:

```json
{
  "resposta": "...",
  "fontes": [{"citacao": "...", "documento": "...", "pagina": 12, "confianca": 0.98}],
  "aviso": "Verifique sempre o documento original para decisões críticas"
}
```

## 6. Controle de custos

- **Token budget manager** por usuário: verifica cache primeiro, depois orçamento diário/mensal antes
  de qualquer chamada.
- **Rate limiting** (ex.: 100 req/hora por usuário via Redis).
- **Alertas** em 70%/85%/100% do orçamento.
- **Circuit breaker** quando custo por consulta excede limiar configurável.
- **Cache multi-nível:** embeddings (permanente), consultas/semantic cache (24h), contexto de busca
  (1h), resumos de documento (7 dias).

## 7. Observabilidade — 4 dimensões

| Dimensão | Métrica | Alerta |
|---|---|---|
| Pipeline (por documento) | `document_processing_time`, `ocr_confidence_score`, `extraction_error_rate` | > 30s / < 0.85 / > 2% |
| Consulta (LLM ops) | `tokens_input/output`, `custo_usd`, `latency_ttft`, `cache_hit_rate` | conforme orçamento |
| Qualidade (grounding) | `grounding_score` = citações válidas / total de citações | < 0.8 → revisão humana |
| Ferramentas | OpenTelemetry+Jaeger (traces), Langfuse (LLM ops), Prometheus+Grafana (métricas/alertas) | — |

```python
def grounding_score(resposta, chunks_enviados):
    score = sum(1 for c in resposta.citacoes if c.texto in chunks_enviados)
    return score / len(resposta.citacoes)  # 1.0 = 100% fundamentado
```

## 8. Stack tecnológico sugerido (não é o stack deste projeto)

| Camada | Tecnologia |
|---|---|
| Armazenamento | MinIO / S3 |
| OCR | Tesseract self-hosted ou AWS Textract |
| Pipeline/orquestração | Apache Airflow / Prefect / Celery |
| Vetor + busca | Elasticsearch 8+ ou Qdrant |
| Cache | Redis |
| Rastreabilidade | PostgreSQL + JSONB |
| Observabilidade | Langfuse + Prometheus/Grafana |

Este projeto hoje usa SQLite + FastAPI (ver `CLAUDE.md` § Stack) — adotar qualquer peça desta tabela é
decisão a tomar só quando (e se) um módulo concreto (Análise Jurisprudencial, provavelmente) justificar
o custo operacional de rodar Elasticsearch/Redis/object storage — não é um upgrade "óbvio" do stack
atual.

## 9. Roteiro de implementação sugerido no levantamento original (ordem, não fase)

1. **Fundação:** upload com metadados/checksum, OCR com `ocr_confidence_score`, filtro de boilerplate.
2. **Indexação:** chunking hierárquico, metadados de rastreabilidade, índice Elasticsearch, classificação
   de relevância.
3. **RAG e consulta:** busca híbrida filtrada por processo, montagem de contexto, prompt com citação
   obrigatória, `grounding_score`.
4. **Controle de custos:** token budget manager, cache de embeddings, cache de consultas, rate limiting.
5. **Observabilidade:** Langfuse, dashboard de custo, alertas de `grounding_score`/custo, feedback
   humano.
6. **Otimização:** deduplicação por fuzzy hashing, extração estruturada de tabelas, fallback para modelo
   local em consultas simples, A/B testing de prompts.

## Resumo das decisões-chave do levantamento original

| Decisão | Recomendação | Justificativa |
|---|---|---|
| Chunking | Hierárquico (parent-child) | Economia de 60–80% de tokens em documentos longos |
| Busca | Híbrida (vetor + BM25) | Jurídico exige precisão de palavra-chave + semântica |
| Filtro de lixo | Classificação + boilerplate + dedup | 30–60% do conteúdo é irrelevante |
| Rastreabilidade | Metadados por chunk + citação estruturada | Resposta → documento → página → parágrafo |
| Controle de custo | Token budget + cache multi-nível + estimativa prévia | Evita surpresa financeira |
| Observabilidade | Langfuse + `grounding_score` | Detecta alucinação e custo anômalo |

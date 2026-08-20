# Plano de Desenvolvimento — V1

Escopo da V1 conforme [Notas.md](Notas.md): **TCU apenas**, com JUR01–08, JUR15, JUR20–21, entregues por
API **e** interface web.

## Premissas assumidas

Decisões tomadas para destravar o plano. Todas são reversíveis; onde a reversão custa caro, está dito.

| # | Premissa | Reversibilidade |
|---|---|---|
| 1 | ✅ **Recorte temporal: 2022 em diante** (~1,84 GB brutos, ~1,43 GB de texto limpo) — *confirmado* | Barata — é parâmetro de configuração. Ampliar é rodar a ingestão em mais arquivos do manifesto. |
| 2 | **Prefixo contextual determinístico**, montado por template a partir dos metadados. Sem LLM na ingestão. | Barata — o campo é recalculável. Contextual Retrieval com LLM fica como upgrade (§ Upgrades adiados). |
| 3 | **Embedding com modelo aberto rodando local** — ~~em CPU~~ **na GPU da máquina** ([plano-fase-2.md §2.8](plano-fase-2.md)) | **Deixou de ser cara.** Re-embeddar o corpus inteiro custa 1h19 na RTX 3050, contra as 36,5 h projetadas em CPU. Somado ao desenho do schema (§ Modelo de dados), trocar de modelo virou operação de rotina. |
| 4 | **PostgreSQL único** com `pgvector` + `tsvector`. Sem Elasticsearch, Redis, MinIO ou orquestrador. | Barata na direção de acrescentar; o schema não impede migrar a busca para outro motor depois. |
| 5 | **Python + FastAPI**, com a interface web servida pelo mesmo processo via templates + HTMX | Barata — a API é a mesma nos dois casos. |
| 6 | LLM externo entra em **dois pontos apenas**: derivação de linhas de entendimento (JUR05/08) e validação de tese (JUR15) | — |

O recorte temporal (premissa 1) está confirmado: **2022 em diante**, cinco arquivos anuais do manifesto
(2022 a 2026). A Fase 0 ainda mede o volume real para dimensionar máquina, mas não há mais decisão pendente
que bloqueie o início.

---

## O que roda onde

| Etapa | Onde | Custo externo |
|---|---|---|
| Download do manifesto e dos CSVs | Local | — |
| Parsing, limpeza de HTML, normalização | Local | — |
| Chunking + prefixo determinístico | Local | — |
| Geração de embeddings (ingestão e consulta) | **Local — na GPU** | — |
| Armazenamento, índices, busca híbrida, filtros | **Postgres** | — |
| `grounding_score` | Local (comparação de strings) | — |
| Exportação DOCX/PDF/JSON, ABNT | Local | — |
| Derivação de linhas de entendimento (JUR05/08) | **API externa** | ingestão, uma vez |
| Validação de tese (JUR15) | **API externa** | por consulta |

Consequência: **toda a busca é local e o custo externo da ingestão é zero.** A conta de API fica restrita
a operações de julgamento, onde economizar sairia caro em qualidade.

---

## Modelo de dados

Revisado contra as colunas reais do CSV do TCU (ver [referencias-externas.md](referencias-externas.md) §1.2),
que diferem do rascunho em [analise-jurisprudencial.md](analise-jurisprudencial.md) §10.

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Configuração de busca textual sem acentos, para português
CREATE TEXT SEARCH CONFIGURATION pt_unaccent ( COPY = portuguese );
ALTER TEXT SEARCH CONFIGURATION pt_unaccent
  ALTER MAPPING FOR hword, hword_part, word WITH unaccent, portuguese_stem;

CREATE TABLE acordaos (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tribunal        text NOT NULL DEFAULT 'TCU',
  chave_origem    text NOT NULL,          -- KEY do TCU: "ACORDAO-COMPLETO-2776797"
  tipo            text,                   -- ACÓRDÃO | ACÓRDÃO DE RELAÇÃO
  titulo          text,
  num_acordao     integer,
  ano_acordao     integer,
  num_ata         text,
  colegiado       text,                   -- Plenário | Primeira Câmara | Segunda Câmara
  data_sessao     date,
  relator         text,
  situacao        text,                   -- filtrar sigilosos na ingestão
  processo        text,                   -- "012.031/2026-7"
  tipo_processo   text,
  entidade        text,
  interessados    text,
  unidade_tecnica text,
  assunto         text,
  sumario         text,
  acordaos_relacionados text,
  url_processo    text,                   -- derivada de `processo` — âncora de JUR07
  arquivo_origem  text NOT NULL,          -- URL do CSV de onde veio
  hash_conteudo   char(64) NOT NULL,      -- sha256 do registro bruto: detecta alteração
  criado_em       timestamptz NOT NULL DEFAULT now(),
  atualizado_em   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tribunal, chave_origem)
);

-- Segmentação nativa do TCU. É o nível "parent" da recuperação.
CREATE TABLE acordao_secoes (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acordao_id uuid NOT NULL REFERENCES acordaos(id) ON DELETE CASCADE,
  secao      text NOT NULL,   -- SUMARIO|ACORDAO|DECISAO|RELATORIO|VOTO|DECLARACAOVOTO|...
  ordem      smallint NOT NULL,
  texto      text NOT NULL,   -- já sem HTML
  UNIQUE (acordao_id, secao)
);

CREATE TABLE acordao_chunks (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acordao_id         uuid NOT NULL REFERENCES acordaos(id) ON DELETE CASCADE,
  secao_id           uuid NOT NULL REFERENCES acordao_secoes(id) ON DELETE CASCADE,
  sequencia          integer NOT NULL,
  texto              text NOT NULL,      -- o trecho literal, verbatim
  char_inicio        integer NOT NULL,   -- offset na seção: localiza a citação (JUR07)
  char_fim           integer NOT NULL,
  prefixo_contextual text NOT NULL,      -- determinístico, a partir dos metadados
  versao_pipeline    text NOT NULL,
  tsv                tsvector GENERATED ALWAYS AS (
                       to_tsvector('pt_unaccent', prefixo_contextual || ' ' || texto)
                     ) STORED,
  UNIQUE (acordao_id, secao_id, sequencia)
);

-- Embeddings em tabela separada: permite conviver com mais de um modelo
-- e trocar de modelo sem tocar em chunks nem reprocessar texto.
CREATE TABLE chunk_embeddings (
  chunk_id  uuid NOT NULL REFERENCES acordao_chunks(id) ON DELETE CASCADE,
  modelo    text NOT NULL,
  embedding vector(768) NOT NULL,
  PRIMARY KEY (chunk_id, modelo)
);

CREATE INDEX ON acordao_chunks USING gin (tsv);
CREATE INDEX ON chunk_embeddings USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON acordaos (data_sessao);
CREATE INDEX ON acordaos (colegiado, data_sessao);
CREATE INDEX ON acordaos (ano_acordao, num_acordao);
CREATE INDEX ON acordaos USING gin (relator gin_trgm_ops);

-- Log de ingestão: idempotência e retomada
CREATE TABLE ingestao_arquivos (
  arquivo_url    text PRIMARY KEY,
  base           text NOT NULL,
  ano            integer,
  tamanho_bytes  bigint,
  hash_arquivo   char(64),
  processado_em  timestamptz,
  registros      integer,
  status         text NOT NULL   -- pendente|processando|concluido|erro
);
```

Duas escolhas que merecem justificativa:

**`chunk_embeddings` separada da tabela de chunks.** Foi a resposta ao único ponto de reversão cara do
plano (premissa 3). Trocar de modelo de embedding vira inserir linhas com outro valor de `modelo` e criar
um índice parcial, sem migrar dados nem reprocessar texto — e permite rodar dois modelos em paralelo para
comparar. A dimensão do vetor fica presa ao tipo da coluna; modelo de dimensão diferente exige uma segunda
tabela, que é justamente por isso que ela é pequena e isolada.

> O `vector(768)` deste esboço não sobreviveu à medição: a Fase 2 o troca por `halfvec`, que ocupa metade
> do espaço sem perda medida — e nasce em **duas** tabelas, uma por dimensão, porque comparar 384 contra
> 768 deixou de ser hipótese depois que a GPU derrubou o custo do embedding. Ver
> [plano-fase-2.md §2.6, §2.8 e §4](plano-fase-2.md). O resto do bloco acima também descreve o esboço, e
> não o schema aplicado — o corrente está em `migrations/`.

**`char_inicio` / `char_fim` no chunk.** É o que torna JUR07 verificável de verdade: a citação não é só
"veio deste acórdão", é "está exatamente nestes offsets desta seção", e a interface consegue destacar o
trecho no inteiro teor.

### Prefixo contextual determinístico

Montado por template na ingestão, indexado junto com o texto do chunk tanto no `tsvector` quanto no
embedding:

```
Acórdão {num}/{ano}, {colegiado}, Rel. {relator}, sessão de {data_sessao}.
Processo {processo} — {tipo_processo}. {assunto}
Trecho da seção {secao}.
```

É o que substitui, a custo zero, a maior parte do que o LLM geraria: garante que um chunk isolado não
perca a referência de origem, e leva tribunal, colegiado, relator e data para dentro do espaço vetorial —
o que ajuda diretamente nos filtros semânticos de JUR04.

---

## Como saber se a busca funciona, sem rotular nada à mão

A base **Jurisprudência Selecionada** do TCU dá um conjunto de avaliação de recuperação de graça. Cada
registro tem `ENUNCIADO` (a tese, que funciona como consulta), `EXCERTO` (o trecho de origem) e
`NUMACORDAO`/`ANOACORDAO` (o documento correto). Isto é, ~111 MB de pares consulta→documento produzidos
editorialmente pelo próprio tribunal.

Com isso dá para medir recall@k e MRR de forma automática e repetível a cada mudança de chunking, de
prefixo ou de modelo de embedding — e é o que permite decidir com evidência, e não por intuição, se o
upgrade para Contextual Retrieval com LLM vale o custo.

Essa base também serve de semente e de gabarito para JUR05/JUR08 na Fase 4.

---

## Fases

Cada fase termina em algo verificável. A ordem é de dependência, não de importância.

As caixas registram o andamento. A regra é uma só: **marcar é afirmar que existe verificação**, não que o
código foi escrito — `- [x]` só depois que o comando roda, o teste passa ou a medição existe. Item em
andamento fica `- [ ]` com o estado real entre parênteses, para que o documento nunca prometa mais do que
foi conferido. Item tirado de escopo por decisão registrada fica `- [~]`, com link para a decisão — não é
o mesmo que inacabado, e não deve envelhecer como se fosse. A **Entrega** é a caixa que fecha a fase: só se
marca quando todas as anteriores estiverem marcadas ou suspensas, e quando o texto da própria entrega for
verificável por si.

### Fase 0 — Fundação e medição

Substituir minhas estimativas por números reais antes de dimensionar qualquer coisa.

- [x] Esqueleto do repositório, Postgres com as extensões, migrações.
- [x] Leitor do manifesto (`|` como delimitador, linha 1 é data, linha 2 é cabeçalho) alimentando
  `ingestao_arquivos`.
- [x] Download e parsing de **um** ano, com limpeza de HTML.
- [x] Medir: contagem real de acórdãos, distribuição de tamanhos, caracteres por token, taxa de overhead de
  markup, tempo de embedding em CPU.
- [x] **Entrega:** números reais que confirmam ou corrigem o recorte de 2022+, e a decisão de máquina.

### Fase 1 — Ingestão completa e modelo de dados *(JUR01, base de JUR07)*

Detalhada em [plano-fase-1.md](plano-fase-1.md), com as medições que corrigiram duas premissas desta seção.

- [x] Ingestão idempotente do recorte, retomável por arquivo, com `hash_conteudo` detectando alteração.
- [x] Filtro de `SITUACAO` sigilosa.
- [x] Segmentação nativa em `acordao_secoes`; chunking respeitando fronteiras de seção, com offsets.
- [x] Prefixo determinístico.
- [x] Derivação de `url_processo`.
- [~] Cron diário relendo o manifesto e reprocessando só o que mudou. *(`./teiu atualizar` implementado e
  verificado — a varredura completa encontrou os cinco arquivos idênticos, e a execução seguinte foi no-op
  em 4s sem baixar nada; D-023 e D-024 registradas. O **agendamento está suspenso por decisão**
  ([D-026](DECISOES.md#d-026)): o corpus fica congelado em 14/08/2026 e o comando roda sob demanda.)*
- [x] **Entrega:** corpus 2022+ carregado, reprodutível do zero por um comando. *(102.303 acórdãos e
  1.224.449 chunks; `./teiu construir` repetido é no-op em 6s e `./teiu verificar` passa nas dez
  invariantes.)*

### Fase 2 — Busca híbrida e API *(JUR02, JUR03, JUR04)*

Detalhada em [plano-fase-2.md](plano-fase-2.md), com as medições que corrigiram quatro premissas desta
seção — entre elas a de que a perna lexical seria só `ts_rank_cd`, e a de que embeddar o corpus inteiro
caberia no orçamento desta máquina.

- [x] Serviço local de embedding, isolado atrás de uma interface (para permitir troca). *(Etapa 5,
  [D-032](DECISOES.md): `src/teiu/embedding.py`, dois métodos — consulta e documento —, GPU em `fp16` com
  CPU de reserva, e `./teiu embedding aferir` medindo tudo nesta máquina.)*
- [x] Embedding do corpus e das consultas. *(Etapa 6, [D-033](DECISOES.md): **1.195.698 chunks embeddados
  em 1 h 21 min**, dos quais 1 h 17 min de placa — a projeção da etapa 5 bateu no minuto. `halfvec` de 384
  dimensões, 1,01 GB de tabela e 1,30 GB de índice HNSW construído em 2 min 55 s. A dimensão 768 continua
  em aberto e sai da avaliação, na etapa 8.)*
- [x] Busca híbrida: perna lexical com seleção de termos por raridade + distância de cosseno no
  `pgvector`, fundidas por RRF. *(Etapa 7, [D-034](DECISOES.md): **52,5% de recall@20 e MRR de 0,296**,
  contra 39,7% e 0,137 da perna lexical sozinha ([D-031](DECISOES.md)) e 46,9% e 0,257 da vetorial
  ([D-033](DECISOES.md)). A fusão bate **até a busca vetorial exata**, que é o teto do modelo sem o custo do
  índice. Os pesos de P-6 — RRF `k` 60, 1,0/1,0 — sobreviveram a uma varredura de 350 pontos: o argmax ganha
  0,006 de MRR e perde recall.)*
- [x] Filtros por processo, relator, data, colegiado, tipo de processo — SQL puro, combináveis com a busca.
  *(Etapa 9, [D-036](DECISOES.md): sete filtros — os cinco desta linha mais tribunal e seção —, todos
  combináveis entre si e com as duas pernas. Entram **dentro** de cada perna, nunca sobre o resultado
  fundido: filtrar depois do `LIMIT` devolve a página vazia em todos os cenários medidos. A desnormalização
  que P-7 punha em reserva **não se faz** — o join custa 4,2% do plano contra um gatilho de 20%. Filtro sem
  consulta textual é caminho próprio, com paginação por keyset, que aqui é honesta porque a ordem por data é
  estável.)*
- [x] Endpoints REST e paginação. *(Etapa 10, [D-037](DECISOES.md): `GET /busca` com os sete filtros e a
  paginação de P-10, `GET /acordaos/{id}`, `GET /acordaos/{id}/secoes/{secao}` e `GET /saude`, em FastAPI,
  com a âncora de JUR07 em campos e a posição de cada perna em todo resultado. A paginação acontece
  **dentro** do conjunto recuperado e o limite é declarado: com RRF o escore não é ordem estável sobre o
  corpus, e keyset seria promessa que o método não cumpre — o caminho **sem consulta** tem keyset de
  verdade. Medido: a página 5 custa **2,57 s** contra 2,80 s da página 1, e a leitura mais rasa de P-10
  cobra meio ponto de recall@20.)*
- [x] **Avaliação automática** contra a Jurisprudência Selecionada; pesos da fusão ajustados por essa
  métrica. *(São 2.423 teses no recorte, 100% casadas com o banco. A régua lexical é **39,7%** de
  recall@20 ([D-031](DECISOES.md)); os "~57%" que esta linha trazia eram de uma sondagem de 60 consultas e
  não se reproduziram. Os pesos foram varridos em 350 pontos na etapa 7 e o que a varredura mudou foi o `k`
  do RRF, de 60 para 200, isolado na etapa 8 ([D-035](DECISOES.md)).)*
- [x] **Entrega:** busca funcionando com recall medido, não presumido. *(Etapa 10, [D-037](DECISOES.md):
  **MRR 0,299, recall@20 de 53,8% e nDCG@10 de 0,330** sobre as 2.423 teses, numa passada única, contra
  0,137 e 39,7% da perna lexical sozinha — McNemar de 437 ganhas contra 96 perdidas, z = 14,8. Servida por
  HTTP, a API entrega **53,3%** ao ler os 200 candidatos de P-10. E a latência, que é a parte
  desconfortável: **p50 de 2,80 s contra o orçamento de 300 ms de P-5**, com **78% dela na perna
  lexical** — não no índice vetorial, não na fusão, não no framework, que custa 13 ms.)*

### Fase 3 — Interface web

Detalhada em [plano-fase-3.md](plano-fase-3.md), com as medições que derrubaram o desenho que a Fase 2
previa para o inteiro teor e resolveram o agrupamento que P-6 daquela fase adiou.

- [x] Busca com filtros, resultados com trecho destacado, visualização do inteiro teor. *(Etapas 1 a 4,
  [D-039](DECISOES.md): `./teiu servir` sobe a interface e a API no mesmo processo, pela **mesma** leitura
  de query string. O destaque é `ts_headline` com a `tsquery` da própria perna lexical — buscar
  "sobrepreço" marca `sobrepreços` e `Sobrepreço`, porque foi o radical que casou. E o inteiro teor abre em
  **janela**: a medição derrubou o desenho de §10 da Fase 2, porque a seção que contém um trecho sorteado
  tem p90 de 190 KB e máximo de 2,1 MB — a janela custa 9,5 KB contra 2,2 MB no pior caso do corpus.)*
- [x] Cada resultado exibe a âncora completa de JUR07: acórdão, colegiado, relator, data, trecho literal e
  link permanente. *(Etapa 1. E onde o dado do TCU não tem o campo — 185 acórdãos sem processo, 31 sem data
  —, a tela **diz que falta** em vez de renderizar um `href` que abre uma página de erro do tribunal.)*
- [x] **Entrega:** produto utilizável por quem não fala HTTP. *(`./teiu servir` e `http://127.0.0.1:8000/`.
  As seis afirmações do critério de pronto de [§1 da fase](plano-fase-3.md) são verificáveis comando a
  comando, e a mais importante delas é a nº 6: a página HTML e a resposta JSON são comparadas **item a
  item** em teste, porque as duas leem a mesma query string e chamam a mesma `busca.hibrida`. **Os 315
  testes passam e as 19 invariantes também** — a nova confere que o destaque, que reescreve o texto por
  definição, não o altera. E a entrega vem com um número desconfortável que a fase mediu e não consertou:
  a busca custa **p50 de 3,46 s e p95 de 7,70 s** sobre enunciados do gabarito, com 78% na perna lexical
  desde [D-037](DECISOES.md) — a tela declara a espera em vez de escondê-la.)*

### Fase 4 — Linhas de entendimento *(JUR05, JUR06, JUR08)*

Primeiro uso de LLM externo.

- [ ] Derivação de linhas a partir do corpus, com a Jurisprudência Selecionada como semente e gabarito.
- [ ] Agrupamento por colegiado (JUR06).
- [ ] Tabela de vínculos tese↔acórdão com trecho de sustentação (JUR08).
- [ ] Revisão humana das primeiras linhas antes de expor.
- [ ] **Entrega:** navegação por assunto, com rastreabilidade de origem.

### Fase 5 — Validação de teses *(JUR15)*

- [ ] Entrada em texto livre → recuperação → classificação em `consolidado`, `divergente`, `inovador`, com
  os acórdãos que sustentam cada uma.
- [ ] `divergente` avaliado em tempo de consulta sobre o conjunto recuperado, comparando colegiados do TCU.
  Sem tabela persistente de divergências — isso é JUR09, fora da V1.
- [ ] `consolidado` ancorado nas Súmulas (campo `VIGENTE`) e no volume de acórdãos convergentes.
- [ ] `grounding_score` local: toda citação devolvida é conferida contra os chunks efetivamente enviados; o
  que não bate é marcado, não exibido como fato.
- [ ] Conjunto de referência de ~30 teses classificadas por você, para medir antes de liberar.
- [ ] **Entrega:** o requisito de maior risco do produto, com medição de acerto.

### Fase 6 — Exportação e citação *(JUR20, JUR21)*

- [ ] Export em DOCX, PDF e JSON com todas as citações e links permanentes.
- [ ] Referências ABNT.
- [ ] **Entrega:** exportação com citação completa, liberada só depois de resolvido o bloqueio abaixo.

**Bloqueio conhecido:** a licença de uso dos dados abertos do TCU precisa estar esclarecida antes de
liberar exportação, porque exportar redistribui conteúdo. Ver
[referencias-externas.md](referencias-externas.md) §1.4.

---

## Upgrades adiados

Registrados aqui para não virarem dívida esquecida.

| Upgrade | Quando reconsiderar | Custo estimado |
|---|---|---|
| **Contextual Retrieval com LLM** | Se a avaliação da Fase 2 mostrar recall insuficiente com o prefixo determinístico | ~US$ 450 no recorte 2022+, metade com Batch API |
| **Embedding via API comercial** | Se o modelo aberto ficar atrás em português jurídico na métrica da Fase 2 | ~US$ 9 no recorte 2022+ |
| **Re-ranking dos top-K** | Se a precisão no topo for o gargalo — e a sondagem de [plano-fase-2.md §2.4](plano-fase-2.md) já indica que é: recall@20 de 57% contra recall@1 de 8% | Cross-encoder local: zero em dinheiro, mas some com o orçamento de latência da consulta |
| **Ampliar recorte para 1992** | Quando houver demanda por jurisprudência histórica | Só disco e tempo de indexação |
| **JUR09–13** (divergência persistida, supersedência, timeline) | Ao entrar o segundo tribunal | — |
| **JUR17–19** (legislação e cross-reference) | Fonte ainda não definida | — |
| **Demais tribunais** | TCE/MG depende de acesso institucional; TJMG/STJ/STF não verificados | — |

---

## Riscos

| Risco | Impacto | Mitigação |
|---|---|---|
| Modelo aberto de embedding fraco em português jurídico | Busca ruim compromete tudo que vem depois | Medido já na Fase 2 pela avaliação automática; troca isolada pelo desenho do schema |
| Licença de uso dos dados do TCU | Bloqueia JUR20 | Esclarecer antes da Fase 6, não depois |
| Dados pessoais nos acórdãos (LGPD) | Exposição indevida em produto público | Decisão consciente antes da Fase 3 expor busca full-text |
| JUR15 alucinar com aparência de rigor | Destrói a premissa central do produto | `grounding_score` local + conjunto de referência + exibir sempre o trecho de sustentação |
| Estimativas de volume erradas | Máquina subdimensionada | Fase 0 mede antes de comprometer |
| Acoplamento ao formato do TCU | Segundo tribunal exige refazer ingestão | `acordaos` já é genérica; o específico do TCU fica no adaptador de ingestão |

---

## Decisões que continuam suas

1. ~~**Recorte temporal**~~ — confirmado: 2022 em diante.
2. **Licença dos dados abertos do TCU** — bloqueia a Fase 6.
3. **LGPD** — postura sobre dados pessoais em busca pública, antes da Fase 3.
4. **Conjunto de referência de JUR15** — ~30 teses classificadas por você, necessário na Fase 5.
5. **Formato ABNT para acórdão de tribunal de contas** — Fase 6.

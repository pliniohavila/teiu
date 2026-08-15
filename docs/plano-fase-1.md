# Plano da Fase 1 — Ingestão completa, chunking e atualização

*Escrito em 15/08/2026, depois de fechada a Fase 0.*

Detalha a Fase 1 de [plano-desenvolvimento.md](plano-desenvolvimento.md): *ingestão completa e modelo de
dados (JUR01, base de JUR07)*. Entrega prevista: **corpus 2022+ carregado, reprodutível do zero por um
comando.**

---

## 1. Critério de pronto

A fase termina quando estas cinco afirmações forem verificáveis por comando, não por inspeção:

1. `./teiu construir` sobe do zero (banco vazio) até o recorte 2022+ carregado e chunkado.
2. Rodar `./teiu atualizar` duas vezes seguidas não altera uma linha do banco na segunda vez.
3. Um acórdão alterado na origem é detectado e reprocessado; um removido some; os demais **não são tocados**.
4. Para todo chunk, `texto = secao.texto[char_inicio:char_fim]` — conferido em varredura completa, não em
   amostra. É esta invariante que sustenta JUR07.
5. Existe um número medido de chunks, com distribuição de tamanhos — o insumo que dimensiona a Fase 2.

O que a fase **não** faz: nenhum embedding, nenhuma busca, nenhuma API, nenhuma tabela `chunk_embeddings`
(a dimensão do vetor depende do modelo, escolhido só na Fase 2).

---

## 2. Medições novas, feitas para escrever este plano

Quatro verificações contra a origem e contra o banco de 2024. Duas delas derrubam premissas.

### 2.1 O ETag do TCU não é sinal de mudança de conteúdo ⚠️

`HEAD` nos cinco arquivos do recorte:

| Ano | `content-length` | `last-modified` | ETag |
|---|---:|---|---|
| 2022 | 425.698.381 | 14/08/2026 18:09:44 | `0x8DEFA2F37EFF36E` |
| 2023 | 445.400.346 | 14/08/2026 18:09:49 | `0x8DEFA2F3AFF703F` |
| 2024 | 421.440.879 | 14/08/2026 18:09:53 | `0x8DEFA2F3D7F909C` |
| 2025 | 413.554.592 | 14/08/2026 18:09:57 | `0x8DEFA2F40282043` |
| 2026 | 264.605.111 | 14/08/2026 18:10:12 | `0x8DEFA2F48E8CD49` |

Os cinco arquivos foram republicados **em 28 segundos**, na mesma janela. É republicação em bloco da base
inteira, não edição de um ano.

E o conteúdo republicado é o mesmo: o `content-length` de 2024 bate byte a byte com o arquivo que baixamos
em 15/08 10:16, e o sha256 do último MB (via `Range`, que o CDN aceita) é idêntico ao do arquivo local.

Consequência direta: **ETag e `last-modified` mudam todo dia mesmo sem mudança de conteúdo.** Um cron que
confiasse neles rebaixaria 1,97 GB por dia e concluiria "tudo mudou" — e a etapa de detecção de mudança
teria de acontecer no nível do registro de qualquer forma. `If-None-Match` funciona (devolve 304 corretamente
dentro do mesmo dia), mas não serve como detector diário.

O total do recorte hoje é **1,97 GB**, não os 1,84 GB projetados na Fase 0 — 2026 continua crescendo.

### 2.2 Os parágrafos são curtos, e isso decide o chunking

Distribuição do tamanho de parágrafo em `RELATORIO`/`VOTO` (amostra de 400 seções, 41.365 parágrafos):

| mediana | p90 | p99 | máximo | acima de 1.800 chars |
|---:|---:|---:|---:|---:|
| 115 | 483 | 900 | 4.635 | **0,07%** |

Um alvo de 1.800 caracteres cabe ~15 parágrafos. Praticamente **toda fronteira de chunk pode cair em
fronteira de parágrafo** — não é preciso cortar frase no meio quase nunca.

O "quase" é real, porém: nas 30 maiores seções há 26 parágrafos acima de 2.600 caracteres, e o maior tem
**80.612**. São tabelas e listas achatadas pela limpeza de HTML. O caminho de corte por sentença precisa
existir, mesmo sendo exercido em fração de 1% dos casos.

### 2.3 Projeção de chunks — o insumo da Fase 2

Estimativa por `ceil(n_chars/alvo)` sobre as 45.079 seções de 2024, extrapolada ao recorte (×4,5):

| Alvo (chars) | Chunks em 2024 | Recorte 2022+ |
|---:|---:|---:|
| 1.200 | 286.307 | ~1,29 mi |
| **1.800** | **200.719** | **~0,90 mi** |
| 2.400 | 159.136 | ~0,72 mi |
| 3.000 | 134.347 | ~0,60 mi |

Com sobreposição de um parágrafo (~13%), o alvo de 1.800 dá **~1,0 milhão de chunks**.

> **Medido depois:** **1.224.449 chunks**, 22% acima desta projeção. `ceil(n/alvo)` subestima porque o
> empacotamento fecha o chunk *antes* de estourar o alvo — a média real ficou em 1.460 caracteres, não em
> 1.800. Ver §14.

Este é o número que governa o custo da Fase 2: tempo de embedding em CPU e tamanho do índice HNSW são
lineares nele. O alvo de chunk é a decisão desta fase com maior efeito a jusante — e é a única que não pode
ser validada aqui dentro, porque só a avaliação de [D-011](DECISOES.md#d-011) diz qual alvo recupera melhor.
Daí a decisão P-1 (chunking versionado e re-executável).

### 2.4 Duas verificações que saíram limpas ✅

- **Sobreposição de KEY entre arquivos anuais:** o arquivo de 2024 contém apenas `ANOACORDAO = 2024`
  (21.654 de 21.654), e nenhum registro com `DATASESSAO` de outro ano. Os arquivos particionam limpo. O risco
  de violar `UNIQUE (tribunal, chave_origem)` ao carregar o segundo ano é baixo — mas o caminho de upsert da
  §6 o absorve sem quebrar a carga, em vez de estourar no meio de um `COPY`.
- **Coluna gerada com `pt_unaccent`:** confirmado em pg16, inclusive com peso.
  `setweight(to_tsvector('pt_unaccent', prefixo),'B') || setweight(to_tsvector('pt_unaccent', texto),'A')` é
  aceita como expressão `GENERATED ALWAYS ... STORED`, remove acento e aplica radical português
  (`licitação → licitaca`), e `ts_rank_cd` separa os pesos (1,0 no corpo contra 0,5 no prefixo).

---

## 3. Decisões propostas

A registrar em [DECISOES.md](DECISOES.md) conforme forem implementadas. Numeração seguindo D-017.

### P-1 (→ D-018) — Chunking é transformação banco→banco, versionada

Chunking **não** é etapa do parsing. É um comando separado que lê `acordao_secoes` e escreve
`acordao_chunks`, marcado com `versao_pipeline`.

*Por quê.* Rechunkar é a operação que mais vai se repetir até a Fase 2 fechar a avaliação. Se estiver
acoplada ao parsing, cada tentativa custa baixar e reprocessar 1,97 GB; desacoplada, custa uma varredura de
tabela. E como a chave única inclui a versão, **duas estratégias de chunking podem coexistir** e ser
comparadas contra o mesmo conjunto de avaliação — simetricamente ao que [D-004](DECISOES.md#d-004) faz para
modelos de embedding.

*Consequência.* Espaço dobra enquanto duas versões convivem. Aceitável: a perdedora é apagada por
`DELETE ... WHERE versao_pipeline = ...`.

### P-2 (→ D-019) — Empacotamento por parágrafo, alvo 1.800, sobreposição de 1 parágrafo

Justificado pela medição §2.2. Alvo 1.800 chars, mínimo 250, máximo 2.600, sobreposição de um parágrafo.
Todos são parâmetros; o valor é o *default*, não uma verdade.

*Consequência.* ~1,0 milhão de chunks no recorte. A revisão é ao fim da Fase 2, contra D-011.

### P-3 (→ D-020) — Chunk guarda o texto literal *e* os offsets

O texto do chunk é definido como **a fatia** `secao.texto[char_inicio:char_fim]`, nunca como remontagem dos
parágrafos. Assim a invariante do critério de pronto nº 4 vale por construção, e a verificação é uma
conferência, não uma esperança.

*Alternativa descartada:* guardar só os offsets e materializar por `substr()` na consulta, o que economiza
~2 GB. Descartada porque a coluna `tsv` gerada precisa do texto na própria linha, e porque `substr` sobre
seção TOASTed descomprime o valor inteiro. Segue o mesmo raciocínio de [D-016](DECISOES.md#d-016):
duplicação barata vale mais que um JOIN no caminho quente.

### P-4 (→ D-021) — `tsvector` com peso: prefixo `B`, corpo `A`

O plano original indexava `prefixo || ' ' || texto` sem distinção. Isso faz cada um dos ~15 chunks de um
acórdão carregar "Plenário", o nome do relator e o número do processo com o mesmo peso do argumento — uma
consulta por relator passaria a competir com o conteúdo.

Com peso, o prefixo continua buscável (o que JUR04 quer) mas não domina o ranqueamento. Verificado em §2.4.

### P-5 (→ D-022) — Carga incremental por `hash_conteudo`; revisa D-012

[D-012](DECISOES.md#d-012) previa a própria revisão nesta fase. `DELETE` + recarga por arquivo deixa de ser
aceitável por um motivo que só aparece agora: a partir da Fase 2, apagar um acórdão **cascateia para seus
chunks e embeddings**. Recarregar 2022 porque um acórdão foi retificado jogaria fora horas de CPU de
embedding de 20 mil acórdãos intactos.

O diff passa a ser por registro, via `hash_conteudo`, que a Fase 0 já grava. Detalhe em §6.

### P-6 (→ D-023) — Política de atualização: `content-length` como gatilho, ano corrente sempre

Decorre de §2.1: ETag não serve. A política:

- `HEAD` nos cinco arquivos a cada execução (5 requisições, custo nulo).
- Baixa **sempre** o ano corrente e o anterior — é onde a publicação de fato acontece.
- Baixa um ano mais antigo quando o `content-length` divergir do `tamanho_bytes` registrado.
- **Uma vez por semana**, baixa o recorte inteiro independentemente de tamanho, e faz o diff completo.

*Risco residual assumido:* uma edição em ano antigo que preserve exatamente o tamanho do arquivo passa
despercebida por até uma semana. Retificação de acórdão que não muda um único byte de tamanho é
improvável; a varredura semanal fecha a janela; e o custo de eliminá-la seria 1,97 GB por dia, ~60 GB por
mês, contra um CDN público que não nos deve isso.

### P-7 (→ D-024) — Execução única por advisory lock

`pg_try_advisory_lock` no início de `atualizar` e `construir`. Se o cron disparar enquanto a execução
anterior ainda roda — provável no dia da varredura semanal — a segunda sai com aviso, sem tocar no banco.
Trava no Postgres e não em arquivo porque o banco já é a dependência obrigatória, e a trava morre sozinha
se o processo cair.

---

## 4. Migração `003_chunks.sql`

Migração nova; as duas existentes não são tocadas (o runner recusa edição de migração aplicada).

```sql
-- Acrescenta a ingestao_arquivos o que a política de atualização (P-6) precisa.
ALTER TABLE ingestao_arquivos
  ADD COLUMN IF NOT EXISTS etag           text,
  ADD COLUMN IF NOT EXISTS last_modified  text,
  ADD COLUMN IF NOT EXISTS baixado_em     timestamptz,
  ADD COLUMN IF NOT EXISTS registros_novos      integer,
  ADD COLUMN IF NOT EXISTS registros_alterados  integer,
  ADD COLUMN IF NOT EXISTS registros_removidos  integer;

CREATE TABLE IF NOT EXISTS acordao_chunks (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acordao_id         uuid NOT NULL REFERENCES acordaos(id) ON DELETE CASCADE,
  secao_id           uuid NOT NULL REFERENCES acordao_secoes(id) ON DELETE CASCADE,
  secao              text NOT NULL,        -- desnormalizado: filtrar RELATORIO/VOTO sem JOIN (Fase 4)
  versao_pipeline    text NOT NULL,
  sequencia          integer NOT NULL,
  texto              text NOT NULL,        -- fatia literal de acordao_secoes.texto
  char_inicio        integer NOT NULL,
  char_fim           integer NOT NULL,
  prefixo_contextual text NOT NULL,
  criado_em          timestamptz NOT NULL DEFAULT now(),
  tsv tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('pt_unaccent', prefixo_contextual), 'B') ||
        setweight(to_tsvector('pt_unaccent', texto), 'A')
      ) STORED,
  UNIQUE (secao_id, versao_pipeline, sequencia),
  CHECK (char_fim > char_inicio)
);

CREATE INDEX IF NOT EXISTS chunks_tsv_idx      ON acordao_chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_acordao_idx  ON acordao_chunks (acordao_id);
CREATE INDEX IF NOT EXISTS chunks_versao_idx   ON acordao_chunks (versao_pipeline, secao);
```

Nota de desempenho: durante a carga inicial, criar o índice GIN **depois** de inserir o milhão de chunks, e
não antes. Manter GIN atualizado a cada `INSERT` custa muito mais que construí-lo de uma vez.

Quando duas versões de chunking coexistirem (P-1), o índice GIN cobre as duas e infla. Se incomodar, a saída
é um índice parcial `WHERE versao_pipeline = '<ativa>'` — mesma jogada que D-004 prevê para embeddings.

---

## 5. Chunking

### Algoritmo

```
chunkar(texto, alvo=1800, minimo=250, maximo=2600, sobrepor=1):
  1. blocos ← re.finditer(r'[^\n]...(?=\n\n+|$)', texto)  → lista de (inicio, fim)
     Offsets vêm do próprio regex: nada é remontado.
  2. bloco maior que `maximo` → subdividir por fim de sentença
     ([.!?] + espaço + maiúscula, com exceções: art., inc., n., fls., Sr., Min., §)
     sentença ainda maior que `maximo` → corte duro na última fronteira de espaço antes do limite
  3. empacotar blocos em ordem enquanto couber em `alvo`; fechar o chunk
  4. próximo chunk começa `sobrepor` blocos atrás
  5. último chunk menor que `minimo` → funde no anterior, se o resultado couber em `maximo`
  6. char_inicio ← início do primeiro bloco; char_fim ← fim do último
     texto_do_chunk ← texto[char_inicio:char_fim]        ← a fatia, sempre
```

Offsets são **índices de caractere Python**, que correspondem a `substr()` do Postgres em `text`. Nunca
bytes — acento em UTF-8 desalinharia tudo silenciosamente.

### Cobertura

Somando os chunks de uma seção, sem contar sobreposição, o intervalo `[0, n_chars)` é coberto inteiro. Um
teste verifica isso: nenhum trecho da seção fica fora de todo chunk. É a diferença entre "a busca não achou"
e "a busca não podia achar".

---

## 6. Prefixo contextual

Template de [D-002](DECISOES.md#d-002), com degradação explícita para campo ausente — 73% do corpus é
acórdão de relação, e vários campos vêm vazios. Nada de `None` vazando para dentro do índice.

```
Acórdão {num}/{ano}, {colegiado}, Rel. {relator}, sessão de {dd/mm/aaaa}.
Processo {processo} — {tipo_processo}. {assunto}
Trecho da seção {secao}.
```

Cada linha some inteira se seus campos estiverem vazios. `assunto` costuma faltar nos acórdãos de relação.
Custo: ~200 chars × 1,0 mi chunks ≈ 200 MB, com peso `B` no `tsv` (P-4).

Função pura, testável, sem acesso a banco.

---

## 7. Ingestão incremental

Substitui o `DELETE` + recarga de D-012. Para cada arquivo do manifesto:

```
0. Se o sha256 do arquivo baixado == hash_arquivo registrado e status='concluido':
   nada a fazer, nem abrir o CSV.   ← curto-circuito do caso comum

1. Carregar em memória {chave_origem: hash_conteudo} dos acórdãos deste arquivo_origem.
   ~101k linhas × ~100 B ≈ 10 MB.

2. Varrer o CSV em streaming, calculando hash_conteudo por registro:
     chave ausente do mapa          → NOVO      → acumula lote de inserção
     hash igual                     → INTACTO   → nada, nem seções nem chunks tocados
     hash diferente                 → ALTERADO  → acumula, e marca para apagar seções+chunks
     sigiloso (SITUACAO)            → descarta e conta  (D-013)

3. Aplicar:
     DELETE FROM acordaos WHERE id = ANY(alterados)   -- cascateia seções e chunks
     COPY dos NOVOS + ALTERADOS (mesmo caminho rápido da Fase 0)

4. Reconciliar remoções:
     chaves no mapa que não apareceram no CSV → DELETE
     (feito depois das inserções: um registro que migrou de arquivo já teve
      arquivo_origem reatribuído e não é confundido com removido)

5. Chunkar apenas os acórdãos novos e alterados.

6. Gravar em ingestao_arquivos: hash, etag, contagens de novo/alterado/removido.
```

Um registro intacto **não é tocado**: nem `UPDATE`, nem `atualizado_em`, nem chunk apagado — e, a partir da
Fase 2, nem embedding recalculado. É todo o objetivo do desenho.

Colisão de KEY entre arquivos anuais (§2.4 diz que é improvável, não impossível) resolve no passo 3 por
`ON CONFLICT (tribunal, chave_origem) DO UPDATE`, com `arquivo_origem` reatribuído — em vez de derrubar o
`COPY` no meio.

Custo estimado do diff diário completo: parsing a ~9,8 MB/s (medido na Fase 0: 421 MB em 43 s) → **~200 s**
para varrer os cinco arquivos, mais o download. A aplicação das mudanças é desprezível quando são dezenas de
registros.

---

## 8. Comandos

| Comando | O que faz |
|---|---|
| `./teiu construir` | Do zero ao recorte pronto: migrar → manifesto → baixar → carregar → chunkar → medir. Retomável: pula arquivo concluído. |
| `./teiu ingerir --ano N` | Já existe; passa a usar o caminho incremental. |
| `./teiu chunkar [--ano N] [--versao V] [--refazer]` | Banco→banco. Sem argumentos, chunka o que ainda não tem chunk na versão corrente. |
| `./teiu atualizar` | O que o cron chama. Política P-6, advisory lock P-7, resumo do que mudou. |
| `./teiu verificar` | Invariantes: fatia literal, cobertura da seção, chunk órfão, acórdão sem chunk, offsets fora de faixa. Sai com código ≠ 0 se falhar. |
| `./teiu medir` | Existe; ganha a seção de chunks. |

Cron, sem daemon nem orquestrador:

```cron
30 6 * * * cd /home/senhor/teiu && ./teiu atualizar >> relatorios/atualizacao.log 2>&1
```

O manifesto é relido a cada execução, então o arquivo de 2027 entra sozinho em janeiro — `ANO_INICIAL`
filtra, nada é codificado. E o `last-modified` do manifesto continua indo para o log, pelo motivo de
[D-005](DECISOES.md#d-005).

---

## 9. Testes

O projeto ainda não tem nenhum. Esta fase introduz o primeiro algoritmo não trivial, com invariante exata —
é o momento certo, e o escopo é pequeno: `pytest`, sem banco, tudo função pura.

| Alvo | O que se prova |
|---|---|
| `chunker` | fatia literal; cobertura integral da seção; sobreposição na medida; parágrafo de 80 mil chars não escapa do `maximo`; seção menor que o mínimo vira um chunk só; seção vazia vira nenhum |
| `prefixo` | campos ausentes somem sem deixar `None`; saída idêntica para a mesma entrada |
| `limpeza` | HTML malformado cai no caminho de recuperação; parágrafo sobrevive |
| `diff` de ingestão | novo/intacto/alterado/removido classificados certo, contra um CSV sintético de ~20 linhas |

`verificar` cobre o resto, contra o banco real — é o teste de integração da fase.

---

## 10. Dimensionamento

Projetado de 2024 (227 MB no Postgres para 315,7 mi de caracteres):

| Item | Estimativa | **Medido** |
|---|---:|---:|
| `acordaos` + `acordao_secoes` (recorte) | ~1,0 GB | **1,00 GB** |
| `acordao_chunks` (heap + TOAST + índices) | ~3,5 GB | **5,78 GB** |
| **Total ao fim da Fase 1** | ~4,5 GB | **6,78 GB** |
| CSVs em `dados/` | 1,97 GB | **1,97 GB** |
| *(Fase 2)* embeddings 1,22 mi × 768 × 4 B + HNSW | ~5–6 GB | — |
| **Total previsto ao fim da Fase 2** | ~10–12 GB | **~13 GB** |

A estimativa das duas primeiras linhas acertou; a da tabela de chunks errou por 65%. O que faltou foi o
TOAST: com ~1.700 caracteres de texto mais o prefixo mais o `tsvector`, a linha passa do limite de 2 KB e
tanto o texto quanto o `tsv` vão para fora da página. São 1,91 GB de heap, ~3,1 GB de TOAST e 0,73 GB de
índices.

Isto **corrige** [STATUS.md](STATUS.md), que projetava "~1,1 GB de texto mais 2 a 3 GB com índice". A conta
antiga não contabilizava a tabela de chunks, que duplica o texto com sobreposição, prefixo e `tsvector`.
Continua cabendo numa instância modesta, mas a ordem de grandeza é o dobro.

Tempo, a partir do medido: download ~1,55 GB dos quatro anos que faltam, carga ~160 s, chunking de 1,0 mi de
chunks estimado em 10–20 min (sem rede, sem LLM), índice GIN alguns minutos. **A fase inteira roda em menos
de uma hora**, o que é o que torna o rechunking barato o bastante para a Fase 2 experimentar à vontade.

---

## 11. Ordem de execução

Sete etapas, cada uma com algo verificável. A ordem é deliberada: chunking vem **antes** da ingestão dos
quatro anos que faltam, para não pagar 1,97 GB duas vezes se o chunker mudar.

| # | Etapa | Verificável ao fim |
|---|---|---|
| 1 | Migração 003 | `./teiu migrar` aplica; coluna gerada com peso aceita |
| 2 | `chunker` + `prefixo` + testes | `pytest` verde, sem banco |
| 3 | `./teiu chunkar --ano 2024` sobre o que já está carregado | contagem e distribuição **reais** de chunks; substitui a projeção de §2.3 |
| 4 | `./teiu verificar` | invariante da fatia conferida em 200 mil chunks |
| 5 | Ingestão incremental (§7) | rodar `ingerir --ano 2024` de novo não altera nada |
| 6 | `./teiu construir` nos quatro anos restantes | recorte 2022+ completo, chunkado |
| 7 | `./teiu atualizar` + cron + medição + docs | segunda execução seguida é no-op; DECISOES.md com D-018..D-024 |

A etapa 3 é o marco que mais importa fora da fase: é ela que troca a projeção de ~1,0 milhão de chunks por
um número medido, e é esse número que dimensiona a máquina da Fase 2.

---

## 12. Riscos da fase

| Risco | Impacto | Mitigação |
|---|---|---|
| Alvo de chunk errado, descoberto só na Fase 2 | Retrabalho | P-1: rechunkar custa minutos e as versões coexistem para comparar |
| Edição em ano antigo com tamanho de arquivo idêntico | Acórdão desatualizado por até 7 dias | Varredura semanal completa (P-6); risco assumido e documentado |
| TCU muda o layout do CSV | Ingestão para | Já falha alto: o cabeçalho é validado contra as 33 colunas ([D-006](DECISOES.md#d-006)) |
| Acórdão de 2,5 mi de chars gera ~1.400 chunks | Distorce o ranking a favor de um documento | Não limitar na ingestão — truncar é perder conteúdo. Tratar na fusão da Fase 2, agrupando por acórdão |
| GIN mantido durante a carga inicial | Carga lenta demais | Criar o índice depois do `COPY` |
| Cron sobrepondo execução no dia da varredura | Corrupção | P-7, advisory lock |

---

## 13. Decisões suas

**Nenhuma bloqueia a fase.** Três valores default que valem uma olhada, porque são meus e não seus:

1. **Alvo de 1.800 caracteres** com sobreposição de um parágrafo (P-2). Governa o custo da Fase 2 — 2.400
   cortaria 20% do tempo de embedding. Fica decidido por medição na Fase 2; o default aqui é só o ponto de
   partida.
2. **Varredura semanal completa** em vez de diária (P-6). Troca até 7 dias de defasagem em anos antigos por
   ~55 GB/mês a menos de tráfego contra o CDN do TCU.
3. **Guardar o texto do chunk** além dos offsets (P-3). Custa ~2 GB; a alternativa complica a busca.

A postura sobre LGPD continua bloqueando a **Fase 3**, não esta — mas vale começar a pensar, porque a Fase 1
é o que põe todo o texto no banco.

---

## 14. Resultado — o que a fase entregou

*Executado em 15/08/2026.*

### Corpus

| Métrica | Valor |
|---|---:|
| Acórdãos | **102.303** (2022: 22.458 · 2023: 28.518 · 2024: 21.654 · 2025: 18.577 · 2026: 11.096) |
| Período | 19/01/2022 a 11/08/2026 |
| Seções | 217.779 |
| Texto limpo | 1.475.271.314 caracteres |
| Chunks (`c2-a1800-s1`) | **1.224.449** — mediana 1.593, média 1.460 |
| Banco | 6,78 GB |

A projeção da Fase 0 de "~101.000 acórdãos no recorte" ficou a 1,3% do real. A de chunks errou por 22%,
pelo motivo em §2.3.

O perfil bimodal se confirma na escala inteira: **73.364 acórdãos de relação contra 28.939 deliberações
com fundamentação** (71,7%/28,3%, contra 73%/27% medidos só em 2024). Os chunks se concentram onde a
deliberação está — `RELATORIO` e `VOTO` somam 80,8% deles, em 28% dos documentos. É a confirmação de que a
Fase 4 deve priorizar esse recorte.

### Critérios de pronto

| # | Critério | Resultado |
|---|---|---|
| 1 | `construir` sai do zero ao recorte chunkado | ✅ 5 arquivos, 180s de parsing, 483s de chunking |
| 2 | Segunda execução não altera nada | ✅ **4 segundos, zero bytes baixados** |
| 3 | Alterado reprocessa, intacto não é tocado | ✅ 21.654 intactos, `max(atualizado_em)` idêntico |
| 4 | `chunk.texto = secao.texto[ini:fim]` | ✅ 1.224.449 chunks, zero divergências, 2m29s |
| 5 | Número medido de chunks | ✅ 1.224.449 |

O critério 3 foi testado nos dois níveis: sintético, num CSV de 3 registros que exercita novo/intacto/
alterado/removido e a preservação de `criado_em`; e real, forçando o reparse dos 401 MB de 2024 e
conferindo que nada foi reescrito.

A primeira execução de `atualizar` caiu na varredura completa, porque nenhum arquivo tinha `baixado_em` —
é o comportamento previsto para o dia zero. Rebaixou os 1,97 GB e encontrou **os cinco arquivos byte a byte
idênticos**, o que confirma [D-023](DECISOES.md#d-023) no recorte inteiro, e não só pela sondagem de
`Range` no último MB que motivou a decisão. A segunda execução pulou tudo por ETag.

### Uma falha de rede que virou correção

A segunda execução de `atualizar` morreu no terceiro dos cinco arquivos: `Temporary failure in name
resolution` num `HEAD`. Ambiental, mas expôs um defeito real — num cron não atendido, uma falha transitória
num arquivo abortava a rodada e os outros nem eram olhados.

Ficou: repetição com espera exponencial no `HEAD`, e cada arquivo isolado num `try`. O erro é gravado em
`ingestao_arquivos.erro`, os demais arquivos seguem, e o comando sai com código ≠ 0 para o cron notar.

### Desempenho

| Operação | Tempo |
|---|---:|
| Parsing + carga de um ano (~420 MB, tudo novo) | 44–50 s |
| **Diff de um ano sem mudança** | **3 s** |
| Chunking | ~2.000 chunks/s |
| Chunking do recorte inteiro | ~10 min |
| Verificação completa das invariantes | 2m29s |

Os 3 segundos são o número que faz o cron diário ser barato, e não estavam previstos: a limpeza de HTML só
roda em registro novo ou alterado, então o diff de um ano intacto é leitura de CSV mais um sha256 por
registro. O custo do cron passa a ser dominado pelo download, não pelo processamento.

### O que mudou em relação ao plano

1. **Chunks: 1,22 milhão, não 0,9.** `ceil(n/alvo)` subestima porque o empacotamento fecha antes do alvo.
2. **Banco: 6,78 GB, não 4,5.** Faltou contar o TOAST da tabela de chunks (§10).
3. **Duas correções durante a execução**, ambas registradas: a absorção de bloco para a frente
   ([D-019](DECISOES.md#d-019)) e a materialização da lista de trabalho do chunking
   ([D-025](DECISOES.md#d-025)). A segunda foi uma queda de dez vezes na velocidade que só apareceu depois
   de um `TRUNCATE` — vale ler, porque a causa não estava no algoritmo.

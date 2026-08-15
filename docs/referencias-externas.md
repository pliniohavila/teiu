# Referências de Documentações Externas

Registro das fontes externas de que o Teiú depende: dados, bibliotecas, APIs e normas.

**Convenção de cada entrada:** link, o que é, por que importa para o projeto e ressalvas conhecidas.
Entradas marcadas com ✅ foram consultadas e conferidas na data indicada; as marcadas com ⚠️ são URLs
canônicas ainda não verificadas nesta sessão — confirmar antes de depender do conteúdo exato.

---

## 1. Fonte de dados primária — TCU

### 1.1 Portal de Dados Abertos — Jurisprudência ✅ *(verificado em 2026-08-15)*

<https://sites.tcu.gov.br/dados-abertos/jurisprudencia/>

Página oficial de distribuição da jurisprudência do TCU em dados abertos. Expõe **5 bases**:

| Base | Conteúdo |
|---|---|
| **Acórdãos** | Deliberações completas, com inteiro teor. Download separado por ano. |
| **Jurisprudência selecionada** | Teses extraídas de acórdãos pela própria equipe do TCU, com enunciado, excerto de origem e classificação temática. |
| **Súmulas** | Entendimentos consolidados, com status de vigência. |
| **Publicações** | Boletins e informativos (Jurisprudência, Pessoal, Licitações e Contratos). |
| **Resposta a consultas** | Mesma estrutura da Jurisprudência selecionada. |

Formato de distribuição: **CSV**, por download em massa. **Não existe API REST pública** — ver §1.3. A
menção a "API REST aberta" em [analise-jurisprudencial.md](analise-jurisprudencial.md) §9 está incorreta.

#### Manifesto de arquivos — o ponto de entrada da ingestão ✅

<https://sites.tcu.gov.br/dados-abertos/jurisprudencia/arquivos/jurisprudencia-arquivos.csv>

As URLs de download não aparecem no HTML (são renderizadas por JavaScript a partir de variáveis de
template `{{acordao.arquivo}}` etc.). A fonte real é este manifesto CSV, referenciado em
`/dados-abertos/jurisprudencia/js/script.js`. **A ingestão deve ler o manifesto, nunca raspar o HTML.**

Formato do manifesto — atenção, é irregular:

- **Delimitador `|`** (pipe), com todos os campos entre aspas duplas. Não é CSV separado por vírgula.
- **Linha 1:** apenas a data da última atualização (`"14/08/2026"`), fora do formato tabular.
- **Linha 2:** cabeçalho `BASE|ANO|TAMANHO|ARQUIVO`.
- **Linhas 3+:** 42 arquivos. `ANO` vem vazio nas bases que não são particionadas por ano.
- `ARQUIVO` traz a URL absoluta e completa do CSV.

Padrão de URL dos acórdãos: `.../arquivos/acordao-completo/acordao-completo-{ANO}.csv`, com anos de
**1992 a 2026** mais um `acordao-completo-resumo.csv` (54 MB). As demais bases têm arquivo único
(`jurisprudencia-selecionada/`, `sumula/`, `resposta-consulta/`, `boletim-jurisprudencia/`,
`boletim-pessoal/`, `boletim-informativo-lc/`).

A data no manifesto durante a verificação era do dia anterior, o que é compatível com atualização diária,
mas o TCU não declara periodicidade formal.

#### Dimensão real do corpus ✅ *(medido em 2026-08-15)*

O documento original estimava "10k+ acórdãos só de TCU". A medição real é uma ordem de grandeza maior:

**Ano de 2024, medido integralmente** (Fase 0, 15/08/2026 — não é amostra):

| Métrica | Valor |
|---|---:|
| CSV bruto | 401,92 MB (421.440.879 bytes) |
| Acórdãos carregados | **21.654** |
| Descartados por sigilo | 7 |
| Texto limpo | 315.681.186 caracteres |
| Overhead de markup | **18,0%** dos campos de texto |
| Texto limpo / CSV bruto | **74,9%** |
| Densidade | **53,9 acórdãos por MB de CSV** |
| Ocupação no Postgres | 227 MB |

Projeção para os demais recortes, aplicando a densidade e a razão medidas em 2024:

| Recorte | Arquivos | CSV bruto | Texto limpo | Acórdãos | Tokens (est.) |
|---|---:|---:|---:|---:|---:|
| Completo (1992–2026) | 35 | 7,36 GB | ~5,51 GB | ~406.000 | ~1,69 bi |
| 2020 em diante | 7 | 2,80 GB | ~2,10 GB | ~155.000 | ~643 mi |
| **2022 em diante (V1)** | **5** | **1,84 GB** | **~1,41 GB** | **~101.000** | **~421 mi** |
| 2024 em diante | 3 | 1,02 GB | ~0,76 GB | ~56.000 | ~232 mi |

O volume em CSV bruto vem do manifesto e é exato. A conversão para tokens continua usando **3,5 caracteres
por token**, ainda não verificada — só pode ser medida com o tokenizer do modelo de embedding escolhido.

> ⚠️ **A projeção supõe densidade uniforme entre anos, o que provavelmente não vale.** Acórdãos antigos
> tendem a ser mais curtos, então a contagem do corpus completo está subestimada. Apenas a linha de 2024 é
> medida; as demais são extrapolação. Para o recorte da V1, que é adjacente a 2024, o erro deve ser pequeno.

### Estrutura bimodal do corpus ✅ *(medido em 2026-08-15)*

Descoberta com impacto direto em chunking e em JUR05/JUR15: **o corpus tem dois tipos de documento muito
diferentes**, e o tipo majoritário é o menos substantivo.

| Tipo | Quantidade | Participação |
|---|---:|---:|
| ACÓRDÃO DE RELAÇÃO | 15.806 | 73% |
| ACÓRDÃO | 5.848 | 27% |

As seções longas — `RELATORIO` (mediana 21.676 caracteres) e `VOTO` (mediana 6.776) — aparecem em apenas
**5.826 registros**, enquanto a seção `ACORDAO` (mediana 1.155) aparece em praticamente todos. Ou seja: os
acórdãos de relação são decisões curtas e padronizadas, sem relatório nem voto; a deliberação com
fundamentação está nos 27%.

Consequência para o tamanho por documento (texto limpo, em caracteres):

| Mínimo | Mediana | Média | Máximo |
|---:|---:|---:|---:|
| 31 | 1.401 | 14.578 | 2.498.326 |

A média é **10,4× a mediana** — distribuição fortemente enviesada. Na prática: a maioria esmagadora dos
acórdãos cabe em um único chunk, e uma minoria gera milhares. O maior documento de 2024 tem 2,5 milhões de
caracteres, ordem de 700 mil tokens — sozinho, excede qualquer janela de contexto.

Isso reforça a decisão de usar a segmentação nativa como fronteira de chunking, e sugere que a derivação de
linhas de entendimento (JUR05/JUR08) deve priorizar os acórdãos com `RELATORIO`/`VOTO`, não o corpus inteiro.

**Ressalvas:**

- **Os campos de texto contêm HTML.** O conteúdo de `ACORDAO`, `VOTO`, `RELATORIO` etc. vem marcado
  (`<p>VISTOS, relatados e discutidos estes autos...`). A ingestão precisa de limpeza de HTML antes do
  chunking, e o casamento de `EXCERTO` com o texto de origem tem de considerar isso.
- **O arquivo real tem 33 colunas e não inclui `VISAOGERAL`**, apesar de o dicionário listá-lo. As visões
  gerais são um download separado ("Acórdãos - Visões Gerais"). Isso é conveniente: esse campo é gerado
  por IA — a própria página alerta "Sempre verifique as informações geradas por Inteligência Artificial" —
  e **não pode** ser usado como fonte citável sem violar a premissa de rastreabilidade (JUR07/JUR08).
- **`SITUACAO` marca processos sigilosos.** Filtrar na ingestão.
- **Há dados pessoais nos registros.** Nomes de interessados aparecem em texto livre; CPFs vêm
  parcialmente mascarados (`XXX.016.784-XX`). Avaliar implicações de LGPD antes de expor busca full-text
  sobre esses campos em produto público.

### 1.2 Dicionário de Dados ✅ *(verificado em 2026-08-15)*

<https://sites.tcu.gov.br/dados-abertos/jurisprudencia/dicionario-dados.html>

Especificação campo a campo das 7 tabelas distribuídas. É a referência normativa para o schema de ingestão.

**Achado decisivo — o inteiro teor está disponível.** A tabela `Acórdãos` traz o texto completo já
segmentado em campos separados, o que resolve a premissa em aberto de
[analise-jurisprudencial.md](analise-jurisprudencial.md) §9 ("acórdão completo presumido; requer validação
empírica") e viabiliza JUR07 (trecho literal como âncora de citação):

| Campo | Papel no Teiú |
|---|---|
| `ACORDAO` | Texto completo da deliberação |
| `RELATORIO` | Informações preliminares |
| `VOTO` | Voto do relator |
| `DECISAO` | Determinações e conclusões |
| `SUMARIO` | Resumo do conteúdo |
| `DECLARACAOVOTO`, `VOTOCOMPLEMENTAR`, `VOTOMINISTROREVISOR` | Manifestações adicionais |

Essa segmentação nativa é um ganho direto para o chunking: as fronteiras de seção já vêm dadas pela fonte,
sem necessidade de segmentação heurística.

**Metadados que mapeiam para os requisitos de filtro (JUR02/JUR04):** `PROC` (número do processo),
`RELATOR`, `DATASESSAO`, `COLEGIADO` (órgão julgador), `NUMACORDAO`/`ANOACORDAO`, `TIPOPROCESSO`,
`ENTIDADE`, `UNIDADETECNICA`, `SITUACAO` (inclui marcação de sigiloso), `ACORDAOSRELACIONADOS`.

**Relevante para JUR05/JUR08 (linhas de entendimento derivadas do corpus):** a base
*Jurisprudência selecionada* já entrega o par tese↔origem pronto — `ENUNCIADO` (o entendimento extraído),
`EXCERTO` ("trecho ou fragmento do Acórdão" que o sustenta), `AREA`/`TEMA`/`SUBTEMA` (classificação
temática), `AUTORTESE` e `COLEGIADO`. Ou seja, parte do trabalho de derivação de teses já foi feita
editorialmente pelo TCU e pode servir como semente e como conjunto de referência.

**Relevante para JUR15:** a base *Súmulas* é a definição institucional de entendimento consolidado, com
campo `VIGENTE` — ancoragem direta para a classe `consolidado`.

**Lacuna identificada:** a tabela `Acórdãos` **não possui campo de URL** para o documento oficial.
JUR07 exige "link ao PDF/texto completo". A *Jurisprudência selecionada* tem `PUBLICACAOAPRESENTACAO`
("link HTML publicação"), mas para os acórdãos o link permanente provavelmente terá de ser construído a
partir de `NUMACORDAO`/`ANOACORDAO`/`COLEGIADO` sobre a aplicação de pesquisa. **Pendente de verificação.**

### 1.3 Pesquisa de Jurisprudência — link permanente e ausência de API ✅ *(verificado em 2026-08-15)*

<https://pesquisa.apps.tcu.gov.br/pesquisa/jurisprudencia>

Aplicação Angular. Duas conclusões, ambas obtidas por inspeção do bundle `main.*.js`:

**Não há API pública de jurisprudência.** Os endpoints da aplicação são relativos (`./api/...`) e passam
por autenticação JWT: `./api/token-jwt/usuario`, `./api/token-jwt/refresh`, `./api/token-jwt/tkn`,
`./api/token-jwt/logoff`, `./api/token-jwt/integrado`. O único endpoint aparentemente aberto é
`./api/publico/entidades/busca`, restrito a busca de entidades. Existe também `./api/v1/chattcu` — o TCU
opera seu próprio assistente de IA sobre a base. **O canal sancionado para consumo programático é o
download em massa do §1.1.** Não construir a ingestão sobre esta aplicação.

**Padrão de link permanente — resolve a lacuna de JUR07.** A própria aplicação monta os links de processo
assim:

```
https://contas.tcu.gov.br/juris/SvlProcesso?num={PROC}
```

onde `{PROC}` é o campo `PROC` do CSV, no formato `012.031/2026-7`. Verificado: responde `302` para
`http://pesquisa.apps.tcu.gov.br/#/juris/processo?num={PROC}`, uma rota de fragmento resolvida no cliente.

Duas consequências práticas:

- Use a URL do `SvlProcesso` como link canônico armazenado — é a que o próprio TCU emite, e absorve
  mudanças futuras de rota da aplicação.
- **A granularidade é o processo, não o acórdão.** Um processo pode ter vários acórdãos. A âncora completa
  de JUR07 fica sendo o link do processo somado aos metadados que já temos no CSV (`NUMACORDAO`,
  `ANOACORDAO`, `COLEGIADO`, `DATASESSAO`, `RELATOR`) e ao trecho literal extraído do texto que
  armazenamos. Como guardamos o inteiro teor, a verificabilidade não depende de o link resolver.

### 1.4 Condições de acesso e conformidade ✅ *(verificado em 2026-08-15)*

`robots.txt` dos hosts envolvidos:

| Host | Regra relevante |
|---|---|
| `sites.tcu.gov.br` (dados abertos) | **Bloqueia explicitamente crawlers de IA** — `ClaudeBot`, `anthropic-ai`, `GPTBot`, `ChatGPT-User`, `CCBot`, `Google-Extended`, `Bytespider`, `Applebot-Extended`, `Meta-ExternalAgent`, todos com `Disallow: /`. A regra geral `User-agent: *` permite o site, exceto uma lista de caminhos que **não** inclui `/dados-abertos/`. |
| `contas.tcu.gov.br` | `User-Agent: *` com `Allow: /ords` e **`Crawl-delay: 10`**. |
| `pesquisa.apps.tcu.gov.br` | Bloqueia apenas `MJ12bot`. |

Leitura: baixar os arquivos publicados em `/dados-abertos/` é o uso pretendido do programa de dados
abertos e está permitido pela regra geral. Ainda assim, o TCU sinalizou de forma inequívoca que não quer
crawlers de IA rastreando o host — o que recomenda três cuidados: (a) identificar a aplicação com um
*user agent* próprio e honesto, (b) baixar apenas os arquivos do manifesto, sem varredura do site, e
(c) respeitar o `Crawl-delay: 10` ao tocar `contas.tcu.gov.br`.

Termos de uso: <https://portal.tcu.gov.br/termos-de-uso.htm> ⚠️ — a página de dados abertos não declara
licença explícita. **Confirmar antes de redistribuir conteúdo**, que é exatamente o que JUR20 (exportação)
faz.

---

## 2. Fontes de dados — tribunais fora da V1

Não investigadas. Registradas aqui para não se perderem, conforme o sequenciamento adotado (TCU primeiro,
schema unificado desde o início).

- **TCE/MG** — jurisprudência não exposta em dados abertos; interfaces TCJuris/MapJuris são apenas web e as
  URLs estão bloqueadas por `robots.txt`. Caminho recomendado é solicitação de acesso institucional formal.
  Ver [analise-jurisprudencial.md](analise-jurisprudencial.md) §9.
- **TJMG, STJ, STF** — viabilidade assumida por analogia ao TCU, **sem verificação**. Confirmar antes de
  desenhar a ingestão de cada um.

---

## 3. Banco de dados e busca

### 3.1 pgvector ⚠️

<https://github.com/pgvector/pgvector>

Extensão de busca vetorial para PostgreSQL. É o componente que sustenta a decisão de usar um banco único
em vez de Elasticsearch — reduz o stack operacional da V1 a um serviço. Consultar especialmente: tipos de
índice (HNSW vs IVFFlat), operadores de distância e limites de dimensionalidade, que condicionam a escolha
do modelo de embeddings.

### 3.2 PostgreSQL — Full Text Search ⚠️

<https://www.postgresql.org/docs/current/textsearch.html>

Busca lexical nativa (`tsvector`, `ts_rank`, configuração `portuguese`). Substitui o BM25 do Elasticsearch
na composição do *hybrid score* previsto em [analise-jurisprudencial.md](analise-jurisprudencial.md) §8.
Verificar o comportamento do dicionário português com vocabulário jurídico e a necessidade da extensão
`unaccent`.

---

## 4. Recuperação e uso de LLM

### 4.1 Contextual Retrieval — Anthropic ✅ *(verificado em 2026-08-15)*

<https://www.anthropic.com/news/contextual-retrieval>

Técnica de prefixar a cada chunk um contexto explicativo gerado por LLM antes de indexar. Referenciada em
[analise-jurisprudencial.md](analise-jurisprudencial.md) §8. Números oficiais da publicação:

- **Custo:** US$ 1,02 por milhão de tokens de documento (uma vez), usando prompt caching, com chunks de
  800 tokens e documentos de 8k tokens.
- **Ganho de recuperação** (redução da taxa de falha, medida como 1 − recall@20, partindo de 5,7%):
  35% só com contextual embeddings; 49% combinando com BM25 contextualizado; 67% acrescentando reranking.

Aplicando o custo de US$ 1,02/M ao corpus real medido em §1.1, esse é de longe o maior item de custo do
projeto — e escala com o recorte temporal escolhido:

| Recorte | Contextual Retrieval (uma vez) | Banda (3,0–4,0 char/token) | Embeddings a US$ 0,02/M |
|---|---:|---:|---:|
| Completo (1992–2026) | ~US$ 1.800 | US$ 1.570 – 2.100 | ~US$ 35 |
| 2020 em diante | ~US$ 685 | US$ 600 – 800 | ~US$ 13 |
| 2022 em diante | ~US$ 450 | US$ 390 – 520 | ~US$ 9 |
| 2024 em diante | ~US$ 250 | US$ 220 – 290 | ~US$ 5 |

Dois fatores reduzem esses valores: a [Batch API](#43-batch-api-) (50%) e o uso de um modelo barato para
a contextualização. Confirma-se a inversão da intuição inicial — **embeddings são desprezíveis e a
contextualização é o custo real**.

> ⚠️ **A transferência do US$ 1,02/M para este corpus é aproximada.** O número publicado pressupõe chunks
> de 800 tokens sobre documentos de 8k tokens, e foi calculado com os preços vigentes na publicação. Aqui a
> mediana dos acórdãos fica em torno de mil tokens após limpeza — bem abaixo de 8k — o que muda a razão
> entre releituras do documento e chunks gerados: menos releitura por chunk empurra o custo por token para
> baixo, enquanto o custo fixo de saída por chunk empurra para cima. O efeito líquido é indeterminado sem
> medição. Trate a tabela como ordem de grandeza; o ranking entre os recortes é mais confiável que os
> valores absolutos. A medição-piloto sobre ~50 acórdãos é o que substitui a estimativa por um número real.

### 4.2 Prompt Caching ⚠️

<https://platform.claude.com/docs/en/build-with-claude/prompt-caching>

Pré-requisito econômico do item anterior: o documento inteiro entra em cache e cada chunk é contextualizado
lendo o cache em vez de reenviar o texto. Sem isso, o custo da contextualização multiplica.

### 4.3 Batch API ⚠️

<https://platform.claude.com/docs/en/build-with-claude/batch-processing>

Processamento assíncrono a 50% do preço. A contextualização do corpus histórico do TCU é exatamente o
perfil de carga que se beneficia disso: volume alto, uma vez só, sem urgência.

### 4.4 Citations ⚠️

<https://platform.claude.com/docs/en/build-with-claude/citations>

Recurso nativo de citação com localização no documento de origem. Avaliar como alternativa (ou complemento)
ao prompt de citação manual e ao `grounding_score` descritos em
[pipeline-rag-economia-tokens.md](pipeline-rag-economia-tokens.md) §5 e §7.

### 4.5 Modelos e preços ⚠️

- Visão geral dos modelos: <https://platform.claude.com/docs/en/about-claude/models/overview>
- Preços: <https://platform.claude.com/docs/en/pricing>

Necessário para a decisão de usar modelos distintos por tarefa (modelo barato na ingestão, modelo forte no
julgamento de tese em JUR15).

### 4.6 Embeddings — decisão pendente

A Anthropic **não oferece endpoint de embeddings**; o provedor virá de fora. Candidatos a avaliar:

- OpenAI Embeddings — <https://platform.openai.com/docs/guides/embeddings> ⚠️
- Voyage AI (tem modelo especializado em domínio jurídico) ⚠️ — confirmar URL da documentação
- Modelos abertos multilíngues auto-hospedados (custo de API zero, custo operacional maior)

Critério principal não é preço (indexar o TCU custa poucos dólares em qualquer opção), e sim desempenho em
português jurídico e custo de troca — mudar de modelo depois obriga a re-embeddar o corpus inteiro.

---

## 5. Aplicação

### 5.1 FastAPI ⚠️

<https://fastapi.tiangolo.com/>

Framework do backend, servindo tanto a API pública quanto a interface web.

### 5.2 HTMX ⚠️

<https://htmx.org/docs/>

Interatividade da interface web sem build de frontend separado nem segundo deploy.

---

## 6. Exportação e citação (JUR20 / JUR21)

### 6.1 python-docx ⚠️

<https://python-docx.readthedocs.io/>

Geração dos exports em DOCX previstos em JUR20.

### 6.2 ABNT NBR 6023 — Referências

Norma que rege a formatação das referências bibliográficas exigidas por JUR21. É uma **norma paga da ABNT**,
sem texto oficial de acesso livre — precisa ser adquirida ou consultada em biblioteca institucional. Ainda é
preciso definir como se cita um acórdão de tribunal de contas sob essa norma, já que o formato difere de
publicações convencionais.

---

## Pendências

**Resolvidas em 2026-08-15**

- ~~Fonte que alimenta os links de download~~ → manifesto CSV, §1.1.
- ~~Padrão de URL permanente~~ → `SvlProcesso?num={PROC}`, granularidade de processo, §1.3.
- ~~Existência de API pública~~ → não existe; endpoints são autenticados por JWT, §1.3.
- ~~Inteiro teor disponível?~~ → sim, segmentado em campos, §1.2.
- ~~Periodicidade de atualização~~ → indícios de atualização diária, sem declaração formal, §1.1.

**Em aberto**

1. **Licença de uso dos dados abertos do TCU** — bloqueia JUR20 (exportação redistribui conteúdo).
2. **Recorte temporal do corpus na V1** — decisão de produto com impacto direto de custo (§4.1) e de
   infraestrutura (7,36 GB de texto no recorte completo não cabem em tier gratuito de Postgres).
3. **Escolha do provedor de embeddings** — critério é desempenho em português jurídico e custo de troca,
   não preço.
4. **Formato ABNT para citação de acórdão de tribunal de contas** (JUR21).
5. **Tratamento de dados pessoais** presentes nos acórdãos, à luz da LGPD, em produto de acesso público.
6. **Impacto do HTML embutido** nos campos de texto sobre chunking e sobre o casamento de `EXCERTO` com o
   inteiro teor.

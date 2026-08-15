# Status

*Atualizado em 15/08/2026.*

**Fase atual:** Fase 1 concluída. Próxima: Fase 2 (busca híbrida e API).

**O corpus está congelado na publicação do TCU de 14/08/2026**, por decisão
([D-026](DECISOES.md#d-026)): a atualização diária não foi agendada, e `./teiu atualizar` roda sob demanda.

---

## Onde estamos

| Fase | Estado |
|---|---|
| 0 — Fundação e medição | ✅ concluída |
| 1 — Ingestão completa e modelo de dados | ✅ concluída (cron suspenso por [D-026](DECISOES.md#d-026)) |
| 2 — Busca híbrida e API | ⬜ próxima |
| 3 — Interface web | ⬜ |
| 4 — Linhas de entendimento (JUR05/06/08) | ⬜ |
| 5 — Validação de teses (JUR15) | ⬜ |
| 6 — Exportação e citação (JUR20/21) | ⬜ |

Detalhe de cada fase em [plano-desenvolvimento.md](plano-desenvolvimento.md); o da Fase 1, com as medições
que a orientaram e o resultado, em [plano-fase-1.md](plano-fase-1.md).

---

## O que está no banco

**Recorte 2022+ completo, carregado e chunkado.**

| | |
|---|---:|
| Acórdãos | **102.303** |
| Período | 19/01/2022 a 11/08/2026 |
| Seções | 217.779 |
| Texto limpo | 1,48 bilhão de caracteres |
| Chunks (`c2-a1800-s1`) | **1.224.449** |
| Ocupação | 6,78 GB |

Por ano: 2022 — 22.458 · 2023 — 28.518 · 2024 — 21.654 · 2025 — 18.577 · 2026 — 11.096 (ano em curso).

---

## O que está funcionando

Reproduzível do zero por um comando (`./teiu construir`), sobre a base da Fase 0:

- Postgres 16 com `pgvector`, `unaccent` e `pg_trgm`, na porta 5434, e configuração `pt_unaccent`.
- Leitura do manifesto do TCU, download com cache, parsing do CSV, limpeza de HTML.
- **Carga incremental por registro** ([D-022](DECISOES.md#d-022)): novo insere, intacto não é tocado,
  alterado reprocessa, removido some.
- **Chunking com offsets exatos** ([D-019](DECISOES.md#d-019)/[D-020](DECISOES.md#d-020)), versionado e
  re-executável sem tocar na ingestão ([D-018](DECISOES.md#d-018)).
- **Prefixo contextual determinístico**, indexado com peso menor que o corpo ([D-021](DECISOES.md#d-021)).
- **Atualização diária** com política de download ([D-023](DECISOES.md#d-023)), trava de execução
  ([D-024](DECISOES.md#d-024)) e isolamento de falha por arquivo.
- **`./teiu verificar`**: dez invariantes conferidas em varredura completa, não em amostra.
- 39 testes; os de chunking, prefixo e limpeza sem banco, os de diff contra o Postgres.

---

## Números medidos na Fase 1

| Métrica | Projetado | **Medido** |
|---|---:|---:|
| Acórdãos no recorte | ~101.000 | **102.303** |
| Chunks | ~0,9 mi | **1.224.449** |
| Tamanho mediano do chunk | 1.800 | **1.593** |
| Banco ao fim da fase | ~4,5 GB | **6,78 GB** |
| CSVs do recorte | 1,84 GB | **1,97 GB** |

A contagem de acórdãos ficou a 1,3% da projeção da Fase 0. As outras duas erraram, e por motivos que valia
a pena descobrir agora: `ceil(n/alvo)` subestima chunks porque o empacotamento fecha antes do alvo, e a
conta de espaço ignorava o TOAST da tabela de chunks. Detalhe em [plano-fase-1.md §14](plano-fase-1.md).

### Desempenho

| Operação | Tempo |
|---|---:|
| Carga de um ano novo (~420 MB) | 44–50 s |
| **Diff de um ano sem mudança** | **3 s** |
| Chunking do recorte | ~10 min (2.000 chunks/s) |
| Verificação das invariantes | 2m29s |
| **`atualizar` sem nada para fazer** | **4 s, zero bytes** |

Os 3 segundos não estavam previstos e mudam o custo do cron: a limpeza de HTML só roda em registro novo ou
alterado, então o diff de um ano intacto é leitura de CSV mais um sha256 por registro. O gargalo do cron
passa a ser o download, não o processamento.

### Achado estrutural, agora na escala inteira

O perfil bimodal se confirma: **73.364 acórdãos de relação contra 28.939 deliberações com fundamentação**
(71,7% / 28,3%). E os chunks se concentram onde a deliberação está — `RELATORIO` e `VOTO` somam **80,8%**
deles, vindos de 28% dos documentos. É a confirmação de que a Fase 4 deve priorizar esse recorte, e não o
corpus inteiro.

---

## O que a Fase 1 deixou de fora, e por quê

**Atualização diária suspensa** ([D-026](DECISOES.md#d-026)). O mecanismo está pronto e verificado; o que
não existe é o agendamento. Consequência a não esquecer: o recorte envelhece a partir de 14/08/2026, e
**2026 é o ano mais afetado** — tem 11.096 acórdãos contra 18.577 em 2025, porque o ano está em curso. Toda
afirmação sobre jurisprudência recente carrega essa data de corte.

Retomar é uma linha, e a primeira execução recupera todo o intervalo — o diff é por registro, não por
janela de tempo:

```cron
30 6 * * * cd /home/senhor/teiu && ./teiu atualizar >> relatorios/atualizacao.log 2>&1
```

Até lá, `./teiu atualizar` continua disponível sob demanda. Os CSVs em `dados/` (1,97 GB) devem ser
preservados: são eles que reconstroem o banco do zero sem rebaixar nada.

**Caracteres por token e tempo de embedding em CPU** continuam sem medição — dependem do tokenizer do
modelo, que só é escolhido na Fase 2. A estimativa de 3,5 caracteres por token segue não verificada. O que
a Fase 1 entrega para essa conta é o denominador: **1.224.449 chunks**, mediana de 1.593 caracteres.

*(A caixa correspondente na Fase 0 está marcada, mas essa medição nunca aconteceu — ver o registro da
própria Fase 0 acima. Não mexi na marcação de uma fase fechada.)*

---

## Próximo passo

**Fase 2** — serviço local de embedding atrás de uma interface, embedding do corpus, busca híbrida
(`ts_rank_cd` sobre o `tsv` já pronto + cosseno no `pgvector`, fundidos por RRF), filtros e endpoints REST.
E a avaliação automática contra a Jurisprudência Selecionada ([D-011](DECISOES.md#d-011)), que é o que
fecha as duas decisões provisórias em aberto: o prefixo determinístico ([D-002](DECISOES.md#d-002)) e o
alvo de chunk ([D-019](DECISOES.md#d-019)).

Dimensionamento a considerar: 1,22 milhão de vetores de 768 dimensões são ~3,6 GB, mais o índice HNSW —
que precisa de `maintenance_work_mem` folgado para não construir em disco. Projeção de ~13 GB de banco ao
fim da Fase 2.

---

## Decisões suas ainda em aberto

Nenhuma bloqueia a Fase 2.

| Decisão | Bloqueia |
|---|---|
| Licença de uso dos dados abertos do TCU | Fase 6 (exportação redistribui conteúdo) |
| Postura sobre dados pessoais / LGPD | Fase 3 (busca pública sobre campos com nomes) |
| Conjunto de referência de ~30 teses classificadas | Fase 5 |
| Formato ABNT para acórdão de tribunal de contas | Fase 6 |

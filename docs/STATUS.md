# Status

*Atualizado em 15/08/2026.*

**Fase atual:** Fase 0 concluída. Próxima: Fase 1 (ingestão completa do recorte).

---

## Onde estamos

| Fase | Estado |
|---|---|
| 0 — Fundação e medição | ✅ concluída |
| 1 — Ingestão completa e modelo de dados | ⬜ próxima |
| 2 — Busca híbrida e API | ⬜ |
| 3 — Interface web | ⬜ |
| 4 — Linhas de entendimento (JUR05/06/08) | ⬜ |
| 5 — Validação de teses (JUR15) | ⬜ |
| 6 — Exportação e citação (JUR20/21) | ⬜ |

Detalhe de cada fase em [plano-desenvolvimento.md](plano-desenvolvimento.md).

---

## O que está funcionando

Ambiente de pé e reproduzível do zero por quatro comandos (ver [README](../README.md)):

- Postgres 16 com `pgvector`, `unaccent` e `pg_trgm`, na porta 5434.
- Configuração de busca textual `pt_unaccent` para português sem acentos.
- Migrações versionadas e idempotentes, com proteção contra edição de migração já aplicada.
- Leitura do manifesto do TCU, com o contorno do cache do CDN ([D-005](DECISOES.md)).
- Download com cache em disco e retomada por arquivo.
- Parsing do CSV pipe-delimitado, limpeza de HTML preservando parágrafos, carga via `COPY`.
- Relatório de medição (`./teiu medir`), salvo em `relatorios/`.

**Carregado no banco:** ano de **2024** — 21.654 acórdãos, 45.079 seções, 227 MB.
Desempenho: 43 segundos para carregar o ano (503 acórdãos/s), fora o download.

---

## Números medidos na Fase 0

O objetivo da fase era trocar estimativa por medição. Resultado:

| Métrica | Estimado antes | **Medido** |
|---|---:|---:|
| Acórdãos em 2024 | ~15.800 | **21.654** |
| Overhead de markup HTML | 21,9% (amostra de 14) | **18,0%** |
| Texto limpo / CSV bruto | 78,1% | **74,9%** |
| Mediana de caracteres por acórdão | 4.408 (amostra) | **1.401** |
| Razão média/mediana | 4,5× | **10,4×** |

A contagem de acórdãos que eu havia retirado por falta de base amostral agora tem chão: **53,9 acórdãos por
MB de CSV**, o que projeta **~101.000 acórdãos** no recorte de 2022+.

### Achado estrutural

O corpus é **bimodal**: 73% são "acórdãos de relação" — decisões curtas e padronizadas, sem relatório nem
voto — e apenas 27% são deliberações com fundamentação. As seções longas aparecem em 5.826 dos 21.654
registros. A maioria dos documentos cabe em um único chunk; uma minoria gera milhares (o maior de 2024 tem
2,5 milhões de caracteres). Detalhamento em [referencias-externas.md](referencias-externas.md) §1.1.

Isso já muda duas coisas do plano: a fronteira de chunking deve ser a seção nativa (como previsto), e a
derivação de linhas de entendimento na Fase 4 deve priorizar os 27% com `RELATORIO`/`VOTO` em vez do corpus
inteiro.

---

## O que a Fase 0 deixou pendente

**Caracteres por token e tempo de embedding em CPU** não foram medidos — dependem do tokenizer do modelo de
embedding, que só é escolhido na Fase 2. Até lá, a estimativa de 3,5 caracteres por token permanece não
verificada, e toda projeção de tokens carrega essa incerteza.

---

## Próximo passo

**Fase 1** — ingerir os quatro anos restantes do recorte (2022, 2023, 2025, 2026), implementar chunking com
offsets e o prefixo contextual determinístico, e montar o cron diário. O caminho já está validado ponta a
ponta em 2024; o que falta é volume e as duas peças novas.

Estimativa de espaço, projetando do que foi medido: ~1,1 GB de texto no Postgres para o recorte completo,
mais os embeddings da Fase 2 (~2 a 3 GB com índice). Cabe folgado numa instância modesta.

---

## Decisões suas ainda em aberto

Nenhuma bloqueia a Fase 1.

| Decisão | Bloqueia |
|---|---|
| Licença de uso dos dados abertos do TCU | Fase 6 (exportação redistribui conteúdo) |
| Postura sobre dados pessoais / LGPD | Fase 3 (busca pública sobre campos com nomes) |
| Conjunto de referência de ~30 teses classificadas | Fase 5 |
| Formato ABNT para acórdão de tribunal de contas | Fase 6 |

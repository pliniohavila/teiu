# Teiú

Plataforma de análise de jurisprudência com rastreabilidade total: toda assertiva vinculada a um acórdão
específico, com número do processo, relator, data da sessão, trecho literal e link permanente.

V1: **TCU**, acórdãos de **2022 em diante**, via API e interface web.

## Documentação

| Documento | Conteúdo |
|---|---|
| [docs/glossario.md](docs/glossario.md) | **Os termos do projeto em português comum** — leia primeiro se algum jargão travar |
| [docs/STATUS.md](docs/STATUS.md) | Estado atual — comece por aqui |
| [docs/plano-desenvolvimento.md](docs/plano-desenvolvimento.md) | Fases, modelo de dados, riscos |
| [docs/plano-fase-2.md](docs/plano-fase-2.md) | Detalhe da fase corrente: busca híbrida, avaliação e API |
| [docs/plano-fase-1.md](docs/plano-fase-1.md) | Fase 1, concluída: chunking, diff incremental, atualização |
| [docs/DECISOES.md](docs/DECISOES.md) | Decisões de projeto, com o porquê |
| [docs/referencias-externas.md](docs/referencias-externas.md) | Fontes de dados e documentação externa |
| [docs/analise-jurisprudencial.md](docs/analise-jurisprudencial.md) | Requisitos (JUR01–JUR21) |
| [docs/Notas.md](docs/Notas.md) | Escopo da V1 |

## Como rodar

Requisitos: Python 3.10+, Docker.

```bash
cp .env.example .env          # ajuste se necessário
docker-compose up -d          # Postgres 16 com pgvector

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

./teiu construir              # do zero ao recorte 2022+ carregado e chunkado
```

Ingestão, busca lexical e testes cabem nesses 54 MB de dependência. A **perna vetorial** é a exceção, e é
opt-in: `pip install -r requirements-ml.txt` traz PyTorch e `sentence-transformers` — ~3,5 GB na compilação
com CUDA, ~800 MB na de CPU. **Leia o comentário no topo do arquivo antes de instalar**: é ali que se
escolhe entre as duas, e escolher errado instala limpo e não enxerga a placa ([D-032](docs/DECISOES.md)).

`construir` é retomável: baixa o que falta, pula arquivo já concluído e chunka só o que entrou.

Os demais comandos:

| Comando | O que faz |
|---|---|
| `./teiu migrar` | aplica as migrações pendentes |
| `./teiu manifesto` | lê o manifesto do TCU e registra os arquivos |
| `./teiu ingerir --ano 2024` | baixa e carrega um ano só |
| `./teiu chunkar [--alvo 2400] [--refazer]` | gera chunks a partir das seções já carregadas |
| `./teiu atualizar` | relê o manifesto e reprocessa só o que mudou — é o que o cron chama |
| `./teiu verificar` | confere as invariantes do corpus; sai com código ≠ 0 se falhar |
| `./teiu medir` | relatório de medição |
| `./teiu avaliacao carregar` | baixa a Jurisprudência Selecionada, casa com o corpus e localiza o gold — o gabarito da Fase 2 ([D-028](docs/DECISOES.md)) |
| `./teiu avaliacao gold` | só a localização do trecho de ouro de cada tese ([D-029](docs/DECISOES.md)) |
| `./teiu avaliacao teto` | mede como limitar os candidatos da perna lexical ([D-030](docs/DECISOES.md)) |
| `./teiu lexemas [--recalcular]` | frequência de documento por lexema, que alimenta a seleção de termos |
| `./teiu buscar "texto" [--vetorial] [--de --ate --colegiado --relator --processo --tipo-processo --tribunal --secao]` | busca pela linha de comando, uma perna de cada vez — os filtros de JUR03/JUR04 entram **dentro** da perna ([D-036](docs/DECISOES.md)); ainda sem fusão |
| `./teiu buscar --colegiado Plenário --de 2026-07-01 [--apos DATA,uuid]` | sem consulta: lista os acórdãos do recorte por data, com paginação por keyset |
| `./teiu explicar` | `EXPLAIN ANALYZE` das combinações de filtro — qual amarração o planner prefere, o que o `iterative_scan` compra, e se vale desnormalizar ([D-036](docs/DECISOES.md)) |
| `./teiu avaliar --so-lexical` | recall e MRR contra as 2.423 teses do gabarito, com relatório carimbado — a régua da Fase 2 ([D-031](docs/DECISOES.md)) |
| `./teiu embedding aferir` | mede o serviço de embedding nesta máquina: velocidade, tokenização e `fp16` × `fp32` ([D-032](docs/DECISOES.md)) — precisa do `requirements-ml.txt` |
| `./teiu embeddar` | embedda o corpus e grava os vetores; retomável, e o `Ctrl-C` termina o lote corrente |
| `./teiu indexar` | cria o índice HNSW sobre os vetores, com a memória de manutenção elevada na sessão |
| `./teiu avaliar --so-vetorial [--contra ARQ]` | o mesmo relatório para a perna vetorial, pareado com execuções já gravadas |
| `./teiu avaliar --fundir [--ef-search 300,1000,exata]` | a fusão RRF das duas pernas: recupera tudo numa passada, grava o material da varredura e varre pesos e `k` sobre as listas recuperadas ([D-034](docs/DECISOES.md)) |
| `./teiu avaliar --varrer ARQ` | revarre um material gravado com outra grade de pesos, sem tocar no banco |

A atualização automática está **suspensa por decisão** ([D-026](docs/DECISOES.md)): o corpus está congelado
na publicação do TCU de 14/08/2026 e `./teiu atualizar` roda sob demanda. Para retomar o ciclo diário, sem
daemon nem orquestrador:

```cron
30 6 * * * cd /caminho/para/teiu && ./teiu atualizar >> relatorios/atualizacao.log 2>&1
```

Os CSVs baixados ficam em `dados/` e os relatórios em `relatorios/`; ambos fora do versionamento.

## Testes

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Os testes de chunking, prefixo e limpeza são funções puras e rodam sem banco. Os do diff incremental usam o
Postgres de verdade, num `arquivo_origem` sintético, e pulam se o banco não estiver de pé.

O wrapper `./teiu` usa o interpretador de `.venv` e põe `src/` no `PYTHONPATH`; não é preciso ativar o
virtualenv. Ver [D-017](docs/DECISOES.md).

## Estrutura

```
migrations/       SQL versionado, aplicado em ordem por `./teiu migrar`
tests/            pytest; puro por padrão, banco só no teste de diff
src/teiu/
  config.py       configuração por variáveis de ambiente
  db.py           conexão e runner de migrações
  manifesto.py    leitura do manifesto de arquivos do TCU
  download.py     download com cache em disco
  limpeza.py      remoção de HTML preservando parágrafos
  ingestao.py     parsing do CSV e carga incremental por hash
  chunking.py     divisão da seção em chunks, com offsets exatos
  prefixo.py      prefixo contextual determinístico
  indexacao.py    chunking como transformação banco→banco
  atualizacao.py  política de atualização diária e trava de execução
  verificacao.py  conferência das invariantes do corpus
  medicao.py      relatório de medição
  avaliacao.py    carga do gabarito da Fase 2 (Jurisprudência Selecionada)
  gold.py         localização do trecho de ouro de cada tese
  busca_lexical.py  seleção de termos por raridade e a busca full-text
  busca_vetorial.py a perna vetorial: os k vizinhos mais próximos no pgvector
  fusao.py        a fusão RRF e o material da varredura de pesos — funções puras
  embedding.py    o serviço de embedding: prefixo de tarefa, GPU e fp16
  avaliar.py      a avaliação contra o gabarito — a régua da Fase 2
  metricas.py     recall, MRR, percentis — funções puras
  cli.py          linha de comando
```

## Consumo dos dados do TCU

A ingestão lê o manifesto oficial e baixa somente os arquivos ali listados — nunca varre o site. As
requisições se identificam com um `User-Agent` próprio. Ver
[docs/referencias-externas.md §1.4](docs/referencias-externas.md) e
[D-006](docs/DECISOES.md) / [D-015](docs/DECISOES.md).

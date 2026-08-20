# Teiú

Plataforma de análise de jurisprudência com rastreabilidade total: toda assertiva vinculada a um acórdão
específico, com número do processo, relator, data da sessão, trecho literal e link permanente.

V1: **TCU**, acórdãos de **2022 em diante**, via API e interface web.

```bash
./teiu servir        # a interface em http://127.0.0.1:8000/ e a API na mesma porta
```

## Documentação

| Documento | Conteúdo |
|---|---|
| [docs/glossario.md](docs/glossario.md) | **Os termos do projeto em português comum** — leia primeiro se algum jargão travar |
| [docs/STATUS.md](docs/STATUS.md) | Estado atual — comece por aqui |
| [docs/plano-desenvolvimento.md](docs/plano-desenvolvimento.md) | Fases, modelo de dados, riscos |
| [docs/plano-fase-3.md](docs/plano-fase-3.md) | Detalhe da fase corrente: a interface web |
| [docs/plano-fase-2.md](docs/plano-fase-2.md) | Fase 2, concluída: busca híbrida, avaliação e API |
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

Ingestão, busca lexical e testes cabem nesses 54 MB de dependência. Os outros dois grupos são opt-in, cada
um num arquivo:

* **a perna vetorial** — `pip install -r requirements-ml.txt` traz PyTorch e `sentence-transformers`, ~3,5 GB
  na compilação com CUDA e ~800 MB na de CPU. **Leia o comentário no topo do arquivo antes de instalar**: é
  ali que se escolhe entre as duas, e escolher errado instala limpo e não enxerga a placa
  ([D-032](docs/DECISOES.md));
* **a API e a interface** — `pip install -r requirements-api.txt` traz FastAPI, uvicorn e Jinja2, ~21 MB.
  Sobem sem o grupo acima: respondem com a perna lexical sozinha e declaram isso em `/saude` e em todo
  resultado ([D-037](docs/DECISOES.md)). Sem etapa de build: nada de npm, nada de bundler.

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
| `./teiu buscar "texto" [--de --ate --colegiado --relator --processo --tipo-processo --tribunal --secao] [--pagina N]` | a busca híbrida pela linha de comando — a **mesma** que a API serve, com a posição de cada perna ao lado do escore de RRF. Os filtros de JUR03/JUR04 entram **dentro** de cada perna ([D-036](docs/DECISOES.md)) |
| `./teiu buscar "texto" --vetorial \| --so-lexical \| --sem-vetorial` | uma perna de cada vez, para depurar; `--so-lexical` é a régua de [D-031](docs/DECISOES.md) e não carrega o modelo |
| `./teiu buscar --colegiado Plenário --de 2026-07-01 [--apos DATA,uuid]` | sem consulta: lista os acórdãos do recorte por data, com paginação por keyset |
| `./teiu explicar` | `EXPLAIN ANALYZE` das combinações de filtro — qual amarração o planner prefere, o que o `iterative_scan` compra, e se vale desnormalizar ([D-036](docs/DECISOES.md)) |
| `./teiu avaliar --so-lexical` | recall e MRR contra as 2.423 teses do gabarito, com relatório carimbado — a régua da Fase 2 ([D-031](docs/DECISOES.md)) |
| `./teiu embedding aferir` | mede o serviço de embedding nesta máquina: velocidade, tokenização e `fp16` × `fp32` ([D-032](docs/DECISOES.md)) — precisa do `requirements-ml.txt` |
| `./teiu embeddar` | embedda o corpus e grava os vetores; retomável, e o `Ctrl-C` termina o lote corrente |
| `./teiu indexar` | cria o índice HNSW sobre os vetores, com a memória de manutenção elevada na sessão |
| `./teiu avaliar --so-vetorial [--contra ARQ]` | o mesmo relatório para a perna vetorial, pareado com execuções já gravadas |
| `./teiu avaliar --fundir [--ef-search 300,1000,exata]` | a fusão RRF das duas pernas: recupera tudo numa passada, grava o material da varredura e varre pesos e `k` sobre as listas recuperadas ([D-034](docs/DECISOES.md)) |
| `./teiu avaliar --varrer ARQ [--ler 200]` | revarre um material gravado com outra grade de pesos, sem tocar no banco; `--ler` funde só os N primeiros trechos de cada perna, que é como se mede o que a API entrega |
| `./teiu servir [--porta 8000] [--sem-vetorial] [--so-api]` | sobe **a interface e a API** no mesmo processo ([D-037](docs/DECISOES.md), [D-038](docs/DECISOES.md)) — precisa do `requirements-api.txt`. `--so-api` deixa a interface de fora |
| `./teiu servir --aferir [--url http://…] [--html]` | não sobe nada: mede a latência do caminho servido em cinco cenários, em processo ou por HTTP, e escreve o relatório. `--html` mede a página lado a lado com o JSON |

A atualização automática está **suspensa por decisão** ([D-026](docs/DECISOES.md)): o corpus está congelado
na publicação do TCU de 14/08/2026 e `./teiu atualizar` roda sob demanda. Para retomar o ciclo diário, sem
daemon nem orquestrador:

```cron
30 6 * * * cd /caminho/para/teiu && ./teiu atualizar >> relatorios/atualizacao.log 2>&1
```

Os CSVs baixados ficam em `dados/` e os relatórios em `relatorios/`; ambos fora do versionamento.

## A interface

```bash
.venv/bin/pip install -r requirements-api.txt
./teiu servir                                   # http://127.0.0.1:8000/
```

Uma caixa de busca, os sete filtros de JUR03/JUR04 e a leitura do inteiro teor. O que ela faz que uma tela
de busca comum não faz, e por que ([D-038](docs/DECISOES.md)):

* **o destaque sai do mesmo analisador que casou** — `ts_headline` com a `tsquery` que a perna lexical
  montou. Buscar "sobrepreço" marca `sobrepreços` e `Sobrepreço` porque foi o radical que casou, e é ele
  que a fusão ordenou. Um destaque por substring estaria mentindo sobre o motivo do resultado;
* **procedência e destaque são frases separadas.** Cada resultado diz de qual perna veio e em que posição,
  e diz à parte se algum termo casa no trecho — porque as duas coisas não são a mesma, e a tela não pode
  fingir que são;
* **o inteiro teor abre em janela**, com o trecho localizado dentro dela e o tamanho da seção escrito
  antes do clique. A maior seção do corpus tem 2.151.868 caracteres, e um em cada cinco trechos vive numa
  acima de 100 KB;
* **o que falta é dito.** Os 185 acórdãos sem número de processo aparecem com "sem link permanente", e não
  com um link que abre uma página de erro do TCU;
* **funciona sem JavaScript.** Buscar, filtrar, paginar e ler são navegações comuns, com URL própria e
  compartilhável. O HTMX entra em dois lugares — o indicador durante a espera e a ampliação da janela de
  leitura — e nada depende dele.

A interface nasce em `127.0.0.1` e serve `robots.txt` com `Disallow: /`. Expor na rede depende da decisão
de LGPD, que continua aberta — ver [plano-fase-3.md §12](docs/plano-fase-3.md).

## A API

Rotas documentadas em `/docs` pelo OpenAPI que o FastAPI gera:

| Rota | O que devolve |
|---|---|
| `GET /busca?q=…` | a busca híbrida: as duas pernas, fundidas por RRF, com os sete filtros e a paginação |
| `GET /busca?colegiado=…&de=…` | **sem `q`**: a listagem de acórdãos por data, com paginação por keyset (`apos`) |
| `GET /acordaos/{id}` | metadados do acórdão e a lista de seções, com quantos chunks cada uma tem |
| `GET /acordaos/{id}/secoes/{secao}` | o inteiro teor da seção e as fronteiras de todos os chunks dela |
| `GET /acordaos/{id}/secoes/{secao}?de_char=&ate_char=` | uma **janela** da seção, com `n_chars` e as fronteiras dos chunks que ela cruza |
| `GET /vocabulario` | os valores possíveis de cada filtro fechado, com a contagem de cada um |
| `GET /saude` | banco, modelo carregado, versão de chunking ativa, cobertura de embeddings e os problemas |

Filtros de `/busca`, todos combináveis entre si e com a consulta: `de`, `ate`, `colegiado`, `relator`,
`processo`, `tipo_processo`, `tribunal`, `secao`. Paginação: `pagina`, `tamanho` e `recuperados`.
`destaque=1` acrescenta a cada item o trecho com os termos marcados.

A interface e a API leem a query string pelo **mesmo** código (`web/parametros.py`) e chamam a mesma
`busca.hibrida`: uma diferença entre as duas é erro de importação, não descoberta em uso.

Três coisas que a resposta declara e que não são detalhe:

* **a âncora completa de JUR07 em todo item**, em campos e não em texto pronto — número, ano, colegiado,
  relator, data da sessão, processo, link permanente, seção e os offsets exatos do trecho dentro dela;
* **a posição de cada perna**, em `escore.lexico` e `escore.vetorial`. É o que responde "por que este
  resultado apareceu", e `null` numa delas quer dizer que aquela perna não trouxe este chunk;
* **o limite da paginação**, em `recuperados`, `teto` e `no_teto`. A busca híbrida pagina **dentro** do
  conjunto que as pernas trouxeram, e não sobre o corpus — com RRF o escore não é uma ordem estável sobre
  o corpus inteiro ([D-037](docs/DECISOES.md)).

Sem o `requirements-ml.txt` a API sobe assim mesmo: responde com a perna lexical sozinha, põe um `aviso` na
resposta e lista o problema em `/saude`. É pior ranking, não indisponibilidade.

## Testes

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Os testes de chunking, prefixo e limpeza são funções puras e rodam sem banco. Os do diff incremental usam o
Postgres de verdade, num `arquivo_origem` sintético, e pulam se o banco não estiver de pé.

O wrapper `./teiu` usa o interpretador de `.venv` e põe `src/` no `PYTHONPATH`; não é preciso ativar o
virtualenv. Ver [D-017](docs/DECISOES.md).

## Levar o banco para outra máquina

Os embeddings são linhas de tabela, não estado de máquina: dá para mudar o corpus inteiro de computador sem
repetir a hora e vinte de placa. O caminho oficial é o dump ([D-038](docs/DECISOES.md)).

```bash
# na máquina que tem o banco — não precisa parar nada, leva ~7 min
./scripts/exportar-banco.sh                    # dumps/teiu-AAAAMMDD-HHMM.dump + .sha256

# na outra, com o repositório no mesmo commit e o dump copiado para a pasta
docker compose up -d
./scripts/importar-banco.sh                    # acha o .dump em dumps/ ou na raiz
./teiu verificar
```

São **2,89 GB** de dump contra 9.570 MB de banco, porque o dump carrega o dado e não os ~2,1 GB de índice —
reconstruídos na importação, que por isso é a metade lenta: **12 min 51 s** medidos aqui, contra 5 a 7 min do
export. O import confere o `sha256`, exige pgvector 0.8+, e **recusa** banco de destino com tabelas, a não ser
que se peça `--limpar`.

O caminho inteiro foi verificado num banco de rascunho no mesmo contêiner: as contagens saem idênticas
(102.303 acórdãos, 1.224.449 chunks, 1.195.698 vetores, 1.235.169 lexemas, 1 índice HNSW), as **19
invariantes** de `./teiu verificar` passam e a busca híbrida responde com as duas pernas.

Três coisas precisam bater do outro lado, e nenhuma delas é a GPU:

* **a extensão** — pgvector 0.8+, que é o que a imagem `pgvector/pgvector:pg16` do `docker-compose.yml`
  entrega. `halfvec` exige 0.7+ e o `iterative_scan` de [D-036](docs/DECISOES.md) exige 0.8;
* **o modelo** — os vetores guardados são de `intfloat/multilingual-e5-small`, 384 dimensões, com prefixo
  contextual. Consultar com outro modelo não dá erro: dá resultado ruim. As migrações 006/007 travam a
  mistura no banco e `./teiu verificar` a reprova;
* **o commit** — `db.migrar` compara o sha256 de cada arquivo de `migrations/` com o gravado em
  `schema_migracoes`, que viaja no dump. Repositório editado do outro lado, migração recusada.

Em consulta, a placa não faz falta: o que roda é o embedding da pergunta, 23 ms, e `TEIU_DISPOSITIVO=auto`
cai para a CPU sozinho ([D-032](docs/DECISOES.md)).

**A alternativa é copiar o volume `teiu_pgdata`** (11,5 GB), com `docker compose stop postgres` antes e um
contêiner descartável montando o volume num tar. Não reconstrói índice nenhum, e em troca exige a mesma
versão maior do Postgres, a mesma arquitetura e a mesma imagem nas duas pontas. Não há script para ela.

## Estrutura

```
migrations/       SQL versionado, aplicado em ordem por `./teiu migrar`
scripts/          exportar-banco.sh e importar-banco.sh — o banco de uma máquina para outra (D-038)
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
  filtros.py      os sete filtros de JUR03/JUR04, num lugar só, e a listagem sem consulta
  busca.py        a busca híbrida servível: as duas pernas, a fusão e a página de P-10
  api.py          os endpoints de JSON sobre FastAPI
  web/            a interface: parametros (a query string, uma leitura só),
                  apresentacao (as decisões de tela, puras), paginas (as rotas
                  HTML), templates/ e estatico/
  latencia.py     a latência do caminho servido, em processo e por HTTP
  explicacao.py   a matriz de EXPLAIN ANALYZE dos filtros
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

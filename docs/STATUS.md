# Status

> Snapshot do momento, não histórico. Sobrescrito a cada "atualizar status".
> Detalhe de fase concluída vive no plano da fase, não aqui.
> Histórico de levas anteriores a "Onde parou": `git log`, [DECISOES.md](DECISOES.md).

**Última atualização:** 2026-08-19 22:25
**Commit:** 53ce0c0 — Fase 3 etapa 5: a fase fecha

## Onde parou

**A Fase 3 está fechada: existe interface, e ela não pede que ninguém fale HTTP.** `./teiu servir` sobe a
tela em `/` e a API nas rotas de sempre, no mesmo processo. Pacote
[`src/teiu/web/`](../src/teiu/web/) — `parametros` (a query string, uma leitura só),
`apresentacao` (as decisões de tela, puras), `paginas` (as rotas HTML), `templates/` e `estatico/`.
Plano em [plano-fase-3.md](plano-fase-3.md), decisão em [D-039](DECISOES.md), números em
[§15 do plano da fase](plano-fase-3.md).

**Três medições escritas antes de decidir mudaram o plano, e uma delas derrubou um desenho da Fase 2.**

| | o que se media | o que mudou |
|---|---|---|
| o inteiro teor | a seção que contém um **trecho sorteado**: p50 33 KB, p90 **190 KB**, máx **2,1 MB**; 20,6% acima de 100 KB | §10 da Fase 2 previa "recebe o texto inteiro e pinta o offset em cima". Não sobrevive: virou **janela** (P-4) |
| o agrupamento | 40 buscas reais: **16 acórdãos distintos em 20 itens**, de mediana | P-6 da Fase 2 adiou para "a apresentação". A apresentação **não agrupa** — marca a repetição (P-5) |
| a espera | **p50 3,46 s, p95 7,70 s, máx 21,88 s** sobre enunciados do gabarito | pior que os 2,80 s da etapa 10. É o risco nº 1 da fase, e não é de interface |

**A janela do inteiro teor, medida no pior caso do corpus** — a seção de 2.151.868 caracteres com 1.639
trechos: **9.542 B contra 2.217.723 B**. Duzentas e trinta e duas vezes. E o corte não é do banco, que
entrega os 2,1 MB em 66 ms: é da rede e do navegador.

**A mesma etapa achou um segundo caso do mesmo erro, e a Fase 2 o tinha escrito ao contrário.** "Mandar as
fronteiras de todos os chunks custa alguns inteiros" está certo por chunk e **errado por seção**: naquela,
os 1.639 pesavam **190 KB de JSON contra 41 KB de texto**. Podada para a janela, a requisição caiu de
220.097 B para 45.947 B. É o modo de falha que a Fase 2 já encontrara duas vezes — o `k` do RRF na etapa 8,
o `iterative_scan` na 9: escolha certa no eixo em que foi medida, nunca medida no eixo em que passou a doer.

**O destaque sai do mesmo analisador que casou**, e a razão está numa contagem. Na busca "sobrepreço em
contrato de obra pública", as 144 marcas de uma página são 122 `sobrepreço`, 13 `Sobrepreço`, 8
`sobrepreços` e 1 `Sobrepreços`: **22 delas um destaque por substring não pegaria.** O que casou foi o
radical, e é ele que a fusão ordenou. `HighlightAll` não é detalhe de configuração — sem ele o
`ts_headline` devolve fragmentos com elisão e o texto na tela deixa de ser
`secao.texto[char_inicio:char_fim]`. Conferido em 300 chunks: 300 voltam ao literal.

**A medição da etapa 4 errou primeiro, e o erro é o achado dela.** Rodando a rodada de JSON inteira e
depois a de HTML sobre as mesmas consultas, **o HTML apareceu mais rápido que o JSON em quatro dos cinco
cenários, até 2×**. Renderizar não pode ser mais barato do que não renderizar: a segunda rodada media o
`shared_buffers` cheio pela primeira. Mesmo piso de ruído da etapa 9 da Fase 2, mesmo remédio — **alternar
a ordem consulta a consulta**. A função sequencial foi **apagada**, não mantida ao lado. Com a ordem
alternada, a página sai entre 2 e 149 ms mais rápida que o JSON da mesma consulta: impossível como fato,
útil como cota — o render mais o `ts_headline` custam menos do que a medição resolve. O que **é**
mensurável é o tamanho: **68 KB contra 46 KB** pelos mesmos 20 resultados.

**Os 315 testes passam** (34 novos) e as **19 invariantes** também — a nova confere que o destaque não
altera o texto: amostra de 2.000 chunks em 1,41 s, zero divergências, e **200 de 200 acusadas** se
`HighlightAll` virar `MaxFragments`, que é a prova de que a checagem não é vazia.

**O que a fase não faz.** Não conserta a perna lexical, que continua com 78% da latência desde
[D-037](DECISOES.md) — o que ela faz é **declarar** a espera: a tela diz o que está fazendo, diz quanto
costuma levar, e põe o tempo de cada perna no rodapé de toda busca. Não expõe nada: nasce em `127.0.0.1`,
serve `robots.txt` com `Disallow: /`, e é a decisão de **LGPD** que libera o `--host`. E não tem etapa de
build — sem npm, sem bundler; o HTMX está vendorizado e nada depende dele.

## Onde parou (leva anterior, 2026-08-19 20:35)

**Etapa 10 da Fase 2 concluída — a busca é servida por HTTP, e a fase tem número de entrega.** Módulos
[`busca.py`](../src/teiu/busca.py) (a híbrida servível), [`api.py`](../src/teiu/api.py) (os quatro endpoints
de §10) e [`latencia.py`](../src/teiu/latencia.py), os comandos `./teiu servir` e `./teiu servir --aferir`, e
o `--ler` de `./teiu avaliar --varrer`. Decisão em [D-037](DECISOES.md), números em
[§18 do plano da fase](plano-fase-2.md). **A Fase 2 está fechada.**

**O número da entrega**, numa passada única sobre as 2.423 teses, na configuração adotada:

| | r@1 | **r@20** | **MRR** | **nDCG@10** | r@20 trecho |
|---|---:|---:|---:|---:|---:|
| **a fusão, lida a 300 — a régua da avaliação** | **21,1%** | **53,8%** | **0,299** | **0,330** | **36,0%** |
| **a mesma, lida a 200 — o que a API entrega (P-10)** | 21,0% | 53,3% | 0,297 | 0,326 | 35,0% |
| a perna lexical — a régua de [D-031](DECISOES.md) | 6,1% | 39,7% | 0,137 | 0,163 | 19,6% |
| a perna vetorial, `ef_search` 1000 | 18,6% | 46,8% | 0,257 | 0,285 | 29,5% |

McNemar contra a fusão: a lexical perde 437 e ganha 96 (z = 14,8); a vetorial perde 248 e ganha 79 (z = 9,3).
**A paginação de P-10 custa meio ponto de recall@20**, e a conta sai sem uma segunda passada de banco — as
pernas ordenam antes de cortar, então truncar a 200 é exato e não aproximado.

**A latência é a parte desconfortável, e ela é o achado da etapa: 2,80 s de p50 contra o orçamento de 300 ms
de P-5.** Nove vezes. E o alvo não é nenhuma das peças que a fase acrescentou:

| | p50 | lexical | vetorial | embeddar | conectar | montagem | HTTP |
|---|---:|---:|---:|---:|---:|---:|---:|
| sem filtro | **2,80 s** | **2,18 s (78%)** | 0,49 s | 23 ms | 7 ms | 26 ms | 13 ms |
| relator num ano | **0,55 s** | 0,12 s | 0,38 s | 22 ms | 7 ms | 10 ms | 12 ms |

**O filtro acelera, e isso inverte a previsão que a etapa 9 tinha deixado por escrito.** §18 anotou "relator
num ano" e "colegiado num ano" como os dois piores casos da perna vetorial, com a frase "são o primeiro lugar
a olhar se o p95 da etapa 10 decepcionar". Olhou-se: são os dois **melhores** casos da requisição inteira. A
observação continua certa sobre o que media — o filtro custa à perna vetorial — e erra como previsão, porque
o filtro encolhe a lexical muito mais do que cobra da vetorial. **Medir uma perna não prediz a requisição.**

**A página 5 custa o mesmo que a página 1** (2,57 s contra 2,80 s, diferença dentro do ruído). É a promessa
de P-10 medida. **FastAPI, JSON e socket custam 13 ms** — 0,5% da requisição, constantes nos cinco cenários.

**Os 40 ms da perna vetorial da avaliação não existem no caminho servido, e o fator foi isolado um por vez:**

| | mediana |
|---|---:|
| uma conexão reusada, vetorial sozinha — **o que a avaliação faz** | **40 ms** |
| conexão nova por consulta, vetorial sozinha | **230 ms** |
| uma conexão, com a perna lexical rodando no meio | **1.488 ms** |

A perna lexical varre 22 mil candidatos e despeja o HNSW dos 128 MB de `shared_buffers` antes de a vetorial
pedir por ele. **É a evidência mais forte que o projeto já teve para a 1ª alavanca de §14.1**, e a etapa 9
tinha escrito que o gatilho continuava não disparado — porque ela media latência de filtro, não de requisição.

**Três defeitos achados, e nenhum dos três dava erro.** `busca_vetorial.EF_SEARCH` continuou em **100** desde
a etapa 6 enquanto a fase adotava 1000: toda avaliação passava o valor na linha de comando, e o caminho
servido não passa — ele usava o padrão, e o padrão entregava uma perna vetorial pior do que a medida. Mesmo
modo de falha do `k` do RRF na etapa 8. `no_teto` comparava a **união** das duas pernas com o teto de **uma**,
e a união vai até o dobro. E dois relatórios no mesmo minuto se sobrescreviam em silêncio — `--varrer --ler
200` apagou o relatório da rodada de 39 minutos que o produziu; o `.csv` sobreviveu por ter outro sufixo, e foi
por isso que deu para reconstruir.

**Os 281 testes passam** (36 novos) e as **18 invariantes** também — a nova é a nº 1 de §13, a primeira
checagem de `./teiu verificar` que não é uma consulta: ela roda três buscas de verdade e confere cada trecho
devolvido contra a fatia que o banco diz. Consulta que não devolve nada conta como divergência, porque um
zero de "nada foi conferido" é indistinguível de um zero de "tudo passou".

**O que a etapa não faz.** Não mexe na perna lexical, que é o gargalo que ela mediu — isso é trabalho com
tamanho conhecido e sem etapa marcada. Não põe pool de conexões: a alavanca vale 190 ms por requisição e a
requisição custa 2,80 s, então ela espera a lexical sair da frente. E não mede o que JUR02 entrega a uma
pessoa: as consultas continuam sendo enunciados do gabarito, e isso vale para a latência como sempre valeu
para o recall.

## Onde parou (leva anterior, 2026-08-19 18:20)

**Etapa 9 da Fase 2 concluída — os filtros de §9 entram dentro de cada perna, e as três frases que P-7
deixou em suspenso estão respondidas com número.** Módulo [`filtros.py`](../src/teiu/filtros.py),
[`explicacao.py`](../src/teiu/explicacao.py), os sete filtros em `./teiu buscar`, o caminho **sem consulta**
com keyset de verdade, e o comando novo `./teiu explicar`, que refaz a matriz inteira em **1,3 min**.
Decisão em [D-036](DECISOES.md), números em [§18 do plano da fase](plano-fase-2.md).

**As três perguntas de P-7:**

| pergunta | resposta |
|---|---|
| qual amarração — `IN`, `EXISTS` ou `JOIN` | **nenhuma ganha**: a diferença entre elas é menor que o ruído da própria rodada. Fica `semi`, que é a que P-7 escreveu |
| quando ignorar os índices compensa | **o planner decide sozinho e decide certo** — em "um processo" ele larga o GIN *e* o HNSW e varre os 442 chunks do conjunto |
| vale desnormalizar `data_sessao`/`colegiado` | **não**: a subárvore de `acordaos` custa **4,2%** do plano contra o gatilho de 20% |

**O erro que P-7 nomeia tem tamanho medido, e o tamanho é a página vazia.** Filtrar depois do `LIMIT 20`
perde resultado em **todas** as consultas de **todos** os cenários com junção — "colegiado num ano" devolve
1 de 20 na lexical e 0 de 20 na vetorial. Quanto mais específico o pedido, mais vazia a resposta.

**Dois achados que não estavam sendo procurados.**

O primeiro: **`hnsw.iterative_scan` não é detalhe de configuração.** Em "colegiado num ano" — o ponto em que
o HNSW ainda é usado *e* o filtro já morde — `off` devolve **2 dos 20** vizinhos; `relaxed_order` devolve
20 e cobra 6,6 ms contra 3,0 ms. Esse cenário **não estava na primeira escada**: os degraus vizinhos não o
mostram, porque num o planner larga o índice e no outro o filtro é largo demais. Mesmo modo de falha que a
etapa 8 encontrou no `k` do RRF — ótimo local no eixo que ficou fixo.

O segundo mudou **como o veredito é apurado**. O bloco A com `semi` e o bloco C com `relaxed_order` são a
mesma consulta com a mesma configuração, e comparar as duas mede o piso de ruído de graça: as contagens de
bloco batem **na unidade** (52.374 contra 52.374) e o tempo varia até **2,9×**. O trabalho é idêntico; o que
muda é quanto dele estava em `shared_buffers`. Consequência prática: das duas contas do bloco D, só uma
decide. A fatia do plano é razão *dentro de uma execução* e deu 3,6%, 4,3% e 4,2% em três rodadas; a
diferença do par de mesma seletividade é subtração de duas medidas de tempo e deu 5,1%, **18,9%** e 7,5% —
encostando no gatilho numa delas. `veredito_desnormalizar` passou a exigir que o par esteja acima do piso de
ruído antes de contar, senão o mesmo comando trocaria de lado entre duas execuções.

**Os 245 testes passam** (24 novos, entre eles a regressão de um erro real: casar por prefixo de nome de
índice fazia `acordao_chunks_pkey` pontuar como tempo de `acordaos`, e o veredito da desnormalização sairia
invertido *com aparência de medição*). As **17 invariantes** continuam passando.

**O que a etapa não faz.** Não muda a fusão: os filtros estão nas duas pernas e `fusao.fundir` continua
recebendo listas prontas, que é o desenho de P-6. A fusão com filtro é da etapa 10, junto com a API — e não
há nada a inventar ali, porque cada perna já devolve a lista filtrada.

## Onde parou (leva anterior, 2026-08-19 17:34)

**Limpeza dos experimentos perdedores da etapa 8 — o banco voltou de 28 GB para 9.568 MB, e é esse banco
que a etapa 9 vai medir.** Não é etapa: é a pendência que a etapa 8 deixou acionável, executada antes da
etapa 9 porque ela mede latência com `EXPLAIN ANALYZE`, e um banco inflado por experimento que já respondeu
à pergunta dele corromperia exatamente essa medida.

| o que saiu | quanto | como | tempo |
|---|---:|---|---:|
| 768 dimensões (braço A) | 1.195.698 vetores + índice de 2.329 MB | `DROP INDEX` e `TRUNCATE` | 0,1 s |
| sem prefixo (braço C) | 1.195.698 vetores + índice de 1.253 MB | `DROP INDEX` e `DELETE … com_prefixo = false` | 15 s |
| chunking de 1.200 (braço B) | 2.038.602 chunks, **2.009.851 vetores em cascata** e índice de 2.233 MB | `DROP INDEX` e `indexacao.apagar_versao` | 2 min 39 s |
| `lexema_df` do alvo 1.200 | 1.235.169 lexemas | `DELETE … versao_pipeline` | 1,6 s |

| | antes | depois |
|---|---:|---:|
| banco | 28 GB | **9.568 MB** |
| `acordao_chunks` | 13 GB | 5.896 MB |
| `chunk_embeddings_384` | 8.957 MB | 2.446 MB |
| índices HNSW vivos | 4 — 7.146 MB | **1 — 1.331 MB** |

**O comando que a pendência prescrevia estava errado, e essa é a única correção da leva.**
`./teiu chunkar --refazer --alvo 1200` apaga **e reconstrói** — refazer é o nome certo para o que ele faz,
e não era isso que a limpeza queria. Descartar é só a primeira metade, e ela já existia como
`indexacao.apagar_versao`, cuja docstring prevê exatamente este uso ("para descartar a estratégia perdedora
depois de uma comparação"). Não há caminho de CLI para chamá-la sozinha; fica anotado nas pendências.

**O `VACUUM FULL` é onde o espaço voltou para o disco, e custou 10 min 49 s** — 8 min 22 s em
`chunk_embeddings_384`, que reconstrói o HNSW junto, e 3 min 15 s em `acordao_chunks`. Rodou com
`maintenance_work_mem` de 2 GB e **zero workers**, porque a construção paralela aloca a memória inteira no
`/dev/shm` do contêiner ([D-033](DECISOES.md)) e aqui não havia nada a ganhar correndo esse risco. De
quebra ele compactou bloat anterior à etapa 8: `acordao_chunks` fechou em **5.896 MB**, abaixo dos 6.890 MB
que a versão única ocupava antes de o braço B existir.

**Nada do que a etapa 8 mediu depende do que foi apagado — conferido, não suposto.** Os quatro materiais de
fusão foram validados linha a linha **antes** de qualquer `DELETE` (2.423 registros cada, JSON íntegro), e
revarrer o do braço A (`fase2-fusao-20260818-1851.jsonl`) **depois** devolveu MRR 0,278, nDCG@10 0,307 e
recall@20 de 50,7% — os mesmos números da tabela da leva anterior — em **4,3 s**, sem um único vetor de 768
dimensões no banco. É a demonstração de que o material da etapa 7 faz o que foi inventado para fazer.

`./teiu verificar` passa nas **17 invariantes** agora com uma versão de chunking e uma variante de embedding
vivas, os **221 testes** continuam passando, e a perna vetorial responde.

**O que a limpeza não faz: isolar a hipótese do page cache.** Os ~18,7 GB que saíram eram experimento; os
2,4 GB de vetor e 1,3 GB de índice que sobraram são a configuração adotada — e são justamente eles os
suspeitos de terem levado a perna lexical de 0,24 s (etapa 4) para 0,82 s (etapa 7). O banco voltou ao
tamanho que tinha **na etapa 7**, não ao da etapa 4. Testar a hipótese exigiria medir sem os vetores
adotados, e isso não está na mesa.

## Onde parou (leva anterior, 2026-08-19 16:45)

**Etapa 8 da Fase 2 concluída — os três braços perderam ou empataram, e a configuração da fase fica como
estava, menos um número.** Migrações [`006_embedding_variante.sql`](../migrations/006_embedding_variante.sql)
e [`007_indice_por_variante.sql`](../migrations/007_indice_por_variante.sql), `embedding.Variante`, o
comando `./teiu chunkar --simular` e o `--contra` de `./teiu avaliar`. A decisão está em
[D-035](DECISOES.md), e os números em [§18 do plano da fase](plano-fase-2.md).

**O desenho foi um fator por vez contra a mesma linha de base** — não fatorial, porque cada braço custa de
2 a 4 h e as três perguntas eram independentes. Tudo em `k` 200, sobre as mesmas 2.423 teses:

| configuração | r@1 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | McNemar contra a base |
|---|---:|---:|---:|---:|---:|---|
| **A base — 384 dim, alvo 1.800, com prefixo** | **21,1%** | 53,8% | **0,299** | 0,329 | **35,5%** | — |
| A · 768 dimensões | 19,9% | 50,7% | 0,278 | 0,307 | 31,8% | **212/136, z = −4,1** · perde |
| C · sem prefixo contextual | 19,2% | 49,8% | 0,277 | 0,307 | 31,4% | **230/132, z = −5,2** · perde |
| B · alvo de chunk 1.200 | 20,8% | **54,4%** | **0,299** | **0,331** | 29,8% | 178/165, z = 0,7 · **empate** |

**P-1 fecha por qualidade, e a conta de custo não chega a ser feita.** As 768 dimensões perdem, e **não é o
índice**: comparando as duas buscas *exatas*, com o HNSW fora da jogada dos dois lados, são 43,7% contra
48,5% de recall@20. O modelo maior **traz menos** — "em qualquer posição lida" dá 66,6% contra 71,5%. As
2,5× de placa (3 h 23 contra 1 h 21) e 2,2× de espaço viraram irrelevantes, e `e5-large` sai junto: não é
decepção do menor, é ausência de gradiente na família.

**O prefixo de [D-002](DECISOES.md) se paga, e o mecanismo apareceu numa coluna que ninguém tinha olhado.**
Sem prefixo a perna vetorial devolve **250 acórdãos distintos** nos 300 trechos lidos, contra 185 com — o
prefixo é texto *compartilhado entre os chunks do mesmo acórdão*, então induz semelhança intradocumento e
concentra a lista. É a mesma força que produz o viés de acórdão grande da etapa 6, agora com número dos
dois lados.

**O alvo menor é empate que cobra caro, e a pendência da truncagem fecha com ele.** Derrubar a truncagem de
**43,4% para 1,4%** dos chunks não move o recall de acórdão (z = 0,7), piora o de trecho e custa 1,67× de
chunks, 1,67× de placa, 1,68× de índice e **8× de latência na perna lexical**. E o empate é a soma de dois
efeitos opostos: a lexical **melhora** (39,7% → 42,3%, com 1,81× mais candidatos no ranqueamento) e a
vetorial **piora** (46,9% → 46,1%, com os mesmos 300 trechos cobrindo 166 acórdãos em vez de 185).

**O que de fato mudou na fase é um número que ninguém estava procurando: o `k` do RRF, de 60 para 200.**
Ganha em MRR, nDCG@10, recall@20 (52,5% → 53,8%) e recall de trecho (33,5% → 35,5%), a custo zero, e nos
**três** braços medidos independentemente (z = −3,2, −4,1 e −3,7). A etapa 7 tinha `k` 200 na grade e não o
isolou porque a regra compara o padrão só com o **argmax global** — que era `w 3 · k 500`, um empate em MRR
que perdia recall. A saída foi mudar o padrão, não a regra: mexer no critério de seleção pede medição
própria.

**A armadilha que §13 previa já era bug, não risco.** `./teiu embeddar --sem-prefixo` existia desde a etapa
6 e escrevia sob o mesmo rótulo de modelo contra os mesmos `chunk_id` — dois experimentos no mesmo espaço
vetorial, sem sintoma, escondido por ninguém ter usado a opção. A correção não foi checagem, foi coluna:
`versao_pipeline` e `com_prefixo` em `chunk_embeddings_*`, com **chave estrangeira composta**. E a
invariante "vetores de uma versão só", que varria 1,2 milhão de linhas para achar a mistura *depois do
fato*, virou consulta de catálogo. Custo do conserto: 23 s de migração e 2 min 58 s de reconstrução do
índice, que saiu com os mesmos 1.331 MB.

Testes: **221 passando** (206 mais 15). `./teiu verificar` roda 17 invariantes e passou com **as duas
versões de chunking e as três variantes de embedding vivas ao mesmo tempo** — que é a primeira vez que esse
estado existe neste banco.

## Onde parou (leva anterior, 2026-08-17 23:54)

**Etapa 7 da Fase 2 concluída — a busca híbrida existe, bate as duas pernas e bate o teto do modelo.**
Módulo [`src/teiu/fusao.py`](../src/teiu/fusao.py) e os comandos `./teiu avaliar --fundir` e
`./teiu avaliar --varrer`. A decisão está em [D-034](DECISOES.md), e os números em
[§18 do plano da fase](plano-fase-2.md). Relatório: `relatorios/fase2-avaliacao-20260817-2256.txt`.

**O que a etapa achou antes de medir qualquer coisa:** §15 promete varrer "sobre as listas já recuperadas",
e as execuções gravadas das etapas 4 e 6 **não têm listas** — guardam a posição do ouro. Isso basta para
medir uma perna sozinha e não basta para fundir duas: fundir é pergunta sobre **identidade**, não sobre
acerto. A varredura ganhou artefato próprio (o *material*, 24,4 MB para seis pernas, em índice local por
consulta), pago numa passada de banco por perna e reusável de graça depois.

**O resultado, sobre as mesmas 2.423 teses e — pela primeira vez na fase — a mesma passada de banco:**

| | r@1 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | mediana |
|---|---:|---:|---:|---:|---:|---:|
| **A · fusão — RRF k 60, pesos 1/1, ef 1000** | **21,2%** | **52,5%** | **0,296** | **0,324** | **33,5%** | 0,86 s |
| C · lexical — a régua de [D-031](DECISOES.md) | 6,1% | 39,7% | 0,137 | 0,163 | 19,6% | 0,82 s |
| G · vetorial, HNSW ef 1000 | 18,6% | 46,9% | 0,257 | 0,286 | 29,4% | 0,03 s |
| H · vetorial, busca exata — o teto do modelo | 19,0% | 48,5% | 0,263 | 0,293 | 30,2% | 0,18 s |

**A fusão ganha do teto do modelo, e é isso que fecha a pergunta da fase.** Não estava competindo com uma
perna vetorial degradada pelo índice: contra a busca **exata** são +4,0 pontos de recall@20 e McNemar de
192/94 (z = 5,8). Contra a régua, +12,8 pontos e mais que o dobro do MRR (400/90, z = 14,0).

**A varredura de pesos não achou o que ajustar — e é esse o resultado.** O argmax dos 350 pontos (w 3,
k 500) bate o ponto de partida de P-6 (w 1, k 60) por **0,006 de MRR** (IC95 pareado [+0,001, +0,011]) e
**perde meio ponto de recall@20** no mesmo par (z = 0,9). **24 dos 70 pontos da grade empatam dentro de 0,01
de MRR**, e esticar o `k` do RRF até 20.000 não move nada depois de 200. P-6 acertou o chute, e agora há
número para dizer isso. Virou regra no código: **quando o padrão empata com o argmax dentro da tolerância, o
padrão é o adotado** — e o argmax entra no relatório como linha própria, para o McNemar entre os dois ficar
conferível.

**`ef_search` é o parâmetro que importava.** 300 → 1000 devolve **4,1 dos 5,7 pontos** que o índice custava
(42,8% → 46,9% na perna sozinha) por 11 ms (24 → 35 ms). A busca exata dá 48,5% a **184 ms**: cinco vezes a
latência por 1,6 ponto. Teto de referência, não configuração servível — e `busca_vetorial.buscar` ganhou
`exata=True`, que desliga o índice na sessão, para que esse teto seja remedível sem derrubar 1,3 GB de
índice.

**Uma medição que ninguém tinha feito e que muda o orçamento de latência.** A perna lexical, mesma
configuração da etapa 4 e mesmas consultas, deu **0,82 s de mediana contra 0,24 s** — e **não esquenta ao
longo da rodada** (0,82 s no 1º quarto, 0,91 s no 4º), o que descarta cache frio. O que mudou no banco
foram os 2,3 GB de vetores e índice disputando page cache com 6,78 GB de corpus. **A hipótese não foi
isolada por experimento** e entra como pendência. O fato já é: **a fusão herda a latência da lexical** —
0,86 s de mediana, dos quais 0,03 s são a vetorial.

**Parte do ganho de recall é pool maior, e o relatório separa as duas coisas:** cada perna lê 300 trechos e
a fusão ordena a união, até 600. "Em qualquer posição lida" dá **83,4% (fusão) contra 73,0% (lexical) e
71,5% (vetorial exata)**. O que sobra depois disso é ordenação, que é o que MRR e nDCG@10 medem — e por isso
a escolha é por MRR.

Testes: **206 passando** (182 mais 24 novos). Além dos quatro que §13 nomeia, dois que sustentam o número:
**o ponto w = 0 da grade reproduz a perna sozinha na vírgula** (a varredura contém a própria linha de base)
e **o índice local preserva identidade dentro da consulta** — o único erro que a compressão do material
pode introduzir, e que apagaria em silêncio exatamente o efeito que a fusão existe para produzir.

## Onde parou (leva anterior, 2026-08-17 21:00)

**Etapa 6 da Fase 2 concluída — o corpus inteiro virou vetor, o índice existe, e a perna vetorial bate a
régua.** Módulos [`src/teiu/embeddar.py`](../src/teiu/embeddar.py) e
[`src/teiu/busca_vetorial.py`](../src/teiu/busca_vetorial.py), os comandos `./teiu embeddar`,
`./teiu indexar`, `./teiu buscar --vetorial` e `./teiu avaliar --so-vetorial`. A decisão está em
[D-033](DECISOES.md), e os números em [§18 do plano da fase](plano-fase-2.md).

**A escrita bateu a projeção no minuto**, e a divisão do tempo é a novidade:

| | |
|---|---:|
| Chunks embeddados | **1.195.698** — o recorte de P-3 inteiro, zero em `QUORUM` |
| Tempo total | **1 h 21 min** (243,7 chunks/s) — a etapa 5 projetou 1 h 17 min de placa, e foi 1 h 17 |
| — modelo · `COPY` · leitura | **95,3%** · 3,9% · 0,7% |
| Índice HNSW | **2 min 55 s** e 1.331 MB (§14 estimava 10–30 min) |
| Banco | 9,3 GB |

**Guardar 1,2 milhão de vetores no Postgres custa 3 minutos.** Era a pergunta que §14 não respondia, e ela
decide onde otimizar se um dia for preciso: não é no banco.

**O resultado da etapa, sobre as mesmas 2.423 teses da régua:**

| | r@1 | r@20 | **MRR** | **nDCG@10** | mediana | p95 |
|---|---:|---:|---:|---:|---:|---:|
| **A · vetorial, HNSW** (ef_search 300) | 16,8% | **42,8%** | **0,233** | **0,260** | **0,02 s** | **0,06 s** |
| B · lexical — a régua de [D-031](DECISOES.md) | 6,1% | 39,7% | 0,137 | 0,163 | 0,24 s | 0,66 s |
| **C · vetorial, busca exata** (o teto do modelo) | 19,0% | **48,5%** | **0,263** | **0,293** | 0,19 s | 0,20 s |

**A perna vetorial ganha em tudo, e ganha no lugar que a etapa 4 pediu que se olhasse:** recall@20 sobe 3,1
pontos, mas o **MRR sobe 70% e o recall@1 quase triplica**. A confirmação está na linha que a etapa 4
inventou — **"em qualquer posição lida" dá 71,5% (vetorial exata) contra 73,0% (lexical)**. Empate no que
entra no balaio, 9 pontos de vantagem no top-20: **ela não recupera mais, ordena melhor.**

**O índice custa 5,7 pontos de recall@20 e compra 8× de latência** (48,5% → 42,8%; 186 ms → 24 ms;
z = −10,0). É o trade-off que a varredura da etapa 7 tem para atacar, e rodar **sem** índice é viável
nesta escala — 186 ms de mediana, mais rápido que a perna lexical.

**A complementaridade é o material da etapa 7, e é grande: 377 teses só a vetorial acha no top-20, e 303
só a lexical.** Não é uma perna dominando a outra; é um terço de cada lado que a outra não vê.

**Duas medições novas que ninguém tinha feito.** O `halfvec` **não custa nada na guarda** — cosseno mínimo
de 0,99999971 entre o vetor calculado e o que volta do banco, porque ele já sai da placa em `fp16`. E a
conferência de alinhamento (**zero deslocados** em 512) é a única que pega ID e vetor embaralhados num laço
em lote: um erro que deixa todas as chaves estrangeiras certas, todos os vetores com a dimensão certa, e o
recall no chão.

**O que a etapa custou de ambiente:** a construção **paralela** do HNSW aloca o `maintenance_work_mem`
inteiro no `/dev/shm` do contêiner, e 2 GB pedidos contra 1 GB disponível deram `could not resize shared
memory segment … No space left on device` — **um erro de disco falando de RAM**, com 933 GB livres.
`shm_size` foi para 3 GB. De quebra, a trava de [D-024](DECISOES.md) soltava o lock dentro da transação já
abortada e o `InFailedSqlTransaction` **substituía a causa no traceback**; consertado.

Testes: **182 passando** (140 mais 42 novos). `./teiu verificar` ganhou **três** invariantes da perna
vetorial — embedding fora de P-3, vetores de uma versão de chunking só, e cobertura (esta como aviso, porque
rodada interrompida é estado legítimo) — e as **dezesseis** passam na varredura completa.

## Onde parou (leva anterior, 2026-08-17 18:25)

**Etapa 5 da Fase 2 concluída — o serviço de embedding existe, e a GPU entrou no projeto.** Módulo
[`src/teiu/embedding.py`](../src/teiu/embedding.py), `requirements-ml.txt` e o comando
`./teiu embedding aferir`. A decisão está em [D-032](DECISOES.md), e os números em
[§18 do plano da fase](plano-fase-2.md).

**§2.8 se reproduz dentro do projeto**, sobre 2.000 chunks reais do corpus:

| | taxa | recorte de P-3 (1.195.698 chunks) | pico de VRAM |
|---|---:|---:|---:|
| **`cuda` fp16** | **258,5 /s** | **1 h 17 min** | 389 MB |
| `cuda` fp32 | 85,1 /s | 3 h 54 min | 754 MB |
| `cpu` fp32 | 11,5 /s | 28 h 51 min | — |

A sondagem tinha medido 251 /s e projetado 1 h 19 min. **O que não se reproduziu foi o ganho da placa**, e
para menos: a CPU deste ambiente faz 11,5 chunks/s, não 9,32, então são **22,5× e não 27×**. A conclusão
não muda de lado.

**O achado da etapa está na truncagem, e ele desinflama o risco nº 1 da fase.** 40,3% dos chunks do
recorte passam de 512 tokens — confirma os 38,3% de §2.5 —, mas **só 4,4% dos tokens ficam além do corte**.
São duas medidas diferentes, e a segunda nunca tinha sido feita: a mediana estoura o limite por poucos
tokens, não por centenas. **A assimetria entre as duas pernas é de 4% do material, não de 40%.** O alvo de
chunk de [D-019](DECISOES.md) continua na pauta da etapa 8, agora sabendo que o teto do ganho é pequeno.

**A meia precisão é ainda mais inofensiva do que a sondagem dizia**: cosseno mínimo de **0,99999974**
contra os 0,999757 de §2.8, e 99,8% dos dez vizinhos coincidindo. **E o teste de regressão ganhou um
segundo teste, que confere o pressuposto dele** — um teste de igualdade não avisa quando passa a comparar
duas coisas idênticas: se `.half()` deixasse de pegar numa versão futura do `sentence-transformers`, a
comparação viraria `fp32` contra `fp32` e passaria com folga sem medir nada. O teste novo lê o `dtype` dos
pesos carregados.

**Duas coisas que a rodada obrigou a descobrir, e as duas são armadilha de instalação.** A primeira
tentativa **instalou limpa e não enxergou a placa**: `--extra-index-url` com `torch>=2.4` faz o pip
preferir o PyPI, que publica torch compilado para CUDA 13, e o driver desta máquina fala CUDA 12.6 — o
sintoma foi `torch.cuda.is_available()` falso dentro de um `UserWarning`. A versão ficou presa a
`torch==2.13.0+cu126`. E a instalação pesa **6,4 GB**, não os ~3,5 GB estimados, mais 977 MB de pesos em
cache.

Duas invariantes que a etapa 6 vai usar: duas passadas do mesmo texto dão cosseno **1,00000000** (é o que
autoriza retomar uma rodada por anti-junção, inclusive em outro dispositivo), e o prefixo de tarefa de P-2
move o vetor em **0,0081** — pouco para o olho, e dezenas de milhares de vezes o que a meia precisão move.

Testes: **140 passando** (106 mais 34 novos), sendo três que exigem a placa e se pulam sozinhos sem ela.
Nada foi escrito no banco: embeddar o corpus é a etapa 6. `./teiu verificar` não ganhou invariante — as
três de §13 são das etapas 6 e 10.

## Onde parou (leva anterior, 2026-08-17 17:20)

**Etapa 4 da Fase 2 concluída — a régua da fase existe e é 39,7%.** Módulo
[`src/teiu/avaliar.py`](../src/teiu/avaliar.py), `ndcg` em [`metricas.py`](../src/teiu/metricas.py) e o
comando `./teiu avaliar --so-lexical`. A decisão está em [D-031](DECISOES.md), e os números em
[§18 do plano da fase](plano-fase-2.md).

**2.423 consultas, duas configurações sobre a mesma lista, 76 minutos de banco:**

| | r@20 acórdão | MRR | nDCG@10 | r@20 trecho | mediana | p95 |
|---|---:|---:|---:|---:|---:|---:|
| **A · padrão D-030** (limiar 1%, 10 termos) — **a régua** | **39,7%** | 0,137 | 0,163 | 19,6% | **0,24 s** | **0,66 s** |
| B · §2.4 (sem limiar, 8 termos) | 44,7% | 0,149 | 0,179 | 22,4% | 0,98 s | 4,39 s |

**Os 57% de §2.4 saem de circulação.** Não se reproduzem nem na configuração deles — 44,7%, 12 pontos
abaixo. A etapa 3 já suspeitava com 40,8% em 120 consultas, e o conjunto inteiro moveu o número para
cima, não para os 57%. O que §2.4 tinha de diferente era uma `lexema_df` amostrada em 3% dos chunks, que
ordena a raridade pior — e a seleção de termos é toda baseada nessa ordem.

**O achado da etapa, e ele reposiciona as etapas 6 a 8: o problema é ordenação, não recuperação.**

| Onde está o acórdão certo | A | B |
|---|---:|---:|
| top-20 | 39,7% | 44,7% |
| top-50 | 55,4% | 61,7% |
| **em qualquer posição lida** (mediana de 161 acórdãos por consulta) | **73,0%** | **79,4%** |

Em 73% das teses o acórdão certo **já está no que a perna lexical trouxe**, mal ordenado. A perna vetorial
não precisa achar o que o `tsvector` não acha; precisa ordenar o que ele já traz — que é o que fusão e
re-ranking fazem. É também o teto de qualquer re-ranqueamento nesta profundidade: ninguém sobe o que não
foi trazido. No nível de trecho a folga é maior: 57,0% têm chunk de ouro nos 300 trechos, 19,6% nos 20
primeiros.

**Uma correção a [D-030](DECISOES.md), que não revoga a decisão.** O empate entre A e B na etapa 3
(z = 0,6) era falta de potência: sobre 2.423 consultas, McNemar dá **z = −6,0** (B perdeu 142 e ganhou
262). O limiar de 1% **custa 5,0 pontos de recall@20**, e compra 4,1× de mediana e 6,7× de p95. O padrão
segue sendo o de D-030 — agora por trade-off medido, não por "não muda nada".

**Os dois cortes de §11 que mudam a leitura da média:** o **Plenário recupera 52,8% e as câmaras ~26%**,
e o Plenário é metade do gabarito; e **acórdão de 41+ chunks recupera 46,4% contra 32,1% dos menores**,
porque o ranqueamento é por chunk e um documento grande compra mais bilhetes na mesma loteria (aviso para
o desenho da fusão, P-6). O `QUORUM` não aparece no corte por seção — zero faixas de ouro, segunda medição
a favor de P-3.

**Coisas que a rodada obrigou a construir, e que ficam:** o **aquecimento** (com o contêiner recém-subido a
mesma consulta leva 3,83 s contra 0,23 s — sem descartar as 50 primeiras, a coluna de latência mede o
disco) e a **execução gravada** em `.csv` + `.json` ao lado do relatório, que `./teiu avaliar --reemitir`
relê para reimprimir o relatório sem medir de novo. Foi assim que o corte de profundidade entrou sem
custar outros 76 minutos; a fidelidade da volta é conferida em teste.

Testes: **106 passando** (86 mais 20 novos). O corpus não foi tocado, e `./teiu verificar` não ganhou
invariante nesta etapa — as três de §13 são das etapas 6 e 10, e a da `lexema_df` já entrou na etapa 3.

## Onde parou (leva anterior, 2026-08-16 22:40)

**Etapa 3 da Fase 2 concluída** — a perna lexical existe e é medida. Módulos
[`src/teiu/busca_lexical.py`](../src/teiu/busca_lexical.py) e
[`src/teiu/metricas.py`](../src/teiu/metricas.py), migração
[`005_lexema_df_versao.sql`](../migrations/005_lexema_df_versao.sql), e os comandos `./teiu lexemas`,
`./teiu buscar` e `./teiu avaliacao teto`. A decisão está em [D-030](DECISOES.md), e os números em
[§18 do plano da fase](plano-fase-2.md).

**O teto de candidatos de §2.4 foi descartado, e é o achado da etapa.** Ele não limita um ranqueamento:
ele recorta o corpus, por ano, sem dizer. O `LIMIT` interrompe uma varredura em ordem de bloco, e os
blocos estão em ordem de carga.

| Com teto de 20.000, de onde vêm os candidatos | |
|---|---:|
| 2022 · 2023 | 1 · 1 |
| **2024** | **19.990** |
| 2025 · 2026 | 6 · 2 |

A comparação limpa é ao mesmo orçamento de candidatos — ~20 mil —, sobre 120 teses sorteadas:

| Como se corta | mediana | p95 | recall@20 | McNemar |
|---|---:|---:|---:|---:|
| Sem cortar (limiar 5%, 10 termos) — referência | 2,50 s | 5,09 s | **38,3%** | — |
| **Teto de 20.000** — corte por posição física | 0,42 s | 0,54 s | **16,7%** | **z = 4,0** |
| **Limiar de 1%** — corte por raridade | **0,23 s** | 0,55 s | **35,8%** | z = 0,6 |

**Cortar por raridade recupera mais que o dobro do que cortar por posição física, e ainda é mais rápido.**
Fora a linha do teto, as nove configurações da grade caem todas entre 29% e 41% de recall@20 e só a mais
estreita delas (4 termos) chega ao limite de |z| = 2 contra a referência; o que as separa por uma ordem de
grandeza é a latência. Daí o padrão: **limiar de 1%, 10 termos, sem teto** — mediana 11× menor, recall
parado dentro do ruído.

A `lexema_df` foi preenchida por `ts_stat`: **1.235.169 lexemas** sobre 1.224.449 chunks, 123 MB, 45 s de
recálculo, e ela agora é **por versão de chunking** — desvio de §4 do plano, porque a etapa 8 vai ter duas
versões convivendo e a df de uma escolheria os termos da outra em silêncio.

Uma correção de §2.3 e um dado novo, os dois de graça: **só 4 lexemas estão em 100% dos chunks**
(`acorda`, `seca`, `tcu`, `trech`), não sete — a amostra de 3% arredondava `sessa`, `process` e `rel`,
que param a alguns milhares do total. E **46% da tabela é hapax**: 573.646 lexemas aparecem num chunk só,
que é o material que a seleção por raridade existe para achar.

**O que não fecha, e está declarado:** a configuração da sondagem de §2.4 (8 termos, sem limiar) dá 40,8%
de recall@20 aqui, contra os 56,7% relatados lá. É a melhor linha da grade, mas 16 pontos abaixo. A
etapa 4 mede as 2.423 teses e decide — é literalmente o que ela existe para fazer.

**E um defeito que a grade inteira não pegou**, achado num teste de fumaça com uma consulta escrita à mão:
quando *nenhum* termo passa no limiar, a regra antiga usava todos, e isso ressuscita o `OR` ingênuo de
§2.3 — 788 mil candidatos, **15,4 segundos**. A regra passou a ser uma banda em torno do termo mais raro
(0,59 s, e resultados mais sobre o assunto). O que interessa não é o conserto, é o motivo de ele ter
passado: **nenhuma das 120 teses da sondagem cai nesse caso, porque o gabarito é feito de enunciados —
texto editorial denso, rico em termo raro — e a consulta que uma pessoa digita não é.**

Testes: **86 passando** (59 mais 27 novos). `./teiu verificar` ganhou a invariante de atualidade da
`lexema_df` — df velha responde depressa e escolhe os termos errados, sem sintoma — e as **treze** passam
na varredura completa. O corpus não foi tocado.

## Onde parou (leva anterior, 2026-08-16 20:55)

**Etapa 2 da Fase 2 concluída** — o gold de trecho (P-8). Módulo [`src/teiu/gold.py`](../src/teiu/gold.py)
e o comando `./teiu avaliacao gold`, que agora também fecha o `avaliacao carregar`. A decisão está em
[D-029](DECISOES.md), e os números em [§18 do plano da fase](plano-fase-2.md).

| | |
|---|---:|
| Teses com gold localizado | **2.420 de 2.423 — 99,88%** |
| Faixas de ouro em `avaliacao_gold` | **9.835** (média 4,06 por tese) |
| Sondas ambíguas (casam em mais de um ponto) | 1.191 — **14,5% das casadas** |
| Não-localizadas | **3**, todas com causa diagnosticada |
| Varredura completa | **3,7 s** |

Três coisas que a sondagem de §2.2 não tinha visto, e que mudaram o desenho:

- **A ambiguidade.** §2.2 mediu se o excerto casava, não se casava em *um* lugar. Casa em mais de um em
  14,5% dos casos, e **90% disso é o mesmo trecho no `RELATORIO` e no `VOTO`** — o voto transcreve a
  instrução. Toda ocorrência vira gold: descartar as ambíguas custaria 2,3% das teses e não compraria
  precisão.
- **As três não-localizadas não são falha de corpus, são falha de sonda.** O texto está no acórdão — o
  diagnóstico acha prefixos de até 77 dos 80 caracteres —, e o que quebra a janela é edição do editor
  dentro dela: `[contratada]`, `[farmácia]`, `[...]`.
- **O `QUORUM` fechou com zero faixas de ouro em 28.751 chunks**, que é a primeira medição a favor de P-3.

De graça, e é a primeira olhada em [D-019](DECISOES.md): **99,89% das faixas de ouro cabem inteiras dentro
de algum chunk** de `c2-a1800-s1`; 11 de 9.835 são partidas por corte. Não é veredito — o veredito é
recall, na etapa 8 —, mas o alvo de 1.800 não está partindo o material que o gabarito julga.

Testes: **59 passando** (46 mais 13 novos). `./teiu verificar` ganhou duas invariantes do gold — faixa
dentro da seção, e a fatia da seção aparecendo literal no excerto — e as **doze** passam na varredura
completa. O corpus não foi tocado.

## Onde parou (leva anterior, 2026-08-16 20:30)

**Etapa 1 da Fase 2 concluída** — a primeira leva de código desde `c6425cd`. Migração
[`004_busca.sql`](../migrations/004_busca.sql), módulo `src/teiu/avaliacao.py` e o comando
`./teiu avaliacao carregar`, que baixa a Jurisprudência Selecionada pelo caminho versionado, carrega e casa
com o corpus. A decisão está em [D-028](DECISOES.md) (o plano previa D-036; ver lá o porquê da mudança de
número).

Os números de [§2.1](plano-fase-2.md) saíram da sondagem e viraram varredura completa, e **bateram todos**:

| | |
|---|---:|
| Teses no banco (1992–2026) | **17.754** |
| No recorte 2022+ | **2.423** |
| Casadas com o corpus | **2.423 — 100%**, zero sem par |
| Acórdãos distintos citados | **2.169** |
| Descartes (texto vazio, chave ausente, aridade) | **0** |
| Tempo de carga | 11 s, mais 25 s de download |

Três desvios do esquema de §4 do plano, todos por contato com o dado, detalhados em
[D-028](DECISOES.md): `paradigmatico` é `text` e não `boolean` (o campo do TCU é categoria — `CONSULTA`,
`ENTENDIMENTO`, `OUTROS`, `SUMULA`, `INCIDENTE` —, e os 158 de §2.1 são a soma delas); a tabela ganhou
`arquivo_origem` com chave estrangeira, para que a reconciliação não tenha a tabela inteira como alcance;
e o curto-circuito por sha256 passou a exigir que o conteúdo esteja no banco, porque o registro
`concluido` sozinho pulava carga necessária depois de o esquema ser recriado.

Testes: **46 passando** (39 da Fase 1 mais 7 novos), e `./teiu verificar` continua verde na varredura
completa. O corpus não foi tocado.

## Onde parou (leva anterior, 2026-08-15 14:57)

**Fase 2 planejada**, em [plano-fase-2.md](plano-fase-2.md), e um [glossário](glossario.md) novo para os
termos do projeto em linguagem comum. Esta leva não mexeu em código: mediu antes de planejar, e as
medições derrubaram quatro premissas do plano de desenvolvimento — e depois uma quinta derrubou três do
próprio plano da fase.

| O que se supunha | O que foi medido |
|---|---|
| "~111 MB de pares consulta→documento" na Jurisprudência Selecionada | **2.423 teses** no recorte 2022+ (17.754 no arquivo inteiro) — mas **100% casadas** com o banco por número/ano/colegiado |
| Perna lexical é `ts_rank_cd` sobre o `tsv` | `OR` dos lexemas da consulta casa **97,7% do corpus** e leva **142 s**. Com os 8 termos mais raros: 0,86 s e **recall@20 de 57%** |
| Embedding do corpus é etapa de horas | **36,5 h** em CPU (384 dim) — e depois **1 h 19 min na GPU**, ver abaixo |
| "~13 GB de banco, `maintenance_work_mem` folgado" | A máquina tem **7,6 GB de RAM** — e o Windows tem 15,8, ver Pendências |
| "Modelo aberto rodando local, **em CPU**" ([D-003](DECISOES.md)) | **A máquina tem uma RTX 3050 e o WSL2 já a enxerga.** 251 chunks/s em `fp16` contra 9,32 em CPU — **27×** |

Dois achados governam o plano. O primeiro: **a busca lexical sozinha já recupera 57% no top-20** (60
consultas, ±6 pontos) — a perna vetorial deixa de ser premissa e passa a ser incremento que precisa se
justificar contra um número que já existe. O segundo: **a GPU**, encontrada no fim da leva, que derrubou
três decisões do plano recém-escrito — o recorte de seções para economizar tempo, o "pool" de
experimentação, e a escolha da dimensão do vetor por custo. Todas as três existiam por causa das 36,5
horas que deixaram de existir. **A fase inteira passa de ~23 h a ~8 h, e uma volta de comparação custa 3
horas** — que é o que permite responder [D-002](DECISOES.md) e [D-019](DECISOES.md) por medição.

Segue de pé, porque a placa não muda nenhum dos dois: `ts_rank_cd` não tem suporte de índice, e 38,3% dos
chunks passam do limite de 512 tokens do modelo — o alvo de 1.800 caracteres de [D-019](DECISOES.md) foi
escolhido em caracteres, e o modelo cobra em tokens.

O plano propõe onze decisões (P-1 a P-11, → D-028 a D-038), a registrar em [DECISOES.md](DECISOES.md)
conforme forem implementadas — mesma disciplina da Fase 1, onde a decisão vira entrada quando existe
verificação, não quando existe intenção.

Três commits, todos de documentação: `5787fc2` (convenções, D-027, da leva anterior), `7d1a836` (plano da
Fase 2 e glossário) e `50e1567` (análise de custo). **Nenhuma linha de código mudou desde `c6425cd`** — os
39 testes continuam passando e o banco está como a Fase 1 o deixou.

## Onde parou (leva anterior, 2026-08-15 12:55)

Esta leva não mexeu em código: adotou as **convenções de documentação** descritas em
[CLAUDE.md](../CLAUDE.md). `docs/STATUS.md` passa a ser um snapshot sobrescrito, com histórico curto e
rolante de levas; `docs/DECISOES.md` fica explicitamente append-only. A convenção genérica pedia entradas
de decisão no topo do arquivo, com data e hora no cabeçalho — aqui elas continuam no fim, em ordem
cronológica e numeradas `D-NNN`, porque o número é citado em código, commits e nos demais documentos.
O desvio e o porquê estão registrados em [D-027](DECISOES.md).

O trabalho em si está no ponto do commit `c6425cd`, árvore limpa: **Fase 1 concluída**, recorte 2022+
carregado, chunkado e verificado. O corpus está **congelado na publicação do TCU de 14/08/2026** por
decisão ([D-026](DECISOES.md)) — a atualização diária não foi agendada, e `./teiu atualizar` roda sob
demanda. Nada nas fases 2 a 5 depende de corpus fresco, e um corpus estável é melhor base de comparação
enquanto a Fase 2 ajusta chunking e modelo de embedding.

| | |
|---|---:|
| Acórdãos | **102.303** (19/01/2022 a 11/08/2026) |
| Seções | 217.779 |
| Chunks (`c2-a1800-s1`) | **1.224.449** — mediana 1.593 |
| Ocupação | 6,78 GB |
| CSVs em `dados/` | 1,97 GB |

Gates da fase, todos verdes: `./teiu verificar` confere dez invariantes em varredura completa (2m29s, zero
divergências), a segunda execução de `./teiu atualizar` é no-op em 4 segundos sem baixar bytes, e os 39
testes passam. As medições que orientaram a fase e o que elas corrigiram do plano estão em
[plano-fase-1.md §14](plano-fase-1.md); as decisões D-018 a D-026, em [DECISOES.md](DECISOES.md).

## Onde parou (leva anterior, 2026-08-15 12:52)

Fase 1 inteira, em dois commits (`7675df5`, `c6425cd`): carga incremental por registro, chunking com
offsets exatos, prefixo determinístico, atualização diária com trava de execução, `./teiu verificar` e
`./teiu construir`. Três descobertas mudaram o plano — o ETag do TCU não sinaliza mudança de conteúdo
([D-023](DECISOES.md)), o planner degradava o chunking em 10× depois de um `TRUNCATE`
([D-025](DECISOES.md)), e o banco fechou em 6,78 GB contra os 4,5 GB projetados, por causa do TOAST. Na
mesma leva, as dependências saíram de `vendor/` para um virtualenv em `.venv` ([D-017](DECISOES.md)) e o
plano de desenvolvimento ganhou caixas de progresso por fase.

## Próxima tarefa

- ~~Etapa 1 — migração `004_busca.sql` e carga da Jurisprudência Selecionada~~ — concluída em 2026-08-16.
- ~~Etapa 2 — localização do gold de trecho (P-8)~~ — concluída em 2026-08-16, 99,88% localizadas.
- ~~Etapa 3 — `lexema_df` e seleção por raridade~~ — concluída em 2026-08-16; o teto foi descartado
  ([D-030](DECISOES.md)).
- ~~Etapa 4 — a régua da fase, `./teiu avaliar --so-lexical` sobre as 2.423 teses~~ — concluída em
  2026-08-17: **39,7%**, e os 57% de §2.4 saíram ([D-031](DECISOES.md)).
- ~~Etapa 5 — o serviço de embedding (P-2, P-11)~~ — concluída em 2026-08-17: **258,5 chunks/s** e
  `fp16` conferido ([D-032](DECISOES.md)).
- ~~Etapa 6 — embedding e índice, 384 dimensões, corpus inteiro~~ — concluída em 2026-08-17: **1 h 21 min**,
  índice em 2 min 55 s, e a perna vetorial dá **MRR 0,233** contra 0,137 da régua ([D-033](DECISOES.md)).
- ~~Etapa 7 — fusão RRF (P-6) e a varredura de pesos, `k` e `ef_search`~~ — concluída em 2026-08-17:
  **MRR 0,296 e recall@20 de 52,5%**, batendo a melhor perna sozinha e o teto do modelo. Os pesos de P-6
  sobreviveram à varredura ([D-034](DECISOES.md)).
- ~~Etapa 8 — repetir 6 e 7 com 768 dimensões, com um alvo de chunk menor e sem prefixo~~ — concluída em
  2026-08-19: **os três braços perdem ou empatam** com a configuração que a fase já tinha, e o que mudou
  foi o `k` do RRF, de 60 para 200 ([D-035](DECISOES.md)). A armadilha que o texto abaixo antecipava era
  bug vivo, não risco futuro, e foi consertada com coluna e chave estrangeira em vez de checagem
  (migrações 006 e 007).
- ~~Etapa 8 — o planejamento original, mantido para leitura:~~ ~3 h por volta, e é ela que
  fecha P-1, [D-002](DECISOES.md) e [D-019](DECISOES.md) com números. **A comparação já tem forma**: é a
  mesma varredura, sobre listas recuperadas do mesmo jeito, e o material da etapa 7
  (`relatorios/fase2-fusao-20260817-2244.jsonl`) é o termo de comparação — `--varrer` reemite os números
  dele sem tocar no banco. **Atenção a uma armadilha já identificada e já travada**: duas versões de
  chunking vivas ao mesmo tempo, embeddadas sob o mesmo rótulo de modelo, dividiriam o mesmo espaço
  vetorial e o mesmo índice sem sintoma nenhum. `./teiu verificar` reprova isso desde a etapa 6; o rótulo
  do modelo vai precisar carregar a versão de chunking.
- ~~Limpeza dos experimentos perdedores da etapa 8~~ — feita em 2026-08-19: o banco caiu de **28 GB para
  9.568 MB**, sobrou um índice HNSW em vez de quatro, e revarrer o material do braço A reproduziu os
  números da etapa 8 sem os dados no banco.
- ~~Etapa 9 — filtros e `EXPLAIN ANALYZE` das combinações (P-7)~~ — concluída em 2026-08-19
  ([D-036](DECISOES.md)): as três amarrações empatam dentro do ruído, o planner larga os índices sozinho
  quando o filtro é estreito, e **a desnormalização não se paga** — 4,2% do plano contra o gatilho de 20%.
  As duas coisas que "ainda não tinham forma" tomaram forma: o filtro seletivo contra o HNSW resolve-se com
  `hnsw.iterative_scan = 'relaxed_order'` dentro da CTE (sem ele, **2 dos 20** vizinhos no cenário certo), e
  o caminho sem consulta é `filtros.listar`, com keyset por `(data_sessao, id)` e `NULLS LAST`.
- ~~Etapa 10 — API, paginação e a avaliação final~~ — concluída em 2026-08-19 ([D-037](DECISOES.md)), e
  **fecha a Fase 2**. As quatro rotas de §10, a paginação dentro do conjunto recuperado de P-10, a
  invariante nº 1 de §13, e os dois números da entrega: **MRR 0,299 / recall@20 de 53,8%** e **p50 de
  2,80 s contra o orçamento de 300 ms**. Das três coisas que a etapa 9 mandou levar, a primeira estava
  invertida — os dois cenários apontados como piores casos são os **melhores** da requisição inteira, porque
  o filtro encolhe a perna lexical mais do que cobra da vetorial. As outras duas se confirmaram: a coluna
  fria está no relatório, e a API não expõe `--estrategia` nem `--iterative-scan`.
- **O banco se muda de máquina por dump** ([D-038](DECISOES.md)), fora da numeração de etapas:
  `scripts/exportar-banco.sh` e `scripts/importar-banco.sh`. 2,89 GB de arquivo contra 9.570 MB de banco e
  11,5 GB de volume, export com o banco no ar (5–7 min) e import em 12 min 51 s, verificado num banco de
  rascunho — contagens idênticas, as 19 invariantes passando e a busca híbrida respondendo. **Nenhum
  reembedding é necessário do outro lado**, e nem GPU: a placa só serviu para embeddar o corpus, e o que
  roda em consulta é o embedding da pergunta, 23 ms, com queda automática para CPU.
- ~~A Fase 3 está bloqueada pela decisão de LGPD~~ — **destravado em 2026-08-19, sem tomar a decisão no
  lugar do dono**: a interface nasce em `127.0.0.1` e serve `robots.txt` com `Disallow: /`
  ([D-039](DECISOES.md), P-8). O que a LGPD bloqueia é o `--host 0.0.0.0`, não a fase. A decisão continua
  aberta e agora tem superfície: existe uma tela que faz busca full-text sobre nomes de pessoas.
- ~~Etapas 1 a 5 da Fase 3 — a interface web~~ — concluídas em 2026-08-19 ([D-039](DECISOES.md)), e
  **fecham a fase**. O esqueleto com a leitura única de query string, o destaque do próprio analisador, o
  inteiro teor em janela, os filtros na tela com o vocabulário do corpus, e a medição fim a fim. Detalhe em
  [§15 do plano da fase](plano-fase-3.md).
- **A próxima é a Fase 4 — linhas de entendimento (JUR05, JUR06, JUR08)**
  ([plano-desenvolvimento.md](plano-desenvolvimento.md)). É o **primeiro uso de LLM externo** no projeto, e
  a primeira fase cujo custo não é só de máquina. Ela monta sobre duas coisas que já existem: a
  Jurisprudência Selecionada no banco, que é semente e gabarito ao mesmo tempo
  ([D-028](DECISOES.md)), e a busca híbrida servível, que é como uma linha de entendimento vai buscar os
  acórdãos que a sustentam. **Ainda não tem plano de fase escrito** — é o primeiro passo.
- **Antes dela, e sem etapa marcada, continua o trabalho com tamanho conhecido: a perna lexical.** 78% da
  latência desde a etapa 10 da Fase 2, e agora com uma segunda razão para doer — a Fase 3 mediu que a
  espera que uma pessoa sente é **p50 de 3,46 s e p95 de 7,70 s**, pior que o número da fase anterior. A
  lista de opções é a de §2.3 da Fase 2 menos o teto de candidatos, já medido e descartado por custar
  recall.

## Pendências abertas

- **A espera que uma pessoa sente é pior do que a que a Fase 2 entregou como número: p50 de 3,46 s, p95 de
  7,70 s e máximo de 21,88 s**, medidos na Fase 3 sobre enunciados do gabarito — o texto mais parecido com
  o que alguém digitaria numa caixa de busca jurídica. Não contradiz os 2,80 s abaixo: é outro conjunto de
  consultas, e a **cauda** é o achado. Um p50 de 3,5 s é ruim e sobrevivível; um p95 de 7,7 s com máximo de
  22 s é uma tela que trava. A Fase 3 não conserta — declara, e o alvo continua sendo o item seguinte.
- **A rotação de `DECISOES.md` está no gatilho.** O arquivo passou de 1.500 linhas com a entrada
  [D-039](DECISOES.md); pela convenção de [CLAUDE.md](../CLAUDE.md), **a próxima entrada deve mover o bloco
  mais antigo** para `docs/DECISOES-ARQUIVO-01.md` antes de ser acrescentada.
- **A busca responde em 2,80 s e o orçamento de P-5 é 300 ms — nove vezes**, medido na etapa 10
  ([D-037](DECISOES.md)) sobre a requisição inteira, com e sem HTTP. **78% do tempo é a perna lexical**
  (2,18 s), com 22 mil candidatos de mediana chegando ao `ts_rank_cd`. Não é o índice vetorial (0,49 s),
  não é a fusão nem a hidratação da página (26 ms), não é o framework (13 ms) e não é a conexão (7 ms). É a
  maior dívida aberta da fase, e a única com alvo nomeado: a extensão de BM25 de §2.3, com o gatilho
  numérico que §16 previa.
- ~~A perna vetorial com filtro de seletividade intermediária é o pior caso de latência da fase~~ —
  **invertido na etapa 10**: "relator num ano" e "colegiado num ano" são os dois **melhores** casos da
  requisição inteira (0,55 s e 0,83 s contra 2,80 s sem filtro). O que a etapa 9 mediu continua verdadeiro
  — o filtro custa à perna vetorial —, e a previsão estava errada porque o filtro encolhe a perna lexical
  muito mais do que cobra da vetorial. Medir uma perna não prediz a requisição.
  `hnsw.max_scan_tuples` (padrão 20.000) continua sendo um botão não varrido, e agora com menos motivo.
- **Um pool de conexões vale 190 ms por requisição, e não se faz agora.** Medido na etapa 10 com um fator
  por vez: a mesma consulta k-NN custa **40 ms** numa conexão reusada e **230 ms** numa conexão nova, e a
  diferença cai dentro do tempo da consulta em vez da coluna `conectar` (que são 7 ms). São 190 ms dentro
  de uma requisição de 2,80 s cuja maior fatia é outra coisa; a alavanca fica registrada com tamanho, para
  ser puxada quando a perna lexical sair da frente.
- **A latência de JUR02 na mão de uma pessoa continua não medida.** As consultas da aferição são enunciados
  do gabarito — densos e ricos em termo raro —, e o risco de §16 vale para a latência como vale para o
  recall. O sentido do desvio não é óbvio: menos termos raros pode significar menos candidatos ou muito
  mais. Corrigir exige consultas escritas por gente, como o recall exige.
- **O ruído de residência em `shared_buffers` limita o que qualquer medição de latência desta fase
  distingue: até 2,9× entre duas medidas da mesma consulta com a mesma configuração**, com as contagens de
  bloco batendo na unidade (etapa 9). Não é problema a resolver, é fato a declarar: toda tabela de latência
  daqui para a frente precisa dizer o piso dela, e `explicacao.aferir_ruido` calcula esse piso de graça. É
  também a leitura mais forte que existe hoje do gatilho da 1ª alavanca de §14.1 — `shared_buffers` de
  128 MB contra 5.897 MB de chunks mais 1.331 MB de índice —, que continua **não disparado**, porque o que
  ele compra é estabilidade de medição, não recall.
  **A etapa 10 disparou o gatilho, e com um número maior.** A perna vetorial custa **40 ms** sozinha numa
  conexão reusada e **1.488 ms** quando a perna lexical roda no meio, na mesma conexão e com a mesma
  configuração — 37×. A lexical varre 22 mil candidatos e despeja o HNSW do cache antes de a vetorial pedir
  por ele. Já não é estabilidade de medição: é latência de requisição, e é a 1ª alavanca de §14.1 que a
  compra.
- **`migrations/004_busca.sql` cita "Ver D-036" querendo dizer [D-028](DECISOES.md)** — a numeração
  pré-alocada que D-028 explica ter abandonado. Agora D-036 existe e é outra coisa (os filtros), então a
  referência ficou apontando para a decisão errada. **A migração não pode ser editada**: `db.migrar` compara
  o sha256 do arquivo com o gravado em `schema_migracoes` e recusa migração alterada depois de aplicada.
  Conserto possível: uma migração nova que só corrija o comentário, ou deixar como está com esta anotação.
  Não vale uma migração; fica anotado.
- **Atualização diária não agendada** ([D-026](DECISOES.md)). O mecanismo está pronto e verificado; falta a
  linha no `crontab`. O recorte envelhece a partir de 14/08/2026, e **2026 é o ano mais afetado** — tem
  11.096 acórdãos contra 18.577 em 2025, porque o ano está em curso. Toda afirmação sobre jurisprudência
  recente carrega essa data de corte. Retomar é uma linha, e a primeira execução recupera todo o intervalo,
  porque o diff é por registro e não por janela de tempo.
- ~~Caracteres por token e tempo de embedding em CPU nunca foram medidos~~ — resolvido em 2026-08-15
  ([plano-fase-2.md §2.5](plano-fase-2.md)): **3,81 caracteres por token**, 484 tokens por chunk, e
  9,32 chunks/s em CPU com modelo de 384 dimensões. A estimativa antiga de 3,5 estava 8% baixa. A caixa da
  Fase 0 continua marcada como estava; não mexi na marcação de fase fechada.
- ~~40,3% dos chunks passam de 512 tokens e são truncados pelo modelo~~ — **resolvido em 2026-08-19**
  ([D-035](DECISOES.md)): a etapa 8 rechunkou o corpus com alvo 1.200 e teto 1.800, o que derruba a
  truncagem para **1,4%**, e mediu. **O recall de acórdão não se mexeu** (empate pareado, z = 0,7), o de
  trecho piorou, e a versão nova custa 1,67× de chunks e 8× de latência na perna lexical. A assimetria
  entre as pernas existe e é pequena demais para aparecer no resultado. O texto original da pendência
  segue abaixo, porque o raciocínio dela é que gerou a medição:
- **40,3% dos chunks passam de 512 tokens e são truncados pelo modelo — mas isso custa 4,4% dos tokens**,
  medido na etapa 5 ([D-032](DECISOES.md)). O texto além do corte continua visível para a perna lexical e
  some para a vetorial, e a fusão herdaria a assimetria sem reportar. **O que mudou é o tamanho dela**: a
  mediana estoura o limite por poucos tokens, não por centenas. Continua sendo o argumento para a etapa 8
  medir um alvo de chunk menor — agora sabendo que o teto do ganho é pequeno. (Os 38,3% de
  [§2.5](plano-fase-2.md) eram sobre 256 chunks do corpus inteiro; 39,6% com `QUORUM`, 40,3% no recorte de
  P-3, sobre 2.000.)
- **A Fase 5 contava com a súmula como âncora de `consolidado`, e nenhuma das 2.423 teses do recorte traz
  `NUMSUMULA`** — confirmado na carga de 16/08 sobre o arquivo inteiro: as 230 teses com súmula são todas
  anteriores a 2022. Cinco do recorte trazem `PARADIGMATICO = 'SUMULA'`, o que é pista e não vínculo. O
  elo terá de vir do arquivo de súmulas — 800 KB, no mesmo manifesto, ainda não baixado.
- ~~O CSV da Jurisprudência Selecionada (112 MB) foi baixado só para medir, fora de `dados/`~~ — resolvido
  em 2026-08-16: `./teiu avaliacao carregar` o baixa pelo caminho versionado, e ele está em `dados/`
  (agora 2,09 GB no total, e igualmente preservável).
- **Três teses do recorte não têm gold de trecho** ([D-029](DECISOES.md)), e a causa está diagnosticada:
  a janela de 80 caracteres cai sobre uma edição do editor (`[contratada]`, `[...]`). Elas entram no
  relatório da etapa 2 e sairão do denominador de recall de trecho, nunca em silêncio. Uma sonda de reserva
  mais curta resgataria as três e foi **rejeitada** — misturaria duas definições de gold na mesma tabela.
- **O TCU anonimiza nomes no `EXCERTO` da Jurisprudência Selecionada, e não no inteiro teor** — achado de
  passagem no diagnóstico das não-localizadas: `[farmácia]`, `[responsável]`, `[contratada]` aparecem no
  gabarito, e o nome real está no acórdão que o corpus carrega. Não muda nada na Fase 2, mas é dado novo
  para a decisão de LGPD que bloqueia a Fase 3: a busca vai recuperar o nome que o próprio TCU escolheu
  omitir na versão editorial.
- **O p95 da perna lexical é 0,66 s sobre as 2.423 teses** (era 0,55 s em 120), acima dos 300 ms que P-5
  pôs como gatilho de contingência, e o **pior caso é 5,44 s** — que só apareceu na varredura completa. O
  gatilho **não disparou**: ele dizia "se a seleção por raridade não conseguir", e ela consegue — limiar
  de 0,5% fechava em 0,29 s de p95 na amostra de 120. O padrão gasta esses milissegundos para não gastar
  os 5 pontos de recall@20 que separam as duas configurações ([D-030](DECISOES.md)). Se a API precisar do
  p95 abaixo de 300 ms, a troca é uma linha; o BM25 continua sendo o plano que compra as duas coisas.
  **A etapa 6 mudou a leitura disto** ([D-033](DECISOES.md)): o p95 da perna vetorial é **0,06 s** — onze
  vezes dentro do orçamento. Numa busca híbrida quem gasta o tempo é o `tsvector`, e a contingência de P-5
  passa a ser sobre a perna lexical especificamente, não sobre "a busca".
- ~~O índice HNSW custa 5,7 pontos de recall@20~~ — tratado em 2026-08-17 na etapa 7
  ([D-034](DECISOES.md)): a varredura de `ef_search` devolve **4,1 dos 5,7 pontos por 11 ms** (42,8% a
  `ef_search` 300, **46,9% a 1000**, com a mediana do banco indo de 24 ms para 35 ms). O 1,6 ponto que
  sobra até a busca exata custa cinco vezes a latência (184 ms) e fica como teto de referência. `m` e
  `ef_construction` **não** foram varridos — mexer neles exige reconstruir o índice, e a etapa 8 já vai
  reconstruí-lo por outro motivo; é lá que a varredura deles cabe de graça.
- **A perna lexical está 3,4× mais lenta do que na etapa 4, e a causa é hipótese, não medição.** Mesma
  configuração, mesmas 2.423 consultas: **0,82 s de mediana contra 0,24 s**, e **sem esquentar ao longo da
  rodada** (0,82 s no 1º quarto, 0,91 s no 4º), o que descarta cache frio. O que mudou no banco entre as
  duas medições foram os **2,3 GB de vetores e índice HNSW** disputando page cache com os 6,78 GB de
  corpus. **Não foi isolado por experimento** — isolar exigiria medir a perna lexical num banco sem os
  vetores. É a pendência de latência mais cara que a fase tem, porque **a fusão herda essa mediana**
  (0,86 s, dos quais 0,03 s são a perna vetorial), e porque ela recoloca o gatilho de P-5 em cima da perna
  lexical dentro da busca híbrida. **A limpeza de 19/08 não isola a hipótese**: os 18,7 GB que saíram
  eram os experimentos da etapa 8, e os 2,4 GB de vetor mais 1,3 GB de índice que ficaram são exatamente os
  suspeitos. O banco voltou ao tamanho da etapa 7 — que é onde a medição de 0,82 s foi feita —, não ao da
  etapa 4. Isolar exige medir a perna lexical num banco sem os vetores adotados.
- **O viés do acórdão grande é pior na perna vetorial**: 48,7% de recall@20 nos de 41+ chunks contra 23,4%
  nos de 5–12 — **2,08×**, contra 1,45× da perna lexical. E o viés de colegiado também: Plenário/câmaras
  passa de 2,0× para 2,2×. As duas pernas ranqueiam por chunk, mas a vetorial premia mais a repetição
  temática dentro do mesmo documento. Aviso direto para o desenho da fusão (P-6) — que a etapa 7
  **não** resolveu: a fusão herda o viés das duas pernas, e P-6 continua ordenando acórdão pelo melhor
  chunk, nunca pela soma, que é a única defesa que existe hoje. Normalizar por tamanho continua candidato,
  e não foi medido.
- ~~A etapa 8 vai ter duas versões de chunking vivas, e elas não podem dividir o mesmo rótulo de modelo~~ —
  **resolvido em 2026-08-19** ([D-035](DECISOES.md)), e era pior do que a pendência dizia: não era risco
  futuro, era bug vivo desde a etapa 6, porque `./teiu embeddar --sem-prefixo` já escrevia sob o mesmo
  rótulo contra os mesmos `chunk_id`. `chunk_embeddings_*` ganhou `versao_pipeline` e `com_prefixo` com
  **chave estrangeira composta** (migração 006), e índice parcial que não isola a variante é derrubado
  (migração 007) e reprovado por `./teiu verificar`. O texto original:
- **A etapa 8 vai ter duas versões de chunking vivas, e elas não podem dividir o mesmo rótulo de modelo.**
  A tabela de embeddings não tem coluna de versão — o `chunk_id` já é de uma versão só —, mas duas versões
  embeddadas sob o mesmo `modelo` cairiam no mesmo espaço vetorial e no mesmo índice HNSW, e metade dos
  vizinhos de qualquer consulta viria do experimento errado, sem sintoma. `./teiu verificar` reprova a
  mistura desde a etapa 6; o que falta decidir é como o rótulo carrega a versão.
- **Descartar uma versão de chunking não tem caminho de CLI.** `indexacao.apagar_versao` existe e é o que a
  limpeza usou, mas o único comando que a chama é `./teiu chunkar --refazer`, que apaga **e reconstrói** —
  quem quiser só descartar precisa escrever Python. Não é urgente (é operação rara, e a chave estrangeira
  composta faz os vetores saírem em cascata sozinhos), mas é uma operação destrutiva que hoje só existe
  fora da interface que o projeto documenta. Um `./teiu chunkar --descartar` resolveria, e cabe na etapa 9
  ou depois.
- **`relatorios/` está no `.gitignore`, e é lá que mora tudo que a fase mediu.** São os relatórios de cada
  etapa e, o que pesa mais, os **materiais de fusão** (`.jsonl`, ~15 MB cada) — o artefato que a etapa 7
  inventou justamente para que revarrer não custasse outra passada de banco. Sem eles, reproduzir qualquer
  número da fase exige remedir: 40 min por braço na etapa 8, mais de uma hora nas etapas 4 e 6. Eles
  existem em um disco só, e o WSL reiniciou duas vezes durante a etapa 8. Versionar o diretório inteiro é
  ruim (são ~60 MB e crescem), mas os materiais e os `.csv/.json` de execução são a memória experimental do
  projeto e hoje não têm cópia. Decidir: versionar só os materiais, ou copiá-los para fora da máquina. **A limpeza de 19/08 subiu o preço disto**: os dados dos
  três braços da etapa 8 saíram do banco, então os quatro `.jsonl` passaram a ser a **única** cópia do que
  aqueles experimentos mediram. Refazer o braço A custaria 3 h 23 de placa mais o índice.
- **A regra de seleção da varredura compara o padrão só com o argmax global, e a tolerância dela mede só
  MRR.** Foi o que escondeu o `k` 200 na etapa 7 ([D-035](DECISOES.md)): o argmax era `w 3 · k 500`, que
  empatava em MRR e perdia recall, a regra manteve o padrão corretamente *segundo o que ela olha*, e o
  ponto `w 1 · k 200` — que domina o padrão em **todas** as métricas — nunca foi isolado. A etapa 8 mudou
  o padrão em vez da regra, porque mexer no critério de seleção pede medição própria. Fica aberto: uma
  regra que também procurasse pontos que dominam o padrão acharia isto sozinha.
- ~~Sobraram ~15 GB de experimento perdedor no banco~~ — **resolvido em 2026-08-19**: saíram 18,7 GB e o
  banco fechou em **9.568 MB**, com um índice HNSW vivo em vez de quatro. `./teiu verificar` passa nas 17
  invariantes e o material do braço A reemite os números da etapa 8 em 4,3 s sem os vetores no banco. Uma
  correção ao texto abaixo, que segue preservado: **o comando do braço B estava errado** — `chunkar
  --refazer` apaga e reconstrói; descartar é `indexacao.apagar_versao`, que não tem caminho de CLI. O
  texto original:
- **Sobraram ~15 GB de experimento perdedor no banco, e eles têm de sair — decidido, falta executar.**
  O banco está em **28 GB** e a configuração adotada usa menos de metade disso. Não atrapalha correção
  nenhuma, mas atrapalha a única coisa que a fase ainda mede mal: **page cache**. A máquina tem 7,6 GB de
  RAM, a pendência da latência da perna lexical continua sem causa isolada, e toda medição de latência da
  etapa 9 em diante roda contra um banco inflado por experimentos que já responderam a pergunta deles.

  O que sai, o que fica, e o comando de cada um:

  | descartar | ocupa | comando |
  |---|---:|---|
  | 768 dimensões (braço A) | 2.335 MB de tabela + **2.329 MB** de índice | `DROP INDEX chunk_emb_768_hnsw_e5b_c2a1800s1;` e `TRUNCATE chunk_embeddings_768;` |
  | sem prefixo (braço C) | ~1.038 MB + **1.253 MB** | `DROP INDEX chunk_emb_384_hnsw_e5s_c2a1800s1_sp;` e `DELETE FROM chunk_embeddings_384 WHERE com_prefixo = false;` |
  | chunking de 1.200 (braço B) | 2.009.851 vetores + **2.233 MB** de índice, mais **62,5% dos 6.890 MB** de `acordao_chunks` | `DROP INDEX chunk_emb_384_hnsw_e5s_c2a1200m1800s1;` e `./teiu chunkar --refazer --alvo 1200 --maximo 1800` (a FK composta da migração 006 apaga os vetores em cascata) |

  **Fica** a configuração adotada: `c2-a1800-s1` com `intfloat/multilingual-e5-small`, `com_prefixo = true`
  e o índice `chunk_emb_384_hnsw_e5s_c2a1800s1` (1.331 MB).

  **Antes de apagar**, conferir que os materiais de fusão dos três braços estão salvos — é o que permite
  reemitir qualquer número da etapa 8 sem remedir (`fase2-fusao-20260818-1851`, `20260818-2056` e
  `20260819-1634`, mais o `20260817-2244` da etapa 7). Eles não estão versionados; ver a pendência do
  `.gitignore` acima. **Depois de apagar**, rodar `./teiu verificar` e `VACUUM FULL`/`ANALYZE` — sem o
  `VACUUM` o espaço volta para o Postgres e não para o disco.

  Só então a etapa 9 mede latência num banco que representa o sistema que vai ser servido.
- **O conjunto de avaliação é feito de enunciados, e enunciado não é consulta de gente.** Ele é texto
  editorial denso, com muito termo raro; a consulta digitada tem poucos, e cai em caminhos da seleção que
  as 120 teses da sondagem nunca exercitaram — foi assim que um caminho de 15,4 s passou pela grade
  inteira sem aparecer ([D-030](DECISOES.md)). Recall medido neste gabarito continua valendo como régua
  de comparação entre configurações; **como previsão do que JUR02 vai entregar a um usuário, não.**
  Nenhuma medição desta fase corrige isso: exigiria consultas escritas por gente, com julgamento humano.
  A varredura completa da etapa 4 deu tamanho ao caminho: **67 das 2.423 teses (2,8%) caem na regra de
  borda "só termos comuns"**, contra zero das 120 da sondagem. Continua sendo o caminho que a consulta
  digitada por gente exercita, e o gabarito quase não.
- ~~A sondagem de §2.4 não se reproduz: 40,8% de recall@20 contra os 56,7% relatados~~ — resolvido em
  2026-08-17 ([D-031](DECISOES.md)): sobre as 2.423 teses, **44,7% naquela configuração e 39,7% no padrão
  adotado**. Os 57% saem de circulação; a régua da fase é 39,7%.
- **Toda média desta fase é média de duas populações que não se parecem.** O Plenário recupera 52,8% no
  top-20 e as câmaras ~26%, e o Plenário é metade do gabarito. Não é defeito a consertar — é viés do
  conjunto de avaliação ([§2.1](plano-fase-2.md)) —, mas comparar duas configurações exige que as duas
  vejam a mesma mistura, e comparar com qualquer número de fora exige saber disso.
- **O ranqueamento por chunk favorece o acórdão grande**: 46,4% de recall@20 nos de 41+ chunks contra
  32,1% nos de 13 a 40. O agrupamento por acórdão é apresentação (P-6), então um documento de 200 chunks
  compra mais bilhetes que um de 6 na mesma loteria. Fica como aviso para o desenho da fusão da etapa 7 —
  e como candidato a normalização por tamanho, se a etapa 7 mostrar que isso custa MRR.
- **A rodada de avaliação custa 76 minutos e depende do cache de página.** Com o contêiner recém-subido, a
  mesma consulta leva 3,83 s contra 0,23 s; o comando descarta 50 consultas de aquecimento antes de medir
  e declara isso. Comparar latências entre rodadas exige que as duas tenham aquecido — e uma rodada logo
  depois de `docker compose up` não serve para nada além de recall.
- **A numeração D-028…D-038 que o plano da Fase 2 pré-alocou para P-1…P-11 não vale.** A ordem de execução
  de §15 não é a ordem das propostas — P-9 foi a primeira a ser implementada e virou D-028. O preâmbulo de
  §3 do plano foi corrigido e as setas `(→ D-0NN)` saíram dos títulos; o número passa a ser atribuído no
  registro.
- **O WSL2 está limitado a 7,6 GB de RAM porque não há `.wslconfig`** — a máquina Windows tem 15,8 GB, e o
  padrão do WSL é reservar metade. **Não é para mexer agora**: com 5,5 GB disponíveis, a alavanca mais
  direta é subir `shared_buffers` de 128 MB para 1 GB, que não exige tocar no WSL. O `.wslconfig` fica
  como reserva, com dois gatilhos registrados em [plano-fase-2.md §14.1](plano-fase-2.md) — e exige
  `wsl --shutdown`, que derruba os containers. **A etapa 6 desinflamou os dois gatilhos**: o índice de 384
  dimensões construiu em 2 min 55 s com 2 GB de `maintenance_work_mem`, e a latência quente da perna
  vetorial é 24 ms mesmo com o índice (1,3 GB) fora do `shared_buffers` (128 MB).
- **A construção paralela do HNSW aloca o `maintenance_work_mem` no `/dev/shm` do contêiner**, e não na
  memória do processo. Achado na etapa 6 ([D-033](DECISOES.md)): 2 GB pedidos contra 1 GB de `shm_size`
  dão `could not resize shared memory segment … No space left on device` — **um erro de disco falando de
  RAM**, numa máquina com 933 GB livres. O `docker-compose.yml` está em `shm_size: 3gb`; quem subir o
  `--memoria` acima disso precisa subir os dois juntos, ou usar `./teiu indexar --workers 0`.
- **Ambiente de desenvolvimento: fica no WSL, decidido.** A GPU funciona lá dentro (medido), o projeto
  está no disco nativo do Linux a 4,0 GB/s, e o Docker no Windows rodaria dentro do WSL de qualquer forma.
  Migrar custaria o `./teiu`, o `cron` e os caminhos de arquivo, em troca de nada que tenha sobrevivido à
  medição.
- ~~A GPU não está configurada no projeto~~ — resolvido em 2026-08-17 ([D-032](DECISOES.md)):
  `requirements-ml.txt` versionado, `torch==2.13.0+cu126`, e `./teiu embedding aferir` medindo a placa pelo
  virtualenv do projeto. **Custou 6,4 GB de dependência**, não os ~3,5 GB estimados, mais 977 MB de pesos
  em cache. Nada precisou ser instalado no Windows.
- **A instalação com CUDA tem uma armadilha silenciosa, e ela está documentada no topo do
  `requirements-ml.txt`**: com `--extra-index-url` e um intervalo de versão, o pip prefere o PyPI — que
  publica torch compilado para CUDA 13 — e o driver desta máquina fala CUDA 12.6. Instala limpo, roda, e
  responde `torch.cuda.is_available() == False` dentro de um `UserWarning`. Por isso a versão está presa.
  Quem for instalar numa máquina com driver mais novo (ou sem placa) precisa mexer nessas duas linhas.
- ~~[D-003](DECISOES.md) diz "rodando local, em CPU", e essa parte da frase está errada~~ — corrigido em
  2026-08-17 por [D-032](DECISOES.md), que registra a correção sem reescrever D-003 (o arquivo é
  append-only). A decisão de fundo — modelo aberto, local, sem rede no caminho da busca — continua inteira,
  e ficou mais forte: a consulta embedda em 8,7 ms na placa e 23,3 ms na CPU.
- **Os CSVs em `dados/` (1,97 GB) devem ser preservados**: são eles que reconstroem o banco do zero sem
  rebaixar nada do TCU.
- ~~Dependências em `vendor/` em vez de virtualenv~~ — resolvido em 2026-08-15 ([D-017](DECISOES.md));
  `vendor/` foi removido do disco.

### Decisões suas, ainda em aberto

Nenhuma bloqueia a Fase 2.

| Decisão | Bloqueia |
|---|---|
| Licença de uso dos dados abertos do TCU | Fase 6 (exportação redistribui conteúdo) |
| Postura sobre dados pessoais / LGPD | Fase 3 (busca pública sobre campos com nomes) |
| Conjunto de referência de ~30 teses classificadas | Fase 5 |
| Formato ABNT para acórdão de tribunal de contas | Fase 6 |

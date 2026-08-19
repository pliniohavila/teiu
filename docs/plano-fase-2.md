# Plano da Fase 2 — Busca híbrida, avaliação e API

*Escrito em 15/08/2026, depois de fechada a Fase 1.*

Detalha a Fase 2 de [plano-desenvolvimento.md](plano-desenvolvimento.md): *busca híbrida e API (JUR02,
JUR03, JUR04)*. Entrega prevista: **busca funcionando com recall medido, não presumido.**

O corpus está congelado na publicação de 14/08/2026 ([D-026](DECISOES.md)), o que é condição de trabalho
desta fase e não um acidente: tudo aqui é comparação entre configurações, e uma base que se move
introduziria variação que não é a que se quer medir.

---

## 1. Critério de pronto

A fase termina quando estas seis afirmações forem verificáveis por comando:

1. `./teiu buscar "texto livre"` devolve trechos com a âncora completa de JUR07 — acórdão, colegiado,
   relator, data, seção, offsets e trecho literal — e `GET /busca` devolve exatamente o mesmo.
2. Filtros de processo, relator, intervalo de datas, colegiado, tipo de processo e seção combinam entre si
   e com a busca. Intervalo é parametrizável, não fixo em N anos (JUR03).
3. `./teiu avaliar` produz recall@k e MRR contra a Jurisprudência Selecionada, com corpus, versão de
   chunking, modelo e parâmetros de fusão carimbados no relatório — repetível.
4. Existe número medido para: tempo de embedding, tamanho do índice, latência p50/p95 de cada perna e da
   fusão.
5. As duas decisões provisórias que a Fase 1 deixou em aberto — o prefixo determinístico
   ([D-002](DECISOES.md)) e o alvo de 1.800 caracteres ([D-019](DECISOES.md)) — são respondidas com
   números, confirmadas ou revistas.
6. Toda resposta da API continua satisfazendo a invariante da Fase 1: o trecho devolvido é literalmente
   `secao.texto[char_inicio:char_fim]`. `./teiu verificar` ganha essa conferência no caminho da busca.

O que a fase **não** faz: interface web (Fase 3), nenhuma chamada de LLM (Fases 4 e 5), nenhuma exportação
(Fase 6). E não promete que as duas pernas da busca cubram exatamente o mesmo material — ver P-3.

> **As seis afirmações são verificáveis desde 19/08/2026, e a fase está fechada** — ver a etapa 10 em
> [§18](#18-resultados-por-etapa) e [D-037](DECISOES.md#d-037).
>
> | | como se verifica hoje |
> |---|---|
> | 1 | `./teiu buscar "texto"` e `GET /busca?q=texto` — os dez campos da âncora em `test_api`, e a mesma `fusao.fundir` nos dois caminhos |
> | 2 | os sete filtros de §9, combináveis, em `test_filtros` e `test_busca`; o intervalo é `de`/`ate`, inclusivo e independente |
> | 3 | `./teiu avaliar --fundir` com o cabeçalho obrigatório de §11 e os três cortes — a última rodada é `relatorios/fase2-avaliacao-20260819-1936.txt` |
> | 4 | embedding 1 h 21 min (etapa 6), índice 1.331 MB (etapa 6), latência por perna no relatório de avaliação **e da requisição inteira** em `./teiu servir --aferir` (etapa 10) |
> | 5 | [D-035](DECISOES.md#d-035): o prefixo se paga (sem ele, z = −5,2) e o alvo de 1.800 fica (o de 1.200 empata cobrando 1,67× de tudo) |
> | 6 | a invariante "trecho servido é fatia literal" em `./teiu verificar`, rodando três buscas de verdade pelo caminho da API |
>
> **A afirmação nº 4 é a que a etapa 10 mudou de significado.** Ela pedia p50/p95 "de cada perna e da
> fusão", e até a etapa 9 a latência da fusão era a **soma** das pernas medidas isoladamente — a conta certa
> para comparar configurações e a errada para prometer tempo de resposta. A etapa 10 mediu a requisição, e a
> diferença não é pequena: a perna vetorial custa 40 ms sozinha e 490 ms dentro da requisição. O critério
> está cumprido pelas duas leituras, e as duas estão no relatório.

---

## 2. Medições novas, feitas para escrever este plano

Oito verificações contra a base de avaliação, contra o corpus e contra a máquina. **Quatro derrubam
premissas do plano de desenvolvimento**, e a oitava derruba três das minhas.

> **Ordem de leitura.** §2.1 a §2.7 foram escritas supondo que o embedding rodaria em CPU, porque foi
> assim que a Fase 0 e o plano de desenvolvimento sempre trataram o assunto ([D-003](DECISOES.md) diz "em
> CPU" com todas as letras). **§2.8 mostra que esta máquina tem uma GPU, e que ela funciona** — o que
> reduz o custo do embedding em ~27× e reordena a fase. Os números de CPU de §2.5 continuam aqui porque
> são verdadeiros e porque a máquina de destino pode não ter placa; mas as decisões de §3 são tomadas
> sobre §2.8.

### 2.1 O conjunto de avaliação é bem menor do que "111 MB" sugere ⚠️

[D-011](DECISOES.md) descreve a Jurisprudência Selecionada como "~111 MB de pares consulta→documento". Os
111 MB são reais; o número de pares, não. Baixado e contado:

| | |
|---|---:|
| Teses no arquivo inteiro (1992–2026) | **17.754** |
| Teses com `ANOACORDAO` ≥ 2022 | **2.423** (13,6%) |
| Acórdãos distintos que elas citam | **2.169** |
| Mapeados para o banco por `(num, ano, colegiado)` | **2.169 — 100%, sem ambiguidade** |
| Chunks nesses 2.169 acórdãos | **131.958** |

Os 111 MB vêm do `EXCERTO`, cuja mediana é de 7.452 caracteres. O `ENUNCIADO` — que é a consulta — tem
mediana de 377.

Duas consequências. A primeira é boa: o casamento é **perfeito**, 2.169 de 2.169, sem chave ambígua — a
tripla número/ano/colegiado identifica acórdão no TCU, e o recorte 2022+ contém todos os que a base
seleciona. A segunda é de dimensionamento: 2.423 consultas é um conjunto de avaliação decente, mas é
pequeno o bastante para que a estratificação importe. Ele não é uma amostra aleatória do corpus:

| Colegiado | Teses | Corpus |
|---|---:|---:|
| Plenário | 1.209 (49,9%) | 13.434 acórdãos (13,1%) |
| Primeira Câmara | 663 (27,4%) | 48.284 (47,2%) |
| Segunda Câmara | 551 (22,7%) | 40.585 (39,7%) |

O Plenário está **quatro vezes sobre-representado**. É esperado — a seleção editorial busca o que forma
entendimento —, mas significa que recall medido nesse conjunto é recall em jurisprudência editorialmente
selecionada, não em "qualquer acórdão do TCU". A distinção precisa aparecer no relatório de avaliação, não
só aqui.

Nenhuma das 2.423 teses tem `NUMSUMULA` preenchido, e 158 são marcadas como `PARADIGMATICO`. O primeiro
número interessa à Fase 5, que contava com a súmula como âncora de `consolidado`: no recorte, esse vínculo
vem vazio e terá de ser buscado no arquivo de súmulas, que é outro download.

### 2.2 O `EXCERTO` casa com o corpus — em pedaços, não inteiro ✅

Pendência nº 6 de [referencias-externas.md](referencias-externas.md): saber se o HTML embutido impede
casar o `EXCERTO` com o inteiro teor. Medido em 300 teses de 2022+, com quatro sondas literais de 80
caracteres por excerto, extraídas a 20%, 40%, 60% e 80% do texto limpo:

| Resultado | Teses | |
|---|---:|---:|
| As quatro sondas casam literalmente | 157 | 52,3% |
| Casa em parte (uma a três sondas) | 141 | 47,0% |
| Nenhuma sonda casa | **2** | **0,7%** |
| O excerto inteiro é uma fatia contígua | 0 | 0% |

Isto é: **a limpeza de HTML da Fase 1 é compatível com a da base de teses** — o texto bate caractere a
caractere. O que não bate é a contiguidade: o `EXCERTO` é uma montagem editorial, com rótulos ("Voto:"),
elisões e trechos costurados de pontos distintos do documento. Por isso 47% casam parcialmente e nenhum
casa inteiro.

Onde as sondas caem, quando caem:

| Seção | Sondas | Participação nos chunks do corpus |
|---|---:|---:|
| **VOTO** | 887 | 17,9% |
| RELATORIO | 224 | **62,9%** |
| ACORDAO | 18 | 13,8% |
| DECLARACAOVOTO · VOTOMINISTROREVISOR · VOTOCOMPLEMENTAR · SUMARIO | 25 | 0,6% |

**78% do que a base seleciona está no `VOTO`, que é 18% dos chunks; e o `RELATORIO`, que é 63% dos chunks,
responde por 20% das sondas.**

Enquanto o embedding custava 36,5 horas, esta medição sustentava deixar o `RELATORIO` de fora da perna
vetorial. §2.8 tirou o custo da mesa e P-3 foi reescrita — mas o número continua importando por outro
motivo, que não some: **o gabarito de [D-011](DECISOES.md) mede a busca no `VOTO` muito melhor do que no
resto do documento**, porque é de lá que o TCU extrai tese. É a advertência que §11 obriga a repetir em
todo relatório.

### 2.3 A perna lexical não funciona como está escrita no plano ⚠️

O plano de desenvolvimento diz: "`ts_rank_cd` sobre `tsv` + distância de cosseno no `pgvector`, fundidas
por RRF". A primeira metade não sobrevive ao contato com o corpus.

Uma tese tomada ao acaso vira 41 lexemas. Com todos eles em `OR`:

| | |
|---|---:|
| Chunks que casam | **1.196.567 de 1.224.449 — 97,7%** |
| Tempo só para contá-los | 3,2 s |
| Tempo para ordenar por `ts_rank_cd` e devolver 20 acórdãos | **142,0 s** |
| Posição do acórdão correto | **fora do top-20** |

O motivo é estrutural e não tem conserto por ajuste: **`ts_rank_cd` não tem suporte de índice.** O GIN
resolve o `@@`; o ranqueamento é calculado linha a linha sobre tudo que casou. Uma consulta em linguagem
natural, que é o caso de uso de JUR02, casa quase o corpus inteiro.

Há um agravante que é obra nossa. O prefixo contextual de [D-002](DECISOES.md) põe em **todo** chunk as
palavras "Acórdão", "sessão", "processo", "Rel.", "TCU", "trecho" e "seção". Medido num levantamento de
`ts_stat` sobre 3% dos chunks (36.834 chunks, 144.564 lexemas distintos), sete lexemas aparecem em 100%
deles:

```
trech · sessa · acorda · seca · tcu   36.834 / 36.834
process · rel                         36.829 / 36.834
```

Qualquer consulta jurídica contém pelo menos um deles. O prefixo, que existe para ajudar a recuperação,
é também o que garante que a perna lexical ingênua varra o corpus todo. O peso `B` de
[D-021](DECISOES.md) resolve o *ranqueamento*, não o *casamento*: peso baixo não impede a linha de entrar
na conta.

### 2.4 Com seleção por raridade, a perna lexical fica utilizável — e sozinha já recupera 57% ✅

Mesma consulta, mesmo corpus, mudando só a seleção de termos: mantidos apenas os *K* lexemas mais raros do
`ENUNCIADO` segundo a tabela de frequência amostrada, ordenado por `ts_rank_cd` e agrupado por acórdão.
60 teses sorteadas de 2022+, busca sobre os 1.224.449 chunks:

| *K* | mediana | p90 | recall@1 | recall@5 | **recall@20** | MRR |
|---:|---:|---:|---:|---:|---:|---:|
| **8** | **0,86 s** | 3,73 s | 8,3% | 28,3% | **56,7%** | 0,184 |
| 12 | 3,09 s | 9,21 s | 10,0% | 26,7% | **58,3%** | 0,187 |
| 20 | 19,33 s | 46,29 s | 6,7% | 30,0% | **56,7%** | 0,183 |

Três leituras, e as três mudam o plano.

**Existe linha de base, e ela é alta.** Só com o `tsvector` que a Fase 1 já construiu — sem um único
embedding, sem uma hora de CPU — **57% das teses recuperam o acórdão de origem no top-20**. Com 60
consultas o erro padrão é de ~6 pontos, então o número honesto é "entre 50% e 63%"; a etapa 4 de §15
refaz a conta sobre as 2.423.

> **A etapa 4 refez, e os 57% não se sustentam:** 39,7% no padrão adotado e **44,7% nesta mesma
> configuração**, sobre 2.423 teses ([§18](#18-resultados-por-etapa),
> [D-031](DECISOES.md#d-031)). O intervalo "entre 50% e 63%" estava errado inteiro, e o motivo mais
> provável é a `lexema_df` amostrada em 3% dos chunks que esta sondagem usou — ela ordena a raridade pior,
> e a seleção de termos é toda baseada nessa ordem. **A linha de base existe e continua sendo o ponto do
> parágrafo; ela é de dois quintos, não de três quintos.** Mas a ordem de grandeza está estabelecida, e **é contra ela que a perna
vetorial terá de se justificar** — não contra zero, como o plano de desenvolvimento implicitamente supunha.

**Mais termos não recuperam mais.** De *K*=8 para *K*=20, o recall não se move (56,7% → 56,7%) e a
latência multiplica por 22. O sinal está inteiro nos poucos termos raros; os demais só acrescentam
candidatos e custo. É o oposto exato da intuição que produziu o `OR` de todos os lexemas de §2.3.

**A precisão no topo é ruim, e é aí que a perna vetorial deve entrar.** Recall@1 de 8% contra recall@20 de
57% quer dizer que o documento certo quase sempre está no balaio e quase nunca no topo. Esse é o perfil
clássico de quem precisa de fusão e, eventualmente, de re-ranking — e diz onde olhar: o ganho da Fase 2
está em MRR e nDCG@10, não em recall@20.

Falta latência: 0,86 s de mediana e 3,73 s de p90 ainda não são uma API. O teto de candidatos de §6 era a
peça que faltava — e foi medido.

**O teto de candidatos resolve, e resolve melhor do que encolher o corpus.** Mesmas 40 consultas, mesmos
8 termos raros, três configurações:

| Configuração | Mediana | p90 | **Pior caso** |
|---|---:|---:|---:|
| 2022+ — 1.224.449 chunks, sem teto | 1,56 s | 5,82 s | **13,72 s** |
| 2024+ — 668.938 chunks, sem teto | 0,48 s | 1,81 s | 2,24 s |
| **2022+ — 1.224.449 chunks, teto de 20.000 candidatos** | **0,28 s** | **0,42 s** | **0,45 s** |

A leitura é direta: **cortar 45% do corpus deixa a busca 3,3× mais rápida; pôr um teto de candidatos e
manter o corpus inteiro deixa 5,6× mais rápida.** A técnica vale mais que o tamanho da base — e é uma
resposta útil para a pergunta, que sempre volta, de encolher o recorte temporal para ganhar desempenho.

O que mais importa nessa tabela não é a mediana, é a última coluna. Sem teto, a pior consulta de 40 leva
**13,7 segundos**; com teto, **0,45 s** — e a distância entre mediana e p90 quase desaparece. Uma busca
que às vezes demora catorze segundos é uma busca quebrada, mesmo que a mediana seja boa.

*O que ainda não foi medido, e não se deve esquecer:* o teto corta candidatos em ordem física, não em
ordem de relevância — o Postgres para de procurar depois de 20.000 acertos, sem olhar quais. Nada garante
que os melhores estavam nos primeiros 20.000. **A latência está resolvida; o efeito sobre o recall é a
etapa 3 de §15.**

> **A etapa 3 mediu, e o teto está descartado** — ver [§18](#etapa-3--como-limitar-os-candidatos-da-perna-lexical-p-5-16082026) e
> [D-030](DECISOES.md#d-030). A ressalva do parágrafo acima era a coisa certa a desconfiar, e o preço é
> maior do que "alguns dos melhores ficam de fora": a varredura por bloco interrompida faz o conjunto de
> candidatos cair quase inteiro dentro de **um único ano** do corpus. A linha do teto nesta tabela mede
> uma busca que já não é sobre o mesmo corpus das outras duas — e a comparação "cortar 45% do corpus
> contra manter o corpus inteiro com teto" comparava, sem saber, duas formas de encolher o corpus.

### 2.5 Embedding em CPU custa dias, não horas ⚠️

> **Superada em parte por §2.8.** Os números de velocidade desta seção valem para CPU, e a máquina tem
> GPU — o que os torna o caminho de reserva, não o principal. **O que continua valendo integralmente é a
> medição do tokenizer**, no fim da seção: 3,81 caracteres por token e 38,3% dos chunks truncados são
> propriedades do modelo, e nenhuma placa de vídeo muda isso.

A pendência aberta desde a Fase 0 — caracteres por token e tempo de embedding em CPU — fecha aqui, medida
sobre 256 chunks reais sorteados do banco (prefixo + texto, média de 1.844 caracteres), com
`sentence-transformers` em PyTorch, 8 threads:

| Modelo | Dim | Params | chunks/s | **Recorte inteiro** | RSS |
|---|---:|---:|---:|---:|---:|
| `multilingual-e5-small` | 384 | 118 M | **9,32** | **36,5 h** | 1,35 GB |
| `multilingual-e5-base` | 768 | 278 M | **3,25** | **104,7 h** | 1,97 GB |

E o tokenizer, finalmente medido:

| | |
|---|---:|
| **Caracteres por token** | **3,81** (a estimativa não verificada era 3,5) |
| Tokens por chunk (mediana de 1.844 chars) | **484** |
| **Chunks que passam do limite de 512 tokens** | **38,3%** |

Três coisas saem daqui.

**A primeira é o custo.** 36,5 horas de CPU para o modelo pequeno, 4,4 dias para o de 768 dimensões. É
serviço de uma vez só e retomável — mas o desenho da fase supõe iterar chunking, prefixo e modelo contra a
avaliação de [D-011](DECISOES.md), e nenhum laço de experimentação sobrevive a 36 horas por volta. Numa
máquina sem GPU, é este número que obrigaria a inventar um recorte de experimentação.

**A segunda é que não há atalho barato nesta máquina.** Quantização dinâmica em int8 pelas camadas
`Linear` — que o AVX-512 VNNI deste processador deveria favorecer — deu **8,90 chunks/s**, ligeiramente
*pior* que os 9,32 de fp32. E a escala com threads é fraca: 7,75 chunks/s com 4 threads, 9,32 com 8, e
**8,69 com 16** — o trabalho é limitado por banda de memória, não por núcleos, e o *hyperthreading*
atrapalha. Um caminho que ainda pode render — ONNX Runtime com int8 estático, ou OpenVINO — **não foi
medido**, e depois de §2.8 deixou de ter urgência: só interessa se um dia o corpus precisar ser embeddado
numa máquina sem placa.

**A terceira é a mais sutil, e ninguém a tinha visto:** o alvo de 1.800 caracteres de
[D-019](DECISOES.md) foi escolhido contra um orçamento de *caracteres*, e o modelo tem orçamento de
*tokens*. A 3,81 caracteres por token, 512 tokens são ~1.950 caracteres — e **38,3% dos chunks passam
disso e são truncados em silêncio**. O texto além do corte continua visível para a perna lexical, que lê o
`tsv` inteiro, e é invisível para a perna vetorial. As duas pernas passariam a enxergar corpora
diferentes, e a fusão RRF herdaria essa assimetria sem que nada no sistema a reportasse. Isso torna o alvo
de chunk uma decisão da Fase 2, e não mais só um parâmetro herdado.

### 2.6 A máquina tem 7,6 GB de RAM — e é isso que impõe o `halfvec` ⚠️

[STATUS.md](STATUS.md) projetava "~13 GB de banco ao fim da Fase 2" e pedia "`maintenance_work_mem`
folgado". Medido:

| | |
|---|---:|
| CPU | Intel i7-11800H — 8 núcleos, 16 threads, AVX-512 VNNI |
| **RAM total** | **7,6 GB** (4,7 livres, 2,0 de swap com 1,1 em uso) |
| Disco livre | 937 GB |
| Postgres | 16.15, **pgvector 0.8.6** |
| `shared_buffers` · `work_mem` · `maintenance_work_mem` | 128 MB · 4 MB · **64 MB** |

Não há folga a dar. 1,22 milhão de vetores de 768 dimensões em `float32` são 3,76 GB só de dados; o índice
HNSW sobre eles passaria de 4,5 GB, e construí-lo exige que caibam em `maintenance_work_mem` sob pena de
uma segunda passagem em disco. Numa máquina de 7,6 GB compartilhados com o próprio Postgres e com o
processo de embedding, isso não acontece.

A saída está toda dentro do pgvector 0.8.6, que suporta `halfvec` (ponto flutuante de 16 bits) tanto como
tipo de coluna quanto como classe de operador de índice:

| Configuração | Vetores | Índice HNSW (est.) | Cabe? |
|---|---:|---:|---|
| 768 `float32`, corpus inteiro | 3,76 GB | ~4,6 GB | **não** |
| 768 `halfvec`, corpus inteiro | 1,88 GB | ~2,3 GB | apertado |
| **384 `halfvec`, corpus inteiro** | **0,94 GB** | **~1,4 GB** | **sim** |

A perda de precisão de `halfvec` é irrelevante para vetores normalizados comparados por cosseno — três
casas decimais bastam para ordenar vizinhos —, e é reversível: o tipo da coluna muda com uma migração e um
`UPDATE`, sem re-embeddar. (§2.8 acabou confirmando isso por outro caminho: os vetores calculados em `fp16`
e em `fp32` têm cosseno de 0,9998 entre si.)

**O que esta seção decide, depois de §2.8:** o formato, não a dimensão. `halfvec` é o que torna 768 viável
e o que dá folga em 384. A escolha entre as duas dimensões passou a ser de qualidade — ver P-1.

### 2.7 O custo está todo na ingestão: a consulta embedda em 20 ms ✅

Latência de embeddar **uma** consulta, mediana de 30 execuções:

| Modelo | Mediana | p90 |
|---|---:|---:|
| `multilingual-e5-small` | **20,1 ms** | 27,3 ms |
| `multilingual-e5-base` | 61,3 ms | 76,8 ms |

Confirma [D-003](DECISOES.md) pelo lado que importava: manter o modelo local tira a rede do caminho quente
sem pôr nada de pesado no lugar. O orçamento de latência da busca é gasto no Postgres, não no modelo.

### 2.8 A máquina tem uma GPU, o WSL enxerga ela, e isso muda tudo ⚠️

O plano de desenvolvimento diz "modelo aberto rodando local, **em CPU**" desde a primeira versão
([D-003](DECISOES.md)), e ninguém tinha perguntado se havia alternativa. Há:

| | |
|---|---|
| Placa | **NVIDIA GeForce RTX 3050 Laptop**, 4 GB de VRAM (3,1 GB livres), *compute capability* 8.6 |
| Driver / CUDA | 560.70 / 12.6, com `/dev/dxg` e `libcuda.so` presentes em `/usr/lib/wsl/lib` |
| Acesso pelo WSL2 | **funciona** — `nvidia-smi` e `torch.cuda.is_available()` respondem de dentro do Linux |

Nada precisou ser instalado no Windows. O que faltava era a compilação certa do PyTorch: eu havia
instalado a de CPU. Medido sobre a mesma amostra de 512 chunks reais, lote de 32:

| Modelo | Dim | CPU (8 threads) | GPU fp32 | **GPU fp16** | Ganho sobre CPU |
|---|---:|---:|---:|---:|---:|
| `multilingual-e5-small` | 384 | 9,32 /s | 84,3 /s | **251,3 /s** | **27×** |
| `multilingual-e5-base` | 768 | 3,25 /s | 30,1 /s | **106,0 /s** | **33×** |

Traduzido em tempo de parede, para o corpus inteiro de 1.224.449 chunks:

| | CPU | **GPU fp16** |
|---|---:|---:|
| 384 dimensões | 36,5 h | **1 h 21 min** |
| 768 dimensões | 104,7 h | **3 h 13 min** |

**A meia-precisão é gratuita em qualidade, e isso foi conferido, não suposto.** Comparando os vetores de
fp16 com os de fp32 nos mesmos 256 chunks: cosseno **mínimo de 0,999757**, e **98,9% dos dez vizinhos mais
próximos são os mesmos**. Em troca, fp16 é 3× mais rápido e ocupa metade da VRAM.

E a VRAM cabe com folga, que era a dúvida legítima numa placa de 4 GB dividida com a tela do Windows:

| Configuração | Pico de VRAM | Livre na placa |
|---|---:|---:|
| 384 dim, fp16 | **407 MB** | 3,1 GB |
| 768 dim, fp16 | **894 MB** | 3,1 GB |
| 768 dim, fp32 | 1.734 MB | 3,1 GB |

Latência de uma consulta na GPU: **8,9 ms**, contra 20,1 ms na CPU. Irrelevante para a decisão — as duas
cabem no orçamento —, mas registra que a API não *precisa* da placa: pode embeddar consulta na CPU e
deixar a GPU livre.

**O que isto derruba, e é do meu próprio plano:**

1. **A justificativa de custo para deixar o `RELATORIO` de fora acabou.** Eram 22,9 horas; passam a ser
   **51 minutos**.
2. **A justificativa para o pool de experimentação acabou.** Ele existia porque uma volta no corpus
   inteiro custava 36,5 h; custa 1 h 21 min. A iteração pode acontecer em escala de produção, que é
   sempre melhor — sem a ressalva de que "número de pool não vale para o relatório".
3. **A escolha da dimensão deixa de ser econômica e passa a ser de qualidade.** 768 dimensões custavam
   4,4 dias e agora custam pouco mais de três horas. O que ainda pesa contra elas é espaço e memória de
   índice (§2.6), não tempo.

**O que isto não muda:** a busca lexical (§2.3/§2.4) é trabalho de Postgres e não vê a placa; a construção
do índice HNSW também não; e a truncagem a 512 tokens (§2.5) é limite do modelo, não de velocidade. Os três
continuam de pé exatamente como estavam.

---

## 3. Decisões propostas

A registrar em [DECISOES.md](DECISOES.md) conforme forem implementadas — **o número `D-NNN` é atribuído
na hora do registro, não reservado aqui.** A primeira redação deste plano pré-alocava D-028 a D-038 na
ordem P-1…P-11, o que não sobrevive a §15: a fase executa P-9 primeiro (etapa 1) e P-1 por último
(etapa 8), e o arquivo de decisões é cronológico crescente. P-9 virou [D-028](DECISOES.md).

> **P-11 foi escrita depois das outras dez, e é a que reordena a fase — vale lê-la primeiro.** P-1, P-3 e
> P-4 já estão reescritas à luz dela; o texto que elas tinham quando o embedding custava 36,5 horas não
> sobreviveu, e não havia por que preservá-lo: este plano ainda não tinha sido executado nem versionado.

### P-1 — A dimensão do vetor é decidida por qualidade, não por custo; `halfvec` de qualquer forma

*Reescrita depois de §2.8.* Enquanto o embedding rodava em CPU, esta decisão era econômica: 384 dimensões
custavam 36,5 h e 768 custavam 104,7 h, e não havia o que discutir. Com a GPU, são **1 h 21 min e 3 h
13 min** — e três horas a mais, uma vez na vida, não decidem nada.

O que sobra do lado do custo é espaço, e não é desprezível (§2.6):

| | Vetores | Índice HNSW (est.) | Total | Na máquina de 7,6 GB |
|---|---:|---:|---:|---|
| **384 `halfvec`**, corpus inteiro | 0,94 GB | ~1,4 GB | ~2,3 GB | confortável |
| **768 `halfvec`**, corpus inteiro | 1,88 GB | ~2,3 GB | ~4,2 GB | cabe, apertado — quer o `.wslconfig` de §14.1 |
| 768 `float32`, corpus inteiro | 3,76 GB | ~4,6 GB | ~8,4 GB | não cabe |

Então: **`halfvec` sempre** — é o que torna 768 viável e ainda economiza metade em 384, sem perda medida
(§2.8 mostra cosseno de 0,9998 entre fp16 e fp32, e o mesmo argumento vale para o armazenamento). A
dimensão, essa, sai da avaliação de [D-011](DECISOES.md): rodam-se os dois, e ganha quem recuperar melhor.

Candidatos a medir, agora que o custo parou de excluir os maiores: `multilingual-e5-small` (384),
`multilingual-e5-base` (768) e — só se os dois primeiros decepcionarem — `multilingual-e5-large` (1024,
~10 h na GPU, e ~5,6 GB entre tabela e índice, o que exigiria decidir por espaço de novo).

*Consequência.* [D-004](DECISOES.md) previa que dimensão diferente exige tabela separada. Como agora
pretendemos rodar 384 e 768 de verdade, e não hipoteticamente, a migração já nasce com as **duas** tabelas
— `chunk_embeddings_384` e `chunk_embeddings_768` —, em vez de descobrir isso no meio da comparação.

### P-2 — Prefixo de tarefa é responsabilidade do serviço de embedding

A família E5 exige `query: ` nas consultas e `passage: ` nos documentos. Errar isso não quebra nada — só
degrada a recuperação em silêncio, que é o pior modo de falha possível num sistema cuja premissa é
medição.

Por isso a interface tem **dois métodos**, não um:

```python
class Embeddador(Protocol):
    nome: str        # rótulo gravado em chunk_embeddings.modelo
    dimensao: int
    def documentos(self, textos: list[str]) -> list[list[float]]: ...
    def consulta(self, texto: str) -> list[float]: ...
```

A assimetria fica dentro da implementação, onde ela é do modelo, e não espalhada pelos chamadores. Um
`EmbeddadorFalso` determinístico (hash → vetor) permite testar busca e fusão sem carregar 470 MB de pesos.

### P-3 — A perna vetorial cobre o corpus inteiro, menos o `QUORUM`

*Reescrita depois de §2.8.* A versão anterior desta decisão deixava o `RELATORIO` de fora — 62,9% dos
chunks — porque embeddá-lo custava 22,9 horas contra 20% das sondas de ouro de §2.2. Na GPU custa **51
minutos**, e uma decisão de recorte que existia só para economizar tempo deixa de ter razão de ser.

| Recorte | Chunks | GPU fp16, 384 dim |
|---|---:|---:|
| **Corpus inteiro menos `QUORUM`** | **1.195.698** | **1 h 19 min** |
| *(só o `RELATORIO`, para referência)* | *769.840* | *51 min* |

O `QUORUM` continua fora, e agora por um motivo que não é preço: são 28.751 chunks de lista de presença de
ministros, com mediana de 199 caracteres. Não há tese ali para recuperar, e o que ele acrescenta ao espaço
vetorial é ruído com a forma de um documento. Continua inteiramente buscável pela perna lexical, que é
onde alguém procuraria "quem estava na sessão de tal dia" — e é o exemplo limpo da assimetria que P-3
defende: **as duas pernas não precisam cobrir o mesmo material, cada uma cobre onde é boa.**

*O que se ganha por não recortar.* O viés do conjunto de avaliação em direção ao `VOTO` (§2.2) deixa de
ser um risco assumido e passa a ser apenas uma característica do gabarito. A consulta "que empresa foi
contratada no processo X" — que quer o `RELATORIO` e que D-011 não mede — passa a ser atendida pelas duas
pernas.

### P-4 — A iteração acontece no corpus inteiro; sem pool

*Reescrita depois de §2.8, e é a decisão que mais mudou.* A versão anterior criava um "pool" — um recorte
de ~100 mil chunks — porque uma volta completa custava 36,5 horas e seis comparações custariam nove dias.
Com a GPU, uma volta completa custa **1 h 19 min**. Seis comparações são **oito horas**, e cabem numa noite.

O pool sai do plano, e é um alívio: ele carregava um defeito que nenhuma disciplina consertava —
**recall@20 medido em 100 mil chunks é maior que em 1,2 milhão**, porque o espaço de errar é doze vezes
menor, e os dois números nunca conversariam entre si. Toda rodada agora produz um número comparável com
todos os outros e com o da entrega.

Uma volta completa de comparação, na GPU:

| Etapa da volta | Tempo |
|---|---:|
| Rechunkar o corpus com outro alvo (se for o caso) | ~10 min |
| Recalcular `lexema_df` | ~5 min |
| Embeddar 1.195.698 chunks (384 dim, fp16) | **1 h 19 min** |
| Construir o índice HNSW | 10–20 min |
| Avaliar as 2.423 teses nas três configurações | ~1 h |
| **Total** | **~3 h** |

O que resta do raciocínio do pool, e continua valendo: **a varredura de pesos e de `k` da fusão não exige
re-embeddar nada**. Ela roda sobre as listas já recuperadas, em segundos, e é por isso que §8 insiste em
manter a fusão como função pura. A tabela `avaliacao_pool` da migração de §4 fica de fora.

### P-5 — Perna lexical por seleção de termos raros, com `lexema_df` materializada

Resposta a §2.3. A consulta deixa de ser "todos os lexemas em `OR`" e passa a ser:

```
1. lexemas ← to_tsvector('pt_unaccent', consulta)
2. descartar os de df acima do limiar (default: 5% do corpus)
     — é o que elimina sozinho os sete lexemas universais do prefixo (§2.3)
3. manter os K mais raros (default: K=10)
4. OR entre eles, com teto de candidatos antes do ranqueamento
5. ts_rank_cd sobre o conjunto limitado, agrupado por acórdão
6. se sobrar nada: reintroduzir termos em ordem crescente de raridade até casar
```

`lexema_df (lexema text primary key, ndoc integer, atualizado_em timestamptz)` é preenchida por
`ts_stat` sobre `acordao_chunks` e recalculada por `./teiu chunkar` ao fim — nunca por consulta.

*Por quê a tabela e não a estatística do Postgres.* `pg_stats.most_common_elems` cobre só os lexemas mais
comuns, que são exatamente os que não interessam. O que a seleção precisa é do df dos **raros**, e isso o
planner não guarda.

*Contingência declarada.* Se a seleção por raridade não puser a perna lexical abaixo de 300 ms no p95, a
saída é uma extensão de BM25 real (`VectorChord-BM25` ou `pg_search`), que ranqueia pelo índice em vez de
linha a linha. O custo é trocar a imagem `pgvector/pgvector:pg16` por uma que traga as duas extensões —
continua sendo Postgres único, e a premissa 4 do plano de desenvolvimento sobrevive. Fica registrado como
plano B com gatilho numérico, não como ideia solta.

### P-6 — Fusão RRF sobre chunks; agrupamento por acórdão só na apresentação

```
rrf(c) = Σ_perna  peso_perna / (k + posicao_perna(c)),   k = 60 (medido na etapa 8: 200)
```

A fusão opera sobre **chunks**, porque é o chunk que carrega os offsets de JUR07. O agrupamento por
acórdão acontece depois, na montagem da resposta, com duas regras:

- o acórdão é ordenado pelo **melhor** chunk, nunca pela soma — senão o acórdão de 2,5 milhões de
  caracteres e 1.400 chunks vence por volume, que é exatamente o risco que a Fase 1 anotou para cá;
- no máximo **três** chunks do mesmo acórdão por página de resultado.

Pesos e `k` começam em 1,0/1,0 e 60, e são varridos sobre as listas já recuperadas (P-4). Que o RRF só
use *posições* é o que o torna adequado aqui: `ts_rank_cd` e distância de cosseno não são comparáveis em
escala, e nenhuma normalização entre eles seria defensável.

### P-7 — Filtro dentro de cada perna, nunca sobre o resultado fundido

Filtrar depois da fusão é o erro clássico: pedir "Plenário, 2026" e receber vazio porque os 200
recuperados eram todos de outro colegiado. Os filtros de JUR03 e JUR04 entram **dentro** de cada perna:

- **lexical:** `WHERE tsv @@ q AND acordao_id IN (SELECT id FROM acordaos WHERE <filtros>)`.
- **vetorial:** mesma restrição, com `hnsw.iterative_scan = 'relaxed_order'` (pgvector 0.8) para que o
  índice continue devolvendo *k* resultados depois do filtro em vez de devolver menos.

Se o filtro for seletivo o bastante (um processo, um relator num ano), o caminho mais rápido é ignorar
os dois índices e varrer os chunks daquele conjunto de acórdãos — decisão do planner, que se mede com
`EXPLAIN ANALYZE` na etapa 9 de §15.

*Desnormalizar `data_sessao` e `colegiado` para `acordao_chunks`* — como `secao` já é hoje — resolveria o
join de vez, ao custo de ~15 MB e de reescrever a tabela. **Não se faz por antecipação**: mede-se primeiro,
e só entra se a medição pedir. É a mesma disciplina de [D-016](DECISOES.md), aplicada com a ordem certa.

### P-8 — O gold tem dois níveis: acórdão e trecho

De §2.2. Duas métricas, porque medem coisas diferentes:

| Nível | Gold | O que mede |
|---|---|---|
| **Acórdão** | `(NUMACORDAO, ANOACORDAO, COLEGIADO)` → `acordao_id`, 100% mapeado | a busca acha o documento certo |
| **Trecho** | chunks que se sobrepõem aos offsets onde as sondas do `EXCERTO` casaram | o **chunking** é bom |

O segundo é o que responde a [D-019](DECISOES.md), e não sai de nenhuma outra medição: se o alvo de 1.800
estiver errado, é aqui que aparece — o trecho de ouro estará diluído num chunk grande demais ou partido
entre dois.

A localização do gold é uma função pura sobre o texto da seção (sondas → offsets), testável sem banco, e
roda uma vez por tese; o resultado é gravado. As ~0,7% de teses sem nenhuma sonda casando entram no
relatório como não-localizadas, e não são silenciosamente descartadas da conta.

### P-9 — A Jurisprudência Selecionada entra no banco, com data de download

Tabela `jurisprudencia_selecionada`, carregada pelo mesmo caminho de manifesto/download/hash da Fase 1 —
ela já está listada no manifesto (base "Jurisprudência Selecionada", 111,58 MB, arquivo único sem partição
por ano), e o download com cache, o sha256 e o registro em `ingestao_arquivos` servem como estão. O que é
novo é o parser: são **21 colunas**, não as 33 do acórdão, e o `csv.reader` com `|` e aspas é o mesmo.

*Por quê tabela e não CSV lido a cada avaliação.* Porque o conjunto de avaliação precisa ser tão
congelado quanto o corpus ([D-026](DECISOES.md)): comparar a rodada de terça com a de quinta exige que a
base de teses não tenha mudado no meio. A data de download e o sha256 ficam gravados e vão para o
cabeçalho de todo relatório de avaliação. É também a semente de JUR05/JUR08 na Fase 4, que assim já
encontra a tabela pronta.

### P-10 — A API pagina dentro de um conjunto recuperado, e diz isso

A busca híbrida recupera *N* candidatos (default 200) e os funde; a paginação acontece **dentro** desse
conjunto. Pedir a página 40 não varre o corpus de novo — devolve o fim da lista e um campo
`recuperados: 200` que declara o limite.

*Por quê.* Com RRF, "score" não é uma ordem estável sobre o corpus inteiro: depende de quais candidatos
cada perna trouxe. Paginação profunda por *keyset* seria uma promessa que o método não pode cumprir. Um
limite explícito e visível é preferível a uma paginação que degrada em silêncio depois da terceira página.

### P-11 — O embedding roda na GPU, em meia precisão, com a CPU como caminho de reserva

De §2.8. É a decisão que reordena a fase, e por isso vale enunciar as três partes separadamente.

**Roda na GPU.** 27× mais rápido, e sem instalar nada no Windows — o WSL2 já expõe a placa. O custo é
trocar a compilação do PyTorch (`--index-url .../cu124`), que pesa ~3,5 GB de disco contra os ~800 MB da
versão de CPU.

**Em `fp16`.** 3× mais rápido que `fp32` na mesma placa, metade da VRAM, e **sem perda medida**: cosseno
mínimo de 0,999757 contra os vetores de `fp32`, e 98,9% dos dez vizinhos mais próximos idênticos. Não é
uma aposta na meia-precisão, é uma conferência dela — e o teste que produziu esses números vira teste de
regressão (§13), porque a alternativa é descobrir a degradação seis meses depois, sem saber de onde veio.

**Com a CPU como reserva, não como plano.** O `Embeddador` de P-2 escolhe o dispositivo por configuração
(`TEIU_DISPOSITIVO=cuda|cpu`, com detecção automática), e o rótulo gravado em `chunk_embeddings.modelo`
**não** inclui o dispositivo — porque §2.8 mostrou que os vetores são os mesmos. Isso importa por dois
motivos práticos: uma rodada interrompida pode ser retomada em CPU se a placa estiver ocupada, e a máquina
de destino, se um dia houver uma, pode não ter GPU nenhuma sem que isso invalide o corpus já embeddado.

*Consequência que não se deve esquecer.* [D-003](DECISOES.md) diz "modelo aberto rodando local, **em
CPU**", e essa frase passa a estar errada. A decisão de fundo — modelo aberto, local, sem chamada de rede
no caminho da busca — continua inteira; o que muda é qual peça da máquina faz a conta. A decisão que
registrar P-11 corrige isso explicitamente, em vez de deixar D-003 envelhecer sozinha.

*O que a GPU não resolve, e convém repetir:* a busca lexical é trabalho de Postgres (§2.3/§2.4), a
construção do índice HNSW também, e a truncagem a 512 tokens (§2.5) é limite do modelo. Nenhum dos três
melhora um milissegundo por causa da placa.

---

## 4. Migração `004_busca.sql`

```sql
-- Embeddings. halfvec por P-1/§2.6; tabelas separadas dos chunks por D-004, e
-- uma por dimensão porque o tipo da coluna prende o tamanho do vetor. Nascem as
-- duas: com a GPU, comparar 384 contra 768 deixou de ser hipótese (P-1).
CREATE TABLE IF NOT EXISTS chunk_embeddings_384 (
  chunk_id  uuid NOT NULL REFERENCES acordao_chunks(id) ON DELETE CASCADE,
  modelo    text NOT NULL,
  embedding halfvec(384) NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, modelo)
);

CREATE TABLE IF NOT EXISTS chunk_embeddings_768 (
  chunk_id  uuid NOT NULL REFERENCES acordao_chunks(id) ON DELETE CASCADE,
  modelo    text NOT NULL,
  embedding halfvec(768) NOT NULL,
  criado_em timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, modelo)
);

-- Frequência de documento por lexema (P-5). Preenchida por ts_stat ao fim do chunkar.
CREATE TABLE IF NOT EXISTS lexema_df (
  lexema        text PRIMARY KEY,
  ndoc          integer NOT NULL,
  total_chunks  integer NOT NULL,
  atualizado_em timestamptz NOT NULL DEFAULT now()
);

-- Conjunto de avaliação (P-9). As colunas do CSV do TCU que esta fase usa; das 21,
-- ficam de fora TIPORECURSO, FUNCAOAUTORTESE, INDEXADORESCONSOLIDADOS,
-- PARAGRAFOLC e PUBLICACAOAPRESENTACAO — nenhuma entra em métrica.
CREATE TABLE IF NOT EXISTS jurisprudencia_selecionada (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  chave_origem  text NOT NULL UNIQUE,     -- KEY: JURISPRUDENCIA-SELECIONADA-178049
  num_acordao   integer,
  ano_acordao   integer,
  colegiado     text,
  area          text, tema text, subtema text,
  enunciado     text NOT NULL,            -- a consulta; já sem HTML
  excerto       text NOT NULL,            -- o trecho de origem; já sem HTML
  num_sumula    text,
  data_sessao   date,
  autor_tese    text,
  tipo_processo text,
  indexacao     text,
  referencia_legal text,
  paradigmatico boolean NOT NULL DEFAULT false,
  acordao_id    uuid REFERENCES acordaos(id) ON DELETE SET NULL,  -- casado na carga
  hash_conteudo char(64) NOT NULL,
  criado_em     timestamptz NOT NULL DEFAULT now()
);

-- Gold de trecho (P-8): onde as sondas do excerto casaram na seção.
CREATE TABLE IF NOT EXISTS avaliacao_gold (
  tese_id     uuid NOT NULL REFERENCES jurisprudencia_selecionada(id) ON DELETE CASCADE,
  secao_id    uuid NOT NULL REFERENCES acordao_secoes(id) ON DELETE CASCADE,
  char_inicio integer NOT NULL,
  char_fim    integer NOT NULL,
  sondas      smallint NOT NULL,          -- quantas das 4 casaram nesta faixa
  PRIMARY KEY (tese_id, secao_id, char_inicio)
);

CREATE INDEX IF NOT EXISTS js_acordao_idx ON jurisprudencia_selecionada (acordao_id);
CREATE INDEX IF NOT EXISTS js_ano_idx     ON jurisprudencia_selecionada (ano_acordao);
```

O índice HNSW **não** entra na migração. Ele é criado por comando, depois da carga dos vetores, com
`maintenance_work_mem` elevado na sessão — mesma razão pela qual o GIN da Fase 1 foi criado depois do
`COPY`: manter o índice atualizado durante a inserção de 1,2 milhão de linhas custa mais que construí-lo
de uma vez.

```sql
SET maintenance_work_mem = '2GB';
SET max_parallel_maintenance_workers = 4;
CREATE INDEX chunk_emb_384_hnsw_e5s
    ON chunk_embeddings_384 USING hnsw (embedding halfvec_cosine_ops)
    WITH (m = 16, ef_construction = 64)
    WHERE modelo = 'intfloat/multilingual-e5-small';
```

O índice parcial por modelo é o que [D-004](DECISOES.md) já previa: dois modelos convivem, cada um com seu
índice, e o perdedor sai com um `DELETE ... WHERE modelo = ...`.

**A construção do índice é agora a etapa longa da fase**, e a inversão é digna de nota: o embedding, que
custava 36,5 horas, passa a custar 1 h 19 min; o índice, que custava 10–20 minutos, não mudou. Com os dois
modelos e o corpus inteiro, é aqui — e não mais no cálculo dos vetores — que a memória da máquina vira o
limite. É mais um argumento para o `.wslconfig` de §14.1.

---

## 5. Serviço de embedding

Módulo `src/teiu/embedding.py`, com a interface de P-2. Duas implementações: a de
`sentence-transformers` e a falsa, determinística, para teste.

**O que muda nas dependências, e não é pouco.** `requirements.txt` tem hoje duas linhas e instala 54 MB.
Com `sentence-transformers` são **41 pacotes**; na versão de CPU do PyTorch dá 1,3 GB, e na versão com
CUDA — que é a que P-11 escolhe — dá **~3,5 GB**, mais ~470 MB de pesos em cache por modelo. A separação
proposta:

> **Medido na etapa 5: são 6,4 GB, e não ~3,5 GB**, mais 977 MB de pesos em cache. As bibliotecas CUDA
> vêm hoje como pacotes separados (cuDNN, cuBLAS, NCCL, cuSPARSE) em vez de dentro do wheel do torch. A
> separação abaixo continua valendo — e ficou mais importante, não menos.

| Arquivo | Conteúdo | Quem precisa |
|---|---|---|
| `requirements.txt` | `httpx`, `psycopg`, e a partir daqui `fastapi`, `uvicorn` | ingestão, busca lexical, API |
| `requirements-ml.txt` | `sentence-transformers` + `torch` (via `--index-url` de CUDA) | quem embedda ou consulta a perna vetorial |
| `requirements-dev.txt` | `pytest` | testes |

Não é purismo: a API precisa do modelo para embeddar a consulta, então em produção os dois são
obrigatórios. A separação existe para que ingestão e testes continuem rodando numa instalação de 54 MB, e
para que os 3,5 GB sejam uma escolha declarada. O `--index-url` da compilação CUDA fica **comentado no
próprio arquivo**, com a alternativa de CPU ao lado — é a linha que alguém vai errar ao instalar numa
máquina sem placa, e um comentário custa nada.

`./teiu embeddar` grava por lotes com `COPY`, retomável por anti-junção contra a tabela de embeddings — e
a lista de trabalho é fechada antes da primeira escrita, pelo motivo de [D-025](DECISOES.md), que vale
aqui palavra por palavra: mesma tabela sendo lida e escrita, mesmo risco de o planner trocar de plano no
meio.

Mesmo numa rodada de 1 h 19 min, três coisas continuam obrigatórias: progresso com estimativa de término,
`SIGINT` que termina o lote corrente e sai limpo, e a trava de [D-024](DECISOES.md). A rodada encurtou; a
chance de ela ser interrompida no meio, não.

**Tamanho do lote.** O benchmark de §2.8 usou 32, com pico de 407 MB de VRAM em 384 dimensões. Há folga
para subir, mas a placa divide os 4 GB com a tela do Windows: o lote é configurável, o default fica em 32,
e o comando degrada o lote pela metade e tenta de novo ao receber um erro de memória da GPU, em vez de
morrer no meio de 1,2 milhão de chunks.

---

## 6. A perna lexical

Implementa P-5. Módulo `busca_lexical.py`, com a seleção de termos como **função pura** — recebe lexemas
com df e devolve a lista escolhida, testável sem banco.

```sql
WITH candidatos AS (
  SELECT c.id, c.acordao_id, c.tsv
    FROM acordao_chunks c
   WHERE c.versao_pipeline = %(versao)s
     AND c.tsv @@ %(consulta)s::tsquery
     AND (%(sem_filtro)s OR c.acordao_id = ANY(%(acordaos)s))
   LIMIT %(teto)s
)
SELECT id, acordao_id, ts_rank_cd(tsv, %(consulta)s::tsquery, 32) AS escore
  FROM candidatos
 ORDER BY escore DESC
 LIMIT %(k)s;
```

> **A etapa 3 tirou o `LIMIT %(teto)s` desta consulta** ([§18](#18-resultados-por-etapa),
> [D-030](DECISOES.md#d-030)). O que ficou no lugar é a mesma consulta sem o teto, com a seleção de termos
> mais estreita — o corte passa a ser em ordem de raridade, antes de o casamento acontecer, e não em
> ordem de bloco depois dele. O `LIMIT` externo, o normalizador `32` e a montagem do `tsquery` continuam
> exatamente como descritos abaixo. O desempate por `id` no `ORDER BY` é acréscimo da etapa 3: os escores
> de `ts_rank_cd` empatam às dezenas, e sem desempate duas execuções da mesma consulta trocam de
> resultado.

Dois detalhes que a medição de §2.3 obriga a explicitar. O `LIMIT` interno é o teto de candidatos: sem ele
não há garantia de latência, porque a seleção por raridade reduz o conjunto mas não o limita — e §2.4
mostra o efeito, com o pior caso caindo de 13,72 s para 0,45 s. E o
normalizador `32` (`rank / (rank + 1)`) mantém o escore em (0,1) — irrelevante para a ordem dentro da
perna, mas é o que faz o número exibido na resposta significar alguma coisa.

O `tsquery` é montado com os lexemas **já radicalizados** e citados (`'licitaca' | 'concessa'`), nunca via
`to_tsquery` sobre eles: `to_tsquery` radicalizaria de novo. Esse erro custou uma medição inteira ao
escrever este plano — **`'licitaca'::tsquery` casa 68.224 chunks e `to_tsquery('pt_unaccent','licitaca')`
casa 51** —, e o modo de falha é o pior possível: não dá erro, dá um resultado plausível e pequeno. A
tabela de raridade saiu invertida, e a inversão só apareceu porque um número absurdo chamou atenção.

---

## 7. A perna vetorial

```sql
SELECT e.chunk_id, 1 - (e.embedding <=> %(vetor)s::halfvec) AS similaridade
  FROM chunk_embeddings_384 e
  JOIN acordao_chunks c ON c.id = e.chunk_id
 WHERE e.modelo = %(modelo)s
   AND (%(sem_filtro)s OR c.acordao_id = ANY(%(acordaos)s))
 ORDER BY e.embedding <=> %(vetor)s::halfvec
 LIMIT %(k)s;
```

`SET hnsw.ef_search` por consulta controla o compromisso entre recall e latência do índice, e é varrido
junto com `m` e `ef_construction`. E vale medir com honestidade: **o índice não vai caber inteiro no
cache** — são ~1,4 GB de índice (384 dim, corpus inteiro) contra 128 MB de `shared_buffers`, com o banco
já em 6,78 GB. A latência da perna vetorial vai depender de I/O aleatório, e a medição precisa ser feita
com cache frio *e* quente, reportando as duas.

Aqui está a segunda inversão que a GPU produziu: **o gargalo da fase deixou de ser calcular os vetores e
passou a ser guardá-los e lê-los.** Subir `shared_buffers` de 128 MB para 1–2 GB é a primeira alavanca — e
depende do `.wslconfig` de §14.1, porque em 7,6 GB não há de onde tirar.

---

## 8. Fusão

Implementa P-6. Função pura `fundir(listas, pesos, k) -> lista`, que recebe listas ordenadas de ids e
devolve a fundida. Testes: perna vazia não zera o resultado; item presente nas duas sobe; ordem é estável
com empate; peso zero equivale a desligar a perna.

Que seja pura importa por um motivo prático: a varredura de pesos e de `k` (P-4) roda milhares de
combinações sobre as listas **já recuperadas**, sem tocar no banco nem re-embeddar nada. A varredura
inteira vira segundos.

> **A etapa 7 achou o buraco desta frase: "as listas já recuperadas" não existiam.** As execuções gravadas
> das etapas 4 e 6 guardam a **posição do ouro** em cada consulta — que é tudo de que a métrica de uma perna
> sozinha precisa, e nada do que a fusão precisa. Fundir exige saber *quem* está em cada lista: o item que
> sobe é o que aparece nas duas, e isso é uma pergunta sobre identidade, não sobre acerto. Então a
> varredura ganhou um artefato próprio — o **material**, gravado por `./teiu avaliar --fundir` —, e a etapa
> paga uma passada de banco por perna antes de a varredura ficar de graça. Depois disso `--varrer` a refaz
> sem banco, sem modelo e sem o corpus.
>
> As listas são gravadas em **índice local por consulta**, e não em UUID: um milhão e meio de UUIDs seriam
> ~100 MB de hexadecimal e um dicionário de chunk para acórdão maior que o próprio dado. A fusão nunca
> pergunta identidade global — pergunta se o chunk que a lexical trouxe em 12º é o mesmo que a vetorial
> trouxe em 3º, e isso é uma pergunta dentro de uma consulta.

---

## 9. Filtros — JUR03 e JUR04

| Filtro | Campo | Requisito |
|---|---|---|
| Intervalo de datas | `acordaos.data_sessao` | JUR03 — qualquer intervalo, nunca "últimos N anos" |
| Colegiado | `acordaos.colegiado` | JUR04 |
| Relator | `acordaos.relator` (índice trigram, já existe) | JUR02 |
| Processo | `acordaos.processo` | JUR02 |
| Tipo de processo | `acordaos.tipo_processo` | JUR04 |
| Seção | `acordao_chunks.secao` (já desnormalizado) | permite "só o voto" |
| Tribunal | `acordaos.tribunal` | JUR04 — hoje só 'TCU', mas o filtro existe desde já |

Os índices de `acordaos` para data e colegiado vieram da Fase 0. A estratégia de combinação (P-7) foi
medida na etapa 9 e está em [D-036](DECISOES.md#d-036): os filtros entram **dentro** de cada perna, a
amarração é `acordao_id IN (SELECT ...)`, e a desnormalização proposta em P-7 **não se faz** — ver §18.

Um filtro **sem** consulta textual é caso legítimo e frequente — "tudo do Plenário em março de 2026" — e
não passa por nenhuma das duas pernas: é `SELECT ... ORDER BY data_sessao DESC` com paginação por keyset
de verdade, que aqui é possível porque a ordem é estável. Vale a pena não confundir os dois caminhos.

---

## 10. A API — JUR02

FastAPI, um processo, sem frontend (a Fase 3 monta a interface sobre estes mesmos endpoints).

| Método | Rota | O que faz |
|---|---|---|
| `GET` | `/busca` | híbrida, com filtros e paginação de P-10 |
| `GET` | `/acordaos/{id}` | metadados + lista de seções |
| `GET` | `/acordaos/{id}/secoes/{secao}` | inteiro teor da seção — o que a Fase 3 destaca |
| `GET` | `/saude` | banco, modelo carregado, versão de chunking ativa, contagem de embeddings |

Todo item de resultado devolve a âncora completa de JUR07 — não como texto, como campos:

```json
{
  "acordao": {
    "num": 2619, "ano": 2024, "colegiado": "Plenário",
    "relator": "JHONATAN DE JESUS", "data_sessao": "2024-12-04",
    "processo": "012.031/2026-7",
    "url_processo": "https://contas.tcu.gov.br/juris/SvlProcesso?num=012.031/2026-7"
  },
  "secao": "VOTO", "sequencia": 12,
  "char_inicio": 18234, "char_fim": 19901,
  "trecho": "...",
  "escore": {
    "rrf": 0.0312,
    "lexico":   {"posicao": 3,  "ts_rank_cd": 0.42},
    "vetorial": {"posicao": 7,  "cosseno": 0.81}
  }
}
```

Expor a posição de cada perna não é enfeite de depuração: é o que permite responder "por que este
resultado apareceu", e é o que torna a fusão auditável quando alguém discordar do ranking.

`/saude` declarando a **versão de chunking ativa e a cobertura de embeddings** é o que impede o cenário
mais chato desta fase — a API respondendo com meia perna vetorial porque a rodada de embedding caiu no
meio, sem que nada apite.

> **O que a etapa 10 implementou, e as três coisas que ela acrescentou a esta seção.**
> Ver [D-037](DECISOES.md#d-037) e [§18](#18-resultados-por-etapa).
>
> **1. A busca híbrida servível não existia, e ela não é a da avaliação.** As duas pernas existiam desde a
> etapa 6, os filtros desde a 9 e a fusão desde a 7 — mas a fusão da avaliação funde listas de *índices
> locais* e joga fora o resto, porque tudo que ela pergunta é onde o ouro caiu. Quem serve precisa do
> inverso: o `chunk_id` de verdade, o offset, o texto e a âncora. Daí `src/teiu/busca.py`, que chama a
> **mesma** `fusao.fundir` e monta a página em cima do resultado — se a fusão servida fosse código próprio,
> o número da avaliação deixaria de ser o número da entrega no dia em que uma das duas mudasse.
>
> **2. A página se hidrata sozinha, e é isso que faz P-10 se pagar.** As pernas rodam com
> `com_texto=False`: trazer o texto de 400 chunks para devolver 20 é transferir vinte vezes o que se usa. O
> texto, a sequência e os metadados do acórdão vêm numa consulta só, sobre os `chunk_id` **da página**. É o
> que torna a página 10 tão barata quanto a 1 — a diferença entre elas é uma fatia de lista que já está na
> memória —, e §18 mede isso em vez de prometer.
>
> **3. A perna vetorial ausente é um estado, não um erro.** Sem torch, sem placa ou com o corpus a meio
> embeddar, a API sobe, responde com a perna lexical sozinha, põe um `aviso` na resposta e lista o problema
> em `/saude`. Uma API que devolve 500 porque a GPU está ocupada transforma um problema de ranking num
> problema de disponibilidade. E `requirements-api.txt` é separado de `requirements-ml.txt` justamente
> porque essa combinação — API sem modelo — é uma instalação legítima.
>
> **Um campo a mais do que este §10 escreve, e ele não é enfeite:** a resposta declara `recuperados`,
> `teto` e `no_teto`. "Recuperei 200" é ambíguo entre "achei exatamente 200" e "parei em 200", e desfazer
> essa ambiguidade é metade do que P-10 pede ao exigir que o limite seja *visível*.

---

## 11. Avaliação automática — o item que fecha a fase

`./teiu avaliar` é o comando mais importante da fase. Não é teste: é medição repetível, com relatório
carimbado em `relatorios/`.

**Cabeçalho obrigatório de todo relatório:** data do corpus (14/08/2026), sha256 e data do arquivo de
teses, `versao_pipeline` dos chunks, modelo, dimensão e **precisão** (`fp16`/`fp32`), recorte da perna
vetorial (P-3), pesos e `k` da fusão, `ef_search`, e número de consultas.

A precisão entra no cabeçalho mesmo com §2.8 mostrando que ela não muda os vetores — justamente para que,
se um dia mudar, exista o registro de qual rodada usou o quê.

| Métrica | Definição |
|---|---|
| `recall@k` (acórdão) | o acórdão de origem está entre os *k* primeiros distintos |
| `MRR` | 1/posição do primeiro acerto, média sobre as consultas |
| `recall@k` (trecho) | algum chunk de ouro (P-8) está entre os *k* primeiros |
| `nDCG@10` | com ganho binário — sensível a ordem dentro do topo |
| latência p50/p95 | por perna e da fusão |
| não-localizadas | teses sem gold de trecho, reportadas, nunca descartadas |

Cortes obrigatórios no relatório, porque é neles que a média esconde o problema: por **colegiado** (o
Plenário está 4× sobre-representado, §2.1), por **seção do gold** (é o que testa P-3 diretamente) e por
**tamanho do acórdão** (o documento gigante da Fase 1 continua por aí).

E três configurações são medidas sempre, lado a lado — só lexical, só vetorial, fundida. Sem as duas
primeiras não há como afirmar que a fusão melhora coisa alguma, que é justamente o que a fase precisa
provar.

---

## 12. Comandos

| Comando | O que faz |
|---|---|
| `./teiu avaliacao carregar` | baixa e carrega a Jurisprudência Selecionada; casa com `acordaos`; localiza o gold |
| `./teiu avaliacao gold` | só a localização do trecho de ouro (etapa 2) |
| `./teiu avaliacao teto` | compara formas de limitar os candidatos da perna lexical (etapa 3) |
| `./teiu lexemas [--recalcular]` | mostra e recalcula a `lexema_df` (etapa 3) |
| `./teiu buscar "texto" [--k --teto --limiar --termos]` | a perna lexical pela linha de comando |
| `./teiu embedding aferir [--modelo M] [--dispositivo auto\|cuda\|cpu] [--amostra 256] [--lote 32] [--sem-cpu]` | a etapa 5: mede o serviço nesta máquina — velocidade, tokenização, latência de consulta e `fp16` × `fp32`. Não escreve no banco |
| `./teiu embeddar [--modelo M] [--lote 32] [--dispositivo cuda\|cpu] [--lote-escrita 512] [--limite N] [--conferir 512] [--refazer]` | gera embeddings; retomável. Como a etapa 6 o implementou: `--secoes` não existe — o recorte é o de P-3, e mudá-lo por linha de comando produziria um corpus vetorial diferente do declarado. `--limite` é a rodada de fumaça; `--conferir` é a amostra da ida e volta |
| `./teiu indexar [--modelo M] [--m 16] [--ef-construction 64] [--memoria 2GB] [--refazer]` | cria o índice HNSW com `maintenance_work_mem` elevado |
| `./teiu buscar "texto" --vetorial [--ef-search N]` | a perna vetorial pela linha de comando (etapa 6) |
| `./teiu avaliar --so-vetorial [--contra ARQUIVO] [--ef-search N]` | a etapa 6: a perna vetorial sobre o recorte inteiro. `--contra` pareia com a execução gravada da etapa 4 e aplica McNemar sem remedir os 76 minutos dela |
| `./teiu buscar "texto" [--de --ate --colegiado --relator --processo --tipo-processo --tribunal --secao] [--estrategia semi\|exists\|junta] [--iterative-scan ...]` | ✅ *etapa 9*: os sete filtros de §9, dentro da perna (P-7). `--estrategia` e `--iterative-scan` existem porque foram medidos, e os padrões são os que a medição escolheu |
| `./teiu buscar "texto" [--pagina N] [--recuperados 200] [--vetorial\|--so-lexical\|--sem-vetorial]` | ✅ *etapa 10*: **o padrão passa a ser a fusão**, a mesma que `GET /busca` serve, com a posição de cada perna ao lado do escore de RRF em cada linha. É o critério de pronto nº 1 da fase, que exige que o comando e o endpoint devolvam a mesma coisa — e até a etapa 9 não devolviam, porque a CLI rodava uma perna por vez. As pernas sozinhas continuam acessíveis, porque é com elas que se depura uma delas |
| `./teiu buscar --colegiado Plenário --de 2026-07-01 [--apos AAAA-MM-DD,uuid]` | ✅ *etapa 9*: sem consulta, é a listagem por data de §9, com keyset de verdade — o único caminho da fase em que ele é honesto |
| `./teiu explicar [--consulta ...] [--sem-vetorial] [--repeticoes 3]` | ✅ *etapa 9*: a matriz de `EXPLAIN ANALYZE` de P-7 em quatro blocos, com relatório e medidas cruas em JSONL. Roda em 1,3 min |
| `./teiu avaliar --fundir [--ef-search 300,1000,exata] [--razoes ...] [--k-rrf ...]` | a etapa 7: recupera as duas pernas numa passada, grava o **material** da varredura e varre pesos e `k` do RRF sobre as listas recuperadas. Cada valor de `--ef-search` é uma perna vetorial; `exata` acrescenta a busca sem índice, que é o teto do modelo |
| `./teiu avaliar --varrer ARQUIVO [--ler N]` | revarre um material gravado — outra grade de pesos, outro `k` — sem tocar no banco e sem carregar o modelo. ✅ *etapa 10*: `--ler` funde só os N primeiros trechos de cada perna. É como se mede o que a **API** entrega, que lê 200 e não 300 (P-10), sem uma segunda passada de banco — e é exato, porque as duas pernas ordenam antes de cortar. Ler mais fundo que o recuperado levanta erro |
| `./teiu avaliar [--modelo M] [--pesos 1,1] [--k 60] [--so-lexical\|--so-vetorial]` | relatório de §11 |
| `./teiu avaliar --so-lexical [--amostra N] [--configuracoes ...] [--aquecer 50]` | como a etapa 4 o implementou: `--so-lexical` é obrigatório enquanto não há perna vetorial, `--amostra` recorta o conjunto de forma determinística, `--aquecer` roda e descarta N consultas antes de medir latência |
| `./teiu servir [--porta 8000] [--host 127.0.0.1] [--sem-vetorial]` | ✅ *etapa 10*: sobe a API de §10. Imprime o estado de `/saude` antes de abrir a porta — quem sobe o servidor fica sabendo da cobertura incompleta ali, e não depois de a primeira busca sair pior |
| `./teiu servir --aferir [--url URL] [--consultas 60] [--aquecer 20] [--recuperados 200]` | ✅ *etapa 10*: a latência do **caminho servido**, em cinco cenários, decomposta em conexão, perna lexical, perna vetorial, embedding e montagem. Em processo por padrão; com `--url`, por HTTP contra um servidor no ar, e aí a diferença entre os dois é o custo de FastAPI mais a serialização |
| `./teiu chunkar` | ganha o recálculo de `lexema_df` ao fim |
| `./teiu verificar` | ganha três invariantes novas (§13) |

---

## 13. Testes

Os 39 da Fase 1 continuam. Acrescentam-se, na mesma disciplina — puro por padrão, banco só onde é
inevitável:

| Alvo | O que se prova |
|---|---|
| seleção de termos | limiar de df corta o universal; K respeitado; consulta só de palavras comuns não devolve vazio |
| fusão RRF | perna vazia não zera; presença nas duas sobe; empate estável; peso zero desliga. **A etapa 7 acrescentou dois**: que o ponto `w = 0` da varredura reproduz a perna sozinha *na vírgula* — a grade contém a própria linha de base —, e que o índice local do material preserva identidade dentro da consulta. O segundo é o único erro que a compressão do material pode introduzir, e ele apagaria em silêncio exatamente o efeito que a fusão existe para produzir |
| localização do gold | sondas → offsets, com texto sintético e elisão no meio |
| `Embeddador` falso | dimensão e determinismo, sem carregar pesos |
| **`fp16` contra `fp32`** | cosseno > 0,999 e ≥95% de sobreposição no top-10 de vizinhos, sobre uma amostra fixa — é o teste que impede a meia-precisão de P-11 degradar sem ninguém ver (pula se não houver GPU) |
| **o `dtype` dos pesos carregados** | que a linha acima está de fato comparando `fp16` com `fp32`. Acrescentado na etapa 5: um teste de igualdade não avisa quando passa a comparar duas coisas idênticas, e se `.half()` deixar de pegar o teste anterior passa com folga sem medir nada |
| redução de lote por falta de VRAM | o lote cai pela metade até caber, erro que não é de memória sobe intacto, e no mínimo desiste em vez de girar (§5) |
| contrato da API | forma da resposta e presença de todos os campos da âncora, com o embeddador falso. **A etapa 10 o desdobrou em dois arquivos**: `test_api` prova forma — que os dez campos da âncora chegam ao JSON, que `escore.vetorial` vira `null` em vez de sumir quando a perna não trouxe o chunk, que os dois modos de `/busca` se distinguem por `modo`, e que uuid torto é 400 e uuid inexistente é 404 —, e `test_busca` prova a montagem contra o banco. A serialização é testada **sem subir servidor**: um teste que precisasse de FastAPI para conferir o nome de um campo estaria medindo o framework |
| **a página de P-10** | *etapa 10*: a página 2 não repete a 1 e **é a continuação da mesma ordem** — paginar não pode reordenar, senão a página 2 é outra busca; a página depois do fim é vazia e o `recuperados` continua declarado; o teto do conjunto aparece em `no_teto`; e a contagem de acórdãos é a do **conjunto**, não a da página. Este último é regressão de um erro real: o atalho "o conjunto cabe numa página" era verdadeiro sobre o tamanho e falso sobre a página servida, e a página 40 de um conjunto de seis respondia "zero acórdãos" para uma busca que achou seis |
| **ler mais raso** | *etapa 10*: truncar um material corta as listas e não mexe no original; ler mais fundo do que se recuperou levanta erro em vez de inventar lista; e truncar no tamanho recuperado é a identidade — sem isso, a linha da API e a da avaliação estariam medindo o corte em vez da profundidade |
| busca (com banco) | filtro reduz o conjunto; filtro sem consulta funciona; página 2 não repete a 1. **A etapa 9 acrescentou quatro**: que as três amarrações devolvem o **mesmo conjunto** — sem isso, comparar o tempo delas seria comparar duas buscas —, que os filtros combinam por conjunção e não por disjunção, que `--secao` não filtra a listagem de acórdãos (responderia "tem algum chunk de VOTO", que todos têm), e que o filtro depois do `LIMIT` devolve a página vazia no menor corpus em que isso aparece |
| **a leitura do plano** | *etapa 9*: `Actual Total Time` é média por laço e tem de ser multiplicado pelos laços — esquecer isso subestima em 100× um nó dentro de um `Nested Loop`, que é onde `acordaos` cai; a subárvore de `acordaos` não é contada duas vezes; e um índice de **outra** tabela não conta como tempo dela. Este último é regressão de um erro que fazia `acordao_chunks_pkey` pontuar como `acordaos` — o veredito da desnormalização sairia invertido, e sairia com aparência de medição |
| **a variante do vetor** | *etapa 8*: o nome do índice separa as quatro variantes e cabe nos 63 caracteres do Postgres; versão de chunking estranha morre antes de virar predicado; e o predicado do índice é **a mesma string** que a busca usa — se divergirem, perde-se 1,3 GB de índice em silêncio, e o sintoma é "a perna vetorial ficou lenta", não um erro |
| **o alvo do chunk** | *etapa 8*: o teto entra no rótulo da versão quando muda e fica mudo quando não; alvo menor produz mais chunks e nenhum passa do teto; a simulação mede o texto **com** prefixo, que é o que vai ao modelo |
| **comparar dois braços** | *etapa 8*: um material gravado volta como rodadas marcadas `de_arquivo`; a perna vetorial de um material anterior à etapa 8 herda a variante do `meta` em vez de virar branco; e o que não viu as mesmas consultas na mesma ordem **não entra** na tabela |
| **o rótulo na tabela** | *etapa 8*: cinco variantes cabem na coluna e continuam distinguíveis depois do corte. Duas linhas que truncam para a mesma string são piores do que uma tabela feia — e o corte escrito à mão em quatro lugares foi o que derrubou um relatório inteiro **depois** de a varredura ter rodado |
| **as invariantes executam** | *etapa 8*: todo `%` de uma checagem de `./teiu verificar` é parâmetro ou está escapado. Uma checagem que morre ao executar só aparece no fim da varredura, com todas as outras já feitas |

Três invariantes novas em `./teiu verificar`:

1. ✅ *etapa 10*: todo trecho devolvido pela busca é `secao.texto[char_inicio:char_fim]` — JUR07 conferido
   **no caminho da API**, não só na tabela. É a primeira checagem de `verificar` que não é uma consulta:
   ela roda três buscas de verdade por `busca.hibrida` — uma sem filtro, uma com o filtro que se resolve no
   chunk e uma com o que exige a amarração de D-036 — e compara cada `trecho` devolvido com a fatia que o
   banco diz. Uma consulta que não devolve nada **conta como divergência**: um zero vindo de "nada foi
   conferido" é indistinguível de "tudo passou", e essa ambiguidade num número que aparece como `ok` é o
   pior resultado possível;
2. todo `chunk_embedding` aponta para chunk existente da versão ativa, e a cobertura por seção bate com o
   recorte declarado de P-3;
3. `lexema_df.total_chunks` corresponde à contagem real — df velha degrada a busca em silêncio, que é o
   modo de falha desta fase.

> **A etapa 6 implementou a nº 2 como três checagens, e não uma.** A chave estrangeira já garante que todo
> vetor aponta para um chunk existente, então a invariante interessante é outra: **embedding fora de P-3**
> (nenhum vetor de `QUORUM`, falha), **vetores de uma versão só** (um mesmo rótulo de modelo não pode ter
> vetores de duas versões de chunking, falha — é a armadilha que a etapa 8 vai encontrar, porque as duas
> versões dividiriam o mesmo espaço vetorial e o mesmo índice sem sintoma) e **cobertura vetorial**
> (quantos chunks do recorte estão sem vetor, **aviso**: rodada interrompida é estado legítimo, e o número
> é exatamente o que `./teiu embeddar` vai retomar).
>
> **E a etapa 8 mostrou que a nº 2 estava certa pelo motivo errado.** A checagem "vetores de uma versão
> só" varria 1,2 milhão de linhas para descobrir a mistura *depois* de ela ter estragado uma medição — e
> nem cobria o caso que já existia, `--sem-prefixo` escrevendo sob o mesmo rótulo. A migração 006 pôs
> `versao_pipeline` e `com_prefixo` na tabela de embeddings, com **chave estrangeira composta** contra
> `(id, versao_pipeline)`: escrever a mistura deixou de ser possível. As duas invariantes que sobraram são
> de catálogo e custam milissegundos — **variante presa ao chunk** (a amarra continua no lugar) e **índice
> isola a variante** (nenhum HNSW parcial só em `modelo`, que continuaria válido e serviria vizinhos de
> dois experimentos). O padrão é o de sempre nesta fase: quando dá para transformar uma checagem numa
> restrição, transforma.
>
> E acrescentou uma conferência que não é do `verificar` porque exige o modelo: a **ida e volta** de
> `./teiu embeddar`. Ela reembedda uma amostra do que acabou de ser escrito e confere que o vetor guardado
> de cada chunk é o mais próximo do vetor do texto **dele**. É o único jeito de pegar IDs e vetores
> embaralhados num laço em lote — um erro que deixa todas as chaves estrangeiras certas, todos os vetores
> com a dimensão certa, e o recall no chão.

---

## 14. Dimensionamento

**Espaço**, sobre 1.195.698 chunks (corpus inteiro menos `QUORUM`, P-3):

| Item | 384 dim | 768 dim | Os dois convivendo |
|---|---:|---:|---:|
| Banco ao fim da Fase 1 | 6,78 GB | 6,78 GB | 6,78 GB |
| Tabela de embeddings | ~1,03 GB — **medido: 1,01 GB** | ~1,95 GB | ~2,98 GB |
| Índice HNSW | ~1,40 GB — **medido: 1,30 GB** | ~2,30 GB | ~3,70 GB |
| `jurisprudencia_selecionada` + gold | ~0,13 GB | ~0,13 GB | ~0,13 GB |
| **Total** | **~9,3 GB** | **~11,2 GB** | **~13,6 GB** |

Disco não é problema em nenhum cenário (933 GB livres). **Memória é**, e é o que sobrou de restritivo
depois da GPU: manter os dois modelos indexados ao mesmo tempo põe 3,7 GB de índice numa máquina com 7,6
GB — daí o `.wslconfig` de §14.1 deixar de ser conforto e virar recomendação séria. O caminho barato, se
não se quiser mexer em nada, é **comparar os dois modelos em sequência**: indexa, mede, apaga o perdedor
(`DELETE ... WHERE modelo = ...` mais `DROP INDEX`), indexa o outro.

A projeção de ~13 GB de [STATUS.md](STATUS.md) acaba certa por acidente: ela supunha 768 em `float32` sobre
o corpus inteiro, e o que chega perto de 13 GB é rodar as duas dimensões em `halfvec` ao mesmo tempo.

**Tempo, com a GPU (P-11):**

| Etapa | Estimativa |
|---|---:|
| Carga da Jurisprudência Selecionada + gold | minutos |
| `lexema_df` (`ts_stat` sobre 1,22 mi de chunks) | minutos |
| **Embedding do corpus, 384 dim, fp16** | **1 h 19 min** — medido na etapa 6: **1 h 21 min**, dos quais 1 h 17 min de placa |
| **Embedding do corpus, 768 dim, fp16** | **3 h 08 min** |
| Índice HNSW, por modelo | 10–30 min — medido na etapa 6: **2 min 55 s** em 384 dim |
| Varredura de pesos e `k` da fusão | segundos (P-6, sobre listas já recuperadas) |
| Avaliação das 2.423 teses × 3 configurações | ~1 h |
| **Fase inteira, com os dois modelos comparados** | **~8 h** |

Contra as ~23 horas da versão em CPU deste mesmo plano — e contra as duas semanas que o desenho original
implicava. **A fase cabe num dia de trabalho**, e uma volta de comparação cabe em três horas, o que é o que
de fato importa: é isso que permite responder [D-019](DECISOES.md) (o alvo de chunk) e
[D-002](DECISOES.md) (o prefixo) com medição em vez de opinião, que era o objetivo declarado desde o
começo.

**Memória**, que é o recurso escasso — e o único que a GPU não resolveu. A construção do índice quer 2 GB
de `maintenance_work_mem`, o Postgres tem 128 MB de `shared_buffers`, e o processo de embedding ocupa
~1,4 GB de RAM mesmo rodando na placa (os pesos vão para a VRAM, mas o carregamento dos textos e o
tokenizador continuam na CPU). **Não rodar embedding e construção de índice ao mesmo tempo** — a trava de
[D-024](DECISOES.md) já garante isso entre comandos do Teiú, mas o `CREATE INDEX` manual fica de fora dela.

**VRAM** entra como recurso novo: 4 GB na placa, 3,1 livres, contra um pico medido de 407 MB (384 dim) ou
894 MB (768 dim) com lote de 32. Folga confortável — mas ela some se alguém abrir um jogo ou um editor de
vídeo no Windows durante a rodada, e é por isso que §5 pede que o comando reduza o lote e tente de novo em
vez de morrer.

### 14.1 Os 7,6 GB são configuração, não hardware

Medido depois de escrever §2.6, e muda a folga da fase inteira: **a máquina Windows tem 15,8 GB de RAM**
(`TotalPhysicalMemory` = 16.948.453.376 bytes). O WSL2 está vendo 7,6 GB porque, **sem um arquivo
`.wslconfig`, ele reserva metade da RAM do host** — e não existe `.wslconfig` em nenhum perfil de usuário
desta máquina.

```ini
# %USERPROFILE%\.wslconfig  — no Windows, não no Linux
[wsl2]
memory=11GB
swap=4GB
```

Depois de `wsl --shutdown` e reabrir, o Linux passa a ver 11 GB — o que deixa ~4,8 GB para o Windows, que
é o suficiente para ele e um navegador, e não para muito mais.

O que isso muda e o que não muda:

| | |
|---|---|
| **Muda** | `shared_buffers` do Postgres pode ir a 1–2 GB, e o índice HNSW passa a caber no cache; dá para manter os dois modelos indexados ao mesmo tempo (§14) em vez de apagar um para testar o outro; some o risco de swap |
| **Não muda** | **nada do tempo de embedding.** Depois de §2.8 ele é 1 h 19 min, e o que o determina é a GPU — não a RAM do sistema |
| **Não muda** | a conclusão de P-1 contra `float32`: 768 dimensões sem `halfvec` dariam ~8,4 GB de tabela mais índice, o que não cabe nem com 11 GB, porque o Postgres não é o único inquilino |

**Mas não se faz isto por antecipação.** Medido agora, com o banco de pé: **5,5 GB disponíveis** dos 7,6, o
container do Postgres sem limite de memória, e `shared_buffers` em 128 MB. Há uma alavanca mais barata e
mais direta antes desta:

| Ordem | Alavanca | Custo | Para quê |
|---|---|---|---|
| **1ª** | `shared_buffers` de 128 MB → 1 GB | um `docker compose restart`, sem tocar no WSL | põe o índice HNSW em cache; ataca a latência da perna vetorial, que é a peça não medida do orçamento de busca |
| 2ª | `maintenance_work_mem` elevado só na sessão do `CREATE INDEX` | nenhum | evita que o índice construa em disco |
| 3ª | `.wslconfig` | reinício do WSL, derruba os containers | só se as duas primeiras não bastarem |

Os dois gatilhos que justificariam a terceira, e nenhum deles está confirmado: **(a)** a construção do
índice HNSW cair ou passar a construir em disco, e **(b)** manter os índices de 384 e 768 dimensões vivos
ao mesmo tempo — o que a comparação de P-1 pediria, e que também se resolve comparando em sequência,
apagando o perdedor antes de indexar o outro.

Ou seja: é uma linha de configuração que compra conforto, **não compra velocidade nenhuma**, e fica
registrada como reserva com gatilho numérico — a mesma disciplina que P-7 aplica à desnormalização e P-5 à
extensão de BM25. Mede-se primeiro.

---

## 15. Ordem de execução

Dez etapas. A ordem continua sendo **o que se mede sem embedding vem antes** — não mais porque o embedding
é caro (não é mais), e sim porque o número da etapa 4 é a régua contra a qual tudo depois é julgado.

| # | Etapa | Verificável ao fim |
|---|---|---|
| 1 | ✅ Migração 004 + carga da Jurisprudência Selecionada | 17.754 teses no banco, 2.423 no recorte, 2.169 casadas — **§18** |
| 2 | ✅ Localização do gold de trecho (P-8) | % de teses com gold localizado, em varredura completa — **99,88%, §18** |
| 3 | ✅ `lexema_df` + seleção por raridade e teto (P-5) | **o efeito do teto sobre o recall** — medido, e o teto foi descartado: recall@20 de 16,7% contra 38,3% sem ele, **§18** |
| 4 | ✅ `./teiu avaliar --so-lexical` nas 2.423 teses | **corrigiu: a régua é 39,7% de recall@20, não 57%. E 73% dos acórdãos certos já estão no conjunto recuperado — §18** |
| 5 | ✅ Serviço de embedding (P-2, P-11) + teste `fp16`×`fp32` | **258,5 chunks/s medidos no projeto, cosseno mínimo de 0,99999974 — e a truncagem custa 4,4% dos tokens, não 40% — §18** |
| 6 | ✅ Embedding e índice, 384 dim, corpus inteiro | **1 h 21 min de embedding e 3 min de índice; a perna vetorial sozinha dá MRR 0,233 contra 0,137 da régua, e 0,263 sem índice — §18** |
| 7 | ✅ Fusão + varredura de pesos, `k` e `ef_search` | **a fusão bate as duas pernas e o teto do modelo: MRR 0,296 contra 0,257 da melhor perna e 0,137 da régua; a varredura de pesos não achou o que ajustar, e `ef_search` 1000 recupera 4,1 dos 5,7 pontos que o índice custava — §18** |
| 8 | ✅ Repetir 6 e 7 com 768 dim, com um alvo de chunk menor e sem prefixo | **os três braços perdem ou empatam com a configuração que a fase já tinha: 768 dim perde (z = −4,1), sem prefixo perde (z = −5,2), alvo 1.200 empata cobrando 1,67× de tudo. O que mudou foi o `k` do RRF, de 60 para 200 — §18** |
| 9 | ✅ Filtros + `EXPLAIN ANALYZE` das combinações (P-7) | **as três amarrações empatam, o planner larga os índices sozinho quando o filtro é estreito, e a desnormalização não se paga: o join custa 3,6% do plano e 5,1% do par de mesma seletividade. O achado foi outro — `iterative_scan = off` devolve 2 dos 20 vizinhos no cenário certo — §18** |
| 10 | ✅ API + paginação + avaliação final | **o número da entrega: MRR 0,299, recall@20 de 53,8% e nDCG@10 de 0,330 sobre as 2.423 teses, contra 0,137 da régua lexical. A API entrega 53,3% ao ler os 200 de P-10 — meio ponto de recall. E a latência: p50 de 2,80 s contra o orçamento de 300 ms de P-5, com 78% dela na perna lexical — §18** |

A **etapa 4 continua sendo o marco que mais importa**, e por um motivo que a GPU não mudou: existe um
número de recuperação antes de qualquer embedding. A sondagem de §2.4 diz que ele não é baixo — 57% de
recall@20 —, e isso reposiciona a fase: **a perna vetorial não é premissa, é um incremento que precisa se
justificar contra um número que já existe.** Se na etapa 7 a fusão não bater a etapa 4 em MRR, o resultado
honesto da fase é dizer isso.

> **A etapa 4 mediu, e o número é 39,7%** — ver [§18](#18-resultados-por-etapa)
> e [D-031](DECISOES.md#d-031). A afirmação de fundo deste parágrafo fica de pé, e mais forte do que
> estava: a perna lexical sozinha recupera dois quintos dos acórdãos no top-20 e, o que importa mais,
> **73% deles já estão no conjunto que ela traz, mal ordenados.** O que a perna vetorial tem de provar
> não é achar o que falta — é ordenar o que já veio.
>
> **E a etapa 7 respondeu à frase que fecha o parágrafo acima** ("se a fusão não bater a etapa 4 em MRR, o
> resultado honesto da fase é dizer isso"): bateu, com folga e pareada — **MRR de 0,296 contra 0,137**, 400
> teses ganhas contra 90 perdidas no recall@20. Ver [D-034](DECISOES.md#d-034).

O que mudou é que **não há mais um "ponto de decisão" antes do qual nada longo pode rodar**. A etapa 8, que
antes autorizava ou não uma rodada de 12,7 horas, virou simplesmente "rodar de novo com outros
parâmetros" — três horas por volta. É a diferença entre planejar em torno de um gasto irreversível e
poder experimentar.

E aparece uma etapa que o plano em CPU não podia se dar ao luxo de ter: **a etapa 8 inclui rechunkar com
um alvo menor** e medir. Era a pergunta que §2.5 levantou (38,3% dos chunks truncados a 512 tokens) e que
o custo de 36 horas tornava retórica.

---

## 16. Riscos da fase

| Risco | Impacto | Mitigação |
|---|---|---|
| ~~**38,3% dos chunks truncados a 512 tokens** (§2.5)~~ **40,3%, e custa 4,4% dos tokens** (etapa 5) | Pernas enxergam corpora diferentes; fusão distorcida sem sintoma | **Dimensionado na etapa 5**: a truncagem come 4,4% do material, não 40%. Continua valendo a etapa 8 — rechunkar com alvo menor e medir —, agora sabendo que o teto do ganho é pequeno. O relatório declara as duas taxas |
| `ts_rank_cd` sem suporte de índice (§2.3) | Busca inutilizável | P-5, com gatilho numérico para extensão de BM25 |
| ~~**Memória para dois índices HNSW ao mesmo tempo** (§14)~~ **redimensionado na etapa 6** | `CREATE INDEX` cai ou constrói em disco | O de 384 dim custou **2 min 55 s e 1.331 MB**, com o banco em 9,3 GB. Os dois convivendo dariam ~3,7 GB de índice, e a alavanca que faltava não era `.wslconfig`: era **`shm_size` do contêiner**, porque a construção paralela aloca o `maintenance_work_mem` em `/dev/shm` (§18) |
| ~~Índice HNSW maior que o cache~~ **medido na etapa 6** | Latência dominada por I/O | Frio e quente medidos: **410 ms** na mediana das 50 consultas de aquecimento contra **24 ms** depois. A latência quente cabe onze vezes dentro do gatilho de 300 ms de P-5 — `shared_buffers` continua sendo a alavanca, e deixou de ser urgente |
| Modelo aberto fraco em português jurídico | Compromete tudo a jusante | Risco herdado de [D-003](DECISOES.md); agora medido no corpus inteiro, em ~2 h, antes de qualquer compromisso |
| Conjunto de avaliação enviesado ao Plenário e ao VOTO | Recall medido melhor que o real | Cortes obrigatórios por colegiado e por seção (§11); dito no relatório |
| **A consulta do gabarito é um enunciado, não uma pergunta de gente** (etapa 3) | Todo número da fase mede um tipo de consulta que não é o de JUR02 — inclusive a régua da etapa 4 | Sem mitigação técnica: os números valem para **comparar configurações**, não para prever o que o usuário vê. Declarado em todo relatório; corrigir exige consultas humanas com julgamento humano |
| **VRAM disputada com o Windows** (§2.8) | Rodada morre no meio por falta de memória na placa | Lote configurável, com redução automática e nova tentativa (§5); pico medido de 407 MB contra 3,1 GB livres |
| `fp16` degradar a qualidade sem sintoma | Recuperação pior sem causa aparente | Conferido (cosseno > 0,999) e transformado em teste de regressão (§13) |
| Rodada de embedding cai no meio | Perda de trabalho | Retomável por anti-junção, lista fechada antes da escrita ([D-025](DECISOES.md)), trava de [D-024](DECISOES.md) |
| ~~API respondendo com perna vetorial incompleta~~ **fechado na etapa 10** | Resultado ruim sem sintoma | `/saude` declara a cobertura como **razão** (vetores sobre o recorte de P-3, pelo mesmo `chunks_a_embeddar` que `./teiu embeddar` usa) e lista quatro problemas nomeados: sem vetor nenhum, cobertura parcial, sem índice HNSW, e `lexema_df` velha. A perna ausente também aparece na **resposta da busca**, em `aviso` — quem consome `/busca` não precisa consultar `/saude` para saber que recebeu meia fusão |
| **O padrão de um parâmetro discordar do valor adotado** *(etapa 10)* | Recall pior sem sintoma nenhum | Achado por acidente: `EF_SEARCH` ficou em 100 por três etapas porque toda avaliação passava 1000 na linha de comando, e o caminho servido não passa. É o segundo caso do mesmo modo de falha (o primeiro foi o `k` do RRF na etapa 8). Mitigação adotada: teste que trava o valor com o motivo escrito, como o de `K_RRF` |
| ~~Dependências saltam de 54 MB para 3,5 GB (CUDA)~~ **6,4 GB** (etapa 5) | Instalação e CI mais pesados | `requirements-ml.txt` separado, com a linha de CPU comentada ao lado (§5). **E a versão do torch presa a `+cu126`**: sem isso o pip instala a compilação de CUDA 13 do PyPI, que não fala com o driver desta máquina e não levanta erro ([D-032](DECISOES.md#d-032)) |
| ~~36 h de CPU por rodada inviabiliza iterar~~ | — | **Resolvido por P-11**: 1 h 19 min na GPU. Era o risco nº 1 deste plano |

---

## 17. Decisões suas

**Nenhuma bloqueia a fase**, e a GPU aposentou as duas que eram difíceis — quanto tempo de CPU autorizar,
e o que deixar de fora para caber. Sobraram duas, e nenhuma é urgente:

1. **Elevar o limite de memória do WSL** (§14.1). Três linhas num arquivo e um reinício do WSL. Não
   acelera nada; tira risco da construção dos índices e permite comparar os dois modelos sem apagar um
   para testar o outro. Custa ~4,8 GB restantes para o Windows, o que é confortável para navegador e
   editor, e apertado para mais que isso.
2. **LGPD.** Continua listada como bloqueio da Fase 3, mas é esta fase que constrói a busca full-text
   sobre campos com nome de pessoa. A API é local e não muda nada hoje; a decisão só fica mais perto.

E uma observação que não é decisão: **as três horas por volta de comparação são o ativo mais valioso desta
fase.** Elas é que permitem responder às perguntas que o projeto vinha adiando desde a Fase 1 — o alvo de
chunk de [D-019](DECISOES.md), o prefixo determinístico de [D-002](DECISOES.md), a dimensão do vetor — com
medição em vez de argumento. Vale gastar essas voltas.

E uma que não é decisão, é aviso: **a Fase 5 contava com a súmula como âncora de `consolidado`, e nenhuma
das 2.423 teses do recorte traz `NUMSUMULA`** (§2.1). O vínculo terá de vir do arquivo de súmulas, que é
outro download — 800 KB, listado no mesmo manifesto. Barato, mas não estava previsto.

---

## 18. Resultados por etapa

*O que cada etapa de §15 mediu de fato, acrescentado conforme ela é executada. O "porquê" de cada decisão
fica em [DECISOES.md](DECISOES.md); aqui ficam os números.*

### Etapa 1 — Migração 004 e carga da Jurisprudência Selecionada ✅ *16/08/2026*

Os números de §2.1 saíram da sondagem e viraram varredura completa, e **bateram todos**: 17.754 teses no
banco, 2.423 no recorte 2022+, 2.169 acórdãos distintos, **100% casados**, zero descartes. Três desvios do
esquema de §4, todos por contato com o dado, em [D-028](DECISOES.md#d-028). Carga em 11 s, mais 25 s de
download.

### Etapa 2 — Localização do gold de trecho (P-8) ✅ *16/08/2026*

Decisão em [D-029](DECISOES.md#d-029). Varredura completa das 2.423 teses em **3,7 segundos**:

| | |
|---|---:|
| Teses com gold localizado | **2.420 de 2.423 — 99,88%** |
| Faixas de ouro | **9.835** (média de 4,06 por tese localizada) |
| Sondas extraídas · casadas | 9.692 · 8.231 (84,9%) |
| Sondas ambíguas (casam em mais de um ponto) | **1.191 — 14,5% das casadas** |
| Não-localizadas | **3** (0,12%), todas diagnosticadas |

**O que a sondagem de §2.2 não tinha visto, e mudou o desenho.** Ela media se o excerto casava; não media
se casava em **um** lugar. Casa em mais de um em 14,5% dos casos, e **90% disso é o mesmo trecho aparecendo
no `RELATORIO` e no `VOTO`** — o voto do relator transcreve a instrução, e as duas cópias são literais.
Daí a regra de gravar toda ocorrência ([D-029](DECISOES.md#d-029)): descartar as ambíguas custaria 2,3% das
teses e não compraria precisão nenhuma.

**O viés de §2.2, agora na varredura completa** — é esta tabela que §11 manda repetir em todo relatório de
avaliação:

| Seção | Faixas de ouro | | Chunks do corpus | |
|---|---:|---:|---:|---:|
| **VOTO** | 7.521 | **76,5%** | 219.786 | 17,9% |
| RELATORIO | 1.929 | 19,6% | 769.840 | **62,9%** |
| ACORDAO | 173 | 1,8% | 169.458 | 13,8% |
| VOTOMINISTROREVISOR · DECLARACAOVOTO · SUMARIO · VOTOCOMPLEMENTAR | 212 | 2,1% | 36.614 | 3,0% |
| **QUORUM** | **0** | **0,0%** | 28.751 | 2,3% |

A linha do `QUORUM` é a primeira medição a favor de **P-3**: zero faixas de ouro em 28.751 chunks. Deixá-lo
fora da perna vetorial deixou de ser argumento e virou número.

**As três não-localizadas têm causa nomeada, e não é o corpus.** O relatório diagnostica cada uma pelo
maior prefixo e maior sufixo da sonda presentes no acórdão — 77 de 80 no Acórdão 1616/2023, 72 de 80 no
1208/2024. O texto está lá; o que quebra a janela de 80 caracteres é **edição do editor dentro dela**:
anonimização (`[contratada]`, `[farmácia]`) e elisão (`[...]`) inseridas no meio da frase. É falha de
sonda, não de dado — e é exatamente o que uma taxa de 99,88% esconderia se o relatório só contasse.

**E uma primeira olhada em [D-019](DECISOES.md), de graça, que o gold torna possível:** **99,89% das faixas
de ouro cabem inteiras dentro de algum chunk** de `c2-a1800-s1` — 11 de 9.835 são partidas por um corte. As
29,2% que tocam dois chunks são quase todas a sobreposição de um parágrafo fazendo o que ela existe para
fazer. **Não é veredito** — o veredito é recall, e vem na etapa 8 —, mas é sinal de que o alvo de 1.800 não
está partindo o material que o gabarito julga.

*Descartada no caminho:* a métrica "que fração do chunk é ouro" (5,0% de média). Ela não mede nada — a
faixa tem 80 caracteres por construção, então a fração é o inverso do tamanho do chunk. O que mede é
contenção.

`./teiu verificar` ganhou duas invariantes, e passam na varredura completa: faixa dentro dos limites da
seção, e `secao.texto[ini:fim]` do gold aparecendo literalmente no excerto da tese — a disciplina de JUR07
aplicada ao gabarito.

### Etapa 3 — Como limitar os candidatos da perna lexical (P-5) ✅ *16/08/2026*

Decisão em [D-030](DECISOES.md#d-030). A pergunta que a etapa tinha para responder era estreita — *o que o
teto de candidatos custa em recall* — e a resposta derrubou o teto.

**`lexema_df`, primeiro.** `ts_stat` sobre os 1.224.449 chunks: **1.235.169 lexemas distintos**, 123 MB,
**45 s** de recálculo. E uma correção de §2.3: **só 4 lexemas estão em 100% dos chunks** — `acorda`,
`seca`, `tcu`, `trech` —, não sete. `sessa` (1.224.418), `process` e `rel` (1.224.264) param a alguns
milhares do total; a amostra de 3% arredondava os três para 100%. Do outro lado da distribuição,
**573.646 lexemas aparecem num chunk só** — 46% da tabela é hapax, que é o material que a seleção por
raridade existe para achar.

**A sondagem.** 120 teses do recorte, sorteadas por `md5(chave_origem)`, todas com gold de trecho; nove
configurações sobre a mesma amostra; profundidade de 300 trechos por consulta; `k` = 20.

| teto | limiar | termos | candidatos | mediana | p95 | pior | r@1 | r@20 | MRR | trecho | perdeu | ganhou | z |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| — | 5% | 10 | 123.102 | 2,50 s | 5,09 s | 6,30 s | 4,2% | **38,3%** | 0,110 | 15,8% | — | — | — |
| **20k** | 5% | 10 | 20.000 | 0,42 s | 0,54 s | 0,57 s | 3,3% | **16,7%** | 0,059 | 6,7% | 34 | 8 | **4,0** |
| **100k** | 5% | 10 | 100.000 | 1,95 s | 2,35 s | 2,43 s | 5,0% | 34,2% | 0,113 | 17,5% | 10 | 5 | 1,3 |
| — | 100% | 8 | 75.576 | 0,98 s | 4,08 s | 5,52 s | 2,5% | **40,8%** | 0,101 | 16,7% | 5 | 8 | −0,8 |
| — | 2% | 10 | 52.645 | 0,67 s | 1,33 s | 2,29 s | 3,3% | 36,7% | 0,103 | 18,3% | 10 | 8 | 0,5 |
| **—** | **1%** | **10** | **21.675** | **0,23 s** | **0,55 s** | 0,91 s | 2,5% | **35,8%** | 0,099 | 15,8% | 15 | 12 | 0,6 |
| — | 0,5% | 10 | 8.079 | 0,08 s | **0,29 s** | 5,24 s | 0,8% | 30,8% | 0,077 | 13,3% | 18 | 9 | 1,7 |
| — | 1% | 6 | 16.321 | 0,15 s | 0,40 s | 0,49 s | 1,7% | 34,2% | 0,087 | 15,0% | 17 | 12 | 0,9 |
| — | 1% | 4 | 11.376 | 0,11 s | 0,22 s | 0,36 s | 0,8% | 29,2% | 0,071 | 11,7% | 21 | 10 | 2,0 |

`z` é McNemar contra a referência, sobre as consultas em que as duas discordam: `(perdeu − ganhou) /
√(perdeu + ganhou)`. Com 120 consultas o erro padrão de um recall de 35% é de 4,3 pontos, e quase toda
diferença desta tabela é menor que isso — o teste pareado é o que separa diferença de sorteio.

**O teto não é um teto, é um recorte temporal.** Numa consulta da amostra, com teto de 20.000:

| ano | candidatos que o teto deixou passar |
|---|---:|
| 2022 | 1 |
| 2023 | 1 |
| **2024** | **19.990** |
| 2025 | 6 |
| 2026 | 2 |

O `LIMIT` interrompe uma varredura em ordem de bloco, e os blocos estão em ordem de carga, que é por ano.
Isso reposiciona a tabela de §2.4: a comparação "cortar 45% do corpus contra manter o corpus inteiro com
teto" comparava, sem saber, **duas formas de encolher o corpus** — e a segunda é pior, porque encolhe 92%
em vez de 45% e não declara o quê.

> **A etapa 4 corrigiu uma leitura desta grade, e só uma.** O empate entre o padrão de 1% e a linha "sem
> limiar, 8 termos" (z = 0,6) era **falta de potência da amostra de 120**: sobre 2.423 consultas o mesmo
> teste pareado dá **z = −6,0**, e o limiar de 1% custa 5,0 pontos de recall@20. A escolha do padrão fica
> de pé — ela agora se justifica por trade-off medido, 5 pontos contra 6,7× de p95 —, e o que muda é a
> frase "sem custo de recall". Ver [§18](#18-resultados-por-etapa)
> e [D-031](DECISOES.md#d-031). O veredito sobre o **teto** não muda: ele foi rejeitado por z = 4,0 com
> mais que o dobro de perda, e nada nesta etapa o reabilita.

**A leitura que decide o padrão.** Ao mesmo orçamento de ~20 mil candidatos, o teto entrega 16,7% de
recall@20 e a seleção por raridade entrega 35,8% — **mais que o dobro, e mais rápido** (0,23 s contra
0,42 s de mediana). Fora a linha do teto, **todas as configurações caem entre 29% e 41% de recall@20, e
só a de 4 termos chega ao limite de |z| = 2 contra a referência**; o que separa umas das outras por uma
ordem de grandeza é a latência. O padrão adotado — **limiar de 1%, 10 termos, sem teto** — é o ponto onde
a mediana cai 11× e o recall não se move além do ruído (z = 0,6).

**O gatilho de contingência de P-5 não disparou.** A regra era trocar por uma extensão de BM25 se a
seleção por raridade não pusesse o p95 abaixo de 300 ms. Ela põe: limiar de 0,5% fecha em **0,29 s de
p95**. O padrão escolhido fica em 0,55 s porque os 5 pontos de recall@20 que separam as duas linhas valem
mais, nesta fase, do que 250 ms — e a troca fica medida, para o dia em que a API precisar dela.

**E uma medição que não fecha, declarada em vez de escondida.** A linha "8 termos mais raros, sem limiar"
é a configuração da sondagem de §2.4, e dá **40,8% de recall@20** aqui contra os **56,7%** relatados lá.
É a melhor linha da grade, o que é coerente, mas 16 pontos abaixo. As amostras são diferentes (120 teses
contra 60) e a de §2.4 usava uma `lexema_df` amostrada em 3% dos chunks, que ordena a raridade pior.
**A etapa 4 decide**, sobre as 2.423 teses — é literalmente o que ela existe para fazer.

**O defeito que a grade não pegou, e o que ele diz do gabarito.** Um teste de fumaça com uma consulta
escrita à mão — *"responsabilidade solidária de empresa contratada por sobrepreço em obra pública"* —
levou **15,4 segundos** com o padrão recém-escolhido. Nenhum dos termos fica abaixo de 1%, a regra de
borda para esse caso era "use todos", e ela ressuscita o `OR` ingênuo de §2.3: o mais raro é `sobreprec`
(1,79% do corpus), o mais comum é `public` (41,3%), e juntos dão 788 mil candidatos. A regra passou a ser
uma **banda em torno do termo mais raro** — até o dobro do df dele —, que devolve `sobreprec` e `solid`,
53 mil candidatos e **0,59 s**.

O conserto é pequeno; o que ele revela não é. **Nenhuma das 120 teses da sondagem cai nesse caso no
limiar de 1%** — só três caem, e no limiar de 0,5%, que é o que explica o pior caso de 5,24 s daquela
linha. O gabarito é feito de **enunciados**: texto editorial denso, redigido para ser preciso, cheio de
termo raro. **A consulta que uma pessoa digita não é isso.** A grade mediu recall e latência sobre um tipo
de consulta que não é o de JUR02, e isso limita o que qualquer número desta fase pode prometer — inclusive
o da etapa 4. Continua valendo como régua **de comparação entre configurações**, que é para o que ela
existe; não vale como previsão do que o usuário vai ver. Corrigir exigiria consultas escritas por gente,
com julgamento humano, e isso não está no plano de nenhuma fase.

*Descartado no caminho:* medir o teto contra a hipótese de que ele corta "os piores candidatos primeiro".
Não corta nada por qualidade: a ordem é de bloco. Uma vez visto o histograma por ano, não há variante do
teto que valha medir — nem 5.000, nem 50.000 —, porque todas recortam a mesma dimensão errada.

### Etapa 4 — A régua: recall da perna lexical sobre o recorte inteiro ✅ *17/08/2026*

Decisão em [D-031](DECISOES.md#d-031). Módulo [`avaliar.py`](../src/teiu/avaliar.py) e o comando
`./teiu avaliar --so-lexical`. **2.423 consultas** — todas as teses do recorte com acórdão casado —, duas
configurações sobre exatamente a mesma lista, 50 consultas de aquecimento descartadas antes de medir.

| | consultas | r@1 | r@5 | r@10 | **r@20** | MRR | nDCG@10 | trecho r@20 | trecho nDCG@10 | mediana | p95 | pior |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **A · padrão D-030** — limiar 1%, 10 termos | 2.423 | 6,1% | 20,8% | 29,3% | **39,7%** | 0,137 | 0,163 | 19,6% | 0,026 | **0,24 s** | **0,66 s** | 5,44 s |
| B · §2.4 — sem limiar, 8 termos | 2.423 | 6,5% | 22,0% | 32,7% | **44,7%** | 0,149 | 0,179 | 22,4% | 0,031 | 0,98 s | 4,39 s | 9,75 s |

**Os 57% de §2.4 não se reproduzem, e a diferença não é da amostra.** A configuração literal daquela
sondagem dá **44,7%** aqui — 12 pontos abaixo dos 56,7% relatados sobre 60 consultas. A etapa 3 já tinha
visto 40,8% em 120; passar para 2.423 moveu o número para cima, não para os 57%. O que §2.4 tinha de
diferente era a `lexema_df` amostrada em 3% dos chunks, que ordena a raridade pior. **A régua da fase
passa a ser 39,7%**, que é o que o padrão em produção entrega.

**E o empate da etapa 3 entre as duas configurações era falta de potência.** Sobre 120 consultas, McNemar
dava z = 0,6 e a leitura foi "dentro do ruído". Sobre 2.423, o mesmo teste dá **z = −6,0** — B perdeu 142
consultas e ganhou 262. O limiar de 1% custa **5,0 pontos de recall@20 e 0,012 de MRR**, e compra 4,1× de
mediana e **6,7× de p95**. [D-030](DECISOES.md#d-030) segue vigente, agora por trade-off medido em vez de
por empate.

**O achado da etapa: o problema é ordenação, não recuperação.**

| Onde está o acórdão certo | A | B |
|---|---:|---:|
| top-20 | 39,7% | 44,7% |
| top-50 | 55,4% | 61,7% |
| top-100 | 66,0% | 71,5% |
| **em qualquer posição lida** | **73,0%** | **79,4%** |

Cada consulta lê 300 trechos, que dão uma mediana de **161 acórdãos distintos**. Em **73% das teses o
acórdão certo está nessa lista** e não está no top-20 — quase o dobro do que o topo mostra. É o que
reposiciona as etapas 6 a 8: **a perna vetorial não precisa achar o que o `tsvector` não acha; precisa
ordenar melhor o que ele já traz.** E é também o teto de qualquer re-ranqueamento nesta profundidade: 73%,
porque ninguém sobe o que não foi trazido. No nível de trecho a distância é maior ainda — 57,0% têm um
chunk de ouro em algum lugar dos 300, contra 19,6% nos 20 primeiros.

**Os cortes obrigatórios de §11, que é onde a média esconde o problema.** Por colegiado, configuração A:

| colegiado | teses | r@20 acórdão | MRR | r@20 trecho |
|---|---:|---:|---:|---:|
| Plenário | 1.209 | **52,8%** | 0,199 | 24,9% |
| Primeira Câmara | 663 | 27,1% | 0,079 | 14,6% |
| Segunda Câmara | 551 | 26,1% | 0,073 | 13,8% |

**O Plenário recupera duas vezes melhor que as câmaras, e é metade do gabarito**: 39,7% é média de duas
populações que não se parecem. Por tamanho de acórdão, a explicação de parte disso:

| tamanho (chunks da versão ativa) | teses | r@20 | MRR |
|---|---:|---:|---:|
| 5–12 | 137 | 32,1% | 0,089 |
| 13–40 | 1.000 | 32,1% | 0,100 |
| **41+** | 1.286 | **46,4%** | 0,172 |

**Acórdão grande é recuperado melhor**, e isso é estrutural: o ranqueamento é por chunk e o agrupamento por
acórdão é apresentação (P-6), então um documento de 200 chunks compra mais bilhetes que um de 6 na mesma
loteria. Não é defeito a consertar aqui; é viés a declarar, e é aviso para o desenho da fusão.

Por seção do gold — o corte que testa P-3 diretamente. Uma tese com ouro em duas seções entra nas duas
linhas, e o recall de trecho de cada linha só conta acertos nas faixas daquela seção:

| seção | teses | r@20 acórdão | r@20 trecho | MRR |
|---|---:|---:|---:|---:|
| VOTO | 2.317 | 39,3% | 16,9% | 0,135 |
| RELATORIO | 948 | 43,8% | 12,2% | 0,152 |
| ACORDAO | 154 | 43,5% | 11,7% | 0,158 |
| VOTOMINISTROREVISOR | 43 | 46,5% | 14,0% | 0,174 |
| DECLARACAOVOTO | 25 | 64,0% | 20,0% | 0,270 |
| SUMARIO | 20 | 45,0% | 10,0% | 0,205 |
| VOTOCOMPLEMENTAR | 14 | 64,3% | 21,4% | 0,239 |

**O `QUORUM` não tem uma linha aqui**, porque não tem uma faixa de ouro sequer — a etapa 2 já tinha medido
isso em 28.751 chunks, e é a segunda medição a favor de P-3.

**A latência, e por que ela precisou de aquecimento.** Com o contêiner recém-iniciado a mesma consulta leva
**3,83 s**; na segunda vez, **0,23 s** — 16×, e o número frio é o que iria para o relatório se a rodada
começasse do zero. Daí `--aquecer 50`, declarado no cabeçalho, e a tabela por quarto da rodada que mostra
o resto: mediana de 0,23 s no primeiro quarto e 0,24 s no último, sem deriva. O **pior caso de A é 5,44 s**
— existe, e não aparece em amostra de 120 consultas.

**Comportamento das duas configurações**, que explica a diferença de recall:

| | termos (mediana) | candidatos (mediana) | rasas | vazias | reintroduziram | só comuns | minutos |
|---|---:|---:|---:|---:|---:|---:|---:|
| A · padrão | 5 | 22.529 | 3 | 0 | 0 | 67 | 12,1 |
| B · §2.4 | 8 | 76.666 | 3 | 0 | 0 | 0 | 64,2 |

O limiar de 1% deixa a consulta com **5 lexemas de mediana**; B usa sempre 8, procura 3,4× mais candidatos
e recupera 5 pontos a mais. E **67 consultas (2,8%) caem na regra de borda "só termos comuns"** que a etapa
3 descobriu por acidente num teste de fumaça: o caminho existe no gabarito, é raro, e agora tem tamanho.

**As três teses sem gold de trecho** ([D-029](DECISOES.md#d-029)) ficam fora do denominador de trecho e
dentro do de acórdão, nominalmente listadas no relatório: duas têm o acórdão recuperado (posições 39 e 11)
e uma não aparece.

*Descartado no caminho:* refazer a sondagem de §2.4 com as 60 teses originais para explicar os 16 pontos.
A amostra daquela sondagem não foi guardada, a `lexema_df` dela era outra (3% dos chunks) e não existe
mais, e o número que interessa — o do conjunto inteiro — já está medido. Reconstruir o passado custaria
mais do que vale saber por que ele estava errado.

### Etapa 5 — O serviço de embedding ✅ *17/08/2026*

Decisão em [D-032](DECISOES.md#d-032). Módulo [`embedding.py`](../src/teiu/embedding.py),
`requirements-ml.txt` e o comando `./teiu embedding aferir`, medido sobre **2.000 chunks reais** da versão
`c2-a1800-s1` (média de 1.874 caracteres) — não sobre texto sintético, e não nesta ou naquela máquina:
nesta, pelo virtualenv do projeto.

**A pergunta da etapa era se §2.8 se reproduz dentro do projeto. Reproduz.**

| | taxa | recorte de P-3 (1.195.698 chunks) | pico de VRAM | ganho sobre CPU |
|---|---:|---:|---:|---:|
| **`cuda` fp16** | **258,5 /s** | **1 h 17 min** | 389 MB | **22,5×** |
| `cuda` fp32 | 85,1 /s | 3 h 54 min | 754 MB | 7,4× |
| `cpu` fp32 | 11,5 /s | 28 h 51 min | — | 1,0× |

§2.8 tinha medido 251 /s e 407 MB, e projetado 1 h 19 min: bate. **O que não bate é o ganho**, e para
menos: a CPU deste ambiente faz 11,5 chunks/s contra os 9,32 de §2.5, então a placa vale **22,5×**, não
27×. A conclusão fica onde estava — 1 h 17 min contra 28 h 51 min decide a fase do mesmo jeito.

**A meia precisão é ainda mais inofensiva do que a sondagem dizia**, sobre 256 chunks iguais nas duas
precisões:

| | §2.8 | **etapa 5** | critério de §13 |
|---|---:|---:|---:|
| cosseno mínimo `fp16` × `fp32` | 0,999757 | **0,99999974** | > 0,999 |
| top-10 de vizinhos coincidente | 98,9% | **99,8%** | ≥ 95% |

E o teste de regressão ganhou **um segundo teste, que confere o pressuposto do primeiro**: um teste de
igualdade não avisa quando passa a comparar duas coisas idênticas. Se `.half()` deixasse de pegar numa
versão futura do `sentence-transformers`, a comparação viraria `fp32` contra `fp32`, passaria com folga e
não estaria medindo nada. O teste novo lê o `dtype` dos pesos carregados; o relatório imprime a mesma
linha.

**O achado da etapa está na truncagem, e ele desinflama o risco nº 1 de §16.**

| | |
|---|---:|
| Caracteres por token | **3,84** (§2.5: 3,81) |
| Mediana de tokens por chunk | **496** (máximo observado: 826) |
| **Chunks acima de 512 tokens** | **40,3%** (§2.5: 38,3%, sobre 256 chunks) |
| **Tokens além do corte** | **4,4%** |

As duas últimas linhas medem coisas diferentes, e a segunda nunca tinha sido medida. Que 40% dos chunks
sejam truncados soa como meio corpus invisível para a perna vetorial; o que se perde de fato é **4,4% do
material**, porque a mediana estoura o limite por poucos tokens e não por centenas. A assimetria entre as
duas pernas existe e continua sendo argumento para a etapa 8 medir um alvo de chunk menor — mas ela é de
4% do texto, não de 40%. (Os 40,3% são do recorte de P-3; sobre o corpus inteiro, com `QUORUM`, são 39,6%
— o resto da diferença para os 38,3% de §2.5 é amostra de 256.)

**Latência de embeddar uma consulta**, que é o único caminho quente do modelo: **8,7 ms** na placa e
23,3 ms na CPU (mediana de 30). §2.7 tinha medido 20,1 ms em CPU. As duas cabem no orçamento da busca, que
é gasto no Postgres — a API pode deixar a placa livre.

**Duas invariantes que a etapa 6 vai precisar, medidas aqui:** duas passadas do mesmo texto dão cosseno
**1,00000000** (é o que autoriza retomar uma rodada interrompida por anti-junção, inclusive em outro
dispositivo), e o prefixo de tarefa de P-2 move o vetor em **0,0081** de cosseno — pouco para o olho, e
**dezenas de milhares de vezes** o que a meia precisão move. Trocar `query:` com `passage:` é um erro real
e silencioso, e é por isso que ele não fica na mão do chamador.

**O que custou a etapa, e não estava no plano.** A instalação com CUDA pesa **6,4 GB**, e não os ~3,5 GB
que §5 estimou, mais **977 MB** de pesos em cache: as bibliotecas CUDA vêm hoje como pacotes separados
(cuDNN, cuBLAS, NCCL) em vez de dentro do wheel. E a primeira tentativa de instalação **instalou limpa e
não enxergou a placa** — `--extra-index-url` com `torch>=2.4` faz o pip preferir o PyPI, que publica torch
compilado para CUDA 13, e o driver desta máquina fala CUDA 12.6. O sintoma foi `torch.cuda.is_available()`
falso dentro de um `UserWarning`. Daí a versão presa a `torch==2.13.0+cu126` e o comentário no topo do
arquivo: é a linha que alguém vai errar. Ver [D-032](DECISOES.md#d-032).

*Fora do escopo, de propósito:* escrever vetor no banco, o índice HNSW e qualquer afirmação sobre qualidade
de recuperação. Velocidade e precisão numérica são propriedades do serviço; **se o modelo recupera
jurisprudência do TCU é a etapa 6**, contra os 39,7% de [D-031](DECISOES.md#d-031).

### Etapa 6 — Embedding do corpus, índice HNSW e a perna vetorial ✅ *17/08/2026*

Decisão em [D-033](DECISOES.md#d-033). Módulos [`embeddar.py`](../src/teiu/embeddar.py) e
[`busca_vetorial.py`](../src/teiu/busca_vetorial.py), os comandos `./teiu embeddar`, `./teiu indexar`,
`./teiu buscar --vetorial` e `./teiu avaliar --so-vetorial`, e três invariantes novas em `./teiu verificar`.

**A escrita: 1 h 21 min, e a projeção da etapa 5 bateu no minuto.**

| | |
|---|---:|
| Chunks embeddados | **1.195.698** — o recorte de P-3 inteiro |
| Tempo total | **1 h 21 min** (243,7 chunks/s) |
| — modelo (a placa) | 1 h 17 min · **95,3%** |
| — escrita (`COPY`) | 3 min 8 s · 3,9% |
| — leitura dos textos | 35 s · 0,7% |
| Pico de VRAM | 390 MB (lote de 32, nenhuma redução) |
| Tabela · índice · banco | 1.038 MB · 1.331 MB · **9,3 GB** |

A etapa 5 projetou 1 h 17 min de placa, e foi 1 h 17 min de placa. **O que não estava projetado é a
divisão**: 95,3% do relógio é o modelo, e guardar 1,2 milhão de vetores no Postgres custa **3 minutos**.
Era a pergunta que §14 não respondia — e ela importa porque decide onde otimizar se um dia for preciso:
não é no banco.

**O índice levou 2 min 55 s, e não os 10 a 30 minutos de §14.** A estimativa era grosseira e errou para
mais; o tamanho, 1.331 MB, errou pouco (§14 projetou ~1,40 GB).

**A conferência de ida e volta, que é a novidade de desenho da etapa.** Reembeddar 512 chunks já escritos e
comparar com o que voltou do banco: **cosseno mínimo de 0,99999971** e **zero deslocados**. As duas medidas
respondem a coisas diferentes — a primeira diz que **guardar em `halfvec` não custa nada** (P-1 escolheu
meia precisão por memória em §2.6, e a etapa 5 mediu a meia precisão no *cálculo*; na *guarda* nunca tinha
sido medida, e o motivo de ser tão barata é que o vetor já sai da placa em `fp16`); a segunda é a única
conferência que pega ID e vetor embaralhados num laço em lote, um erro que deixa todas as chaves
estrangeiras certas, todos os vetores com a dimensão certa, e o recall no chão.

**O resultado da etapa — a perna vetorial contra a régua, sobre as mesmas 2.423 teses:**

| | r@1 | r@10 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | mediana | p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **A · vetorial, HNSW** (ef_search 300) | 16,8% | 37,2% | **42,8%** | **0,233** | **0,260** | 26,9% | **0,02 s** | **0,06 s** |
| B · lexical — a régua de [D-031](DECISOES.md#d-031) | 6,1% | 29,3% | 39,7% | 0,137 | 0,163 | 19,6% | 0,24 s | 0,66 s |
| **C · vetorial, busca exata** (sem índice, o teto do modelo) | 19,0% | 41,7% | **48,5%** | **0,263** | **0,293** | 30,2% | 0,19 s | 0,20 s |

**A perna vetorial ganha em tudo, e ganha mais no topo do que no balaio.** Contra a régua: recall@20 sobe
3,1 pontos, mas **o MRR sobe 70% e o recall@1 quase triplica**. É exatamente o formato que a etapa 4 pediu
que se medisse — a pergunta não era achar mais, era ordenar melhor.

E a confirmação está na linha que a etapa 4 inventou:

| Onde está o acórdão certo | A (HNSW) | B (lexical) | C (exata) |
|---|---:|---:|---:|
| top-20 | 42,8% | 39,7% | **48,5%** |
| top-50 | 50,6% | 55,4% | 57,3% |
| **em qualquer posição lida** | 62,2% | **73,0%** | 71,5% |

**A perna vetorial não recupera mais do que a lexical — recupera o mesmo e ordena melhor.** Com busca
exata, "qualquer posição lida" dá 71,5% contra os 73,0% da lexical: empate técnico no que entra no balaio,
e 9 pontos de vantagem no top-20. As duas pernas chegam perto do mesmo teto por caminhos diferentes, que é
a condição para a fusão da etapa 7 valer a pena.

**Quanto o índice HNSW custa, medido em vez de suposto.** É a comparação A contra C, sobre as mesmas
consultas:

| | recall@20 | MRR | mediana | p95 | McNemar |
|---|---:|---:|---:|---:|---:|
| C · exata | **48,5%** | 0,263 | 0,186 s | 0,20 s | — |
| A · HNSW, `m=16`, `ef_construction=64`, `ef_search=300` | 42,8% | 0,233 | **0,024 s** | **0,06 s** | **z = −10,0** |

**5,7 pontos de recall@20 por 8× de latência.** A perda é real (z = −10,0; 164 teses que a busca exata
acha no top-20 e o índice não, contra 26 no sentido oposto), e é o número que a varredura de `m`,
`ef_construction` e `ef_search` da etapa 7 tem para atacar. Rodar a perna vetorial **sem** índice é
viável nesta escala — 186 ms de mediana, mais rápido que a perna lexical — e fica registrado como o teto
contra o qual qualquer ajuste do índice se mede.

**A complementaridade, que é o material da etapa 7.** Entre a perna vetorial e a lexical, no top-20:
**377 teses que só a vetorial acha e 303 que só a lexical acha** (z = 2,8). Não é uma perna dominando a
outra: é um terço de cada lado que a outra não vê. Uma fusão que só somasse os acertos comuns não teria o
que ganhar; esta tem 303 teses de material.

**Três coisas que a média esconde, e os cortes mostram:**

- **O viés de colegiado piora.** Plenário 57,7% de recall@20 contra 29,9% e 25,6% das câmaras — a razão
  passa de 2,0× (lexical) para 2,2×. A perna vetorial não corrige o viés de §2.1; se alguma coisa, ela o
  acentua.
- **O acórdão grande ganha mais bilhetes ainda.** 48,7% nos de 41+ chunks contra 23,4% nos de 5–12 —
  **2,08×**, contra 1,45× da perna lexical. O ranqueamento é por chunk nas duas pernas, mas a vetorial
  premia mais a repetição temática dentro do mesmo documento. É aviso direto para o desenho da fusão (P-6)
  e reforça o candidato a normalização por tamanho.
- **O p95 desta perna é 0,06 s.** A pendência aberta desde a etapa 4 dizia que o p95 da perna lexical
  (0,66 s) está acima dos 300 ms que P-5 pôs como gatilho. A perna vetorial cabe onze vezes dentro desse
  orçamento, e isso muda a leitura: numa busca híbrida, quem gasta o orçamento de latência é o `tsvector`,
  não o `pgvector`.

**O que a etapa custou de ambiente, e não estava no plano.** A construção **paralela** do HNSW aloca o
`maintenance_work_mem` inteiro em memória compartilhada dinâmica — que no Docker é o `/dev/shm` do
contêiner. Com 2 GB pedidos e 1 GB de `shm_size`, o `CREATE INDEX` morre com `could not resize shared
memory segment ... No space left on device`: **um erro de disco falando de RAM**, numa máquina com 933 GB
livres. O `docker-compose.yml` subiu para `shm_size: 3gb`, e quem não puder mexer nele tem
`./teiu indexar --workers 0` — a construção serial usa memória do próprio processo. O erro também expôs um
defeito de diagnóstico: a trava de [D-024](DECISOES.md#d-024) tentava soltar o lock dentro da transação já
abortada, e o `InFailedSqlTransaction` **substituía a causa no traceback**. Consertado.

*Fora do escopo, de propósito:* a fusão (etapa 7), a varredura de `m`/`ef_construction`/`ef_search`
(etapa 7), as 768 dimensões e o alvo de chunk menor (etapa 8). A etapa 6 entrega os vetores, o índice, e o
número da perna vetorial sozinha.

---

### Etapa 7 — Fusão RRF, e a varredura de pesos, `k` e `ef_search` ✅ *17/08/2026*

Decisão em [D-034](DECISOES.md#d-034). Módulo [`fusao.py`](../src/teiu/fusao.py) e os comandos
`./teiu avaliar --fundir` e `./teiu avaliar --varrer`. Relatório em
`relatorios/fase2-avaliacao-20260817-2256.txt`, material da varredura em
`relatorios/fase2-fusao-20260817-2244.jsonl`.

**O buraco que a etapa achou antes de medir qualquer coisa.** §15 promete varrer "sobre as listas já
recuperadas", e as execuções gravadas das etapas 4 e 6 **não têm listas**: guardam a posição do ouro em cada
consulta. Isso basta para a métrica de uma perna sozinha e não basta para fundir duas — fundir é uma
pergunta sobre **identidade** ("este item está nas duas?"), não sobre acerto. A varredura ganhou artefato
próprio, o *material*, gravado numa passada de banco por perna e depois reusável de graça. Ver a nota em
[§8](#8-fusão).

**O resultado — as duas pernas e a fusão, lado a lado, sobre as mesmas 2.423 teses e a mesma passada de
banco** (é a primeira vez na fase que a coluna de latência é comparável entre as linhas: na etapa 6 a
comparação era com uma execução de outra tarde):

| | r@1 | r@10 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | mediana | p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **A · fusão — RRF k 60, pesos 1/1, ef 1000** | **21,2%** | 44,7% | **52,5%** | **0,296** | **0,324** | **33,5%** | 0,86 s | 2,12 s |
| B · fusão no argmax da grade (w 3, k 500) | 22,0% | 45,9% | 52,0% | 0,301 | 0,333 | 34,9% | 0,86 s | 2,12 s |
| C · lexical — a régua de [D-031](DECISOES.md#d-031) | 6,1% | 29,3% | 39,7% | 0,137 | 0,163 | 19,6% | 0,82 s | 2,09 s |
| D · vetorial, HNSW ef 300 (a etapa 6) | 16,8% | 37,2% | 42,8% | 0,233 | 0,260 | 26,9% | 0,02 s | 0,07 s |
| G · vetorial, HNSW ef 1000 | 18,6% | 40,9% | 46,9% | 0,257 | 0,286 | 29,4% | 0,03 s | 0,05 s |
| H · vetorial, busca exata — o teto do modelo | 19,0% | 41,7% | 48,5% | 0,263 | 0,293 | 30,2% | 0,18 s | 0,21 s |

**A fusão ganha das duas pernas e ganha do teto do modelo.** Contra a melhor perna servível (G), +5,6 pontos
de recall@20 e +15% de MRR, com McNemar de 197 ganhas contra 61 perdidas (z = 8,5). Contra a **busca
exata** — a versão da perna vetorial que o índice não degradou —, +4,0 pontos e 192/94 (z = 5,8). Contra a
régua, +12,8 pontos e mais que o dobro do MRR (400/90, z = 14,0).

**A varredura de `ef_search`, que era a pendência da etapa 6.** O índice custava 5,7 pontos de recall@20 a
`ef_search` 300; a pergunta era quanto disso volta se a busca ficar mais cara.

| perna vetorial sozinha | r@20 | MRR | mediana do banco |
|---|---:|---:|---:|
| ef 300 | 42,8% | 0,233 | 24 ms |
| ef 500 | 45,2% | 0,248 | 22 ms |
| ef 750 | 46,1% | 0,253 | 27 ms |
| **ef 1000** (o teto do pgvector) | **46,9%** | **0,257** | **35 ms** |
| busca exata | 48,5% | 0,263 | 184 ms |

**Volta 4,1 dos 5,7 pontos por 11 ms.** O 1,6 ponto que sobra custa cinco vezes a latência, e é o que separa
uma configuração servível de um teto de referência. `ef_search` 1000 é a escolha.

**A varredura de pesos e `k` não achou o que ajustar — e é esse o resultado.** A grade tem 350 pontos (10
razões de peso × 7 valores de `k` × 5 pernas vetoriais). O argmax da perna escolhida (w = 3, k = 500) bate o
ponto de partida de P-6 (w = 1, k = 60) por **0,006 de MRR**, com intervalo de confiança pareado por
reamostragem de [+0,001, +0,011] — e **perde meio ponto de recall@20** no mesmo par, com McNemar em z = 0,9.
São duas amostras do mesmo gabarito, não duas configurações. **24 dos 70 pontos da grade empatam com o
melhor dentro de 0,01 de MRR**, e esticar o `k` do RRF até 20.000 depois da rodada não move nada além de 200:
a superfície satura. P-6 acertou o chute, e a etapa 7 tem como dizer isso com número.

Daí a regra que ficou no código: **quando o padrão empata com o argmax dentro da tolerância, o padrão é o
adotado**, e o argmax entra no relatório como linha própria — é o McNemar entre os dois que permite ao
leitor conferir a regra em vez de confiar nela.

**Parte do ganho de recall é pool maior, e o relatório separa as duas coisas.** Cada perna lê 300 trechos e
a fusão ordena a união — até 600. A linha "em qualquer posição lida" mostra o pool de cada configuração:
**83,4% na fusão, 73,0% na lexical, 71,5% na vetorial exata**. O que o pool explica está ali; o que sobra é
ordenação, que é o que MRR e nDCG@10 medem, e é por isso que a escolha é por MRR.

**A medição que não estava no plano e muda o orçamento de latência.** A perna lexical, na mesma configuração
da etapa 4 e sobre as mesmas consultas, deu mediana de **0,82 s contra 0,24 s** — e **não esquenta ao longo
da rodada** (0,82 s no 1º quarto, 0,91 s no 4º), o que descarta cache frio. O que mudou no banco entre as
duas medições foram os **2,3 GB de vetores e índice** que agora disputam o page cache com os 6,78 GB de
corpus. A hipótese não foi isolada por experimento e fica como pendência aberta. A consequência já é fato:
**a fusão herda a latência da perna lexical** — 0,86 s de mediana, dos quais 0,03 s são a perna vetorial.

*Fora do escopo, de propósito:* as 768 dimensões e o alvo de chunk menor (etapa 8), os filtros (etapa 9) e a
API (etapa 10). A etapa 7 entrega a fusão, os pesos justificados por medição e o material que a etapa 8 vai
reusar.

---

### Etapa 8 — 768 dimensões, alvo de chunk menor e o prefixo contextual ✅ *19/08/2026*

Migrações [`006_embedding_variante.sql`](../migrations/006_embedding_variante.sql) e
[`007_indice_por_variante.sql`](../migrations/007_indice_por_variante.sql), `embedding.Variante`, e o
comando `./teiu chunkar --simular`.

**O desenho: um fator por vez, contra a mesma linha de base.** A etapa tem três perguntas independentes — a
dimensão do vetor (P-1), o alvo do chunk ([D-019](DECISOES.md#d-019)) e o prefixo contextual
([D-002](DECISOES.md#d-002)) —, e o fatorial completo delas seriam oito rodadas de três horas. Cada braço
muda **uma** coisa em relação à etapa 7, e o termo de comparação é sempre o material
`relatorios/fase2-fusao-20260817-2244.jsonl`, reemitido sem tocar no banco. O que a etapa não responde, e
diz que não responde: se dois ganhos se somam.

| braço | o que muda | fecha |
|---|---|---|
| **A** | `multilingual-e5-base`, 768 dimensões | P-1 |
| **C** | vetor sem o prefixo contextual | D-002, **do lado vetorial** |
| **B** | alvo 1.200, teto 1.800 caracteres | D-019 |

O braço C tem um limite que precisa ser dito: o prefixo entra no `tsvector` com peso B desde a Fase 1, e
esta etapa **não** o tira de lá. Medir o outro lado exigiria rechunkar o corpus sem prefixo — outra versão
de chunking, outro braço de três horas. O que C mede é o que o prefixo contribui para a perna vetorial, que
é onde D-002 tinha o argumento mais forte a favor (a âncora de origem em cada chunk) e nenhuma medida.

#### O bug que a etapa achou antes de medir qualquer coisa

§13 previa que duas versões de chunking sob o mesmo rótulo de modelo dividiriam o mesmo espaço vetorial e o
mesmo índice HNSW. Ao implementar, apareceu que isso **já valia** para uma opção existente:
`./teiu embeddar --sem-prefixo` escrevia sob o mesmo `modelo`, contra os mesmos `chunk_id`, e nada no banco
dizia que aqueles vetores eram de outro experimento. Não era risco da etapa 8; era defeito vivo desde a
etapa 6, escondido por ninguém ter usado a opção.

A correção não é uma checagem, é uma coluna. `chunk_embeddings_*` ganhou `versao_pipeline` e `com_prefixo`,
e a chave estrangeira passou a ser **composta**, contra `(id, versao_pipeline)` de `acordao_chunks`: a
mistura deixou de ser possível de escrever. As colunas ficam denormalizadas ali por uma razão decisiva —
**o predicado de um índice parcial só enxerga colunas da própria tabela**, e sem elas não há como construir
um HNSW que contenha um experimento e só ele.

O outro lado da armadilha, que a chave estrangeira não cobre: um índice cujo predicado pare em `modelo`
continua **válido** depois que a segunda variante entra na tabela, e passa a servir vizinhos das duas na
mesma consulta. A migração 007 derruba os que não isolam a variante, e `./teiu verificar` ganhou a
invariante que reprova recriá-los. Em troca, a checagem "vetores de uma versão só" — que varria 1,2 milhão
de linhas para descobrir a mistura **depois do fato** — virou uma consulta de catálogo que confere se a
amarra continua no lugar.

Custo do conserto, medido: **23 s de migração** (o `DEFAULT` não reescreve a tabela, e a FK composta valida
o backfill numa passada) e **2 min 58 s** para reconstruir o índice de 384 dimensões, que saiu com os
mesmos **1.331 MB**. O predicado completo não custa espaço nem tempo de consulta.

#### O alvo do chunk saiu de uma medição, não de um palpite

`./teiu chunkar --simular` chunka uma amostra de seções reais nos alvos candidatos e passa o resultado pelo
tokenizador do próprio modelo, com o prefixo contextual incluído — é ele que vai ao E5, e ele custa entre
40 e 60 tokens em todo chunk. Nada é escrito no banco. Sobre 1.200 seções, 9,2 milhões de caracteres:

| alvo | teto | chunks | × base | mediana | p95 | máx | > 512 tk | tokens perdidos | no corpus | placa |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **1.800** | 2.600 | 7.484 | 1,00× | 501 | 621 | 930 | **43,4%** | 4,9% | 1,20 mi | 1,4 h |
| 1.500 | 2.200 | 9.398 | 1,26× | 431 | 544 | 823 | 10,2% | 1,0% | 1,50 mi | 1,7 h |
| **1.200** | **1.800** | 12.517 | **1,67×** | 360 | 466 | 823 | **1,4%** | 0,2% | 2,00 mi | 2,3 h |
| 1.000 | 1.500 | 15.586 | 2,08× | 315 | 419 | 768 | 0,4% | 0,0% | 2,49 mi | 2,8 h |
| 800 | 1.200 | 19.744 | 2,64× | 271 | 372 | 696 | 0,1% | 0,0% | 3,15 mi | 3,6 h |

*A coluna "placa" projeta a 243,7 chunks/s, a taxa que a etapa 6 mediu em 384 dimensões.*

**Quem decide a truncagem é o teto, não o alvo.** Um chunk chega ao máximo sempre que um bloco sozinho
estoura o alvo, e é lá que moram os que passam de 512 tokens. Daí `maximo` ter entrado no rótulo da versão
(`c2-a1200-m1800-s1`), o que `chunking.versao()` não fazia — duas versões que só diferem no teto são dois
experimentos. O padrão continua mudo, e de propósito: `c2-a1800-s1` está carimbado em 1,2 milhão de linhas,
em `lexema_df` e em todos os relatórios da fase, e ganhar um `-m2600` que nunca variou tornaria
incomparável tudo que já foi medido.

**A escolha é 1.200/1.800**, e o critério é fazer o experimento decisivo em vez do barato: ele derruba a
truncagem de 43,4% para **1,4%**, que é a hipótese inteira sob teste. Custa 1,67× em chunks — 2,0 milhões —,
e esse custo aparece em três lugares: 2 h 17 de placa, ~4 GB entre tabela e índice, e **diluição do pool**,
porque 300 trechos lidos cobrem menos acórdãos quando cada acórdão tem mais chunks. A linha "em qualquer
posição lida" do relatório é o que separa esse efeito do efeito de qualidade.

*Nota sobre o número de partida:* a simulação dá **43,4%** de chunks truncados no alvo atual, contra os
40,3% que a etapa 5 mediu e os 38,3% de §2.5. As três medidas são amostras diferentes do mesmo corpus (256
chunks em §2.5, 2.000 na etapa 5, os chunks de 1.200 seções aqui) e a ordem de grandeza é a mesma; o que
importa para a decisão é a diferença entre linhas da tabela, que sai da mesma amostra.

#### Braço A — 768 dimensões: perde, e não é o índice

Relatório em `relatorios/fase2-avaliacao-20260818-1853.txt`, material em
`relatorios/fase2-fusao-20260818-1851.jsonl`.

**O custo, que era o que P-1 achava que ia decidir.** As duas colunas saem da mesma máquina e do mesmo
comando:

| | 384 · `e5-small` | 768 · `e5-base` |
|---|---:|---:|
| Embedding do corpus | 1 h 21 min | **3 h 23 min** (97,6 chunks/s) |
| — a placa | 95,3% | 96,6% |
| — `COPY` | 3 min 08 (3,9%) | 6 min 13 (3,1%) |
| Tabela (heap) | 1.038 MB | **2.335 MB** |
| Índice HNSW · construção | 1.331 MB · 2 min 58 | **2.329 MB · 9 min 20** |
| Pico de VRAM | 390 MB | 853 MB |
| Cosseno mínimo na ida e volta | 0,99999971 | 0,99996666 |

§14 projetou 3 h 08 e ~2,30 GB de índice: acertou os dois. Duas coisas que só aparecem nesta dimensão — o
`COPY` dobra e **continua irrelevante** (3,1% do relógio), e a construção do índice cresce **mais que o
dado**, 3,2× de tempo para 2× de vetor.

**O resultado, sobre as mesmas 2.423 teses:**

| | r@1 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | banco |
|---|---:|---:|---:|---:|---:|---:|
| **F · fusão 384 — a etapa 7, relida** | **21,2%** | **52,5%** | **0,296** | **0,324** | **33,5%** | 0,86 s |
| A · fusão 768, w 1 · k 60 | 19,3% | 49,0% | 0,273 | 0,299 | 30,5% | 0,35 s |
| B · fusão 768, argmax (w 1 · k 200) | 19,9% | 50,7% | 0,278 | 0,307 | 31,8% | 0,35 s |
| **H · vetorial 384, ef 1000** | **18,6%** | **46,9%** | **0,257** | 0,286 | 29,4% | 35 ms |
| D · vetorial 768, ef 1000 | 16,8% | 42,8% | 0,236 | 0,260 | 24,7% | 62 ms |
| E · vetorial 768, busca exata | 17,3% | 43,7% | 0,241 | 0,266 | 25,0% | 378 ms |

**E não é o índice — é o modelo.** A comparação que fecha isso é entre as duas buscas **exatas**, com o
HNSW fora da jogada dos dois lados: 43,7% de recall@20 em 768 contra os **48,5%** que a etapa 6 mediu em
384. O pool confirma que a perda é de recuperação e não de ordenação: "em qualquer posição lida" dá 66,6%
(768 exata) contra 71,5% (384 exata). O modelo maior **traz menos**.

Na fusão, o pareamento não deixa dúvida: **213 teses que a fusão de 384 acha no top-20 e a de 768 não,
contra 129 no sentido oposto** (z = −4,5).

**P-1 fecha por qualidade, e a conta de custo não chega a ser feita.** O plano dizia que a dimensão sairia
da avaliação, "rodam-se os dois e ganha quem recuperar melhor" — e ganhou o de 384. As 2,5× de placa e
2,2× de espaço viraram irrelevantes: `multilingual-e5-base` custa mais e entrega menos neste corpus.
`multilingual-e5-large`, que P-1 admitia "só se os dois primeiros decepcionarem", perde o argumento junto:
não há gradiente a subir nesta família aqui.

**Um achado sobre a regra da etapa 7, que não muda esta conclusão e muda a regra.** No braço de 768 a
varredura achou o que ajustar: `k` 200 bate `k` 60 por **1,7 ponto de recall@20**, com McNemar em z = −4,1
— diferença real. A regra "quando o padrão empata com o argmax dentro da tolerância, o padrão é o adotado"
manteve o padrão assim mesmo, porque a tolerância é medida **só em MRR** (0,005, dentro de 0,01). A regra
fez o que está escrito e engoliu um ganho de recall. Fica registrado como limite dela; aqui não decide nada,
porque as duas linhas perdem para a fusão de 384.

#### Braço C — o prefixo contextual de D-002 se paga

Relatório em `relatorios/fase2-avaliacao-20260818-2057.txt`, material em
`relatorios/fase2-fusao-20260818-2056.jsonl`.

**O que ele custa, medido de passagem:** sem o prefixo o chunk que vai ao modelo tem **1.490 caracteres em
vez de 1.866** — o prefixo é ~20% do texto embeddado — e a placa anda 4,5% mais rápido (254,6 contra 243,7
chunks/s). O índice sai 6% menor (1.253 MB contra 1.331 MB) sobre exatamente os mesmos 1.195.698 vetores.

**O que ele compra:**

| | r@1 | r@20 | **MRR** | **nDCG@10** | **r@20 trecho** |
|---|---:|---:|---:|---:|---:|
| **F · fusão, com prefixo** — a etapa 7 | **21,2%** | **52,5%** | **0,296** | **0,324** | **33,5%** |
| A · fusão, sem prefixo | 18,9% | 48,5% | 0,271 | 0,298 | 29,5% |
| **H · vetorial, com prefixo, ef 1000** | **18,6%** | **46,9%** | **0,257** | 0,286 | **29,4%** |
| D · vetorial, sem prefixo, ef 1000 | 17,4% | 42,5% | 0,237 | 0,262 | 22,5% |
| E · vetorial, sem prefixo, busca exata | 17,8% | 44,4% | 0,246 | 0,272 | 23,8% |

**Tirar o prefixo custa 4,4 pontos de recall@20 na perna vetorial e 4,0 na fusão** (McNemar 224/127,
z = −5,2). E custa muito mais no trecho: **6,9 pontos** na perna sozinha, de 29,4% para 22,5% — quase um
quarto do recall de trecho. D-002 previa que o prefixo determinístico entregaria "a referência de origem,
que é o principal ganho da técnica"; o número diz que ele entrega mais que isso.

**E o mecanismo aparece numa coluna que ninguém tinha olhado.** Sem prefixo, a perna vetorial devolve **250
acórdãos distintos** nos 300 trechos lidos, contra **185** com prefixo — e nenhuma consulta rasa, contra
três. O prefixo é texto **compartilhado entre os chunks do mesmo acórdão**, então ele induz semelhança
intradocumento: concentra a lista lida em menos documentos. Essa concentração é o que ajuda o recall aqui, e
é a mesma força que produz o viés de acórdão grande que a etapa 6 mediu. As duas coisas são o mesmo
fenômeno, e agora há número dos dois lados.

**O que este braço não responde, e não pode.** D-002 era sobre substituir o prefixo gerado por LLM (~US$ 450
no recorte) por um de template. O que se mediu aqui é o template contra **nada** — e ele ganha, com folga.
Isso torna o prefixo peça que carrega carga, não enfeite: a pergunta do upgrade para LLM continua aberta, e
agora com uma linha de base que vale a pena bater. O outro lado também fica de fora: o prefixo entra no
`tsvector` com peso B desde a Fase 1, e tirá-lo de lá exigiria rechunkar — outro braço de três horas.

#### Braço B — o alvo menor não compra recall, e cobra caro

Relatório em `relatorios/fase2-avaliacao-20260819-1635.txt`, material em
`relatorios/fase2-fusao-20260819-1634.jsonl`.

**O custo de produzir a versão**, sobre `c2-a1200-m1800-s1`:

| | |
|---|---:|
| Chunking do corpus | **16 min 31 s** — 2.038.602 chunks (2.056 chunks/s), mediana de 1.024 caracteres, máximo **exatamente 1.800** |
| `lexema_df` | 1 min — **1.235.169 lexemas**, o mesmo vocabulário da versão de 1.800 sobre 2.009.851 chunks |
| Embedding | **2 h 01 min** (276,8 chunks/s) — mais rápido *por chunk* que o alvo de 1.800, porque o chunk é menor (1.354 caracteres contra 1.866) |
| Índice HNSW | **12 min 50 s**, 2.233 MB |
| Banco ao fim | 28 GB |

A simulação projetou 2,00 milhões de chunks no recorte de P-3 e 2,3 h de placa; saíram **2.009.851** e
**2,01 h**. Ela errou para mais no tempo porque supôs a mesma taxa por chunk, e chunk menor embedda mais
rápido — o lado certo de errar.

**O resultado, tudo em `k` 200 e pareado com a linha de base:**

| | r@1 | r@20 | **MRR** | **nDCG@10** | **r@20 trecho** | mediana |
|---|---:|---:|---:|---:|---:|---:|
| **Linha de base · alvo 1.800** | 21,1% | 53,8% | **0,299** | 0,329 | **35,5%** | 0,86 s |
| **Braço B · alvo 1.200** | 20,8% | **54,4%** | **0,299** | **0,331** | 29,8% | **2,44 s** |
| — perna lexical, alvo 1.200 | 6,6% | **42,3%** | **0,146** | 0,176 | 16,7% | 2,38 s |
| — perna lexical, alvo 1.800 (a régua) | 6,1% | 39,7% | 0,137 | 0,163 | 19,6% | 0,82 s |
| — perna vetorial, alvo 1.200, ef 1000 | 17,6% | 46,1% | 0,248 | 0,278 | 26,0% | 57 ms |
| — perna vetorial, alvo 1.800, ef 1000 | 18,6% | **46,9%** | **0,257** | 0,286 | **29,4%** | 35 ms |

**No acórdão é empate, e o pareamento diz isso sem margem: 178 teses perdidas contra 165 ganhas, z = 0,7.**
O MRR é o mesmo na terceira casa (0,299) e o nDCG@10 empata. Os 0,6 ponto de recall@20 a mais não
sobrevivem ao teste.

**E o empate é a soma de dois efeitos opostos, que a tabela por perna separa.** A perna **lexical melhora**
com o chunk menor — 39,7% → 42,3% de recall@20 e MRR de 0,137 → 0,146 — e a perna **vetorial piora**,
46,9% → 46,1%, com MRR de 0,257 → 0,248. As duas coisas têm mecanismo medido:

- **lexical:** a seleção por raridade de P-5 traz **40.813 candidatos** de mediana contra 22.529 — 1,81× —,
  e ranquear mais candidatos com `ts_rank_cd` sobre chunks mais curtos ordena melhor;
- **vetorial:** os mesmos 300 trechos lidos cobrem **166 acórdãos distintos** contra 185, e as consultas
  rasas passam de 3 para **11**. É a diluição do pool que a escolha do alvo previa: mais chunks por
  acórdão significa menos acórdãos dentro da mesma profundidade de leitura.

**No trecho o alvo menor perde, e perde muito: 35,5% → 29,8%** na fusão, 29,4% → 26,0% na perna vetorial.
O recall de trecho pergunta "apareceu no top-20 um trecho que encosta no ouro", e com chunk menor cada
trecho é um alvo menor disputando lugar com 1,67× mais concorrentes. É comparação legítima — a pergunta é a
mesma nas duas versões —, ao contrário do **nDCG de trecho**, cujo teto (`chunks_de_ouro`) muda com o
chunking e por isso não é comparável entre as duas linhas.

**O que ele cobra.** 1,67× de chunks vira 1,67× de placa, 1,68× de índice e **8× de latência na perna
lexical**: 2,38 s de mediana contra 0,27–0,29 s que os braços A e C mediram para a *mesma* configuração
lexical nesta mesma semana. A fusão herda: **2,44 s de mediana e 5,76 s de p95**, contra 0,86 s e 2,12 s.
A perna vetorial não muda de preço (57 ms contra 35 ms) — o custo do chunk menor é todo do `tsvector`.

**D-019 fecha: o alvo continua 1.800.** E a pendência que motivava este braço — "40,3% dos chunks passam de
512 tokens e são truncados" — fica resolvida pelo caminho que importa: **derrubar a truncagem de 43,4% para
1,4% não compra recall de acórdão nenhum**, piora o de trecho e custa o dobro e meio de latência. O texto
que o modelo não vê continua visível para a perna lexical, e a assimetria que a etapa 5 mediu em 4,4% dos
tokens é pequena demais para aparecer no resultado.

---

### O que a etapa 8 decidiu, em uma tabela

Tudo em `k` 200, sobre as mesmas 2.423 teses, cada braço pareado com a linha de base:

| configuração | r@1 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | McNemar contra a base |
|---|---:|---:|---:|---:|---:|---|
| **Linha de base — 384 dim, alvo 1.800, com prefixo** | **21,1%** | 53,8% | **0,299** | 0,329 | **35,5%** | — |
| A · 768 dimensões | 19,9% | 50,7% | 0,278 | 0,307 | 31,8% | **212/136, z = −4,1** · perde |
| C · sem prefixo contextual | 19,2% | 49,8% | 0,277 | 0,307 | 31,4% | **230/132, z = −5,2** · perde |
| B · alvo de chunk 1.200 | 20,8% | **54,4%** | **0,299** | **0,331** | 29,8% | 178/165, z = 0,7 · **empate** |

**Nenhum dos três braços bate a configuração que a fase já tinha.** Dois perdem com significância e um
empata cobrando 1,67× de tudo. O que mudou de verdade na configuração da fase foi um número que não estava
sendo procurado: o `k` do RRF, de 60 para 200.

**O que sobrou no banco saiu em 19/08, e é o estado que a etapa 9 mede.** Os três braços deixaram 18,7 GB
de tabela e índice — quatro índices HNSW onde a configuração adotada usa um. Descartá-los devolveu o banco
a **9.568 MB**: `chunk_embeddings_384` de 8.957 para 2.446 MB, `acordao_chunks` de 13 GB para 5.896 MB, e
os índices de 7.146 MB para os 1.331 MB do único que serve. O `DELETE` dos 2.038.602 chunks do alvo 1.200
arrastou os 2.009.851 vetores em cascata pela chave estrangeira composta da migração 006 — que é a
migração fazendo, na limpeza, o mesmo trabalho que fazia na escrita. O `VACUUM FULL` custou 10 min 49 s.

**A reprodutibilidade não dependia do banco, e isso foi verificado com os dados ainda lá e de novo depois.**
Revarrer `fase2-fusao-20260818-1851.jsonl` sem um único vetor de 768 dimensões no banco devolve MRR 0,278,
nDCG@10 0,307 e recall@20 de 50,7% — a linha A da tabela acima — em 4,3 s. É para isso que o material da
etapa 7 existe: **o experimento perdedor pode ser apagado sem apagar o que ele mediu.**

---


### Etapa 9 — Filtros e o plano do Postgres (P-7) ✅ *19/08/2026*

Decisão em [D-036](DECISOES.md#d-036). Relatório em `relatorios/fase2-filtros-20260819-1818.txt`, medidas
cruas no `.jsonl` ao lado, e `./teiu explicar` refaz tudo em **1,3 min** — o que permitiu rodar a matriz
quatro vezes, e é por isso que esta seção sabe quanto dela é ruído.

P-7 fechava com três frases em suspenso. A etapa é a medição das três, em quatro blocos que fixam tudo menos
um eixo cada — 189 combinações misturadas não responderiam nenhuma delas.

**A escada de seletividade, medida.** O denominador que importa é *chunks*, não acórdãos: as duas pernas
varrem chunks, e um filtro que deixa 13,1% dos acórdãos deixa **37,3%** dos chunks, porque os acórdãos que
ele deixa são os grandes.

| cenário | acórdãos | | chunks | |
|---|---:|---:|---:|---:|
| um processo | 13 | 0,0% | 442 | 0,0% |
| colegiado num mês | 98 | 0,1% | 3.179 | 0,3% |
| relator num ano | 1.110 | 1,1% | 20.426 | 1,7% |
| **colegiado num ano** | 2.121 | 2,1% | 74.058 | **6,0%** |
| um colegiado inteiro | 13.434 | 13,1% | 456.166 | **37,3%** |
| dois anos | 29.642 | 29,0% | 407.064 | 33,2% |
| só a seção VOTO | — | — | 219.786 | 17,9% |
| datas equivalentes (≥ 2025-10-01) | 14.414 | 14,1% | 219.001 | **17,9%** |

#### Bloco A — as três amarrações empatam, e o planner larga os índices sozinho

Mediana em ms sobre três consultas fixas.

| cenário | lex `semi` | `exists` | `junta` | vet `semi` | `exists` | `junta` |
|---|---:|---:|---:|---:|---:|---:|
| um processo | 6,0 | 6,2 | 5,9 | 2,5 | 2,2 | 2,0 |
| colegiado num mês | 39,7 | 41,3 | 41,4 | 64,8 | 48,1 | 46,3 |
| relator num ano | 26,3 | 24,2 | 24,2 | 58,2 | 62,0 | 54,9 |
| colegiado num ano | 10,5 | 9,7 | 10,3 | 7,3 | 7,5 | 7,0 |
| um colegiado inteiro | 26,7 | 26,0 | 25,9 | 2,7 | 2,6 | 2,6 |
| dois anos | 28,5 | 29,8 | 27,5 | 2,8 | 2,7 | 2,9 |
| datas equivalentes | 24,6 | 24,6 | 25,8 | 2,9 | 3,0 | 3,3 |
| **sem filtro (a régua)** | **26,6** | | | **2,3** | | |

**Nenhuma das três ganha, e isso não é leitura a olho: a maior diferença entre colunas é menor que o piso de
ruído que a própria rodada mede** (ver abaixo). O Postgres normaliza `IN` e `EXISTS` para a mesma
semi-junção. Fica `semi`, que é a que P-7 escreveu; as outras duas continuam no código porque foi medindo as
três que se soube que a escolha não importa — apagá-las devolveria a pergunta ao estado de suposição.

**A segunda frase de P-7 se cumpre sem que ninguém a programe.** Em "um processo" o planner larga o GIN e
entra por `acordaos_processo_idx` cruzado com `chunks_acordao_idx`; na perna vetorial larga o **HNSW** e
varre os 442 vetores por chave primária. Em "colegiado num mês" faz o mesmo. *"O caminho mais rápido é
ignorar os dois índices e varrer os chunks daquele conjunto"* é uma decisão que o planner toma com as
estatísticas que já tem — não há `enable_*` a forçar nem dica a dar.

#### Bloco B — o erro de P-7 tem tamanho, e o tamanho é a página vazia

Filtrar depois do `LIMIT 20`. A coluna que importa não é o tempo, é quantos dos 20 sobram (pior caso entre
as três consultas):

| cenário | % acórdãos | lex dentro | lex depois | vet dentro | vet depois |
|---|---:|---:|---:|---:|---:|
| relator num ano | 1,1% | 20 | **0** | 20 | **0** |
| colegiado num ano | 2,1% | 20 | **1** | 20 | **0** |
| um colegiado inteiro | 13,1% | 20 | 10 | 20 | 5 |
| dois anos | 29,0% | 20 | 3 | 20 | 3 |
| datas equivalentes | 14,1% | 20 | 2 | 20 | 2 |

**Perde resultado em todas as consultas de todos os cenários com junção** — e perde mais quanto mais
estreito o filtro, que é exatamente a inversão que o usuário nota: quanto mais específico o pedido, mais
vazia a resposta. Não é degradação de ranking, é ausência.

#### Bloco C — o achado que não estava sendo procurado

`hnsw.iterative_scan`, mediana em ms e quantos dos 20 vizinhos o índice entregou **já filtrados**:

| cenário | `off` ms | `off` n | `relaxed` ms | n | `strict` ms | n |
|---|---:|---:|---:|---:|---:|---:|
| um processo | 1,5 | 20 | 1,6 | 20 | 1,4 | 20 |
| colegiado num mês | 45,1 | 20 | 45,6 | 20 | 44,4 | 20 |
| relator num ano | 164,1 | 20 | 167,5 | 20 | 162,6 | 20 |
| **colegiado num ano** | 3,0 | **2** | 6,6 | **20** | 9,1 | 20 |
| um colegiado inteiro | 2,0 | 20 | 2,3 | 20 | 2,4 | 20 |
| dois anos | 2,1 | 20 | 2,0 | 20 | 2,0 | 20 |
| datas equivalentes | 2,8 | **17** | 3,9 | **20** | 2,3 | 20 |

**"Colegiado num ano" justifica `relaxed_order` sozinho: 2 dos 20.** É o ponto em que o HNSW **ainda é
usado** e o filtro **já morde** — 2,1% dos acórdãos, 6,0% dos chunks. Os degraus vizinhos não o mostram: em
"colegiado num mês" o planner já largou o índice, e em "um colegiado inteiro" o filtro é largo demais para
atrapalhar. `relaxed_order` cobra 2,2× o tempo (6,6 ms contra 3,0 ms) para entregar dez vezes mais vizinhos.
`strict_order` entrega o mesmo e cobra mais.

> **Esse cenário não estava na primeira escada.** A primeira rodada tinha seis degraus, nenhum nessa faixa,
> e `off` aparecia perdendo em um caso só e por três vizinhos — um detalhe. A escada ganhou o degrau e o
> detalhe virou o único número do bloco C que decide alguma coisa. É o mesmo modo de falha que a etapa 8
> encontrou com o `k` do RRF: ótimo local no eixo que ficou fixo.

#### Aferição do ruído — e por que ela mudou o veredito do bloco D

O bloco A com `semi` e o bloco C com `relaxed_order` são **a mesma consulta com a mesma configuração**,
medidas em momentos diferentes da rodada. Comparar as duas não custa medição nenhuma:

| cenário | bloco A | bloco C | razão | blocos A | blocos C |
|---|---:|---:|---:|---:|---:|
| um processo | 2,5 | 1,6 | 1,6× | 6.024 | 6.024 |
| **relator num ano** | 58,2 | 167,5 | **2,9×** | 52.374 | 52.374 |
| colegiado num mês | 64,8 | 45,6 | 1,4× | 85.191 | 85.191 |
| colegiado num ano | 7,3 | 6,6 | 1,1× | 21.527 | 21.527 |
| um colegiado inteiro | 2,7 | 2,3 | 1,2× | 7.259 | 7.259 |
| dois anos | 2,8 | 2,0 | 1,4× | 7.288 | 7.288 |
| datas equivalentes | 2,9 | 3,9 | 1,4× | 9.174 | 9.174 |

**As contagens de bloco batem na unidade, e o tempo varia até 2,9×.** O trabalho é idêntico; o que muda é
quanto dele estava em `shared_buffers`. Não é uma ressalva de rodapé: é o número que diz o que esta matriz
consegue distinguir, e é o que sustenta "as três amarrações empatam" como conclusão em vez de impressão.

#### Bloco D — a desnormalização não se paga

`secao` já está desnormalizado em `acordao_chunks` desde a Fase 1 — filtrar por ele é **exatamente** a
consulta que os outros seis filtros teriam se a desnormalização fosse feita. Pareado com um filtro de data
da **mesma fatia de chunks** (17,9% dos dois lados), a diferença é o preço do join.

| cenário | perna | % chunks | quente | frio | junta? |
|---|---|---:|---:|---:|---|
| só a seção VOTO | lexical | 17,9% | **21,3 ms** | 32,3 ms | não |
| datas equivalentes | lexical | 17,9% | **25,1 ms** | 33,5 ms | sim |
| só a seção VOTO | vetorial | 17,9% | 3,0 ms | 8,8 ms | não |
| datas equivalentes | vetorial | 17,9% | 2,9 ms | 10,8 ms | sim |

Duas contas, e **elas não têm o mesmo valor probatório** — o que foi a descoberta metodológica da etapa:

| conta | valor | estável entre rodadas? |
|---|---|---|
| **por dentro do plano** — a subárvore de `acordaos` sobre o tempo mediano | **4,2%** | **sim: 3,6% · 4,3% · 4,2%** em três rodadas |
| pelo par de mesma seletividade | 7,5% | **não: 5,1% · 18,9% · 7,5%** |

A fatia do plano é uma razão **dentro de uma única execução**, em que numerador e denominador viveram o
mesmo estado de cache. A diferença do par é a subtração de **duas medidas de tempo**, e carrega o ruído de
residência inteiro — ela chegou a 18,9%, encostando no gatilho de 20%, numa rodada em que a fatia do plano
dizia 4,3%. **O veredito passou a exigir que a diferença do par esteja acima do piso de ruído medido**; como
ela não está, quem decide é o plano.

**Não se desnormaliza.** Reescrever 5.897 MB de `acordao_chunks` para comprar ~4% de uma consulta de 25 ms —
e de quebra alargar a linha que já não cabe nos 128 MB de `shared_buffers`, que é a variável que esta etapa
mostrou dominar tudo — é otimização que não se paga. A reserva de P-7 continua reserva, agora com número em
vez de suspeita, na mesma disciplina de [D-016](DECISOES.md).

E há um agravante que P-7 não tinha visto: **`chunk_embeddings_384` não tem `acordao_id`**. A perna vetorial
paga dois saltos (embeddings → chunks → acórdãos) onde a lexical paga um, e desnormalizar para
`acordao_chunks` removeria só o segundo. A reserva resolveria menos do que a frase dela sugere, mesmo se a
medição tivesse pedido.

#### O que a etapa 9 deixa anotado

**Os dois piores casos da perna vetorial são "relator num ano" (~60–167 ms) e "colegiado num mês"
(~45–65 ms), contra 2,3 ms sem filtro.** São as duas faixas ruins pelo mesmo motivo por lados opostos: o
filtro não é seletivo o bastante para o planner largar o HNSW, nem largo o bastante para o índice não ter de
varrer muito. Estão dentro do orçamento de 300 ms de P-5 e são o primeiro lugar a olhar se o p95 da etapa 10
decepcionar.

> **A etapa 10 olhou, e a previsão estava invertida.** Esses dois cenários são os **melhores** casos da
> requisição inteira — 0,55 s e 0,83 s de p50 contra 2,80 s sem filtro nenhum. A frase acima continua certa
> sobre o que ela media: o filtro custa à perna vetorial. Ela erra como previsão porque o filtro encolhe a
> perna **lexical** muito mais do que cobra da vetorial, e é a lexical que domina a requisição. Medir uma
> perna não prediz a requisição. Ver a etapa 10 em §18.

**A diferença entre frio e quente continua sendo o maior número deste banco.** Uma mesma consulta lexical
mede 3.282 ms fria e 163 ms quente; a aferição acima mostra 2,9× entre duas medidas *quentes* da mesma
coisa. Com `shared_buffers` de 128 MB contra 5.897 MB de `acordao_chunks` mais 1.331 MB de índice, medir só o
quente descreveria um sistema com o corpus em RAM, que não é este — e é por isso que as duas colunas ficam.
É o gatilho da 1ª alavanca de §14.1, e ele continua não disparado: o que esta etapa mede é latência de
filtro, não de cache.

> **A etapa 10 disparou.** Medindo a requisição inteira, a perna vetorial custa 490 ms onde a avaliação mede
> 40 ms — e o fator isolado é a perna lexical rodando no meio, que despeja o HNSW dos 128 MB de
> `shared_buffers` antes de a vetorial pedir por ele (40 ms → 1.488 ms de mediana com um fator por vez). O
> gatilho da 1ª alavanca de §14.1 é este número.

---

### Etapa 10 — API, paginação e a avaliação fina *(2026-08-19)*

Decisão em [D-037](DECISOES.md#d-037). Relatórios:
`relatorios/fase2-avaliacao-20260819-1936.txt` (a rodada de 39 min, lida a 300),
`relatorios/fase2-avaliacao-20260819-1934-ler200.txt` (a mesma, lida a 200 — o que a API entrega),
`relatorios/fase2-latencia-20260819-1955.txt` (em processo) e `-2013.txt` (por HTTP).

#### O número da entrega

Uma passada única sobre as 2.423 teses, na configuração adotada — 384 dimensões, alvo 1.800, com prefixo,
RRF `k` 200, pesos 1/1, `ef_search` 1000, 50 consultas de aquecimento descartadas:

| | r@1 | r@5 | r@10 | **r@20** | **MRR** | **nDCG@10** | r@20 trecho |
|---|---:|---:|---:|---:|---:|---:|---:|
| **A · a fusão, lida a 300 — a régua da avaliação** | **21,1%** | 39,3% | 46,1% | **53,8%** | **0,299** | **0,330** | **36,0%** |
| **A′ · a mesma, lida a 200 — o que a API entrega (P-10)** | 21,0% | 39,0% | 45,2% | 53,3% | 0,297 | 0,326 | 35,0% |
| C · a perna lexical — a régua de [D-031](DECISOES.md#d-031) | 6,1% | 20,8% | 29,3% | 39,7% | 0,137 | 0,163 | 19,6% |
| D · a perna vetorial, `ef_search` 1000 | 18,6% | 33,0% | 40,5% | 46,8% | 0,257 | 0,285 | 29,5% |

McNemar contra A, pareado consulta a consulta: a lexical perde **437 e ganha 96** (z = 14,8); a vetorial
perde **248 e ganha 79** (z = 9,3). Os números de A reproduzem os de [D-035](DECISOES.md#d-035) na terceira
casa, agora numa passada só e com a fusão medida junto das pernas — e é isso que faz deles o número da fase e
não mais um resultado de comparação.

**A paginação de P-10 custa meio ponto de recall@20 e 0,002 de MRR**, e a conta sai sem uma segunda passada
de banco. As duas pernas ordenam antes de cortar, então os 200 primeiros de uma lista recuperada com
`LIMIT 300` são exatamente os 200 que um `LIMIT 200` traria — inclusive na vetorial, porque
`ef_efetivo(1000, 300)` e `ef_efetivo(1000, 200)` são os mesmos 1000 e o índice varre igual. `--ler` faz esse
corte; ler mais fundo que o recuperado levanta erro em vez de inventar lista.

#### A latência do caminho servido — o número que só esta etapa podia dar

Cinco cenários × 60 consultas medidas, 20 de aquecimento descartadas antes de cada um. "em processo" é a
busca chamada direto, com conexão nova por requisição como a API faz; "HTTP" é o servidor de verdade.

| cenário | p50 | p95 | pior | fria md | lexical | vetorial | embeddar | conectar | montagem |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **sem filtro** | **2,80 s** | **5,03 s** | 5,74 s | 3,11 s | **2,18 s** | 0,49 s | 23 ms | 7 ms | 26 ms |
| sem filtro · página 5 | 2,57 s | 4,76 s | 8,22 s | 2,10 s | 2,04 s | 0,43 s | 23 ms | 7 ms | 26 ms |
| colegiado num ano | 0,83 s | 2,04 s | 3,57 s | 1,73 s | 0,38 s | 0,28 s | 22 ms | 7 ms | 16 ms |
| **relator num ano** | **0,55 s** | 0,69 s | 0,82 s | 0,67 s | 0,12 s | 0,38 s | 22 ms | 7 ms | 10 ms |
| só o VOTO | 0,56 s | 0,96 s | 1,45 s | 0,74 s | 0,32 s | 0,16 s | 22 ms | 7 ms | 15 ms |

Por HTTP os mesmos cenários dão 2,74 s, 2,58 s, 0,91 s, 0,59 s e 0,76 s de p50 — iguais dentro do ruído. **A
diferença entre os dois relógios é 12–13 ms, constante nos cinco cenários**: é FastAPI mais a serialização de
uma página de 20 itens com texto, mais o socket. Meio por cento da requisição.

**Três leituras, e a segunda contradiz o que esta etapa foi procurar.**

**A busca responde em 2,80 s, e o orçamento de P-5 é 300 ms.** Nove vezes. E **78% do tempo é a perna
lexical** — não o índice vetorial, não a fusão, não o framework. Qualquer trabalho de latência daqui em
diante começa em `busca_lexical`, e a etapa 3 já sabe onde: são 22 mil candidatos de mediana chegando ao
`ts_rank_cd`.

**O filtro acelera.** §18 da etapa 9 anotou "relator num ano" e "colegiado num ano" como os dois piores casos
da perna vetorial, com a frase "são o primeiro lugar a olhar se o p95 da etapa 10 decepcionar". Olhou-se: eles
são os dois **melhores** casos da requisição inteira — 0,55 s e 0,83 s contra 2,80 s. A observação continua
certa sobre o que ela media, e errada como previsão, porque o filtro encolhe a perna lexical muito mais do
que cobra da vetorial. **Medir uma perna não prediz a requisição**, e é essa a lição da etapa.

**A página funda custa o mesmo que a primeira.** 2,57 s contra 2,80 s, e a diferença é ruído. É a promessa de
P-10 medida: a página é uma fatia de uma lista que já está na memória, e só os 20 chunks dela vão ao banco
buscar texto.

#### Os 40 ms da perna vetorial não existem no caminho servido, e o motivo foi isolado

O relatório da avaliação dá 50 ms de mediana para a perna vetorial; a etapa 9 mediu 2,3 ms sem filtro no
`EXPLAIN`. No caminho servido são **490 ms**. Sobre a mesma amostra e a mesma configuração, medindo só a
perna vetorial e mudando um fator por vez:

| | mediana | p95 |
|---|---:|---:|
| uma conexão reusada, vetorial sozinha — **o que a avaliação faz** | **40 ms** | 64 ms |
| conexão nova por consulta, vetorial sozinha | **230 ms** | 1.110 ms |
| uma conexão, com a perna lexical rodando no meio | **1.488 ms** | 9.204 ms |

São dois mecanismos, e os dois são reais. Um backend novo tem os caches dele frios, e isso custa 190 ms que
**não** aparecem na coluna `conectar` — ela mede o `connect`, que são 7 ms, e o resto cai dentro do tempo da
consulta. E a perna lexical, varrendo 22 mil candidatos, despeja as páginas do HNSW do `shared_buffers` antes
de a vetorial pedir por elas.

**É a evidência mais forte que o projeto já teve para a 1ª alavanca de §14.1**, e ela não é sobre o índice: é
sobre 128 MB de `shared_buffers` contra 5.896 MB de `acordao_chunks` mais 1.331 MB de índice. A etapa 9
escreveu que o gatilho "continua não disparado" porque o que ela media era latência de filtro; a etapa 10
mede latência de requisição, e ali ele dispara.

#### Dois defeitos que só o caminho servido revelou, e nenhum dos dois dá erro

**`busca_vetorial.EF_SEARCH` continuou em 100 desde a etapa 6**, enquanto a fase adotava 1000. Todas as
rodadas de avaliação passavam `--ef-search 1000` na linha de comando, então o padrão nunca foi exercitado —
e o caminho servido não passa parâmetro nenhum. Ele usava o padrão, e o padrão entregava uma perna vetorial
pior do que a que a fase mediu. Mesmo modo de falha do `k` do RRF na etapa 8: um valor escolhido por medição
que não chegou ao lugar onde o valor é lido.

**`no_teto` comparava a união das duas pernas com o teto de uma.** `recuperados` vai até o dobro de `teto`,
então a resposta diria "no teto" sempre que as duas listas discordassem bastante, inclusive quando cada perna
tivesse trazido tudo que havia. A pergunta certa é por perna: alguma delas devolveu tantos trechos quantos
pediu?

E um terceiro, que não é da busca: **dois relatórios no mesmo minuto se sobrescreviam em silêncio.** O
carimbo de `relatorios/` tem granularidade de minuto, e `--varrer --ler 200` roda em segundos — ele apagou o
relatório da rodada de 39 minutos que o produziu. O `.csv` e o `.json` sobreviveram por terem outro sufixo, e
foi por isso que deu para reconstruir a partir do material. O carimbo continua em minutos, porque é a
convenção citada na documentação inteira da fase; o que mudou é que ele nunca escreve por cima.

#### O que a etapa 10 deixa anotado

**O pool de conexões é uma alavanca com tamanho medido: 190 ms por requisição na perna vetorial.** Não se faz
agora porque são 190 ms dentro de 2,80 s cuja maior fatia é outra coisa. Faz-se quando a perna lexical deixar
de ser o gargalo — e aí o número já está aqui.

**A perna lexical é o gargalo, e o alvo dela tem nome.** 2,18 s de 2,80 s, com 22 mil candidatos de mediana
chegando ao ranqueamento. O teto de candidatos foi medido e descartado na etapa 3 porque custava recall
([D-030](DECISOES.md#d-030)); o que sobrou da lista de §2.3 é a extensão de BM25, com o gatilho numérico que
§16 previa — e ele agora tem número.

**A avaliação continua medindo enunciados, não perguntas de gente.** Vale para a latência como vale para o
recall: enunciados são densos e ricos em termo raro, e uma consulta digitada tem menos termos e mais comuns.
O sentido do desvio não é óbvio — menos termos raros pode significar menos candidatos ou muito mais —, e por
isso a latência de JUR02 na mão de um usuário continua não medida.

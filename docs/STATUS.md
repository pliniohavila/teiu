# Status

> Snapshot do momento, não histórico. Sobrescrito a cada "atualizar status".
> Detalhe de fase concluída vive no plano da fase, não aqui.
> Histórico de levas anteriores a "Onde parou": `git log`, [DECISOES.md](DECISOES.md).

**Última atualização:** 2026-08-16 22:40
**Commit:** (esta leva) — Fase 2 etapa 3: perna lexical por raridade, teto descartado

## Onde parou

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
- **Etapa 4, que é a régua da fase**: `./teiu avaliar --so-lexical` sobre as **2.423 teses**, para
  confirmar ou corrigir os 57% ± 6 de §2.4 — que a sondagem de 120 consultas da etapa 3 já põe em dúvida
  (40,8% na configuração daquela tabela). Ela mede **os dois níveis**, acórdão e trecho, porque o gold
  existe, e com os cortes obrigatórios de §11: por colegiado, por seção do gold e por tamanho do acórdão.
  A perna lexical, as métricas e a amostragem determinística já estão prontas; o que falta é rodar sobre
  o conjunto inteiro e escrever o relatório. Não depende de decisão em aberto.
- Só então embedding e índice no corpus inteiro (~1 h 50 min), fusão, e as voltas de comparação de 3 horas
  que fecham a dimensão do vetor, o alvo de chunk e o prefixo.

## Pendências abertas

- **Atualização diária não agendada** ([D-026](DECISOES.md)). O mecanismo está pronto e verificado; falta a
  linha no `crontab`. O recorte envelhece a partir de 14/08/2026, e **2026 é o ano mais afetado** — tem
  11.096 acórdãos contra 18.577 em 2025, porque o ano está em curso. Toda afirmação sobre jurisprudência
  recente carrega essa data de corte. Retomar é uma linha, e a primeira execução recupera todo o intervalo,
  porque o diff é por registro e não por janela de tempo.
- ~~Caracteres por token e tempo de embedding em CPU nunca foram medidos~~ — resolvido em 2026-08-15
  ([plano-fase-2.md §2.5](plano-fase-2.md)): **3,81 caracteres por token**, 484 tokens por chunk, e
  9,32 chunks/s em CPU com modelo de 384 dimensões. A estimativa antiga de 3,5 estava 8% baixa. A caixa da
  Fase 0 continua marcada como estava; não mexi na marcação de fase fechada.
- **38,3% dos chunks passam de 512 tokens** e serão truncados pelo modelo de embedding. O texto além do
  corte continua visível para a perna lexical e some para a vetorial — assimetria que a fusão herdaria sem
  reportar. Tratada em [plano-fase-2.md §2.5](plano-fase-2.md) e no risco correspondente; é o que põe o
  alvo de chunk de [D-019](DECISOES.md) de volta em discussão.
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
- **O p95 da perna lexical é 0,55 s, acima dos 300 ms que P-5 pôs como gatilho de contingência.** O
  gatilho **não disparou** — ele dizia "se a seleção por raridade não conseguir", e ela consegue: limiar
  de 0,5% fecha em 0,29 s de p95. O padrão gasta esses 250 ms para não gastar os 5 pontos de recall@20
  que separam as duas configurações ([D-030](DECISOES.md)). Se a API precisar do p95 abaixo de 300 ms, a
  troca é uma linha e já está medida; o BM25 continua sendo o plano que compra as duas coisas.
- **O conjunto de avaliação é feito de enunciados, e enunciado não é consulta de gente.** Ele é texto
  editorial denso, com muito termo raro; a consulta digitada tem poucos, e cai em caminhos da seleção que
  as 120 teses da sondagem nunca exercitaram — foi assim que um caminho de 15,4 s passou pela grade
  inteira sem aparecer ([D-030](DECISOES.md)). Recall medido neste gabarito continua valendo como régua
  de comparação entre configurações; **como previsão do que JUR02 vai entregar a um usuário, não.**
  Nenhuma medição desta fase corrige isso: exigiria consultas escritas por gente, com julgamento humano.
- **A sondagem de §2.4 não se reproduz: 40,8% de recall@20 contra os 56,7% relatados**, na mesma
  configuração (8 termos mais raros, sem limiar). Amostras diferentes — 120 teses contra 60 — e a de §2.4
  usava uma `lexema_df` amostrada em 3% dos chunks, que ordena a raridade pior. **A etapa 4 decide**, e é
  o número que a fase inteira usa de régua; até lá, tratar os 57% como não confirmados.
- **A numeração D-028…D-038 que o plano da Fase 2 pré-alocou para P-1…P-11 não vale.** A ordem de execução
  de §15 não é a ordem das propostas — P-9 foi a primeira a ser implementada e virou D-028. O preâmbulo de
  §3 do plano foi corrigido e as setas `(→ D-0NN)` saíram dos títulos; o número passa a ser atribuído no
  registro.
- **O WSL2 está limitado a 7,6 GB de RAM porque não há `.wslconfig`** — a máquina Windows tem 15,8 GB, e o
  padrão do WSL é reservar metade. **Não é para mexer agora**: com 5,5 GB disponíveis, a alavanca mais
  direta é subir `shared_buffers` de 128 MB para 1 GB, que não exige tocar no WSL. O `.wslconfig` fica
  como reserva, com dois gatilhos registrados em [plano-fase-2.md §14.1](plano-fase-2.md) — e exige
  `wsl --shutdown`, que derruba os containers.
- **Ambiente de desenvolvimento: fica no WSL, decidido.** A GPU funciona lá dentro (medido), o projeto
  está no disco nativo do Linux a 4,0 GB/s, e o Docker no Windows rodaria dentro do WSL de qualquer forma.
  Migrar custaria o `./teiu`, o `cron` e os caminhos de arquivo, em troca de nada que tenha sobrevivido à
  medição.
- **A GPU não está configurada no projeto** — foi medida num ambiente descartável. Entrar de verdade é
  `requirements-ml.txt` com o `--index-url` da compilação CUDA do PyTorch (~3,5 GB contra ~800 MB da de
  CPU), na etapa 5 da fase. Nada precisa ser instalado no Windows: o driver e as bibliotecas já estão lá,
  e o WSL2 já os expõe.
- **[D-003](DECISOES.md) diz "rodando local, em CPU", e essa parte da frase está errada** desde a medição
  de hoje. A decisão de fundo (modelo aberto, local, sem rede no caminho da busca) continua inteira. Fica
  para D-038 registrar a correção, em vez de reescrever D-003 — o arquivo é append-only.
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

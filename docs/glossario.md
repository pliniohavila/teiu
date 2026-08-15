# Glossário — o Teiú em português comum

*Escrito em 15/08/2026.*

Este documento existe porque os outros são escritos para quem já sabe. Aqui não se pressupõe nada. Se
alguma palavra dos outros documentos não fez sentido, ela deve estar explicada aqui — e se não estiver,
isso é um defeito deste arquivo, não seu.

A ordem não é alfabética, é de dependência: cada seção usa só o que veio antes. Dá para ler de cabo a
rabo em vinte minutos, ou pular direto no termo pelo índice.

---

## 0. O que o Teiú é, em uma página

O TCU (Tribunal de Contas da União) julga processos e publica **acórdãos** — as decisões. São documentos
longos, em português jurídico, e existem centenas de milhares deles.

O Teiú faz três coisas com isso:

1. **Guarda** todos os acórdãos de 2022 para cá numa base própria — hoje 102.303 deles.
2. **Acha** o que você procura dentro deles, mesmo que você não saiba as palavras exatas do documento.
3. **Prova** de onde tirou cada coisa: número do acórdão, relator, data, e o trecho literal, palavra por
   palavra, no ponto exato do documento.

O item 3 é a razão de ser do projeto. Um sistema que responde bonito mas não mostra a fonte é inútil para
trabalho jurídico — e é o que a maioria das ferramentas com IA faz. Aqui, toda afirmação vem grudada no
pedaço de papel de onde saiu.

O trabalho está dividido em **fases**. A 0 e a 1 estão prontas: os documentos foram baixados, limpos e
guardados. A **Fase 2**, que está sendo planejada agora, é a busca — é ela que faz o item 2 funcionar.

---

## 1. Os pedaços do texto

### Acórdão

A decisão do tribunal. É o documento inteiro. No Teiú, cada acórdão é uma linha numa tabela, com seus
dados: número, ano, colegiado, relator, data da sessão, processo.

### Colegiado

O grupo de ministros que julgou. No TCU são três: **Plenário**, **Primeira Câmara** e **Segunda Câmara**.
O Plenário é o mais importante — julga o que forma entendimento.

### Seção

Um acórdão não é um texto corrido: vem repartido pelo próprio TCU em partes com nome. `RELATORIO` (o
histórico do caso), `VOTO` (o raciocínio do relator), `ACORDAO` (o que ficou decidido), `SUMARIO` (o
resumo), `QUORUM` (quem estava presente na sessão), e mais algumas.

Isso é uma sorte grande: a divisão já vem pronta e confiável, e não precisamos adivinhar onde começa cada
parte. **O `VOTO` é onde mora o argumento** — é dele que se extraem as teses.

### Chunk (pedaço)

Um acórdão pode ter 2,5 milhões de caracteres. Nenhuma busca funciona bem com documentos desse tamanho:
é como procurar uma frase específica dizendo apenas "está neste livro de mil páginas".

Então cada seção é cortada em pedaços de ~1.800 caracteres — um parágrafo e meio de leitura. Esse pedaço
é o **chunk**. É a unidade que a busca devolve: não "o acórdão fala disso", e sim "**este trecho aqui**
fala disso".

São **1.224.449 chunks** no total.

> **Por que "chunk" e não "trecho"?** Porque nos documentos técnicos a palavra virou nome próprio de um
> conceito com regras precisas (tem tamanho-alvo, tem sobreposição, tem versão). "Trecho" é o que o
> usuário vê na tela; "chunk" é como a coisa se chama por dentro.

### Offset (posição)

Cada chunk guarda **em que ponto exato da seção ele começa e termina** — por exemplo, "do caractere 18.234
ao 19.901 do VOTO".

Parece detalhe de engenharia, e é o coração da promessa do projeto. Com o offset dá para dizer: este
trecho não é uma paráfrase, não é um resumo, não foi remontado — é **literalmente** o que está escrito
naquele ponto do documento, e a interface consegue destacá-lo no inteiro teor.

### Prefixo contextual

Um problema do corte em pedaços: o chunk nº 12 do voto, lido sozinho, não diz de qual acórdão ele veio.
Perdeu o contexto.

A solução é colar uma etiqueta no começo de cada pedaço, montada automaticamente:

```
TCU — Acórdão 2619/2024, Plenário, Rel. Jhonatan de Jesus, sessão de 04/12/2024.
Processo 012.031/2026-7 — Denúncia. Licitação.
Trecho da seção voto.
```

Isso é o **prefixo contextual**. Custa zero (é montado a partir dos dados que já temos) e resolve a maior
parte do problema. A alternativa cara seria pedir a uma IA que escrevesse um resumo do contexto para cada
um dos 1,2 milhão de pedaços — o que custaria ~US$ 450 e é a decisão que ficou guardada para depois, se a
medição mostrar que vale.

---

## 2. As duas maneiras de procurar

Este é o assunto central da Fase 2. Existem duas formas de achar um texto, elas erram de jeitos
diferentes, e o plano usa as duas ao mesmo tempo.

### Busca lexical — procurar pelas palavras

É a busca de sempre, a do Ctrl+F com esteroides: você escreve "licitação" e ela acha os documentos que
contêm a palavra "licitação".

Mais esperta que o Ctrl+F em duas coisas. Ela sabe que "licitação", "licitações" e "licitatório" são
parentes (isso se chama **radicalização** ou *stemming*: cortar a palavra até o miolo). E sabe ignorar
acento, então "acórdão" acha "acordao".

**O que ela faz bem:** achar termo técnico, nome de relator, número de lei, expressão exata.
**Onde ela falha:** você procura "reajuste de contrato" e o documento diz "revisão do valor pactuado".
Mesmo assunto, nenhuma palavra em comum. A busca lexical não acha.

### Busca vetorial — procurar pelo assunto

Aqui a coisa fica interessante. Existe uma técnica que transforma qualquer texto em uma lista de números
— e faz isso de um jeito que **textos que falam da mesma coisa recebem listas de números parecidas**,
mesmo sem nenhuma palavra em comum.

Pense num mapa. No mapa de verdade, cada lugar tem duas coordenadas: latitude e longitude. Cidades
próximas têm coordenadas próximas. Agora imagine um mapa de *assuntos*, onde cada texto tem uma posição —
e textos sobre o mesmo tema caem perto uns dos outros, mesmo escritos com palavras diferentes.

Buscar passa a ser: pego a sua pergunta, calculo a posição dela nesse mapa, e devolvo os trechos que estão
mais perto.

A diferença é que esse mapa não tem 2 coordenadas. Tem **384**.

### Embedding, vetor, dimensão

- **Embedding** é o processo de transformar um texto nessa lista de números — e também o nome da lista.
- **Vetor** é a lista de números em si.
- **Dimensão** é o tamanho da lista. 384 dimensões = 384 números por trecho.

Por que 384 números e não 2? Porque "estar perto" em assunto é bem mais complicado que estar perto no
mapa. Cada um daqueles números guarda uma nuance diferente do significado. Ninguém sabe dizer o que cada
número individualmente representa — e não precisa: o que importa é que a distância entre duas listas
corresponde à diferença de assunto entre os dois textos.

Mais dimensões = mais nuance = melhor qualidade, em tese. E também: mais lento de calcular e maior de
guardar. A escolha entre 384 e 768 é uma das decisões da Fase 2 — e, desde que a placa de vídeo entrou na
conta (veja abaixo), ela deixou de ser uma questão de tempo e virou uma questão de qualidade: são **1h19
contra 3h13** para a base inteira, e três horas a mais, uma vez só, não decidem nada.

### Modelo

O programa que faz essa transformação de texto em números é o **modelo de embedding**. É um arquivo de
algumas centenas de megabytes, treinado por outra pessoa, que roda na nossa máquina — sem internet, sem
pagar por uso.

Detalhe importante e chato: **para comparar dois textos, os dois têm que ter sido processados pelo mesmo
modelo**. Trocar de modelo depois significa refazer todos os 1,2 milhão de cálculos. É por isso que a
escolha é medida com cuidado antes de rodar de verdade.

### Token

O modelo não lê letras nem palavras: lê **tokens**, que são pedacinhos de palavra. "Licitação" pode virar
`licit` + `ação`. É a moeda em que ele conta o trabalho.

Medimos: no nosso corpus, **1 token ≈ 3,81 caracteres**, e cada chunk tem ~484 tokens.

Isso importa porque o modelo tem um **limite de 512 tokens por vez** — texto além disso ele simplesmente
ignora. E descobrimos que **38% dos nossos pedaços passam desse limite**, o que quer dizer que um pedaço
de cada três está sendo lido pela metade pela busca vetorial (a busca lexical continua lendo inteiro).
Foi uma das descobertas que mudaram o plano.

---

## 3. Juntando as duas buscas

### Ranking, top-k

**Ranking** é a lista de resultados em ordem, do mais relevante para o menos. **Top-k** é "os *k*
primeiros" — top-20 são os vinte primeiros resultados.

### RRF (fusão recíproca de posições)

Temos duas buscas, cada uma devolvendo sua lista. Como juntar?

Não dá para somar as notas: cada busca dá nota numa escala diferente e incomparável — é como somar "nota
8,5 de português" com "temperatura 30 graus".

O RRF resolve ignorando as notas e olhando só **a posição**. Cada resultado ganha pontos conforme sua
colocação em cada lista: 1º lugar vale muito, 2º vale um pouco menos, e assim por diante. Depois somam-se
os pontos.

O efeito é o desejado: **quem se sai bem nas duas listas sobe** — e quem apareceu em 1º numa e nem apareceu
na outra ainda tem chance, mas não passa por cima de quem agradou às duas. É um sistema de dois jurados
independentes.

### Recall@20 — "acertou?"

A medida principal do projeto. Significa: **de 100 perguntas, em quantas a resposta certa apareceu entre
os 20 primeiros resultados?**

Medimos 57% com a busca por palavras funcionando bem. Em 57 de cada 100 perguntas, o acórdão certo está
na primeira página de resultados.

### MRR — "acertou em que posição?"

Recall@20 não distingue "apareceu em 1º" de "apareceu em 20º", e para quem usa isso é uma diferença
enorme. O **MRR** mede a posição: se a resposta certa vem em 1º, vale 1 ponto; em 2º, meio ponto; em 4º,
um quarto de ponto.

Nossa medição atual: recall@20 de 57%, mas **recall@1 de apenas 8%**. Tradução: a resposta certa quase
sempre está na página, e quase nunca no topo. É exatamente esse buraco que a busca por significado deve
tapar — e é por isso que o plano diz que o ganho da Fase 2 tem de aparecer no MRR, não no recall.

---

## 4. Onde tudo isso mora

### Banco de dados, Postgres, tabela

O **banco de dados** é o arquivo-gigante-organizado onde tudo fica guardado. O nosso é o **PostgreSQL**
("Postgres"), que é gratuito, maduro e roda na própria máquina.

Uma **tabela** é uma planilha: linhas e colunas. Temos uma de acórdãos, uma de seções, uma de chunks. A
Fase 2 acrescenta a de embeddings.

A decisão de fundo do projeto é ter **só o Postgres** — sem meia dúzia de outros serviços especializados
em cada tarefa. Uma peça a menos para instalar, atualizar e ver quebrar.

### Extensão, pgvector

Uma **extensão** é um acessório que se pluga no Postgres para ele aprender um truque novo. O **pgvector**
é o que ensina o Postgres a guardar aqueles vetores de 384 números e a calcular distância entre eles.

### Índice

Um índice de banco de dados é a mesma coisa que o índice remissivo no fim de um livro: uma estrutura
extra, construída de propósito, que permite achar sem ler tudo.

Sem índice, procurar uma palavra em 1,2 milhão de trechos significa ler os 1,2 milhão. Com índice,
vai-se direto.

Índices ocupam espaço e demoram a construir. É sempre essa troca: **gasta-se espaço e tempo uma vez, para
economizar tempo em toda busca**.

- **GIN** — o índice da busca por palavras. Já existe desde a Fase 1.
- **HNSW** — o índice da busca por significado. É um mapa de atalhos entre vizinhos: em vez de medir a
  distância da sua pergunta até cada um dos 1,2 milhão de pontos, ele pula de vizinho em vizinho e chega
  perto rapidamente. Não é exato — pode perder um resultado de vez em quando —, e é o preço por ser
  milhares de vezes mais rápido.

### Investimento e consulta — o que é feito uma vez, e o que é feito sempre

Esta é provavelmente a distinção mais útil do documento inteiro, porque quase toda decisão do projeto
depende dela.

**Feito uma vez** (ou uma vez por configuração): baixar os arquivos do TCU, limpar o HTML, cortar em
pedaços, montar o índice de palavras, **calcular os vetores de significado dos 1,22 milhão de pedaços** e
montar o índice de vizinhança. É onde estão as horas.

**Feito a cada busca**: transformar *a sua pergunta* num vetor, procurar nos dois índices, e juntar as
duas listas. É onde estão os milissegundos.

A analogia é o índice remissivo de uma enciclopédia: montá-lo dá um trabalho enorme e se faz uma vez;
consultá-lo é instantâneo e se faz sempre.

O número que deixa isso claro: transformar 1,22 milhão de pedaços em vetores leva **1h19**; transformar
uma pergunta leva **9 milissegundos**. É exatamente o mesmo cálculo — só que 1,22 milhão de vezes contra
uma.

Duas consequências que aparecem o tempo todo nos outros documentos:

- **O que custa é refazer o investimento.** Trocar o modelo, ou mudar o tamanho do pedaço, obriga a
  refazer as 1h19. Daí a insistência em medir antes de escolher.
- **O gargalo da busca não é a parte "inteligente", é o banco de dados.** Os 9 ms do modelo são
  irrelevantes perto do que o Postgres gasta procurando — e foi essa descoberta que reorganizou a Fase 2.

### Migração

Toda mudança na estrutura do banco (criar tabela, acrescentar coluna) é escrita num arquivo numerado e
guardado: `001`, `002`, `003`. Isso é uma **migração**.

Assim a estrutura pode ser reconstruída do zero em qualquer máquina, na ordem certa, sem ninguém lembrar
de cabeça o que foi feito. E o sistema recusa editar uma migração já aplicada — se precisa mudar, cria-se
a próxima.

---

## 5. Como sabemos que está funcionando

Esta parte é a que dá caráter ao projeto. A regra da casa é: **nada é dado como certo sem medição**.

### Conjunto de avaliação e gabarito ("gold")

Para saber se uma busca é boa, é preciso ter perguntas com resposta conhecida — um gabarito. Montar isso à
mão custaria semanas.

Só que o próprio TCU publica uma base chamada **Jurisprudência Selecionada**: a equipe do tribunal lê os
acórdãos e escreve teses, cada uma com o trecho de origem e o acórdão de onde saiu. Isso é, de graça,
**2.423 perguntas com resposta certa** no nosso recorte.

O jeito de usar: a tese vira a pergunta, e o acórdão de onde ela saiu é a resposta correta. Roda-se a
busca e conta-se quantas vezes ela acha. **Gold** (ouro) é o jargão para "a resposta certa do gabarito".

### Pool — uma ideia que foi descartada

Vale registrar porque aparece na história do projeto. Enquanto o cálculo dos vetores rodava no processador
comum, testar uma configuração na base inteira custava 36 horas, e comparar seis custaria nove dias. A
saída seria o **pool**: um recorte de treino, uma amostra de ~100 mil trechos, onde cada teste custaria 3
horas — o simulado antes do vestibular.

O pool tinha um defeito conhecido: acertar 57% numa amostra pequena e acertar 57% na base inteira não são
a mesma coisa, porque na amostra há bem menos concorrentes para errar. Os dois números nunca conversariam.

**Com a placa de vídeo, o problema sumiu** — a base inteira leva 1h19 — e o pool saiu do plano. Ficou só a
parte boa da ideia: ajustar o *peso* de cada busca na mistura não exige refazer cálculo nenhum, e por isso
essa parte roda em segundos.

### Invariante

Uma afirmação que tem de ser verdadeira **sempre**, e que o programa confere sozinho.

A principal do projeto: *"o texto guardado em cada chunk é exatamente o pedaço da seção entre os offsets
gravados"*. O comando `./teiu verificar` confere isso nos 1.224.449 chunks, um por um — não por amostra. Se
um único falhasse, a promessa de rastreabilidade estaria quebrada e ninguém saberia.

### Teste

Verificação automática de pedaços do programa, rodada a cada mudança. São 39 hoje. A diferença para a
invariante é o alvo: o teste confere o **código** com exemplos inventados; a invariante confere os
**dados** de verdade.

---

## 6. Palavras de obra

### CPU, RAM, disco

Uma máquina tem três recursos, e é útil separá-los porque eles se esgotam de formas diferentes:

- **CPU** — a capacidade de calcular. Quando falta, tudo fica **lento**.
- **RAM** (memória) — a bancada de trabalho, onde fica o que está sendo usado agora. Quando falta, o
  programa **trava ou morre**.
- **Disco** — o armário, onde fica o que está guardado. Quando falta, nada mais **entra**.

E, se a máquina tiver placa de vídeo, um quarto recurso — veja abaixo.

No nosso caso: disco sobra (933 GB livres), o processador deixou de doer depois que a placa entrou, e
**RAM é o que exige cuidado** — é o único que continua apertado.

### GPU / placa de vídeo, VRAM

A **GPU** é a placa de vídeo. Ela existe para desenhar jogos na tela, e por acidente histórico faz
exatamente o tipo de conta que os modelos de linguagem precisam: milhares de multiplicações pequenas ao
mesmo tempo. O processador comum faz oito coisas de cada vez; a placa faz milhares.

Sua máquina tem uma **RTX 3050**, e medimos a diferença: transformar a base inteira em vetores leva
**36 horas no processador e 1h19 na placa** — 27 vezes mais rápido. Foi o que reescreveu o plano da
Fase 2.

**VRAM** é a memória própria da placa, separada da memória do computador. A sua tem 4 GB, dos quais 3,1
livres (o resto está desenhando a tela do Windows). O modelo que vamos usar ocupa 407 MB — cabe com folga.

**fp16 (meia precisão)** — a placa pode fazer as contas guardando menos casas decimais, o que a deixa 3
vezes mais rápida. A dúvida legítima é se isso piora o resultado. Conferimos: os vetores calculados dos
dois jeitos são 99,98% idênticos, e 98,9% dos "vizinhos mais próximos" são os mesmos. Não piora.

### Latência, p50, p95

**Latência** é quanto tempo a busca demora. Como o tempo varia de busca para busca, não se usa a média —
ela esconde os casos ruins.

Usa-se: **p50** (a mediana — metade das buscas é mais rápida que isso) e **p95** (95 em cada 100 buscas
são mais rápidas que isso; é a medida do "e quando dá azar?").

### Cron

Um agendador: roda um comando todo dia no mesmo horário. O Teiú tem um comando de atualização pronto para
isso, mas ele **não está agendado** por decisão — a base ficou congelada em 14/08/2026 de propósito, para
que as medições da Fase 2 comparem sempre a mesma coisa.

### Idempotente

Palavra feia, ideia simples: **rodar duas vezes dá o mesmo resultado que rodar uma vez**. Como o botão do
elevador — apertar dez vezes não faz o elevador vir dez vezes.

É a propriedade que deixa a gente rodar de novo sem medo depois de uma queda de energia, uma internet que
caiu ou uma dúvida sobre se o comando terminou.

### Hash / sha256

Uma **impressão digital** de um arquivo ou de um registro: um código de 64 letras e números calculado a
partir do conteúdo. Se o conteúdo mudar em um único caractere, a impressão muda inteira.

Serve para responder "isto mudou desde ontem?" sem comparar o conteúdo todo. É assim que a atualização
diária sabe, em 3 segundos, que um ano inteiro de acórdãos continua idêntico.

### API, endpoint

**API** é a porta de entrada do sistema para outros programas — sem tela, só dados. **Endpoint** é cada
porta específica: uma para buscar, outra para pegar um acórdão inteiro, outra para dizer se o sistema está
de pé.

A interface web da Fase 3 vai ser um cliente da mesma API. Fazer a API primeiro é o que garante que a tela
não tenha nenhum poder secreto que um programa externo não tenha.

---

## 7. Os códigos do projeto

Ao ler os outros documentos, você vai esbarrar em quatro tipos de código:

| Código | O que é | Exemplo |
|---|---|---|
| **JUR01–JUR21** | Os requisitos funcionais — o que o produto tem de fazer, na sua numeração original | JUR07 é a rastreabilidade de citações |
| **D-001, D-002…** | Decisões tomadas, com o porquê e a consequência, em [DECISOES.md](DECISOES.md). Nunca são apagadas: uma decisão revista é marcada como superada, e o texto antigo fica | D-019 é o tamanho do chunk |
| **P-1, P-2…** | Decisões **propostas** num plano de fase, que ainda não valem. Viram D-NNN quando forem implementadas e verificadas | P-3 é deixar o RELATORIO fora da busca por significado, na primeira rodada |
| **`c2-a1800-s1`** | A versão do picotamento: algoritmo `c2`, alvo de 1.800 caracteres, sobreposição de 1 parágrafo. Serve para duas versões conviverem no banco e serem comparadas | — |

E três palavras do jargão de gestão do projeto:

- **Fase** — um bloco de trabalho que termina em algo verificável. São 7 (0 a 6).
- **Entrega** — a frase que fecha a fase. Só pode ser marcada quando for verdadeira e conferível.
- **Leva** — uma sessão de trabalho. O estado atual de cada uma fica em [STATUS.md](STATUS.md).

---

## 8. Traduzindo um parágrafo de verdade

Para fechar, um trecho real do plano da Fase 2 e o que ele quer dizer:

> *"`OR` dos lexemas da consulta casa 97,7% do corpus e leva 142 s. Com os 8 termos mais raros: 0,86 s e
> recall@20 de 57%."*

**Em português:** quando a busca por palavras procura por *todas* as palavras da pergunta, ela encontra
quase todos os documentos da base (porque palavras como "acórdão" e "processo" estão em todos) e demora
mais de dois minutos para responder — inútil.

Quando ela procura só pelas **8 palavras mais incomuns** da pergunta — que são as que de fato distinguem
um documento dos outros —, responde em menos de um segundo e acerta o acórdão certo em 57 de cada 100
perguntas.

Ou seja: procurar por menos palavras acha melhor e mais rápido. Contraintuitivo, e é o tipo de coisa que
só aparece medindo.

---

*Se você topar com um termo nos outros documentos que não está aqui, é para acrescentar — o glossário
existe para não deixar você depender de tradução ao vivo.*

# Plano da Fase 3 — Interface web

*Escrito em 19/08/2026, depois de fechada a Fase 2.*

Detalha a Fase 3 de [plano-desenvolvimento.md](plano-desenvolvimento.md): *interface web*. Entrega
prevista: **produto utilizável por quem não fala HTTP.**

O corpus continua congelado na publicação de 14/08/2026 ([D-026](DECISOES.md)), e aqui isso deixa de ser só
condição de comparação: um vocabulário de filtro calculado uma vez na subida (§8) só é honesto porque a
base não se move.

Esta fase não acrescenta recuperação nenhuma. Tudo que ela mostra, a Fase 2 já sabia achar — o que ela faz
é decidir **o que aparece, em que ordem, com que destaque e quanto se espera por isso**. São decisões de
apresentação, e a Fase 2 adiou duas delas por escrito: o agrupamento por acórdão de
[P-6](plano-fase-2.md#p-6--fusão-rrf-sobre-chunks-agrupamento-por-acórdão-só-na-apresentação) e o destaque
do trecho de [§10](plano-fase-2.md#10-a-api--jur02). As duas se decidem aqui, e com número.

---

## 1. Critério de pronto

A fase termina quando estas seis afirmações forem verificáveis por comando:

1. `./teiu servir` abre uma interface em `/` na qual se busca, filtra, pagina e lê o inteiro teor **sem
   digitar uma query string** — e sem que nada nela exija saber o que é um `chunk_id`.
2. Todo resultado exibe a âncora completa de JUR07 — acórdão, colegiado, relator, data, seção, trecho
   literal e link permanente. Onde um campo falta no corpus (§2.3), a interface **diz que falta**, em vez
   de renderizar um link quebrado ou um travessão mudo.
3. O trecho aparece destacado pelo **mesmo analisador que o casou**, e o resultado que não tem termo casado
   é marcado como tal — não fica sem destaque e sem explicação.
4. Abrir o inteiro teor localiza o trecho dentro do documento **sem baixar o documento inteiro**: um em
   cada cinco trechos vive numa seção acima de 100 KB (§2.2).
5. Existe número medido para o que **a pessoa** espera, fim a fim, com o HTML no meio — não p50 de perna,
   nem p50 de JSON.
6. Nenhum caminho da interface produz resultado que a API não produziria. As duas leem a mesma query
   string, pelo mesmo código, e chamam a mesma `busca.hibrida`.

O que a fase **não** faz: nenhuma chamada de LLM (Fases 4 e 5), nenhuma exportação (Fase 6), nenhuma conta
de usuário, nenhum histórico de busca persistido. E **não conserta a perna lexical** — os 78% da latência
que a etapa 10 localizou lá continuam lá; o que esta fase faz é medir o que essa lentidão significa para
alguém que está olhando a tela, que é uma pergunta diferente e ainda não respondida.

> **As seis afirmações são verificáveis desde 19/08/2026** — ver [§15](#15-resultados-por-etapa) e
> [D-039](DECISOES.md).
>
> | | como se verifica hoje |
> |---|---|
> | 1 | `./teiu servir` e `http://127.0.0.1:8000/`: buscar, filtrar, paginar e ler são formulários e links comuns; `test_a_tela_funciona_sem_javascript` exercita os quatro sem motor de JS |
> | 2 | os dez campos da âncora em `_resultados.html`, e `test_a_ausencia_aparece_na_tela_e_nao_so_no_modulo` provando que os 185 sem processo dizem "sem link permanente" |
> | 3 | `ts_headline` com a `tsquery` da própria perna, e as duas frases separadas em `ap.tem_marca` / `ap.procedencia` — §2.5 mediu por que separá-las |
> | 4 | a pior seção do corpus (2.151.868 chars) abre em **9.542 B** contra 2.217.723 B — etapa 3 |
> | 5 | `./teiu servir --aferir --url … --html`, com os dois modos intercalados — etapa 4. E o número honesto de espera é o de §2.6, não o da tabela quente |
> | 6 | `test_a_interface_e_a_api_devolvem_a_mesma_pagina`, comparando a página HTML com a JSON offset a offset, sobre o mesmo corpus |

---

## 2. Medições novas, feitas para escrever este plano

Seis medições sobre o corpus carregado e sobre 40 buscas de verdade. **Três mudam o plano**: a segunda
proíbe o desenho óbvio do inteiro teor, a quarta resolve o agrupamento que P-6 adiou, e a quinta diz que a
latência da fase é pior do que a que a Fase 2 entregou como número.

### 2.1 A página de resultados é leve, e isso não era garantido ✅

Vinte trechos, sobre a versão de chunking `c2-a1800-s1`:

| | chars |
|---|---:|
| trecho médio | 1.460 |
| p50 | 1.593 |
| p95 | 1.791 |
| máximo | 2.600 |
| **texto de uma página de 20** (medido em 40 buscas reais) | **31.128 de mediana** (28.100 a 35.825) |

Trinta e um KB de texto por página. Com markup, cabe folgado no que um navegador renderiza sem pensar. A
hidratação da página que a etapa 10 desenhou (`com_texto=False` nas pernas, texto só dos 20) é o que
sustenta esse número, e ele confirma que ela se paga: sem ela seriam 400 trechos, ~580 KB, para mostrar 20.

### 2.2 O inteiro teor **não** cabe numa página, e é isto que derruba o desenho óbvio ⚠️

`GET /acordaos/{id}/secoes/{secao}` devolve `secao.texto` inteiro, e a Fase 2 escreveu que "a Fase 3 recebe
o texto inteiro e os offsets, e pinta um em cima do outro". Medindo o tamanho desse texto **do ponto de
vista de um trecho sorteado** — que é o caminho real: alguém clica num resultado e quer ver o contexto:

| | chars da seção que contém o trecho |
|---|---:|
| p50 | **33.051** |
| p90 | **189.921** |
| p99 | **743.027** |
| máximo | **2.151.868** |
| trechos em seção acima de 100 KB | **20,63%** |
| trechos em seção acima de 200 KB | **9,35%** |

Um em cada cinco cliques baixaria mais de 100 KB de texto; um em cada dez, mais de 200 KB. A mediana
sozinha (33 KB) esconde isso completamente — a distribuição do corpus é a de sempre desde a Fase 1, com
`RELATORIO` puxando a cauda (média de 33.949 chars, p99 de 234.908, máximo de 2,1 MB).

**E o custo não está no banco.** Medido sobre a seção de 2,1 MB:

| | tempo |
|---|---:|
| ler `texto` inteiro | 10 ms |
| ler uma janela de 20.000 chars (`substring`) | 17 ms |
| `ts_headline` sobre a seção inteira | **574 ms** |
| `ts_headline` sobre 20 chunks (a página) | **6,2 ms** |

O Postgres entrega 2,1 MB em 10 ms; quem paga são a rede e o navegador. As duas últimas linhas decidem
outra coisa junto: **o destaque se faz no chunk, nunca na seção** — 574 ms contra 6 ms, por uma marcação
que ninguém pediu no resto do documento.

### 2.3 A âncora de JUR07 tem buracos, e eles são poucos e nomeáveis ⚠️

Sobre os 102.303 acórdãos:

| campo | sem valor | |
|---|---:|---|
| `url_processo` | **185** | 0,18% — e são os mesmos 185 de `processo` |
| `processo` | 185 | |
| `relator` | 185 | |
| `data_sessao` | 31 | |
| `colegiado` | 0 | |
| `num_acordao` | 0 | |
| `titulo` | 0 | |
| `sumario` | **73.396** | **71,7%** |

Duas consequências. A primeira é pequena e obrigatória: 185 resultados possíveis não têm link permanente, e
uma interface que promete rastreabilidade total precisa **dizer** isso nesses 185, não renderizar um `href`
vazio. A segunda é de layout: **o sumário não serve de resumo do cartão de resultado**, porque sete em cada
dez acórdãos não têm um. Um campo que falta em 72% dos casos não é campo secundário, é campo ausente.

### 2.4 O agrupamento por acórdão que P-6 adiou **não se paga** — e a medição diz por quê ✅

Quarenta buscas reais (enunciados do gabarito, sorteio determinístico), página 1 de 20 itens:

| | mediana | mín | máx |
|---|---:|---:|---:|
| **acórdãos distintos na página de 20** | **16** | 11 | 19 |
| maior bloco de um acórdão só | 3 | 2 | 7 |

A página já é quase toda de acórdãos distintos. Agrupar transformaria 16 grupos em 16 cartões de um item
cada — o mesmo conteúdo com mais uma camada de caixa em volta. **O que existe é a repetição ocasional**: um
acórdão chega a ocupar 7 das 20 posições. A resposta certa não é agrupar, é **marcar a repetição** ("3º
trecho deste acórdão nesta busca") — que resolve o problema real que P-6 temia, sem pagar a estrutura que
o caso mediano não usa.

Na mesma passada, de onde vêm os 20 itens:

| | mediana de 20 |
|---|---:|
| só da perna lexical | 9,0 |
| só da perna vetorial | 7,5 |
| das duas | 3,0 |

### 2.5 O destaque cobre três quartos dos trechos — e "sem destaque" não é o mesmo que "veio da vetorial" ⚠️

`ts_headline` com a configuração `pt_unaccent` e **a mesma `tsquery`** que a perna lexical montou, aplicada
aos 20 trechos da página:

| | |
|---|---:|
| trechos com pelo menos uma marca | **75% de mediana** (50% a 100%) |
| custo por página | **4 a 9 ms** |

Um em cada quatro trechos não tem termo casado para destacar. E o número não bate com os 37,5% de itens
que vieram só da perna vetorial (§2.4): **há trecho que contém o termo e ainda assim não estava no top-200
lexical**. As duas coisas são diferentes e a interface tem de dizer as duas separadamente — "por que este
resultado apareceu" (a perna) e "onde ele casa com o que você escreveu" (o destaque). Colapsar as duas numa
frase só produziria a mentira mais fácil desta fase: um trecho sem marca rotulado "achado por semelhança"
quando o termo está lá, três linhas abaixo do fragmento que o `ts_headline` escolheu.

> A armadilha do topo de [`busca_lexical.py`](../src/teiu/busca_lexical.py) pegou esta medição na primeira
> tentativa: passar a `tsquery` por `to_tsquery` a radicaliza **de novo** e o destaque some sem dar erro.
> `%(q)s::tsquery`, sempre — os lexemas já vêm radicalizados da seleção por raridade.

### 2.6 A latência que a pessoa vai sentir é pior do que a que a Fase 2 entregou ⚠️

As mesmas 40 buscas, cronometradas em processo (sem HTTP, sem HTML):

| | p50 | p90 | p95 | máximo |
|---|---:|---:|---:|---:|
| **busca híbrida, enunciados do gabarito** | **3,46 s** | **6,19 s** | **7,70 s** | **21,88 s** |
| *a referência da etapa 10, cenários próprios* | *2,80 s* | — | — | — |

Não é contradição, é conjunto de consultas diferente — e é o conjunto desta fase que importa, porque
enunciado de tese é o texto mais parecido com o que alguém digitaria numa caixa de busca jurídica. O
máximo de 21,88 s não é aquecimento: a primeira consulta da rodada custou 3,46 s.

**A cauda é o achado.** Um p50 de 3,5 s é ruim e sobrevivível; um p95 de 7,7 s com máximo de 22 s é uma
interface que trava. E nada disso é novidade sobre *onde* está o tempo — a etapa 10 já localizou 78% na
perna lexical. A novidade é que **a fase não pode tratar a espera como detalhe de estilo**: o que esta fase
controla é o que a pessoa vê durante ela.

### 2.7 O vocabulário dos filtros é pequeno o bastante para virar lista ✅

| campo | valores distintos | |
|---|---:|---|
| `tribunal` | 1 | TCU |
| `colegiado` | **3** | Primeira Câmara 48.284 · Segunda Câmara 40.585 · Plenário 13.434 |
| `secao` (chunk) | 8 | as nativas do TCU |
| `situacao` | 2 | |
| `relator` | **17** | |
| `tipo_processo` | **36** | APOSENTADORIA 35.843 · TCE 18.334 · PENSÃO CIVIL 12.115 · … |
| `unidade_tecnica` | 764 | não vira filtro nesta fase |

Cinco dos sete filtros de §9 da Fase 2 têm vocabulário fechado e curto. É o que permite P-6 abaixo: numa
API, `relator` casando por trecho do nome é o desenho certo; numa tela com 17 valores possíveis, a lista
**é** a resposta, e digitar deixa de ser uma forma de errar.

---

## 3. Decisões propostas

### P-1 — Jinja2 e HTML servido pelo mesmo processo, sem etapa de build

A premissa 5 do plano de desenvolvimento já dizia "templates + HTMX servidos pelo mesmo processo". Fica.
Sem npm, sem bundler, sem framework de frontend: um `templates/` de Jinja2 e um `estatico/` de arquivos
literais, os dois dentro de `src/teiu/web/`, montados pelo mesmo `FastAPI` que serve a API.

**Por quê:** o custo de um build não é o build — é que ele passa a ser uma coisa a mais que precisa estar
certa para o produto subir, e o projeto inteiro se comprometeu com "reprodutível por um comando" desde a
Fase 0. `jinja2` são ~1,3 MB e entra em `requirements-api.txt`, que já é o grupo opt-in de quem serve.

### P-2 — A interface **não** fala HTTP com a própria API

`web.py` e `api.py` são dois adaptadores irmãos sobre `busca.py`: um serializa em JSON, o outro renderiza
em HTML. A interface nunca faz uma requisição à própria porta.

**Por quê:** o contrário — a página chamando `/busca` por `httpx` — custa uma segunda serialização, um
segundo socket e, o que importa mais, **uma segunda leitura da query string**, que é exatamente onde os
dois iriam divergir sem sintoma. Já há precedente na fase anterior: `filtros.py` existe porque os sete
filtros escritos em quatro lugares é como três ficam certos e o quarto passa a devolver outro recorte.

Consequência que o critério nº 6 cobra: a leitura de parâmetros sai de `api.py` para um lugar só, e as duas
rotas passam a chamá-la. Uma diferença entre a interface e a API vira erro de teste, não descoberta em
produção.

### P-3 — O destaque é `ts_headline` sobre o chunk, com a `tsquery` da própria busca

Nunca sobre a seção (574 ms contra 6 ms, §2.2), nunca com `to_tsquery` (§2.5), nunca por casamento de
substring no Python.

**Por quê:** destacar por substring destacaria "licitação" e não "licitações", que é justamente o que a
radicalização do Postgres casou — o destaque estaria mentindo sobre o motivo do resultado. Usar o mesmo
analisador torna o destaque **auditável**: o que está marcado é o que casou, e o que não está marcado não
casou.

E o trecho continua sendo devolvido **literal** ao lado do destacado. A invariante da Fase 1 — o trecho é
`secao.texto[char_inicio:char_fim]` — não pode passar a valer "menos as marcas de destaque".

### P-4 — O inteiro teor abre numa **janela** em torno do trecho, com expansão explícita

A página de leitura recebe `[char_inicio - margem, char_fim + margem]` da seção, com o trecho marcado
dentro dela, e botões para ampliar a janela ou pedir a seção inteira — este último com o tamanho escrito
antes do clique ("ler a seção inteira — 2,1 MB").

**Por quê:** §2.2. Vinte por cento dos cliques baixariam mais de 100 KB, e o pior caso é 2,1 MB. A janela
não é otimização de banco (o banco entrega em 10 ms); é o que impede a interface de ter um caso ruim que
ninguém encontra em teste e todo mundo encontra em uso.

**O que isso cobra da API:** `GET /acordaos/{id}/secoes/{secao}` ganha `de_char`/`ate_char` e passa a
declarar `n_chars` e a janela devolvida. É acréscimo compatível — sem os parâmetros, o comportamento é o
da etapa 10.

### P-5 — Não agrupar por acórdão; marcar a repetição

O que P-6 da Fase 2 deixou para "a apresentação" se resolve assim, por §2.4: a lista é de trechos, na ordem
da fusão, e o segundo trecho do mesmo acórdão na mesma página é marcado como tal.

**Por quê:** 16 acórdãos distintos em 20 itens de mediana. Agrupar é estrutura para um caso que quase não
ocorre, e ela custa exatamente onde dói — a ordem. Agrupar obriga a inventar um escore de grupo, e o escore
de grupo não é o RRF que a Fase 2 mediu; a lista deixaria de ser a lista avaliada.

### P-6 — Filtro é vocabulário fechado onde o corpus é fechado

Medido em §2.7: `tribunal` tem 1 valor, `colegiado` 3, `secao` 8, `relator` **17**, `tipo_processo`
36. Todos viram `<select>` com a contagem ao lado. `processo` e as datas continuam campo livre, porque não
têm vocabulário.

**Por quê:** o filtro de relator da Fase 2 casa por trecho do nome — desenho certo para uma API, e desenho
errado para uma caixa de texto onde alguém digita "vital" e não sabe se errou o nome ou se não há acórdão.
Com 17 valores, a lista **é** a resposta.

E o vocabulário se calcula uma vez, na subida, porque o corpus está congelado ([D-026](DECISOES.md)). Se
um dia descongelar, isso vira cache com invalidação — e é por isso que a decisão fica escrita aqui em vez
de virar um `SELECT DISTINCT` escondido num template.

### P-7 — Campo ausente é dito, não escondido

Os 185 acórdãos sem `processo`/`url_processo` e os 31 sem `data_sessao` (§2.3) aparecem com a ausência
declarada — "sem número de processo no dado do TCU" —, e o link permanente simplesmente não existe nesses
casos, em vez de existir apontando para nada.

**Por quê:** é a premissa do produto. Uma plataforma cuja frase de abertura é "toda assertiva vinculada a
um acórdão específico, com link permanente" não pode ter 185 links que abrem uma página de erro do TCU: o
erro apareceria como falha do tribunal, quando é ausência no dado de origem.

### P-8 — A interface nasce em `127.0.0.1`, e não é indexável

O padrão de `./teiu servir` continua sendo o host local. A interface serve `robots.txt` com `Disallow: /` e
`X-Robots-Tag: noindex` — não porque isso proteja alguma coisa, e sim porque expor por engano e ser
indexado são dois acidentes diferentes, e o segundo é o irreversível.

**Por quê:** a LGPD continua sendo decisão sua e ela é **desta fase** (§15). Até que ela exista, a
interface é uma ferramenta local. O que o código pode fazer sem tomar a decisão no seu lugar é não
transformar um `--host 0.0.0.0` distraído num índice de busca público de nomes de pessoas.

### P-9 — Tudo funciona sem JavaScript; HTMX entra onde foi medido que paga

Toda página é um formulário `GET` que funciona com JS desligado: buscar, filtrar, paginar e abrir o inteiro
teor são navegações comuns, com URL própria e compartilhável. HTMX (50 KB, vendorizado, sem CDN) entra em
**dois** lugares, e cada um tem motivo:

1. o indicador de espera durante os 3,5 s a 7,7 s de §2.6 — o único jeito de mostrar progresso sem trocar
   de página;
2. a ampliação da janela do inteiro teor (P-4), que sem HTMX perderia a posição de leitura a cada clique.

**Por quê:** a premissa 5 escreveu "templates + HTMX" e ela continua valendo — o que muda é que HTMX deixa
de ser o mecanismo padrão e passa a ser o incremento de dois casos. URL compartilhável não é preferência de
estilo aqui: é a mesma rastreabilidade que o projeto inteiro persegue, aplicada à própria interface. Uma
busca que não tem endereço não pode ser citada.

### P-10 — A espera é mostrada com o que se sabe dela, não com um cata-vento

Enquanto a busca roda, a interface diz o que está fazendo e quanto isso costuma levar ("consultando as duas
pernas — costuma levar de 3 a 8 segundos"). O tempo real de cada perna já vem na resposta desde a etapa 10
e aparece no rodapé do resultado.

**Por quê:** §2.6. A espera não vai desaparecer nesta fase, então a escolha é entre uma espera explicada e
uma espera misteriosa. E mostrar o tempo por perna no rodapé mantém a pressão no lugar certo: quem usar a
interface vai ver, em toda busca, que 78% do tempo é da perna lexical.

### P-11 — A interface é o quinto consumidor de `busca.py`, e não ganha lógica de busca nenhuma

Nenhum template consulta o banco. Nenhuma função de `web.py` monta SQL. O que `web.py` faz é: ler
parâmetros (pelo código de P-2), chamar `busca`, e passar dataclasses para o Jinja2.

**Por quê:** é a mesma frase que `api.py` já tem no topo, e o motivo é o mesmo — é o que permite que o
teste da interface rode com o embeddador falso e sem servidor. Se a montagem morasse no template, testar a
interface exigiria um navegador.

---

## 4. Onde a interface mora

```
src/teiu/web/
  __init__.py       nada além do pacote
  paginas.py        as rotas HTML — o irmão de api.py
  parametros.py     a leitura da query string, usada pelas duas (P-2)
  apresentacao.py   destaque, janela, rótulos e ausências — funções puras
  templates/
    base.html       o esqueleto: cabeçalho, rodapé, o <head>
    busca.html      a caixa, os filtros e a lista
    _resultados.html   o fragmento que o HTMX troca
    _filtros.html      o formulário de filtros
    acordao.html    metadados e a lista de seções
    secao.html      a janela do inteiro teor, com o trecho marcado
    listagem.html   o caminho sem consulta
    erro.html       404 e 400 em HTML, não em JSON
  estatico/
    teiu.css        folha única, sem pré-processador
    htmx.min.js     vendorizado, versão fixada
```

`apresentacao.py` é o módulo que carrega a parte testável sem banco e sem servidor: dada uma `busca.Item`,
qual é o rótulo da âncora, o que fazer quando `url_processo` é nulo, onde a janela começa e termina, e como
o HTML do destaque é montado a partir do que o `ts_headline` devolveu. É onde §12 concentra os testes.

---

## 5. As rotas da interface

| Rota | O que é |
|---|---|
| `GET /` | a caixa de busca e os filtros; com `?q=` ou filtro, a lista de resultados |
| `GET /acordaos/{id}/ler` | metadados do acórdão e a lista de seções |
| `GET /acordaos/{id}/ler/{secao}` | a janela do inteiro teor, com o trecho marcado |
| `GET /estatico/*` | a folha de estilo e o HTMX |
| `GET /vocabulario` | JSON: os valores de cada filtro fechado (§9) |
| `GET /robots.txt` | `Disallow: /` (P-8) |

As rotas de JSON não mudam de endereço. `/acordaos/{id}` continua devolvendo JSON e
`/acordaos/{id}/ler` é a versão de leitura — sem negociação de conteúdo por `Accept`, que faria a mesma URL
devolver duas coisas conforme o cabeçalho e tornaria "cole este link para alguém" uma promessa condicional.

A busca não ganha rota própria: `/` **é** a busca, com e sem consulta, porque a página de resultados e a
página inicial são a mesma coisa em dois estados, e separá-las duplicaria o formulário de filtros.

---

## 6. O destaque, em três camadas

1. **O trecho literal** — `item.trecho`, como sempre, é o que a invariante da Fase 1 confere.
2. **O destaque** — `ts_headline` sobre o mesmo texto, com a `tsquery` da perna lexical, `StartSel`/
   `StopSel` em marcadores que não ocorrem no corpus, escapados para HTML **depois** de o Postgres marcar
   e antes de o Jinja2 imprimir. A ordem importa: escapar antes perderia a marca; escapar depois de trocar
   por `<mark>` deixaria passar HTML do acórdão.
3. **A procedência** — o rótulo da perna, com a posição de cada uma, vindo de `item.lexico` e
   `item.vetorial`, que já estão na resposta desde a etapa 10.

E a frase que §2.5 obriga: as camadas 2 e 3 são **independentes**. Um trecho pode ter marca e ter vindo só
da vetorial; pode não ter marca e ter vindo da lexical, porque o `MaxFragments` escolheu outro pedaço.

---

## 7. O inteiro teor

A janela padrão é o trecho mais **6.000 chars de cada lado** — número escolhido para que a mediana de §2.2
(33 KB) caiba quase inteira e o p90 (190 KB) não venha junto. Ela é ajustável na URL e ampliável na página.

O que a página mostra:

* a âncora completa no cabeçalho, com o link permanente do TCU (ou a ausência dele, P-7);
* onde a janela está dentro da seção: "chars 122.400 a 134.400 de 743.027";
* o trecho marcado, e a posição dele na lista de chunks da seção;
* navegação para o chunk anterior e o próximo da mesma seção, pelas fronteiras que `busca.secao`
  devolve — **as da janela, não as da seção**: ver o achado da etapa 3 em §15, que corrigiu esta linha;
* o pedido explícito da seção inteira, **com o tamanho escrito antes do clique**.

---

## 8. Os filtros na tela

Um formulário só, `GET`, com os campos de P-6. Três coisas que ele faz e que a query string da API não
precisava fazer:

* **mostra a contagem** ao lado de cada valor do vocabulário (§2.7), porque "Plenário (13.434)" responde
  antes do clique a pergunta que o clique faria;
* **ecoa o recorte aplicado** como texto legível — a `Filtros.descricao` que já existe desde a etapa 9;
* **distingue vazio-por-filtro de vazio-por-consulta**, que é a razão de `Busca.filtros` estar na resposta
  desde a etapa 9 e nunca ter tido quem a lesse.

O caminho **sem consulta** de §9 da Fase 2 aparece na mesma página: filtrou sem escrever nada, é a listagem
por data com o keyset. O botão "próxima" carrega o cursor; não há número de página, porque keyset não tem.

---

## 9. O que a API ganha nesta fase

Três acréscimos, todos compatíveis com o que a etapa 10 entregou:

| | o quê | por quê |
|---|---|---|
| `GET /acordaos/{id}/secoes/{secao}` | `de_char`, `ate_char`; devolve `n_chars` e a janela | P-4 |
| `GET /busca` | `destaque=1` acrescenta o fragmento marcado a cada item | P-3, para que a API entregue o mesmo que a tela |
| `GET /vocabulario` | os valores de §2.7, com contagem | P-6; a interface não é a única que precisa deles |

Nenhum deles muda resposta existente. `destaque` fora, `de_char` fora: a resposta é byte a byte a da etapa
10 — e §12 tem teste para isso, porque "acréscimo compatível" é a afirmação que mais fácil se quebra sem
ninguém ver.

---

## 10. Comandos

| Comando | O que faz |
|---|---|
| `./teiu servir` | passa a subir **a interface e a API** no mesmo processo; `/` é a busca, `/docs` continua sendo o OpenAPI |
| `./teiu servir --so-api` | sem a interface — é o que um consumidor programático instala, e o que mede a API sem o HTML no meio |
| `./teiu servir --aferir --url … --html` | ✅ *etapa 4*: a latência **da página**, fim a fim, comparada com a mesma busca em JSON — **intercaladas consulta a consulta**, alternando quem vai primeiro, porque em sequência o segundo modo mede o cache que o primeiro encheu (§15) |

---

## 11. Riscos da fase

| Risco | Impacto | Mitigação |
|---|---|---|
| **A espera de 3,5 s a 7,7 s** (§2.6) torna a interface desagradável independentemente do que se desenhe | é o risco nº 1 da fase, e ele não é de interface | P-10 mostra e explica; a etapa 4 mede fim a fim; consertar a perna lexical continua fora de escopo e passa a ter dono declarado no fim desta fase |
| Injeção de HTML vindo do corpus | o acórdão é texto de terceiro renderizado numa página | escape do Jinja2 ligado por padrão, e o destaque de §6 escapado na ordem certa; teste com marcação no corpus sintético |
| O destaque mentir sobre o motivo do resultado | destrói a auditabilidade que a etapa 10 construiu | P-3 usa o mesmo analisador; §2.5 mede a cobertura; as camadas de §6 são independentes |
| A janela de P-4 esconder o contexto que importa | pior que baixar 200 KB é ler o trecho sem o parágrafo que o explica | a janela é ampliável e a seção inteira continua pedível, com o tamanho declarado |
| A interface divergir da API | o critério nº 6 cai sem sintoma | P-2: uma leitura de query string só, com teste comparando as duas saídas sobre o mesmo corpus |
| LGPD | expor busca full-text sobre nomes de pessoas | P-8, e §12 abaixo |

---

## 12. Decisões suas

1. **LGPD.** É a que a Fase 3 não pode mais empurrar. Ela **não bloqueia** esta fase enquanto a interface
   for local (P-8) — bloqueia o dia em que alguém rodar `--host 0.0.0.0`. O que o projeto precisa de você é
   a postura: busca full-text sobre `relator`, `interessados` e o corpo dos acórdãos, exposta a quem?
2. **O tamanho da janela do inteiro teor** (P-4, §7): 6.000 chars de cada lado é escolha minha, apoiada em
   §2.2 e em nada mais. Se ler jurisprudência exige mais contexto que isso, o número muda e é barato mudar.
3. **Elevar o limite de memória do WSL** — continua pendente desde a Fase 2, §14.1, e continua não sendo
   urgente.

---

## 13. Ordem de execução

Cinco etapas. A ordem é: **o que a pessoa vê primeiro se constrói primeiro**, e a medição fim a fim vem
depois de haver o que medir.

| # | Etapa | Verificável ao fim |
|---|---|---|
| 1 | O esqueleto servido: `web/`, a leitura única de parâmetros (P-2), a caixa de busca, a lista com a âncora de JUR07 e a paginação | `./teiu servir` e a busca funciona no navegador; teste comparando a saída HTML e a JSON sobre o mesmo corpus |
| 2 | O destaque (P-3) e a procedência (§6) | cobertura do destaque na tela igual à medida em §2.5; nenhum HTML do corpus escapa |
| 3 | O inteiro teor com janela (P-4), a rota de leitura e os acréscimos de §9 na API | abrir o pior caso do corpus (a seção de 2,1 MB) não baixa 2,1 MB; a API sem os parâmetros novos responde o de sempre |
| 4 | Os filtros na tela (P-6), o vocabulário, o caminho sem consulta, e a espera (P-9, P-10) | os sete filtros combinam na tela; a página funciona com JS desligado; `--aferir --html` dá o número fim a fim |
| 5 | A entrega: `--so-api`, `robots.txt`, README, a invariante nova de `./teiu verificar` | a fase fecha com o critério de pronto de §1 verificável comando a comando |

---

## 14. Testes

Os 281 da Fase 2 continuam. Acrescentam-se, na mesma disciplina — puro por padrão, banco só onde é
inevitável:

| Alvo | O que se prova |
|---|---|
| leitura de parâmetros (P-2) | a mesma query string produz os mesmos `Filtros` e a mesma paginação nos dois adaptadores; parâmetro inválido dá o mesmo erro nos dois |
| a interface e a API concordam | sobre o corpus sintético, os `chunk_id` da página HTML são os mesmos da página JSON, na mesma ordem. É o critério nº 6, e é o teste que impede P-2 de virar promessa |
| o destaque | marca o que o analisador casou e nada mais; HTML vindo do corpus é escapado; o trecho literal continua literal ao lado do destacado |
| a janela (P-4) | contém o trecho inteiro; nas bordas da seção não estoura nem devolve menos; `de_char`/`ate_char` fora dos limites são recortados, não erro |
| acréscimo compatível (§9) | sem os parâmetros novos, a resposta JSON é a da etapa 10 — campo a campo |
| a âncora com buraco (P-7) | acórdão sem `url_processo` não gera `href`; sem `data_sessao` não imprime data inventada |
| o vocabulário (P-6) | os valores vêm do corpus e não de uma lista escrita à mão; um valor novo no corpus aparece sem editar código |
| sem JavaScript (P-9) | as páginas de busca, filtro, paginação e leitura respondem a `GET` puro, sem cabeçalho de HTMX |

E uma invariante nova em `./teiu verificar`, na linhagem da nº 1 da etapa 10 — que é a única que executa em
vez de consultar:

19. **o que a tela mostra é o que o banco tem.** O destaque é a única coisa nesta plataforma que
    **reescreve** o texto do acórdão antes de mostrá-lo, e é o último lugar onde a invariante da Fase 1
    ainda podia quebrar sem ninguém ver.

> **A etapa 2 a implementou em duas metades, e não numa.** A versão escrita acima — três buscas de verdade
> pelo caminho da interface — repetiria as três buscas que a invariante nº 1 (etapa 10) já roda, dobrando
> a parte cara de `./teiu verificar` para conferir uma propriedade que não depende da busca. As duas
> metades que ficaram:
>
> * **no banco**, a checagem `destaque não altera o texto`: uma amostra de 2.000 chunks que casam com os
>   oito lexemas mais frequentes da versão ativa — vindos de `lexema_df`, não de uma lista escrita à mão,
>   que envelheceria com o corpus —, conferindo que tirar as marcas devolve `texto`. **1,41 s, zero
>   divergências**; trocar `HighlightAll` por `MaxFragments` faz ela acusar **200 de 200**, que é a prova
>   de que a checagem não é vazia;
> * **no Python**, o teste de que os pedaços de `partes_do_destaque` remontam o trecho literal, marca
>   aberta incluída.
>
> Amostra e não varredura, e a checagem não finge o contrário: o que pode quebrar aqui não é um chunk
> específico, é a **opção** passada ao `ts_headline` — e um defeito de opção aparece nos dois mil
> primeiros.

---

## 15. Resultados por etapa

*O que cada etapa de §13 mediu de fato, acrescentado conforme ela é executada. O "porquê" de cada decisão
fica em [DECISOES.md](DECISOES.md); aqui ficam os números.*

### Etapa 1 — O esqueleto servido ✅ *19/08/2026*

`./teiu servir` sobe a interface em `/` e a API nas rotas de sempre, no mesmo processo. Módulo
`src/teiu/web/` com `parametros`, `apresentacao`, `paginas`, os templates e uma folha de estilo.

**O que a etapa mudou na API, e é o que P-2 obriga:** a assinatura de `GET /busca` saiu de `api.py` e virou
`web.parametros.parametros_de_busca`, recebida por `Depends` pelas **duas** rotas. Enquanto os dezessete
nomes, defaults e limites estivessem escritos duas vezes, o critério de pronto nº 6 seria promessa. O teste
que o cobra compara a página HTML com a JSON **por offset**, e não por um `data-` escondido no HTML: o
atributo que só existe para o teste ler pode estar certo com a tela errada.

Contra o corpus real, `"sobrepreço em contrato de obra pública"`:

| | |
|---|---:|
| trechos recuperados | 377, em 186 acórdãos |
| página de 20, em HTML | **55 KB** |
| tempo da requisição | **5,5 s** |

Os 55 KB confirmam §2.1 com o markup incluído — 31 KB de texto viram 55 KB de página. Os 5,5 s são §2.6
outra vez, agora com FastAPI, Jinja2 e socket dentro da conta: eles não mudam a ordem de grandeza, o que
já era esperado desde a etapa 10 da Fase 2 (13 ms de framework).

**295 testes** (14 novos).

### Etapa 2 — O destaque ✅ *19/08/2026*

`ts_headline` com a `tsquery` da própria perna lexical, sobre o chunk, com `HighlightAll`. A API ganha
`destaque=1`; a interface liga sempre.

**`HighlightAll` não é detalhe de configuração — é o que torna o destaque compatível com JUR07.** O padrão
do `ts_headline` devolve **fragmentos** com elisão, e aí o texto na tela deixaria de ser
`secao.texto[char_inicio:char_fim]`: a âncora apontaria para um recorte que a página não mostra inteira.
Medido em 300 chunks: com `HighlightAll`, tirar as marcas devolve o literal em **300 de 300**.

Na busca `"sobrepreço em contrato de obra pública"` sobre o corpus real, **144 marcas em 20 trechos**, e a
distribuição delas é a razão de P-3 existir:

| marcado | ocorrências |
|---|---:|
| `sobrepreço` | 122 |
| `Sobrepreço` | 13 |
| `sobrepreços` | 8 |
| `Sobrepreços` | 1 |

**Vinte e duas dessas 144 marcas um destaque por substring não teria pego** — plural e maiúscula. O
destaque por substring não estaria só incompleto: ele estaria mentindo sobre o motivo do resultado, porque
o que casou foi o radical `sobreprec`, e é ele que a fusão ordenou.

Nesta consulta a cobertura foi de 20 em 20; a mediana de §2.5, sobre 40 consultas, é 75%. As duas coisas
convivem — a consulta acima tem um termo raro e específico, e é o caso fácil.

Uma decisão de implementação que vale registro: **nenhum HTML é montado em Python.**
`apresentacao.partes_do_destaque` devolve `(texto, casou)` e o template escapa cada pedaço pelo caminho
normal do Jinja2. Não há um `|safe` nesta interface. O sentinela do Postgres são STX e ETX — conferido:
zero ocorrências nos 1.224.449 chunks —, e não `<mark>`, porque um marcador feito de `<` e `>` seria
escapado junto com o texto e apareceria na tela.

**A invariante 19 entrou em duas metades** — ver a nota em §14. **300 testes** (5 novos).

### Etapa 3 — O inteiro teor em janela ✅ *19/08/2026*

`busca.secao` ganha `de_char`/`ate_char`, a interface ganha `/acordaos/{id}/ler` e
`/acordaos/{id}/ler/{secao}`, e a API ganha `/vocabulario`.

**O pior caso do corpus, medido pelas duas portas** — a seção de 2.151.868 caracteres com 1.639 trechos,
abrindo no último deles:

| | resposta |
|---|---:|
| a janela em torno do trecho | **9.542 B** |
| a mesma seção inteira, a pedido explícito | 2.217.723 B |

**232 vezes.** É o número de P-4, e ele é sobre a rede e o navegador: o Postgres entrega os 2,1 MB em 66 ms
e não se importa (§2.2).

**A etapa achou um segundo caso do mesmo erro, e este §10 da Fase 2 tinha escrito ao contrário.** Aquele §10
diz que mandar as fronteiras de todos os chunks junto "custa alguns inteiros". A frase está certa por chunk
e **errada por seção**: nesta, os 1.639 chunks pesavam **190 KB de JSON contra 41 KB de texto** — a estrutura
que descreve o documento virou cinco vezes o pedaço de documento que se pediu. Com a lista podada para a
janela, a mesma requisição sem parâmetro nenhum:

| | resposta |
|---|---:|
| antes da poda | 220.097 B |
| depois | **45.947 B** |

É o mesmo modo de falha que a etapa 8 da Fase 2 encontrou no `k` do RRF e a 9 no `iterative_scan`: uma
escolha certa no eixo em que foi medida, e nunca medida no eixo em que passou a doer.

**A recusa que a etapa acrescentou sem estar no plano.** `?chunk=` de um trecho que é de outra seção ou de
outro acórdão devolve **404**, e não a seção pedida aberta no começo. Abrir a página plausível esconderia o
erro — e uma página plausível com a âncora errada é o pior resultado que esta interface pode produzir. Pelo
mesmo motivo, centrar a janela passou a ser uma busca por chave primária (`busca.posicao_do_chunk`) em vez
de uma varredura da lista de chunks: 1.639 linhas para ler quatro inteiros seria o erro de escala que a
janela existe para corrigir.

**O vocabulário de P-6 confirma §2.7 no corpus servido** — TCU (102.303), 3 colegiados, 17 relatores, 36
tipos de processo, 8 seções, nenhum truncado. Custa **2,69 s** na primeira chamada e **1,7 ms** nas
seguintes: calculado uma vez e reusado, o que só é honesto porque o corpus está congelado
([D-026](DECISOES.md)). Preguiçoso e não na subida, pela mesma razão do modelo ausente na etapa 10 da Fase
2 — uma API que se recusa a existir porque a contagem de colegiados falhou transformaria um problema de
tela num problema de disponibilidade.

**307 testes** (7 novos).

### Etapa 4 — Os filtros, a listagem e a espera ✅ *19/08/2026*

O formulário de P-6 com o vocabulário de §2.7, o caminho sem consulta de §9 da Fase 2 na tela, o HTMX de
P-9 nos dois lugares em que ele paga, e `./teiu servir --aferir --url … --html`.

**A medição errou primeiro, e o erro é o achado da etapa.** A primeira versão de `--html` rodava a rodada
de JSON inteira e depois a de HTML, sobre as mesmas 33 consultas. O resultado foi limpo, consistente e
errado — **o HTML apareceu mais rápido que o JSON em quatro dos cinco cenários, até 2×**:

| cenário | JSON p50 | HTML p50 |
|---|---:|---:|
| colegiado num ano | 1,185 s | **0,598 s** |
| só o VOTO | 0,932 s | **0,437 s** |

Renderizar não pode ser mais barato do que não renderizar. O que a segunda rodada media era o
`shared_buffers` cheio pelas páginas que a primeira acabara de trazer — o mesmo piso de ruído que a etapa 9
da Fase 2 mediu ao ver duas execuções idênticas variarem 2,9×. O remédio é o mesmo: **alternar a ordem
consulta a consulta**, para que os dois modos vejam a mesma mistura de frio e quente. `medir_par_por_http`
faz isso, e a função sequencial foi **apagada** em vez de mantida ao lado — duas medições parecidas, uma
confundida, é convite a citar a errada.

**Com a ordem alternada, o número que o critério de pronto nº 5 pede:**

| cenário | JSON p50 | HTML p50 | JSON | HTML |
|---|---:|---:|---:|---:|
| sem filtro | 1,300 s | 1,151 s | 46,4 KB | **68,5 KB** |
| sem filtro · página 5 | 1,297 s | 1,175 s | 44,6 KB | 68,0 KB |
| colegiado num ano | 0,373 s | 0,358 s | 45,9 KB | 68,3 KB |
| relator num ano | 0,525 s | 0,507 s | 27,1 KB | 44,6 KB |
| só o VOTO | 0,278 s | 0,276 s | 45,5 KB | 68,1 KB |

**A interface não custa mais que a API — e a afirmação é um limite superior, não um empate medido.** A
página saiu entre 2 e 149 ms **mais rápida** que o JSON da mesma consulta nos cinco cenários, o que
continua sendo impossível como fato e informativo como cota: o render mais o `ts_headline` custam menos do
que esta medição consegue resolver, num p50 cuja própria dispersão é de segundos. O que **é** mensurável é
o tamanho: a página pesa **68 KB contra 46 KB** de JSON pelos mesmos 20 resultados — 48% mais bytes.

**Os números absolutos desta tabela são otimistas, e é preciso dizer.** Ela rodou logo depois da rodada
confundida, sobre as mesmas consultas, com o banco quente: "sem filtro" dá 1,30 s aqui contra 3,37 s na
rodada anterior e 3,46 s de p50 em §2.6. **O número honesto para "quanto uma pessoa espera" continua sendo
o de §2.6** — p50 de 3,46 s, p95 de 7,70 s. O que esta tabela mede é a *diferença* entre os dois modos, e
para isso ela é a rodada boa.

**Todos os cinco cenários continuam acima do orçamento de 300 ms de P-5**, nas duas portas. A fase não
conserta isso, e é por isso que P-10 existe: a tela diz o que está fazendo, diz quanto costuma levar, e põe
o tempo de cada perna no rodapé de toda busca.

**O caminho sem consulta, no corpus real:** Plenário a partir de 2026-01-01 devolve **2.121 acórdãos em
0,49 s**, com o keyset de §9 no botão "próximos 20". É o único caminho da plataforma cuja paginação é
estável sobre o corpus inteiro.

**312 testes** (5 novos), mais 2 em `tests/test_latencia.py` — que provam a alternância, porque ela é a
correção de um erro real e um teste dela não precisa de servidor.

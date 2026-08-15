# Registro de Decisões

Decisões de projeto com o porquê e a consequência. Ordem cronológica, numeração estável — uma decisão
revogada é marcada como tal, nunca apagada nem renumerada.

Status: **vigente** · **superada** (substituída por outra decisão) · **provisória** (deliberadamente
adotada para destravar, com revisão marcada).

---

## D-001 — Recorte temporal de 2022 em diante · vigente

**Contexto.** O corpus completo de acórdãos do TCU tem 7,36 GB (1992–2026). O documento original do
projeto estimava "10k+ acórdãos"; a medição do manifesto mostrou uma ordem de grandeza a mais.

**Decisão.** A V1 indexa de 2022 em diante — cinco arquivos anuais, ~1,84 GB brutos.

**Por quê.** Volume suficiente para JUR15 ter lastro e para a busca ser útil, sem comprometer máquina nem
orçamento de contextualização em algo que ainda não foi validado.

**Consequência.** Ampliar depois é rodar a ingestão em mais arquivos do manifesto. O schema não distingue
recorte; é parâmetro de configuração (`TEIU_ANO_INICIAL`).

---

## D-002 — Prefixo contextual determinístico em vez de LLM · provisória

**Contexto.** Contextual Retrieval prefixa cada chunk com contexto gerado por LLM. Aplicado ao recorte de
2022+, custaria ~US$ 450.

**Decisão.** A V1 monta o prefixo por template a partir dos metadados do próprio CSV (acórdão, colegiado,
relator, data, processo, tipo, assunto, seção). Sem LLM na ingestão.

**Por quê.** Este corpus é atipicamente bem servido pela alternativa determinística: o TCU já entrega
estruturado quase tudo que o LLM geraria. O que se perde é o resumo do argumento local — não a referência
de origem, que é o principal ganho da técnica.

**Consequência.** Custo externo da ingestão vai a zero. O upgrade fica condicionado à evidência da métrica
da Fase 2, não à intuição.

**Revisão.** Ao fim da Fase 2, contra o conjunto de avaliação de D-011.

---

## D-003 — Embedding com modelo aberto rodando local · vigente

**Contexto.** Embeddings via API custam ~US$ 9 no recorte — irrelevante. Mas o modelo da consulta precisa
ser o mesmo da ingestão, o que colocaria uma chamada de rede no caminho quente de toda busca.

**Decisão.** Modelo aberto multilíngue rodando local, em CPU.

**Por quê.** Embedding é um forward pass único, não geração autorregressiva: viável em CPU, ao contrário de
contextualização por LLM. Elimina dependência de rede na busca e o custo por consulta.

**Consequência.** Risco de qualidade inferior em português jurídico. Mitigado por D-011 (medição) e por
D-004 (troca isolada). É o único ponto do plano cuja reversão é cara.

---

## D-004 — Embeddings em tabela separada dos chunks · vigente

**Decisão.** `chunk_embeddings (chunk_id, modelo, embedding)` em vez de uma coluna `embedding` na tabela de
chunks.

**Por quê.** Resposta direta ao risco de D-003. Trocar de modelo vira inserir linhas com outro valor de
`modelo` e criar um índice parcial — sem migrar dados, sem reprocessar texto, e permitindo rodar dois
modelos em paralelo para comparar.

**Consequência.** Um JOIN a mais na busca. A dimensão do vetor continua presa ao tipo da coluna: modelo de
dimensão diferente exige uma segunda tabela — que é justamente por isso que esta é pequena e isolada.

---

## D-005 — `Accept-Encoding: identity` ao buscar o manifesto · vigente

**Contexto.** Durante a Fase 0, `curl` e `httpx` receberam **manifestos diferentes** da mesma URL: status
200 nos dois casos, corpo bem-formado nos dois, mas `last-modified` com sete dias de diferença e tamanhos
de arquivo divergentes. O CDN do TCU mantém variantes de cache separadas por codificação, e a variante
comprimida estava servindo uma versão de uma semana antes.

**Decisão.** A requisição do manifesto envia `Accept-Encoding: identity` explicitamente, e o
`last-modified` é registrado no log.

**Por quê.** Sem isso, o cron diário da Fase 1 leria silenciosamente um manifesto velho e concluiria que
nada mudou. Falha sem sintoma — o pior tipo.

**Consequência.** O manifesto trafega sem compressão (6 KB, irrelevante). Os arquivos de dados **não** têm
esse problema — mesmo ETag e mesmo tamanho nas duas variantes, verificado — então a precaução vale só para
o manifesto.

---

## D-006 — Manifesto CSV como único ponto de entrada da ingestão · vigente

**Decisão.** A ingestão lê `arquivos/jurisprudencia-arquivos.csv` e baixa apenas o que está listado ali.
Nunca raspa o HTML da página nem varre o site.

**Por quê.** Duas razões independentes. Técnica: as URLs não existem no HTML — são variáveis de template
(`{{acordao.arquivo}}`) preenchidas por JavaScript. De conformidade: o `robots.txt` de `sites.tcu.gov.br`
bloqueia explicitamente crawlers de IA, e baixar arquivos publicados do programa de dados abertos é uso
pretendido, enquanto varrer o site não seria.

**Consequência.** Se o TCU mudar o formato do manifesto, a ingestão falha alto — o parser valida o
cabeçalho e recusa layout inesperado, em vez de degradar em silêncio.

---

## D-007 — Sem API do TCU; download em massa é o canal · vigente

**Contexto.** O documento original afirmava "API REST aberta". A inspeção do bundle da aplicação de
pesquisa mostrou endpoints `./api/token-jwt/*`, autenticados.

**Decisão.** Não construir nada sobre `pesquisa.apps.tcu.gov.br`. O canal é o download em massa.

**Consequência.** A latência de atualização é a do ciclo do TCU (indícios de diário), não tempo real.

---

## D-008 — Âncora de citação por processo, não por acórdão · vigente

**Contexto.** JUR07 exige link ao documento oficial, e o CSV não traz campo de URL.

**Decisão.** Armazenar `url_processo` derivada como `https://contas.tcu.gov.br/juris/SvlProcesso?num={PROC}`
— o padrão que a própria aplicação do TCU emite.

**Por quê.** É a URL canônica do tribunal e absorve mudanças futuras de rota da aplicação (hoje redireciona
para uma rota de fragmento no Angular).

**Consequência.** A granularidade é o processo, não o acórdão. A rastreabilidade completa não depende
disso: guardamos o inteiro teor, então a âncora é o trecho literal com offsets somado aos metadados; o link
é conveniência de verificação, não a prova.

---

## D-009 — Dependências em `vendor/` em vez de virtualenv · superada por [D-017](#d-017)

**Contexto.** A máquina não tem `python3-venv` e instalar exigiria `sudo`.

**Decisão.** `pip3 install --target vendor` e um wrapper `./teiu` que ajusta o `PYTHONPATH`.

**Por quê.** Não alterar o sistema do usuário sem pedir. Fica inteiramente contido no projeto e some com
`rm -rf vendor`.

**Revisão.** Trocar por virtualenv assim que `python3.10-venv` estiver instalado. Nada no código depende
dessa escolha — só o wrapper. *Feita em 15/08/2026: ver D-017.*

---

## D-010 — Postgres na porta 5434 · vigente

A máquina já roda dois containers Postgres de outro projeto, em 5432 e 5433.

---

## D-011 — Jurisprudência Selecionada como conjunto de avaliação · vigente

**Decisão.** Usar a base *Jurisprudência Selecionada* do TCU como conjunto de avaliação de recuperação:
`ENUNCIADO` é a consulta, `NUMACORDAO`/`ANOACORDAO` é o documento correto, `EXCERTO` é o trecho esperado.

**Por quê.** São ~111 MB de pares consulta→documento produzidos editorialmente pelo próprio tribunal. Dá
recall@k e MRR automáticos, sem rotulagem manual.

**Consequência.** As decisões de chunking, prefixo (D-002) e modelo de embedding (D-003) passam a ser
resolvidas por medição em vez de opinião. Também serve de semente e gabarito para JUR05/JUR08 na Fase 4.

---

## D-012 — Idempotência por arquivo na Fase 0 · provisória

**Decisão.** Carregar um arquivo apaga primeiro os acórdãos daquele `arquivo_origem` e recarrega tudo.

**Por quê.** Simples e correto. Reprocessar um ano custa minutos.

**Revisão.** Fase 1, quando o cron diário passar a rodar sobre os cinco anos: aí vale carga incremental por
`hash_conteudo`, que já é gravado.

---

## D-013 — Filtrar acórdãos sigilosos na ingestão · vigente

O campo `SITUACAO` marca sigilosos. São descartados na entrada, não na consulta, e a contagem é reportada
na medição — o dado não entra no banco.

---

## D-014 — `VISAOGERAL` não é fonte citável · vigente

O campo é gerado por IA, com aviso do próprio TCU. Usá-lo como fundamento de uma tese contradiz a premissa
central do produto. Na prática o arquivo principal nem o traz (são 33 colunas, sem ele) — as visões gerais
são download separado, que a V1 não consome.

---

## D-015 — Identificação própria nas requisições ao TCU · vigente

As requisições usam um `User-Agent` que identifica o projeto, e a ingestão toca apenas as URLs do
manifesto. O `robots.txt` de `sites.tcu.gov.br` bloqueia crawlers de IA nomeadamente; a regra geral permite
`/dados-abertos/`, mas o sinal do tribunal é claro e a postura é não ambígua.

---

## D-016 — `sumario` duplicado em `acordaos` e em `acordao_secoes` · vigente

O sumário é gravado como coluna do acórdão (exibição e metadados) e também como seção (para participar do
chunking e da busca em pé de igualdade com as demais). É um parágrafo — a duplicação é barata e evita um
JOIN em toda listagem de resultado.

---

## D-017 — Virtualenv em `.venv` · vigente

**Contexto.** D-009 pôs as dependências em `vendor/` porque a máquina não tinha `python3-venv` e instalá-lo
exigiria `sudo`. O pacote foi instalado em 15/08/2026, cumprindo a revisão prevista naquela decisão.

**Decisão.** `python3 -m venv .venv`, dependências via `.venv/bin/pip install -r requirements.txt`. O
wrapper `./teiu` chama `.venv/bin/python` diretamente e mantém apenas `src/` no `PYTHONPATH`.

**Por quê.** É a forma padrão em Python, e o isolamento é real: `--target vendor` só funcionava porque o
`PYTHONPATH` colocava o diretório na frente, sem separar o interpretador nem travar as versões instaladas.

**Consequência.** `vendor/` fica obsoleto e pode ser removido (`rm -rf vendor`) — já estava fora do
versionamento, como `.venv/`. Não é preciso ativar o virtualenv: o wrapper aponta para o interpretador. Se
`.venv` não existir, `./teiu` falha com a instrução de criá-lo em vez de cair no Python do sistema.

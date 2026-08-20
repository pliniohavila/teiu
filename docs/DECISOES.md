# Registro de Decisões

Decisões de produto e arquitetura com o porquê, a consequência e o que foi descartado no caminho. Este
arquivo é **append-only**: ordem cronológica, numeração estável, entradas novas no fim. Uma decisão
revogada é marcada como tal — nunca apagada, reescrita nem renumerada.

Diferente de [STATUS.md](STATUS.md), que é snapshot do momento e vive sendo sobrescrito, aqui nada se
perde. As regras completas de escrita estão em [CLAUDE.md](../CLAUDE.md); a de rotação por tamanho vale a
partir de ~1500 linhas.

Status: **vigente** · **superada** (substituída por outra decisão) · **provisória** (deliberadamente
adotada para destravar, com revisão marcada).

A partir de [D-027](#d-027), o cabeçalho traz data e hora. As entradas anteriores não foram reescritas para
ganhá-la — a data delas é a do commit que as introduziu.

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

## D-012 — Idempotência por arquivo na Fase 0 · superada por [D-022](#d-022)

**Decisão.** Carregar um arquivo apaga primeiro os acórdãos daquele `arquivo_origem` e recarrega tudo.

**Por quê.** Simples e correto. Reprocessar um ano custa minutos.

**Revisão.** Fase 1, quando o cron diário passar a rodar sobre os cinco anos: aí vale carga incremental por
`hash_conteudo`, que já é gravado. *Feita em 15/08/2026: ver D-022.*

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

---

## D-018 — Chunking é transformação banco→banco, versionada · vigente

**Contexto.** O plano original tratava o chunking como etapa do parsing do CSV. Até a Fase 2 fechar a
avaliação de [D-011](#d-011), rechunkar é a operação que mais vai se repetir.

**Decisão.** `./teiu chunkar` lê `acordao_secoes` e escreve `acordao_chunks`, marcado com
`versao_pipeline`. Não é etapa da ingestão. A chave única é `(secao_id, versao_pipeline, sequencia)`.

**Por quê.** Acoplado ao parsing, cada tentativa de chunking custaria baixar e reprocessar 1,97 GB;
desacoplado, custa uma varredura de tabela — **123 segundos para o ano de 2024, medido**. E como a versão
entra na chave, duas estratégias podem coexistir no mesmo banco e ser comparadas contra o mesmo conjunto de
avaliação, simetricamente ao que [D-004](#d-004) faz com modelos de embedding.

**Consequência.** O espaço dobra enquanto duas versões convivem; a perdedora sai com um `DELETE` por
versão. O rótulo da versão é derivado dos parâmetros (`c1-a1800-s1`), então mudar o alvo já escreve numa
versão nova sem risco de misturar.

---

## D-019 — Empacotamento por parágrafo, alvo de 1.800 caracteres · provisória

**Contexto.** Medição da distribuição de parágrafos em `RELATORIO`/`VOTO`: mediana de 115 caracteres, p90
de 483, p99 de 900, e apenas **0,07%** acima de 1.800.

**Decisão.** A fronteira do chunk é o parágrafo. Alvo 1.800 caracteres, mínimo 250, máximo 2.600,
sobreposição de um parágrafo. Parágrafo que estoura o máximo desce por níveis: quebra de linha, fim de
sentença (com exceções de abreviatura jurídica), e por último corte duro em fronteira de espaço.

Quando o chunk empacotado fica abaixo do mínimo e ainda há blocos, **o alvo cede e o bloco seguinte
entra**, até o teto. É o caso do título curto antes do argumento longo.

**Por quê.** Com essa distribuição, praticamente toda fronteira de chunk cai em fronteira de parágrafo — o
corte no meio da frase deixa de ser regra e vira exceção medida. O caminho de corte duro existe porque as
30 maiores seções contêm 26 parágrafos acima de 2.600 caracteres, o maior com **80.612**: são tabelas
achatadas pela limpeza de HTML.

A absorção para a frente entrou depois da primeira carga completa, ao medir chunks abaixo do mínimo. A
primeira leitura do número — 2,7% do corpus — estava errada, e a correção importa: **2,5 pontos daqueles
2,7 eram seções inteiras que cabem num chunk só** (sumário de 28 caracteres, quórum), que devem mesmo ser
curtas. O defeito de verdade, chunk curto *dentro* de uma seção maior, era **0,16%**; com a absorção caiu
para **0,01%**, medido sobre 4.000 seções multi-chunk reais.

**Consequência.** **1.224.449 chunks no recorte**, medido — contra a projeção de ~0,9 milhão, que ignorava
sobreposição e folga de empacotamento. É esse número que dimensiona o tempo de embedding e o índice HNSW da
Fase 2. Mediana de 1.593 caracteres, média de 1.460. O rótulo da versão passou de `c1` para `c2` quando a
regra de empacotamento mudou; `c1` foi descartada em vez de mantida para comparação, porque tinha defeito
conhecido e nada a comparar.

**Revisão.** Ao fim da Fase 2, contra o conjunto de avaliação de [D-011](#d-011). O alvo é a decisão desta
fase com maior efeito a jusante e a única que não pode ser resolvida dentro dela.

---

## D-020 — O chunk é uma fatia, não uma remontagem · vigente

**Decisão.** `chunk.texto` é definido como `secao.texto[char_inicio:char_fim]`. O chunker calcula
fronteiras; o texto sai de uma fatia. Nunca da concatenação dos parágrafos que couberam.

**Por quê.** É o que faz a invariante de JUR07 valer por construção em vez de por esperança. Remontar
introduziria a chance de o texto exibido não ser exatamente o texto do documento — e a rastreabilidade
seria decorativa. `./teiu verificar` confere a invariante em varredura completa: **261.858 chunks,
zero divergências, 48 segundos**.

**Consequência.** O texto do chunk fica duplicado em relação à seção, ~2 GB no recorte. A alternativa —
guardar só offsets e materializar por `substr()` — foi descartada porque a coluna `tsv` gerada precisa do
texto na própria linha, e porque `substr` sobre seção TOASTed descomprime o valor inteiro. Mesmo raciocínio
de [D-016](#d-016).

---

## D-021 — `tsvector` com peso: prefixo `B`, corpo `A` · vigente

**Contexto.** O plano indexava `prefixo || ' ' || texto` sem distinção.

**Decisão.** `setweight(to_tsvector('pt_unaccent', prefixo_contextual), 'B') ||
setweight(to_tsvector('pt_unaccent', texto), 'A')`, como coluna gerada.

**Por quê.** Sem peso, cada um dos ~15 chunks de um acórdão carrega "Plenário", o nome do relator e o
número do processo com a mesma força do argumento — e uma consulta por relator competiria com o conteúdo.
Com peso, o prefixo continua buscável, que é o que JUR04 quer, sem dominar o ranqueamento.

**Consequência.** A Fase 2 herda um vetor pronto para `ts_rank_cd` com pesos por posição. Verificado em
pg16: a expressão é aceita como `GENERATED ALWAYS ... STORED`, e `ts_rank_cd` devolve 1,0 para acerto no
corpo contra 0,5 para acerto no prefixo.

---

## D-022 — Carga incremental por `hash_conteudo` · vigente

**Contexto.** Revisão prevista em [D-012](#d-012).

**Decisão.** O diff é por registro. Chave ausente do banco insere; `hash_conteudo` igual não toca em nada;
diferente apaga e reinsere; chave que sumiu do CSV é removida. `criado_em` é preservado no registro
alterado — passa a significar "quando vimos pela primeira vez".

**Por quê.** O motivo não existia na Fase 0 e existe agora: a partir da Fase 2, apagar um acórdão cascateia
para seus chunks e para seus embeddings. Recarregar 2022 porque um acórdão foi retificado jogaria fora
horas de CPU de 20 mil acórdãos intactos.

**Consequência.** Um registro intacto não recebe nem `UPDATE` de `atualizado_em`. Há dois curto-circuitos
antes do diff: ETag igual ao da última carga não baixa, e sha256 do arquivo igual não abre o CSV. Acórdão
que passa a sigiloso não entra em `vistos` e é removido pela reconciliação — o filtro de [D-013](#d-013)
passou a valer também para quem já estava dentro.

---

## D-023 — O ETag do TCU não é sinal de mudança de conteúdo · vigente

**Contexto.** Ao desenhar o cron, medi os cabeçalhos dos cinco arquivos do recorte. Todos foram
republicados **na mesma janela de 28 segundos** (14/08/2026, 18:09:44 a 18:10:12), com ETag e
`last-modified` novos. O conteúdo, porém, era o mesmo: `content-length` idêntico ao do arquivo local e
sha256 do último MB — obtido por `Range`, que o CDN aceita — igual ao nosso.

**Decisão.** O gatilho de download é `content-length` divergente, mais uma varredura completa a cada 7
dias. Ano corrente e anterior são baixados sempre. ETag igual ao da última carga é usado só na direção
segura: garante que não mudou, e pula.

**Por quê.** É republicação em bloco da base inteira, não edição de um ano. `If-None-Match` funciona
(devolve 304 corretamente), mas expira todo dia — um cron que confiasse nele baixaria 1,97 GB por dia e
concluiria "tudo mudou", quando a detecção precisa acontecer no nível do registro de qualquer forma.

**Consequência.** Risco residual assumido: edição em ano antigo que preserve o tamanho exato do arquivo
passa despercebida por até uma semana. Fechar essa janela custaria ~60 GB/mês contra um CDN público.

---

## D-024 — Execução única por advisory lock · vigente

**Decisão.** `construir`, `ingerir` e `atualizar` tomam `pg_try_advisory_lock` antes de escrever. Quem não
conseguir sai com aviso, sem tocar no banco.

**Por quê.** O cron diário vai encavalar no dia da varredura completa, que é a execução longa.

**Consequência.** Trava no Postgres e não em arquivo, por duas razões: o banco já é dependência
obrigatória, e a trava morre sozinha se o processo cair — arquivo de lock órfão exigiria intervenção.

---

## D-025 — A lista de trabalho do chunking é fechada antes da primeira escrita · vigente

**Contexto.** `chunkar` selecionava as seções pendentes com uma anti-junção (`NOT EXISTS` contra
`acordao_chunks`) e consumia o resultado por cursor de servidor enquanto escrevia na mesma tabela por outra
conexão. Funcionou a 1.861 chunks/s na primeira carga. Depois de um `TRUNCATE`, a mesma consulta caiu para
**181 chunks/s** — dez vezes mais lenta, sem que nada no algoritmo tivesse mudado.

**Causa.** Com a tabela recém-truncada, a estatística dizia zero linhas e o planner passou a escolher
nested loop com sondagem por índice em vez de anti-junção por hash. Cada sondagem ficava mais cara à medida
que a tabela crescia por baixo, e as linhas recém-inseridas — invisíveis ao snapshot do cursor — ainda
exigiam visita ao heap para checar visibilidade. O tempo de leitura passou a depender do quanto já havia
sido escrito.

**Decisão.** `secoes_pendentes()` roda uma vez e devolve a lista de IDs **antes** de qualquer escrita. O
laço depois busca as seções por lotes de 100 IDs.

**Por quê.** Tirar o planner da jogada em vez de tentar convencê-lo. `enable_nestloop = off` ou um `ANALYZE`
prévio consertariam este caso e deixariam a fragilidade no lugar: o desenho anterior fazia a leitura
depender do estado da escrita, e isso não é uma questão de estatística.

**Consequência.** Uma conexão em vez de duas, sem cursor de servidor. A velocidade voltou a 1.992–2.191
chunks/s e agora independe de a tabela estar vazia ou cheia. A lista de IDs do recorte inteiro ocupa poucos
MB. Se o processo cair no meio, a próxima execução recalcula a lista — continua retomável.

---

## D-026 — Atualização diária suspensa; corpus congelado em 14/08/2026 · provisória

**Contexto.** `./teiu atualizar` está implementado e verificado nos dois modos — varredura completa e
incremental por ETag ([D-023](#d-023)). Falta apenas agendá-lo.

**Decisão.** Não instalar a linha no `crontab`. O trabalho segue sobre o corpus já baixado, que corresponde
à publicação do TCU de **14/08/2026**.

**Por quê.** Nada nas fases 2 a 5 depende de corpus fresco: busca híbrida, avaliação de recuperação, linhas
de entendimento e validação de tese medem-se igualmente bem sobre um recorte estável. E um corpus que não
se move é melhor base de comparação enquanto a Fase 2 estiver ajustando chunking e modelo de embedding
contra o conjunto de avaliação de [D-011](#d-011) — atualização no meio da medição introduziria variação
que não é do que se quer medir.

**Consequência.** O recorte envelhece a partir de 14/08/2026, e o ano de 2026 é o que mais sofre: estava em
11.096 acórdãos, contra 18.577 em 2025 e 21.654 em 2024, porque o ano está em curso. Qualquer afirmação
sobre "jurisprudência recente" carrega essa data de corte até a decisão ser revista.

Nada além do agendamento fica pendente: `./teiu atualizar` continua disponível para execução manual, e a
primeira execução após a retomada recupera tudo que foi publicado no intervalo — é diff por registro
([D-022](#d-022)), não janela de tempo. Os CSVs em `dados/` devem ser preservados: são eles que permitem
reconstruir o banco do zero sem rebaixar 1,97 GB.

**Revisão.** Quando a Fase 2 fechar a avaliação, ou antes disso se alguma decisão passar a depender de
acórdão publicado depois de agosto de 2026.

---

## D-027 — 2026-08-15 12:56 — Convenções de documentação: `STATUS.md` snapshot, `DECISOES.md` append-only · vigente

**Contexto.** O projeto acumulou seis documentos em `docs/` sem regra explícita de quem escreve o quê,
quando e em que formato. `STATUS.md` vinha misturando snapshot do momento com detalhe de fase concluída —
duplicando tabelas de medição que já viviam em `plano-fase-1.md` §14 — e não havia instrução alguma para o
Claude Code sobre onde ler o estado nem sobre registrar decisões sem que o usuário peça.

**Decisão.** Adotar as convenções descritas em [CLAUDE.md](../CLAUDE.md), na raiz do repositório:
`STATUS.md` é snapshot sobrescrito, com histórico curto e rolante de levas (`## Onde parou`, seguida de
`## Onde parou (leva anterior, ...)`), mais `## Próxima tarefa` e `## Pendências abertas`; `DECISOES.md` é
append-only, e toda decisão de produto ou arquitetura tomada durante uma tarefa entra aqui antes de a
tarefa fechar, **mesmo sem pedido explícito**. Pendência resolvida é riscada com a data, não apagada. Datas
e horas em horário de Brasília (UTC−3), lidas do ambiente na hora de escrever.

**Por quê.** Separa o que envelhece do que não envelhece. Estado corrente tem prazo de validade e deve ser
sobrescrito; decisão tem valor justamente por não ser reescrita — é o que permite responder "por que isto
está assim" um ano depois sem depender da memória de ninguém. É a mesma disciplina que o produto exige do
corpus: rastreabilidade de origem em vez de afirmação sem lastro.

**Um desvio deliberado da convenção proposta.** Ela pedia entradas novas **no topo** do arquivo, com
cabeçalho `## AAAA-MM-DD HH:MM — título`. Aqui elas continuam no **fim**, em ordem cronológica crescente e
numeradas `D-NNN`, com a data e a hora acrescentadas ao cabeçalho. Motivo: o número é o identificador
citado em comentários de código, mensagens de commit, `README.md`, `STATUS.md` e nos planos de fase — hoje
são 26 entradas com dezenas de referências cruzadas, incluindo cadeias de supersedência (D-009→D-017,
D-012→D-022). Inverter a ordem manteria os números, mas a ordem de leitura deixaria de bater com a ordem de
dependência entre decisões, que é como elas foram escritas e são lidas. O ganho da convenção — achar o
recente rápido — já vem do número mais alto ser o mais novo.

**Consequência.** O formato do cabeçalho fica misto: D-001 a D-026 sem hora, D-027 em diante com hora.
É o preço de não reescrever entrada antiga, que é a regra que dá valor ao arquivo. `STATUS.md` encolheu de
150 para 85 linhas: as tabelas de medição da Fase 1 saíram de lá e ficaram só em `plano-fase-1.md`, sem
perda de informação.

---

## D-028 — 2026-08-16 20:25 — Jurisprudência Selecionada no banco, com procedência · vigente

Implementa **P-9** de [plano-fase-2.md](plano-fase-2.md) (etapa 1 da Fase 2). O plano previa que esta
entrada fosse D-036: a pré-alocação de D-028 a D-038 na ordem P-1…P-11 não sobrevive à ordem de execução
de §15, que roda P-9 primeiro e P-1 por último. O número passa a ser atribuído no registro, e o preâmbulo
de §3 do plano foi corrigido para dizer isso.

**Contexto.** [D-011](#d-011) elegeu a base *Jurisprudência Selecionada* do TCU como conjunto de avaliação
de recuperação. Faltava decidir se ela seria lida do CSV a cada avaliação ou carregada no banco, e com que
esquema — o CSV tem 21 colunas, contra as 33 do acórdão, e 111,58 MB dominados pelo `EXCERTO`.

**Decisão.** Tabela `jurisprudencia_selecionada`, carregada por `./teiu avaliacao carregar` pelo mesmo
caminho de manifesto → download com cache → sha256 → registro em `ingestao_arquivos` da Fase 1, com o diff
por registro de [D-022](#d-022). O casamento com o corpus é a tripla `(num_acordao, ano_acordao,
colegiado)`, gravada em `acordao_id`. Migração [`004_busca.sql`](../migrations/004_busca.sql).

**Por quê.** O gabarito precisa ser tão congelado quanto o corpus de [D-026](#d-026): comparar a rodada de
terça com a de quinta exige que ele não tenha mudado no meio, e é o sha256 mais a data de download —
gravados, e obrigatórios no cabeçalho de todo relatório de avaliação (§11) — que sustentam essa
afirmação. O diff por registro não é economia de tempo aqui, é preservação do gold de trecho: a tabela
`avaliacao_gold` cascateia da tese, e recarregar as 17.754 porque uma foi reescrita jogaria fora a
localização de todas as outras.

**Três desvios do esquema proposto em §4 do plano**, todos por contato com o dado ou com o esquema da
Fase 1:

1. **`paradigmatico` é `text`, não `boolean`.** O campo do TCU não é uma marca: vem vazio na maioria e
   traz uma categoria quando preenchido — no recorte 2022+, `CONSULTA` (114), `ENTENDIMENTO` (32),
   `OUTROS` (6), `SUMULA` (5), `INCIDENTE` (1). Um booleano perderia qual dos cinco, e "é paradigmática"
   continua exprimível por `paradigmatico IS NOT NULL`. Os 158 de §2.1 são a soma dessas categorias.
2. **A tabela ganhou `arquivo_origem`, com a mesma chave estrangeira que `acordaos` tem.** A reconciliação
   apaga o que sumiu do CSV; sem escopo por arquivo, o alcance dela seria a tabela inteira, e um arquivo
   truncado levaria o gabarito junto. Também é o que permite testar a carga contra o banco de
   desenvolvimento sem tocar nas 17.754 teses reais.
3. **O curto-circuito por sha256 exige que o conteúdo esteja no banco.** O registro `concluido` em
   `ingestao_arquivos` sozinho fazia o comando pular uma carga necessária quando a tabela tinha sido
   recriada por migração — medido, e não hipotético. O arquivo só continua `concluido` enquanto houver
   tese dele na tabela.

**Consequência.** Os números de §2.1 estão confirmados na varredura completa, não mais por sondagem:
**17.754 teses no banco, 2.423 no recorte 2022+, 2.169 acórdãos distintos, 100% casados** — zero teses sem
par, zero descartes por texto vazio, zero registros malformados. O viés continua onde estava: o Plenário
tem 49,9% das teses do recorte e 13,1% dos acórdãos, e §11 obriga a repetir isso em todo relatório. A
data de download cai para o `mtime` do arquivo em cache quando o download foi servido do disco, dizendo no
relatório que a origem é essa — a Fase 1 só grava cabeçalhos do GET que escreveu os bytes ([D-005](#d-005)).

Confirmado de passagem, e é notícia ruim para a Fase 5: **nenhuma das 2.423 teses do recorte tem
`NUMSUMULA`** (230 no arquivo inteiro, todas anteriores a 2022). Cinco delas trazem `PARADIGMATICO =
'SUMULA'`, o que é pista, não vínculo. A âncora de `consolidado` terá de vir do arquivo de súmulas.

---

## D-029 — 2026-08-16 20:52 — Gold de trecho por sondas literais, em offsets de seção · vigente

Implementa **P-8** de [plano-fase-2.md](plano-fase-2.md) (etapa 2 da Fase 2). Módulo
[`src/teiu/gold.py`](../src/teiu/gold.py), comando `./teiu avaliacao gold`.

**Contexto.** O gabarito de [D-011](#d-011) casa uma consulta (`ENUNCIADO`) com um acórdão, e isso mede se
a busca acha o *documento* certo. Não mede se o chunking é bom — a pergunta que [D-019](#d-019) deixou
aberta desde a Fase 1. Para medi-la é preciso saber **onde**, dentro do acórdão, está o trecho que o TCU
selecionou. O `EXCERTO` não serve como âncora direta: §2.2 do plano mediu que ele é montagem editorial —
rótulos, elisões, trechos costurados —, e nenhum dos 300 excertos sondados era fatia contígua do inteiro
teor.

**Decisão.** Quatro sondas literais de 80 caracteres por excerto, a 20%, 40%, 60% e 80% do texto limpo,
procuradas caractere a caractere no texto das seções do acórdão casado. Cada ocorrência vira uma faixa em
`avaliacao_gold`, gravada como **offset de seção** — `(tese_id, secao_id, char_inicio, char_fim, sondas)`.
A localização é função pura sobre texto, testável sem banco; a varredura completa custa 3,7 s, então não
há estado incremental: o comando recalcula tudo e reescreve a tabela numa transação só.

**Por quê offset de seção, e não id de chunk.** É a propriedade que faz o gold servir para o que ele
existe: rechunkar o corpus com outro alvo não invalida uma linha de `avaliacao_gold`. Se o gold apontasse
chunks, ele mudaria junto com a coisa que deveria julgar, e a etapa 8 — que rechunka com alvo menor para
responder [D-019](#d-019) — não teria régua fixa contra a qual comparar.

**Três regras que a medição decidiu, e que o plano não tinha:**

1. **Toda ocorrência vira gold, inclusive a ambígua.** 14,5% das sondas que casam, casam em mais de um
   ponto do acórdão, e **90% dessas são o mesmo trecho aparecendo no `RELATORIO` *e* no `VOTO`** — o padrão
   do TCU, em que o voto transcreve a instrução (238 dos 270 casos medidos; só 28 são repetição dentro da
   mesma seção). As duas cópias existem literalmente no documento, e recuperar qualquer uma é resposta
   certa para "ache o trecho". Descartar as ambíguas deixaria **2,3% das teses sem gold nenhum**, em troca
   de nada.
2. **Faixas que se tocam na mesma seção são fundidas, e só se o texto fundido continuar sendo fatia
   literal do excerto.** A condição não é purismo: juntar duas sondas separadas por uma elisão editorial
   produziria uma faixa contendo texto que o TCU não selecionou. Com ela, a invariante do `verificar` vale
   por construção. São 28 fusões em 9.835 faixas.
3. **Teto de 20 ocorrências por sonda, e ele é reportado quando dispara.** A busca é por ocorrências
   *sobrepostas*, e uma sonda tirada de trecho repetitivo — pontilhado, tabela de valores — casa em cada
   deslocamento possível. Disparou em 6 sondas do recorte; as ocorrências cortadas são vizinhas das que
   ficaram e caem na mesma faixa depois da fusão. O contador vai para o relatório: teto que corta em
   silêncio é o modo de falha desta fase.

**Rejeitado: sonda de reserva mais curta para as não-localizadas.** Três teses de 2.423 (0,12%) não têm
nenhuma sonda casada, e uma segunda passada com janelas de 40 caracteres provavelmente resgataria as três
— o diagnóstico mostra prefixos e sufixos de até 77 dos 80 caracteres presentes no acórdão. Não se faz:
misturaria duas definições de gold na mesma tabela, e uma âncora de 40 caracteres é fraca o bastante para
casar em qualquer lugar. O que as três teses valem é o **diagnóstico**, não o resgate — ver abaixo.

**Consequência.** **2.420 de 2.423 teses localizadas — 99,88%**, em 9.835 faixas de ouro (média de 4,06
por tese), 3,7 s de varredura completa. `./teiu verificar` ganhou duas invariantes: faixa dentro dos
limites da seção, e `secao.texto[ini:fim]` do gold aparecendo literalmente no excerto da tese — a
disciplina de JUR07 aplicada ao gabarito. `./teiu avaliacao carregar` passa a terminar no gold, porque
ele é função do excerto e do corpus, e os dois acabaram de ser mexidos.

O viés de §2.2 se confirma na varredura completa, e §11 obriga a repetir em todo relatório: **o `VOTO`
tem 76,5% das faixas de ouro e 17,9% dos chunks; o `RELATORIO` tem 19,6% do ouro e 62,9% dos chunks.**
Recall de trecho medido neste gabarito é recall no voto. E o `QUORUM` fecha com **zero faixas de ouro em
28.751 chunks**, o que é a primeira medição a favor de [P-3](plano-fase-2.md) — deixá-lo fora da perna
vetorial deixou de ser argumento e virou número.

**As três não-localizadas têm causa nomeada, e ela não é o corpus.** O diagnóstico compara o maior prefixo
e o maior sufixo de cada sonda presentes no acórdão: 77 de 80 no Acórdão 1616/2023, 72 de 80 no
1208/2024. O texto **está lá**; o que quebra a janela é edição do editor dentro dela — anonimização
(`[contratada]`, `[farmácia]`, `[responsável]`) e elisão (`[...]`) inseridas no meio da frase. É falha de
sonda, não de dado, e é o tipo de coisa que uma taxa de 99,88% esconderia se o relatório só contasse.

**De passagem, a primeira olhada em [D-019](#d-019), e ela é favorável ao alvo de 1.800:** **99,89% das
faixas de ouro cabem inteiras dentro de algum chunk** — 11 de 9.835 são partidas por um corte. As 29,2%
que tocam dois chunks são, quase todas, a sobreposição de um parágrafo fazendo o que ela existe para
fazer. Não é veredito: o veredito é recall, e vem na etapa 8. Vale registrar também a métrica que foi
**descartada** no caminho — "que fração do chunk é ouro" dá 5,0% e não mede nada, porque a faixa tem 80
caracteres por construção e 80/1.600 é 5%. O que mede é contenção.

## D-030 — 2026-08-16 22:15 — Perna lexical por raridade; o teto de candidatos é descartado · vigente

Implementa **P-5** de [plano-fase-2.md](plano-fase-2.md) (etapa 3 da Fase 2). Módulos
[`src/teiu/busca_lexical.py`](../src/teiu/busca_lexical.py) e
[`src/teiu/metricas.py`](../src/teiu/metricas.py), migração
[`005_lexema_df_versao.sql`](../migrations/005_lexema_df_versao.sql), comandos `./teiu lexemas`,
`./teiu buscar` e `./teiu avaliacao teto`.

**Contexto.** §2.3 mediu que a perna lexical do plano de desenvolvimento não sobrevive ao corpus: os
lexemas de uma tese em `OR` casam 97,7% dos 1.224.449 chunks, e ranquear o que casou leva 142 s, porque
`ts_rank_cd` não tem suporte de índice. P-5 propôs duas defesas: **selecionar só os termos raros** e **pôr
um teto de candidatos** — um `LIMIT` antes do ranqueamento — cujo efeito na latência §2.4 já tinha medido
(pior caso de 13,72 s para 0,45 s) e cujo efeito no recall ficou explicitamente para esta etapa.

**Decisão.**

1. **`lexema_df` preenchida por `ts_stat` sobre `acordao_chunks`, por versão de chunking**, recalculada ao
   fim do `chunkar` e por `./teiu lexemas --recalcular`. Nunca por consulta.
2. **A seleção de termos é função pura** — recebe lexemas com df, devolve os escolhidos —, com limiar de
   df e número de termos como parâmetros.
3. **O teto de candidatos sai.** O `LIMIT` interno de §6 é removido; a garantia de latência passa a vir
   da seleção de termos, que corta antes do casamento e em ordem de raridade.
4. **O padrão é limiar de 1% e 10 termos, sem teto.**

**Por quê o teto sai, que é o achado desta etapa.** O `LIMIT` interrompe uma varredura em ordem de bloco,
e os blocos estão em ordem de carga — que é por ano de acórdão. Medido numa consulta da amostra, com teto
de 20.000: **19.990 dos 20.000 candidatos são de 2024**, contra 1 de 2022, 1 de 2023, 6 de 2025 e 2 de
2026. O teto não amostra o corpus; ele o recorta, e não diz onde. A consequência aparece no recall, sobre
120 teses sorteadas por `md5(chave_origem)`:

| | candidatos | mediana | p95 | recall@20 | MRR | perdeu | ganhou | z |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **sem teto**, limiar 5%, 10 termos — referência | 123.102 | 2,50 s | 5,09 s | **38,3%** | 0,110 | — | — | — |
| **teto de 20.000**, limiar 5%, 10 termos | 20.000 | 0,42 s | 0,54 s | **16,7%** | 0,059 | 34 | 8 | **4,0** |
| sem teto, **limiar 1%**, 10 termos | 21.675 | 0,23 s | 0,55 s | **35,8%** | 0,099 | 15 | 12 | 0,6 |

As duas últimas linhas gastam o mesmo orçamento de candidatos — ~20 mil — e é aí que a comparação fica
limpa: **cortar por raridade recupera mais que o dobro do que cortar por posição física (35,8% contra
16,7%), e ainda é mais rápido** (0,23 s contra 0,42 s de mediana). O teto é a única diferença da grade que
sobrevive com folga a um teste pareado de McNemar (z = 4,0 contra z = 0,6 do corte por raridade); das
outras sete configurações medidas, só a de 4 termos chega ao limite de |z| = 2, e as demais estão dentro
do ruído de uma amostra de 120.

**Por quê a df é por versão de chunking, que é desvio de §4.** O esquema previa `lexema` como chave
primária, supondo uma versão por vez. A etapa 8 existe para comparar dois alvos de chunk
([D-019](#d-019)), e as duas versões convivem em `acordao_chunks`: a df de uma serviria de seleção de
termos para a outra, e o sintoma seria nenhum — a busca responde, depressa, escolhendo os termos errados.
Daí a migração 005 e a invariante nova em `./teiu verificar`, que compara `lexema_df.total_chunks` com a
contagem de agora e falha quando a df envelhece.

**Por quê a tabela, e não a estatística que o Postgres já mantém.** `pg_stats.most_common_elems` cobre os
lexemas mais comuns, que são exatamente os que a seleção joga fora. O que ela precisa é do df dos
**raros**, e disso o planner não guarda nada.

**Três regras de borda da seleção, e nenhuma devolve vazio em silêncio.** Lexema com df zero não está no
corpus: num `OR` não casa nada e não ranqueia nada, então sai da seleção e é reportado em vez de ocupar
uma vaga. Consulta só de palavras comuns usa uma **banda em torno do termo mais raro** — os que tiverem
até o dobro do df dele. E `lexema_df` vazia degrada para todos os termos, com aviso, porque sem df não há
ordem de raridade; é o único caminho do módulo sem garantia de latência, e ele é barulhento de propósito.
A reintrodução de termos do passo 6 de P-5 fica: quando a seleção não casa nada, a reserva volta do mais
raro ao mais comum até casar.

**A banda não estava no plano; ela é correção de um defeito que a grade inteira não pegou.** A regra
anterior para "só palavras comuns" era usar *todos* os termos, e ela ressuscita o `OR` ingênuo de §2.3
pela porta dos fundos. Achado num teste de fumaça com uma consulta escrita à mão — "responsabilidade
solidária de empresa contratada por sobrepreço em obra pública" —, em que nenhum termo fica abaixo de 1%:
o mais raro é `sobreprec` (1,79% do corpus) e o mais comum é `public` (41,3%), e levar os dois juntos dá
**788 mil candidatos e 15,4 segundos**. Com a banda ficam `sobreprec` e `solid`, 53 mil candidatos, **0,59
s** — e os resultados são visivelmente mais sobre o assunto.

**O que isso diz sobre o conjunto de avaliação, e é o mais importante daqui:** **nenhuma das 120 teses da
sondagem cai nesse caso no limiar de 1%** (só três caem, e no limiar de 0,5%). O gabarito é feito de
**enunciados**, que são texto editorial denso e rico em termo raro; **a consulta que uma pessoa digita não
é.** A grade da etapa 3 mediu recall e latência sobre um tipo de consulta que não é o do caso de uso de
JUR02, e nenhuma das medições desta fase corrige isso sozinha. Fica como limite declarado do conjunto de
avaliação — e explica, de passagem, o pior caso de 5,24 s da linha de limiar 0,5%, que são justamente as
três teses que caíram na regra antiga.

**Consequência.** A perna lexical fica **11× mais rápida que a referência sem custo de recall que a
amostra consiga distinguir** — mediana de 0,23 s contra 2,50 s, recall@20 de 35,8% contra 38,3%,
z = 0,6. `lexema_df` tem 1.235.169 lexemas sobre 1.224.449 chunks, ocupa 123 MB e é recalculada em 45 s.
Apenas **4 lexemas aparecem em 100% dos chunks** — `acorda`, `seca`, `tcu`, `trech` —, e não sete como a
amostra de 3% de §2.3 sugeria: `sessa`, `process` e `rel` param a alguns milhares do total. 573.646
lexemas aparecem num chunk só.

**O gatilho de contingência de P-5 não disparou, e a folga é pequena.** A regra era: se a seleção por
raridade não puser a perna lexical abaixo de 300 ms no p95, troca-se por uma extensão de BM25 real. Ela
põe — a configuração de limiar 0,5% fecha em **0,29 s de p95** —, mas ao custo de 5 pontos de recall@20
(30,8% contra 35,8%). O padrão escolhido fica em **0,55 s de p95** e gasta esses 250 ms para não gastar os
5 pontos, porque recall é a moeda desta fase e a etapa 4 é a régua. **Se a API exigir p95 abaixo de 300 ms, a troca já está
medida e é uma linha de configuração**; o BM25 continua sendo o plano que compra as duas coisas ao mesmo
tempo, e continua não tendo sido preciso.

**Uma medição que não fecha, e fica declarada.** A linha "8 termos mais raros, sem limiar" da sondagem de
§2.4 — que era a configuração daquela tabela — dá **40,8% de recall@20** aqui, contra os **56,7%** que
§2.4 relatou. É a melhor linha desta grade, o que é coerente, mas está 16 pontos abaixo do que a sondagem
de 60 consultas tinha visto. As duas amostras são diferentes e a de §2.4 usava uma `lexema_df` amostrada
em 3% dos chunks, que ordena a raridade pior. Não se resolve aqui: **a etapa 4 mede as 2.423 teses**, e é
ela que confirma ou corrige o número da fase.

---

## D-031 — 2026-08-17 16:00 — A régua da fase: 39,7% de recall@20 na perna lexical, e os 57% de §2.4 saem · vigente

Implementa a **etapa 4 de §15** e o comando de **§11** de [plano-fase-2.md](plano-fase-2.md). Módulo
[`src/teiu/avaliar.py`](../src/teiu/avaliar.py), `ndcg` em
[`src/teiu/metricas.py`](../src/teiu/metricas.py), comando `./teiu avaliar --so-lexical`. Números
completos em [§18](plano-fase-2.md).

**Contexto.** A fase inteira é comparativa: a perna vetorial (etapa 6), a fusão (etapa 7) e o alvo de
chunk (etapa 8) só podem ser julgados contra um número que exista antes deles. Esse número vinha sendo
citado como **57% de recall@20** desde §2.4 — uma sondagem de 60 consultas, com uma `lexema_df` amostrada
em 3% dos chunks. A etapa 3 mediu 40,8% na mesma configuração, sobre 120 consultas, e registrou a
divergência como pendência explícita para esta etapa.

**Decisão.**

1. **A régua da fase é 39,7% de recall@20 de acórdão**, medido sobre as **2.423 teses** do recorte com o
   padrão de [D-030](#d-030) — limiar de 1%, 10 termos, sem teto. MRR 0,137 e nDCG@10 0,163; no nível de
   trecho, 19,6% de recall@20 e nDCG@10 de 0,026.
2. **Os 57% de §2.4 saem de circulação.** Não se reproduzem nem na configuração deles: "sem limiar, 8
   termos" dá **44,7%** sobre o conjunto inteiro, 12 pontos abaixo do relatado.
3. **A avaliação mede os dois níveis com denominadores separados** — acórdão sobre as 2.423 casadas,
   trecho sobre as 2.420 com gold ([D-029](#d-029)). As três sem gold aparecem nominalmente no relatório.
4. **O nDCG@10 de trecho é normalizado pelo teto real de cada tese**: quantos chunks da versão ativa
   encostam no ouro dela, contados no banco.
5. **`--so-lexical` é obrigatório** enquanto não houver perna vetorial; o cabeçalho do relatório traz as
   linhas de modelo, precisão, recorte de P-3 e fusão em branco e nomeadas.
6. **A execução é gravada** ao lado do relatório (`.csv` com uma linha por consulta, `.json` com os
   parâmetros), e `./teiu avaliar --reemitir` reconstrói o relatório sem medir de novo.

**Por quê a régua é a configuração A e não a B, que recupera mais.** Porque A é o padrão em produção, e é
contra o que a busca de fato faz que as etapas seguintes têm de se comparar. A tabela das duas está no
relatório e em §18, e a leitura honesta é que **B recupera 5,0 pontos a mais de recall@20 por 4,1× de
mediana e 6,7× de p95** (0,98 s contra 0,24 s; 4,39 s contra 0,66 s).

**E isso corrige uma afirmação de [D-030](#d-030), sem revogar a decisão dela.** Lá está escrito que o
limiar de 1% não custa "recall que a amostra consiga distinguir" — z = 0,6 sobre 120 consultas. Sobre
2.423, o mesmo teste pareado dá **z = −6,0** (perdeu 142, ganhou 262): a diferença sempre existiu, e o que
faltava era potência para vê-la. **O padrão continua sendo o de D-030**, agora por um trade-off explícito
— 5 pontos de recall@20 valem menos, nesta fase, do que um p95 quase 6× maior — e não por empate. Fica
registrado que a frase "sem custo de recall" era verdadeira sobre 120 consultas e é falsa sobre 2.423.

**O achado que reposiciona as etapas 6 a 8: o problema é ordenação, não recuperação.**

| Onde está o acórdão certo | A · padrão | B · §2.4 |
|---|---:|---:|
| top-20 | 39,7% | 44,7% |
| top-50 | 55,4% | 61,7% |
| top-100 | 66,0% | 71,5% |
| **em qualquer posição lida** (mediana de 161 acórdãos) | **73,0%** | **79,4%** |

Em 73% das teses o acórdão certo **está no conjunto que a perna lexical trouxe** e não está no topo. Isso
muda o que a perna vetorial precisa provar: ela não precisa achar o que o `tsvector` não acha — precisa
ordenar melhor o que ele já trouxe, que é exatamente o que fusão e re-ranking fazem. E põe um teto no que
qualquer re-ranqueamento pode entregar nesta profundidade: 73%, porque ninguém sobe o que não foi trazido.
O mesmo vale no nível de trecho: 57,0% das teses têm um chunk de ouro em algum lugar dos 300 trechos
lidos, contra 19,6% nos 20 primeiros.

**Os cortes obrigatórios de §11 pagaram por si.** Dois deles mudam a leitura da média:

| Corte (configuração A) | teses | recall@20 |
|---|---:|---:|
| Plenário | 1.209 | **52,8%** |
| Primeira Câmara | 663 | 27,1% |
| Segunda Câmara | 551 | 26,1% |
| Acórdão de 41+ chunks | 1.286 | **46,4%** |
| Acórdão de 13–40 chunks | 1.000 | 32,1% |

O Plenário recupera **duas vezes melhor** que as câmaras, e é metade do gabarito: a média de 39,7% é média
de duas populações diferentes. E **acórdão grande é recuperado melhor** — o ranqueamento é por chunk e o
agrupamento por acórdão é apresentação ([P-6](plano-fase-2.md)), então um documento com 200 chunks compra
mais bilhetes na mesma loteria que um de 6. Nenhuma das duas coisas é defeito a consertar nesta etapa; as
duas são vieses a declarar em todo número da fase, e a segunda é aviso para o desenho da fusão.

**Duas medidas menores, e uma delas a favor de P-3.** O `QUORUM` não aparece no corte por seção do gold —
zero faixas, como a etapa 2 já tinha visto, o que sustenta deixá-lo fora da perna vetorial. E **67
consultas (2,8%) caem na regra de borda "só termos comuns"** que a etapa 3 descobriu por acidente: o
caminho existe no gabarito, é raro, e agora tem tamanho.

**Aquecimento, porque senão a coluna de latência mede o disco.** Com o contêiner recém-iniciado a mesma
consulta leva **3,83 s**; na segunda vez, **0,23 s**. A rodada roda e descarta 50 consultas antes de
medir, o relatório diz quantas foram, e uma tabela por quarto da rodada mostra que a latência não anda
depois disso (0,23 s a 0,25 s de mediana). O pior caso da configuração A é **5,44 s** — ele existe, e não
aparecia em amostra de 120.

**Consequência.** A fase passa a ter linha de base numerada e repetível: 39,7% de recall@20, 0,137 de MRR,
0,163 de nDCG@10, p95 de 0,66 s, sobre corpus e gabarito carimbados. A rodada custa **12 min** na
configuração A e **76 min** nas duas, e fica gravada em CSV — a etapa 7 compara a fusão com estes números
sem remedir a perna lexical. **O que continua valendo é o limite de [D-030](#d-030)**: o gabarito é feito
de enunciados, e a consulta que uma pessoa digita não é isso. 39,7% é régua de comparação entre
configurações; não é previsão do que JUR02 entrega a um usuário.

---

## D-032 — 2026-08-17 18:15 — O serviço de embedding: dois métodos, GPU em `fp16`, CPU de reserva · vigente

Implementa a **etapa 5 de §15** e as propostas **P-2** e **P-11** de [plano-fase-2.md](plano-fase-2.md).
Módulo [`src/teiu/embedding.py`](../src/teiu/embedding.py), arquivo `requirements-ml.txt` e o comando
`./teiu embedding aferir`. Números completos em [§18](plano-fase-2.md).

**Contexto.** A perna vetorial precisava de uma peça que ainda não existia: alguma coisa que transforme
texto em vetor. A sondagem que escreveu o plano (§2.8) mediu essa peça num ambiente descartável, com o
PyTorch instalado à mão fora do projeto — a pendência "a GPU não está configurada no projeto" era
literalmente isso. Esta etapa põe a peça dentro do projeto, versionada, e confere se os números da
sondagem se reproduzem aqui.

**Decisão.**

1. **Dois métodos, não um** (P-2). `Embeddador` tem `documentos()` e `consulta()`, e o prefixo de tarefa da
   família E5 — `passage: ` e `query: ` — é aplicado **dentro** da implementação. Trocar os dois não
   levanta exceção nenhuma; medido nesta etapa, o prefixo move o vetor em 0,0081 de cosseno, que é pouco
   para o olho e **mais de dez mil vezes** o que a meia precisão move (0,0000003). É um erro real e
   silencioso, e por isso não fica na mão do chamador.
2. **O dispositivo é `auto` por configuração, com uma assimetria deliberada**: `auto` cai para a CPU
   dizendo por quê; **`cuda` explícito sem placa levanta erro**. Pedir a GPU e receber 22× menos velocidade
   em silêncio é o mesmo modo de falha do prefixo trocado.
3. **`fp16` é da placa, e só.** Em CPU a meia precisão volta para `fp32` sozinha — o PyTorch em x86 a
   emula, e sai mais lenta que a precisão cheia.
4. **O rótulo gravado em `chunk_embeddings.modelo` é o nome do modelo, e nada mais** — sem dispositivo, sem
   precisão. É o que permite retomar na CPU uma rodada começada na placa sem invalidar o que já foi
   escrito.
5. **`requirements-ml.txt` separado**, com a compilação CUDA presa por versão exata, e o caminho de CPU
   comentado ao lado.
6. **`./teiu embedding aferir` mede, não escreve.** Embeddar o corpus é a etapa 6; esta etapa entrega o
   serviço e a medição dele.

**Por quê a versão do torch é presa a `+cu126`, e não a um intervalo.** Porque a primeira tentativa desta
etapa instalou limpo e não enxergou a placa. Com `--extra-index-url` e `torch>=2.4`, o pip preferiu o
PyPI — que hoje publica torch compilado para **CUDA 13** — e o driver desta máquina fala **CUDA 12.6**. O
sintoma foi `torch.cuda.is_available() == False` e um aviso de "NVIDIA driver is too old" **dentro de um
`UserWarning`**, ou seja: instalação bem-sucedida, comando rodando, 22× mais devagar, sem erro. Prender a
versão a `torch==2.13.0+cu126` faz o pip escolher o índice do PyTorch por construção. O comentário no topo
do arquivo explica as duas alternativas, porque é a linha que alguém vai errar.

**O que a aferição achou, e não estava previsto.**

- **Os números de §2.8 se reproduzem, e o ganho da placa é menor do que ele dizia.** 258,5 chunks/s em
  `fp16` (§2.8: 251) — mas a CPU deste ambiente faz **11,5 chunks/s**, e não os 9,32 medidos lá. O ganho é
  de **22,5×**, não 27×. A conclusão não muda de lado: 1 h 17 min de placa contra 28 h 51 min de CPU.
- **A meia precisão é ainda mais inofensiva do que §2.8 mediu**: cosseno mínimo de **0,99999974** contra os
  0,999757 da sondagem, e 99,8% dos dez vizinhos coincidindo. O teste de regressão de §13 existe e passa.
- **E o teste de regressão ganhou um segundo teste, que confere o pressuposto dele.** Um teste de igualdade
  não avisa quando passa a comparar duas coisas idênticas: se `.half()` deixasse de pegar numa versão
  futura do `sentence-transformers`, a comparação viraria `fp32` contra `fp32`, passaria com folga e não
  estaria medindo nada. O teste novo lê o `dtype` dos pesos carregados.
- **A truncagem tem duas medidas, e a segunda muda a leitura do risco.** 40,3% dos chunks do recorte de P-3
  passam de 512 tokens — confirma os 38,3% de §2.5 —, mas **só 4,4% dos tokens ficam além do corte**. A
  assimetria entre as duas pernas é de 4% do material, não de 40%.
- **A instalação pesa 6,4 GB, não os ~3,5 GB que §5 do plano estimou**, mais 977 MB de pesos em cache. As
  bibliotecas CUDA vêm hoje como pacotes separados (cuDNN, cuBLAS, NCCL) e não dentro do wheel.

**Consequência.** A etapa 6 tem tudo de que precisa: serviço com interface, dispositivo resolvido,
velocidade conhecida (1 h 17 min para o recorte inteiro em 384 dimensões) e três invariantes conferidas —
determinismo entre passadas, `fp16` equivalente a `fp32`, e a dimensão do modelo batendo com a da tabela.
Fica **fora** desta etapa, de propósito: escrever vetor no banco, o índice HNSW e qualquer afirmação sobre
qualidade de recuperação. Velocidade e precisão numérica são propriedades do serviço; se o modelo recupera
jurisprudência do TCU é a etapa 6, contra os 39,7% de [D-031](#d-031).

**Corrige [D-003](#d-003) num ponto.** Lá está escrito "modelo aberto rodando local, **em CPU**". A parte
"em CPU" deixa de valer: o embedding roda na placa, em meia precisão. A decisão de fundo — modelo aberto,
local, sem chamada de rede no caminho da busca — continua inteira, e ficou mais forte: a consulta embedda
em **8,7 ms** na GPU e 23,3 ms na CPU, então a API pode deixar a placa livre e ainda assim não pagar nada
perto do que gasta no Postgres.

---

## D-033 — 2026-08-17 20:55 — O corpus vira vetor; a perna vetorial ordena melhor do que a lexical, e o índice cobra por isso · vigente

Implementa a **etapa 6 de §15** de [plano-fase-2.md](plano-fase-2.md). Módulos
[`src/teiu/embeddar.py`](../src/teiu/embeddar.py) e
[`src/teiu/busca_vetorial.py`](../src/teiu/busca_vetorial.py), os comandos `./teiu embeddar`,
`./teiu indexar`, `./teiu buscar --vetorial` e `./teiu avaliar --so-vetorial`, e três invariantes novas em
`./teiu verificar`. Números completos em [§18](plano-fase-2.md).

**Contexto.** A etapa 5 entregou o serviço que transforma texto em vetor e mediu que ele faz 258 chunks/s
na placa ([D-032](#d-032)). Faltava a pergunta que ele existe para responder: **o modelo recupera
jurisprudência do TCU?** A régua já existia — 39,7% de recall@20, MRR de 0,137 ([D-031](#d-031)) — e a
etapa 4 tinha reposicionado a pergunta: como 73% dos acórdãos certos já estão no que a perna lexical traz,
mal ordenados, o que a perna vetorial precisa provar não é achar o que falta, é **ordenar o que já vem**.

**Decisão.**

1. **O corpus inteiro do recorte de P-3 está embeddado em 384 dimensões** — 1.195.698 chunks, `halfvec`,
   `fp16` na placa, 1 h 21 min. A escrita é por `COPY` em lotes de 512, com a **lista de trabalho fechada
   antes da primeira escrita** ([D-025](#d-025) vale aqui palavra por palavra), a trava de
   [D-024](#d-024), e `SIGINT` que termina o lote corrente. Retomar não é funcionalidade, é consequência:
   a anti-junção contra a tabela de destino é a retomada.
2. **O índice HNSW é criado por comando, fora da migração**, parcial por modelo, com
   `maintenance_work_mem` elevado só na sessão. `m = 16`, `ef_construction = 64`: 2 min 55 s e 1.331 MB.
3. **`ef_search` nunca fica abaixo do `k` pedido.** A avaliação lê 300 trechos e o padrão do pgvector é 40:
   sem o piso, a perna devolveria uma lista curta e o número apareceria como "a perna vetorial recupera
   pouco". O efetivo — não o pedido — é o que fica gravado na execução.
4. **A rodada de avaliação pareia com execuções já gravadas** (`--contra`), em vez de remedir. A execução
   da etapa 4 viu exatamente as mesmas 2.423 consultas na mesma ordem, e o pareamento é **conferido** antes
   de McNemar ser aplicado. Foi isso que permitiu comparar três configurações sem gastar mais 76 minutos.
5. **`./teiu embeddar` confere a ida e volta ao banco antes de dizer que terminou**, reembeddando uma
   amostra do que acabou de escrever.

**Por quê a conferência de ida e volta existe, e por que ela não é paranoia.** Um laço em lote que embaralhe
IDs e vetores produz um banco inteiro plausível e errado: todo chunk com um vetor da dimensão certa,
apontando para o texto de outro. **Nenhuma invariante do banco pega isso** — as chaves estrangeiras estão
todas corretas, a contagem bate, a cobertura por seção bate. A busca funcionaria, devolveria resultados, e
o recall seria ruído. A única conferência possível é semântica: reembeddar e verificar que o vetor guardado
de cada chunk é o mais próximo do vetor do texto **dele**. Deu **zero deslocados** em 512.

**O que a etapa mediu, e o que os números dizem.**

- **A perna vetorial ganha da régua em tudo, e ganha no lugar certo.** Recall@20 de 42,8% contra 39,7% —
  3,1 pontos —, mas **MRR de 0,233 contra 0,137 e recall@1 de 16,8% contra 6,1%**. Sem índice, o teto do
  modelo é ainda maior: 48,5% e 0,263. A hipótese da etapa 4 se confirmou no formato em que foi escrita.
- **E ela não recupera mais: recupera o mesmo e ordena melhor.** "Em qualquer posição lida" dá **71,5%
  (vetorial exata) contra 73,0% (lexical)** — empate no que entra no balaio, 9 pontos de vantagem no
  top-20. As duas pernas chegam perto do mesmo teto por caminhos diferentes.
- **O índice custa 5,7 pontos de recall@20 e compra 8× de latência** (48,5% → 42,8%; 186 ms → 24 ms de
  mediana; z = −10,0). É trade-off medido, não suposto, e é o que a varredura da etapa 7 tem para atacar.
  **Rodar sem índice é viável nesta escala** — 186 ms é mais rápido que a perna lexical — e fica registrado
  como o teto contra o qual qualquer ajuste do índice se mede.
- **A complementaridade existe e é grande: 377 teses só a vetorial acha no top-20, e 303 só a lexical.**
  Não é uma perna dominando a outra. É o material da fusão da etapa 7.
- **O `halfvec` não custa nada na guarda**: cosseno mínimo de 0,99999971 entre o vetor calculado e o que
  volta do banco. O motivo é que o vetor já sai da placa em `fp16` — P-1 (meia precisão por memória) e P-11
  (meia precisão por velocidade) se reforçam em vez de se somarem em perda.
- **Guardar 1,2 milhão de vetores no Postgres custa 3 minutos.** 95,3% do relógio da rodada é o modelo. Se
  um dia for preciso otimizar, não é no banco.
- **O viés de colegiado e o do acórdão grande pioram nesta perna**: Plenário/câmaras passa de 2,0× para
  2,2×, e acórdão de 41+ chunks contra 5–12 passa de 1,45× para **2,08×**. Aviso direto para o desenho da
  fusão (P-6) e reforço ao candidato a normalização por tamanho.

**O que custou de ambiente, e vale registrar porque ninguém acha isso sozinho.** A construção **paralela**
do HNSW aloca o `maintenance_work_mem` inteiro em memória compartilhada dinâmica, que no Docker é o
`/dev/shm` do contêiner. Com 2 GB pedidos contra 1 GB de `shm_size`, o `CREATE INDEX` morre com `could not
resize shared memory segment … No space left on device` — **um erro de disco falando de RAM**, numa máquina
com 933 GB livres. `shm_size` subiu para 3 GB, e `./teiu indexar --workers 0` fica como saída para quem não
puder mexer no contêiner. De quebra, o erro expôs um defeito de diagnóstico na trava de [D-024](#d-024):
ela tentava soltar o lock dentro da transação já abortada, e o `InFailedSqlTransaction` **substituía a
causa no traceback**. Consertado — soltar a trava é melhor-esforço, e nunca vale mais do que ver o erro.

**Consequência.** A etapa 7 tem tudo de que precisa e tem alvo numérico. A fusão não é mais "combinar duas
listas": é **bater 0,233 de MRR e 0,260 de nDCG@10** — que agora são da perna vetorial, e não mais os
0,137/0,163 da lexical. Se a fusão não passar da melhor perna sozinha, o resultado honesto da fase é dizer
isso e entregar a perna vetorial. Fica **fora** desta etapa, de propósito: a fusão, a varredura de
`m`/`ef_construction`/`ef_search`, as 768 dimensões e o alvo de chunk menor.

**Muda a leitura de uma pendência aberta desde a etapa 4.** O p95 da perna lexical é 0,66 s, acima dos
300 ms que P-5 pôs como gatilho de contingência. O p95 da perna vetorial é **0,06 s**: onze vezes dentro do
orçamento. Numa busca híbrida, quem gasta o tempo é o `tsvector`, não o `pgvector` — e a contingência de
P-5 (BM25) passa a ser sobre a perna lexical especificamente, não sobre "a busca".

---

## D-034 — 2026-08-17 22:57 — A fusão RRF bate as duas pernas e o teto do modelo; a varredura de pesos não achou o que ajustar · vigente

Implementa a **etapa 7 de §15** de [plano-fase-2.md](plano-fase-2.md). Módulo
[`src/teiu/fusao.py`](../src/teiu/fusao.py) e os comandos `./teiu avaliar --fundir` e
`./teiu avaliar --varrer`. Números completos em [§18](plano-fase-2.md).

**Contexto.** As duas pernas existiam e estavam medidas: a lexical em 39,7% de recall@20 e MRR de 0,137
([D-031](#d-031)), a vetorial em 42,8% e 0,233 ([D-033](#d-033)). A etapa 6 tinha deixado três perguntas
abertas e material para responder às três — 377 teses que só a vetorial acha no top-20 e 303 que só a
lexical acha; 5,7 pontos de recall que o índice HNSW custou contra a busca exata; e o `k` e os pesos do RRF,
que P-6 fixou em 60 e 1,0/1,0 sem medição nenhuma por trás.

**Decisão.**

1. **A configuração da fusão é a de P-6, sem mudança: RRF com `k = 60` e pesos 1,0/1,0** — com `ef_search`
   **1000** na perna vetorial. Não porque a varredura não rodou, e sim porque ela rodou e **não achou o que
   ajustar** (ver abaixo).
2. **`ef_search` é o parâmetro que de fato importa, e 1000 é o ponto**: 300 → 1000 vale +4,1 pontos de
   recall@20 na perna sozinha (42,8% → 46,9%) por 11 ms de mediana (24 → 35 ms). A busca exata dá 48,5% a
   **184 ms** — cinco vezes mais lenta por 1,6 ponto, e é teto de referência, não configuração servível.
3. **A varredura roda sobre um artefato próprio, o *material*, que a etapa teve de inventar.** §15 promete
   varrer "sobre as listas já recuperadas", e as execuções gravadas das etapas 4 e 6 **não têm listas** —
   guardam a posição do ouro, que basta para medir uma perna sozinha e não basta para fundir duas. Fundir
   exige identidade: o item que sobe é o que aparece nas duas listas. `./teiu avaliar --fundir` recupera uma
   vez por perna e grava o material; `--varrer` refaz qualquer grade depois, sem banco e sem modelo.
4. **As listas são gravadas em índice local por consulta**, e não em UUID. Um milhão e meio de UUIDs seriam
   ~100 MB de hexadecimal e um dicionário de chunk para acórdão maior que o próprio dado; em índice local o
   material das seis pernas ficou em **24,4 MB** e virou autossuficiente. A identidade que a fusão precisa é
   sempre dentro de uma consulta.
5. **A varredura escolhe pelo platô, e não pelo argmax.** Quando o ponto de partida de P-6 empata com o
   melhor da grade dentro de 0,01 de MRR, ele é o adotado, e o argmax entra no relatório como linha própria
   para que o McNemar entre os dois fique visível. Uma varredura que sempre adota o próprio argmax não tem
   como reportar "não havia o que ajustar".
6. **`busca_vetorial.buscar` ganhou `exata=True`**, que desliga o índice na sessão. A etapa 6 mediu o teto do
   modelo rodando *antes* de criar o índice, o que não é repetível depois; a etapa 7 precisava dele como
   perna varrível e não ia derrubar 1,3 GB de índice para reconstruí-lo em seguida.

**O que a etapa mediu, e o que os números dizem.**

| sobre as mesmas 2.423 teses | r@1 | r@20 | **MRR** | **nDCG@10** | r@20 trecho | mediana |
|---|---:|---:|---:|---:|---:|---:|
| **A · fusão — RRF k 60, pesos 1/1, ef 1000** | **21,2%** | **52,5%** | **0,296** | **0,324** | **33,5%** | 0,86 s |
| B · fusão no argmax da grade (w 3, k 500) | 22,0% | 52,0% | 0,301 | 0,333 | 34,9% | 0,86 s |
| C · lexical — a régua de [D-031](#d-031) | 6,1% | 39,7% | 0,137 | 0,163 | 19,6% | 0,82 s |
| G · vetorial, HNSW ef 1000 | 18,6% | 46,9% | 0,257 | 0,286 | 29,4% | 0,03 s |
| H · vetorial, busca exata — o teto do modelo | 19,0% | 48,5% | 0,263 | 0,293 | 30,2% | 0,18 s |

**A fusão bate a melhor perna sozinha, e bate também o teto do modelo.** Contra a vetorial com índice, são
+5,6 pontos de recall@20 e +15% de MRR, com McNemar de 197 ganhas contra 61 perdidas (z = 8,5). Contra a
**busca exata** — que recupera mais do que qualquer configuração do índice — são +4,0 pontos e 192/94
(z = 5,8). Era a pergunta que decidia a etapa: a fusão não estava competindo com a perna vetorial degradada
pelo índice, e ganha da versão dela sem degradação nenhuma.

**A varredura não achou o que ajustar, e isso é o resultado.** O argmax da grade de 350 pontos (w = 3,
k = 500) bate o ponto de partida de P-6 por **0,006 de MRR** — intervalo de confiança pareado por
reamostragem de [+0,001, +0,011] — e, no mesmo par de consultas, **perde meio ponto de recall@20**, com
McNemar em z = 0,9. Adotá-lo seria ajustar a terceira casa decimal a este gabarito. **24 dos 70 pontos da
grade da perna escolhida empatam com o melhor dentro de 0,01 de MRR**, e a superfície satura: esticar o `k`
do RRF até 20.000 não move nada depois de 200. A fusão é robusta à escolha de pesos, e quem reproduzir a
fase não precisa acertar o parâmetro na mosca.

**Parte do ganho de recall é pool maior, e o relatório diz isso.** Cada perna lê 300 trechos e a fusão
ordena a união — até 600. A linha "em qualquer posição lida" separa as duas coisas: **83,4% na fusão contra
73,0% na lexical e 71,5% na vetorial exata**. O que o pool maior explica está aí; o que sobra é ordenação, e
é o que MRR e nDCG@10 medem — e é por isso que o campeão é escolhido por MRR e não por recall.

**Uma medição que ninguém tinha feito e que muda o orçamento de latência.** A perna lexical, na mesma
configuração da etapa 4 e sobre as mesmas consultas, teve mediana de **0,82 s contra 0,24 s** — e **não
esquenta ao longo da rodada** (0,82 s no primeiro quarto, 0,91 s no último), o que exclui cache frio como
explicação. O que mudou no banco entre uma medição e outra foram os 2,3 GB de vetores e índice HNSW que
agora disputam o page cache com os 6,78 GB de corpus. A hipótese é essa, e **não foi isolada por
experimento** — fica como pendência. O que já é fato é a consequência: **a fusão herda a latência da perna
lexical** (mediana de 0,86 s, dos quais 0,03 s são a vetorial), e o orçamento de p95 de P-5 passa a ser uma
questão da perna lexical dentro da busca híbrida, não uma questão da busca.

**Consequência.** A Fase 2 tem a busca híbrida que ela existe para provar, com recall medido e não
presumido: **52,5% de recall@20 e MRR de 0,296, contra 39,7% e 0,137 da régua** — +12,8 pontos e mais que o
dobro do MRR. A etapa 8 rechunkará e trocará a dimensão para 768 sobre este mesmo material, e a comparação
já tem forma: é a mesma varredura, sobre listas recuperadas do mesmo jeito, e o custo dela é uma passada de
banco por perna.

---

## D-035 — 2026-08-19 16:39 — 384 dimensões ganham de 768, o prefixo se paga, o alvo de 1.800 fica, e o `k` do RRF é 200 · vigente

Implementa a **etapa 8 de §15** de [plano-fase-2.md](plano-fase-2.md). Migrações
[`006_embedding_variante.sql`](../migrations/006_embedding_variante.sql) e
[`007_indice_por_variante.sql`](../migrations/007_indice_por_variante.sql), `embedding.Variante`, o comando
`./teiu chunkar --simular` e o `--contra` de `./teiu avaliar`. Números completos em
[§18](plano-fase-2.md).

**Contexto.** Três decisões da fase estavam abertas por falta de medição, e nenhuma dependia das outras: a
dimensão do vetor (P-1, que dizia "rodam-se os dois e ganha quem recuperar melhor"), o prefixo contextual
determinístico ([D-002](#d-002), provisória com revisão marcada para o fim da Fase 2) e o alvo do chunk
([D-019](#d-019), provisória desde a Fase 1, com a pendência dos "40,3% de chunks truncados" atrás dela).
O fatorial completo seriam oito rodadas de três horas.

**Decisão.**

1. **A dimensão fica em 384, e por qualidade — o custo nem entra na conta.** `multilingual-e5-base`
   (768 dim) perde: fusão com 50,7% de recall@20 contra 53,8%, MRR 0,278 contra 0,299, McNemar de 212
   ganhas contra 136 (z = −4,1). **E não é o índice**: comparando as duas buscas *exatas*, com o HNSW fora
   da jogada dos dois lados, são 43,7% contra 48,5%. O modelo maior **traz menos** — "em qualquer posição
   lida" dá 66,6% contra 71,5%. As 2,5× de placa (3 h 23 contra 1 h 21) e 2,2× de espaço viraram
   irrelevantes. `multilingual-e5-large` sai de cogitação junto: P-1 o admitia "só se os dois primeiros
   decepcionarem", e o que se mediu não é decepção do menor, é ausência de gradiente na família.
2. **O prefixo contextual de D-002 fica, e deixa de ser provisório por falta de medida.** Tirá-lo custa 4,4
   pontos de recall@20 na perna vetorial (46,9% → 42,5%), 4,0 na fusão (McNemar 230/132, z = −5,2) e
   **6,9 pontos no trecho** (29,4% → 22,5%). O mecanismo apareceu numa coluna que ninguém tinha olhado: sem
   prefixo a perna devolve **250 acórdãos distintos** nos 300 trechos lidos, contra 185 com — o prefixo é
   texto *compartilhado entre os chunks do mesmo acórdão*, então induz semelhança intradocumento e
   concentra a lista. É a mesma força que produz o viés de acórdão grande da etapa 6, e agora há número
   dos dois lados.
3. **O alvo do chunk fica em 1.800, e a pendência da truncagem fecha com ele.** Um alvo de 1.200 com teto
   de 1.800 derruba a truncagem de **43,4% para 1,4%** dos chunks — e no acórdão dá **empate** (178
   perdidas contra 165 ganhas, z = 0,7; MRR 0,299 nos dois), perde no trecho (35,5% → 29,8%) e cobra 1,67×
   de chunks, 1,67× de placa, 1,68× de índice e **8× de latência na perna lexical** (2,38 s contra 0,27 s
   para a mesma configuração lexical na mesma semana). O empate é a soma de dois efeitos opostos: a perna
   lexical **melhora** (39,7% → 42,3%, com 1,81× mais candidatos chegando ao ranqueamento) e a vetorial
   **piora** (46,9% → 46,1%, com os mesmos 300 trechos cobrindo 166 acórdãos em vez de 185).
4. **O `k` do RRF passa de 60 para 200.** Nos pesos adotados, sobre as mesmas listas e sem uma ida ao
   banco, ganha em tudo: MRR 0,296 → 0,299, nDCG@10 0,324 → 0,329, recall@20 52,5% → 53,8% e recall@20 de
   trecho 33,5% → 35,5%, com McNemar de 67 contra 35 (z = −3,2). Depois de 200 a curva satura até
   k = 20.000, então é pico e não borda de grade. E o efeito se repete nos **três** braços medidos
   independentemente (z = −3,2, −4,1 e −3,7). Custo: zero — é constante numa fórmula.
5. **Um vetor passa a dizer de que experimento ele é** (migração 006). `chunk_embeddings_*` ganhou
   `versao_pipeline` e `com_prefixo`, com **chave estrangeira composta** contra `(id, versao_pipeline)` de
   `acordao_chunks`. As colunas ficam denormalizadas ali por uma razão decisiva: **o predicado de um índice
   parcial só enxerga colunas da própria tabela**, e sem elas não há como construir um HNSW que contenha um
   experimento e só ele.
6. **Índice parcial que não isola a variante é derrubado** (migração 007), e `./teiu verificar` reprova
   recriá-lo. Um índice cujo predicado pare em `modelo` continua **válido** depois que a segunda variante
   entra na tabela, e passa a servir vizinhos das duas na mesma consulta.
7. **A comparação entre braços é `--contra` sobre materiais gravados**, não outra passada de banco. De um
   `.jsonl` saem a fusão adotada e as duas pernas dela, remontadas sem banco e sem modelo, marcadas como
   relidas; de um `.csv/.json` sai a primeira rodada. O que não viu as mesmas consultas na mesma ordem não
   entra.

**Por quê.**

**O desenho foi um fator por vez contra a mesma linha de base**, e não fatorial, porque cada braço custa de
2 a 4 horas e as três perguntas eram independentes. O preço disso está dito: a etapa **não** responde se
dois ganhos se somam — e como nenhum dos três ganhou, a pergunta ficou sem objeto.

**O alvo do chunk saiu de medição, não de palpite.** `./teiu chunkar --simular` chunka seções reais nos
alvos candidatos e passa o resultado pelo tokenizador do próprio modelo, com o prefixo incluído. Ela
mostrou que **quem decide a truncagem é o teto, não o alvo** — um chunk chega ao máximo sempre que um bloco
sozinho estoura o alvo —, e por isso `maximo` entrou no rótulo da versão (`c2-a1200-m1800-s1`), que
`chunking.versao()` não fazia. O padrão continua mudo de propósito: `c2-a1800-s1` está carimbado em 1,2
milhão de linhas e em todos os relatórios da fase.

**A armadilha que §13 previa já era bug, não risco.** `./teiu embeddar --sem-prefixo` existia desde a etapa
6 e escrevia sob o mesmo rótulo de modelo, contra os mesmos `chunk_id`: dois experimentos no mesmo espaço
vetorial, sem sintoma. Escondido por ninguém ter usado a opção. A correção não foi uma checagem, foi uma
coluna — e com isso a invariante "vetores de uma versão só", que varria 1,2 milhão de linhas para descobrir
a mistura *depois do fato*, virou uma consulta de catálogo que confere se a amarra continua no lugar. É o
padrão da fase: quando dá para transformar uma checagem numa restrição, transforma.

**A regra de seleção da etapa 7 tem um limite, e ele foi o que escondeu o `k`.** Ela compara o padrão com o
**argmax global** e com mais ninguém, e a tolerância é medida só em MRR. Na etapa 7 o argmax era
`w 3 · k 500` — empatava em MRR, perdia recall —, a regra manteve o padrão *corretamente segundo o que ela
olha*, e o ponto `w 1 · k 200`, que domina o padrão em todas as métricas, nunca foi isolado. A saída foi
**mudar o padrão, não a regra**: mexer no critério de seleção pede medição própria, e esta etapa já tinha
três braços.

**Consequência.**

A configuração da fase não muda, exceto pelo `k`: **384 dimensões, `halfvec`, prefixo contextual,
alvo de 1.800, `ef_search` 1000, RRF com pesos 1/1 e `k` 200**. Três decisões provisórias deixam de ser
provisórias por medição — P-1, D-002 e D-019 —, e a etapa custou ~9 h de máquina para dizer, em três de
quatro frentes, "o que já estava lá está certo". É resultado, e é o mais fácil de não publicar.

O que sobra no banco são três variantes perdedoras ocupando ~11 GB (768 dim: 2.335 MB de tabela mais 2.329
de índice; sem prefixo: 1.038 mais 1.253; alvo 1.200: 2.038.602 chunks mais tabela e índice). Elas ficam
até a etapa 9 começar — descartá-las é `DELETE ... WHERE` mais `DROP INDEX` mais
`./teiu chunkar --refazer`, e ter o material gravado em `relatorios/` significa que qualquer recorte novo
sobre elas não exige remedi-las.

A pendência dos **40,3% de chunks truncados sai de circulação**: ela existia como argumento para medir um
alvo menor, e o alvo menor foi medido. O que fica no lugar é mais forte — a truncagem foi para 1,4% e o
recall de acórdão não se mexeu.

---

## D-036 — 2026-08-19 18:10 — O filtro entra dentro de cada perna; `relaxed_order` fica, a desnormalização não · vigente

Implementa **P-7** de [plano-fase-2.md](plano-fase-2.md) (etapa 9 da Fase 2), e responde as três frases que
P-7 deixou explicitamente em suspenso. Os números estão em [§18](plano-fase-2.md#18-resultados-por-etapa) e
no relatório `relatorios/fase2-filtros-20260819-1818.txt`, com as medidas cruas no `.jsonl` ao lado.

**Contexto.** Os sete filtros de §9 — data, colegiado, relator, processo, tipo de processo, tribunal e
seção — precisavam de um lugar dentro da busca. P-7 já tinha decidido o *princípio* (filtrar dentro de cada
perna, nunca sobre o resultado fundido) e deixado três perguntas para a medição: qual amarração o planner
prefere, quando ignorar os índices compensa, e se vale desnormalizar `data_sessao` e `colegiado` para
`acordao_chunks`.

**Decisão, em quatro partes.**

1. **Os filtros moram num módulo só** — [`filtros.py`](../src/teiu/filtros.py) —, e as duas pernas, a
   listagem sem consulta e a API da etapa 10 leem dali. `busca_lexical.buscar` e `busca_vetorial.buscar`
   ganharam `filtros=` e o põem **dentro** da CTE que tem o `LIMIT k`.
2. **A amarração padrão é `semi`** (`acordao_id IN (SELECT ...)`), que é o que P-7 escreve. `exists` e
   `junta` continuam montáveis e medidas — as três empatam dentro do ruído.
3. **`hnsw.iterative_scan = 'relaxed_order'` fica**, e só é ligado quando há filtro **dentro** da CTE.
4. **A desnormalização não se faz.** A reserva de P-7 continua reserva, agora com número em vez de
   suspeita.

**Por quê — as três perguntas, respondidas.**

*Qual amarração.* Nenhuma. Sobre sete cenários e três consultas, a maior diferença entre `semi`, `exists` e
`junta` é **menor que o piso de ruído que a própria rodada mede** (ver abaixo) — o Postgres normaliza as
três para a mesma semi-junção. Fica `semi` por ser a que P-7 escreveu, e as outras duas ficam no código
porque foi medindo as três que se soube que a escolha não importa; apagá-las transformaria um fato medido
numa suposição.

*Quando ignorar os índices compensa.* **O planner decide sozinho, e decide certo.** Em "um processo" (13
acórdãos, 442 chunks) ele larga o GIN e entra por `acordaos_processo_idx` cruzando com `chunks_acordao_idx`;
na perna vetorial ele larga o **HNSW** e varre os 442 vetores por chave primária. É literalmente a frase de
P-7 — "o caminho mais rápido é ignorar os dois índices e varrer os chunks daquele conjunto" — acontecendo
sem que ninguém a programe. Não há `enable_*` a forçar nem dica a dar.

*Se vale desnormalizar.* **Não.** Por dentro do plano, a subárvore de `acordaos` responde por **4,2%** do
tempo mediano das consultas com junção (48 medidas) — e esse número é **estável entre rodadas**: 3,6%, 4,3%
e 4,2% em três execuções do comando. O gatilho declarado era 20%. Reescrever 5.897 MB de `acordao_chunks`
para comprar ~4% de uma consulta de 25 ms, e ainda alargar a linha que já não cabe nos 128 MB de
`shared_buffers`, é otimização que não se paga.

**O primeiro achado que não estava sendo procurado: `iterative_scan` não é detalhe de configuração.** Em
"colegiado num ano" — Plenário em 2026, 2,1% dos acórdãos, o ponto em que o HNSW **ainda é usado** e o
filtro **já morde** — o índice com `iterative_scan = off` devolve **2 dos 20** vizinhos pedidos.
`relaxed_order` devolve 20, e cobra 6,6 ms contra 3,0 ms. É o cenário que faz a diferença entre uma busca
filtrada e uma página quase vazia, e ele não estava na primeira escada: os degraus vizinhos ("colegiado num
mês" e "um colegiado inteiro") não o mostram, porque num o planner larga o índice e no outro o filtro é
largo demais para atrapalhar.

**O segundo, e ele mudou como o veredito é apurado: nem toda conta desta matriz tem o mesmo valor
probatório.** O bloco A com `semi` e o bloco C com `relaxed_order` são a **mesma consulta com a mesma
configuração**, medidas em momentos diferentes da rodada; comparar as duas mede o piso de ruído de graça. O
resultado é que as contagens de blocos batem **na unidade** (52.374 contra 52.374) enquanto o tempo varia
até **2,9×**: o trabalho é idêntico, o que muda é quanto dele estava em `shared_buffers`. Por isso a segunda
conta do bloco D — a diferença entre o par de mesma seletividade — **não decide**: ela é a subtração de duas
medidas de tempo e oscilou 5,1%, 18,9% e 7,5% em três rodadas, encostando no gatilho de 20% numa delas. A
fatia do plano é uma razão *dentro de uma execução só*, em que numerador e denominador viveram o mesmo
estado de cache, e é ela que sustenta a decisão. `veredito_desnormalizar` passou a exigir que a diferença do
par esteja **acima do piso de ruído medido** antes de contar — sem isso, o mesmo comando trocaria de lado
entre duas execuções.

**E o erro de P-7 tem tamanho medido.** Filtrar depois do `LIMIT 20`, que é o que P-7 proíbe, perde
resultado em **todas** as consultas de **todos** os cenários com junção: "um colegiado inteiro" (13,1% dos
acórdãos, o filtro mais largo da escada) devolve 10 de 20 na lexical e 5 de 20 na vetorial; "colegiado num
ano" devolve 1 e 0. Não é degradação de qualidade, é a página vazia.

**Descartado no caminho.** *Desnormalizar para `chunk_embeddings_384`* em vez de para `acordao_chunks`: a
tabela de embeddings **não tem `acordao_id`**, e por isso a perna vetorial paga dois saltos (embeddings →
chunks → acórdãos) onde a lexical paga um. Desnormalizar para `acordao_chunks`, que é o que P-7 propõe,
removeria só o segundo salto e não o primeiro — ou seja, resolveria menos do que a frase de P-7 sugere,
mesmo se a medição tivesse pedido. Fica registrado porque é o que reduz ainda mais o apelo da reserva.

**Consequência.** `./teiu buscar` ganhou os sete filtros e, **sem consulta**, vira a listagem por data com
paginação por keyset de verdade — o único caminho da fase em que ela é honesta, porque a ordem por
`data_sessao` é estável sobre o corpus inteiro e o escore de RRF não é ([P-10](plano-fase-2.md)). `./teiu
explicar` é o comando que refaz esta medição inteira em **1,3 min** — barato o bastante para ter rodado
quatro vezes, que é como o ruído apareceu. Os 245 testes passam (24 novos) e as 17 invariantes continuam
passando.

Duas latências ficam anotadas como pendência e não como decisão: **"relator num ano" (~60–167 ms) e
"colegiado num mês" (~45–65 ms) na perna vetorial**, contra 2,3 ms sem filtro. São as duas faixas ruins pelo
mesmo motivo por lados opostos — o filtro não é seletivo o bastante para o planner largar o HNSW, nem largo
o bastante para o índice não ter de varrer muito. Estão dentro do orçamento de 300 ms de P-5, e são o
primeiro lugar a olhar se o p95 da etapa 10 decepcionar.

## D-037 — 2026-08-19 20:22 — A API de §10, a paginação de P-10, e o que a latência do caminho servido revelou · vigente

**Contexto.** A etapa 10 fecha a Fase 2. As peças da busca existiam todas — as duas pernas desde as etapas
4 e 6, a fusão desde a 7, os filtros desde a 9 —, e nenhuma delas tinha sido posta junto no caminho que um
usuário atravessa. A pergunta da etapa não era "a busca funciona": era **o que ela entrega quando é servida**,
que é uma pergunta diferente e nunca tinha sido feita.

**Decisão.**

**1. A busca híbrida servível é um módulo próprio, e ele reusa a fusão da avaliação.** `src/teiu/busca.py`
roda as duas pernas com os filtros dentro ([D-036](#d-036)), funde com a **mesma** `fusao.fundir` de §8 e
monta a página. Não há uma segunda implementação da fusão: se houvesse, o número que a avaliação mede
deixaria de ser o número que a API entrega no dia em que uma das duas mudasse.

**2. A paginação é dentro do conjunto recuperado, como P-10 escreve, e a resposta declara o limite em três
campos.** `recuperados` é o tamanho do conjunto fundido, `teto` é quanto cada perna trouxe (200) e `no_teto`
diz se alguma delas encheu. Os três, e não só o primeiro, porque "recuperei 200" é ambíguo entre "achei
exatamente 200" e "parei em 200".

**3. A página se hidrata sozinha.** As pernas rodam sem texto; o texto, a sequência e a âncora do acórdão
vêm numa consulta só, sobre os `chunk_id` **da página**. Medido: a página 5 custa **2,57 s** contra 2,80 s
da página 1 — a promessa de P-10 se paga, e a diferença entre as duas é ruído.

**4. A perna vetorial ausente é um estado, não um erro.** Sem torch, sem placa ou com o corpus a meio
embeddar, a API sobe, responde com a perna lexical e declara isso em `aviso` e em `/saude`. Daí
`requirements-api.txt` ser separado de `requirements-ml.txt`: API sem modelo é instalação legítima.

**5. `ef_search` passa de 100 para 1000 no padrão, e `busca_vetorial.EF_SEARCH` deixa de discordar da
configuração adotada.**

**Por quê.**

**O número da entrega, e ele é o mesmo que a fase vinha medindo.** Numa passada única sobre as 2.423 teses,
na configuração adotada — 384 dimensões, alvo 1.800, com prefixo, RRF `k` 200, pesos 1/1, `ef_search` 1000:

| | r@1 | r@20 | **MRR** | **nDCG@10** | r@20 trecho |
|---|---:|---:|---:|---:|---:|
| **a fusão, como a avaliação a lê (300 trechos)** | **21,1%** | **53,8%** | **0,299** | **0,330** | **36,0%** |
| **a fusão, como a API a lê (200 trechos, P-10)** | 21,0% | 53,3% | 0,297 | 0,326 | 35,0% |
| a perna lexical — a régua de [D-031](#d-031) | 6,1% | 39,7% | 0,137 | 0,163 | 19,6% |
| a perna vetorial, `ef_search` 1000 | 18,6% | 46,8% | 0,257 | 0,285 | 29,5% |

**A paginação de P-10 custa meio ponto de recall@20 e 0,002 de MRR.** Ler 200 em vez de 300 é a única
diferença entre as duas primeiras linhas, e ela é medida sem uma segunda passada de banco: as pernas ordenam
antes de cortar, então os 200 primeiros de uma lista de 300 são exatamente os 200 que um `LIMIT 200` traria.
É o que `./teiu avaliar --varrer --ler 200` faz.

**A latência é o que a etapa achou, e ela está 9× acima do orçamento de P-5.** Sem filtro: **p50 de 2,80 s e
p95 de 5,03 s**, contra os 300 ms de P-5. A decomposição diz para onde olhar, e não é para onde a etapa 9
apontava:

| | p50 | lexical | vetorial | embeddar | conectar | montagem | HTTP |
|---|---:|---:|---:|---:|---:|---:|---:|
| sem filtro | **2,80 s** | **2,18 s** | 0,49 s | 23 ms | 7 ms | 26 ms | 13 ms |
| sem filtro · página 5 | 2,57 s | 2,04 s | 0,43 s | 23 ms | 7 ms | 26 ms | 12 ms |
| colegiado num ano | 0,83 s | 0,38 s | 0,28 s | 22 ms | 7 ms | 16 ms | 12 ms |
| relator num ano | **0,55 s** | 0,12 s | 0,38 s | 22 ms | 7 ms | 10 ms | 12 ms |
| só o VOTO | 0,56 s | 0,32 s | 0,16 s | 22 ms | 7 ms | 15 ms | 13 ms |

**A perna lexical é 78% da requisição**, e é ela — não o índice vetorial, não a fusão, não o framework — o
alvo de qualquer trabalho de latência nesta fase.

**O filtro acelera, e isso contradiz a leitura que a etapa 9 deixou anotada.** §18 registrou "relator num
ano" e "colegiado num ano" como os dois piores casos **da perna vetorial**, com a frase "são o primeiro lugar
a olhar se o p95 da etapa 10 decepcionar". Olhou-se, e eles são os dois **melhores** casos da requisição
inteira: 0,55 s e 0,83 s contra 2,80 s sem filtro. A observação da etapa 9 continua certa sobre o que ela
media — o filtro custa à perna vetorial — e errada como previsão, porque o filtro encolhe a perna lexical
muito mais do que cobra da vetorial. Medir uma perna não prediz a requisição.

**FastAPI, JSON e socket custam 13 ms.** Constantes nos cinco cenários, 0,5% da requisição. A escolha de
framework não está no caminho crítico, e agora isso é número e não impressão.

**Os 40 ms da perna vetorial da avaliação não existem no caminho servido, e o motivo foi isolado.** Sobre a
mesma amostra e a mesma configuração, medindo só a perna vetorial:

| | mediana | p95 |
|---|---:|---:|
| uma conexão reusada, vetorial sozinha — **é o que a avaliação faz** | **40 ms** | 64 ms |
| conexão nova por consulta, vetorial sozinha | **230 ms** | 1.110 ms |
| uma conexão, com a perna lexical rodando no meio | **1.488 ms** | 9.204 ms |

São dois mecanismos, os dois reais. O backend novo tem caches frios, e isso custa 190 ms que **não** aparecem
na coluna `conectar` — eles caem dentro do tempo da consulta. E a perna lexical, que varre 22 mil candidatos,
despeja as páginas do HNSW do `shared_buffers` de 128 MB antes de a vetorial pedir por elas. É a evidência
mais forte que o projeto já teve para a 1ª alavanca de §14.1, e ela não é sobre o índice: é sobre 128 MB de
cache contra 5.896 MB de tabela mais 1.331 MB de índice.

**Dois defeitos que só o caminho servido revelou, e nenhum dos dois dá erro.**

O primeiro: **`busca_vetorial.EF_SEARCH` continuou em 100 desde a etapa 6.** A etapa 7 mediu que 1000 devolve
4,1 dos 5,7 pontos de recall@20 que o índice custa, por 11 ms ([D-034](#d-034)) — e todas as rodadas de
avaliação passaram `--ef-search 1000` na linha de comando, então ninguém notou que o padrão discordava. O
caminho servido não passa parâmetro nenhum: ele usa o padrão, e o padrão entregava uma perna vetorial pior do
que a que a fase adotou. Mesmo modo de falha do `k` do RRF na etapa 8, e mesma correção: quando a medição
escolhe um valor, ele vira o padrão.

O segundo: **`no_teto` comparava a união das duas pernas com o teto de uma.** `recuperados` vai até o dobro de
`teto`, então a resposta diria "no teto" sempre que as duas listas discordassem bastante — inclusive quando
cada perna tivesse trazido tudo que havia. A pergunta certa é por perna.

E um terceiro, que não é da busca: **dois relatórios no mesmo minuto se sobrescreviam em silêncio.** O
carimbo de `relatorios/` tem granularidade de minuto, e `--varrer --ler 200` roda em segundos: ele apagou o
relatório da rodada de 39 minutos que o produziu. O `.csv` sobreviveu por ter outro sufixo, e por isso deu
para reconstruir. O carimbo continua em minutos — é a convenção citada na documentação inteira da fase —, mas
agora ele nunca escreve por cima: o segundo do minuto vira `-2`.

**O que foi descartado.**

*Um pool de conexões.* A conta existe e tem tamanho — 190 ms por requisição na perna vetorial —, e mesmo
assim não se faz nesta etapa: são 190 ms dentro de uma requisição de 2,8 s cuja maior fatia é outra coisa. A
alavanca fica registrada com número, para ser puxada quando a perna lexical deixar de ser o gargalo.

*Paginação por keyset na busca híbrida.* P-10 já a rejeitava por argumento; a etapa a mantém rejeitada, e
pelo motivo dele: com RRF o escore não é uma ordem estável sobre o corpus, porque depende de quais candidatos
cada perna trouxe. O caminho **sem consulta** continua com keyset de verdade, que é honesto lá porque a ordem
por data é estável.

*Ler 300 na API para casar com a avaliação.* Custaria latência nas duas pernas para comprar meio ponto de
recall@20 numa requisição que já está 9× acima do orçamento. O que se faz em vez disso é **medir** a
diferença e declará-la, que é o que a linha "como a API a lê" da tabela acima é.

**Consequência.** A Fase 2 fecha com busca híbrida servida por HTTP, recall medido em duas profundidades e
latência decomposta em seis componentes. A Fase 3 monta a interface sobre estes endpoints e recebe a âncora
de JUR07 em campos. E ela herda um número desconfortável e honesto: **a busca responde em 2,8 s, não em
300 ms**, e o que está no caminho crítico é a perna lexical de P-5, não nada do que a fase acrescentou depois
dela.

---

## D-038 — 2026-08-19 20:57 — O banco se muda de máquina por dump, não por cópia do volume · vigente

**Contexto.** A pergunta era prática: dá para usar este banco em outro computador sem repetir a preparação
dos embeddings? Dá — os vetores são linhas de tabela, não estado de máquina —, e existem dois caminhos.
Ambos foram medidos aqui antes de escolher:

| | dump `-Fc` | cópia do volume `teiu_pgdata` |
|---|---:|---:|
| Tamanho a transferir | **2,89 GB** | 11,5 GB crus (tar.gz não medido) |
| Gerar | **5 min 46 s a 7 min 15 s**, com o banco no ar | exige `docker compose stop` |
| Restaurar | **12 min 51 s** — reconstrói os índices | nada a reconstruir |
| Exige mesma versão maior, arquitetura e imagem | não | **sim, nas três** |

O banco tem 9.570 MB, dos quais ~2,1 GB são índice — 1.408 MB só do HNSW de `chunk_embeddings_384`. O dump
não os carrega: carrega o `CREATE INDEX`. É daí que sai o fator de quase 4× contra o volume.

**Decisão.** O caminho oficial é o **dump**, em dois scripts de shell: `scripts/exportar-banco.sh` e
`scripts/importar-banco.sh`. A cópia do volume fica documentada no README como alternativa, sem script.

Quatro escolhas dentro do import, todas por modo de falha conhecido:

- **Restauração serial**, sem `pg_restore -j N`. Paralelo construiria vários índices ao mesmo tempo, cada um
  querendo o `maintenance_work_mem` inteiro em memória compartilhada, contra os 3 GB de `/dev/shm` que o
  `docker-compose.yml` reserva — o mesmo modo de falha que o comentário de lá já descreve, com o Postgres
  reclamando de disco quando o que faltou foi RAM. Serial também dispensa copiar 2,9 GB para dentro do
  contêiner: o arquivo entra por stdin.
- **`PGOPTIONS` com `maintenance_work_mem` de 2 GB**, os mesmos que `./teiu indexar` pede. Sem isso o
  `CREATE INDEX` do HNSW herda os 64 MB padrão do servidor e constrói em disco.
- **`sha256` ao lado do arquivo**, escrito na exportação e conferido na importação. 2,9 GB de transferência é
  exatamente onde a corrupção silenciosa mora.
- **Destino com tabelas recusa a importação**, e só cede a `--limpar` explícito, dizendo antes quantas
  tabelas vai apagar. Restaurar por cima de um banco com dado mistura dois bancos sem sintoma.

**Por quê.** O dump vence nas três dimensões que importam para o caso de uso — transferir um terço, não
parar o serviço, e não exigir paridade de versão maior, arquitetura nem imagem entre as duas máquinas. O
preço é ~3 min de reconstrução de índice do outro lado, que é barato contra 8,6 GB a mais de transferência.

Serem scripts de shell, e não subcomandos de `./teiu`, é deliberado: a importação roda numa máquina onde o
`.venv` pode ainda não existir — e o wrapper `./teiu` recusa a rodar sem ele ([D-017](DECISOES.md)) —, e o
que estes dois fazem é operação de contêiner, não de corpus.

**O que foi descartado.** *Copiar o volume como caminho padrão*: mais rápido no restore, mas cobra parada do
banco, três paridades e 4× de transferência. *`pg_dump` em SQL puro*: maior e sem `pg_restore -l` para
conferir o archive. *Escolher o dump mais recente quando há vários na pasta*: restaurar o arquivo errado é
caro de descobrir, então vários candidatos viram pergunta e não heurística.

**Verificação.** O caminho inteiro rodou, e não só os scripts: o dump de 2.894.326.885 bytes foi restaurado
num banco de rascunho no mesmo contêiner, em 12 min 51 s. As contagens saem idênticas às do original —
102.303 acórdãos, 1.224.449 chunks, 1.195.698 vetores, 1.235.169 lexemas, um índice HNSW —, o banco
restaurado ocupa 9.357 MB contra 9.571 MB do original (a diferença é inchaço que o restore não reproduz), as
**19 invariantes** de `./teiu verificar` passam sobre ele e a busca híbrida responde com as duas pernas. O
rascunho foi apagado depois.

**Consequência.** Mudar o corpus de máquina custa um arquivo de 2,89 GB e dois comandos, sem GPU e sem
reembeddar. O que continua tendo de bater do outro lado é o **modelo**: os vetores são de
`intfloat/multilingual-e5-small` com prefixo contextual, e embeddar a consulta com outro modelo produz vetor
de outro espaço — sem erro, só com resultado ruim. As migrações 006/007 travam isso no banco, e
`./teiu verificar` reprova a mistura.

---

## D-039 — 2026-08-19 22:14 — A interface web: adaptador irmão da API, destaque do próprio analisador, e o inteiro teor em janela · vigente

**Contexto.** A Fase 3 não acrescenta recuperação nenhuma — tudo que ela mostra, a Fase 2 já sabia achar. O
que ela decide é **o que aparece, em que ordem, com que destaque e quanto se espera por isso**. Duas dessas
decisões a Fase 2 tinha adiado por escrito: o agrupamento por acórdão de
[P-6](plano-fase-2.md) e o destaque do trecho de §10. Uma terceira ela tinha **decidido errado**, e só a
medição desta fase mostrou: §10 previa que a Fase 3 receberia o texto inteiro da seção e pintaria os offsets
em cima.

**Decisão.**

**1. A interface é o adaptador irmão da API, não uma camada acima dela.** `src/teiu/web/` renderiza HTML;
`api.py` serializa JSON; os dois recebem os mesmos `Parametros` da **mesma** `web.parametros.parametros_de_busca`
e chamam a mesma `busca.hibrida`. A interface nunca faz requisição HTTP à própria porta. A assinatura de
`GET /busca` saiu de `api.py` e virou essa dependência — dezessete nomes, defaults e limites num lugar só.

**2. O destaque sai do mesmo analisador que casou.** `ts_headline` com a configuração `pt_unaccent` e com a
`tsquery` que a perna lexical montou, aplicado ao **chunk** e com `HighlightAll`. Nunca à seção, nunca por
`to_tsquery`, nunca por casamento de substring no Python.

**3. O inteiro teor abre em janela, e a API ganha `de_char`/`ate_char`.** A janela padrão é o trecho mais
6.000 caracteres de cada lado; ampliar e pedir a seção inteira são explícitos, com o tamanho escrito antes
do clique.

**4. Não se agrupa por acórdão; marca-se a repetição.** É a resposta ao que P-6 da Fase 2 deixou "para a
apresentação".

**5. Filtro é vocabulário fechado onde o corpus é fechado.** `colegiado`, `relator`, `tipo_processo` e
`secao` viram lista com a contagem ao lado, derivada do corpus e calculada uma vez na subida.
`processo` e as datas continuam campo livre. `tribunal` sai da tela — um valor só — e continua na API.

**6. Campo ausente é dito, não escondido.** Acórdão sem `url_processo` não gera `href`; sem `data_sessao`
não imprime data.

**7. Tudo funciona sem JavaScript. O HTMX entra em dois lugares e nada depende dele.** Isto **estreita a
premissa 5** do plano de desenvolvimento, que escrevia "templates + HTMX" como o mecanismo padrão: aqui ele
passa a ser o incremento de dois casos — o indicador durante a espera, e a ampliação da janela de leitura
sem perder a posição. Os dois caminhos renderizam o **mesmo HTML**, porque o HTMX recorta com `hx-select` o
mesmo fragmento que a navegação comum entregaria; não há um segundo caminho de render no servidor.

**8. A interface nasce em `127.0.0.1` e serve `robots.txt` com `Disallow: /`.**

**9. Erro é página nas rotas de página e JSON nas rotas de JSON** — por caminho, nunca por `Accept`.

**Por quê.**

**O desenho do inteiro teor que a Fase 2 previu não sobrevive à distribuição do corpus.** Do ponto de vista
de um trecho sorteado — que é o caminho real, alguém clica num resultado —, a seção que o contém tem:

| | chars |
|---|---:|
| p50 | 33.051 |
| p90 | **189.921** |
| p99 | 743.027 |
| máximo | **2.151.868** |
| acima de 100 KB | **20,63% dos trechos** |

Um em cada cinco cliques baixaria mais de 100 KB. **E o custo não é do banco**: ler os 2,1 MB da maior seção
custa 10 ms, e a janela de 20.000 custa 17 ms. Quem paga são a rede e o navegador. Medido no pior caso do
corpus, pela porta da interface: **9.542 B contra 2.217.723 B**.

**A mesma medição pegou um segundo caso, e §10 da Fase 2 o tinha escrito ao contrário.** Aquele texto diz
que mandar as fronteiras de todos os chunks junto "custa alguns inteiros" — certo por chunk, **errado por
seção**: a pior tem 1.639 chunks, e a lista deles pesava **190 KB de JSON contra 41 KB de texto**. Com a
lista podada para a janela, a mesma requisição caiu de 220.097 B para 45.947 B. É o modo de falha que a
Fase 2 encontrou duas vezes — o `k` do RRF na etapa 8, o `iterative_scan` na 9: escolha certa no eixo em que
foi medida, nunca medida no eixo em que passou a doer.

**O destaque por substring mentiria sobre o motivo do resultado.** Na busca "sobrepreço em contrato de obra
pública" sobre o corpus real, as 144 marcas de uma página são 122 `sobrepreço`, 13 `Sobrepreço`, 8
`sobrepreços` e 1 `Sobrepreços`: **22 delas um substring não pegaria**. O que casou foi o radical
`sobreprec`, e é ele que a fusão ordenou — destacar outra coisa seria exibir uma explicação falsa do
ranking, no produto cuja premissa inteira é rastreabilidade.

**`HighlightAll` não é detalhe de configuração: é o que mantém JUR07 de pé.** O padrão do `ts_headline`
devolve fragmentos com elisão, e aí o texto na tela deixaria de ser `secao.texto[char_inicio:char_fim]`.
Conferido em 300 chunks: com `HighlightAll`, tirar as marcas devolve o literal em 300 de 300.

**O agrupamento não se paga porque a página já é quase toda de acórdãos distintos.** Quarenta buscas reais,
página de 20: **16 acórdãos distintos de mediana** (11 a 19). Agrupar seria caixa em volta de item solitário
em quase toda página, e cobraria onde dói — obrigaria a inventar um escore de grupo, que não é o RRF que a
Fase 2 mediu. O caso real é a repetição ocasional: o máximo medido foi 7 trechos de um acórdão só, e a marca
resolve isso sem estrutura.

**O vocabulário é curto o bastante para virar lista.** `tribunal` 1, `colegiado` 3, `secao` 8, `relator`
**17**, `tipo_processo` **36**, contra `unidade_tecnica` com 764 — que por isso fica de fora. Numa API,
`relator` casando por trecho do nome é o desenho certo; numa tela com 17 valores, a lista **é** a resposta, e
digitar deixa de ser uma forma de errar em silêncio.

**A âncora tem buracos, e eles são poucos e nomeáveis.** Em 102.303 acórdãos: **185** sem `processo` e
`url_processo`, **31** sem `data_sessao`, e **73.396 (71,7%)** sem `sumario`. Os dois primeiros números são
pequenos demais para aparecer num teste feito à mão e frequentes demais para não aparecer em uso; o terceiro
tira o sumário de estrutura do cartão de resultado e o põe como bônus.

**A espera é o risco nº 1 da fase, e ela não é de interface.** Sobre enunciados do gabarito — o texto mais
parecido com o que alguém digitaria numa caixa de busca jurídica —, a busca custa **p50 de 3,46 s, p95 de
7,70 s e máximo de 21,88 s**, contra os 2,80 s que a etapa 10 da Fase 2 mediu nos cenários dela. Não é
contradição: é outro conjunto de consultas, e é o desta fase que importa. A cauda é o achado. Nada disso é
novidade sobre *onde* o tempo está — 78% na perna lexical, desde [D-037](#d-037) —, e a fase não conserta
isso. O que ela faz é não tratar a espera como detalhe de estilo: a tela diz o que está fazendo, quanto
costuma levar, e mostra o tempo de cada perna no rodapé de toda busca.

**O que foi descartado.**

*Negociação de conteúdo por `Accept`.* A mesma URL devolvendo JSON ou HTML conforme o cabeçalho transforma
"cole este link para alguém" numa promessa condicional, e faria o erro que a pessoa vê ser um objeto
diferente do erro que se reproduz no `curl`. Endereços diferentes para coisas diferentes:
`/acordaos/{id}` é JSON, `/acordaos/{id}/ler` é página.

*A interface chamando a própria API por HTTP.* Segunda serialização, segundo socket e — o que custa — uma
segunda leitura da query string, que é onde as duas divergiriam sem dar erro.

*Um segundo caminho de render para os fragmentos do HTMX.* `hx-select` recorta do lado do cliente o mesmo
HTML que a navegação comum entrega. Um endpoint de fragmento economizaria alguns KB e criaria o segundo
caminho que P-2 existe para não ter.

*Etapa de build.* Sem npm, sem bundler. O custo de um build não é o build: é passar a ser mais uma coisa que
precisa estar certa para o produto subir, contra a promessa de "reprodutível por um comando" da Fase 0.

*`unidade_tecnica` como filtro.* 764 valores não são vocabulário, são catálogo — e uma lista de 764 itens não
responde nada antes do clique.

**Consequência.** A busca deixa de exigir que se fale HTTP. E a decisão de **LGPD** para de poder ser
adiada por falta de superfície: existe agora uma tela que faz busca full-text sobre nomes de pessoas, e o
que separa ela de estar exposta é um `--host`. Enquanto a decisão não vier, a interface é local e não
indexável — o código não a toma no lugar do dono, mas também não deixa um `0.0.0.0` distraído virar índice
de busca público.

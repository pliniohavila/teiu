# Teiú — instruções para o Claude Code

Plataforma de análise de jurisprudência do TCU com rastreabilidade total. Visão geral e como rodar:
[README.md](README.md). Plano por fases: [docs/plano-desenvolvimento.md](docs/plano-desenvolvimento.md).

Fuso de referência para toda data e hora escrita na documentação: **horário de Brasília (UTC−3)**, que é o
fuso desta máquina. Pegue a hora real do ambiente (`date`) no momento de escrever — nunca invente.

## Status corrente

`docs/STATUS.md` guarda um **snapshot do momento** — não histórico — do progresso da tarefa em andamento. É
sobrescrito, não anexado.

- **"status atual" / "onde paramos"** → ler `docs/STATUS.md` primeiro (seção "Onde parou"). Cruzar com
  `git log`/`git status` a partir do commit anotado lá, só para pegar trabalho feito depois do último
  snapshot. Não reler a documentação de fases inteira do zero.
- **"atualizar status"** (ou ao fechar uma tarefa) → reescrever `docs/STATUS.md` (sobrescrever a seção
  "Onde parou" atual, não acrescentar nela): a seção corrente vira `## Onde parou (leva anterior,
  AAAA-MM-DD HH:MM)` logo abaixo, e a nova entra no topo como `## Onde parou`. Isso cria um histórico curto
  e rolante, mais recente primeiro — não é preciso guardar todas as levas para sempre; comprimir ou podar
  levas antigas quando o arquivo ficar grande é aceitável (o histórico completo de verdade é o `git log`
  mais o `DECISOES.md`).
- **"Próxima tarefa"**: aponta o próximo item claro a fazer. Atualizado a cada leva — marcar o que foi
  concluído, apontar o que vem depois.
- **"Pendências abertas"**: lista viva de limitações e dívidas conhecidas. Ao resolver uma, marcar com
  `~~texto~~ — resolvido em AAAA-MM-DD` em vez de apagar (mantém rastreabilidade de que aquilo existiu e
  foi tratado); acrescentar as novas encontradas no caminho.
- `docs/STATUS.md` não substitui o plano: ele aponta a tarefa corrente e a próxima. O "porquê" de cada fase
  concluída mora em [docs/plano-desenvolvimento.md](docs/plano-desenvolvimento.md) e nos planos de fase
  (`docs/plano-fase-N.md`), não aqui — assim como as medições que cada fase produziu.

As caixas de `## Fases` do plano de desenvolvimento seguem a mesma disciplina: marcar `- [x]` é afirmar que
existe verificação (comando rodou, teste passou, medição existe), não que o código foi escrito.

## Decisões

`docs/DECISOES.md` guarda o histórico — **append-only**, nunca sobrescrito — de decisões de produto e
arquitetura tomadas durante o desenvolvimento (o quê foi decidido, por quê, o que foi descartado no
caminho). Entradas antigas não são reescritas nem removidas: uma decisão revertida é **marcada** como
superada, com nota apontando a substituta, preservando o texto original.

Sempre que uma decisão de produto ou arquitetura for tomada durante uma tarefa — escolha de
biblioteca/stack, rejeição deliberada de uma sugestão (de mockup, handoff, ou do próprio usuário),
trade-off resolvido a favor de uma opção — acrescente uma entrada nova antes de encerrar a tarefa, **mesmo
sem o usuário pedir explicitamente**.

**Formato adotado neste projeto**, que diverge da convenção genérica em um ponto (ver
[D-027](docs/DECISOES.md)):

- Entradas são numeradas `D-NNN`, com numeração estável, e vão no **fim** do arquivo — ordem cronológica
  crescente, não no topo. O número é o identificador citado em código, commits e nos demais documentos;
  inverter a ordem ou renumerar quebraria essas referências.
- Cabeçalho: `## D-NNN — AAAA-MM-DD HH:MM — título · vigente`, onde o status é **vigente**, **provisória**
  (adotada para destravar, com revisão marcada) ou **superada por D-MMM**. Entradas anteriores a D-027 não
  têm hora no cabeçalho e não devem ser reescritas para ganhá-la.
- Corpo: **Contexto**, **Decisão**, **Por quê**, **Consequência** — e **Revisão** quando for provisória.

**Rotação por tamanho**, só quando o arquivo crescer muito (~1500 linhas): antes de acrescentar uma
entrada, mover o bloco mais antigo para `docs/DECISOES-ARQUIVO-NN.md` (`NN` sequencial), copiado sem
reescrever nem resumir, com um cabeçalho curto dizendo o intervalo de datas coberto. `DECISOES.md` fica com
um parágrafo apontando para o(s) arquivo(s) de arquivo.

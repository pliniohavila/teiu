# Projeto Teiú

Primeiros objetivos funcionais:

1. Interface Web/API
2. Começar pelo TCU, com as seguintes funcionalidades abaixo implementadas

## 1. Indexação e busca

- **JUR01:** Indexação de acórdãos por tribunal e órgão colegiado.
- **JUR02:** Busca full-text + busca por metadados (processo, relator, data, turma).
- **JUR03:** Filtro temporal parametrizável (não fixo em N anos — qualquer intervalo).
- **JUR04:** Filtro por tribunal, turma, câmara, especialidade.

## 2. Organização de entendimento jurisprudencial

- **JUR05:** Linhas de entendimento por assunto (ex.: "reajuste de contratos administrativos").
- **JUR06:** Agrupamento por tribunal + colegiado (turma específica em cada tribunal).
- **JUR07:** Âncora de citações — cada assertiva vinculada a um acórdão específico (número do processo,
  relator, data da sessão, link ao PDF/texto completo, trecho literal/quote).
- **JUR08:** Rastreabilidade — qual acórdão originou qual tese.

## 5. Validação de teses jurídicas (MVP)

- **JUR15:** Input: descrição de tese (texto livre). Output: `consolidado`, `divergente`, `inovador`
  — com ligação aos acórdãos que sustentam a classificação.

  ## 7. Exportação e citação

- **JUR20:** Exportação de pesquisa com todas as citações verificáveis (DOCX, PDF, JSON) — cada citação
  com link permanente ao acórdão.
- **JUR21:** Geração automática de referências bibliográficas (ABNT).


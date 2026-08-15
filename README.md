# Teiú

Plataforma de análise de jurisprudência com rastreabilidade total: toda assertiva vinculada a um acórdão
específico, com número do processo, relator, data da sessão, trecho literal e link permanente.

V1: **TCU**, acórdãos de **2022 em diante**, via API e interface web.

## Documentação

| Documento | Conteúdo |
|---|---|
| [docs/STATUS.md](docs/STATUS.md) | Estado atual — comece por aqui |
| [docs/plano-desenvolvimento.md](docs/plano-desenvolvimento.md) | Fases, modelo de dados, riscos |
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

./teiu migrar                 # aplica as migrações
./teiu manifesto              # lê o manifesto do TCU e registra os arquivos
./teiu ingerir --ano 2024     # baixa e carrega um ano (~400 MB)
./teiu medir                  # relatório de medição
```

Os CSVs baixados ficam em `dados/` e os relatórios em `relatorios/`; ambos fora do versionamento.

O wrapper `./teiu` usa o interpretador de `.venv` e põe `src/` no `PYTHONPATH`; não é preciso ativar o
virtualenv. Ver [D-017](docs/DECISOES.md).

## Estrutura

```
migrations/       SQL versionado, aplicado em ordem por `./teiu migrar`
src/teiu/
  config.py       configuração por variáveis de ambiente
  db.py           conexão e runner de migrações
  manifesto.py    leitura do manifesto de arquivos do TCU
  download.py     download com cache em disco
  limpeza.py      remoção de HTML preservando parágrafos
  ingestao.py     parsing do CSV e carga no Postgres
  medicao.py      relatório de medição
  cli.py          linha de comando
```

## Consumo dos dados do TCU

A ingestão lê o manifesto oficial e baixa somente os arquivos ali listados — nunca varre o site. As
requisições se identificam com um `User-Agent` próprio. Ver
[docs/referencias-externas.md §1.4](docs/referencias-externas.md) e
[D-006](docs/DECISOES.md) / [D-015](docs/DECISOES.md).

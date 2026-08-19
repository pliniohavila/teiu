"""As invariantes de `./teiu verificar` — o que dá para provar sem banco.

A varredura completa custa minutos e roda no comando; o que estes testes pegam é
a classe de defeito que só aparece **em produção, no fim da varredura**: uma
checagem que nem chega a executar. Foi o que aconteceu na etapa 8 — a invariante
nova usava `LIKE '%versao_pipeline%'` e o psycopg leu o `%` como marcador de
parâmetro, derrubando o comando inteiro depois de todas as outras já terem
rodado.
"""

from __future__ import annotations

import re

from teiu import verificacao

# O que o psycopg aceita: `%(nome)s` como parâmetro nomeado e `%%` como um
# literal escapado. Qualquer outro `%` é erro na hora de executar.
_MARCADOR = re.compile(r"%(\([a-z_]+\)s|%)")


def test_todo_percentual_de_sql_e_parametro_ou_escapado():
    for checagem in verificacao.CHECAGENS:
        resto = _MARCADOR.sub("", checagem.sql)
        assert "%" not in resto, (
            f"a checagem {checagem.nome!r} tem um % que o psycopg vai ler como "
            f"marcador de parâmetro — ela morre ao executar, e depois das outras"
        )


def test_toda_checagem_diz_o_que_significa_falhar():
    """O número sozinho não é invariante: `3` só quer dizer alguma coisa junto de
    "três vetores de seção que P-3 declarou não cobrir". A descrição é parte da
    checagem, e não do relatório."""
    for checagem in verificacao.CHECAGENS:
        assert checagem.nome and checagem.explicacao
        assert len(checagem.explicacao) > 20


def test_as_invariantes_da_variante_existem():
    """As duas que a etapa 8 acrescentou, e que fecham a armadilha de dois
    experimentos dividindo o mesmo espaço vetorial: a chave estrangeira composta
    (que impede escrever a mistura) e o predicado do índice (que impede lê-la)."""
    nomes = {c.nome for c in verificacao.CHECAGENS}
    assert "variante presa ao chunk" in nomes
    assert "índice isola a variante" in nomes
    assert not ({"variante presa ao chunk", "índice isola a variante"}
                & verificacao.APENAS_AVISO), "as duas são falha, não aviso"

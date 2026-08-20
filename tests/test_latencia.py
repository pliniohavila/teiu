"""A medição do caminho servido — o pedaço dela que é função pura.

O que se prova aqui é a **ordem**, e ela existe por um erro real: a primeira
versão da medição de HTML da Fase 3 rodava a rodada de JSON inteira e depois a
de HTML, sobre as mesmas consultas. O resultado foi limpo, consistente e errado
— o HTML apareceu mais rápido que o JSON em quatro dos cinco cenários, porque
encontrava quentes as páginas que a rodada anterior acabara de trazer.

O remédio é o mesmo da etapa 9 da Fase 2: alternar, para que os dois modos vejam
a mesma mistura de frio e quente. É uma propriedade do laço, e um teste dela não
precisa de servidor nenhum.
"""

from __future__ import annotations

import pytest

from teiu import latencia

pytest.importorskip("httpx")


class ClienteFalso:
    """Registra o que foi pedido, na ordem, e devolve o mínimo que cada medidor
    lê. Não simula latência: o que se testa é a sequência, não o relógio."""

    def __init__(self):
        self.caminhos: list[str] = []

    def get(self, caminho, params=None):
        self.caminhos.append(caminho)
        return self

    def raise_for_status(self):
        return None

    def json(self):
        return {"itens": [], "pernas": [], "segundos": 0.0,
                "recuperados": 0, "acordaos": 0}

    @property
    def content(self):
        return b"x"

    @property
    def text(self):
        return ""


def test_as_duas_medicoes_se_alternam_consulta_a_consulta():
    """Sem alternar, a segunda rodada mede o cache que a primeira encheu."""
    cliente = ClienteFalso()
    cenario = latencia.cenarios()[0]
    json_, html = latencia.medir_par_por_http(
        "http://x", [f"c{i}" for i in range(6)], cenario,
        aquecimento=0, cliente=cliente)

    # Seis consultas, doze requisições: par ímpar, par ímpar, par ímpar.
    assert cliente.caminhos == ["/busca", "/", "/", "/busca"] * 3, (
        "o par troca de ordem a cada consulta")
    assert len(json_.medidas) == len(html.medidas) == 6, (
        "cada modo mede toda consulta, e não metade delas")


def test_o_aquecimento_descarta_dos_dois_e_nao_de_um():
    """Descartar o aquecimento de um modo só o poria em desvantagem exatamente
    nas consultas mais caras da rodada."""
    cliente = ClienteFalso()
    json_, html = latencia.medir_par_por_http(
        "http://x", [f"c{i}" for i in range(5)], latencia.cenarios()[0],
        aquecimento=2, cliente=cliente)
    assert len(json_.frias) == len(html.frias) == 2
    assert len(json_.medidas) == len(html.medidas) == 3

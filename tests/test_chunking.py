"""Invariantes do chunker. Nenhum banco: tudo função pura."""

from __future__ import annotations

import pytest

from teiu import chunking


def paragrafos(n: int, tamanho: int = 115) -> str:
    return "\n\n".join(f"P{i:03d} " + "palavra " * (tamanho // 8) for i in range(n))


def conferir_invariantes(texto: str, chunks, maximo=chunking.MAXIMO) -> None:
    assert chunks == sorted(chunks), "chunks fora de ordem"
    for ini, fim in chunks:
        assert 0 <= ini < fim <= len(texto), f"offsets fora de faixa: {ini}..{fim}"
        assert fim - ini <= maximo, f"chunk de {fim - ini} chars excede {maximo}"
    for anterior, atual in zip(chunks, chunks[1:]):
        # Entre um chunk e o seguinte só pode sobrar separador. Com sobreposição
        # a fatia sai vazia; sem ela, sobra o "\n\n" que separava os parágrafos.
        assert texto[anterior[1]:atual[0]].strip() == "", "conteúdo entre chunks"
    for ini, fim in chunking.blocos(texto, maximo):
        assert any(c_ini <= ini and fim <= c_fim for c_ini, c_fim in chunks), (
            f"bloco {ini}..{fim} não está inteiro em nenhum chunk"
        )


def test_secao_vazia_nao_gera_chunk():
    assert chunking.chunkar("") == []
    assert chunking.chunkar("   \n\n  \n ") == []


def test_secao_curta_vira_um_chunk_so():
    texto = "VISTOS, relatados e discutidos estes autos de tomada de contas."
    chunks = chunking.chunkar(texto)
    assert len(chunks) == 1
    assert texto[chunks[0][0]:chunks[0][1]] == texto


def test_fatia_e_literal():
    texto = paragrafos(60)
    for ini, fim in chunking.chunkar(texto):
        fatia = texto[ini:fim]
        assert fatia == texto[ini:fim]
        assert fatia.strip() == fatia, "chunk começa ou termina em espaço"


def test_cobertura_e_limites_em_texto_tipico():
    texto = paragrafos(200)
    chunks = chunking.chunkar(texto)
    assert len(chunks) > 10
    conferir_invariantes(texto, chunks)


def test_respeita_o_alvo_na_maioria_dos_chunks():
    texto = paragrafos(200)
    chunks = chunking.chunkar(texto, alvo=1800)
    tamanhos = [f - i for i, f in chunks]
    assert max(tamanhos) <= 1800 or max(tamanhos) <= chunking.MAXIMO
    assert sum(tamanhos) / len(tamanhos) > 900, "empacotamento folgado demais"


def test_sobreposicao_existe_e_e_de_um_bloco():
    texto = paragrafos(50)
    chunks = chunking.chunkar(texto, sobrepor=1)
    assert len(chunks) > 2
    assert all(b[0] < a[1] for a, b in zip(chunks, chunks[1:])), "sem sobreposição"


def test_sem_sobreposicao_quando_pedido():
    texto = paragrafos(50)
    chunks = chunking.chunkar(texto, sobrepor=0)
    assert all(b[0] >= a[1] for a, b in zip(chunks, chunks[1:]))
    conferir_invariantes(texto, chunks)


def test_paragrafo_gigante_e_subdividido():
    # Tabela achatada pela limpeza: um parágrafo de ~80 mil caracteres, como
    # os que existem nas 30 maiores seções de 2024.
    texto = "Cabeçalho.\n\n" + " ".join(f"linha{i} valor{i}" for i in range(6000))
    chunks = chunking.chunkar(texto)
    conferir_invariantes(texto, chunks)
    assert len(chunks) > 30


def test_paragrafo_sem_espaco_nenhum():
    texto = "A" * 10_000
    chunks = chunking.chunkar(texto)
    conferir_invariantes(texto, chunks)
    assert sum(f - i for i, f in chunks) >= 10_000


def test_bloco_unico_maior_que_o_alvo_nao_trava():
    texto = "x" * 2_000 + "\n\n" + "y" * 2_000
    chunks = chunking.chunkar(texto, alvo=1800, maximo=2600)
    conferir_invariantes(texto, chunks)
    assert len(chunks) == 2


def test_rabo_curto_funde_no_anterior():
    texto = paragrafos(30) + "\n\nFim."
    chunks = chunking.chunkar(texto)
    assert (chunks[-1][1] - chunks[-1][0]) >= chunking.MINIMO
    conferir_invariantes(texto, chunks)


def test_abreviatura_nao_termina_sentenca():
    corpo = "Nos termos do art. 43 da Lei n. 8.443/1992, o relator decidiu. " * 60
    texto = corpo.strip()
    partes = chunking._por_sentenca(texto, 0, len(texto))
    for ini, fim in partes:
        pedaco = texto[ini:fim]
        assert not pedaco.startswith("43 da Lei"), "quebrou depois de 'art.'"
        assert not pedaco.startswith("8.443"), "quebrou depois de 'n.'"


def test_versao_muda_com_os_parametros():
    assert chunking.versao(1800, 1) == f"{chunking.ALGORITMO}-a1800-s1"
    assert chunking.versao(2400, 1) != chunking.versao(1800, 1)


def test_paragrafo_curto_antes_de_longo_nao_vira_chunk_sozinho():
    # Título curto seguido de argumento longo. Sem a absorção para a frente,
    # o título fecharia um chunk de ~20 caracteres.
    texto = "VOTO\n\n" + "\n\n".join("frase " * 300 for _ in range(6))
    chunks = chunking.chunkar(texto)
    conferir_invariantes(texto, chunks)
    assert all(f - i >= chunking.MINIMO for i, f in chunks), (
        f"chunk abaixo do mínimo: {sorted(f - i for i, f in chunks)[:3]}"
    )


def test_quase_nenhum_chunk_abaixo_do_minimo():
    # Alterna curto e longo, que é o padrão que produzia os 2,7% de refugo.
    blocos = []
    for i in range(80):
        blocos.append(f"Item {i}." if i % 2 == 0 else "palavra " * 250)
    texto = "\n\n".join(blocos)
    chunks = chunking.chunkar(texto)
    conferir_invariantes(texto, chunks)
    curtos = [f - i for i, f in chunks if f - i < chunking.MINIMO]
    assert not curtos, f"{len(curtos)} chunks abaixo do mínimo: {curtos[:5]}"


@pytest.mark.parametrize("alvo", [600, 1200, 1800, 2400, 3000])
def test_invariantes_valem_para_qualquer_alvo(alvo):
    texto = paragrafos(120)
    chunks = chunking.chunkar(texto, alvo=alvo)
    conferir_invariantes(texto, chunks, maximo=max(alvo, chunking.MAXIMO))

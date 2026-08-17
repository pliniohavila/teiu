"""Testes do serviço de embedding (P-2, P-11).

A divisão segue a disciplina do projeto: quase tudo aqui é puro e roda numa
instalação de 54 MB, sem torch e sem pesos. O único teste que precisa da placa é
o de `fp16` contra `fp32` — que é justamente o que §13 pede que exista — e ele
se pula sozinho onde não houver GPU.
"""

from __future__ import annotations

import math

import pytest

from teiu import embedding
from teiu.embedding import (Chunk, Concordancia, Embeddador, EmbeddadorE5,
                            EmbeddadorFalso, com_reducao_de_lote, concordancia,
                            cosseno, eh_falta_de_memoria, normalizar,
                            texto_do_chunk, vizinhos_proximos)

# Amostra fixa para a comparação de precisão. Fixa de propósito: o teste de
# regressão de §13 tem de comparar as mesmas frases a cada execução, senão uma
# reprovação não distingue "a meia precisão degradou" de "sorteou outro texto".
FRASES = [
    "É irregular a contratação direta por inexigibilidade sem demonstração da "
    "singularidade do objeto e da notória especialização do contratado.",
    "A responsabilidade do gestor por dano ao erário é solidária com a empresa "
    "contratada quando comprovado o conluio para a prática de sobrepreço.",
    "O prazo de prescrição da pretensão punitiva do TCU é de cinco anos, "
    "contados da data da irregularidade.",
    "A ausência de pesquisa de preços prévia à contratação caracteriza falha "
    "grave e enseja a aplicação de multa ao responsável.",
    "O parcelamento do objeto é obrigatório quando técnica e economicamente "
    "viável, para ampliar a competitividade do certame.",
    "A exigência de atestado de capacidade técnica com quantitativos mínimos "
    "superiores a cinquenta por cento do objeto restringe a competitividade.",
    "É vedada a participação de empresas em consórcio quando a licitação não "
    "houver previsto essa possibilidade no edital.",
    "A aposentadoria concedida com base em tempo de serviço fictício deve ser "
    "considerada ilegal, negando-se o registro do ato.",
    "O pagamento antecipado sem garantia contratual configura risco ao erário "
    "e contraria o regime de execução previsto no contrato.",
    "A fiscalização de contratos de obras exige a designação formal de "
    "servidor com qualificação técnica compatível com o objeto.",
    "O aditivo contratual que altera o objeto além dos limites legais de vinte "
    "e cinco por cento é nulo de pleno direito.",
    "A tomada de contas especial deve ser instaurada imediatamente após "
    "esgotadas as medidas administrativas de cobrança do débito.",
    "O convênio cujo objeto não foi executado enseja a devolução integral dos "
    "valores repassados, atualizados monetariamente.",
    "A terceirização de atividades finalísticas da administração pública "
    "caracteriza burla ao concurso público.",
    "É indevido o pagamento de auxílio-moradia a servidor que possui imóvel "
    "residencial na localidade de exercício do cargo.",
    "A dispensa de licitação por emergência fabricada pela inércia do gestor "
    "não afasta a responsabilidade pela contratação irregular.",
]


# ---------------------------------------------------------------- puras: álgebra

def test_normalizar_devolve_vetor_unitario():
    vetor = normalizar([3.0, 4.0])
    assert math.isclose(math.sqrt(sum(v * v for v in vetor)), 1.0, abs_tol=1e-12)
    assert math.isclose(vetor[0], 0.6) and math.isclose(vetor[1], 0.8)


def test_normalizar_nao_divide_por_zero():
    assert normalizar([0.0, 0.0]) == [0.0, 0.0]


def test_cosseno_reconhece_o_mesmo_vetor_em_escalas_diferentes():
    assert math.isclose(cosseno([1.0, 0.0], [7.0, 0.0]), 1.0)
    assert math.isclose(cosseno([1.0, 0.0], [0.0, 1.0]), 0.0, abs_tol=1e-12)
    assert math.isclose(cosseno([1.0, 0.0], [-1.0, 0.0]), -1.0)


def test_cosseno_recusa_dimensoes_diferentes():
    # Vale um erro em vez de um número: comparar 384 com 768 é o sintoma de ter
    # misturado dois modelos, e um número silencioso esconderia isso.
    with pytest.raises(ValueError):
        cosseno([1.0, 0.0], [1.0, 0.0, 0.0])


def test_vizinhos_exclui_o_proprio_vetor_e_ordena_por_proximidade():
    matriz = [[1.0, 0.0], [0.98, 0.2], [0.0, 1.0], [-1.0, 0.0]]
    vizinhos = vizinhos_proximos(matriz, k=2)
    assert vizinhos[0] == [1, 2]      # 0 não aparece na própria lista
    assert vizinhos[3][0] == 2        # o oposto de [1,0] tem [0,1] mais perto


# ------------------------------------------------------------ puras: concordância

def test_concordancia_perfeita_quando_as_matrizes_sao_iguais():
    matriz = [normalizar([i + 1.0, 1.0, 0.5]) for i in range(6)]
    c = concordancia(matriz, matriz, vizinhos=3)
    assert c.cosseno_minimo == pytest.approx(1.0)
    assert c.sobreposicao == pytest.approx(1.0)
    assert c.aprovada()


def test_concordancia_reprova_quando_a_ordem_dos_vizinhos_muda():
    """O caso que o cosseno sozinho não pega, e que é o motivo de a
    `Concordancia` ter duas medidas: vetores quase idênticos que ainda assim
    trocam de vizinho, porque é a ordem — não a coordenada — que a busca lê."""
    a = [[1.0, 0.0], [0.9, 0.1], [0.89, 0.11], [0.0, 1.0]]
    b = [[1.0, 0.0], [0.89, 0.11], [0.9, 0.1], [0.0, 1.0]]
    c = concordancia(a, b, vizinhos=1)
    assert c.cosseno_minimo > 0.999          # os vetores mal se moveram
    assert c.sobreposicao < 1.0              # e mesmo assim a ordem trocou
    assert not c.aprovada()


def test_concordancia_recusa_matrizes_de_tamanhos_diferentes():
    with pytest.raises(ValueError):
        concordancia([[1.0]], [[1.0], [1.0]])


def test_concordancia_de_matriz_vazia_nao_estoura():
    assert concordancia([], []).n == 0


# ----------------------------------------------------------- o embeddador falso

def test_falso_cumpre_o_protocolo_de_p2():
    assert isinstance(EmbeddadorFalso(), Embeddador)


def test_falso_respeita_a_dimensao_e_devolve_vetor_unitario():
    falso = EmbeddadorFalso(dimensao=384)
    vetores = falso.documentos(["um", "dois"])
    assert [len(v) for v in vetores] == [384, 384]
    for v in vetores:
        assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)


def test_falso_e_deterministico_entre_instancias():
    a = EmbeddadorFalso().documentos(["licitação deserta"])
    b = EmbeddadorFalso().documentos(["licitação deserta"])
    assert a == b


def test_falso_separa_textos_diferentes():
    a, b = EmbeddadorFalso().documentos(["licitação", "aposentadoria"])
    assert cosseno(a, b) < 0.5


def test_falso_aplica_os_dois_prefixos_de_tarefa():
    """A única propriedade de P-2 verificável sem o modelo real: consulta e
    documento não podem sair no mesmo ponto do espaço. Se saíssem, trocar os
    dois prefixos seria inofensivo — e a decisão inteira, decorativa."""
    falso = EmbeddadorFalso()
    texto = "responsabilidade solidária"
    assert falso.consulta(texto) != falso.documentos([texto])[0]


def test_criar_devolve_o_falso_sem_tocar_em_torch():
    assert isinstance(embedding.criar("falso"), EmbeddadorFalso)


# ------------------------------------------------------- montagem do texto

def test_texto_do_chunk_inclui_o_prefixo_contextual_por_padrao():
    montado = texto_do_chunk("TCU — Acórdão 1/2024.", "O relator votou.")
    assert montado.startswith("TCU — Acórdão 1/2024.")
    assert montado.endswith("O relator votou.")


def test_texto_do_chunk_sem_prefixo_e_so_o_texto():
    # É o botão que a etapa 8 usa para medir D-002 em vez de opinar sobre ele.
    assert texto_do_chunk("TCU — Acórdão 1/2024.", "O relator votou.",
                          com_prefixo=False) == "O relator votou."


def test_chunk_monta_o_texto_que_vai_para_o_modelo():
    chunk = Chunk(id=1, secao="VOTO", prefixo_contextual="P.", texto="T.")
    assert chunk.para_embeddar() == "P.\nT."
    assert chunk.para_embeddar(com_prefixo=False) == "T."


# --------------------------------------------------------- redução de lote

class _FaltaDeMemoria(RuntimeError):
    pass


def test_reconhece_falta_de_memoria_por_texto_e_por_nome():
    assert eh_falta_de_memoria(RuntimeError("CUDA out of memory. Tried to allocate"))

    class OutOfMemoryError(RuntimeError):
        pass
    assert eh_falta_de_memoria(OutOfMemoryError("qualquer coisa"))


def test_nao_confunde_outro_erro_com_falta_de_memoria():
    assert not eh_falta_de_memoria(RuntimeError("shape mismatch"))
    assert not eh_falta_de_memoria(ValueError("modelo desconhecido"))


def test_lote_cai_pela_metade_ate_caber():
    tentados = []
    alivios = []

    def chamada(lote: int):
        tentados.append(lote)
        if lote > 8:
            raise _FaltaDeMemoria("CUDA out of memory")
        return "pronto"

    resultado, reducao = com_reducao_de_lote(
        chamada, 32, aliviar=lambda: alivios.append(1)
    )
    assert resultado == "pronto"
    assert tentados == [32, 16, 8]
    assert reducao.lote == 8 and reducao.tentativas == 3 and reducao.reduziu
    assert len(alivios) == 2          # aliviou antes de cada nova tentativa


def test_erro_que_nao_e_de_memoria_sobe_intacto():
    """Reduzir lote não conserta bug: um erro de forma de tensor tem de aparecer
    na primeira tentativa, e não virar cinco tentativas mais lentas."""
    def chamada(lote: int):
        raise RuntimeError("shape mismatch")

    with pytest.raises(RuntimeError, match="shape"):
        com_reducao_de_lote(chamada, 32)


def test_lote_no_minimo_desiste_em_vez_de_girar_para_sempre():
    def chamada(lote: int):
        raise _FaltaDeMemoria("CUDA out of memory")

    with pytest.raises(_FaltaDeMemoria):
        com_reducao_de_lote(chamada, 1)


def test_uma_tentativa_bem_sucedida_nao_marca_reducao():
    _, reducao = com_reducao_de_lote(lambda lote: lote, 32)
    assert not reducao.reduziu and reducao.lote == 32


# ------------------------------------------------------------- dispositivo

def test_dispositivo_cpu_e_sempre_atendido():
    d = embedding.escolher_dispositivo("cpu")
    assert d.nome == "cpu" and not d.eh_gpu


def test_dispositivo_desconhecido_e_erro():
    with pytest.raises(ValueError):
        embedding.escolher_dispositivo("tpu")


def test_modelo_desconhecido_e_erro_antes_de_qualquer_download():
    with pytest.raises(ValueError, match="desconhecido"):
        EmbeddadorE5("intfloat/inexistente", dispositivo="cpu")


def test_construir_nao_carrega_pesos():
    """Construir o objeto não pode baixar 470 MB: é o que permite à linha de
    comando validar `--dispositivo cuda` numa máquina sem placa e sair com erro
    antes de a rede ser tocada."""
    e = EmbeddadorE5("intfloat/multilingual-e5-small", dispositivo="cpu")
    assert e._st is None
    assert e.dimensao == 384
    assert e.modelo.tabela == "chunk_embeddings_384"


def test_meia_precisao_nao_liga_na_cpu():
    # fp16 em x86 roda por emulação e sai mais devagar que fp32 (P-11).
    e = EmbeddadorE5("intfloat/multilingual-e5-small", dispositivo="cpu",
                     meia_precisao=True)
    assert not e.meia_precisao and e.precisao == "fp32"


def test_o_rotulo_gravado_no_banco_nao_carrega_o_hardware():
    """P-11 em uma linha: o rótulo é o nome do modelo, e nada mais. Carimbar
    dispositivo ou precisão obrigaria a re-embeddar o corpus toda vez que uma
    rodada fosse retomada na CPU."""
    e = EmbeddadorE5("intfloat/multilingual-e5-small", dispositivo="cpu")
    assert e.rotulo == "intfloat/multilingual-e5-small"


# -------------------------------------------------------- projeção de tempo

def test_taxa_projeta_o_corpus_em_horas():
    taxa = embedding.Taxa(dispositivo="cuda", precisao="fp16", lote=32,
                          n=256, segundos=1.0)
    assert taxa.por_segundo == pytest.approx(256.0)
    assert taxa.horas(1_195_698) == pytest.approx(1.297, abs=0.01)


# ------------------------------------------------- fp16 × fp32 (precisa de GPU)

@pytest.mark.skipif(not embedding.ha_gpu(),
                    reason="sem GPU visível para o torch — P-11 cai para a CPU")
def test_meia_precisao_nao_degrada_a_recuperacao():
    """O teste de regressão que §13 exige, e a razão de ele existir: a
    alternativa é descobrir a degradação seis meses depois, sem saber de onde
    veio. Os critérios são os de P-11 — cosseno mínimo acima de 0,999 e pelo
    menos 95% dos dez vizinhos mais próximos coincidindo."""
    c = embedding.comparar_precisoes("intfloat/multilingual-e5-small",
                                     FRASES, vizinhos=10)
    assert c.n == len(FRASES)
    assert c.cosseno_minimo > 0.999, f"cosseno mínimo {c.cosseno_minimo:.6f}"
    assert c.sobreposicao >= 0.95, f"sobreposição {c.sobreposicao:.1%}"
    assert c.aprovada()


@pytest.mark.skipif(not embedding.ha_gpu(),
                    reason="sem GPU visível para o torch — P-11 cai para a CPU")
def test_meia_precisao_de_fato_carrega_pesos_de_meia_precisao():
    """O teste acima compara duas rodadas e exige que sejam iguais — e um teste
    de igualdade não avisa quando passa a comparar duas coisas idênticas. Se
    `.half()` deixasse de pegar (outra versão do sentence-transformers, um
    `encode` que recasteia por dentro), aquele teste compararia fp32 com fp32,
    passaria com folga e não estaria medindo nada. Este confere o pressuposto."""
    fp16 = EmbeddadorE5("intfloat/multilingual-e5-small", dispositivo="cuda",
                        meia_precisao=True)
    fp32 = EmbeddadorE5("intfloat/multilingual-e5-small", dispositivo="cuda",
                        meia_precisao=False)
    assert fp16.dtype_dos_pesos == "torch.float16"
    assert fp32.dtype_dos_pesos == "torch.float32"


@pytest.mark.skipif(not embedding.ha_gpu(),
                    reason="sem GPU visível para o torch")
def test_o_modelo_real_cumpre_o_protocolo_e_a_dimensao_declarada():
    e = EmbeddadorE5("intfloat/multilingual-e5-small", dispositivo="cuda")
    assert isinstance(e, Embeddador)
    vetores = e.documentos(FRASES[:4])
    assert [len(v) for v in vetores] == [384] * 4
    for v in vetores:
        assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-3)
    # E o prefixo de tarefa move o vetor no modelo de verdade, não só no falso.
    assert cosseno(e.consulta(FRASES[0]), vetores[0]) < 0.999

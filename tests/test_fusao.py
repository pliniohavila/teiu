"""Testes da fusão RRF — §8 e §13 do plano da Fase 2, etapa 7.

Os quatro que §13 nomeia estão aqui (perna vazia não zera, presença nas duas
sobe, empate estável, peso zero desliga) e mais dois que a etapa acrescentou,
porque são eles que sustentam o número que a fusão vai reportar:

* **peso zero reproduz a perna sozinha na vírgula.** A varredura contém a própria
  linha de base — o ponto w = 0 da grade *é* a régua. Se ele divergisse dos
  números da perna lexical medida diretamente, todo o resto da grade estaria
  medindo outra coisa e ninguém veria.
* **o índice local preserva identidade dentro da consulta.** É a única coisa que
  a compressão do material pode quebrar, e ela quebraria em silêncio: um chunk
  que as duas pernas trouxeram, gravado como dois itens diferentes, apagaria
  exatamente o efeito que a fusão existe para produzir — e o relatório sairia
  dizendo "a fusão não ajuda".
"""

from __future__ import annotations

from teiu import avaliar, fusao
from teiu.avaliar import Caso, Faixa, Medida
from teiu.busca_lexical import Trecho


def _trecho(chunk_id, acordao_id="ac", secao_id="s", inicio=0, fim=100):
    return Trecho(chunk_id, acordao_id, secao_id, "VOTO", inicio, fim, 1.0)


def _caso(tese="t1", acordao="ac", faixas=(), secoes=("VOTO",), ouro=1):
    return Caso(tese, acordao, "enunciado", "Plenário", faixas, secoes, 10, ouro)


# ---------------------------------------------------------- a função pura

def test_perna_vazia_nao_zera_o_resultado():
    """Uma consulta que a perna lexical não casa continua valendo o que a
    vetorial trouxe. Fundir não é interseção — e a etapa 4 mediu que consulta
    lexical vazia acontece."""
    assert fusao.fundir([[], ["a", "b", "c"]]) == ["a", "b", "c"]
    assert fusao.fundir([["a", "b"], []]) == ["a", "b"]
    assert fusao.fundir([[], []]) == []


def test_item_presente_nas_duas_pernas_sobe():
    """É a única coisa que o RRF sabe fazer, e é toda a aposta da etapa: 'b' está
    em segundo nas duas listas e passa na frente dos dois primeiros lugares."""
    assert fusao.fundir([["a", "b"], ["c", "b"]])[0] == "b"


def test_empate_e_estavel_e_segue_a_ordem_de_chegada():
    """Dois itens com o mesmo escore saem na ordem em que foram vistos, varrendo
    as listas na ordem dada. Sem isso, duas execuções da mesma configuração
    trocariam de resultado por conta do dicionário, e pontos vizinhos da
    varredura diferiríam por ruído."""
    saida = fusao.fundir([["a"], ["b"]])
    assert saida == ["a", "b"]
    assert fusao.fundir([["b"], ["a"]]) == ["b", "a"]


def test_peso_zero_desliga_a_perna_inteira_e_nao_so_a_contribuicao():
    """Peso zero tem de reproduzir a perna sozinha, e isso inclui *quem está
    nela*: um item exclusivo da perna desligada não pode aparecer no fim da
    lista com escore zero."""
    assert fusao.fundir([["a", "b"], ["z"]], pesos=(1.0, 0.0)) == ["a", "b"]
    assert fusao.fundir([["a", "b"], ["z"]], pesos=(0.0, 1.0)) == ["z"]


def test_uma_perna_sozinha_sai_na_propria_ordem():
    """O RRF de uma lista só é monotônico na posição: fundir não reordena o que
    não tem com o que comparar."""
    assert fusao.fundir([["a", "b", "c", "d"]]) == ["a", "b", "c", "d"]


def test_o_rrf_e_invariante_a_escala_dos_pesos():
    """Multiplicar os dois pesos pela mesma constante não muda ordem nenhuma — e
    é por isso que a varredura fixa a lexical em 1,0 e varre só a razão. Varrer
    os dois pesos mediria a mesma configuração várias vezes."""
    listas = [["a", "b", "c"], ["c", "a", "d"]]
    assert fusao.fundir(listas, (1.0, 1.0)) == fusao.fundir(listas, (7.0, 7.0))
    assert fusao.fundir(listas, (1.0, 2.0)) == fusao.fundir(listas, (3.0, 6.0))


def test_k_pequeno_da_mais_poder_ao_topo_de_cada_perna():
    """A tensão que a varredura mede, e o motivo de `k` ser um eixo dela.

    'x' é primeiro numa perna só; 'p' é quinto nas duas. Com k = 1 o primeiro
    lugar vale tanto que ninguém o alcança; com k = 1000 as posições todas
    achatam e o que decide é estar nas duas listas. É a diferença entre uma
    fusão que respeita o topo de cada perna e uma que vira união.
    """
    listas = [["x", "a", "b", "c", "p"], ["y", "d", "e", "f", "p"]]
    assert fusao.fundir(listas, k=1)[0] == "x"
    assert fusao.fundir(listas, k=1000)[0] == "p"


def test_dois_segundos_lugares_batem_um_primeiro_em_qualquer_k():
    """Um corolário que não é óbvio e que a varredura não pode desfazer: nenhum
    `k` faz um primeiro lugar sozinho superar um segundo lugar nas duas pernas —
    1/(k+1) nunca passa de 2/(k+2). O RRF é estruturalmente a favor do consenso,
    e o `k` só regula o quanto."""
    listas = [["x", "p"], ["y", "p"]]
    for k in (1, 10, 60, 1000):
        assert fusao.fundir(listas, k=k)[0] == "p"


# ------------------------------------------------------------- o material

def _material_de_duas_pernas():
    """Uma consulta, duas pernas, um chunk em comum e o ouro no chunk 'c2'."""
    faixa = Faixa("s", "VOTO", 0, 100)
    caso = _caso(faixas=(faixa,))
    coletor = fusao.Coletor()
    coletor.registrar("lexical", caso, [
        _trecho("c9", "outro", "z"), _trecho("c2"), _trecho("c7", "outro", "z"),
    ], Medida(caso=caso, segundos=0.2, candidatos=900, termos=7))
    coletor.registrar("vetorial", caso, [
        _trecho("c2"), _trecho("c7", "outro", "z"),
    ], Medida(caso=caso, segundos=0.02, segundos_embedding=0.009))
    material = fusao.Material(
        pernas=[{"nome": "lexical", "perna": "lexical", "limiar": 0.01,
                 "termos": 10, "teto": None},
                {"nome": "vetorial", "perna": "vetorial", "indice": "hnsw",
                 "modelo": "intfloat/multilingual-e5-small", "ef_search": 300}],
        consultas=coletor.consultas,
    )
    return material, caso


def test_o_indice_local_preserva_identidade_dentro_da_consulta():
    """O mesmo chunk trazido pelas duas pernas tem de virar **o mesmo** item.
    É a única coisa que a compressão do material pode quebrar, e quebraria em
    silêncio: a fusão deixaria de ver a presença dupla que ela existe para
    premiar."""
    material, _ = _material_de_duas_pernas()
    consulta = material.consultas[0]
    lexical, vetorial = consulta.listas["lexical"], consulta.listas["vetorial"]
    assert lexical[1] == vetorial[0]          # 'c2' nas duas
    assert lexical[2] == vetorial[1]          # 'c7' nas duas
    assert len(set(lexical) | set(vetorial)) == 3


def test_o_ouro_e_marcado_por_chunk_e_nao_por_posicao():
    """O material guarda *quais* itens encostam no ouro. Guardar a posição — que
    é o que a execução da etapa 4 grava — bastaria para medir uma perna e não
    bastaria para fundir duas: a posição muda com a fusão, o chunk não."""
    material, _ = _material_de_duas_pernas()
    consulta = material.consultas[0]
    assert consulta.ouro == {consulta.listas["lexical"][1]: "VOTO"}
    assert consulta.ouro_acordao == consulta.acordaos[consulta.listas["lexical"][1]]


def test_a_fusao_sobe_o_chunk_que_as_duas_pernas_trouxeram():
    material, _ = _material_de_duas_pernas()
    cfg = fusao.Configuracao(pernas=("lexical", "vetorial"), pesos=(1.0, 1.0))
    medida = fusao.medir(material.consultas[0], cfg)
    # 'c2' — o chunk de ouro — estava em 2º na lexical e em 1º na vetorial, e
    # passa na frente do 'c9' que a lexical trouxe em primeiro.
    assert medida.posicoes_trecho[0] == 1
    assert medida.posicao_acordao == 1


def test_a_latencia_da_fusao_e_a_soma_das_pernas_que_ela_usou():
    """As duas pernas rodam em sequência na mesma conexão. Reportar o máximo
    seria reportar um sistema que ninguém construiu."""
    material, _ = _material_de_duas_pernas()
    consulta = material.consultas[0]
    das_duas = fusao.medir(consulta, fusao.Configuracao(
        pernas=("lexical", "vetorial"), pesos=(1.0, 1.0)))
    assert das_duas.segundos == 0.22
    so_vetorial = fusao.medir(consulta, fusao.Configuracao(
        pernas=("lexical", "vetorial"), pesos=(0.0, 1.0)))
    assert so_vetorial.segundos == 0.02


def test_peso_zero_reproduz_a_perna_sozinha_na_virgula():
    """O ponto w = 0 da varredura **é** a perna lexical sozinha — a régua. Se ele
    divergisse do que a perna mede diretamente, a grade inteira estaria medindo
    outra coisa e a comparação seria com um fantasma."""
    material, _ = _material_de_duas_pernas()
    consulta = material.consultas[0]
    desligada = fusao.medir(consulta, fusao.Configuracao(
        pernas=("lexical", "vetorial"), pesos=(1.0, 0.0)))
    sozinha = fusao.medir(consulta, fusao.Configuracao(
        pernas=("lexical",), pesos=(1.0,)))
    assert desligada.posicao_acordao == sozinha.posicao_acordao
    assert desligada.posicoes_trecho == sozinha.posicoes_trecho
    assert desligada.trechos == sozinha.trechos == 3


def test_a_perna_sozinha_reconstruida_bate_com_a_medida_direta():
    """O mesmo, agora contra `avaliar.acertos` — o caminho que as etapas 4 e 6
    usaram. Duas definições de 'toca o ouro' divergindo em silêncio seria o pior
    jeito de a fusão parecer melhor do que é."""
    faixa = Faixa("s", "VOTO", 50, 150)
    caso = _caso(faixas=(faixa,))
    trechos = [_trecho("c1", inicio=0, fim=40), _trecho("c2", inicio=40, fim=120),
               _trecho("c3", inicio=120, fim=200)]
    posicoes, por_secao = avaliar.acertos(trechos, caso)

    coletor = fusao.Coletor()
    coletor.registrar("lexical", caso, trechos, Medida(caso=caso))
    medida = fusao.medir(coletor.consultas[0],
                         fusao.Configuracao(pernas=("lexical",), pesos=(1.0,)))
    assert medida.posicoes_trecho == posicoes == (2, 3)
    assert medida.por_secao == por_secao == {"VOTO": 2}


def test_acordao_de_ouro_que_nenhuma_perna_trouxe_nao_tem_posicao():
    caso = _caso(acordao="ausente")
    coletor = fusao.Coletor()
    coletor.registrar("lexical", caso, [_trecho("c1", "outro")], Medida(caso=caso))
    medida = fusao.medir(coletor.consultas[0],
                         fusao.Configuracao(pernas=("lexical",), pesos=(1.0,)))
    assert medida.posicao_acordao is None


# --------------------------------------------------------- a varredura

def test_a_perna_sozinha_volta_como_a_perna_e_nao_como_uma_fusao():
    """A linha de base do relatório de §11 tem de se apresentar como a perna que
    ela é: senão o bloco do modelo, do índice e do `ef_search` não é impresso —
    ele é impresso quando o relatório vê uma rodada vetorial — e o cabeçalho
    obrigatório da fase sai incompleto."""
    material, _ = _material_de_duas_pernas()
    lexical = fusao.rodada_de_perna(material, "lexical")
    vetorial = fusao.rodada_de_perna(material, "vetorial")
    assert lexical.perna == "lexical"
    assert vetorial.perna == "vetorial"
    assert vetorial.config.ef_search == 300
    # e o comportamento medido sobrevive: sem isso a tabela da perna lexical
    # sairia com zero termos e zero candidatos, que é pior do que não sair.
    assert lexical.medidas[0].termos == 7
    assert lexical.medidas[0].candidatos == 900


def test_a_varredura_contem_a_propria_linha_de_base():
    """w = 0 é a perna lexical sozinha; o resto da grade se compara com ela
    dentro do mesmo arquivo, e não com um número de outra execução."""
    material, _ = _material_de_duas_pernas()
    pontos = fusao.varrer(material, "lexical", "vetorial",
                          razoes=(0.0, 1.0), ks=(60,))
    base = [p for p in pontos if p.configuracao.razao == 0.0][0]
    sozinha = avaliar.resumir(fusao.rodada_de_perna(material, "lexical").medidas)
    assert base.resumo.mrr == sozinha.mrr
    assert base.resumo.recall == sozinha.recall


def test_melhor_escolhe_por_mrr_e_nao_por_recall():
    """O critério padrão é o MRR porque o que a fusão tem para melhorar é a
    ordem: 73% dos acórdãos certos já entram no balaio da perna lexical
    (D-031). Otimizar recall@20 escolheria o `k` que mais amplia a união."""
    material, _ = _material_de_duas_pernas()
    pontos = fusao.varrer(material, "lexical", "vetorial",
                          razoes=(0.0, 1.0), ks=(60,))
    assert fusao.melhor(pontos, "mrr").resumo.mrr == max(
        p.resumo.mrr for p in pontos
    )


# ------------------------------------------------------------ persistência

def test_material_grava_e_volta_inteiro(tmp_path):
    """A varredura é uma função pura do arquivo: sem banco, sem modelo e sem o
    corpus. `--varrer` depende disso."""
    material, _ = _material_de_duas_pernas()
    material.meta = {"versao": "c2-a1800-s1", "k": 20}
    fusao.salvar(material, tmp_path / "m")
    volta = fusao.carregar(tmp_path / "m")

    assert volta.nomes == material.nomes
    assert volta.meta["versao"] == "c2-a1800-s1"
    cfg = fusao.Configuracao(pernas=("lexical", "vetorial"), pesos=(1.0, 1.0))
    antes = fusao.medir(material.consultas[0], cfg)
    depois = fusao.medir(volta.consultas[0], cfg)
    assert antes.posicao_acordao == depois.posicao_acordao
    assert antes.posicoes_trecho == depois.posicoes_trecho
    assert antes.segundos == depois.segundos


def test_execucao_com_rodada_fundida_grava_e_volta_com_os_pesos(tmp_path):
    """A rodada fundida entra na mesma execução gravada das pernas — é o que
    permite `--reemitir` sobre um relatório de fusão."""
    material, _ = _material_de_duas_pernas()
    cfg = fusao.Configuracao(pernas=("lexical", "vetorial"), pesos=(1.0, 2.5), k=30)
    rodada = fusao.rodada(material, cfg)
    avaliar.salvar_execucao([rodada], tmp_path / "e", {"versao": "v"})
    volta, _ = avaliar.carregar_execucao(tmp_path / "e")

    assert volta[0].perna == "fusão"
    assert volta[0].config.pesos == (1.0, 2.5)
    assert volta[0].config.k == 30
    assert volta[0].rotulo == rodada.rotulo


def test_o_padrao_de_p6_vence_o_argmax_quando_o_ganho_cabe_na_tolerancia():
    """A disciplina de [D-016] aplicada a hiperparâmetro: não se troca o padrão
    por um ganho que não se sustenta. A etapa 7 mediu que o argmax da grade bate
    o ponto de partida de P-6 por 0,006 de MRR — dentro do intervalo de confiança
    pareado — e perde recall no mesmo par."""
    class ResumoFalso:
        def __init__(self, mrr):
            self.mrr, self.recall = mrr, {20: 0.0}

    padrao = fusao.Ponto(
        fusao.Configuracao(pernas=("l", "v"), pesos=(1.0, 1.0), k=fusao.K_RRF),
        ResumoFalso(0.296),
    )
    outro = fusao.Ponto(
        fusao.Configuracao(pernas=("l", "v"), pesos=(1.0, 3.0), k=500),
        ResumoFalso(0.301),
    )
    escolhido, campeao = fusao.escolher([padrao, outro])
    assert escolhido is padrao and campeao is outro


def test_um_ganho_maior_que_a_tolerancia_troca_o_padrao():
    """A regra não é imobilismo: um ganho de verdade adota o ponto novo."""
    class ResumoFalso:
        def __init__(self, mrr):
            self.mrr, self.recall = mrr, {20: 0.0}

    padrao = fusao.Ponto(
        fusao.Configuracao(pernas=("l", "v"), pesos=(1.0, 1.0), k=fusao.K_RRF),
        ResumoFalso(0.20),
    )
    outro = fusao.Ponto(
        fusao.Configuracao(pernas=("l", "v"), pesos=(1.0, 2.0), k=100),
        ResumoFalso(0.30),
    )
    escolhido, campeao = fusao.escolher([padrao, outro])
    assert escolhido is outro is campeao


def test_o_plato_conta_quantos_pontos_empatam_com_o_melhor():
    """O tamanho do platô é a leitura da varredura: largo quer dizer que a fusão
    é robusta à escolha de pesos, e que reproduzir a fase não exige acertar o
    parâmetro na mosca."""
    class ResumoFalso:
        def __init__(self, mrr):
            self.mrr, self.recall = mrr, {20: 0.0}

    pontos = [
        fusao.Ponto(fusao.Configuracao(pernas=("l", "v"), pesos=(1.0, w), k=60),
                    ResumoFalso(mrr))
        for w, mrr in ((1.0, 0.300), (2.0, 0.295), (8.0, 0.100))
    ]
    assert len(fusao.plato(pontos)) == 2


def test_o_padrao_candidato_e_o_da_mesma_perna_vetorial_do_campeao():
    """A grade tem um (w = 1, k = 60) por perna vetorial. Comparar o da perna
    fraca com o campeão da perna forte mediria a diferença entre duas pernas, e
    a regra do platô rejeitaria o padrão por um motivo que não é dela."""
    class ResumoFalso:
        def __init__(self, mrr):
            self.mrr, self.recall = mrr, {20: 0.0}

    def ponto(perna, w, k, mrr):
        return fusao.Ponto(
            fusao.Configuracao(pernas=("l", perna), pesos=(1.0, w), k=k),
            ResumoFalso(mrr),
        )

    pontos = [
        ponto("fraca", 1.0, fusao.K_RRF, 0.20),   # o padrão da perna fraca
        ponto("forte", 1.0, fusao.K_RRF, 0.296),  # o padrão da perna do campeão
        ponto("forte", 3.0, 500, 0.301),          # o argmax
    ]
    escolhido, campeao = fusao.escolher(pontos)
    assert escolhido.configuracao.razao == 1.0
    assert escolhido.vetorial == "forte" == campeao.vetorial

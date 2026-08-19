"""A avaliação de §11 — etapa 4: métricas, denominadores e cortes.

Mesma disciplina dos outros: o que decide número é função pura e roda sempre; o
que toca o banco pula se o Postgres não estiver de pé.

O que estes testes protegem é o que uma rodada de uma hora não protege sozinha —
**a régua da fase é um número, e um número errado parece certo.** Denominador de
trecho contando as três teses sem gold, corte por seção creditando o acerto do
VOTO à linha do RELATÓRIO, nDCG normalizado por 1 quando existem seis chunks de
ouro: os três dão relatório plausível e leitura errada.
"""

from __future__ import annotations

import pytest

from teiu import avaliar, busca_lexical, metricas


def _faixa(secao="VOTO", secao_id="s1", ini=500, fim=580) -> avaliar.Faixa:
    return avaliar.Faixa(secao_id, secao, ini, fim)


def _caso(tese="t1", acordao="A", faixas=(), chunks=6, de_ouro=1) -> avaliar.Caso:
    faixas = tuple(faixas)
    secoes = tuple(dict.fromkeys(f.secao for f in faixas))
    return avaliar.Caso(tese, acordao, "consulta", "Plenário", faixas, secoes,
                        chunks, de_ouro)


def _trecho(acordao="A", escore=1.0, secao_id="s1", ini=0, fim=100):
    return busca_lexical.Trecho("c", acordao, secao_id, "VOTO", ini, fim, escore)


def _medida(**kwargs) -> avaliar.Medida:
    tese = kwargs.pop("tese_id", None)
    caso = kwargs.pop("caso", _caso() if tese is None else _caso(tese=tese))
    return avaliar.Medida(caso=caso, **kwargs)


# -------------------------------------------------------------------- nDCG

def test_ndcg_de_um_alvo_so_e_o_desconto_da_posicao():
    """Com um relevante, nDCG@10 é 1/log2(p+1): 1,0 na primeira posição."""
    assert metricas.ndcg([1], 10) == 1.0
    assert metricas.ndcg([3], 10) == pytest.approx(0.5)
    assert metricas.ndcg([None], 10) == 0.0
    # Fora do k não conta — é o que separa nDCG@10 de recall@20.
    assert metricas.ndcg([11], 10) == 0.0


def test_ndcg_normaliza_pelo_teto_real():
    """Achar um de seis chunks de ouro não é resultado perfeito.

    É o erro que o nDCG de trecho existe para não cometer: normalizado por 1, um
    acerto na primeira posição daria 1,0 e esconderia os outros cinco.
    """
    assert metricas.ndcg([1], 10, relevantes=1) == 1.0
    assert metricas.ndcg([1], 10, relevantes=6) < 0.4
    # Os seis nas seis primeiras posições é o ideal, e vale 1,0.
    assert metricas.ndcg([1, 2, 3, 4, 5, 6], 10, relevantes=6) == pytest.approx(1.0)


def test_ndcg_ideal_satura_em_k():
    """Não há como pôr 300 relevantes nas 10 primeiras posições: o ideal são 10."""
    assert metricas.ndcg(list(range(1, 11)), 10, relevantes=300) == pytest.approx(1.0)


def test_ndcg_sem_relevante_nenhum_e_zero_e_nao_erro():
    assert metricas.ndcg([], 10, relevantes=0) == 0.0


# ------------------------------------------------------- acertos de trecho

def test_acerto_de_trecho_e_por_sobreposicao_e_guarda_todas_as_posicoes():
    caso = _caso(faixas=[_faixa(ini=500, fim=580)])
    trechos = [_trecho(ini=0, fim=100), _trecho(ini=400, fim=520),
               _trecho(ini=560, fim=700)]
    posicoes, por_secao = avaliar.acertos(trechos, caso)
    # A segunda encosta pela borda esquerda, a terceira pela direita.
    assert posicoes == (2, 3)
    assert por_secao == {"VOTO": 2}


def test_acerto_exige_a_mesma_secao():
    caso = _caso(faixas=[_faixa(secao_id="s1")])
    posicoes, por_secao = avaliar.acertos(
        [_trecho(secao_id="s2", ini=400, fim=520)], caso
    )
    assert posicoes == () and por_secao == {}


def test_por_secao_credita_cada_secao_ao_seu_proprio_acerto():
    """O padrão do TCU: o voto transcreve a instrução, e o mesmo trecho está nas
    duas seções (D-029). Se o corte de §11 creditasse o acerto do VOTO à linha do
    RELATORIO, ele não mediria P-3 — mediria a média de novo."""
    caso = _caso(faixas=[_faixa("VOTO", "sv", 100, 180),
                         _faixa("RELATORIO", "sr", 100, 180)])
    trechos = [_trecho(secao_id="sx", ini=100, fim=200),
               _trecho(secao_id="sv", ini=120, fim=300),
               _trecho(secao_id="sr", ini=120, fim=300)]
    _, por_secao = avaliar.acertos(trechos, caso)
    assert por_secao == {"VOTO": 2, "RELATORIO": 3}

    medidas = [avaliar.Medida(caso=caso, por_secao=por_secao)]
    assert avaliar.recall_por_secao(medidas, "VOTO", 2) == 1.0
    assert avaliar.recall_por_secao(medidas, "RELATORIO", 2) == 0.0
    assert avaliar.recall_por_secao(medidas, "RELATORIO", 3) == 1.0


# ---------------------------------------------------------------- resumo

def test_denominador_de_trecho_exclui_as_teses_sem_gold():
    """As três teses de D-029 não têm onde acertar o trecho. Contá-las como erro
    rebaixaria o recall de trecho sem que nada tivesse acontecido."""
    com_gold = _medida(caso=_caso("t1", faixas=[_faixa()]), posicoes_trecho=(1,),
                       posicao_acordao=1)
    sem_gold = _medida(caso=_caso("t2", faixas=()), posicao_acordao=2)
    resumo = avaliar.resumir([com_gold, sem_gold])
    assert resumo.consultas == 2 and resumo.com_gold == 1
    assert resumo.recall_trecho[20] == 1.0     # 1 de 1, não 1 de 2
    assert resumo.recall[20] == 1.0            # o acórdão das duas foi achado


def test_resumo_conta_o_que_a_perna_fez_e_nao_so_o_que_ela_acertou():
    medidas = [
        _medida(posicao_acordao=1, acordaos=20, trechos=300, tentativas=1),
        _medida(posicao_acordao=None, acordaos=3, trechos=5, tentativas=2,
                so_comuns=True),
        _medida(posicao_acordao=None, acordaos=0, trechos=0),
    ]
    resumo = avaliar.resumir(medidas, k=20)
    assert (resumo.rasas, resumo.vazias) == (2, 1)
    assert (resumo.reintroduzidas, resumo.so_comuns) == (1, 1)


def test_recall_e_mrr_saem_da_mesma_lista_de_posicoes():
    medidas = [_medida(posicao_acordao=p) for p in (1, 3, None, 20)]
    resumo = avaliar.resumir(medidas)
    assert resumo.recall == {1: 0.25, 5: 0.5, 10: 0.5, 20: 0.75}
    assert resumo.mrr == pytest.approx((1 + 1 / 3 + 1 / 20) / 4)


def test_ndcg_de_trecho_ignora_tese_cujo_ouro_nao_cabe_em_chunk_nenhum():
    """Sem chunk de ouro não há ideal contra o que normalizar; a tese fica fora do
    denominador do nDCG, e continua no do recall."""
    normal = _medida(caso=_caso("t1", faixas=[_faixa()], de_ouro=1),
                     posicoes_trecho=(1,))
    orfa = _medida(caso=_caso("t2", faixas=[_faixa()], de_ouro=0),
                   posicoes_trecho=())
    resumo = avaliar.resumir([normal, orfa])
    assert resumo.ndcg_trecho == 1.0
    assert resumo.recall_trecho[20] == 0.5


# -------------------------------------------------------------- comparação

def test_discordancias_sao_pareadas_consulta_a_consulta():
    """McNemar só vale se as duas rodadas virem as mesmas consultas na mesma
    ordem — é o que torna legível uma diferença menor que o erro amostral."""
    referencia = [_medida(posicao_acordao=p) for p in (1, None, 5, 30)]
    outra = [_medida(posicao_acordao=p) for p in (None, 2, 7, None)]
    perdidas, ganhas = avaliar.discordancias(referencia, outra, k=20)
    assert (perdidas, ganhas) == (1, 1)   # a quarta era 30: já estava fora
    assert metricas.mcnemar(perdidas, ganhas) == 0.0


def test_discordancias_recusa_listas_desalinhadas():
    """Duas listas fora de ordem dariam um z bem formatado e sem sentido."""
    referencia = [_medida(caso=_caso("t1")), _medida(caso=_caso("t2"))]
    outra = [_medida(caso=_caso("t2")), _medida(caso=_caso("t1"))]
    with pytest.raises(ValueError, match="mesmas consultas"):
        avaliar.discordancias(referencia, outra, k=20)


# ------------------------------------------------------------------ cortes

def test_corte_por_secao_poe_a_tese_de_duas_secoes_nas_duas_linhas():
    caso = _caso(faixas=[_faixa("VOTO"), _faixa("RELATORIO", "sr")])
    grupos = avaliar.por_secao_do_gold([_medida(caso=caso)])
    assert set(grupos) == {"VOTO", "RELATORIO"}
    assert len(grupos["VOTO"]) == len(grupos["RELATORIO"]) == 1


def test_corte_por_tamanho_usa_faixas_fixas():
    """Fixas, e não quartis: quartil muda de fronteira quando a amostra muda, e
    duas rodadas deixariam de ser comparáveis."""
    assert _caso(chunks=3).tamanho == "0–4 chunks"
    assert _caso(chunks=6).tamanho == "5–12 chunks"
    assert _caso(chunks=900).tamanho == "41+ chunks"
    grupos = avaliar.por_tamanho([_medida(caso=_caso(chunks=n))
                                  for n in (1, 6, 7, 900)])
    assert {nome: len(m) for nome, m in grupos.items()} == {
        "0–4 chunks": 1, "5–12 chunks": 2, "41+ chunks": 1
    }


def test_corte_por_colegiado_agrupa_o_nulo_sem_perder_a_consulta():
    medidas = [_medida(caso=avaliar.Caso("t", "A", "c", None)),
               _medida(caso=avaliar.Caso("t2", "B", "c", "Plenário"))]
    grupos = avaliar.por_colegiado(medidas)
    assert set(grupos) == {"—", "Plenário"}


# ------------------------------------------- recuperação contra ordenação

def test_recall_profundo_separa_o_que_nao_veio_do_que_veio_mal_ordenado():
    """A pergunta que decide onde a fase pode ganhar: quando o acórdão não está
    no top-20, ele está no conjunto recuperado ou não foi recuperado?"""
    medidas = [_medida(posicao_acordao=p) for p in (1, 25, 80, 250, None)]
    linhas = dict(avaliar.recall_profundo(medidas, (20, 50, 100)))
    assert linhas["top-20"] == 0.2
    assert linhas["top-50"] == 0.4
    assert linhas["top-100"] == 0.6
    # A quarta veio na posição 250 — está no balaio, e nenhum k a alcança.
    assert linhas["qualquer posição lida"] == 0.8


# ------------------------------------------------------- gravar e reler

def test_execucao_gravada_reemite_o_mesmo_relatorio(tmp_path):
    """O CSV e o JSON existem para que um corte novo não custe outra rodada de
    uma hora. Se o que volta não for igual ao que foi medido, eles não servem."""
    caso_a = _caso("t1", "A", [_faixa("VOTO", "sv"), _faixa("RELATORIO", "sr")],
                   chunks=50, de_ouro=4)
    caso_b = _caso("t2", "B", (), chunks=2, de_ouro=0)
    rodada = avaliar.Rodada(
        config=busca_lexical.Configuracao(teto=None, limiar=0.01, termos=10),
        segundos=12.5,
        medidas=[
            avaliar.Medida(caso=caso_a, posicao_acordao=3,
                           posicoes_trecho=(2, 9), por_secao={"VOTO": 2,
                                                              "RELATORIO": 9},
                           segundos=0.25, candidatos=1000, trechos=300,
                           acordaos=150, termos=7, tentativas=1),
            avaliar.Medida(caso=caso_b, posicao_acordao=None, segundos=0.4,
                           candidatos=20, trechos=5, acordaos=3, termos=2,
                           tentativas=2, so_comuns=True),
        ],
    )
    destino = tmp_path / "rodada.txt"
    avaliar.salvar_execucao([rodada], destino, {"versao": "v", "k": 20})

    (relidas,), meta = avaliar.carregar_execucao(destino.with_suffix(".csv"))
    assert meta["versao"] == "v" and meta["k"] == 20
    assert relidas.config == rodada.config and relidas.segundos == 12.5
    antes, depois = resumos(rodada), resumos(relidas)
    assert antes == depois
    # Os cortes também têm de sobreviver — são eles que dependem de `secoes` e
    # de `por_secao`, que não são reconstituíveis a partir das posições.
    grupos = avaliar.por_secao_do_gold(relidas.medidas)
    assert set(grupos) == {"VOTO", "RELATORIO"}
    assert avaliar.recall_por_secao(grupos["RELATORIO"], "RELATORIO", 9) == 1.0
    assert avaliar.recall_por_secao(grupos["RELATORIO"], "RELATORIO", 5) == 0.0
    assert avaliar.recall_por_secao(grupos["VOTO"], "VOTO", 5) == 1.0
    assert [m.caso.tamanho for m in relidas.medidas] == ["41+ chunks", "0–4 chunks"]
    assert relidas.medidas[1].so_comuns and relidas.medidas[1].tentativas == 2


def test_execucao_vetorial_grava_e_volta_com_os_parametros_da_perna(tmp_path):
    """A perna é gravada por nome, e cada uma grava os seus parâmetros. Sem
    isso, reler uma execução da etapa 6 devolveria uma configuração lexical com
    campos inventados — e o relatório mentiria sobre o que foi medido."""
    from teiu import busca_vetorial

    rodada = avaliar.Rodada(
        config=busca_vetorial.Configuracao(
            modelo="intfloat/multilingual-e5-small", ef_search=300),
        segundos=90.0,
        medidas=[avaliar.Medida(
            caso=_caso("t1", "A", [_faixa("VOTO", "sv")], chunks=8, de_ouro=2),
            posicao_acordao=2, posicoes_trecho=(4,), por_secao={"VOTO": 4},
            segundos=0.11, segundos_embedding=0.009, candidatos=300,
            trechos=300, acordaos=180,
        )],
    )
    destino = tmp_path / "vetorial.txt"
    avaliar.salvar_execucao([rodada], destino, {"versao": "v", "k": 20})

    (relida,), _ = avaliar.carregar_execucao(destino.with_suffix(".csv"))
    assert relida.perna == "vetorial"
    assert relida.config.modelo == "intfloat/multilingual-e5-small"
    assert relida.config.ef_search == 300
    assert relida.medidas[0].segundos_embedding == 0.009
    assert relida.de_arquivo == "vetorial"


def test_execucao_da_etapa_4_volta_inteira_sem_a_coluna_nova(tmp_path):
    """A coluna `segundos_embedding` nasceu na etapa 6. O CSV de 76 minutos da
    etapa 4 não a tem, e continua sendo o pareamento da etapa 6 — se ele
    deixasse de voltar, a comparação custaria outra rodada."""
    destino = tmp_path / "etapa4.txt"
    destino.with_suffix(".json").write_text(
        '{"versao": "v", "k": 20, "configuracoes": [{"cfg": "A", "limiar": 0.01,'
        ' "termos": 10, "teto": null, "segundos": 1.0, "consultas": 1}]}',
        encoding="utf-8",
    )
    destino.with_suffix(".csv").write_text(
        "cfg,configuracao,tese_id,acordao_id,colegiado,secoes_gold,"
        "chunks_acordao,chunks_de_ouro,pos_acordao,posicoes_trecho,por_secao,"
        "segundos,candidatos,trechos,acordaos,termos,tentativas,so_comuns\n"
        "A,x,t1,a1,Plenário,VOTO,10,2,3,4,VOTO:4,0.25,1000,300,150,7,1,0\n",
        encoding="utf-8",
    )
    (relida,), _ = avaliar.carregar_execucao(destino.with_suffix(".csv"))
    assert relida.perna == "lexical"
    assert relida.medidas[0].posicao_acordao == 3
    assert relida.medidas[0].segundos_embedding == 0.0


def test_mcnemar_pareia_rodada_nova_com_rodada_relida_do_disco():
    """A comparação da etapa 6 é entre uma rodada medida agora — `tese_id` vem do
    banco como UUID — e a rodada gravada da etapa 4, cujo `tese_id` voltou do CSV
    como texto. Comparar os objetos crus reprovaria o pareamento e mataria a
    única comparação que a etapa existe para fazer."""
    import uuid

    ids = [uuid.uuid4() for _ in range(3)]
    nova = [_medida(posicao_acordao=p, tese_id=i)
            for p, i in zip((1, None, 5), ids)]
    relida = [_medida(posicao_acordao=p, tese_id=str(i))
              for p, i in zip((None, 2, 5), ids)]
    perdidas, ganhas = avaliar.discordancias(nova, relida, k=20)
    assert (perdidas, ganhas) == (1, 1)


def test_mcnemar_recusa_listas_que_nao_sao_as_mesmas_consultas():
    a = [_medida(posicao_acordao=1, tese_id="t1")]
    b = [_medida(posicao_acordao=1, tese_id="t2")]
    with pytest.raises(ValueError, match="mesmas consultas"):
        avaliar.discordancias(a, b, k=20)


def test_o_aquecimento_deixou_de_ser_lixo_e_virou_a_medida_fria():
    """§7 pede a perna vetorial medida com cache frio **e** quente. O frio já
    estava sendo rodado desde a etapa 4 — e jogado fora."""
    aquecimento = avaliar.Aquecimento(quantas=3, latencias=[3.0, 1.0, 0.5])
    assert aquecimento.mediana == 1.0
    assert aquecimento.p95 == 3.0


def test_aquecimento_sem_latencia_nao_inventa_mediana():
    assert avaliar.Aquecimento(quantas=0).mediana == 0.0


def resumos(rodada: avaliar.Rodada) -> tuple:
    r = avaliar.resumir(rodada.medidas)
    return (r.consultas, r.com_gold, tuple(sorted(r.recall.items())), r.mrr,
            r.ndcg, tuple(sorted(r.recall_trecho.items())), r.ndcg_trecho,
            r.mediana, r.p95, r.candidatos, r.rasas, r.vazias,
            r.reintroduzidas, r.so_comuns)


# ---------------------------------------------------------- contra o banco

@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    from teiu import config
    try:
        conexao = psycopg.connect(config.DSN, connect_timeout=3)
    except Exception as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    with conexao.cursor() as cur:
        cur.execute("SELECT to_regclass('avaliacao_gold')")
        if cur.fetchone()[0] is None:
            conexao.close()
            pytest.skip("migração 004 não aplicada")
    yield conexao
    conexao.close()


def test_casos_trazem_o_recorte_inteiro_e_sao_deterministicos(conn):
    from teiu import chunking, config

    versao = chunking.versao()
    primeiros = avaliar.casos(conn, versao, config.ANO_INICIAL, quantas=5)
    if not primeiros:
        pytest.skip("gabarito não carregado neste banco")
    repetidos = avaliar.casos(conn, versao, config.ANO_INICIAL, quantas=5)
    assert [c.tese_id for c in primeiros] == [c.tese_id for c in repetidos]

    # `--amostra N` tem de ser prefixo do conjunto inteiro, senão duas rodadas de
    # tamanhos diferentes mediriam populações diferentes.
    dez = avaliar.casos(conn, versao, config.ANO_INICIAL, quantas=10)
    assert [c.tese_id for c in dez[:5]] == [c.tese_id for c in primeiros]
    assert all(c.acordao_id and c.chunks_acordao for c in primeiros)


def test_caso_sem_gold_entra_no_conjunto(conn):
    """As três teses de D-029 medem recall de acórdão; a amostra da etapa 3 as
    excluía, e a régua da fase não pode."""
    from teiu import chunking, config

    versao = chunking.versao()
    conjunto = avaliar.casos(conn, versao, config.ANO_INICIAL)
    if not conjunto:
        pytest.skip("gabarito não carregado neste banco")
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM jurisprudencia_selecionada js"
            " WHERE js.ano_acordao >= %s AND js.acordao_id IS NOT NULL",
            (config.ANO_INICIAL,),
        )
        casadas = cur.fetchone()[0]
    assert len(conjunto) == casadas
    # E o teto do nDCG de trecho existe para quem tem ouro.
    assert all(c.chunks_de_ouro for c in conjunto if c.tem_gold)


# ---------------------------------- o rótulo na tabela (etapa 8)

def _rodada_falsa(rotulo: str):
    from teiu import busca_vetorial

    class Falsa:
        descricao = "descrição longa que não deveria aparecer"

    falsa = Falsa()
    falsa.rotulo = rotulo
    return falsa


def test_o_rotulo_curto_cabe_na_coluna_e_ainda_distingue_as_variantes():
    """A etapa 8 põe três variantes de embedding no mesmo relatório, e duas delas
    não mudam o nome do modelo. Se o corte apagasse a variante, duas linhas de
    uma tabela de comparação virariam a mesma string — que é pior do que uma
    tabela feia, porque o leitor não tem como saber qual é qual."""
    rotulos = [
        "e5s a1800 · ef 1000", "e5b a1800 · ef 1000",
        "e5s a1200 · ef 1000", "e5s a1800/sp · ef 1000",
        "e5s a1800 · exata",
    ]
    curtos = [avaliar.rotulo_curto(i, _rodada_falsa(r))
              for i, r in enumerate(rotulos)]
    assert all(len(c) <= avaliar.LARGURA_ROTULO for c in curtos)
    assert len(set(curtos)) == len(rotulos)
    assert curtos[0].startswith("A · ")


def test_o_rotulo_curto_cai_para_a_descricao_quando_nao_ha_rotulo():
    """Uma rodada relida de um `.json` antigo pode não ter rótulo. Cair para a
    descrição é o que impede a linha de sair em branco na tabela."""
    rodada = _rodada_falsa("")
    assert "descrição" in avaliar.rotulo_curto(0, rodada)


# ------------------------------------------ o relatório não some (etapa 10)

def test_dois_relatorios_no_mesmo_minuto_nao_se_sobrescrevem(tmp_path, monkeypatch):
    """Regressão de uma perda real, e ela custou uma rodada de 39 minutos.

    O carimbo dos relatórios tem granularidade de minuto. `--varrer --ler 200`
    roda em segundos e saiu no mesmo minuto do `--fundir` que o produziu: o
    segundo relatório escreveu por cima do primeiro, sem erro e sem aviso. O
    `.csv` sobreviveu por ter outro sufixo, e foi por isso que deu para
    reconstruir — o modo de falha, porém, é perda silenciosa de medição.
    """
    from teiu import cli, config

    monkeypatch.setattr(config, "RELATORIOS_DIR", tmp_path)
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    primeiro = cli._salvar_relatorio("a rodada longa", "teste-relatorio")
    segundo = cli._salvar_relatorio("a revarredura", "teste-relatorio")

    assert primeiro != segundo
    assert primeiro.read_text(encoding="utf-8") == "a rodada longa"
    assert segundo.read_text(encoding="utf-8") == "a revarredura"
    assert segundo.name.endswith("-2.txt")

    terceiro = cli._salvar_relatorio("a terceira", "teste-relatorio")
    assert terceiro.name.endswith("-3.txt")

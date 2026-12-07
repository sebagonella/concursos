#!/usr/bin/env python3
"""Suíte do leitor de caderno da Cesgranrio (`leitor_cesgranrio.py`). Roda standalone e com
pytest.

Cada teste é uma regra que veio de um erro medido nas cinco provas do BB (350 questões); o
caderno é o sintético de `caderno.py`, no formato do `pdftohtml -xml` real.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import leitor_cesgranrio as leitor                         # noqa: E402
from caderno import Caderno                                 # noqa: E402

SECOES = ["Língua Portuguesa", "Língua Inglesa", "Matemática", "Tecnologia da Informação"]


def ler(c: Caderno, total: int, secoes=SECOES):
    leitura = leitor.ler(c.xml(), total, secoes)
    questoes, textos = leitor.questoes_prontas(leitura)
    return {q["numero"]: q for q in questoes}, textos, leitura


def todo_o_texto(qs: dict, textos: list) -> str:
    partes = [q["enunciado"] for q in qs.values()]
    partes += [a for q in qs.values() for a in q["alternativas"].values()]
    partes += [t["conteudo"] for t in textos]
    return "\n".join(partes)


# --------------------------------------------------------------------------- #
def test_duas_colunas_em_ordem_de_leitura():
    """Recortar o texto "até a próxima marca" errou 39 de 70 na prova A: em duas colunas o
    texto de uma questão não é contíguo, e o XML traz a coluna da direita primeiro."""
    c = Caderno()
    c.pagina().coluna(0).secao("LÍNGUA PORTUGUESA")
    c.marca(1)
    c.texto("Enunciado da primeira questão,").texto("que continua na linha de baixo:")
    for letra, t in zip("ABCDE", ("um", "dois", "três", "quatro", "cinco")):
        c.alt(letra, t)
    c.marca(2)
    c.texto("A segunda pula de coluna no meio das alternativas:")
    c.alt("A", "alfa").alt("B", "beta")
    c.coluna(1).alt("C", "gama").alt("D", "delta").alt("E", "épsilon")
    c.questao(3, "Terceira, com a marca em outro tamanho.", fonte="marca_grande", altura=30)
    c.questao(4, "Quarta.")
    qs, _, leitura = ler(c, 4)
    assert sorted(qs) == [1, 2, 3, 4], sorted(qs)
    assert qs[1]["enunciado"] == "Enunciado da primeira questão, que continua na linha de baixo:"
    assert qs[2]["alternativas"] == {"A": "alfa", "B": "beta", "C": "gama", "D": "delta",
                                     "E": "épsilon"}, qs[2]["alternativas"]
    assert all(q["motivos"] == [] for q in qs.values()), {n: q["motivos"] for n, q in qs.items()}
    assert len(qs[2]["regioes"]) == 2, "a 2 tem um pedaço em cada coluna"
    assert leitura["avisos"] == [], leitura["avisos"]


def test_marca_em_outro_tamanho_e_lida():
    """No Agente de Tecnologia 2023, as marcas 60 e 62 vêm em outro tamanho de fonte."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.").questao(2, "Dois.", fonte="marca_grande", altura=30)
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, leitura = ler(c, 4)
    assert qs[2]["enunciado"] == "Dois." and leitura["avisos"] == [], leitura["avisos"]


def test_numero_de_paragrafo_nao_e_marca():
    """O texto de Português numera os parágrafos com o mesmo número em negrito da marca. Sem
    exigir a marca sozinha na linha, "parágrafos 1–3 + questões 4–5" ganhava de
    "questões 1–5", e as questões 1 a 3 sumiam."""
    c = Caderno()
    c.pagina().coluna(0).secao("LÍNGUA PORTUGUESA")
    c.texto("A história do método braile", recuo=40)
    c.paragrafo(1, "Ler no escuro. Quem já tentou sabe.")
    c.paragrafo(2, "Mas foi a isso que Louis Braille dedicou a vida.")
    c.paragrafo(3, "Aos 5 anos, o garoto estava cego.")
    c.questao(1, "Diferentemente do método de Barbier, o de Haüy")
    c.questao(2, "A partir da leitura do texto, constata-se que")
    c.coluna(1).questao(3, "No terceiro parágrafo,").questao(4, "Quarta.").questao(5, "Quinta.")
    qs, textos, _ = ler(c, 5)
    assert qs[1]["enunciado"] == "Diferentemente do método de Barbier, o de Haüy", qs[1]
    assert qs[3]["enunciado"] == "No terceiro parágrafo,", qs[3]
    assert textos and textos[0]["antes_da_questao"] == 1, textos
    assert "Louis Braille" in textos[0]["conteudo"] and "1 Ler no escuro" in textos[0]["conteudo"]


def test_sobrescrito_perto_da_marca_nao_a_derruba():
    """O "th" de "5th", logo abaixo da marca 14 da prova A, encosta nela (9 px de 24). A
    regra de "texto ao lado" com 30% da altura derrubava a marca."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.")
    m = c.marca(2)
    c.sobrescrito(m, "th", dx=79, dy=15)
    c.texto("Choose the 5")
    for letra in "ABCDE":
        c.alt(letra, letra.lower())
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, leitura = ler(c, 4)
    assert 2 in qs and qs[2]["enunciado"].startswith("Choose the 5"), qs.get(2)
    assert leitura["avisos"] == [], leitura["avisos"]


def test_alternativas_na_mesma_linha():
    """"(A) 48 (B) 39 (C) 42 (D) 45 (E) 51": três questões assim nas provas do BB."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.")
    c.marca(2)
    c.texto("Quantos clientes a agência atendeu?")
    c.celulas(["(A) 48", "(B) 39", "(C) 42", "(D) 45", "(E) 51"], vao=40)
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, _ = ler(c, 4)
    assert qs[2]["alternativas"] == {"A": "48", "B": "39", "C": "42", "D": "45", "E": "51"}, \
        qs[2]["alternativas"]
    assert qs[2]["motivos"] == [], "alternativa lado a lado não é tabela"


def test_continuacao_da_e_em_outra_coluna_e_palavra_partida():
    """O que vem depois da (E) na coluna seguinte, com o recuo de continuação (24), é a
    própria (E): "ofer-" / "tados". E a sílaba partida se cola; o hífen repetido de
    "bem-" / "-vindo" fica um só."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.")
    c.marca(2)
    c.texto("A palavra partida no fim da linha é im-").texto("possível de ler? Seja bem-")
    c.texto("-vindo.")
    c.alt("A", "primeira alternativa, longa,", "que continua aqui")
    c.alt("B", "segunda alternativa, longa,", "que também continua")
    c.alt("C", "c").alt("D", "d").alt("E", "os produtos ofer-")
    c.coluna(1).texto("tados ao cliente.", recuo=24)
    c.questao(3, "Três.").questao(4, "Quatro.")
    qs, textos, _ = ler(c, 4)
    assert qs[2]["enunciado"] == "A palavra partida no fim da linha é impossível de ler? " \
                                 "Seja bem-vindo.", qs[2]["enunciado"]
    assert qs[2]["alternativas"]["A"] == "primeira alternativa, longa, que continua aqui"
    assert qs[2]["alternativas"]["E"] == "os produtos ofertados ao cliente.", \
        qs[2]["alternativas"]["E"]
    assert qs[2]["motivos"] == [] and textos == [], (qs[2]["motivos"], textos)


def test_quadro_no_topo_da_coluna_e_bloco_novo():
    """O quadro "Dado … Considere que" do Agente de Tecnologia 2023 está no topo da coluna
    da direita com recuo 16, e não 24: é da questão seguinte. A anterior vai para
    conferência, porque o leitor separou um bloco depois da (E)."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.")
    c.marca(2)
    c.texto("Segunda.")
    c.alt("A", "alternativa longa", "continuação").alt("B", "b").alt("C", "c").alt("D", "d")
    c.alt("E", "última")
    c.coluna(1).texto("Dado o quadro a seguir, considere que", recuo=16)
    c.texto("o valor de X é 10.", recuo=16)
    c.questao(3, "Quanto vale X?").questao(4, "Quatro.")
    qs, textos, _ = ler(c, 4)
    assert qs[2]["alternativas"]["E"] == "última", qs[2]["alternativas"]["E"]
    assert qs[2]["motivos"] == ["bloco-depois-da-e"], qs[2]["motivos"]
    assert [t["antes_da_questao"] for t in textos] == [3], textos
    assert textos[0]["conteudo"].startswith("Dado o quadro"), textos[0]["conteudo"]


def test_codigo_em_maiusculas_nao_e_cabecalho():
    """`X1  TEXT NOT NULL,` é toda maiúscula: pela regra das maiúsculas sozinha passava por
    cabeçalho de seção, e a (E) da questão 69 do Agente de Tecnologia perdia o resto do
    código. Com o vocabulário da capa, cada palavra tem de estar num nome de seção."""
    vocab = leitor.vocabulario(SECOES)
    assert leitor.e_cabecalho("X1  TEXT NOT NULL,") is True, "sem a capa, a regra cai"
    assert leitor.e_cabecalho("X1  TEXT NOT NULL,", vocab) is False
    assert leitor.e_cabecalho("LÍNGUA PORTUGUESA", vocab) is True
    assert leitor.e_cabecalho("CONHECIMENTOS BÁSICOS", vocab) is True
    assert leitor.e_cabecalho("TECNOLOGIA DA", vocab) is True, "cabeçalho partido em duas linhas"

    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.")
    c.marca(2)
    c.texto("Qual comando cria a tabela?")
    for letra in "ABCD":
        c.alt(letra, letra.lower())
    c.alt("E", "CREATE TABLE CLIENTE (")
    c.texto("X1  TEXT NOT NULL,", fonte="codigo").texto("X2  INTEGER);", fonte="codigo")
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, _ = ler(c, 4)
    e = qs[2]["alternativas"]["E"]
    assert e == "CREATE TABLE CLIENTE (\nX1  TEXT NOT NULL,\nX2  INTEGER);", repr(e)
    assert qs[2]["motivos"] == [], qs[2]["motivos"]


def test_cabecalho_de_secao_abre_o_texto_da_materia_seguinte():
    """O texto de Inglês vem depois da (E) da última de Português: é da questão seguinte, e
    a anterior não tem nada a conferir."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.").questao(2, "Dois.")
    c.coluna(1).secao("LÍNGUA INGLESA")
    c.texto("Banks are changing the way they serve").texto("customers in small towns.")
    c.questao(3, "According to the text,").questao(4, "Four.")
    qs, textos, _ = ler(c, 4)
    assert qs[2]["motivos"] == [], qs[2]["motivos"]
    assert [t["antes_da_questao"] for t in textos] == [3], textos
    assert "INGLESA" not in textos[0]["conteudo"] and "Banks are" in textos[0]["conteudo"]


def test_mobilia_sai_antes_da_leitura():
    """Cabeçalho repetido, número de página em negrito, marca d'água cinza e a página de
    rascunho (uma imagem do tamanho da página) não entram em questão nem em texto."""
    c = Caderno()
    c.pagina().coluna(0).secao("LÍNGUA PORTUGUESA").texto("Um texto qualquer.")
    c.questao(1, "Um.").questao(2, "Dois.")
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    c.pagina().coluna(0).questao(5, "Cinco.").questao(6, "Seis.")
    c.coluna(1).questao(7, "Sete.").questao(8, "Oito.")
    qs, textos, leitura = ler(c, 8)
    tudo = todo_o_texto(qs, textos)
    assert sorted(qs) == list(range(1, 9)), sorted(qs)
    assert "BANCO DO BRASIL" not in tudo and "RASCUNHO" not in tudo, tudo
    assert leitura["avisos"] == [], "a página de rascunho não sobra depois da última questão"
    assert all(q["motivos"] == [] for q in qs.values())


def test_figura_e_tabela_vao_para_conferencia():
    c = Caderno()
    c.pagina().coluna(0).marca(1)
    c.texto("Observe a figura.").imagem()
    for letra in "ABCDE":
        c.alt(letra, letra.lower())
    c.marca(2)
    c.texto("Considere a tabela.")
    c.celulas(["Mês", "Receita", "Custo"]).celulas(["Jan", "100", "80"])
    for letra in "ABCDE":
        c.alt(letra, letra.lower())
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, _ = ler(c, 4)
    assert qs[1]["motivos"] == ["figura"], qs[1]["motivos"]
    assert qs[2]["motivos"] == ["tabela"], qs[2]["motivos"]
    assert qs[3]["motivos"] == [] and qs[4]["motivos"] == []


def test_alternativas_iguais_vao_para_conferencia():
    """BB 2023, prova B, questão 17: "G²/H" e "H²/G" viraram as duas "G H 2" no texto do
    PDF. Alternativa que é só figura repete "[figura]" e já vai por `figura`."""
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Portanto, T é igual a",
                                 ["G H 2", "G H 3 3", "G H 2", "H G 3", "H G 2"])
    c.marca(2)
    c.texto("Qual figura completa a sequência?")
    for letra in "ABCDE":
        c.texto(f"({letra})").imagem(w=80, h=60)
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, _ = ler(c, 4)
    assert qs[1]["motivos"] == ["alternativas-iguais"], qs[1]["motivos"]
    assert qs[2]["alternativas"]["A"] == leitor.MARCA_FIGURA, qs[2]["alternativas"]
    assert qs[2]["motivos"] == ["figura"], qs[2]["motivos"]


def test_marca_que_falta_avisa_e_nao_derruba_as_seguintes():
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.").questao(2, "Dois.")
    c.coluna(1).salto(16).texto("3")                    # sem negrito: não é marca
    c.texto("Três.")
    for letra in "ABCDE":
        c.alt(letra, letra.lower())
    c.questao(4, "Quatro.").questao(5, "Cinco.")
    qs, _, leitura = ler(c, 5)
    assert 3 not in qs and qs[4]["enunciado"] == "Quatro.", sorted(qs)
    assert any("[3]" in a for a in leitura["avisos"]), leitura["avisos"]
    # o conteúdo da 3 vira o "texto-base" da 4: as duas vizinhas vão para conferência
    assert "marca-vizinha" in qs[2]["motivos"], qs[2]["motivos"]
    assert qs[4]["motivos"] == ["marca-vizinha"], qs[4]["motivos"]
    assert qs[5]["motivos"] == [], qs[5]["motivos"]


def test_regioes_em_fracao_da_pagina():
    c = Caderno()
    c.pagina().coluna(0).questao(1, "Um.").questao(2, "Dois.")
    c.coluna(1).questao(3, "Três.").questao(4, "Quatro.")
    qs, _, _ = ler(c, 4)
    r = qs[3]["regioes"]
    assert len(r) == 1 and r[0]["pagina"] == 2, r
    assert 0.5 <= r[0]["x0"] < r[0]["x1"] <= 1 and 0 < r[0]["y0"] < r[0]["y1"] < 1, r


def test_imagem_com_altura_negativa_e_normalizada():
    c = Caderno()
    c.pagina().coluna(0).imagem(w=100, h=16, negativa=True)
    _, paginas = leitor.ler_xml(c.xml())
    img = next(e for e in paginas[1]["els"] if e["kind"] == "img")
    assert img["h"] == 16 and img["top"] == 110, img


def test_sem_pdftohtml_falha_alto():
    original = leitor.subprocess.run

    def ausente(*a, **k):
        raise FileNotFoundError("pdftohtml")
    leitor.subprocess.run = ausente
    try:
        leitor.xml_da_prova(Path("prova.pdf"))
        raise AssertionError("devia falhar")
    except leitor.ErroLeitura as e:
        assert "poppler" in str(e), e
    finally:
        leitor.subprocess.run = original


def test_pdftohtml_lento_falha_alto():
    original = leitor.subprocess.run

    def lento(*a, **k):
        raise subprocess.TimeoutExpired("pdftohtml", leitor.TIMEOUT)
    leitor.subprocess.run = lento
    try:
        leitor.xml_da_prova(Path("prova.pdf"))
        raise AssertionError("devia falhar")
    except leitor.ErroLeitura as e:
        assert str(leitor.TIMEOUT) in str(e), e
    finally:
        leitor.subprocess.run = original


if __name__ == "__main__":
    testes = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    falhas = 0
    for nome, t in testes:
        try:
            t()
            print(f"  PASS  {nome}")
        except Exception as exc:        # noqa: BLE001
            falhas += 1
            print(f"  FAIL  {nome}: {type(exc).__name__}: {exc}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)

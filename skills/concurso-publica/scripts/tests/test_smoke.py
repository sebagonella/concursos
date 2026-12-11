#!/usr/bin/env python3
"""
test_smoke.py - Smoke tests da skill concurso-publica (Subsistema A: coletor).

Roda com pytest ou standalone:
    python scripts/tests/test_smoke.py
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape as _escapar_html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import site_collector as sc  # noqa: E402


# --------------------------------------------------------------------------- #
# indireção: a forma do modelo e a do caminho de saída vão mudar
# --------------------------------------------------------------------------- #
# Mais da metade da suíte fala da forma do modelo (`m["cargos"][0]…`) ou do caminho
# gerado (`out/<concurso>/<materia>/<assunto>/`). Ancorar isso em 30 lugares faz de
# qualquer mudança de estrutura um patch de 30 arquivos-teste. Todo acesso passa
# por estes três helpers, para a migração acontecer AQUI.
def _escopos(m: dict) -> list:
    """Os escopos do modelo — `escopos[]` quando existir, senão `cargos[]`."""
    return m.get("escopos") or m["cargos"]


def _materias(m: dict) -> list:
    """Todas as matérias do modelo, de todos os escopos, achatadas."""
    return [mat for e in _escopos(m) for mat in e["materias"]]


def _dir_materia(out: Path, concurso: str, materia: str = "portugues",
                 escopo: str = "cargo-x") -> Path:
    """Pasta da matéria no site gerado. O nível de escopo entra aqui quando o
    layout mudar; os testes não precisam saber."""
    return out / concurso / escopo / "materias" / materia


def _dir_assunto(out: Path, concurso: str, assunto: str,
                 materia: str = "portugues", escopo: str = "cargo-x") -> Path:
    return _dir_materia(out, concurso, materia, escopo) / assunto


# Os helpers de fixture moram em `fixture_concurso.py`: a suíte do `deploy.sh`
# usa os MESMOS, em vez de inventar um concurso próprio.
from fixture_concurso import (  # noqa: E402
    _mat_vault, _montar_concurso, _montar_secoes,
    _pack_como_a_aprofunda_gera, _registrar_recurso, _template_pack,
    APROF_CRASE, CONCURSO_FIX, NOME_BASE_CRASE, dir_aprof_crase,
    LINK_AUDIO_CRASE, LINK_MAPA_CRASE,
)

# Pacote REAL do gerador da concurso-aprofunda 0.18.0, congelado: quatro seções de
# prompt, chaves `arquivo_*`, seção "Arquivos gerados" e checklist. É o que o vault
# ainda tem enquanto não for migrado, e o site lê o vault como ele está.
PACOTE_V1 = Path(__file__).resolve().parent / "fixture-pacote-0.18.0.md"


def _linhas_do_recurso(h: str, chave: str) -> list[str]:
    """Os `<li>` de um recurso nos blocos "Recursos no NotebookLM" da página de um
    assunto — um por aprofundamento, na ordem das abas."""
    return re.findall(rf'<li class="recurso[^"]*" data-recurso="{chave}">.*?</li>',
                      h, re.S)




# --------------------------------------------------------------------------- #
# unidades
# --------------------------------------------------------------------------- #
def test_fixture_espelha_as_pastas_numeradas_do_vault():
    """O fixture tem de ter a mesma forma que a `concurso-prep` gera.

    Fixture que inventa uma realidade que o gerador não produz é teste que se
    autoconfirma — foi assim que o bug do `_GERAL` ficou verde por meses (os
    assuntos estavam sob `03-MAPAS-MATERIAS`, caminho que a `concurso-aprofunda`
    nunca emite). Este teste existe para ninguém enxugar o fixture de novo.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        for rel in ("00-INDICE.md",
                    "_COMUM/01-EDITAL/edital-resumo.md",
                    "_COMUM/01-EDITAL/analise-banca.md",
                    "_COMUM/01-EDITAL/edital-original.pdf",
                    "_COMUM/04-MATERIAIS/livros-recomendados.md",
                    "_COMUM/04-MATERIAIS/leis-baixadas/lei-1234-1990.pdf",
                    "_COMUM/05-HISTORICO-CONCURSO/concursos-anteriores.md",
                    "_COMUM/06-SINERGIA/concursos-similares.md",
                    "CARGO-X/02-CRONOGRAMA/cronograma-macro.md",
                    "CARGO-X/03-MAPAS-MATERIAS/00-INDICE.md",
                    "CARGO-X/03-MAPAS-MATERIAS/01-portugues.md",
                    "CARGO-X/07-DISCURSIVA/guia-discursiva.md",
                    "CARGO-X/08-TITULOS.md",
                    "CARGO-X/99-Status.md"):
            assert (base / rel).exists(), rel


def test_contar_progresso():
    corpo = "- [x] a\n- [ ] b\n- [X] c\ntexto\n"
    p = sc.contar_progresso(corpo)
    assert p == {"total": 3, "feitos": 2}


def test_contar_cards_multiline_e_singleline():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "fc.md"
        f.write_text("P1\n??\nR1\n\nP2\n??\nR2\n", encoding="utf-8")
        assert sc.contar_cards(f) == 2
        f.write_text("---\nx: y\n---\nP1::R1\nP2::R2\nP3::R3\n", encoding="utf-8")
        assert sc.contar_cards(f) == 3


# --------------------------------------------------------------------------- #
# integração (CLI)
# --------------------------------------------------------------------------- #
def _rodar(base: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(ROOT / "site_collector.py"),
         "--concurso-dir", str(base), "--json"],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_coleta_estrutura_completa():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = _rodar(base)
        assert m["concurso"] == "TESTE_2026"
        assert m["meta"]["banca"] == "Banca X"
        r = m["resumo"]
        # dois escopos: o cargo (que tem a matéria) e o _COMUM (que só tem seções).
        # Antes o _COMUM não era nem descoberto, porque a varredura partia de
        # `rglob("assuntos")` e ele não tem aprofundamento.
        assert (r["n_escopos"], r["n_cargos"]) == (2, 1)
        assert (r["n_materias"], r["n_assuntos"]) == (1, 2)
        assert r["n_documentos"] > 0 and r["n_anexos"] > 0
        assert [e["nome"] for e in _escopos(m)] == ["_COMUM", "CARGO-X"]
        assert [e["tipo"] for e in _escopos(m)] == ["comum", "cargo"]


def test_recursos_vem_dos_links_do_pacote():
    """O recurso existe quando o pacote tem o LINK dele. Sem link é `None`, sem
    quebrar — e arquivo de mídia na pasta não cria recurso nenhum."""
    import recursos_notebooklm as rnb
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_midia_local=True)
        m = _rodar(base)
        assuntos = {a["slug"]: a for a in _materias(m)[0]["assuntos"]}
        crase = assuntos["crase"]
        assert list(crase["recursos"]) == list(rnb.CHAVES), "os seis, na ordem da tabela"
        assert crase["recursos"]["audio"] == LINK_AUDIO_CRASE
        assert crase["recursos"]["mapa_mental"] == LINK_MAPA_CRASE
        for chave in ("video", "cartoes", "teste", "relatorio"):
            assert crase["recursos"][chave] is None, chave     # sem link = None
        ap = crase["aprofundamentos"][0]
        assert ap["recursos"] == crase["recursos"]
        assert "midias" not in crase and "midias" not in ap
        reg = assuntos["regencia-verbal-e-nominal"]
        assert all(v is None for v in reg["recursos"].values())
    # sem link, a mídia baixada que estiver na pasta NÃO vira recurso
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False,
                                com_midia_local=True)
        crase = next(a for a in _materias(_rodar(base))[0]["assuntos"]
                     if a["slug"] == "crase")
        assert all(v is None for v in crase["recursos"].values()), crase["recursos"]


def test_flashcards_nome_divergente_tolerado():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = _rodar(base)
        assuntos = {a["slug"]: a for a in _materias(m)[0]["assuntos"]}
        reg = assuntos["regencia-verbal-e-nominal"]
        assert reg["flashcards"]["obsidian"] == "flashcards-regencia.md"
        assert reg["flashcards"]["n_cards"] == 1


def test_progresso_lido_do_vault():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = _rodar(base)
        crase = next(a for a in _materias(m)[0]["assuntos"]
                     if a["slug"] == "crase")
        assert crase["progresso"] == {"total": 3, "feitos": 1}
        assert crase["paginas_livro"] == "10–20"


def test_notebooklm_url_so_se_preenchida():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "A_2026", com_url_nb=False)
        m = _rodar(base)
        crase = next(a for a in _materias(m)[0]["assuntos"]
                     if a["slug"] == "crase")
        assert crase["notebooklm_url"] is None
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "B_2026", com_url_nb=True)
        m = _rodar(base)
        crase = next(a for a in _materias(m)[0]["assuntos"]
                     if a["slug"] == "crase")
        assert crase["notebooklm_url"].startswith("https://notebooklm.google.com/")


def test_concurso_vazio_avisa_sem_quebrar():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "VAZIO_2026"
        base.mkdir()
        r = subprocess.run(
            [sys.executable, str(ROOT / "site_collector.py"),
             "--concurso-dir", str(base), "--json"],
            capture_output=True, text=True)
        assert r.returncode == 0
        assert "nenhum assunto" in r.stderr.lower()
        m = json.loads(r.stdout)
        assert m["resumo"]["n_assuntos"] == 0



# --------------------------------------------------------------------------- #
# md2html (Subsistema B)
# --------------------------------------------------------------------------- #
import md2html  # noqa: E402
import site_builder as sb  # noqa: E402


def test_md2html_blocos_basicos():
    h = md2html.converter("# T\n\nUm **forte** e *leve*.\n\n- a\n- b\n")
    assert '<h1 id="t">T</h1>' in h      # heading agora carrega âncora
    assert "<strong>forte</strong>" in h and "<em>leve</em>" in h
    assert h.count("<li>") == 2


def test_md2html_imagem_nao_vira_link_com_bang_solto():
    """Regressão: `![alt](src)` casava a regex de LINK e saía como `!<a href=…>`,
    deixando toda imagem markdown quebrada."""
    h = md2html.converter("![Mapa da prova](mapa.png)\n")
    assert '<img src="mapa.png"' in h
    assert 'alt="Mapa da prova"' in h
    assert "!<a" not in h and "<a href=\"mapa.png\"" not in h


def test_md2html_embed_wikilink_nao_deixa_bang():
    """Regressão: `![[arquivo.png]]` resolvia o wikilink e sobrava o "!" na frente."""
    h = md2html.converter("![[podcast-crase.m4a]]\n")
    assert "!<span" not in h and "!<a" not in h
    assert "wikilink-morto" in h


def test_md2html_heading_recebe_id_e_sumario_bate():
    """O id do heading e a entrada do sumário vêm da MESMA fonte — se divergirem,
    `[[nota#seção]]` aponta para id inexistente."""
    md = "# Título\n\n## Regras gerais\n\ntexto\n\n### Casos especiais\n"
    h = md2html.converter(md)
    assert '<h2 id="regras-gerais">' in h
    assert '<h3 id="casos-especiais">' in h
    s = md2html.sumario(md)
    assert [x["id"] for x in s] == ["regras-gerais", "casos-especiais"]
    assert [x["nivel"] for x in s] == [2, 3]
    for x in s:                       # todo id do sumário existe no corpo
        assert f'id="{x["id"]}"' in h


def test_md2html_headings_repetidos_nao_colidem():
    h = md2html.converter("## Meta\n\na\n\n## Meta\n")
    assert '<h2 id="meta">' in h and '<h2 id="meta-2">' in h


def test_md2html_prefixo_id_evita_colisao_entre_trechos():
    """A aba Plano converte um trecho SOLTO por tópico da mesma página. A
    desambiguação por sufixo só enxerga o trecho corrente, então o mesmo
    `#### Fontes` em dois tópicos sairia com o mesmo id."""
    md = "#### Fontes\n\n- a\n"
    assert '<h4 id="t1-fontes">' in md2html.converter(md, prefixo_id="t1-")
    assert '<h4 id="t2-fontes">' in md2html.converter(md, prefixo_id="t2-")
    assert '<h4 id="fontes">' in md2html.converter(md)          # sem prefixo, como antes
    assert [x["id"] for x in md2html.sumario("## A\n")] == ["a"]   # sumário intocado


def test_md2html_url_nua_vira_link():
    """`- Questões: https://…` é o formato do "Material recomendado" dos mapas.
    Sem autolink, a linha chega como texto morto justamente na seção cuja razão de
    existir é levar o estudante ao material."""
    h = md2html.converter("- Questões: https://qconcursos.com/x?a=1&b=2\n")
    assert 'href="https://qconcursos.com/x?a=1&amp;b=2"' in h
    # pontuação de fim de frase fica FORA do link, senão vira 404
    assert 'href="https://planalto.gov.br/l.htm"' in md2html.converter(
        "Veja https://planalto.gov.br/l.htm.")


def test_md2html_autolink_nao_cria_link_dentro_de_link():
    for md in ("[Qconcursos](https://qconcursos.com/x)",
               "![alt](https://img.com/a.png)",
               "use `https://nao-linkar.com` aqui"):
        h = md2html.converter(md)
        assert h.count("<a ") <= 1, md
        assert "\x01" not in h and "\x00" not in h, md


def test_md2html_heading_dentro_de_codigo_nao_conta():
    """`#` em bloco cercado é comentário, não heading — se contasse, os ids do
    corpo e do sumário sairiam desalinhados."""
    md = "## Real\n\n```\n# comentario\n```\n\n## Outra\n"
    assert [x["id"] for x in md2html.sumario(md)] == ["real", "outra"]
    assert '<h2 id="outra">' in md2html.converter(md)


def test_md2html_wikilink_com_ancora_e_pipe_escapado():
    """Duas formas que o vault usa e o conversor ignorava: âncora de seção e o
    pipe escapado que a tabela markdown obriga (`\\|`), usado nos índices do BB."""
    def r(alvo):
        return f"../{alvo}/index.html"
    h = md2html.converter("[[crase#regras gerais|Regras]]\n", wikilink_resolver=r)
    assert '<a href="../crase/index.html#regras-gerais">Regras</a>' in h

    h2 = md2html.converter("| [[lei-8078\\|CDC]] |\n|---|\n| x |\n",
                           wikilink_resolver=r)
    assert '<a href="../lei-8078/index.html">CDC</a>' in h2
    assert "wikilink-morto" not in h2          # o alvo NÃO leva a barra no fim


def test_md2html_wikilink_sem_rotulo_mostra_so_o_nome():
    """Os wikilinks do SEDES usam caminho absoluto do vault. Sem rótulo, o caminho
    inteiro virava o texto visível da página — ruído, e vazando `_COMUM`."""
    h = md2html.converter("[[_COMUM/03-APROFUNDAMENTO/lingua-portuguesa/crase]]\n")
    assert ">crase<" in h
    assert "_COMUM" not in h


def test_md2html_checkbox_vira_tarefa_com_estado():
    h = md2html.converter("- [x] feito\n- [ ] aberto\n")
    assert "tarefa feito" in h and "tarefa aberto" in h


def test_md2html_lista_aninhada_preserva_a_hierarquia():
    """Regressão: o conversor guardava UMA lista aberta, então subitem virava irmão
    do pai e a hierarquia — que é a informação — sumia. Eram 408 linhas em 51
    arquivos do vault."""
    h = md2html.converter("- Pai\n  - Filho\n    - Neto\n- Tio\n")
    # a sublista fica DENTRO do <li>, senão é HTML inválido
    assert "<li>Pai\n<ul>" in h, "a sublista precisa abrir dentro do item pai"
    assert h.count("<ul>") == 3, f"três níveis, três <ul>: {h.count('<ul>')}"
    assert h.count("</ul>") == 3, "e todos fechados"
    assert h.count("<li>") == 4
    # o irmão do primeiro nível volta ao nível de fora
    assert h.rstrip().endswith("<li>Tio\n</li>\n</ul>"), h[-60:]


def test_md2html_lista_aninhada_nao_deixa_ul_solto_dentro_de_ul():
    """`<ul>` como filho direto de `<ul>` é inválido — e é o que sai se alguém
    fechar o `<li>` do pai antes de abrir a sublista."""
    h = md2html.converter("- Pai\n  - Filho\n")
    assert "</li>\n<ul>" not in h, "sublista não pode vir depois do </li> do pai"


def test_md2html_tarefas_aninhadas_mantem_o_estado_de_cada_nivel():
    h = md2html.converter("- [ ] Pai\n  - [x] Filho\n- [ ] Outro\n")
    assert h.count('class="tarefas"') == 2, "uma lista por nível"
    assert "tarefa feito" in h and h.count("tarefa aberto") == 2


def test_md2html_lista_numerada_comeca_no_numero_escrito():
    """Regressão: linha em branco, parágrafo ou citação fecha a lista, e a seguinte
    nascia sem `start` — o navegador recomeçava do 1. Eram 158 itens em 12 notas do
    vault, quase todos em leis, onde o número é o que se cita."""
    h = md2html.converter("1. Um\n2. Dois\n\nUm parágrafo no meio.\n\n3. Três\n4. Quatro\n")
    assert h.count("<ol") == 2, h
    assert '<ol start="3">\n<li>Três' in h, f"a segunda lista recomeçou do 1: {h}"
    # item por item separado por linha em branco: uma lista por item
    h = md2html.converter("7) Sete\n\n8) Oito\n")
    assert '<ol start="7">' in h and '<ol start="8">' in h, h


def test_md2html_lista_que_comeca_em_1_nao_muda():
    h = md2html.converter("1. Um\n2. Dois\n")
    assert h == "<ol>\n<li>Um\n</li>\n<li>Dois\n</li>\n</ol>", h


def test_md2html_numero_de_inicio_em_listas_aninhadas():
    """O início é de cada nível: a sublista não herda o do pai, e voltar ao pai
    continua a lista dele, sem abrir outra."""
    h = md2html.converter("3. Pai\n   1. Filho\n   2. Filha\n4. Tio\n")
    assert h.count("<ol") == 2, h
    assert h.startswith('<ol start="3">\n<li>Pai\n<ol>\n<li>Filho'), h
    h = md2html.converter("- Pai\n  5. Filho\n")
    assert '<ul>\n<li>Pai\n<ol start="5">' in h, h
    # lista com marcador não tem número para guardar
    assert "start" not in md2html.converter("- a\n- b\n")


def test_md2html_item_de_lista_absorve_a_linha_de_continuacao():
    """Regressão: linha indentada sem marcador virava PARÁGRAFO solto fora da lista.
    O item perdia metade do texto — 838 linhas em 38 arquivos do vault — e, quando o
    negrito atravessava a quebra, as duas metades caíam em conversões inline
    diferentes e os asteriscos chegavam crus à página."""
    h = md2html.converter(
        "2. **Regência verbal** — quais verbos, e quais **mudam de\n"
        "   sentido** conforme a preposição.\n")
    assert h.count("<li>") == 1, "uma continuação não abre item novo"
    assert "<p>" not in h, "e não vira parágrafo solto fora da lista"
    assert "<strong>mudam de\nsentido</strong>" in h, h
    assert "*" not in h, f"sobrou asterisco cru: {h}"


def test_md2html_continuacao_nao_engole_a_sublista():
    """Linha indentada COM marcador é sublista, não continuação — quem trata é o
    laço principal, e confundir os dois perderia um nível inteiro."""
    h = md2html.converter("- Pai que continua\n  na linha de baixo\n  - Filho\n- Tio\n")
    assert h.count("<ul>") == 2, f"o filho precisa abrir sublista: {h}"
    assert "na linha de baixo" in h.split("<ul>")[1], "a continuação fica no pai"
    assert "<li>Filho" in h


def test_md2html_negrito_contendo_italico():
    """Regressão: a classe negada `[^*]+` no negrito fazia a linha inteira chegar
    ao site com os asteriscos crus. São 139 linhas em 20 arquivos do vault, no
    formato `**​*Cujo* não admite artigo**`."""
    h = md2html.converter("- ***Cujo* não admite artigo depois** — regra.")
    assert "<strong><em>Cujo</em> não admite artigo depois</strong>" in h, h
    assert "*" not in h.replace("&#42;", ""), f"sobrou asterisco cru: {h}"


def test_md2html_italico_contendo_negrito_continua_funcionando():
    """A forma inversa já funcionava; a correção não pode quebrá-la."""
    h = md2html.converter("*Fui eu **que fiz*** — relativo.")
    assert "<em>Fui eu <strong>que fiz</strong></em>" in h, h


def test_md2html_negrito_atravessa_quebra_de_linha():
    """O vault quebra linha no meio de negrito o tempo todo — o texto que chega ao
    conversor é um bloco inteiro, com `\\n` entre as linhas. Fechar o casamento na
    quebra devolvia 1.406 asteriscos crus ao site; foi medido no HTML gerado."""
    h = md2html.converter("texto **negrito que\ncruza a linha** fim")
    assert "<strong>negrito que cruza a linha</strong>" in h, h
    assert "*" not in h, h


def test_md2html_negrito_italico_junto_nao_deixa_asterisco():
    """`***x***` precisa ser tratado ANTES do negrito: o passo preguiçoso casaria
    `**` + `*x` + `**` e deixaria um `*` na página."""
    h = md2html.converter("***assim*** e ***outro***")
    assert h.count("<strong><em>") == 2, h
    assert "*" not in h, h


def test_md2html_wikilink_com_pipe_CRU_dentro_de_tabela():
    """Regressão: o pipe do wikilink era lido como separador — duas colunas viravam
    quatro e o link aparecia em texto puro na página. O escapado (`\\|`) já era
    tratado; o cru, que o vault também escreve, não era."""
    h = md2html.converter(
        "| Termo | Onde cai |\n|---|---|\n"
        "| Pronome | [[regencia|regência]] e [[crase|crase]] |\n")
    assert h.count("<td>") == 2, f"duas células, não quatro: {h}"
    assert "[[" not in h, "o wikilink não pode sobrar cru na página"
    assert ">regência<" in h and ">crase<" in h


def test_md2html_escapa_html_perigoso():
    h = md2html.converter("<script>alert(1)</script> texto")
    assert "<script>" not in h
    assert "&lt;script&gt;" in h


def test_md2html_tabela_e_blockquote():
    h = md2html.converter("| a | b |\n|---|---|\n| 1 | 2 |\n\n> nota\n")
    assert "<table>" in h and "<th>a</th>" in h and "<td>1</td>" in h
    assert "<blockquote>" in h


def test_md2html_wikilink_resolvido_e_morto():
    h = md2html.converter("[[crase]] e [[inexistente]]",
                          wikilink_resolver=lambda a: "../crase/" if a == "crase" else None)
    assert '<a href="../crase/">crase</a>' in h
    assert "wikilink-morto" in h


def test_nome_legivel():
    assert sb.nome_legivel("SEDES_2026") == "SEDES 2026"
    assert "(previsto)" in sb.nome_legivel("BB_2027_PREVISTO")


def test_parsear_flashcards_multiline_e_singleline():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "fc.md"
        f.write_text("---\nx: y\n---\n#flashcards\n\nP1\n??\nR1\n\nP2\n??\nR2\n",
                     encoding="utf-8")
        cards = sb.parsear_flashcards(f)
        assert len(cards) == 2 and cards[0] == {"f": "P1", "v": "R1"}
        f.write_text("---\n---\nA::B\nC::D\n", encoding="utf-8")
        assert len(sb.parsear_flashcards(f)) == 2


# --------------------------------------------------------------------------- #
# site_builder (integração)
# --------------------------------------------------------------------------- #
def _impressao_da_arvore(raiz: Path) -> dict:
    """Caminho -> (tamanho, mtime_ns, sha256) de todo arquivo sob `raiz`."""
    import hashlib
    out = {}
    for f in sorted(raiz.rglob("*")):
        if f.is_file():
            st = f.stat()
            out[str(f.relative_to(raiz))] = (
                st.st_size, st.st_mtime_ns,
                hashlib.sha256(f.read_bytes()).hexdigest())
    return out


def test_build_nao_escreve_no_vault():
    """A convenção nº 1 da skill — "o site é derivado, o vault é a fonte" — não
    tinha um único teste.

    Ela é o que autoriza rodar o build sem medo sobre um vault com meses de resumo
    escrito à mão, e estava garantida só por disciplina: toda escrita passar por
    `--out`. Uma regressão aqui não daria erro nenhum; daria um vault alterado.

    Compara conteúdo E mtime: `touch` sem mudar bytes já seria escrita, e um
    `write_text` que gravasse o mesmo conteúdo passaria por um diff de hash só.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_midia_local=True)
        antes = _impressao_da_arvore(base)
        assert antes, "fixture vazia não prova nada"
        _construir(base, Path(d) / "site")
        depois = _impressao_da_arvore(base)

        criados = sorted(set(depois) - set(antes))
        sumidos = sorted(set(antes) - set(depois))
        mudados = sorted(k for k in set(antes) & set(depois) if antes[k] != depois[k])
        assert not criados, f"o build criou arquivo no vault: {criados}"
        assert not sumidos, f"o build apagou arquivo do vault: {sumidos}"
        assert not mudados, f"o build alterou arquivo do vault: {mudados}"


def _construir(base: Path, out: Path):
    r = subprocess.run(
        [sys.executable, str(ROOT / "site_builder.py"),
         "--concurso-dir", str(base), "--out", str(out)],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_manifesto_guarda_a_origem_no_vault():
    """Sem `origem`, o deploy não sabe reconstruir o que já está no build.

    O envio é `rsync --delete` do build INTEIRO, mas o `--concurso-dir` nomeia um
    concurso só. Foi assim que o BB_2027_PREVISTO foi republicado com um build de
    véspera enquanto se publicava o SEDES_2026 — sem erro nenhum. Este campo é o
    que o `deploy.sh` lê para reconstruir todos antes de enviar.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        man = json.loads((out / "teste_2026" / ".concurso.json")
                         .read_text(encoding="utf-8"))
        assert man["origem"] == str(base)
        assert Path(man["origem"]).is_dir()


def test_versao_do_concurso_vem_do_metadado_e_nao_do_nome_da_pasta():
    """Na reconciliação a pasta NÃO é renomeada: a prevista segue `…_PREVISTO` depois de
    substituída, e a oficial nasce ao lado como `ORGAO_ANO`. Lendo o nome, o site
    mostrava as duas como concursos vivos e independentes — e uma prevista sem o
    sufixo no nome nem aparecia como prevista."""
    with tempfile.TemporaryDirectory() as d:
        raiz = Path(d) / "CONCURSOS"
        prev = _montar_concurso(raiz / "TESTE_2027_PREVISTO", meta={
            "orgao": "TESTE", "ano": 2027, "banca": "Banca X", "modo": "previsto",
            "versao": "V1-PREVISTO"})
        ofi = _montar_concurso(raiz / "TESTE_2027", meta={
            "orgao": "TESTE", "ano": 2027, "banca": "Banca X", "modo": "oficial",
            "versao": "V2-OFICIAL", "reconciliado_de": "TESTE_2027_PREVISTO"})
        outro = _montar_concurso(raiz / "OUTRO_2028", meta={
            "orgao": "OUTRO", "ano": 2028, "banca": "Banca Y", "modo": "previsto"})

        modelo = sc.coletar_concurso(prev)
        assert modelo["substituido_por"] == "TESTE_2027"
        assert modelo["meta"]["versao"] == "V1-PREVISTO"
        assert sc.coletar_concurso(ofi)["substituido_por"] is None
        assert sc.coletar_concurso(ofi)["meta"]["reconciliado_de"] == "TESTE_2027_PREVISTO"

        out = Path(d) / "site"
        for c in (prev, ofi, outro):          # a ordem do build não pode importar
            _construir(c, out)
        man = {p.parent.name: json.loads(p.read_text(encoding="utf-8"))
               for p in out.glob("*/.concurso.json")}
        assert man["teste_2027_previsto"]["substituido_por"] == "TESTE_2027"
        assert man["teste_2027"]["reconciliado_de"] == "TESTE_2027_PREVISTO"
        assert man["teste_2027"]["modo"] == "oficial" and man["outro_2028"]["modo"] == "previsto"

        raiz_html = (out / "index.html").read_text(encoding="utf-8")

        def cartao(slug: str) -> str:
            i = raiz_html.index(f'href="{slug}/index.html"')
            return raiz_html[i:raiz_html.index("</a>", i)]

        tag = '<span class="tag">{}</span>'.format
        assert tag("previsto") in cartao("teste_2027_previsto")
        assert tag("substituído") in cartao("teste_2027_previsto")
        assert "em vigor: TESTE 2027" in cartao("teste_2027_previsto")
        assert tag("oficial") in cartao("teste_2027") and tag("substituído") not in cartao("teste_2027")
        assert tag("previsto") in cartao("outro_2028"), "prevista sem PREVISTO no nome da pasta"
        assert raiz_html.index('href="teste_2027/index.html"') < \
            raiz_html.index('href="teste_2027_previsto/index.html"'), "a versão em vigor vem antes"

        capa_prev = (out / "teste_2027_previsto" / "index.html").read_text(encoding="utf-8")
        assert 'class="aviso-versao substituida"' in capa_prev and "<strong>TESTE 2027</strong>" in capa_prev
        assert 'href="../index.html">Concursos</a>' in capa_prev, "o aviso leva ao índice, que sempre existe"
        capa_ofi = (out / "teste_2027" / "index.html").read_text(encoding="utf-8")
        assert 'class="aviso-versao"' in capa_ofi and "TESTE 2027 (previsto)" in capa_ofi
        assert "aviso-versao" not in (out / "outro_2028" / "index.html").read_text(encoding="utf-8")

    # manifesto antigo, de antes de os campos existirem: aí, e só aí, vale o nome
    assert sb.etiquetas_de_versao({"concurso": "BB_2027_PREVISTO"}) == ["previsto"]
    assert sb.etiquetas_de_versao({"concurso": "X_2026_V3-RETIFICADO"}) == ["retificado"]
    assert sb.etiquetas_de_versao({"concurso": "SEDES_2026", "modo": "oficial"}) == []
    assert sb.etiquetas_de_versao({"concurso": "X_2027", "modo": "oficial",
                                   "versao": "V3-RETIFICADO", "reconciliado_de": "X_2027_V2"}) == ["retificado"]


def test_builder_gera_paginas_e_assets():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        r = _construir(base, out)
        # o contador tem de bater com o que foi realmente escrito. Ancorar um
        # inteiro aqui era dívida: qualquer página nova exigia editar o número, e o
        # número não dizia se o arquivo existia.
        assert r["paginas"] == len(list(out.rglob("index.html")))
        assert (out / "index.html").exists()            # índice raiz (concursos)
        assert (out / "teste_2026" / "index.html").exists()  # capa do concurso
        assert (out / "assets" / "site.css").exists()
        assert (out / "assets" / "site.js").exists()
        assert (_dir_assunto(out, "teste_2026", "crase") / "index.html").exists()


def test_recurso_com_link_vira_botao_abrir_e_sem_link_aponta_o_prompt():
    """Em cada aprofundamento, o bloco "Recursos no NotebookLM" traz os SEIS
    recursos: com link, "Abrir" leva ao NotebookLM em outra aba; sem link, "ver
    prompt" leva ao cartão daquele prompt na página do pacote. Nada é embutido —
    nem quando a mídia baixada ainda está na pasta."""
    import recursos_notebooklm as rnb
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_midia_local=True)
        out = Path(d) / "site"
        _construir(base, out)
        pasta = _dir_assunto(out, "teste_2026", "crase")
        crase = (pasta / "index.html").read_text(encoding="utf-8")
        assert "Recursos no NotebookLM" in crase
        # os seis, na ordem da tabela, uma vez cada (há um aprofundamento só)
        assert re.findall(r'data-recurso="([a-z_]+)"', crase) == list(rnb.CHAVES)

        audio = _linhas_do_recurso(crase, "audio")[0]
        assert f'href="{_escapar_html(LINK_AUDIO_CRASE)}"' in audio, audio
        assert 'target="_blank"' in audio and 'rel="noopener noreferrer"' in audio
        assert ">Abrir</a>" in audio and "ver prompt" not in audio
        assert 'class="recurso"' in audio                  # não é pendência

        video = _linhas_do_recurso(crase, "video")[0]       # sem link
        assert "pendente" in video and ">Abrir</a>" not in video
        ancora = f"prompt-video--{APROF_CRASE}"
        assert f'href="notebooklm/index.html#{ancora}"' in video, video
        assert "ver prompt" in video
        pacote = (pasta / "notebooklm" / "index.html").read_text(encoding="utf-8")
        assert f'id="{ancora}"' in pacote, "o prompt apontado tem de existir no pacote"

        # o link sai do site; a mídia não entra nele
        for tag in ("<audio", "<video", "<img", "<iframe", "<embed", "<object"):
            assert tag not in crase, f"{tag} na página do assunto"
        assert not (pasta / "media").exists()
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas



def _baralho(d, corpo):
    f = Path(d) / "flashcards-x.md"
    f.write_text("---\ntipo: flashcards\ntags: [flashcards/teste_2026/portugues]\n---\n\n"
                 "#flashcards/teste_2026/portugues\n\n" + corpo, encoding="utf-8")
    return f


def test_quiz_le_o_separador_simples():
    """A `concurso-aprofunda` 0.17 passa a emitir `?` (o `??` é o cartão REVERSO do
    plugin). O site só lia `??`: o baralho novo dava 0 cartões, o quiz sumia e o
    contador também dizia 0 — nenhum sintoma."""
    with tempfile.TemporaryDirectory() as d:
        f = _baralho(d, "P1\n?\nR1  <!-- regra -->\n<!--SR:!2026-12-20,14,270-->\n\nP2\n??\nR2\n")
        cards = sb.parsear_flashcards(f)
        assert cards == [{"f": "P1", "v": "R1"}, {"f": "P2", "v": "R2"}], cards
        assert sc.contar_cards(f) == 2


def test_quiz_le_frente_e_verso_de_varias_linhas():
    with tempfile.TemporaryDirectory() as d:
        f = _baralho(d, "Linha um da pergunta\nlinha dois?\n?\nResposta um.\nResposta dois.\n")
        assert sb.parsear_flashcards(f) == [
            {"f": "Linha um da pergunta linha dois?", "v": "Resposta um. Resposta dois."}]


def test_quiz_nao_inventa_cartao_com_dois_pontos_duplos_na_resposta():
    with tempfile.TemporaryDirectory() as d:
        f = _baralho(d, "Qual o horário?\n?\nAs 10::30 do dia.\nE mais nada.\n")
        cards = sb.parsear_flashcards(f)
        assert len(cards) == 1 and cards[0]["v"] == "As 10::30 do dia. E mais nada.", cards


def test_quiz_le_cartao_reverso_de_uma_linha():
    with tempfile.TemporaryDirectory() as d:
        f = _baralho(d, "casa:::house\nrua::street\n")
        assert sb.parsear_flashcards(f) == [{"f": "casa", "v": "house"},
                                            {"f": "rua", "v": "street"}]


def test_baralho_sem_cartao_legivel_e_avisado_no_modelo():
    """Baralho que existe e rende 0 cartões sumia do site em silêncio."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        fc = dir_aprof_crase(base) / f"flashcards-{NOME_BASE_CRASE}.md"
        assert sc.coletar_concurso(base)["baralhos_sem_cartao"] == []
        fc.write_text("---\ntipo: flashcards\n---\n#flashcards\n\nP1\n???\nR1\n", encoding="utf-8")
        m = sc.coletar_concurso(base)
        assert [Path(b).name for b in m["baralhos_sem_cartao"]] == [fc.name]


def test_builder_quiz_com_cards_embutidos():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        crase = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert 'class="cartao quiz"' in crase
        m = re.search(r'<script type="application/json">(.*?)</script>', crase, re.DOTALL)
        assert m and len(json.loads(m.group(1))) == 2


def test_builder_notebooklm_so_com_url():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "SEM_2026", com_url_nb=False)
        out = Path(d) / "s1"
        _construir(base, out)
        assert "Abrir no NotebookLM" not in (
            _dir_assunto(out, "sem_2026", "crase") / "index.html"
        ).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "COM_2026", com_url_nb=True)
        out = Path(d) / "s2"
        _construir(base, out)
        assert "Abrir no NotebookLM" in (
            _dir_assunto(out, "com_2026", "crase") / "index.html"
        ).read_text(encoding="utf-8")


def _auditar_links(out: Path) -> tuple[list, list]:
    """Resolve todo href/src do site contra o disco. Devolve (quebrados, órfãos).

    A versão anterior usava `([^"#?]+)`, o que fazia a regex **não casar nada**
    quando a URL tinha `#` ou `?` — ou seja, link com âncora passava sem ser
    verificado. Como o md2html agora gera âncoras de heading, uma classe inteira de
    link ficaria fora de cobertura exatamente quando passou a existir.

    Também exige `index.html` em link de diretório (senão o nginx devolve 403 ou
    listagem) e acusa página gerada que ninguém aponta — com a navegação crescendo,
    esquecer de linkar uma seção é plausível e invisível de outra forma.
    """
    quebrados: list[str] = []
    apontadas: set[Path] = set()
    paginas = {p.resolve() for p in out.rglob("index.html")}

    for f in sorted(out.rglob("*.html")):
        h = f.read_text(encoding="utf-8")
        for attr in ("href", "src"):
            for bruto in re.findall(rf'{attr}="([^"]+)"', h):
                if bruto.startswith(("http", "mailto:", "#", "data:")):
                    continue
                caminho, _, frag = bruto.partition("#")
                caminho = caminho.split("?")[0]
                if not caminho:
                    continue
                alvo = (f.parent / caminho).resolve()
                if alvo.is_dir():                 # link de diretório precisa de index
                    alvo = alvo / "index.html"
                if not alvo.exists():
                    quebrados.append(f"{f.relative_to(out)} -> {bruto}")
                    continue
                if alvo in paginas:
                    apontadas.add(alvo)
                if frag:                          # a âncora tem de existir no destino
                    if f'id="{frag}"' not in alvo.read_text(encoding="utf-8"):
                        quebrados.append(
                            f"{f.relative_to(out)} -> {bruto} (âncora inexistente)")

    raiz = (out / "index.html").resolve()
    orfas = sorted(str(p.relative_to(out)) for p in paginas - apontadas - {raiz})
    return quebrados, orfas


def test_builder_links_internos_resolvem():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        quebrados, _orfas = _auditar_links(out)
        assert not quebrados, quebrados


def test_builder_nao_gera_pagina_orfa():
    """Página gerada e não linkada de lugar nenhum é trabalho invisível."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        _quebrados, orfas = _auditar_links(out)
        assert not orfas, orfas


def test_auditor_de_links_pega_ancora_e_diretorio_sem_index():
    """Contra-prova do auditor: ele tem de reprovar o que antes passava calado."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "site"
        (out / "vazio").mkdir(parents=True)
        (out / "index.html").write_text(
            '<a href="vazio/">dir sem index</a>'
            '<a href="alvo/index.html#nao-existe">âncora morta</a>',
            encoding="utf-8")
        (out / "alvo").mkdir()
        (out / "alvo" / "index.html").write_text(
            '<h2 id="existe">x</h2>', encoding="utf-8")
        quebrados, _ = _auditar_links(out)
        assert any("vazio/" in q for q in quebrados)
        assert any("âncora inexistente" in q for q in quebrados)



# --------------------------------------------------------------------------- #
# prioridade, banca, multi-concurso, mídias e tema
# --------------------------------------------------------------------------- #
def test_prefixo_e_relativo_calculados_da_rota():
    """Substitui os prefixos literais (`"../"`, `"../../"`, `"../../../"`) que
    estavam espalhados pelos templates. Prefixo errado é a regressão mais comum
    desta skill, e cada nível de pasta novo exigia acertar todos na mão."""
    assert sb.prefixo_de("index.html") == ""
    assert sb.prefixo_de("conc/index.html") == "../"
    assert sb.prefixo_de("conc/mat/assunto/index.html") == "../../../"

    # irmão na mesma matéria
    assert sb.relativo("c/m/crase/index.html", "c/m/regencia/index.html") \
        == "../crase/index.html"
    # subir até a raiz do site (assets)
    assert sb.relativo("assets/site.css", "c/m/a/index.html") \
        == "../../../assets/site.css"
    # capa a partir da matéria, e índice raiz a partir da capa
    assert sb.relativo("c/index.html", "c/m/index.html") == "../index.html"
    assert sb.relativo("index.html", "c/index.html") == "../index.html"
    # âncora preservada
    assert sb.relativo("c/m/a/index.html#flashcards", "c/m/b/index.html") \
        == "../a/index.html#flashcards"


def test_rotas_casa_as_convencoes_de_wikilink_do_vault():
    """Os wikilinks do SEDES usam caminho absoluto do vault e os do BB, nome nu.
    Reduzir ao basename sem extensão faz as duas caírem na mesma chave."""
    r = sb.Rotas()
    r.registrar("c/m/crase/index.html", "crase", "crase--padrao--pestana--SEDES_2026")
    for alvo in ("crase",
                 "crase.md",
                 "CRASE",
                 "_COMUM/03-APROFUNDAMENTO/lingua-portuguesa/assuntos/crase",
                 "crase--padrao--pestana--SEDES_2026.md"):
        assert r.rota_de(alvo) == "c/m/crase/index.html", alvo
    assert r.rota_de("nao-existe") is None


def test_resolvedor_global_atravessa_materia():
    """O resolvedor anterior era uma closure sobre os assuntos da MESMA matéria, e
    todo wikilink que atravessava matéria ou apontava para documento morria."""
    r = sb.Rotas()
    r.registrar("c/portugues/crase/index.html", "crase")
    r.registrar("c/suas/loas/index.html", "loas")
    resolver = r.resolvedor("c/portugues/crase/index.html")
    assert resolver("loas") == "../../suas/loas/index.html"
    assert resolver("inexistente") is None


def test_rotas_tem_tres_classes_de_alvo():
    """Nem todo alvo de wikilink é página: flashcards são artefato embutido (viram
    âncora) e anexo de seção é arquivo copiado. Mídia do NotebookLM NÃO é alvo: o
    site não a copia, então não há rota — nem com o arquivo ainda na pasta."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_midia_local=True)
        m = sc.coletar_concurso(base)
        rotas, plano = sb.montar_rotas(m, "teste_2026")

        raiz_a = "teste_2026/cargo-x/materias/portugues/crase"
        # página
        assert rotas.rota_de("crase") == f"{raiz_a}/index.html"
        # artefato embutido -> âncora na página que o hospeda
        assert rotas.rota_de(f"flashcards-{NOME_BASE_CRASE}") == f"{raiz_a}/index.html#flashcards"
        # anexo de seção -> caminho do arquivo dentro do site
        assert rotas.rota_de("lei-1234-1990.pdf") \
            == "teste_2026/comum/materiais/arquivos/leis-baixadas/lei-1234-1990.pdf"
        # mídia baixada -> sem rota: nada é copiado, nada há para apontar
        assert (dir_aprof_crase(base) / f"podcast-{NOME_BASE_CRASE}.m4a").exists()
        assert rotas.rota_de(f"podcast-{NOME_BASE_CRASE}.m4a") is None
        assert rotas.rota_de(f"mapa-mental-{NOME_BASE_CRASE}.png") is None
        assert not [r for r in rotas._por_nome.values() if "/media/" in r]
        # o plano cobre capa, os dois escopos, suas seções, documentos e assuntos
        tipos = [p["tipo"] for p in plano]
        assert tipos[0] == "capa"
        assert tipos.count("escopo") == 2
        assert tipos.count("assunto") == 2
        assert "secao" in tipos and "documento" in tipos


def test_wikilink_de_flashcards_aponta_para_a_ancora_do_quiz():
    """Antes, TODO wikilink morto do site real apontava para flashcards."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        md = dir_aprof_crase(base) / f"{NOME_BASE_CRASE}.md"
        md.write_text(md.read_text(encoding="utf-8")
                      + f"\nVer [[flashcards-{NOME_BASE_CRASE}]].\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(
            encoding="utf-8")
        assert 'href="index.html#flashcards"' in h
        assert 'id="flashcards"' in h
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados


def test_escopo_vem_do_primeiro_componente_do_caminho():
    """Regressão do bug do `_GERAL`. A versão anterior procurava o segmento
    `03-MAPAS` no caminho e devolvia o componente anterior — mas o aprofundamento
    vive em `03-APROFUNDAMENTO`, então a condição nunca casava com o vault real e
    TODA matéria caía em `_GERAL`, deixando a capa sem agrupamento nenhum.

    O teste antigo não pegava porque a fixture montava os assuntos sob
    `03-MAPAS-MATERIAS`, um layout que a concurso-aprofunda não produz.
    """
    base = Path("/v/SEDES_2026")
    casos = {
        "_COMUM/03-APROFUNDAMENTO/lingua-portuguesa": "_COMUM",
        "AGENTE-COMERCIAL/03-APROFUNDAMENTO/vendas-e-negociacao": "AGENTE-COMERCIAL",
        "CARGO-X/03-MAPAS-MATERIAS/portugues": "CARGO-X",
        "portugues": "_GERAL",           # layout achatado: matéria na raiz
    }
    for rel, esperado in casos.items():
        assert sc.cargo_de(base / rel, base) == esperado, rel
    assert sc.cargo_de(Path("/outro/lugar"), base) == "_GERAL"


def test_recurso_do_assunto_e_uniao_dos_aprofundamentos():
    """Regressão: a presença era herdada do aprofundamento PRINCIPAL, então um
    assunto cujo recurso estivesse no aprofundamento secundário aparecia sem nada.
    No vault real era o caso do único assunto com podcast, vídeo e mapa mental — o
    site anunciava "0 com áudio" na matéria inteira.

    A união não pode depender da ordem, e este teste tem de continuar exercitando o
    caso difícil: o link fica no aprofundamento que NÃO é o principal. Como hoje o
    principal é o `padrao`, é o `detalhado` que o carrega.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False)
        alvo = _mat_vault(base) / "assuntos" / "crase"
        # o `padrao--pestana` da fixture ordena primeiro e está SEM link
        # (`com_recursos=False`); o detalhado, criado aqui, é quem o carrega
        p = alvo / "detalhado--pestana"
        p.mkdir(parents=True)
        (p / f"crase--detalhado--pestana--{CONCURSO_FIX}.md").write_text(
            '---\ntitle: "Crase"\nfontes: "Pestana"\n---\nx\n', encoding="utf-8")
        _pack_como_a_aprofunda_gera(p)
        _registrar_recurso(p, "audio", LINK_AUDIO_CRASE)

        a = sc.coletar_assunto(alvo)
        assert a["aprofundamentos"][0]["nivel"] == "padrao"         # principal
        assert a["aprofundamentos"][0]["recursos"]["audio"] is None
        assert a["recursos"]["audio"] == LINK_AUDIO_CRASE, \
            "presença deve ser a UNIÃO, não a do principal"

        m = sc.coletar_materia(alvo.parent.parent)
        assert m["n_com_audio"] == 1


def test_rebuild_nao_deixa_pasta_do_layout_antigo():
    """Regressão: `construir()` só fazia mkdir, então pasta de layout anterior
    sobrevivia em out/ — e o `rsync --delete` do deploy NÃO a remove, porque ela
    existe na origem. A limpeza tem de ser escopada ao concurso: apagar o destino
    inteiro mataria os concursos irmãos e o assets/ compartilhado."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "site"
        aaa = _montar_concurso(Path(d) / "AAA_2026")
        _construir(aaa, out)
        _construir(_montar_concurso(Path(d) / "BBB_2027"), out)

        orfa = out / "aaa_2026" / "layout-antigo"
        orfa.mkdir(parents=True)
        (orfa / "index.html").write_text("velho", encoding="utf-8")

        _construir(aaa, out)           # rebuild do MESMO concurso
        assert not orfa.exists(), "pasta órfã sobreviveu ao rebuild"
        # o irmão e os assets compartilhados NÃO podem ter sido levados
        assert (out / "bbb_2027" / "index.html").exists()
        assert (out / "assets" / "site.css").exists()
        assert (out / "index.html").exists()


def test_rotulo_do_escopo_nao_expoe_convencao_de_pasta():
    assert sb.nome_escopo("_COMUM") == "Comum a todos os cargos"
    assert sb.nome_escopo("_GERAL") == ""          # escopo implícito: sem rótulo
    assert sb.nome_escopo("AGENTE-COMERCIAL") == "AGENTE-COMERCIAL"


def test_capa_agrupa_por_escopo():
    """O agrupamento por COMUM/cargo dentro do concurso — item 1 do pedido, que
    nunca funcionou porque `cargo_de()` caía sempre em `_GERAL`.

    A capa lista os GALHOS (um card por escopo). A grade de matérias, que ficava
    aqui, desceu para o hub do escopo: na capa o que se faz é escolher o cargo.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # matéria aprofundada sob _COMUM, como no vault real
        outra = base / "_COMUM" / "03-APROFUNDAMENTO" / "suas" / "assuntos" / "loas"
        outra.mkdir(parents=True)
        (outra / "loas.md").write_text('---\ntitle: "LOAS"\n---\nx\n', encoding="utf-8")

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "index.html").read_text(encoding="utf-8")
        assert "CARGO-X" in h and "Comum a todos os cargos" in h
        assert '<span class="tag">comum</span>' in h
        assert "_COMUM" not in h, "convenção de pasta não deve vazar para a página"
        # os dois hubs de escopo existem e a capa aponta para eles
        assert (out / "teste_2026" / "comum" / "index.html").exists()
        assert (out / "teste_2026" / "cargo-x" / "index.html").exists()
        assert 'href="comum/index.html"' in h and 'href="cargo-x/index.html"' in h
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas


def test_cargo_com_catalogo_proprio_ainda_ve_o_do_comum():
    """Regressão: quando o cargo ganhou catálogo próprio, a seção passou a ter um
    documento só, COLAPSOU numa página de documento, e o bloco de herança sumiu
    junto — o cargo exibia a própria bibliografia e perdia o caminho para a do
    comum, que é a maior. O caso do fixture (cargo SEM catálogo) não pegava isto.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        proprio = base / "CARGO-X" / "04-MATERIAIS"
        proprio.mkdir(parents=True)
        (proprio / "livros-recomendados.md").write_text(
            "# Catálogo\n\n### Obra do Cargo\n\n- **Autor:** Fulano\n\n^mat-fulano-obra\n",
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        pag = out / "teste_2026" / "cargo-x" / "materiais" / "index.html"
        h = pag.read_text(encoding="utf-8")
        assert 'id="mat-fulano-obra"' in h, "o catálogo próprio do cargo não saiu"
        assert "Comum a todos os cargos" in h, "perdeu o caminho para a bibliografia do comum"
        m = re.search(r'class="botao" href="([^"]+)"', h)
        assert m and (pag.parent / m.group(1)).resolve().exists(), \
            "link para o comum quebrado na página colapsada"


def test_cargo_herda_a_pagina_de_materiais_do_comum():
    """A bibliografia mora no `_COMUM` e o cargo não tinha caminho nenhum até ela.

    A coleta é por escopo, e três filtros em cascata descartavam a seção
    inexistente **sem avisar**: `coletar_escopo` só anexa seção com conteúdo,
    `montar_rotas` não cria rota do que não existe e `pagina_escopo` pula grupo
    vazio. Medido no vault em 03/08/2026: 5 dos 7 escopos sem `04-MATERIAIS`.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        pag = out / "teste_2026" / "cargo-x" / "materiais" / "index.html"
        assert pag.exists(), "cargo continua sem página de materiais"
        h = pag.read_text(encoding="utf-8")
        assert "Comum a todos os cargos" in h, "não diz de onde herdou"
        m = re.search(r'class="botao" href="([^"]+)"', h)
        assert m, "sem link para a página do comum"
        assert (pag.parent / m.group(1)).resolve().exists(), \
            f"link herdado aponta para página inexistente: {m.group(1)}"


def test_heranca_nao_duplica_anexo_no_cargo():
    """Herda por REFERÊNCIA. Copiar os PDFs para cada cargo é o defeito que já fez
    o site pular de 78 para 685 arquivos."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        no_cargo = list((out / "teste_2026" / "cargo-x").rglob("*.pdf"))
        assert not no_cargo, f"anexo duplicado no cargo: {[p.name for p in no_cargo]}"
        assert list((out / "teste_2026" / "comum").rglob("lei-1234-1990.pdf")), \
            "o anexo sumiu do escopo que realmente o tem"


def test_material_por_topico_classifica_e_lista():
    """O bloco agregado não tinha NENHUMA asserção — só CSS."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "materias" / "portugues"
             / "index.html").read_text(encoding="utf-8")
        assert "Material por tópico" in h
        assert "📕" in h and "✎" in h, "ícone de livro/questões sumiu da lista"
        assert "Pestana" in h, "o item do mapa não chegou ao bloco agregado"


def test_material_por_topico_aponta_para_a_pagina_de_materiais():
    """O texto antigo mandava a 'Materiais, no menu do concurso' — menu que não
    existe, para uma página que no cargo também não existia."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        pag = (out / "teste_2026" / "cargo-x" / "materias" / "portugues"
               / "index.html")
        h = pag.read_text(encoding="utf-8")
        assert "no menu do concurso" not in h, "a frase morta continua na página"
        m = re.search(r'<a href="([^"]+)">a bibliografia completa fica em Materiais</a>', h)
        assert m, "sem link para a bibliografia"
        assert (pag.parent / m.group(1)).resolve().exists(), \
            f"link da bibliografia quebrado: {m.group(1)}"


def test_tipo_do_material_nao_chuta_rotulo_desconhecido():
    """~40 dos 458 itens do vault usam rótulo fora da tripla do template. Eles não
    podem sumir nem virar palpite."""
    assert sb.tipo_do_material("Livro: *X* — Y")[0] == "livro"
    assert sb.tipo_do_material("Questões: qconcursos")[0] == "questoes"
    assert sb.tipo_do_material("YouTube: canal")[0] == "video"
    assert sb.tipo_do_material("Norma-fonte: Lei 8.742")[0] == "norma"
    tipo, icone = sb.tipo_do_material("Referência de apoio (gratuito): blog")
    assert tipo == "outro", f"chutou o tipo: {tipo}"
    assert icone, "item sem tipo ficou sem marcador — some da lista"


def test_wikilink_com_ancora_resolve_pela_ancora_nao_pelo_nome():
    """Há um `livros-recomendados.md` por escopo — sete no concurso real.

    `Rotas.chave` reduz tudo ao basename, então `[[…/livros-recomendados#^mat-x]]`
    caía sempre na PRIMEIRA página homônima registrada: 160 links de material
    apontaram para uma âncora que não existia naquela página. A âncora é única
    dentro do concurso e por isso vence o nome.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # dois catálogos homônimos, cada um com a sua âncora
        for escopo, ancora in (("_COMUM", "mat-do-comum"), ("CARGO-X", "mat-do-cargo")):
            pasta = base / escopo / "04-MATERIAIS"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / "livros-recomendados.md").write_text(
                f"# Catálogo\n\n### Obra\n\n- **Autor:** Fulano\n\n^{ancora}\n",
                encoding="utf-8")
        # o mapa do CARGO cita a âncora que vive no catálogo do CARGO
        mapa = base / "CARGO-X" / "03-MAPAS-MATERIAS" / "01-portugues.md"
        texto = mapa.read_text(encoding="utf-8").replace(
            "- Livro: *Gramática* — Pestana (Método).",
            "- Livro: [[CARGO-X/04-MATERIAIS/livros-recomendados#^mat-do-cargo|Obra]]")
        mapa.write_text(texto, encoding="utf-8")

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "materias" / "portugues"
             / "index.html").read_text(encoding="utf-8")
        m = re.search(r'<a href="([^"]*#mat-do-cargo)"', h)
        assert m, f"o link com âncora não virou href: {h[:400]}"
        arq, _, anc = m.group(1).partition("#")
        alvo = (out / "teste_2026" / "cargo-x" / "materias" / "portugues" / arq).resolve()
        assert alvo.exists(), f"aponta para página inexistente: {m.group(1)}"
        assert f'id="{anc}"' in alvo.read_text(encoding="utf-8"), \
            f"a página não contém a âncora {anc} — resolveu pela homônima errada"


def test_backup_nao_vira_anexo_publicado():
    """Os scripts que reescrevem material deixam `.md.bak` ao lado do arquivo.

    A varredura recursiva os transformava em anexo: os backups apareciam no site
    como arquivo para baixar — e, por existir um "anexo", a seção deixava de
    colapsar num documento só e ganhava uma página de índice a mais, escondendo
    o conteúdo do catálogo um clique adiante.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = base / "_COMUM" / "04-MATERIAIS"
        (mat / "livros-recomendados.md.bak").write_text("# backup\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        assert not list(out.rglob("*.bak")), \
            f"backup publicado: {[p.name for p in out.rglob('*.bak')]}"
        m = sc.coletar_concurso(base)
        anexos = [a["arquivo"] for e in _escopos(m) for s in e["secoes"]
                  for a in s["anexos"]]
        assert not [a for a in anexos if a.endswith(".bak")], anexos


def test_block_id_do_obsidian_vira_ancora_invisivel():
    """`^mat-pestana-gramatica` é METADADO, não conteúdo.

    No Obsidian ele é invisível no modo leitura e é o alvo de `[[nota#^id]]`.
    Sem tratamento ele saía como texto visível na página **e** o wikilink de
    âncora resolvia para um id inexistente — o link levava à página certa e não
    pulava a lugar nenhum. Parece funcionar, que é o pior dos dois mundos.
    """
    h = md2html.converter("### Obra\n\n- **Autor:** X\n\n^mat-pestana-gramatica\n")
    assert 'id="mat-pestana-gramatica"' in h, h
    assert "^mat-pestana-gramatica" not in h, "o id saiu como texto visível"
    # o wikilink de âncora tem de cair EXATAMENTE nesse id
    assert md2html.slug_ancora("^mat-pestana-gramatica") == "mat-pestana-gramatica"


def test_circunflexo_no_meio_do_texto_nao_vira_ancora():
    h = md2html.converter("Custo ^2 e potência.\n")
    assert "ancora-bloco" not in h, h


def test_secoes_numeradas_viram_paginas_com_anexos():
    """Item 2 do pedido: todo o conteúdo abaixo do concurso, não só o
    aprofundamento. Os `.md` viram documento; o resto vira anexo copiado, porque o
    nginx só serve `/srv/site` — sem a cópia, o link da lei só funcionaria na
    máquina do vault."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)

        comum = out / "teste_2026" / "comum"
        # documento de seção
        assert (comum / "edital" / "edital-resumo" / "index.html").exists()
        assert (comum / "edital" / "index.html").exists()
        assert (comum / "materiais" / "index.html").exists()
        assert (comum / "historico" / "index.html").exists()
        assert (comum / "sinergia" / "index.html").exists()
        # seções do cargo
        cargo = out / "teste_2026" / "cargo-x"
        for slug in ("cronograma", "discursiva", "titulos"):
            assert (cargo / slug / "index.html").exists(), slug
        # anexos copiados, preservando a subpasta do vault
        assert (comum / "materiais" / "arquivos" / "leis-baixadas"
                / "lei-1234-1990.pdf").exists()
        assert (comum / "edital" / "arquivos" / "edital-original.pdf").exists()

        # 00-INDICE e 99-Status são LIDOS, não republicados
        todo_html = "\n".join(p.read_text(encoding="utf-8")
                              for p in out.rglob("index.html"))
        assert "00-INDICE" not in todo_html
        assert not list(out.rglob("*99-status*"))

        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas


def test_estudo_agrupa_por_topico_e_por_prioridade():
    """Dois eixos de leitura para o mesmo conjunto: a ordem do edital (o que a
    prova cobra) e a prioridade (por onde começar)."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert 'data-eixo-alvo="topico"' in h and 'data-eixo-alvo="prioridade"' in h
        assert 'data-eixo="topico"' in h and 'data-eixo="prioridade"' in h
        assert 'class="grupo-topico"' in h
        # a Crase tem topico_id gravado; a Regência não — e isso fica VISÍVEL
        assert "Emprego do acento indicativo de crase" in h
        assert "Ainda sem tópico" in h
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados


def test_agrupamento_por_topico_usa_o_vinculo_gravado_nao_o_slug():
    """A regra de nunca inferir por slug continua valendo. O que mudou é que
    agora existe dado gravado pela Etapa 2 — e dado gravado não é inferência."""
    def _assunto(slug, titulo, topicos):
        return {"slug": slug, "titulo": titulo, "topico_id": topicos,
                "progresso": {"total": 0, "feitos": 0}, "recursos": {},
                "flashcards": {}, "niveis": [], "n_fontes": 0,
                "n_aprofundamentos": 1, "fontes": []}

    materia = {
        "mapa": {"topicos": [{"numero": 1, "titulo": "Tópico A", "slug": "topico-a"},
                             {"numero": 2, "titulo": "Tópico B", "slug": "topico-b"}]},
        "assuntos": [
            # slug NÃO bate com nenhum tópico, mas o vínculo gravado diz onde vai
            _assunto("assunto-de-nome-diferente", "X", ["topico-b"]),
            _assunto("sem-vinculo", "Y", []),
        ],
    }
    h = sb.agrupar_por_topico(materia, lambda a: "#")
    assert "Tópico B" in h and "Tópico A" not in h
    assert "Ainda sem tópico" in h


def test_material_proprio_e_fonte_para_o_card_e_nao_para_a_pergunta_externa():
    """Duas perguntas diferentes, duas funções.

    `fontes_externas` responde "há obra de terceiro?" e segue excluindo o
    material próprio. `fontes_do_assunto` responde "o que sustenta este texto?"
    e o inclui — é o que o card conta. Usar a primeira para contar deixava **6
    assuntos do vault com card mudo**: os que só têm `padrao--proprio` davam
    zero, e zero não vira selo nem entra na linha de contexto, então o leitor
    não distinguia "escrito do zero" de "faltou declarar a fonte".
    """
    aprofs = [
        {"fontes_id": ["lei-8069"], "fontes": "Lei nº 8.069/1990"},
        {"fontes_id": ["proprio"], "fontes": "material próprio"},
    ]
    # devolve SLUGS do id (canônicos), não o texto livre do frontmatter
    assert sc.fontes_externas(aprofs) == ["lei-8069"]
    assert sc.fontes_externas([aprofs[1]]) == []
    # o card conta as duas, e sabe que uma delas é própria
    assert sc.fontes_do_assunto(aprofs) == ["lei-8069", "proprio"]
    assert sc.tem_material_proprio(aprofs) is True
    assert sc.tem_material_proprio([aprofs[0]]) is False
    # assunto SÓ com material próprio conta 1, nunca 0
    assert len(sc.fontes_do_assunto([aprofs[1]])) == 1


def test_selo_conta_fontes_pelo_id_nao_pelo_texto_livre():
    """Dados literais do vault: a MESMA obra grafada de dois jeitos entre níveis.

    `compreensao-de-textos` tem `padrao--pestana+rosenthal` com o Pestana escrito
    como NOME DE ARQUIVO e `detalhado--pestana+rosenthal` com o mesmo Pestana
    escrito como TÍTULO. A união dos textos dá 3; as fontes são 2. Medido: 15 dos
    29 assuntos multi-nível do vault exibiam número inflado por isso.
    """
    aprofs = [
        {"fontes_id": ["pestana", "rosenthal"],
         "fontes": "A-Gramatica-para-Concursos-Fernando-Pestana.pdf, "
                   "Gramática para Concursos (Rosenthal)"},
        {"fontes_id": ["pestana", "rosenthal"],
         "fontes": "A Gramática para Concursos (Pestana), "
                   "Gramática para Concursos (Rosenthal)"},
    ]
    assert len(sc.fontes_externas(aprofs)) == 2, sc.fontes_externas(aprofs)


def test_material_proprio_em_layout_legado_nao_conta_como_fonte():
    """O filtro de `proprio` testava a PASTA para decidir sobre o FRONTMATTER.

    Em layout legado `parse_id` falha e `fontes_id` sai `[]`; como `[] != ["proprio"]`,
    o texto "material próprio" era contado como fonte externa — o site afirmando
    que existe fonte onde o próprio arquivo declara que não há.
    """
    aprofs = [{"fontes_id": [], "fontes": "material próprio"}]
    assert sc.fontes_externas(aprofs) == [] or sc.fontes_externas(aprofs) == set(), \
        sc.fontes_externas(aprofs)
    # e sem id parseável não há o que contar — o card não inventa fonte
    assert sc.fontes_do_assunto(aprofs) == []


def test_modelo_nao_publica_campo_que_ninguem_le():
    """`rotulo` era gravado no modelo e o builder NUNCA o lia — recalculava com
    `rotulo_aprof`, em formato diferente ("Detalhado — pestana" × "Pestana ·
    Detalhado"). Duas regras para o mesmo dado, e uma delas morta."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = sc.coletar_materia(_mat_vault(base))
        aprofs = [ap for a in m["assuntos"] for ap in a.get("aprofundamentos", [])]
        assert aprofs, "fixture sem aprofundamento — o teste não mede nada"
        assert all("rotulo" not in ap for ap in aprofs), \
            "campo morto `rotulo` continua no modelo"


def test_ficha_e_notebook_nomeiam_coisas_diferentes():
    """As duas listas de "fonte" convivem na página sem se confundirem.

    São conceitos distintos: o que sustenta o TEXTO (o id, a obra lida) e o que
    SOBE ao notebook (a nota + leis de apoio). Um assunto de norma tem 1 fonte e
    manda 6 ao notebook; um de livro tem 2 e manda 1. Escrever "fontes" duas
    vezes sem qualificador na mesma tela é o que gerou a dúvida que originou
    esta série de correções.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = _mat_vault(base) / "assuntos" / "crase" / "padrao--pestana"
        alvo.mkdir(parents=True, exist_ok=True)
        (alvo / "crase--padrao--pestana--TESTE_2026.md").write_text(
            '---\ntitle: "Crase"\naprofundamento: "padrao--pestana"\nnivel: padrao\n'
            'fontes: "A Gramática para Concursos (Pestana)"\n'
            'fontes_notebook: [lei-8742-1993-loas.pdf, resolucao-cnas-109.pdf]\n'
            'status: concluido\n---\n\n## Resumo\n\nTexto.\n', encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "crase" / "index.html").read_text(encoding="utf-8")

        # o que sustenta o texto aparece com o nome da obra
        assert "Pestana" in h, "a fonte do aprofundamento sumiu da ficha"
        # o que sobe ao notebook aparece QUALIFICADO, nunca como "fontes" solto
        assert "notebook" in h.lower(), "as fontes do notebook não aparecem"
        assert "lei-8742-1993-loas.pdf" in h, "a lei declarada não foi publicada"


def test_notebook_declarado_vazio_diz_que_foi_conferido():
    """`fontes_notebook: []` não é o mesmo que campo ausente.

    Ausente, vazio e desconhecido são três coisas — a mesma regra das barras.
    Um assunto de livro sobe legitimamente só a nota; um cuja lista falhou sobe
    só a nota também. Sem dizer qual é qual, os dois ficam idênticos na tela, e
    foi essa indistinção que gerou o relato "os notebooks só receberam uma
    fonte". Campo ausente segue sem bloco: aí de fato não se sabe.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mv = _mat_vault(base) / "assuntos"
        for slug, linha in (("crase", "fontes_notebook: []\n"), ("sintaxe", "")):
            alvo = mv / slug / "padrao--pestana"
            alvo.mkdir(parents=True, exist_ok=True)
            (alvo / f"{slug}--padrao--pestana--TESTE_2026.md").write_text(
                f'---\ntitle: "{slug}"\naprofundamento: "padrao--pestana"\n'
                f'nivel: padrao\nfontes: "A Gramática para Concursos (Pestana)"\n'
                f'{linha}status: concluido\n---\n\n## Resumo\n\nTexto.\n',
                encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        mdir = _dir_materia(out, "teste_2026")

        vazio = (mdir / "crase" / "index.html").read_text(encoding="utf-8")
        assert "Fontes do notebook" in vazio, \
            "declarado vazio tem de dizer que foi conferido, não sumir"
        assert "Só a nota deste assunto" in vazio

        ausente = (mdir / "sintaxe" / "index.html").read_text(encoding="utf-8")
        assert "Fontes do notebook" not in ausente, \
            "campo ausente não pode afirmar nada — não se sabe"


def test_todo_card_aprofundado_diz_quantas_fontes():
    """Card de assunto aprofundado nunca fica mudo sobre fonte.

    Medido no vault antes da correção: dos 148 assuntos aprofundados, **101**
    não diziam quantas fontes têm (o selo exigia `> 1`, e o nome ia solto na
    linha de contexto) e **6** não diziam nada — os que só têm `padrao--proprio`
    contavam zero, e zero não vira selo nem entra na linha. Duas regras
    diferentes produzindo o mesmo silêncio.
    """
    # uma fonte: selo no singular, e o nome continua na linha de contexto
    h = sb.selos_aprofundamento({"niveis": ["padrao"], "n_fontes": 1,
                                 "n_aprofundamentos": 1, "fontes": ["Abreu"]})
    assert "📚 1 fonte" in h and "1 fontes" not in h, h

    # duas: plural, como antes
    assert "📚 2 fontes" in sb.selos_aprofundamento(
        {"niveis": ["padrao"], "n_fontes": 2, "n_aprofundamentos": 1,
         "fontes": ["Pestana", "Rosenthal"]})

    # material próprio conta E se anuncia — era o card totalmente mudo
    proprio = {"niveis": ["padrao"], "n_fontes": 1, "n_aprofundamentos": 1,
               "fontes": ["material próprio"], "tem_proprio": True}
    h = sb.selos_aprofundamento(proprio)
    assert "📚 1 fonte" in h, h
    assert "Material próprio" in h, h

    # e a linha de contexto não repete o que o selo já disse. Conta só o texto
    # VISÍVEL: o `title=` é tooltip, e lá o nome da fonte é legítimo.
    card = sb.card_assunto({**proprio, "titulo": "Copywriting", "slug": "copywriting",
                            "progresso": {"total": 0, "feitos": 0}, "recursos": {},
                            "flashcards": {}, "sinais": {}}, "x/index.html")
    visivel = re.sub(r'\s\w+="[^"]*"', "", card)
    assert visivel.lower().count("aterial próprio") == 1, \
        f"o card anunciou material próprio duas vezes: {visivel}"


def test_rotulo_do_aprofundamento_proprio_descreve_o_artefato():
    """`proprio` é token de PATH, não nome de fonte: a cascata genérica faria
    title-case e sairia "Proprio · Padrão" — que não descreve nada e ainda perde
    o acento."""
    assert sb.rotulo_aprof({"nivel": "padrao", "fontes_id": ["proprio"]}) \
        == "Material próprio · Padrão"
    assert sb.rotulo_aprof({"nivel": "detalhado", "fontes_id": ["proprio"]}) \
        == "Material próprio · Detalhado"
    # fonte de verdade continua como era
    assert sb.rotulo_aprof({"nivel": "padrao", "fontes_id": ["pestana"]}) \
        == "Pestana · Padrão"


def test_agrupamento_por_topico_nao_vira_moldura_sem_conteudo():
    """O tópico vem do edital, verbatim — não é nosso para engordar. Mas edital
    plano existe: o do BB tem 24 itens numa matéria só e cada assunto nasceu 1:1
    de um item, então "agrupar" renderizava 15 cabeçalhos pesados para 15 cards.
    Quando o agrupamento não reduz nada, vira grade corrida e o tópico desce
    para o card — a mesma informação do edital, sem a moldura."""
    def _a(slug, tid, titulo=None):
        return {"slug": slug, "titulo": titulo or slug, "topico_id": [tid],
                "progresso": {"total": 0, "feitos": 0}, "recursos": {},
                "flashcards": {}, "niveis": [], "n_fontes": 0,
                "n_aprofundamentos": 1, "fontes": []}

    def _mapa(n):
        return {"topicos": [{"numero": i, "titulo": f"Tópico {i}",
                             "slug": f"t{i}"} for i in range(1, n + 1)]}

    # 1:1 — 8 tópicos, 8 assuntos, assunto com o MESMO nome do tópico (é o que
    # acontece quando o assunto nasce direto do item do edital): NÃO agrupa
    plano = {"mapa": _mapa(8),
             "assuntos": [_a(f"a{i}", f"t{i}", f"Tópico {i}") for i in range(1, 9)]}
    h = sb.agrupar_por_topico(plano, lambda a: "#")
    assert 'class="grupo-topico corrido"' in h
    assert "Na ordem do edital" in h
    assert h.count('class="grupo-topico"') == 0
    assert h.count("selo-topico") == 8          # o tópico não se perde
    # e não repete o título do card logo acima dele: sobra só o número
    assert ">tópico 1</span>" in h and "tópico 1 ·" not in h

    # quando os títulos diferem, o rótulo do tópico aparece inteiro
    dif = {"mapa": _mapa(8),
           "assuntos": [_a(f"c{i}", f"t{i}", f"Assunto {i}") for i in range(1, 9)]}
    assert "tópico 1 · Tópico 1" in sb.agrupar_por_topico(dif, lambda a: "#")

    # concentrado — 8 tópicos, 12 assuntos em 3 tópicos: AGRUPA
    conc = {"mapa": _mapa(8),
            "assuntos": [_a(f"b{i}", f"t{(i % 3) + 1}") for i in range(12)]}
    h2 = sb.agrupar_por_topico(conc, lambda a: "#")
    assert h2.count('class="grupo-topico"') == 3
    assert "corrido" not in h2
    assert "selo-topico" not in h2               # aqui o cabeçalho já diz o tópico


def test_materia_sem_mapa_nao_oferece_aba_plano():
    """A simétrica de `test_materia_so_com_mapa_nao_e_descartada`, que não tinha
    cobertura: com assuntos e sem plano, a Estudo nasce ativa e o seletor some."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "CARGO-X/03-MAPAS-MATERIAS/01-portugues.md").unlink()
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert 'data-visao-alvo="plano"' not in h
        assert 'class="visao ativo" data-visao="estudo"' in h
        assert "Crase" in h                     # o conteúdo continua lá


def test_mapa_de_outro_escopo_vira_plano_com_a_origem_dita():
    """`mapa_em` era gravado e nunca lido: a matéria do comum ficava sem aba
    Plano mesmo com o plano existindo no cargo — o caso de "Direitos e Violações
    (EDAS)". Agora o mapa é ANEXADO, e a página diz de onde ele veio."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # o aprofundamento de `portugues` está no _COMUM; o mapa, no cargo
        comum = base / "_COMUM" / "03-APROFUNDAMENTO" / "portugues" / "assuntos" / "coesao"
        comum.mkdir(parents=True)
        (comum / "coesao.md").write_text(
            '---\ntitle: "Coesão"\nmateria_id: portugues\nstatus: revisar\n---\nR.\n',
            encoding="utf-8")
        m = sc.coletar_concurso(base)
        escopo_comum = next(e for e in _escopos(m) if e["tipo"] == "comum")
        mat = next(x for x in escopo_comum["materias"] if x["slug"] == "portugues")
        assert mat.get("mapa"), "o mapa do cargo deveria ter sido anexado"
        assert mat["mapa_em"]["escopo_slug"] == "cargo-x"

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "comum" / "materias" / "portugues"
             / "index.html").read_text(encoding="utf-8")
        assert 'data-visao-alvo="plano"' in h
        assert "Plano do edital de" in h        # a origem é dita, não escondida


def test_materia_id_casa_slugs_divergentes():
    """No vault a mesma matéria é `direitos-violacoes` no aprofundamento e
    `direitos-violacoes-vulnerabilidades` no mapa. Casar por nome de pasta
    falhava em 5 das 9 matérias aprofundadas."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # matéria cujo aprofundamento usa slug curto e o mapa, slug longo
        ap = (base / "CARGO-X" / "03-APROFUNDAMENTO" / "direitos-violacoes"
              / "assuntos" / "eca")
        ap.mkdir(parents=True)
        (ap / "eca.md").write_text(
            '---\ntitle: "ECA"\nmateria_id: direitos-violacoes-vulnerabilidades\n'
            'status: revisar\n---\nR.\n', encoding="utf-8")
        (base / "CARGO-X/03-MAPAS-MATERIAS/05-direitos-violacoes-vulnerabilidades.md"
         ).write_text(
            '---\ntipo: mapa-materia\nmateria_id: direitos-violacoes-vulnerabilidades\n'
            'materia: "Direitos e Violações"\n---\n# Mapa\n\n'
            '## 1. Crianças\n\n### Subtópicos derivados\n\n- [ ] ECA\n', encoding="utf-8")
        m = sc.coletar_concurso(base)
        cargo = next(e for e in _escopos(m) if e["tipo"] != "comum")
        mats = [x for x in cargo["materias"] if "direitos" in x["slug"]]
        assert len(mats) == 1, [x["slug"] for x in mats]   # uma matéria, não duas
        assert mats[0]["mapa"] and mats[0]["n_assuntos"] == 1


def test_mapa_de_materia_vira_aba_plano():
    """Item 4 do pedido. Uma matéria, duas visões: Plano (o mapa do edital) e Estudo
    (os assuntos aprofundados)."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        assert 'data-visao-alvo="plano"' in h and 'data-visao-alvo="estudo"' in h
        assert 'data-visao="plano"' in h and 'data-visao="estudo"' in h
        # os dois tópicos do mapa do fixture, com seus subtópicos
        assert h.count('class="topico"') == 2
        assert "Emprego do acento indicativo de crase" in h
        assert "Regra geral" in h and "Casos proibidos" in h
        # rótulos com variante (⚠️ Pegadinhas, Subtópicos derivados — TEORIA) foram lidos
        assert "Narração" in h
        # emoji de prioridade sai do título e vira selo
        assert "🔴" not in h
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas


def test_plano_publica_todas_as_subsecoes_do_topico():
    """O pedido: cada subseção do tópico chega à web.

    Um `assert` por subseção, de propósito — assim "sumiu o Material recomendado"
    falha nomeando o Material, e não numa asserção genérica de página.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        assert "Crase." in h, "literal do edital"
        assert "Regra geral" in h and "Artigo 4º" in h, "subtópicos derivados"
        assert "Pestana" in h, "material recomendado"
        assert "Antes de verbo." in h, "pegadinhas"
        assert "30 questões resolvidas" in h, "meta"
        assert "Acordo Ortográfico" in h, "H3 fora do template"
        # cada uma sob a sua seção, para o CSS poder dar voz própria a cada voz
        for chave in ("material", "pegadinhas", "meta", "extra"):
            assert f'data-secao="{chave}"' in h, chave
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados


def test_plano_rotulo_da_secao_preserva_o_literal_do_vault():
    """"Pegadinhas da Quadrix neste tópico" nomeia a banca — trocar por um rótulo
    canônico apagaria informação que o autor do mapa escolheu escrever."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "Pegadinhas da Quadrix neste tópico" in h
        assert "Leis-chave" in h


def test_plano_tabela_do_mnemonico_vira_tabela():
    """O bloco 🧠 traz tabela markdown; passar pelo `md2html` é o que a faz tabela
    em vez de linha de pipes."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "<table>" in h and "<th>Tipo</th>" in h


def test_plano_wikilink_e_url_do_material_viram_link():
    """Reproduz dois esquecimentos plausíveis: não passar o `wikilink_resolver` (o
    link da lei morreria) e não autolinkar a URL nua (a linha `Questões: https://…`
    chegaria como texto morto, na seção cuja razão de existir é levar ao material).
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert 'href="https://qconcursos.com/crase"' in h
        assert "lei-1234-1990.pdf" in h
        assert 'wikilink-morto" title="não publicado">lei-1234-1990' not in h


def test_plano_subtopico_mostra_estado_e_grupo():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert 'class="tarefa feito"' in h and 'class="tarefa aberto"' in h
        assert 'class="grupo-sub"' in h
        assert "LEI 8.662/1993" in h
        # o H4 que subdivide o bloco (no vault: `#### Proteção Social Básica (PSB)`)
        # não pode sumir: ele diz a que parte da matéria aqueles itens pertencem
        assert "Detalhe do bloco" in h
        assert "Antes de masculino" in h


def test_plano_bolha_so_no_que_e_marcavel():
    """A bolha do cartão-resposta significa "marcável". Dá-la a um bullet simples
    fazia a lista mostrar mais itens do que o rodapé conta — a mesma contradição
    que denunciou o bug dos subtópicos sobrescritos, só que ao contrário.

    Pego contra o vault real, não pelo fixture: 2 tópicos (`Estrutura de Dados e
    Algoritmos` do BB e `fundamentos-assistencia-social` do SEDES) misturam bullet
    e checkbox no mesmo bloco de subtópicos.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert '<li class="livre"><span>Observação sem checkbox</span></li>' in h

        # invariante: bolha por item marcável == denominador do rodapé, em TODO tópico
        for t in h.split('<li class="topico">')[1:]:
            m = re.search(r'>(\d+)/(\d+) itens do plano<', t)
            if not m:
                continue
            corpo = t[:m.start()]          # o rodapé fecha o tópico
            bolhas = len(re.findall(r'<li class="tarefa (?:feito|aberto)"', corpo))
            assert bolhas == int(m.group(2)), (bolhas, m.group(2))


def test_plano_nao_publica_o_separador_de_topico():
    """Os mapas fecham cada tópico com `---`. Como o separador vem depois do último
    H3, era absorvido por aquele bloco (a `Meta`) e virava um `<hr>` solto dentro da
    seção, com um vão embaixo. É pontuação do documento, não conteúdo."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        blocos = _materias(sc.coletar_concurso(base))[0]["mapa"]["topicos"][0]["blocos"]
        meta = [b for b in blocos if b["chave"] == "meta"][0]
        assert not meta["markdown"].rstrip().endswith("---"), meta["markdown"]
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "<hr>" not in h.split('class="lista-topicos"')[1].split("</ol>")[0]


def test_plano_dobra_anuncia_o_conteudo_fechado():
    """Uma dobra muda obrigaria a abrir 24 tópicos para achar o que interessa."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert '<details class="mais-topico"' in h
        assert "2 pegadinhas" in h and "3 materiais" in h


def test_plano_recolhe_o_topico_so_em_materia_grande():
    """Matéria pequena cabe aberta (SEDES tem 5 a 7 tópicos); as do BB têm 14, 17 e
    24, e aí cinco seções por tópico viram paredão."""
    assert sb.TOPICOS_PARA_RECOLHER == 8
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        # 2 tópicos: nasce aberto e sem botão de expandir
        assert '<details class="mais-topico" open>' in h
        assert "data-expandir" not in h

        grande = "".join(
            f'\n## {i}. Tópico {i}\n\n### Material recomendado\n\n- Livro: X.\n'
            for i in range(1, 10))
        (base / "CARGO-X/03-MAPAS-MATERIAS/01-portugues.md").write_text(
            '---\ntipo: mapa-materia\nmateria: "Português"\n---\n'
            '# Mapa de Estudo — Português\n' + grande, encoding="utf-8")
        out2 = Path(d) / "site2"
        _construir(base, out2)
        h2 = (_dir_materia(out2, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert '<details class="mais-topico">' in h2
        assert '<details class="mais-topico" open>' not in h2
        assert "data-expandir" in h2


def test_plano_ancoras_das_secoes_nao_colidem():
    """O mesmo `#### Fontes` existe nos dois tópicos do fixture. Sem prefixo por
    tópico, os dois sairiam com `id="fontes"`: HTML inválido e âncora que salta
    para o tópico errado."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        ids = re.findall(r'\sid="([^"]+)"', h)
        repetidos = {i for i in ids if ids.count(i) > 1}
        assert not repetidos, repetidos
        assert 'id="t1"' in h and 'id="t1-material"' in h
        assert 'id="t1-fontes"' in h and 'id="t2-fontes"' in h


def test_selo_de_prioridade_do_topico_tem_estilo_proprio():
    """`selo-aprof nivel-alta` nunca teve regra no CSS — o selo saía sem estilo — e
    ainda emprestava a semântica de "profundidade do aprofundamento" para
    "prioridade do tópico", que é outra coisa."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert 'class="selo-prio prio-alta"' in h
        assert "selo-aprof nivel-alta" not in h
        css = (out / "assets" / "site.css").read_text(encoding="utf-8")
        assert ".selo-prio.prio-alta" in css


def test_exemplo_do_modelo_constroi_de_verdade():
    """`examples/site-model-exemplo.json` é o contrato entre coletor e builder — e
    até agora nada o exercitava, então podia divergir do código em silêncio (o
    mesmo defeito de fixture que já deixou dois bugs verdes por anos). Aqui ele
    passa a ser construído: se o formato mudar e o exemplo não, isto quebra."""
    exemplo = ROOT.parent / "examples" / "site-model-exemplo.json"
    modelo = json.loads(exemplo.read_text(encoding="utf-8"))
    materia = _materias(modelo)[0]
    assert materia["mapa"], "o exemplo precisa representar o mapa, não `null`"
    # o exemplo já esteve defasado em silêncio: faltavam `materia_id`, `cobertura`
    # e `sinais`, que o coletor grava há versões. Estes asserts teriam pego.
    assert materia["materia_id"] and materia["progresso"]
    assert materia["cobertura"]["n_topicos"]
    assert materia["assuntos"][0]["sinais"]
    for e in _escopos(modelo):
        assert e["progresso_tarefas"]["total"] == sum(
            e[k]["total"] for k in
            ("progresso", "progresso_documentos", "progresso_status")), e["nome"]
        assert "n_sem_vinculo" in e["cobertura"], e["nome"]

    # os caminhos do exemplo são `<vault>/…` de propósito (nada de path pessoal em
    # repo público), então o site inteiro não sai daqui — o que se exercita é a aba
    # que consome o mapa, que é justamente a parte do contrato que mudou
    class _RotasFalsas:
        """Dublê do `Rotas`. Precisa espelhar a interface REAL: quando o
        `bloco_plano` passou a calcular a rota de Materiais do escopo, um dublê
        sem `tem_pagina` derrubou o teste — que é o comportamento certo. Dublê
        que não acompanha a interface esconde o que o código passou a exigir."""
        def resolvedor(self, rota):
            return lambda alvo: None

        def tem_pagina(self, rota):
            return False

    # o pacote é a outra metade do contrato, e era onde o exemplo estava velho:
    # trazia `roteiro: []` congelado em mapa mental e report
    import recursos_notebooklm as rnb
    assunto = _materias(modelo)[0]["assuntos"][0]
    ap = assunto["aprofundamentos"][0]
    pack = ap["pack_notebooklm"]
    assert pack["nome_notebook"], "exemplo sem nome do notebook: regere-o"
    assert [q["chave"] for q in pack["prompts"]] == list(rnb.CHAVES), \
        "exemplo sem os seis recursos: regere-o"
    for q in pack["prompts"]:
        assert q["roteiro"], f'exemplo com roteiro vazio em {q["chave"]}'
        assert "arquivo_saida" not in q, "exemplo do tempo da mídia baixada: regere-o"
    # o recurso é link — e o exemplo mostra os dois casos, com e sem
    assert list(ap["recursos"]) == list(rnb.CHAVES) == list(assunto["recursos"])
    assert ap["recursos"]["audio"] == pack["links"]["audio"] == LINK_AUDIO_CRASE
    assert ap["recursos"]["video"] is None
    assert "midias" not in ap and "midias" not in assunto
    assert modelo["avisos"] == []
    assert modelo["midia_local_ignorada"] == {"arquivos": 0, "bytes": 0, "pastas": []}
    assert modelo["backups_no_conteudo"] == {"arquivos": 0, "bytes": 0}
    assert "n_com_recurso" in materia["cobertura"] and "n_com_audio" in materia
    # documento e anexo dizem de que subpasta vieram, com o rótulo do grupo
    for secao in (s for e in modelo["escopos"] for s in e["secoes"]):
        for item in secao["documentos"] + secao["anexos"]:
            assert "subpasta" in item and "grupo" in item, \
                f'exemplo do tempo da lista plana de anexos: regere-o ({item["arquivo"]})'
    grupos = {a["grupo"] for e in modelo["escopos"] for s in e["secoes"] for a in s["anexos"]}
    assert {"Leis baixadas", "Provas anteriores"} <= grupos, grupos

    h = sb.bloco_plano(materia, _RotasFalsas(), "c/e/materias/x/index.html")
    assert "Pegadinhas da Quadrix neste tópico" in h
    assert "Leis-chave" in h                     # H3 fora do template
    assert 'class="livre"' in h                  # bullet sem checkbox
    assert 'href="https://qconcursos.com/crase"' in h     # URL do material vira link
    assert 'class="grupo-sub">TEORIA · Detalhe do bloco<' in h   # grupo · subgrupo
    for t in h.split('<li class="topico">')[1:]:
        m = re.search(r'>(\d+)/(\d+) itens do plano<', t)
        if not m:
            continue
        bolhas = len(re.findall(r'<li class="tarefa (?:feito|aberto)"', t[:m.start()]))
        assert bolhas == int(m.group(2)), (bolhas, m.group(2))


def test_builder_aceita_modelo_da_versao_anterior():
    """`--modelo site-model.json` é contrato público: um arquivo salvo com a 0.7.x
    trazia `secoes` (dict) e `subtopicos` (list[str]) e não pode quebrar o build."""
    antigo = {
        "numero": 1, "titulo": "Crase", "slug": "crase", "prioridade": "alta",
        "subtopicos": ["Regra geral"],
        "secoes": {"pegadinhas": "- Antes de verbo.\n"},
        "progresso": {"total": 1, "feitos": 0},
    }
    assert [s["texto"] for s in sb.subtopicos_de(antigo)] == ["Regra geral"]
    blocos = sb.blocos_de(antigo)
    assert [b["chave"] for b in blocos] == ["pegadinhas"]
    assert sb.lista_subtopicos(antigo).count("<li") == 1
    assert "Antes de verbo." in sb.secoes_do_topico(antigo, blocos, None)


def test_site_js_abre_os_detalhes_para_impressao():
    """`<details>` fechado não imprime, e forçar por CSS não é confiável entre
    navegadores. O botão existe porque o Ctrl+F do Firefox também não expande."""
    js = (ROOT.parent / "assets" / "site.js").read_text(encoding="utf-8")
    assert "beforeprint" in js and "afterprint" in js
    assert "mais-topico" in js and "data-expandir" in js


def test_mapa_soma_todos_os_blocos_de_subtopicos():
    """Regressão: `secoes[chave] = texto` fazia o ÚLTIMO bloco vencer.

    Um tópico com `### Subtópicos derivados — TEORIA` e `— LEI 8.662/1993` perdia o
    primeiro inteiro. No vault real são 5 tópicos e 57 subtópicos, e dava para ver
    na página: o tópico 2 de `servico-social` listava 1 item enquanto o rodapé dizia
    `0/22 itens do plano` — a página se contradizia sozinha.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        t1 = sc.coletar_concurso(base)
        t1 = _materias(t1)[0]["mapa"]["topicos"][0]
        textos = [s["texto"] for s in t1["subtopicos"]]
        # os dois blocos, com o H4 que mora dentro do primeiro
        assert "Regra geral" in textos and "Casos proibidos" in textos
        assert "Antes de masculino" in textos
        assert "Artigo 4º" in textos, "o bloco da lei foi sobrescrito pelo da teoria"
        assert "Observação sem checkbox" in textos      # bullet simples também entra
        assert len(textos) == 5
        # cada item sabe de que bloco veio — inclusive do H4 que subdivide o bloco
        grupos = {s["grupo"] for s in t1["subtopicos"]}
        assert grupos == {"TEORIA", "TEORIA · Detalhe do bloco",
                          "LEI 8.662/1993 (DECORAR ARTIGOS)"}


def test_mapa_lista_de_subtopicos_bate_com_o_progresso_do_topico():
    """A lista e o contador têm de contar a mesma coisa — era essa contradição que
    denunciava o bug em produção."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        for t in _materias(sc.coletar_concurso(base))[0]["mapa"]["topicos"]:
            marcaveis = sum(1 for s in t["subtopicos"] if s["feito"] is not None)
            marcaveis += sum(1 for b in t["blocos"] if b["chave"] != "subtopicos"
                             for i in b["itens"] if i["feito"] is not None)
            assert marcaveis == t["progresso"]["total"], t["titulo"]


def test_mapa_preserva_estado_do_checkbox_do_subtopico():
    """`- [x]` vem do vault; descartá-lo fazia item estudado e item não começado
    ficarem idênticos, enquanto o contador do rodapé dizia o contrário."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        subs = _materias(sc.coletar_concurso(base))[0]["mapa"]["topicos"][0]["subtopicos"]
        por_texto = {s["texto"]: s["feito"] for s in subs}
        assert por_texto["Regra geral"] is True
        assert por_texto["Casos proibidos"] is False


def test_mapa_captura_h3_fora_do_template_em_vez_de_descartar():
    """`Leis-chave`, `Conceitos-chave / fórmulas` e os mnemônicos 🧠 somam 50 blocos
    dentro de tópicos numerados do vault e sumiam em silêncio — justamente o
    conteúdo que dá mais trabalho para escrever."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mapa = _materias(sc.coletar_concurso(base))[0]["mapa"]
        extras = [b for t in mapa["topicos"] for b in t["blocos"]
                  if b["chave"] == sc.CHAVE_EXTRA]
        rotulos = {b["rotulo"] for b in extras}
        assert "Leis-chave" in rotulos
        assert any(r.startswith("🧠") for r in rotulos), rotulos
        # e a geração AVISA que apareceu rótulo fora do template
        assert "Leis-chave" in mapa["rotulos_extras"]


def test_mapa_reconhece_as_tres_variantes_de_pegadinhas():
    """`### Pegadinhas…`, `### ⚠️ Pegadinhas…` e `### Pegadinhas da Quadrix…`
    coexistem no vault. O rótulo exibido é o literal: a banca citada é informação,
    e canonizar seria apagá-la."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mapa = _materias(sc.coletar_concurso(base))[0]["mapa"]
        peg = [b for t in mapa["topicos"] for b in t["blocos"]
               if b["chave"] == "pegadinhas"]
        assert len(peg) == 2, peg
        assert any("Quadrix" in b["rotulo"] for b in peg)
        assert any(b["rotulo"].startswith("⚠️") for b in peg)


def test_mapa_mantem_blocos_na_ordem_do_documento():
    """`Leis-chave` foi autorado ANTES dos subtópicos; a página deve respeitar a
    ordem de quem escreveu, não uma ordem canônica inventada aqui."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        t1 = _materias(sc.coletar_concurso(base))[0]["mapa"]["topicos"][0]
        chaves = [b["chave"] for b in t1["blocos"]]
        assert chaves[:3] == ["topicos_edital", sc.CHAVE_EXTRA, "subtopicos"], chaves


def test_mapa_descarta_meu_resumo_e_conta_progresso_separado():
    """`✍️ Meu resumo` está vazio em 16 dos 24 mapas do vault e nos outros 8 é
    exercício de preenchimento — na web rende cabeçalho seguido de nada.

    E o progresso do mapa é contado à parte: os 24 mapas somam 2.220 checkboxes
    nenhum marcado, e misturá-los com os ~200 do aprofundamento apagaria a única
    barra que hoje significa algo."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "Meu resumo" not in h
        # marcador inequívoco: "Conceitos-chave" era ambíguo, porque é também um H3
        # legítimo de tópico no vault — a asserção passaria a testar outra coisa
        assert "RASCUNHO-NAO-PUBLICAR" not in h
        assert "itens do plano" in h        # progresso do mapa, rotulado como tal

        m = sc.coletar_concurso(base)
        mat = _materias(m)[0]
        # o progresso do assunto (3 itens, 1 feito) não foi contaminado pelo mapa
        assert mat["assuntos"][0]["progresso"] == {"total": 3, "feitos": 1}
        assert mat["mapa"]["progresso"]["total"] >= 3


def test_topico_do_mapa_linka_so_com_casamento_exato():
    """Derivar o link tópico→assunto por slugificação daria link errado na maioria:
    dos 203 tópicos dos 24 mapas do vault, só ~18% casam. E o falso negativo é pior
    que a ausência — tópico sem link lido como "não tem aprofundamento" quando existe
    com outro nome esconde trabalho já feito. Sem casamento, a página não afirma nada.
    """
    materia = {"assuntos": [{"slug": "crase"}, {"slug": "regencia"}],
               "aliases_mapa": {}}
    # casa exato
    assert sb.assuntos_do_topico({"titulo": "Crase", "slug": "crase"}, materia) \
        == ["crase"]
    # não casa: nenhum palpite
    assert sb.assuntos_do_topico(
        {"titulo": "Domínio da estrutura morfossintática", "slug": "dominio-da-estrutura"},
        materia) == []
    # alias opcional resolve o 1:N que o slug não alcança
    materia_alias = dict(materia, aliases_mapa={
        "dominio da estrutura morfossintatica": ["crase", "regencia"]})
    assert sb.assuntos_do_topico(
        {"titulo": "Domínio da estrutura morfossintática", "slug": "x"},
        materia_alias) == ["crase", "regencia"]
    # alias apontando para assunto inexistente não inventa link
    materia_ruim = dict(materia, aliases_mapa={"crase": ["nao-existe"]})
    assert sb.assuntos_do_topico({"titulo": "Crase", "slug": "crase"},
                                 materia_ruim) == []


def test_cobertura_conta_topicos_e_lista_as_lacunas():
    """Cobertura é CONTAGEM de tópicos com `topico_id` gravado — nunca estimativa.
    O invariante: cobertos + lacunas == total de tópicos do mapa."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = sc.coletar_concurso(base)
        cb = _materias(m)[0]["cobertura"]
        # o fixture tem 2 tópicos e só a crase vinculada
        assert cb["n_topicos"] == 2 and cb["n_cobertos"] == 1 and cb["pct"] == 50
        assert len(cb["topicos_sem"]) + cb["n_cobertos"] == cb["n_topicos"]
        assert cb["topicos_sem"][0]["numero"] == 2

        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "Cobertura do edital" in h
        assert "1/2 tópicos (50%)" in h
        assert 'class="barra-cobertura"' in h
        assert "Reconhecimento de tipos textuais" in h      # a lacuna, por nome


def test_cobertura_zero_aparece_em_vez_de_sumir():
    """Matéria só com plano mostra 0% — esconder faria a lacuna desaparecer
    justamente onde ela é maior. No vault real são 10 matérias em 0%."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "CARGO-X/03-MAPAS-MATERIAS/02-matematica.md").write_text(
            '---\ntipo: mapa-materia\nmateria: "Matemática"\n---\n# Mapa\n\n'
            '## 1. Porcentagens\n\n### Subtópicos derivados\n\n- [ ] Regra de três\n',
            encoding="utf-8")
        m = sc.coletar_concurso(base)
        mat = next(x for x in _materias(m) if x["slug"] == "matematica")
        assert mat["cobertura"]["pct"] == 0 and mat["cobertura"]["n_cobertos"] == 0
        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "materias" / "matematica"
             / "index.html").read_text(encoding="utf-8")
        assert "0/1 tópicos (0%)" in h


def test_sinais_do_assunto_dizem_o_que_existe():
    """Sem nota sintética: contagem de cards e ausência de âncoras, que são os
    sinais que de fato variam no vault (33 dos 92 assuntos não têm âncoras)."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = sc.coletar_concurso(base)
        crase = next(a for a in _materias(m)[0]["assuntos"] if a["slug"] == "crase")
        assert crase["sinais"]["n_cards"] == 2
        assert crase["sinais"]["tem_ancoras"] is False
        assert crase["sinais"]["palavras"] > 0
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "2 cards" in h and "sem trechos-âncora" in h


def test_pagina_sem_topico_nao_afirma_falta_de_aprofundamento():
    """A regra continua: **não afirmar ausência que não se pode conhecer**.

    O que mudou é o que se pode conhecer. Até a 0.9.0 o link tópico→assunto era
    inferido por slug e casava em ~18%, então dizer "sem aprofundamento" era
    chute. Agora o `topico_id` é GRAVADO na Etapa 2, e a contagem é dado.

    O caso perigoso passou a ser outro, e é o que este teste trava: matéria com
    assuntos e NENHUM vínculo gravado. Aí a cobertura é desconhecida, não zero —
    dizer 0% afirmaria que nada foi aprofundado sobre uma matéria inteiramente
    aprofundada.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # tira o vínculo dos assuntos, preservando o resto do frontmatter
        for md in (base / "CARGO-X" / "03-APROFUNDAMENTO").rglob("*.md"):
            txt = md.read_text(encoding="utf-8")
            if "topico_id:" in txt:
                md.write_text("\n".join(l for l in txt.split("\n")
                                        if not l.startswith("topico_id:")),
                              encoding="utf-8")
        m = sc.coletar_concurso(base)
        mat = _materias(m)[0]
        assert mat["assuntos"], "o fixture precisa ter assuntos"
        assert mat["cobertura"].get("vinculo_ausente"), mat["cobertura"]
        assert "pct" not in mat["cobertura"]

        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        for frase in ("sem aprofundamento", "não aprofundado", "nao aprofundado"):
            assert frase not in h.lower(), frase


# --------------------------------------------------------------------------- #
# as duas barras: tarefas de estudo e cobertura do edital
# --------------------------------------------------------------------------- #
def _cargo(m: dict, nome: str = "CARGO-X") -> dict:
    return next(e for e in _escopos(m) if e["nome"] == nome)


def test_tarefas_do_escopo_somam_as_tres_partes():
    """A barra de tarefas conta TUDO o que há para marcar no escopo.

    Contando só os assuntos, cargo cujo trabalho está nos documentos de seção e
    no `99-Status` aparecia sem barra nenhuma — é o caso real dos três cargos do
    SEDES (21, 17 e 8 tarefas em documentos, zero assunto). `progresso_documentos`
    e `progresso_status` eram coletados e jogados fora.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        e = _cargo(sc.coletar_concurso(base))
        # 3 do assunto + 10 do mapa da matéria = 13 na parcela dos assuntos
        assert e["progresso"] == {"total": 13, "feitos": 2}
        assert e["progresso_documentos"] == {"total": 2, "feitos": 0}
        assert e["progresso_status"] == {"total": 2, "feitos": 1}
        assert e["progresso_tarefas"] == {"total": 17, "feitos": 3}
        # o invariante: o composto é exatamente a soma declarada das partes
        assert e["progresso_tarefas"]["total"] == sum(
            e[k]["total"] for k in
            ("progresso", "progresso_documentos", "progresso_status"))

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "index.html").read_text(encoding="utf-8")
        assert "Tarefas de estudo" in h and "3/17" in h


def test_tarefas_incluem_os_itens_do_plano():
    """Os checkboxes do mapa do edital SÃO tarefa de estudo.

    Até a 0.17.0 ficavam de fora, com o argumento de que 1.998 itens nunca
    marcados afogariam as ~200 do aprofundamento. O uso desmentiu: **12 das 22
    matérias do vault não mostravam barra nenhuma** por causa disso, e "Ler as
    páginas" / "Resolver 30 questões" são a mesma espécie de trabalho que as
    tarefas do aprofundamento — a aba Plano já as exibia como "itens do plano".
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        antes = _cargo(sc.coletar_concurso(base))["progresso_tarefas"]["total"]
        # um segundo mapa, farto de checkboxes, como os do vault real
        (base / "CARGO-X" / "03-MAPAS-MATERIAS" / "02-matematica.md").write_text(
            '---\ntipo: mapa-materia\nmateria: "Matemática"\n---\n# Mapa\n\n'
            '## 1. Porcentagens\n\n### Subtópicos derivados\n\n'
            + "".join(f"- [ ] Item {i}\n" for i in range(50)),
            encoding="utf-8")
        e = _cargo(sc.coletar_concurso(base))
        assert e["progresso_tarefas"]["total"] == antes + 50, "o mapa novo tem de entrar"
        mat = next(mt for mt in e["materias"] if mt["slug"] == "matematica")
        assert mat["progresso"]["total"] == 50, \
            "matéria só com mapa deixa de nascer zerada à mão"

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "index.html").read_text(encoding="utf-8")
        assert "Tarefas de estudo" in h and "0/50" in h


def test_mapa_emprestado_nao_conta_duas_vezes():
    """`cruzar_materias_comuns` ANEXA o mapa do cargo à matéria irmã do comum.

    Somar dos dois lados contaria os mesmos itens em dobro — 237 só no `_COMUM`
    do SEDES. Conta quem guarda o arquivo, a mesma regra já vigente para tarefa.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # aprofundamento migra para o comum; o mapa fica no cargo e é emprestado
        (base / "_COMUM" / "03-APROFUNDAMENTO").parent.mkdir(parents=True, exist_ok=True)
        (base / "CARGO-X" / "03-APROFUNDAMENTO").rename(
            base / "_COMUM" / "03-APROFUNDAMENTO")
        m = sc.coletar_concurso(base)
        comum, cargo = _cargo(m, "_COMUM"), _cargo(m)
        irma = next(mt for mt in comum["materias"] if mt.get("mapa_em"))
        dona = next(mt for mt in cargo["materias"] if mt.get("mapa"))
        assert irma["mapa"] is dona["mapa"], "o fixture precisa do mapa compartilhado"
        itens = dona["mapa"]["progresso"]["total"]
        assert itens > 0
        assert dona["progresso"]["total"] == itens, "quem guarda o arquivo conta"
        assert irma["progresso"]["total"] == 3, "a irmã conta só os próprios assuntos"


def test_secao_herdada_do_comum_nao_infla_as_tarefas_do_cargo():
    """A bibliografia mora no `_COMUM` e o cargo a enxerga por PONTEIRO.

    Se o ponteiro carregasse os documentos, os mesmos checkboxes contariam no
    comum e em cada cargo — quatro vezes no SEDES. A garantia é estrutural
    (`documentos: []` no ponteiro), não de ordem de chamada.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = base / "_COMUM" / "04-MATERIAIS" / "livros-recomendados.md"
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text('---\ntipo: materiais\n---\n# Livros\n\n'
                        '- [ ] Comprar o Pestana\n- [x] Baixar a Lei 8.742\n',
                        encoding="utf-8")
        m = sc.coletar_concurso(base)
        comum = _cargo(m, "_COMUM")
        cargo = _cargo(m)
        assert comum["progresso_documentos"] == {"total": 2, "feitos": 1}
        herdada = next((s for s in cargo["secoes"] if s["slug"] == "materiais"), None)
        assert herdada is not None, "o cargo precisa ENXERGAR a bibliografia"
        assert herdada["documentos"] == [], "herda por ponteiro, nunca por cópia"
        assert cargo["progresso_documentos"] == {"total": 2, "feitos": 0}, \
            "os 2 do comum não podem se somar aos 2 próprios do cargo"


def test_materia_tem_progresso_agregado_dos_assuntos():
    """`coletar_materia()` não tinha campo de progresso nenhum — só os assuntos,
    individualmente —, então o card da matéria não tinha o que mostrar."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _materias(sc.coletar_concurso(base))[0]
        dos_assuntos = sum(a["progresso"]["total"] for a in mat["assuntos"])
        do_plano = mat["mapa"]["progresso"]["total"]
        assert dos_assuntos == 3 and do_plano == 10
        assert mat["progresso"] == {"total": 13, "feitos": 2}


def test_tarefas_da_materia_nao_contam_a_irma_do_comum():
    """Tarefa pertence a quem guarda o arquivo.

    A cobertura empresta os assuntos da matéria irmã (mapa no cargo,
    aprofundamento no `_COMUM`) — e deve. Emprestar TAREFA faria os mesmos
    checkboxes contarem no cargo e no comum, e nenhum total fecharia.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # o aprofundamento migra para o _COMUM; o mapa fica no cargo
        origem = base / "CARGO-X" / "03-APROFUNDAMENTO"
        destino = base / "_COMUM" / "03-APROFUNDAMENTO"
        destino.parent.mkdir(parents=True, exist_ok=True)
        origem.rename(destino)
        m = sc.coletar_concurso(base)
        do_cargo = next(mt for mt in _cargo(m)["materias"] if mt.get("mapa"))
        do_comum = next(mt for mt in _cargo(m, "_COMUM")["materias"]
                        if mt["assuntos"])
        # o cargo conta o SEU mapa, nunca os assuntos que estão no comum
        assert do_cargo["progresso"]["total"] == do_cargo["mapa"]["progresso"]["total"]
        assert do_comum["progresso"] == {"total": 3, "feitos": 1}
        # os 3 checkboxes de assunto aparecem UMA vez na soma de todos os escopos
        assert sum(a["progresso"]["total"]
                   for e in _escopos(m) for mt in e["materias"]
                   for a in mt["assuntos"]) == 3
        # mas a cobertura do cargo continua enxergando o material emprestado
        assert do_cargo["cobertura"]["n_cobertos"] == 1


def test_cobertura_do_escopo_soma_as_materias():
    """A barra do escopo tem de ser a soma exata das barras das matérias — é o
    que a torna comparável entre cargos. Contar "matérias aprofundadas" faria
    matéria com 1 assunto de 60 pesar igual a uma completa."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = sc.coletar_concurso(base)
        cb = _cargo(m)["cobertura"]
        assert (cb["n_topicos"], cb["n_cobertos"], cb["pct"]) == (2, 1, 50)
        assert cb["n_sem_vinculo"] == 0 and cb["n_com_mapa"] == 1
        assert cb["n_topicos"] == sum(
            (mt.get("cobertura") or {}).get("n_topicos", 0)
            for mt in _cargo(m)["materias"])


def test_cobertura_do_escopo_ressalva_materia_sem_vinculo():
    """Matéria com vínculo ausente NUNCA entra no denominador do escopo.

    Somá-la com 0 no numerador é o falso negativo já proibido no link
    tópico→assunto, agora em escala de escopo: uma matéria não vinculada
    arrastaria a barra de um cargo inteiro para baixo. Ela sai da conta e é
    declarada por escrito.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        for md in (base / "CARGO-X" / "03-APROFUNDAMENTO").rglob("*.md"):
            txt = md.read_text(encoding="utf-8")
            if "topico_id:" in txt:
                md.write_text("\n".join(l for l in txt.split("\n")
                                        if not l.startswith("topico_id:")),
                              encoding="utf-8")
        m = sc.coletar_concurso(base)
        cb = _cargo(m)["cobertura"]
        assert cb["n_sem_vinculo"] == 1
        assert cb["n_topicos"] == 0, "a matéria sem vínculo saiu do denominador"
        assert cb["pct"] is None, "sem denominador não se afirma percentual"

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "index.html").read_text(encoding="utf-8")
        assert "1 matéria(s) sem vínculo" in h, "a ressalva tem de estar escrita"
        assert "0%" not in h, "desconhecido nunca vira zero por cento"


def test_card_da_materia_sem_vinculo_diz_desconhecida():
    """No card, cobertura desconhecida sai hachurada e escrita — não como trilho
    vazio, que se lê como zero, e é justamente o zero que não se sabe."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        for md in (base / "CARGO-X" / "03-APROFUNDAMENTO").rglob("*.md"):
            txt = md.read_text(encoding="utf-8")
            if "topico_id:" in txt:
                md.write_text("\n".join(l for l in txt.split("\n")
                                        if not l.startswith("topico_id:")),
                              encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "index.html").read_text(encoding="utf-8")
        assert "indefinida" in h and "cobertura desconhecida" in h
        for frase in ("sem aprofundamento", "não aprofundado", "nao aprofundado"):
            assert frase not in h.lower(), frase


def test_medidor_mostra_o_zero_e_omite_o_ausente():
    """As três coisas são diferentes: barra vazia (existe e está em zero), barra
    ausente (não há o que medir) e barra desconhecida (§ teste acima).

    Esconder o zero faria a lacuna sumir justamente onde ela é maior — é a mesma
    regra de `test_cobertura_zero_aparece_em_vez_de_sumir`, agora no medidor.
    """
    zero = sb.medidor([{"rotulo": "Tarefas de estudo", "classe": "tarefa",
                        "total": 48, "feitos": 0}])
    assert 'width:0%' in zero and "0/48" in zero
    assert 'class="barra-cobertura' in zero, "o trilho aparece mesmo vazio"
    # sem denominador não há o que afirmar: a linha some inteira
    ausente = sb.medidor([{"rotulo": "Tópicos do edital", "total": 0, "feitos": 0}])
    assert ausente == ""
    assert "0/0" not in sb.medidor([
        {"rotulo": "Tarefas de estudo", "classe": "tarefa", "total": 0, "feitos": 0},
        {"rotulo": "Tópicos do edital", "total": 5, "feitos": 2}])


def test_progresso_usa_barra_e_nunca_bolha():
    """Um idioma só para progresso, no site inteiro.

    As bolhas do cartão-resposta mediam progresso em duas telas vizinhas (card e
    página do assunto) enquanto a matéria já usava barra — o mesmo número com
    duas aparências. A bolha continua viva onde diz OUTRA coisa: o selo de nível
    e o marcador das listas de tarefa; migração pela metade é o defeito.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        rotas = ("teste_2026/index.html", "teste_2026/cargo-x/index.html",
                 f'{_dir_materia(out, "teste_2026").relative_to(out)}/index.html',
                 f'{_dir_assunto(out, "teste_2026", "crase").relative_to(out)}/index.html')
        for rota in rotas:
            h = (out / rota).read_text(encoding="utf-8")
            # a CLASSE, não a palavra: "gabarito preliminar" e nomes de provas
            # baixadas aparecem no conteúdo do vault e não são o componente
            assert 'class="gabarito"' not in h, f"bolha medindo progresso em {rota}"
            assert 'class="medidor"' in h, rota
        # o selo de nível segue usando a bolha, que ali não é progresso
        h = (out / rotas[-1]).read_text(encoding="utf-8")
        assert 'class="bolha' in h and "selo-aprof" in h
    css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
    assert ".gabarito" not in css, "CSS órfão do componente removido"


def _mover_aprofundamento_para_o_comum(base: Path) -> None:
    """A forma real de 3 matérias do SEDES: mapa no cargo, material no comum."""
    (base / "_COMUM").mkdir(parents=True, exist_ok=True)
    (base / "CARGO-X" / "03-APROFUNDAMENTO").rename(
        base / "_COMUM" / "03-APROFUNDAMENTO")


def test_materia_aprofundada_no_comum_tem_aba_estudo():
    """Matéria COM aprofundamento não pode ficar só com o Plano.

    `tem_estudo` olhava apenas `materia["assuntos"]`, e a matéria do cargo tem a
    lista vazia porque o material mora no `_COMUM`. Resultado: três matérias do
    SEDES sem a aba Estudo, apesar de a cobertura já afirmar 40%, 60% e 25% de
    aprofundamento — o caminho até o material existia só numa frase solta.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _mover_aprofundamento_para_o_comum(base)
        m = sc.coletar_concurso(base)
        do_cargo = next(mt for mt in _cargo(m)["materias"] if mt.get("mapa"))
        assert do_cargo["assuntos"] == [] and do_cargo["aprofundamento_em"]
        assert do_cargo["assuntos_herdados"], "os assuntos da irmã ficam à parte"

        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "materias" / do_cargo["slug"]
             / "index.html").read_text(encoding="utf-8")
        assert 'data-visao-alvo="plano"' in h and 'data-visao-alvo="estudo"' in h
        assert 'data-visao="estudo"' in h, "o painel, não só o botão"
        assert "Crase" in h, "os assuntos da irmã aparecem como cards"
        assert "0 assuntos aprofundados" not in h, "não afirmar ausência do que existe"
        assert not _auditar_links(out)[0], "os cards apontam para o comum e resolvem"


def test_aba_estudo_herdada_nao_dobra_o_progresso():
    """Os assuntos da irmã são exibidos, nunca somados.

    Copiá-los para `assuntos` faria os mesmos checkboxes contarem no cargo e no
    comum — e o total do escopo deixaria de ser o total de alguma coisa.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _mover_aprofundamento_para_o_comum(base)
        m = sc.coletar_concurso(base)
        assert sum(a["progresso"]["total"] for e in _escopos(m)
                   for mt in e["materias"] for a in mt["assuntos"]) == 3
        do_cargo = next(mt for mt in _cargo(m)["materias"] if mt.get("mapa"))
        # o cargo conta o próprio mapa e nada dos assuntos do comum
        assert do_cargo["progresso"]["total"] == do_cargo["mapa"]["progresso"]["total"]


def test_materia_so_com_mapa_e_sem_irma_segue_sem_estudo():
    """O caso legítimo: 9 matérias do vault têm plano e nenhum aprofundamento.
    Oferecer uma aba Estudo vazia ali seria pior que não oferecer."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "CARGO-X" / "03-MAPAS-MATERIAS" / "02-matematica.md").write_text(
            '---\ntipo: mapa-materia\nmateria: "Matemática"\n---\n# Mapa\n\n'
            '## 1. Porcentagens\n\n### Subtópicos derivados\n\n- [ ] Regra de três\n',
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "cargo-x" / "materias" / "matematica"
             / "index.html").read_text(encoding="utf-8")
        assert 'data-visao-alvo="estudo"' not in h
        # mas o plano dela é tarefa, e o card no hub mostra a barra
        hub = (out / "teste_2026" / "cargo-x" / "index.html").read_text(encoding="utf-8")
        card = hub.split("Matemática")[1]
        assert "Tarefas de estudo" in card and "0/1" in card


def test_asset_leva_versao_do_conteudo():
    """HTML novo com CSS velho é indetectável: a página RENDERIZA, só renderiza
    errado. Aconteceu no ar — o nginx manda `expires 1h` e o telefone
    reaproveitou a folha antiga, então os rótulos das barras saíram no tipo do
    corpo e a barra de cobertura saiu verde, a cor da versão anterior."""
    css = ROOT.parent / "assets" / "site.css"
    original = css.read_text(encoding="utf-8")
    try:
        with tempfile.TemporaryDirectory() as d:
            base = _montar_concurso(Path(d) / "TESTE_2026")
            out = Path(d) / "site"
            _construir(base, out)
            h = (out / "teste_2026" / "index.html").read_text(encoding="utf-8")
            v1 = re.search(r'site\.css\?v=([0-9a-f]{8})', h)
            assert v1, "o link do CSS precisa carregar a versão do conteúdo"
            assert re.search(r'site\.js\?v=[0-9a-f]{8}', h), "o mesmo para o js"
            # toda página do site, não só a capa
            for p in out.rglob("index.html"):
                t = p.read_text(encoding="utf-8")
                assert 'assets/site.css?v=' in t, p

            css.write_text(original + "\n/* muda o conteúdo */\n", encoding="utf-8")
            out2 = Path(d) / "site2"
            _construir(base, out2)
            h2 = (out2 / "teste_2026" / "index.html").read_text(encoding="utf-8")
            v2 = re.search(r'site\.css\?v=([0-9a-f]{8})', h2)
            assert v2.group(1) != v1.group(1), "CSS mudou e a URL não"
    finally:
        css.write_text(original, encoding="utf-8")


def test_ordem_das_barras_e_a_mesma_em_todo_o_site():
    """Pilha cujo significado por linha muda de card para card é ilegível — e a
    incomparabilidade entre caixas foi a queixa que originou a mudança."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        conferidos = 0
        for rota in ("teste_2026/index.html", "teste_2026/cargo-x/index.html"):
            h = (out / rota).read_text(encoding="utf-8")
            # cada pedaço vai de um medidor até o começo do próximo
            for bloco in h.split('<div class="medidor">')[1:]:
                rotulos = re.findall(r'class="medidor-rotulo">(.*?)</span>', bloco)[:2]
                if len(rotulos) == 2:
                    assert rotulos == ["Tarefas de estudo", "Tópicos do edital"], \
                        f"{rota}: {rotulos}"
                    conferidos += 1
        # sem isto o teste passa vazio contra o código antigo, que não tem medidor
        assert conferidos >= 2, f"nada foi conferido ({conferidos} blocos)"


def test_barras_usam_cores_distintas_e_de_tema():
    """Verde `--confere` = o que EU fiz; azul `--tinta` = o material que existe.
    Hex fixo aqui quebraria o tema escuro, e as duas iguais tornariam a pilha
    ilegível."""
    css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
    regras = re.findall(r"\.barra-cobertura[^{]*\{[^}]*\}", css)
    assert regras, "as regras da barra sumiram"
    assert not re.search(r"#[0-9A-Fa-f]{3,8}", "".join(regras)), \
        "cor fixa nas regras da barra quebra o tema escuro"
    assert re.search(r"\.barra-cobertura\s*>\s*span\s*\{[^}]*var\(--tinta\)", css), \
        "o preenchimento padrão (material) é a caneta azul"
    assert re.search(r"\.barra-cobertura\.tarefa\s*>\s*span\s*\{[^}]*var\(--confere\)",
                     css), "tarefa é o visto verde"
    claro = re.search(r":root\s*\{(.*?)\n\}", css, re.DOTALL).group(1)
    escuro = re.search(r':root\[data-tema="escuro"\]\s*\{(.*?)\n\}',
                       css, re.DOTALL).group(1)
    for var in ("--confere", "--tinta", "--pauta"):
        assert var in claro and var in escuro, f"{var} falta em algum tema"


def test_geral_calcula_progresso_em_vez_de_zerar():
    """O escopo sintético do layout achatado zerava os três progressos à mão,
    então concurso com matéria na raiz mostrava barra vazia tendo trabalho real."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "TESTE_2026"
        # layout achatado: a matéria mora na raiz do concurso, sem escopo
        p = base / "portugues" / "assuntos" / "crase" / "padrao--pestana"
        p.mkdir(parents=True)
        (p / "crase--padrao--pestana--TESTE_2026.md").write_text(
            '---\ntitle: "Crase"\naprofundamento: "padrao--pestana"\n'
            'nivel: padrao\nfontes: "Pestana"\nstatus: revisar\n---\n'
            'Resumo.\n- [x] Ler\n- [ ] Revisar\n- [ ] Questões\n', encoding="utf-8")
        m = sc.coletar_concurso(base)
        geral = next(e for e in _escopos(m) if e["nome"] == "_GERAL")
        assert geral["n_assuntos"] > 0, "o fixture precisa ter assunto"
        assert geral["progresso_tarefas"]["total"] > 0, \
            "o _GERAL somava zero tendo matéria real"
        assert geral["progresso_tarefas"] == geral["progresso"]


def test_materia_so_com_mapa_nao_e_descartada():
    """`coletar_materia()` devolvia None sem `assuntos/`, então matéria que só tem
    plano de estudo era descartada em silêncio — sumia o plano inteiro do cargo."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # mapa de matéria sem nenhum aprofundamento correspondente
        (base / "CARGO-X" / "03-MAPAS-MATERIAS" / "02-matematica.md").write_text(
            '---\ntipo: mapa-materia\nmateria: "Matemática"\n---\n'
            '# Mapa — Matemática\n\n## 1. Porcentagens\n\n'
            '### Subtópicos derivados\n\n- [ ] Regra de três\n', encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        assert (_dir_materia(out, "teste_2026", "matematica") / "index.html").exists()
        h = (_dir_materia(out, "teste_2026", "matematica")
             / "index.html").read_text(encoding="utf-8")
        assert "Porcentagens" in h
        # sem aprofundamento, não há por que oferecer a aba
        assert 'data-visao-alvo="estudo"' not in h
        quebrados, orfas = _auditar_links(out)
        assert not quebrados and not orfas


def test_materia_homonima_em_escopos_diferentes_nao_colide():
    """Regressão: a navegação usava o índice de NOMES, que resolve por basename e o
    primeiro registro vence — com `portugues` no cargo e no comum, o hub do cargo
    apontava para a matéria do comum e a própria ficava órfã. Link de navegação é
    sempre explícito; o índice é só para wikilink."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        outra = base / "_COMUM" / "03-APROFUNDAMENTO" / "portugues" / "assuntos" / "crase"
        outra.mkdir(parents=True)
        (outra / "crase.md").write_text('---\ntitle: "Crase (comum)"\n---\nx\n',
                                        encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        assert (_dir_materia(out, "teste_2026", "portugues", "comum")
                / "index.html").exists()
        assert (_dir_materia(out, "teste_2026", "portugues", "cargo-x")
                / "index.html").exists()
        hub = (out / "teste_2026" / "cargo-x" / "index.html").read_text(encoding="utf-8")
        assert 'href="materias/portugues/index.html"' in hub
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas


def test_roteiro_le_instrucao_que_nao_e_bullet():
    """Regressão: `Studio → …`, `Generate → …` e `Salve como …` são PARÁGRAFO no
    template, e a regra antiga só via bullets. Mapa mental e report, cujas
    instruções são todas parágrafo, chegavam ao site com `roteiro: []` — está
    congelado assim no examples/site-model-exemplo.json."""
    bloco = ('Studio → **Audio Overview** → clique em **Customize**.\n'
             '- **Formato:** Deep Dive\n'
             '- **Prompt "no que focar":**\n\n```\nP\n```\n\n'
             'Generate → ⋮ → Download. O NotebookLM gera **`.m4a`**.\n'
             'Salve nesta pasta como **`podcast-crase.m4a`**.\n')
    r = sc._roteiro_do_bloco(bloco)
    assert "Studio → Audio Overview → clique em Customize." in r, "entrada do Estúdio"
    assert "Formato: Deep Dive" in r, "bullet de opção"
    assert any(l.startswith("Generate") for l in r), "gerar e baixar"
    assert any(l.startswith("Salve") for l in r), "onde salvar"
    assert 'Prompt "no que focar":' not in r, "rótulo do fence não é roteiro"
    assert "P" not in r, "conteúdo do prompt não vaza para o roteiro"


def test_todo_recurso_tem_prompt_e_roteiro():
    """Contra a falha silenciosa: roteiro vazio passou por versões porque nada
    afirmava que roteiro vazio é defeito. Vale para os SEIS recursos, na ordem da
    tabela — que é a ordem em que o site os mostra."""
    import recursos_notebooklm as rnb
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        pack = sc.coletar_pack_notebooklm(dir_aprof_crase(base))
        assert pack is not None
        # seis e só seis: a seção "Como registrar um recurso gerado" não tem bloco
        # cercado justamente para não virar um sétimo prompt
        assert [p["chave"] for p in pack["prompts"]] == list(rnb.CHAVES)
        for p, r in zip(pack["prompts"], rnb.RECURSOS):
            assert (p["rotulo"], p["icone"]) == (r.rotulo, r.icone)
            assert p["prompt"].strip(), f'{p["chave"]}: prompt vazio'
            assert p["roteiro"], f'{p["chave"]}: roteiro vazio'
            assert "arquivo_saida" not in p, "não há mais arquivo a salvar"
        assert pack["formato_anterior"] is False


def test_pack_nomeia_o_notebook_e_traz_os_links():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        pack = sc.coletar_pack_notebooklm(dir_aprof_crase(base))
        # o nome é POR APROFUNDAMENTO: dois aprofundamentos do mesmo assunto são
        # dois notebooks, e nome igual seria notebook sobrescrito
        assert pack["nome_notebook"] == f"TESTE_2026 — Crase — {APROF_CRASE}", \
            pack["nome_notebook"]
        assert pack["links"] == {"audio": LINK_AUDIO_CRASE, "video": None,
                                 "mapa_mental": LINK_MAPA_CRASE, "cartoes": None,
                                 "teste": None, "relatorio": None}
        assert pack["status"] == "criado", "registrar o 1º link passa o notebook a `criado`"
        # o checklist saiu do pacote e do modelo: não há o que marcar
        assert "checklist" not in pack and "progresso" not in pack
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "SEM_2026", com_recursos=False)
        pack = sc.coletar_pack_notebooklm(dir_aprof_crase(base))
        assert all(v is None for v in pack["links"].values())
        assert pack["status"] == "nao-criado"


def test_frontmatter_do_pack_vence_a_prosa():
    """As chaves são CONTRATO; a regex de prosa é só o fallback dos packs antigos.
    Extrair identificador de texto corrido foi a causa-raiz do roteiro vazio — e
    vale em dobro para o link: endereço citado no corpo do pacote não é recurso."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False)
        p = dir_aprof_crase(base) / "_fonte-notebooklm.md"
        txt = p.read_text(encoding="utf-8")
        linha = next(l for l in txt.splitlines() if l.startswith("nome_notebook:"))
        txt = txt.replace(linha, 'nome_notebook: "DO FRONTMATTER"')
        txt += ("\n## Anotação minha\n\nO áudio ficou em "
                "https://notebooklm.google.com/notebook/da-prosa — conferir.\n")
        p.write_text(txt, encoding="utf-8")
        pack = sc.coletar_pack_notebooklm(p.parent)
        assert pack["nome_notebook"] == "DO FRONTMATTER"
        assert all(v is None for v in pack["links"].values()), \
            "link de recurso só vem da chave do frontmatter"


def test_pack_antigo_sem_as_chaves_novas_nao_quebra():
    """Os pacotes do vault só ganham as chaves quando forem regerados, e o site lê
    o vault como ele está hoje. Sem a chave não há link; e sem prompt para um
    recurso o site diz que falta — não inventa um, nem aponta para âncora que não
    existe."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # na pasta do APROFUNDAMENTO, que é onde o coletor procura o pacote. Este
        # teste escrevia na pasta do assunto, e a página que ele conferia depois era
        # a do pacote da fixture — o assert final passava sem olhar para o antigo.
        p = dir_aprof_crase(base) / "_fonte-notebooklm.md"
        p.write_text("---\ntipo: fonte-notebooklm\n---\n"
                     "## 2. 🎧 Podcast (Audio Overview)\n\n```\nP\n```\n",
                     encoding="utf-8")
        pack = sc.coletar_pack_notebooklm(p.parent)
        assert pack["nome_notebook"] is None, "sem a chave e sem a prosa, não inventa"
        assert [q["chave"] for q in pack["prompts"]] == ["audio"], \
            "título de ontem, recurso de hoje"
        assert all(v is None for v in pack["links"].values())
        assert pack["status"] == "nao-criado" and pack["formato_anterior"] is True
        out = Path(d) / "site"
        _construir(base, out)
        pasta = _dir_assunto(out, "teste_2026", "crase")
        h = (pasta / "notebooklm" / "index.html").read_text(encoding="utf-8")
        assert "nome-notebook" not in h, "sem dado, sem linha vazia"
        assert ("Este pacote não traz prompt para: Resumo em vídeo, Mapa mental, "
                "Cartões de estudo, Teste, Relatório.") in h
        ha = (pasta / "index.html").read_text(encoding="utf-8")
        assert "ver prompt" in _linhas_do_recurso(ha, "audio")[0]
        for chave in ("video", "mapa_mental", "cartoes", "teste", "relatorio"):
            linha = _linhas_do_recurso(ha, chave)[0]
            assert "sem prompt neste pacote" in linha and "href=" not in linha, linha
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados


def test_pacote_do_formato_anterior_e_lido_sem_quebrar():
    """O vault ainda tem pacotes da 0.18.0: quatro seções de prompt, chaves
    `arquivo_*`, seção "Arquivos gerados" com wikilink para mídia e checklist de
    seis caixas. O arquivo usado aqui é saída REAL daquele gerador, congelada.

    O site publica os quatro prompts que ele tem, diz quais faltam, avisa que o
    roteiro de baixar não vale mais — e não leva para a página nem os wikilinks de
    mídia nem as caixas de marcar."""
    v1 = PACOTE_V1.read_text(encoding="utf-8")
    # o que faz dele o formato anterior — se isto falhar, o arquivo foi trocado
    assert "arquivo_podcast:" in v1 and "Arquivos gerados" in v1 and "- [ ]" in v1
    assert "notebooklm_link_" not in v1
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (dir_aprof_crase(base) / "_fonte-notebooklm.md").write_text(v1, encoding="utf-8")
        pack = sc.coletar_pack_notebooklm(dir_aprof_crase(base))
        assert [q["chave"] for q in pack["prompts"]] == \
            ["audio", "video", "mapa_mental", "relatorio"], "na ordem da tabela de hoje"
        for q in pack["prompts"]:
            assert q["prompt"] and q["roteiro"], q["chave"]
        assert all(v is None for v in pack["links"].values())
        assert pack["nome_notebook"] and pack["formato_anterior"] is True

        out = Path(d) / "site"
        r = _construir(base, out)
        assert r["avisos"] == []
        pasta = _dir_assunto(out, "teste_2026", "crase")
        h = (pasta / "notebooklm" / "index.html").read_text(encoding="utf-8")
        assert h.count('class="cartao prompt"') == 4
        assert "Pacote do formato anterior" in h and "não baixe" in h
        assert "Este pacote não traz prompt para: Cartões de estudo, Teste." in h
        for resto in ("Arquivos gerados", "[[", "Salvar como", 'class="tarefa',
                      "arquivo-saida", 'id="checklist"'):
            assert resto not in h, resto
        ha = (pasta / "index.html").read_text(encoding="utf-8")
        for chave in ("audio", "video", "mapa_mental", "relatorio"):
            assert "ver prompt" in _linhas_do_recurso(ha, chave)[0], chave
        for chave in ("cartoes", "teste"):
            assert "sem prompt neste pacote" in _linhas_do_recurso(ha, chave)[0], chave
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas


def test_estado_antigo_do_notebook_e_tolerado():
    """`notebooklm_status` é gravado hoje como `nao-criado`, `criado`, `gerando` ou
    `conferir`; o vault ainda traz `completo` e `parcial`, com e sem aspas, do
    tempo da mídia baixada. O site mostra o que está gravado — não quebra e não
    traduz um estado antigo num de hoje."""
    casos = (('"completo"', "completo", "completo (estado gravado no modelo anterior"),
             ("parcial", "parcial", "parcial (estado gravado no modelo anterior"),
             ("conferir", "conferir", "a conferir — havia mídia baixada"),
             ("gerando", "gerando", "geração em andamento"),
             ('""', "nao-criado", "notebook ainda não criado"))
    for gravado, lido, na_pagina in casos:
        with tempfile.TemporaryDirectory() as d:
            base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False)
            p = dir_aprof_crase(base) / "_fonte-notebooklm.md"
            txt = p.read_text(encoding="utf-8")
            linha = next(l for l in txt.splitlines() if l.startswith("notebooklm_status:"))
            p.write_text(txt.replace(linha, f"notebooklm_status: {gravado}"),
                         encoding="utf-8")
            assert sc.coletar_pack_notebooklm(p.parent)["status"] == lido, gravado
            out = Path(d) / "site"
            _construir(base, out)
            h = (_dir_assunto(out, "teste_2026", "crase") / "notebooklm"
                 / "index.html").read_text(encoding="utf-8")
            assert f"Estado no vault: {na_pagina}" in h, gravado


def test_pagina_notebooklm_mostra_os_seis_recursos_sem_mandar_baixar():
    """A página do pacote: os seis prompts, um botão de copiar em cada, o link do
    que já foi gerado — e nenhuma instrução de salvar arquivo nem caixa de marcar."""
    import recursos_notebooklm as rnb
    if _template_pack() is None:
        return                      # o roteiro conferido aqui é o do template real
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "notebooklm"
             / "index.html").read_text(encoding="utf-8")
        assert f"TESTE_2026 — Crase — {APROF_CRASE}" in h, "nome do notebook na página"
        assert h.count('class="cartao prompt"') == 6
        assert h.count('class="baixar copiar"') == 6, "um botão de copiar por prompt"
        for r in rnb.RECURSOS:
            assert f'id="prompt-{r.chave}--{APROF_CRASE}"' in h, r.chave
            assert f"<h3>{r.icone} {r.rotulo}</h3>" in h, r.rotulo
        # o que já tem link aparece com o link; o resto, não
        assert "Com link registrado: Resumo em áudio, Mapa mental." in h
        assert h.count('class="recurso-gerado"') == 2
        assert f'href="{_escapar_html(LINK_AUDIO_CRASE)}"' in h
        assert "Estado no vault: notebook criado." in h
        # nada manda salvar arquivo, e não há o que marcar
        for resto in ("Salvar como", "arquivo-saida", "Salve nesta pasta", "→ Download",
                      'id="checklist"', 'class="tarefa', "formato anterior",
                      "não traz prompt"):
            assert resto not in h, resto
        assert "Aqui nada se marca" in h
    # sem link nenhum, a página não afirma que nada foi gerado: diz o que sabe
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "SEM_2026", com_recursos=False)
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "sem_2026", "crase") / "notebooklm"
             / "index.html").read_text(encoding="utf-8")
        assert "Nenhum link de recurso registrado ainda" in h
        assert "recurso-gerado" not in h and "Nada gerado" not in h


def test_botao_de_copiar_alcanca_o_nome_do_notebook():
    """`iniciarCopiar` fazia `closest('.prompt')`; um botão fora de um cartão de
    prompt ficaria mudo — e nenhum assert de HTML perceberia, porque o botão
    existe, só não faz nada."""
    js = (ROOT.parent / "assets" / "site.js").read_text(encoding="utf-8")
    assert ".copiavel" in js, "seletor do container copiável"
    assert ".texto-copiavel" in js, "seletor do texto copiável"


def test_o_que_o_coletor_espera_do_pack_existe_no_template_real():
    """Fixture divergente é teste que se autoconfirma. As âncoras que o coletor usa
    vivem em OUTRA skill; se o template mudar de forma, quebra aqui em vez de
    esvaziar a página em silêncio."""
    import recursos_notebooklm as rnb
    tpl = _template_pack()
    if tpl is None:
        return
    for ancora in ('chamado **"{CONCURSO} — {ASSUNTO}"**',
                   "## 1. Fontes para subir no notebook",
                   "nome_notebook:", "notebooklm_status:", "notebooklm_url:",
                   "{NOTEBOOKLM_LINKS}"):
        assert ancora in tpl, ancora
    for r in rnb.RECURSOS:
        assert "{TITULO_%s}" % r.chave.upper() in tpl, r.chave
        assert "{PROMPT_%s}" % r.chave.upper() in tpl, r.chave
    # e no pacote GERADO: as seis chaves de link no frontmatter, e cada título de
    # seção reconhecido como o SEU recurso — nem a mais, nem trocado
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False)
        txt = (dir_aprof_crase(base) / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        fm = txt.split("---\n")[1]
        for r in rnb.RECURSOS:
            assert f'{rnb.chave_link(r.chave)}: ""' in fm, r.chave
        achados = [rnb.recurso_da_secao(tit) for tit in re.findall(r"^## \d+\. (.+)$", txt, re.M)]
        assert sorted(a.chave for a in achados if a) == sorted(rnb.CHAVES), achados


def test_pacote_notebooklm_vira_pagina_com_prompts():
    """Item 3 do pedido. O vault tem 92 pacotes prontos e um único assunto com mídia
    de verdade: o gargalo não é ter o roteiro, é executá-lo — daí a página existir
    para dar o prompt a um toque."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        pack = dir_aprof_crase(base) / "_fonte-notebooklm.md"
        pack.write_text(
            "---\ntipo: fonte-notebooklm\nnotebooklm_status: nao-criado\n---\n"
            "# Pacote\n\n## 1. Fontes para subir no notebook\n\n"
            f"1. **`{NOME_BASE_CRASE}.md`** — o resumo curado.\n\n"
            "## 2. 🎧 Podcast (Audio Overview)\n\n"
            # NÃO é bullet no template real — era essa a ficção do fixture
            "Studio → **Audio Overview** → **Customize**.\n"
            "- Formato: Deep Dive\n\n```\nFoque em Crase para concurso.\n```\n\n"
            "## 3. 🧠 Mapa Mental (Mind Map)\n\n```\nConstrua o mapa mental.\n```\n\n"
            "## 7. 💬 Perguntas úteis no chat\n\n- O que mais cai?\n\n"
            "## ✅ Checklist\n\n- [ ] Criar o caderno\n- [x] Subir fontes\n",
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)

        p = _dir_assunto(out, "teste_2026", "crase") / "notebooklm" / "index.html"
        assert p.exists()
        h = p.read_text(encoding="utf-8")
        assert h.count('class="cartao prompt"') == 2      # áudio e mapa mental
        assert h.count("data-copiar") == 2
        assert "Foque em Crase para concurso." in h
        assert "Studio → Audio Overview → Customize." in h   # roteiro de cliques
        assert "O que mais cai?" in h
        # o checklist do pacote antigo não vai para a página: o site não tem o que
        # marcar, e "gerado e salvo" deixou de ser o que diz que um recurso existe
        assert "Criar o caderno" not in h and "Subir fontes" not in h
        assert 'class="tarefa' not in h
        # sem URL salva, orienta em vez de oferecer botão morto
        assert "Abrir no NotebookLM" not in h
        assert "notebooklm_url" in h
        # a página do assunto oferece o caminho para cá
        ha = (_dir_assunto(out, "teste_2026", "crase")
              / "index.html").read_text(encoding="utf-8")
        assert "Pacote NotebookLM" in ha

        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados
        assert not orfas, orfas


def test_pacote_notebooklm_e_por_assunto_com_abas():
    """Uma página por ASSUNTO, não por pacote, com uma aba por aprofundamento. Os
    prompts diferem entre os níveis, então cada aba tem os seus — e a âncora de cada
    prompt leva o aprofundamento, ou haveria dois `prompt-audio` na mesma página."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = _mat_vault(base) / "assuntos" / "crase"
        # a fixture já traz `padrao--pestana` com pacote; aqui entra o segundo
        p = alvo / "detalhado--pestana"
        p.mkdir(parents=True)
        (p / "crase--detalhado--pestana.md").write_text(
            '---\ntitle: "Crase"\nfontes: "Pestana"\n---\nx\n', encoding="utf-8")
        (p / "_fonte-notebooklm.md").write_text(
            "---\ntipo: fonte-notebooklm\n---\n# P\n\n"
            "## 2. 🎧 Podcast\n\n```\nprompt detalhado--pestana\n```\n",
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "notebooklm"
             / "index.html").read_text(encoding="utf-8")
        # duas abas, uma por aprofundamento: o da fixture e o criado aqui
        assert h.count('data-alvo="') == 2, h.count('data-alvo="')
        assert f'data-alvo="{APROF_CRASE}"' in h
        assert 'data-alvo="detalhado--pestana"' in h
        assert "prompt detalhado--pestana" in h
        # cada aba com a sua âncora, e o "ver prompt" de cada aprofundamento na
        # página do assunto cai no cartão DELE
        assert f'id="prompt-audio--{APROF_CRASE}"' in h
        assert 'id="prompt-audio--detalhado--pestana"' in h
        ids = re.findall(r'id="(prompt-[^"]+)"', h)
        assert len(ids) == len(set(ids)), "âncora de prompt repetida na página"
        ha = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(
            encoding="utf-8")
        linhas = _linhas_do_recurso(ha, "video") + _linhas_do_recurso(ha, "audio")
        alvos = re.findall(r'href="notebooklm/index\.html#(prompt-[^"]+)"', "".join(linhas))
        assert "prompt-audio--detalhado--pestana" in alvos, alvos
        assert set(alvos) <= set(ids), "ver prompt apontando para âncora que não existe"
        # uma página só para o assunto, não uma por pacote
        assert len(list((_dir_assunto(out, "teste_2026", "crase")
                         / "notebooklm").glob("**/index.html"))) == 1


def test_card_mostra_so_recurso_com_link_e_pagina_mostra_todos():
    """Numa matéria de 11 assuntos, seis recursos com os ausentes em cinza são 66
    ícones que afogam o título. No card só entra o que existe — isto é, o que tem
    LINK; a grade completa fica na página do assunto, onde "falta gerar" é
    acionável: é de lá que se chega ao prompt."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        materia = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assunto = (_dir_assunto(out, "teste_2026", "crase")
                   / "index.html").read_text(encoding="utf-8")
        assert "selo ausente" not in materia
        # o que existe continua sinalizado, e só isso
        assert '<span class="selo" title="Resumo em áudio">' in materia
        assert '<span class="selo" title="Mapa mental">' in materia
        assert "Resumo em vídeo" not in materia and "Relatório" not in materia
        assert "selo ausente" in assunto            # na página, o que falta é visível
        assert 'title="Resumo em vídeo — sem link"' in assunto
        assert "1 com áudio" in materia
    # arquivo de mídia na pasta não acende selo: selo é para o que tem link
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False,
                                com_midia_local=True)
        out = Path(d) / "site"
        _construir(base, out)
        materia = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert 'title="Resumo em áudio"' not in materia and "com áudio" not in materia


def test_card_nao_repete_a_mesma_informacao_em_tres_selos():
    """Com uma única fonte, "2 versões" é exatamente "Padrão + Detalhado" dito de
    novo — essa redundância continua barrada.

    O que mudou: a **contagem** de fontes voltou a sair sempre, inclusive no
    singular. O corte em `> 1` deixava 101 dos 148 assuntos aprofundados do vault
    sem dizer quantas fontes têm, e mais 6 sem dizer nada; número comparável
    entre cards vale mais que a economia de um selo. O nome segue na linha de
    contexto, ao lado das páginas — os dois convivem.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = _mat_vault(base) / "assuntos" / "regencia-verbal-e-nominal"
        for nome in ("padrao--pestana", "detalhado--pestana"):
            p = alvo / nome
            p.mkdir(parents=True)
            (p / f"regencia--{nome}.md").write_text(
                '---\ntitle: "Regência"\nfontes: "Pestana"\n'
                'localizacao_livro: "Pestana.pdf — págs. 978–1017"\n---\nx\n',
                encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        assert "Padrão + Detalhado" in h            # o nível continua sinalizado
        assert "📚 1 fonte" in h                     # a contagem sai sempre
        assert "1 fontes" not in h                  # …e concorda em número
        assert "versões" not in h                   # com 1 fonte, repetiria o nível
        assert "págs. 978–1017 · Pestana" in h      # o nome segue no contexto

        # com DUAS fontes, os selos voltam: aí a contagem informa algo novo
        outro = alvo / "padrao--abreu"
        outro.mkdir(parents=True)
        (outro / "regencia--padrao--abreu.md").write_text(
            '---\ntitle: "Regência"\nfontes: "Abreu"\n---\nx\n', encoding="utf-8")
        _construir(base, out)
        h2 = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        assert "2 fontes" in h2 and "versões" in h2


def test_anexo_e_copiado_uma_vez_por_secao_nao_por_documento():
    """Regressão: `copiar_anexos` rodava também na página de cada documento, e como a
    rota do documento é um nível mais fundo, cada documento recebia uma cópia inteira
    dos anexos da seção. No vault real dava 685 PDFs em vez de 78, e o site pulava de
    260 MB para 534."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        copias = list(out.rglob("lei-1234-1990.pdf"))
        assert len(copias) == 1, [str(p.relative_to(out)) for p in copias]
        assert copias[0].parent.name == "leis-baixadas"      # subpasta preservada
        # e o PDF do edital, cuja seção tem 2 documentos, também só uma vez
        assert len(list(out.rglob("edital-original.pdf"))) == 1
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados


def test_00_indice_nao_sequestra_wikilink_para_a_capa():
    """Regressão: registrar o nome genérico `00-INDICE` para a capa fazia TODO
    `[[00-INDICE]]` do vault cair no concurso — e o vault tem esse nome em meia dúzia
    de lugares. Wikilink resolvido para o lugar errado é pior que morto: o morto
    avisa, o errado não."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        doc = base / "_COMUM" / "01-EDITAL" / "edital-resumo.md"
        doc.write_text(doc.read_text(encoding="utf-8")
                       + "\nVer o [[00-INDICE]] das leis.\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "comum" / "edital" / "edital-resumo"
             / "index.html").read_text(encoding="utf-8")
        assert "wikilink-morto" in h, "alvo ambíguo deve ficar morto, não ser adivinhado"
        assert '<a href="../../../index.html">00-INDICE</a>' not in h


def test_documento_longo_ganha_sumario_lateral():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        longo = base / "_COMUM" / "01-EDITAL" / "cronograma-oficial.md"
        longo.write_text("---\ntipo: documentacao\n---\n# Cronograma oficial\n\n"
                         + "".join(f"## Etapa {i}\n\ntexto\n\n" for i in range(1, 6)),
                         encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (out / "teste_2026" / "comum" / "edital" / "cronograma-oficial"
             / "index.html").read_text(encoding="utf-8")
        assert 'class="cartao sumario"' in h
        assert 'href="#etapa-1"' in h and 'id="etapa-1"' in h
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados

        # documento curto não ganha sumário — 2 seções não justificam índice
        h2 = (out / "teste_2026" / "comum" / "edital" / "analise-banca"
              / "index.html").read_text(encoding="utf-8")
        assert 'class="cartao sumario"' not in h2


def test_css_estiliza_wikilink_morto():
    """O md2html emite `.wikilink-morto` desde a primeira versão; sem regra no CSS
    o alvo não publicado ficava indistinguível de texto comum."""
    css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
    assert ".wikilink-morto" in css
    bloco = css[css.index(".wikilink-morto"):]
    bloco = bloco[:bloco.index("}")]
    assert "var(--" in bloco and not re.search(r":\s*#[0-9a-fA-F]{3,6}", bloco)


def test_normalizar_prioridade_aceita_prefixo():
    assert sc.normalizar_prioridade("Prioridade alta") == "alta"
    assert sc.normalizar_prioridade("Média") == "media"
    assert sc.normalizar_prioridade("Base/leitura") == "base"
    assert sc.normalizar_prioridade("qualquer") is None


def test_prioridade_derivada_do_guia():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _mat_vault(base)
        (mat / "00-GUIA-NOTEBOOKLM.md").write_text(
            "## Ordem sugerida\n\nPrioridade alta (os que derrubam): Crase.\n"
            "Média: Regência.\n", encoding="utf-8")
        m = _rodar(base)
        assuntos = {a["slug"]: a for a in _materias(m)[0]["assuntos"]}
        assert assuntos["crase"]["prioridade"] == "alta"
        assert assuntos["regencia-verbal-e-nominal"]["prioridade"] == "media"


def test_prioridade_do_frontmatter_tem_precedencia():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (dir_aprof_crase(base) / f"{NOME_BASE_CRASE}.md").write_text(
            '---\ntitle: "Crase"\nprioridade: base\nstatus: concluido\n---\ntexto\n',
            encoding="utf-8")
        m = _rodar(base)
        a = next(x for x in _materias(m)[0]["assuntos"] if x["slug"] == "crase")
        assert a["prioridade"] == "base"


def test_midia_baixada_e_ignorada_e_contada():
    """Nenhuma mídia vai para o build. O que ainda estiver na pasta do
    aprofundamento — qualquer tipo que o site antes embutia, inclusive o
    `report-*.md` — é ignorado e CONTADO no resultado do build, em arquivos e em
    bytes, para se saber que há o que migrar para link."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_midia_local=True)
        crase = dir_aprof_crase(base)
        # a fixture já deixou podcast (.m4a, 3 bytes) e mapa mental (.png, 3 bytes)
        extras = (("video", "mp4", b"VVVVV"), ("slides", "pdf", b"SS"),
                  ("infografico", "png", b"I"), ("report", "md", b"CONTEUDO-DO-REPORT"),
                  ("teste", "md", b"TTTT"), ("tabela", "csv", b"a;b"))
        for prefixo, ext, conteudo in extras:
            (crase / f"{prefixo}-{NOME_BASE_CRASE}.{ext}").write_bytes(conteudo)
        total = 6 + sum(len(c) for _p, _e, c in extras)

        out = Path(d) / "site"
        r = subprocess.run(
            [sys.executable, str(ROOT / "site_builder.py"),
             "--concurso-dir", str(base), "--out", str(out)],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        ignorada = json.loads(r.stdout)["midia_local_ignorada"]
        assert ignorada == {
            "arquivos": 8, "bytes": total,
            "pastas": [f"CARGO-X/03-APROFUNDAMENTO/portugues/assuntos/crase/{APROF_CRASE}"]}
        assert "AVISO" in r.stderr and "mídia baixada" in r.stderr, "e também no stderr"

        # nada dela no site: nem arquivo, nem pasta, nem o texto do relatório
        publicados = [p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()]
        for p in publicados:
            assert "/media/" not in p, p
            assert not p.endswith((".m4a", ".mp4", ".png", ".csv", ".mp3", ".webm")), p
            assert NOME_BASE_CRASE not in p, p
        for pagina in out.rglob("*.html"):
            h = pagina.read_text(encoding="utf-8")
            assert "CONTEUDO-DO-REPORT" not in h, pagina
            assert f"podcast-{NOME_BASE_CRASE}" not in h, pagina

        # flashcards e a nota do assunto não são mídia, e o link registrado é o que vale
        m = sc.coletar_concurso(base)
        ap = next(a for a in _materias(m)[0]["assuntos"]
                  if a["slug"] == "crase")["aprofundamentos"][0]
        nomes = [x["arquivo"] for x in ap["midia_local"]]
        assert len(nomes) == 8 and not [n for n in nomes if n.startswith("flashcards-")]
        assert f"{NOME_BASE_CRASE}.md" not in nomes
        assert ap["recursos"]["audio"] == LINK_AUDIO_CRASE
        assert ap["recursos"]["video"] is None, "vídeo baixado não é vídeo com link"
    # sem mídia na pasta, o resultado diz zero — a chave não some
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "LIMPO_2026")
        r = _construir(base, Path(d) / "site")
        assert r["midia_local_ignorada"] == {"arquivos": 0, "bytes": 0, "pastas": []}
        assert r["avisos"] == []


def test_link_invalido_nao_vira_botao_e_entra_nos_avisos():
    """O endereço é conferido NA LEITURA: o frontmatter se edita à mão, e um `href`
    não pode depender de quem digitou ter acertado. Só `https` e só os dois hosts do
    NotebookLM, exatos. O que não passa não vira botão — e não some calado: entra
    em `avisos`, no modelo e no resultado do build."""
    ruins = {
        "notebooklm_link_video": "http://notebooklm.google.com/notebook/v",
        "notebooklm_link_teste": "https://notebooklm.google.com.evil.example/t",
        "notebooklm_link_relatorio": "javascript:alert(1)",
        "notebooklm_link_cartoes": "https://user@notebooklm.google.com/c",
        "notebooklm_url": "https://evil.example/notebook/x",
    }
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        p = dir_aprof_crase(base) / "_fonte-notebooklm.md"
        linhas = p.read_text(encoding="utf-8").split("\n")
        for chave, valor in ruins.items():
            i = next(n for n, l in enumerate(linhas) if l.startswith(chave + ":"))
            linhas[i] = f'{chave}: "{valor}"'
        p.write_text("\n".join(linhas), encoding="utf-8")

        m = sc.coletar_concurso(base)
        ap = next(a for a in _materias(m)[0]["assuntos"]
                  if a["slug"] == "crase")["aprofundamentos"][0]
        for chave in ("video", "teste", "relatorio", "cartoes"):
            assert ap["recursos"][chave] is None, chave
        assert ap["notebooklm_url"] is None
        assert ap["recursos"]["audio"] == LINK_AUDIO_CRASE, "o válido continua valendo"
        assert len(m["avisos"]) == len(ruins), m["avisos"]
        for chave in ruins:
            aviso = next(a for a in m["avisos"] if f"`{chave}`" in a)
            assert f"{APROF_CRASE}/_fonte-notebooklm.md" in aviso, aviso

        out = Path(d) / "site"
        r = subprocess.run(
            [sys.executable, str(ROOT / "site_builder.py"),
             "--concurso-dir", str(base), "--out", str(out)],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert len(json.loads(r.stdout)["avisos"]) == len(ruins)
        assert "recusado" in r.stderr
        for pagina in out.rglob("*.html"):
            h = pagina.read_text(encoding="utf-8")
            for veneno in ("evil.example", "javascript:", "user@", "http://notebooklm"):
                assert veneno not in h, f"{veneno} em {pagina.relative_to(out)}"
        ha = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(
            encoding="utf-8")
        assert "Abrir no NotebookLM" not in ha
        video = _linhas_do_recurso(ha, "video")[0]
        assert "ver prompt" in video and ">Abrir</a>" not in video, video


def test_secao_avulsa_com_nome_de_recurso_nao_recebe_o_link():
    """Seção do usuário com bloco de código continua virando cartão de prompt — nada
    escrito se perde. Mas a chave dela não pode coincidir com a de um recurso: uma
    seção chamada "Audio" receberia o link (e o "ver prompt") do resumo em áudio."""
    import recursos_notebooklm as rnb
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        p = dir_aprof_crase(base) / "_fonte-notebooklm.md"
        p.write_text(p.read_text(encoding="utf-8")
                     + "\n## 10. Audio\n\n```\nprompt meu\n```\n", encoding="utf-8")
        pack = sc.coletar_pack_notebooklm(p.parent)
        chaves = [q["chave"] for q in pack["prompts"]]
        assert chaves[:6] == list(rnb.CHAVES) and chaves[6] == "extra-audio", chaves
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "notebooklm"
             / "index.html").read_text(encoding="utf-8")
        assert "prompt meu" in h
        assert h.count('class="recurso-gerado"') == 2, "só áudio e mapa mental têm link"


def test_doc_da_banca_detectado_e_renderizado_antes_dos_assuntos():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _mat_vault(base)
        (mat / "COMO-A-BANCA-COBRA-PORTUGUES.md").write_text(
            "# Como a Banca X cobra\n\nTexto sobre o estilo da banca.\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")
        i_banca = h.find("Como a Banca X cobra")
        i_grupo = h.find('class="grupo-prioridade"')
        assert i_banca > 0
        assert i_grupo == -1 or i_banca < i_grupo


def test_bussola_da_banca_abre_recolhida():
    """O corpo da bússola não pode empurrar a lista de assuntos para fora da tela.

    Aberta, uma bússola de verdade (2.770px medidos no vault) jogava o primeiro
    grupo de assuntos para 3.131px — 2,3 telas — e a aba Estudo parecia NÃO TER
    a matéria. O título fica à vista no `<summary>`; o corpo, atrás de um clique.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _mat_vault(base)
        corpo = "\n\n".join(f"Parágrafo longo número {i} sobre o estilo da banca. " * 12
                            for i in range(40))
        (mat / "COMO-A-BANCA-COBRA-PORTUGUES.md").write_text(
            f"# Como a Banca X cobra\n\n{corpo}\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        m = re.search(r'<details class="papel bussola"([^>]*)>', h)
        assert m, "a bússola não saiu num <details>"
        assert " open" not in m.group(1), "a bússola saiu ABERTA — o defeito voltou"

        # o título continua visível; o corpo, não
        i_sum = h.find("<summary>", m.start())
        i_fim_sum = h.find("</summary>", i_sum)
        assert 0 < i_sum < i_fim_sum
        assert "Como a Banca X cobra" in h[i_sum:i_fim_sum], "título fora do summary"
        assert "Parágrafo longo número 0" not in h[i_sum:i_fim_sum], \
            "o corpo vazou para o summary — continuaria ocupando a tela"
        assert "Parágrafo longo número 0" in h[i_fim_sum:], "o corpo sumiu"


def test_afericao_e_publicada_com_conteudo_e_recolhida():
    """A aferição da matéria some do site em silêncio, e é análise, não nome de arquivo.

    `DOCS_APOIO_CONHECIDOS` casava só 00-COBERTURA|00-GUIA|00-INDICE|COMO-USAR,
    então `00-AFERICAO-*.md` era ignorado sem aviso — as duas aferições do vault
    não apareciam em lugar nenhum. E acrescentá-lo àquela lista publicaria apenas
    o NOME numa lista de "documentos de apoio (no vault)": a aferição de Vendas e
    Negociação tem 267 linhas de tabela e ação corretiva, e é para ser lida.

    Vai recolhida pelo mesmo motivo da bússola: documento longo no topo de uma aba
    esconde o que a aba existe para mostrar.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _mat_vault(base)
        corpo = "\n\n".join(f"Linha {i} da análise contra a prova real. " * 10
                            for i in range(40))
        (mat / "00-AFERICAO-PORTUGUES.md").write_text(
            f"# Aferição contra as provas de 2023\n\n{corpo}\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        m = re.search(r'<details class="papel afericao"([^>]*)>', h)
        assert m, "a aferição não foi publicada com conteúdo"
        assert " open" not in m.group(1), "a aferição saiu ABERTA — empurra a lista"

        i_sum = h.find("<summary>", m.start())
        i_fim_sum = h.find("</summary>", i_sum)
        assert 0 < i_sum < i_fim_sum
        assert "Aferição contra as provas" in h[i_sum:i_fim_sum], "título fora do summary"
        assert "Linha 0 da análise" not in h[i_sum:i_fim_sum], "o corpo vazou para o summary"
        assert "Linha 0 da análise" in h[i_fim_sum:], "o corpo sumiu — publicou só o nome"

        # e não pode cair na lista de nomes, que é o destino dos outros docs de apoio
        assert "00-AFERICAO-PORTUGUES.md" not in h, \
            "a aferição saiu como nome de arquivo numa lista, em vez de conteúdo"


def test_materia_com_varias_afericoes_publica_todas():
    """Uma matéria pode ser aferida mais de uma vez, e nenhuma pode sumir.

    `achar_doc_afericao` devolvia a PRIMEIRA em ordem alfabética. Com duas
    aferições — a original e a refeita depois das correções —, a segunda
    escondia a primeira em silêncio, que é o mesmo defeito que a publicação da
    aferição veio consertar, só que em outra forma.

    A ordem é por `data:` do frontmatter, da mais recente para a mais antiga: a
    última medição é a que interessa primeiro, e as anteriores viram histórico.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _mat_vault(base)
        (mat / "00-AFERICAO-PORTUGUES.md").write_text(
            "---\ndata: 2026-08-04\n---\n\n# Aferição de agosto\n\nCorpo da primeira.\n",
            encoding="utf-8")
        (mat / "00-AFERICAO-PORTUGUES-REFEITA.md").write_text(
            "---\ndata: 2026-09-01\n---\n\n# Aferição de setembro\n\nCorpo da segunda.\n",
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        blocos = re.findall(r'<details class="papel afericao"([^>]*)>', h)
        assert len(blocos) == 2, f"esperava 2 aferições publicadas, veio {len(blocos)}"
        assert all(" open" not in b for b in blocos), "alguma aferição saiu ABERTA"

        assert "Corpo da primeira" in h and "Corpo da segunda" in h, \
            "uma das aferições sumiu do site"
        i_set = h.find("Aferição de setembro")
        i_ago = h.find("Aferição de agosto")
        assert 0 < i_set < i_ago, "a mais recente tem de vir primeiro"

        assert "00-AFERICAO-PORTUGUES.md" not in h, "nome de arquivo vazou para a lista"


def test_afericoes_do_mesmo_dia_ordenam_pela_rodada():
    """Reaferir logo depois de corrigir o material dá duas aferições no MESMO dia.

    Aí o desempate pelo nome não funciona, e o defeito é silencioso: medido no
    vault, `00-AFERICAO-VENDAS-E-NEGOCIACAO.md` ordenava DEPOIS de
    `00-AFERICAO-VENDAS-E-NEGOCIACAO-2-POS-CORRECAO.md` — no ponto de divergência
    o `.` (46) é maior que o `-` (45) —, e a rodada 2 caía para baixo da rodada 1.
    Ordem que depende de tabela ASCII é coincidência, não ordem.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = _mat_vault(base)
        # nomes escolhidos para reproduzir a colisão: o `.md` do primeiro cai
        # depois do `-2-` do segundo numa comparação de strings
        (mat / "00-AFERICAO-PORTUGUES.md").write_text(
            "---\ndata: 2026-08-05\nrodada: 1\n---\n\n# Rodada um\n\nCorpo um.\n",
            encoding="utf-8")
        (mat / "00-AFERICAO-PORTUGUES-2-POS-CORRECAO.md").write_text(
            "---\ndata: 2026-08-05\nrodada: 2\n---\n\n# Rodada dois\n\nCorpo dois.\n",
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_materia(out, "teste_2026") / "index.html").read_text(encoding="utf-8")

        assert len(re.findall(r'<details class="papel afericao"', h)) == 2
        i2, i1 = h.find("Rodada dois"), h.find("Rodada um")
        assert 0 < i2 < i1, "a rodada 2 tem de vir primeiro, mesmo com a data igual"


def test_indice_raiz_acumula_concursos():
    """Deploy incremental: publicar o 2º concurso não some com o 1º do índice."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "site"
        b1 = _montar_concurso(Path(d) / "AAA_2026")
        _construir(b1, out)
        b2 = _montar_concurso(Path(d) / "BBB_2027")
        r = _construir(b2, out)
        assert r["concursos_no_indice"] == 2
        raiz = (out / "index.html").read_text(encoding="utf-8")
        assert "aaa_2026/index.html" in raiz and "bbb_2027/index.html" in raiz


def test_tema_presente_e_nenhum_download_de_midia():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_midia_local=True)
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert "tema-troca" in h           # botão de tema
        assert "data-tema" in h            # script anti-flash
        # a página do assunto não oferece mais arquivo para baixar: o que havia para
        # baixar era a mídia. Download, agora, só o de anexo de seção (lei, edital).
        assert "download=" not in h and 'class="baixar"' not in h
        leis = (out / "teste_2026" / "comum" / "materiais" / "index.html").read_text(
            encoding="utf-8")
        assert 'download="lei-1234-1990.pdf"' in leis



def test_css_sem_cor_fixa_em_texto_fora_das_variaveis():
    """Regressão: cores de TEXTO fixas (hex) fora dos blocos :root quebram o tema
    escuro — foi o que aconteceu com `strong { color: #101425 }`."""
    css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
    # remover os blocos de variáveis (lá o hex é legítimo)
    sem_root = re.sub(r":root(\[data-tema=\"escuro\"\])?\s*\{.*?\n\}", "", css, flags=re.DOTALL)
    # procurar `color: #xxx` (não background-color) fora deles
    ofensores = []
    for m in re.finditer(r"(?<!-)\bcolor:\s*(#[0-9A-Fa-f]{3,8})", sem_root):
        trecho = sem_root[max(0, m.start() - 90):m.start()]
        # #fff sobre superfícies fixas escuras (pre, lightbox) é aceitável
        if any(t in trecho for t in ("pre ", "pre{", ".lightbox", ".topo", ".tema-troca")):
            continue
        ofensores.append(m.group(1))
    assert not ofensores, f"cor de texto fixa fora das variáveis de tema: {ofensores}"


def test_variaveis_de_tema_definidas_nos_dois_temas():
    css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
    claro = re.search(r":root\s*\{(.*?)\n\}", css, re.DOTALL).group(1)
    escuro = re.search(r':root\[data-tema="escuro"\]\s*\{(.*?)\n\}', css, re.DOTALL).group(1)
    for var in ("--forte", "--sobre-tinta", "--superficie", "--papel", "--grafite"):
        assert var in claro, f"{var} ausente no tema claro"
        assert var in escuro, f"{var} ausente no tema escuro"



# --------------------------------------------------------------------------- #
# múltiplos aprofundamentos por assunto e agrupamento por órgão
# --------------------------------------------------------------------------- #
def _add_aprof(base: Path, assunto: str, ident: str, nivel: str, fontes: str):
    d = (_mat_vault(base) / "assuntos"
         / assunto / "aprofundamentos" / ident)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{assunto}--{ident}.md").write_text(
        f'---\ntitle: "{assunto.title()}"\naprofundamento: "{ident}"\n'
        f'nivel: {nivel}\nfontes: "{fontes}"\nstatus: concluido\n---\nTexto.\n',
        encoding="utf-8")
    return d


def test_varios_aprofundamentos_por_assunto():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof(base, "crase", "padrao--pestana", "padrao", "Pestana")
        _add_aprof(base, "crase", "detalhado--damasceno", "detalhado", "Damasceno")
        m = _rodar(base)
        a = next(x for x in _materias(m)[0]["assuntos"] if x["slug"] == "crase")
        # 2 novos + o legado que já existia na fixture
        assert a["n_aprofundamentos"] == 3
        assert set(a["niveis"]) == {"padrao", "detalhado"}
        # padrao vem primeiro (é o principal: a aba que abre)
        assert a["aprofundamentos"][0]["nivel"] == "padrao"


def test_legado_continua_funcionando_sozinho():
    """O `.md` solto na pasta do assunto não existe mais no vault (medido: 0 contra
    178 no canônico), mas o coletor ainda o aceita — e caminho aceito sem teste é
    caminho que apodrece. O assunto legado da fixture é a `regencia`; a `crase`
    passou a ser canônica, que é o que a skill irmã de fato emite."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        m = _rodar(base)
        a = next(x for x in _materias(m)[0]["assuntos"]
                 if x["slug"] == "regencia-verbal-e-nominal")
        assert a["n_aprofundamentos"] == 1
        assert a["aprofundamentos"][0]["aprofundamento"] == "unico"


def test_assunto_da_fixture_e_o_layout_canonico():
    """Guarda do próprio fixture: se ele voltar ao layout legado, a suíte inteira
    volta a exercitar um caminho que a `concurso-aprofunda` não emite — o defeito
    que já ficou verde por anos três vezes neste repositório."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        a = _assunto_do_modelo(_rodar(base), "crase")
        ap = a["aprofundamentos"][0]
        assert ap["aprofundamento"] == APROF_CRASE, ap["aprofundamento"]
        assert ap.get("legado") is not True, "a fixture voltou ao layout legado"
        assert ap["nivel"] == "padrao", ap.get("nivel")
        assert ap["fontes_id"] == ["pestana"], ap.get("fontes_id")


def test_site_gera_seletor_quando_ha_varios():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof(base, "crase", "padrao--pestana", "padrao", "Pestana")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert "seletor-aprof" in h
        assert 'data-alvo="padrao--pestana"' in h
        assert h.count('class="aprof') >= 2      # blocos de conteúdo separados
        # assunto com um só aprofundamento não ganha seletor
        h2 = (_dir_assunto(out, "teste_2026", "regencia-verbal-e-nominal") / "index.html").read_text(encoding="utf-8")
        assert "seletor-aprof" not in h2


def test_recursos_de_aprofundamentos_nao_se_misturam():
    """Cada aprofundamento tem o seu notebook, e portanto os seus links. Antes eram
    as pastas `media/<id>/` que não podiam colidir; agora é o link de um que não
    pode aparecer no botão do outro, nem a âncora de um prompt servir aos dois."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_recursos=False)
        d1 = _add_aprof(base, "crase", "padrao--aaa", "padrao", "A")
        d2 = _add_aprof(base, "crase", "detalhado--bbb", "detalhado", "B")
        for pasta, link in ((d1, "https://notebooklm.google.com/notebook/aaa"),
                            (d2, "https://notebooklm.google.com/notebook/bbb")):
            (pasta / "_fonte-notebooklm.md").write_text(
                f'---\ntipo: fonte-notebooklm\nnotebooklm_link_audio: "{link}"\n---\n'
                "## 2. 🎧 Resumo em áudio (Audio Overview)\n\n```\nP\n```\n\n"
                "## 4. 🎬 Resumo em vídeo (Video Overview)\n\n```\nV\n```\n",
                encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        pasta = _dir_assunto(out, "teste_2026", "crase")
        h = (pasta / "index.html").read_text(encoding="utf-8")
        blocos = {ident: bloco for ident, bloco in re.findall(
            r'<div class="aprof[^"]*" data-aprof="([^"]+)">(.*?)</section></div>', h, re.S)}
        assert "notebook/aaa" in blocos["padrao--aaa"]
        assert "notebook/bbb" not in blocos["padrao--aaa"]
        assert "notebook/bbb" in blocos["detalhado--bbb"]
        assert "notebook/aaa" not in blocos["detalhado--bbb"]
        # e o "ver prompt" do vídeo de cada um vai ao cartão do próprio pacote
        assert "#prompt-video--padrao--aaa" in blocos["padrao--aaa"]
        assert "#prompt-video--detalhado--bbb" in blocos["detalhado--bbb"]
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados


def test_indice_raiz_agrupa_por_orgao():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "site"
        for nome, orgao in (("SEDES_2026", "SEDES"), ("SEDES_2028", "SEDES"),
                            ("BB_2027", "BB")):
            base = _montar_concurso(Path(d) / nome)
            # o órgão vem do .meta.json (tem precedência sobre o nome da pasta)
            (base / ".meta.json").write_text(
                json.dumps({"orgao": orgao, "ano": 2026, "banca": "X"}), encoding="utf-8")
            _construir(base, out)
        raiz = (out / "index.html").read_text(encoding="utf-8")
        assert "grupo-orgao" in raiz
        assert "<h2>SEDES</h2>" in raiz and "<h2>BB</h2>" in raiz
        # SEDES tem 2 concursos no mesmo grupo
        assert "2 concursos" in raiz



def test_selos_de_aprofundamento_sinalizam_fontes_e_niveis():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof(base, "crase", "padrao--pestana", "padrao", "Pestana")
        _add_aprof(base, "crase", "detalhado--damasceno", "detalhado", "Damasceno")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert "selos-aprof" in h
        assert "2 fontes" in h                      # duas fontes distintas
        assert "Padrão + Detalhado" in h            # ambos os níveis
        assert "nivel-ambos" in h
        # a bolha (assinatura visual) é usada para indicar profundidade
        assert 'class="bolha meia"' in h and 'class="bolha cheia"' in h

        # assunto com um só nível mostra só ele
        h2 = (_dir_assunto(out, "teste_2026", "regencia-verbal-e-nominal") / "index.html").read_text(encoding="utf-8")
        assert "Padrão + Detalhado" not in h2



def test_frontmatter_ignora_comentario_inline_do_yaml():
    """Regressão: 'nivel: padrao   # padrao | detalhado' era lido com o comentário
    junto, quebrando a comparação de níveis e os selos."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "a.md"
        f.write_text('---\nnivel: padrao   # padrao | detalhado\n'
                     'prioridade: alta  # alta | media | base\n'
                     'url: "https://x.com/a#frag"\n---\ncorpo\n', encoding="utf-8")
        fm = sc.ler_frontmatter(f)
        assert fm["nivel"] == "padrao"
        assert fm["prioridade"] == "alta"
        assert fm["url"] == "https://x.com/a#frag"   # '#' em valor citado é preservado


def test_niveis_distintos_geram_selo_combinado():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        # a fixture já traz `padrao--pestana`; basta o detalhado para combinar
        _add_aprof(base, "crase", "detalhado--bbb", "detalhado", "Fonte B")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert "Padrão + Detalhado" in h
        assert "2 fontes" in h


# --------------------------------------------------------------------------- #
# padrão de pastas atual: {assunto}/{nivel}--{fonte1}[+{fonte2}]/
#
# O contador de fontes e o índice posicional (`2f`, `f1-`) saíram da convenção por
# serem deriváveis — e a suíte os manteve por versões, ensinando um formato que a
# skill não emite mais.
# --------------------------------------------------------------------------- #
def _assunto_do_modelo(m, slug):
    return next(x for x in _materias(m)[0]["assuntos"] if x["slug"] == slug)


def _add_aprof_atual(base: Path, assunto: str, ident: str, fontes: str = ""):
    """Cria um aprofundamento no padrão ATUAL (sem o nível 'aprofundamentos/')."""
    d = (_mat_vault(base) / "assuntos"
         / assunto / ident)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{assunto}--{ident}.md").write_text(
        f'---\ntitle: "{assunto.title()}"\nstatus: concluido\n'
        f'fontes: "{fontes}"\n---\nTexto.\n', encoding="utf-8")
    return d


def test_coleta_no_padrao_de_pastas_atual():
    """Ordenação com os três casos juntos: `padrao` primeiro (é o principal), o
    legado — sem identidade de fonte — atrás dos identificados do mesmo nível, e
    `detalhado` por último.

    O assunto usado é a `regencia`, que é o legado da fixture; a `crase` passou a ser
    canônica e não tem mais o `.md` solto que este teste precisa no meio.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = "regencia-verbal-e-nominal"
        _add_aprof_atual(base, alvo, "detalhado--pestana")
        _add_aprof_atual(base, alvo, "padrao--pestana")
        a = _assunto_do_modelo(_rodar(base), alvo)
        assert a["n_aprofundamentos"] == 3, a["n_aprofundamentos"]   # 2 novos + o legado
        assert [x["aprofundamento"] for x in a["aprofundamentos"]] == [
            "padrao--pestana", "original", "detalhado--pestana"]


def test_aba_que_abre_e_a_do_nivel_padrao():
    """Entra-se num assunto para REVISAR: a aba aberta é a do resumo de revisão, e
    o tratamento exaustivo fica a um clique. Nada afirmava isso no HTML — a garantia
    era indireta, via `aprofundamentos[0]`, e o site podia divergir sem ninguém ver.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = _mat_vault(base) / "assuntos" / "regencia-verbal-e-nominal"
        for nome in ("detalhado--pestana", "padrao--pestana"):
            p = alvo / nome
            p.mkdir(parents=True)
            (p / f"regencia--{nome}.md").write_text(
                f'---\ntitle: "Regência"\nfontes: "Pestana"\n---\ncorpo do {nome}\n',
                encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "regencia-verbal-e-nominal")
             / "index.html").read_text(encoding="utf-8")

        # a aba ativa é a primeira do HTML, e tem de ser a do padrão
        abas = re.findall(r'<button class="aba( ativa)?"[^>]*>(.*?)</button>', h, re.S)
        assert abas, "a página precisa ter abas quando há mais de um aprofundamento"
        ativas = [rot for marca, rot in abas if marca]
        assert len(ativas) == 1, f"exatamente uma aba ativa, achei {len(ativas)}"
        assert "Padrão" in ativas[0], f"a aba aberta deveria ser a do padrão: {ativas[0]!r}"
        # a aba ativa aponta para o painel do padrão (data-alvo casa com data-aprof).
        # A busca é agnóstica à ordem dos atributos: o botão carrega o contrato ARIA
        # entre a classe e o `data-alvo`, e regex posicional aqui já quebrou uma vez.
        alvo = re.search(r'<button class="aba ativa"[^>]*data-alvo="([^"]+)"', h)
        assert alvo, "a aba ativa precisa nomear o painel que abre"
        assert alvo.group(1).startswith("padrao--"), f"aba aberta: {alvo.group(1)}"
        painel = re.search(r'class="aprof ativo" data-aprof="([^"]+)"', h)
        assert painel and painel.group(1) == alvo.group(1), "aba e painel ativos divergem"


def test_descarte_por_placeholder_e_avisado_e_contado():
    """Regressão: documento e mapa com marcador de template sumiam da publicação
    **em silêncio** — sem stderr, sem contagem, sem teste.

    Descartar é a decisão certa (arcabouço não é conteúdo). Descartar calado não é:
    um `.md` que apenas MENCIONE `{CONCURSO}` — uma nota que documente o template,
    por exemplo — desaparecia do site inteiro sem sintoma. É o mesmo modo de falha
    do `00-AFERICAO-*` da 0.20.0, e o padrão certo já existia ao lado, em
    `avisar_rotulos_extras`: decidir E avisar.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "_COMUM" / "01-EDITAL" / "nota-sobre-templates.md").write_text(
            '---\ntipo: documentacao\n---\n# Como o template funciona\n\n'
            'O gerador troca {CONCURSO} pelo slug do concurso.\n', encoding="utf-8")

        import io
        from contextlib import redirect_stderr
        err = io.StringIO()
        with redirect_stderr(err):
            m = sc.coletar_concurso(base)

        desc = m["descartados_placeholder"]
        assert len(desc) == 1, desc
        assert desc[0]["tipo"] == "documento"
        assert desc[0]["marcador"] == "{CONCURSO}"
        assert "nota-sobre-templates.md" in desc[0]["arquivo"]
        # e o aviso sai nomeando o arquivo e o marcador
        assert "NÃO publicado" in err.getvalue(), err.getvalue()
        assert "nota-sobre-templates.md" in err.getvalue()
        assert "{CONCURSO}" in err.getvalue()

        # o documento realmente não foi publicado — o descarte continua valendo
        docs = [doc["arquivo"] for e in m["escopos"]
                for s in e["secoes"] for doc in s["documentos"]]
        assert "nota-sobre-templates.md" not in docs, docs


def test_sem_placeholder_nao_ha_aviso_nem_lista():
    """Ausente e vazio são coisas diferentes: coleta limpa não inventa aviso."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        import io
        from contextlib import redirect_stderr
        err = io.StringIO()
        with redirect_stderr(err):
            m = sc.coletar_concurso(base)
        assert m["descartados_placeholder"] == []
        assert "NÃO publicado" not in err.getvalue()


def test_trilha_da_materia_e_do_assunto_apontam_para_a_mesma_capa():
    """Regressão: `pagina_materia` recebia `item["rota_escopo"]` no parâmetro
    `rota_capa`.

    O primeiro nível da trilha exibe o NOME DO CONCURSO nas duas páginas. Na de
    matéria ele levava ao hub do escopo; na de assunto, à capa. Mesmo texto, dois
    destinos em telas vizinhas — e o auditor de links não pega, porque o alvo errado
    existe.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)

        def destino(pagina: Path) -> Path:
            h = pagina.read_text(encoding="utf-8")
            trilha = re.search(r'<nav class="trilha">(.*?)</nav>', h, re.S) \
                or re.search(r'class="trilha"[^>]*>(.*?)<', h, re.S)
            assert trilha, f"sem trilha em {pagina}"
            href = re.search(r'href="([^"]+)"', trilha.group(1))
            assert href, f"o primeiro nível da trilha não é link em {pagina}"
            return (pagina.parent / href.group(1)).resolve()

        pag_mat = out / "teste_2026" / "cargo-x" / "materias" / "portugues" / "index.html"
        pag_ass = _dir_assunto(out, "teste_2026", "crase") / "index.html"
        capa = (out / "teste_2026" / "index.html").resolve()

        assert destino(pag_mat) == capa, destino(pag_mat)
        assert destino(pag_ass) == capa, destino(pag_ass)


def test_quiz_sobrevive_a_cartao_que_contem_fecha_script():
    r"""Regressão: o JSON ia cru dentro de `<script>`, e o parser de HTML fecha o
    bloco no primeiro `</script>` — mesmo dentro de uma string JSON.

    Um cartão com esse texto (vindo do vault, conteúdo do próprio usuário) quebrava
    o `JSON.parse`, o `iniciarQuiz` fazia `return` e **o quiz sumia da página sem
    erro visível**. O escape `<\/` é JSON válido e desserializa como `/`.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (dir_aprof_crase(base) / f"flashcards-{NOME_BASE_CRASE}.md").write_text(
            "---\ntipo: flashcards\n---\n#flashcards\n\n"
            "O que faz </script><script>alert(1)</script>?\n??\nNada de bom.\n",
            encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(
            encoding="utf-8")

        bloco = re.search(r'<script type="application/json">(.*?)</script>', h, re.S)
        assert bloco, "o bloco de dados do quiz sumiu da página"
        cards = json.loads(bloco.group(1))          # não pode estar truncado
        assert len(cards) == 1, cards
        assert "&lt;/script&gt;" in cards[0]["f"], "o texto do cartão foi corrompido"
        # e nada de script injetado solto no documento
        assert "<script>alert(1)</script>" not in h


def _cartoes_da_pagina(d: str, corpo: str) -> tuple[list[dict], str]:
    """Os cartões como chegam ao navegador, e o HTML da página."""
    base = _montar_concurso(Path(d) / "TESTE_2026")
    (dir_aprof_crase(base) / f"flashcards-{NOME_BASE_CRASE}.md").write_text(
        "---\ntipo: flashcards\n---\n#flashcards\n\n" + corpo, encoding="utf-8")
    out = Path(d) / "site"
    _construir(base, out)
    h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
    bloco = re.search(r'<script type="application/json">(.*?)</script>', h, re.S)
    assert bloco, "o bloco de dados do quiz sumiu da página"
    return json.loads(bloco.group(1)), h


def test_quiz_mostra_a_enfase_em_vez_dos_asteriscos():
    """Regressão: o texto do cartão ia cru para a página, e 513 dos 2.836 cartões do
    vault mostravam os asteriscos do negrito e do itálico."""
    with tempfile.TemporaryDirectory() as d:
        cards, _ = _cartoes_da_pagina(
            d, "Quantos **copos** por dia?\n?\n**Dois** copos: *um* cedo, `a*b*c` e *um **bem** tarde*.\n")
        assert cards == [{
            "f": "Quantos <strong>copos</strong> por dia?",
            "v": "<strong>Dois</strong> copos: <em>um</em> cedo, <code>a*b*c</code> e "
                 "<em>um <strong>bem</strong> tarde</em>."}], cards
    js = (ROOT.parent / "assets" / "site.js").read_text(encoding="utf-8")
    for lado in ("frente.innerHTML = c.f", "verso.innerHTML = c.v"):
        assert lado in js, f"o navegador mostraria as etiquetas como texto: {lado}"


def test_quiz_so_deixa_passar_enfase():
    """O cartão agora entra na página como HTML, então o texto é escapado ANTES de
    virar ênfase, e as únicas etiquetas são as que o conversor escreve: nem marcação
    do vault, nem link — `[x](javascript:…)` viraria um clique que roda código."""
    with tempfile.TemporaryDirectory() as d:
        cards, h = _cartoes_da_pagina(
            d, "**<script>alert(1)</script>** e <img src=x onerror=alert(2)>?\n?\n"
               "[clique](javascript:alert(3)) ou **[aqui](https://exemplo.test/\"onclick=x)** "
               "e [[crase]].\n\n"
               "Menor: a < b && c?\n?\n*Sim*, \"a\" < b.\n")
        assert len(cards) == 2, cards
        for c in cards:
            for lado in ("f", "v"):
                etiquetas = set(re.findall(r"<[^>]*>", c[lado]))
                assert etiquetas <= {"<strong>", "</strong>", "<em>", "</em>"}, (lado, etiquetas)
        assert "&lt;script&gt;" in cards[0]["f"] and "&lt;img" in cards[0]["f"], cards[0]
        assert "[clique](javascript:alert(3))" in cards[0]["v"], "o texto do link fica à vista"
        assert cards[1]["f"] == "Menor: a &lt; b &amp;&amp; c?", cards[1]
        assert "<script>alert(1)</script>" not in h and "<img src=x" not in h


def test_impressao_reabre_bussola_e_afericao_por_js():
    """A promessa "o `@media print` reabre" está no SKILL.md, no CHANGELOG e no
    CLAUDE.md — e dependia só do CSS, que o docstring do teste vizinho já declara
    não confiável entre navegadores (o conteúdo é escondido pelo slot do
    `<details>`, que `display` no filho não vence). O `beforeprint` do site.js
    cobria apenas `.mais-topico`."""
    js = (ROOT.parent / "assets" / "site.js").read_text(encoding="utf-8")
    alvo = re.search(r'querySelectorAll\(\s*"([^"]*details\.bussola[^"]*)"', js)
    assert alvo, "o beforeprint não alcança details.bussola"
    for classe in ("details.bussola", "details.afericao", ".mais-topico"):
        assert classe in alvo.group(1), (classe, alvo.group(1))
    assert "beforeprint" in js and "afterprint" in js


def test_teclado_do_quiz_nao_sequestra_os_botoes():
    """Regressão: o `keydown` de Espaço/Enter ficava na raiz `.quiz` com
    `preventDefault()`, então com o foco em "Virar", "Próximo" ou "Embaralhar" a
    tecla virava o cartão em vez de acionar o botão focado."""
    js = (ROOT.parent / "assets" / "site.js").read_text(encoding="utf-8")
    m = re.search(r'(carta|raiz)\.addEventListener\("keydown".*?\}\);', js, re.S)
    assert m and m.group(1) == "carta", "o primeiro handler de tecla é o da raiz"
    assert 'ev.key === " "' in m.group(0), m.group(0)[:200]
    # a seta direita pode ficar na raiz: não conflita com botão nenhum
    raiz_h = re.search(r'raiz\.addEventListener\("keydown".*?\}\);', js, re.S)
    assert raiz_h and "ArrowRight" in raiz_h.group(0)
    assert '" "' not in raiz_h.group(0), "espaço ainda é capturado na raiz"


def test_abas_tem_contrato_aria_completo():
    """O contêiner se declarava `role="tablist"` e os botões não tinham `role`
    nenhum: para leitor de tela, uma lista de abas SEM abas — e o estado ativo, que
    na tela é só uma classe CSS, não era anunciado em lugar nenhum.

    Confere o triângulo: botão com `role=tab`/`aria-selected`/`aria-controls`,
    painel com `role=tabpanel`/`aria-labelledby`, e os ids casando nos dois sentidos.
    """
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof(base, "crase", "detalhado--abreu", "detalhado", "Abreu")
        out = Path(d) / "site"
        _construir(base, out)
        h = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(
            encoding="utf-8")

        botoes = re.findall(r'<button class="aba[^"]*"[^>]*>', h)
        assert botoes, "sem abas não há o que conferir"
        selecionados = 0
        for b in botoes:
            assert 'role="tab"' in b, b
            m_sel = re.search(r'aria-selected="(true|false)"', b)
            assert m_sel, b
            selecionados += m_sel.group(1) == "true"
            # roving tabindex: só a ativa entra na ordem de tabulação
            esperado = "0" if m_sel.group(1) == "true" else "-1"
            assert f'tabindex="{esperado}"' in b, b
            pid = re.search(r'aria-controls="([^"]+)"', b)
            assert pid, b
            # o painel existe, é tabpanel e aponta de volta para este botão
            bid = re.search(r'id="([^"]+)"', b).group(1)
            painel = re.search(rf'<[a-z]+[^>]*id="{re.escape(pid.group(1))}"[^>]*>', h)
            assert painel, f"painel {pid.group(1)} não existe (botão {bid})"
            assert 'role="tabpanel"' in painel.group(0), painel.group(0)
            assert f'aria-labelledby="{bid}"' in painel.group(0), painel.group(0)
        assert selecionados == 1, f"exatamente uma aba selecionada, achei {selecionados}"


def test_desempate_entre_dois_padrao_e_alfabetico():
    """Dois aprofundamentos do MESMO nível: abre o primeiro em ordem alfabética.
    No vault são 8 assuntos assim — todos em Conhecimentos do DF."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        alvo = _mat_vault(base) / "assuntos" / "regencia-verbal-e-nominal"
        # cadastrados fora de ordem de propósito
        for nome in ("padrao--proprio", "padrao--linhares", "padrao--lc-94"):
            p = alvo / nome
            p.mkdir(parents=True)
            (p / f"regencia--{nome}.md").write_text(
                f'---\ntitle: "Regência"\nfontes: "X"\n---\nx\n', encoding="utf-8")
        a = sc.coletar_assunto(alvo)
        ids = [x["aprofundamento"] for x in a["aprofundamentos"] if x["nivel"] == "padrao"]
        assert ids[:3] == ["padrao--lc-94", "padrao--linhares", "padrao--proprio"], ids


def test_nivel_vem_da_pasta_mesmo_sem_frontmatter():
    """A pasta é a fonte da identidade: material antigo pode não ter 'nivel:'."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof_atual(base, "crase", "detalhado--2f--f1-pestana--f2-abreu")
        a = _assunto_do_modelo(_rodar(base), "crase")
        # escolhe pelo nível, não pelo índice: a ordem é assunto de outro teste
        ap = next(x for x in a["aprofundamentos"] if x["nivel"] == "detalhado")
        assert ap["n_fontes_id"] == 2
        assert ap["fontes_id"] == ["pestana", "abreu"]


def test_layouts_antigo_e_atual_convivem():
    """Quem não migrou o vault não pode ficar sem site."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof_atual(base, "crase", "detalhado--1f--f1-pestana")
        _add_aprof(base, "crase", "abreu--padrao", "padrao", "Abreu")   # layout 0.2.x
        a = _assunto_do_modelo(_rodar(base), "crase")
        assert a["n_aprofundamentos"] == 3   # atual + 0.2.x + legado da fixture


def test_pasta_que_nao_e_aprofundamento_e_ignorada():
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        _add_aprof_atual(base, "crase", "padrao--1f--f1-pestana")
        lixo = (_mat_vault(base) / "assuntos"
                / "crase" / "anotacoes-soltas")
        lixo.mkdir(parents=True, exist_ok=True)
        (lixo / "rascunho.md").write_text("---\ntitle: x\n---\nnada\n", encoding="utf-8")
        a = _assunto_do_modelo(_rodar(base), "crase")
        assert a["n_aprofundamentos"] == 2   # o aprofundamento + o legado; a pasta solta é ignorada


def test_copia_dos_recursos_notebooklm_nao_divergiu():
    """A tabela de recursos e a regra do endereço são compartilhadas por cópia: se
    divergirem, o site passa a ler chaves que a outra skill não grava, ou a aceitar
    endereço que ela recusa. A comparação começa no fim do docstring (imports
    incluídos), porque a cópia tem cabeçalho próprio dizendo que é cópia."""
    aqui = Path(__file__).resolve()
    copia = aqui.parents[1] / "recursos_notebooklm.py"
    assert "CÓPIA SINCRONIZADA" in copia.read_text(encoding="utf-8")
    candidatos = [aqui.parents[3] / "concurso-aprofunda" / "scripts" / "recursos_notebooklm.py",
                  aqui.parents[4] / "skills" / "concurso-aprofunda" / "scripts" / "recursos_notebooklm.py"]
    fonte = next((c for c in candidatos if c.exists()), None)
    if fonte is None:
        return                      # skill instalada sem a irmã: nada a comparar

    def corpo(p):
        txt = p.read_text(encoding="utf-8")
        return txt[txt.index('"""\nimport re\n'):]

    assert "RECURSOS = (" in corpo(copia) and "def link_invalido" in corpo(copia)
    assert corpo(copia) == corpo(fonte), (
        "recursos_notebooklm.py divergiu entre concurso-aprofunda e concurso-publica; "
        "edite o original e copie por cima")


def test_site_e_so_leitura():
    """O site mostra; quem marca é o vault. Não há no HTML nem no JS gerados nada
    com que se possa digitar, marcar ou enviar: sem formulário, sem campo, sem
    requisição. E só duas coisas ficam guardadas no navegador: a escolha do tema e o
    atalho "meu estudo" (o endereço da página de uma pessoa, neste aparelho).

    Varre o site INTEIRO de um concurso com tudo ligado — recursos com link,
    endereço do notebook, dois aprofundamentos, pacote, plano, quiz — e o JS
    publicado, não o fonte: é o que chega ao navegador que conta."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026", com_url_nb=True,
                                com_midia_local=True)
        # conteúdo do vault não cria campo: HTML cru numa nota sai escapado
        nota = dir_aprof_crase(base) / f"{NOME_BASE_CRASE}.md"
        nota.write_text(nota.read_text(encoding="utf-8")
                        + '\n<form action="/x"><input name="q"><textarea></textarea>'
                          '<select></select></form>\n', encoding="utf-8")
        alvo = _mat_vault(base) / "assuntos" / "crase" / "detalhado--pestana"
        alvo.mkdir(parents=True)
        (alvo / f"crase--detalhado--pestana--{CONCURSO_FIX}.md").write_text(
            '---\ntitle: "Crase"\nfontes: "Pestana"\n---\nx\n- [ ] Revisar\n',
            encoding="utf-8")
        _pack_como_a_aprofunda_gera(alvo)
        out = Path(d) / "site"
        _construir(base, out)

        paginas = sorted(out.rglob("*.html"))
        assert len(paginas) > 10, "site pequeno demais para provar alguma coisa"
        js = (out / "assets" / "site.js").read_text(encoding="utf-8")
        textos = {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8")
                  for p in paginas}
        textos["assets/site.js"] = js

        proibido = ("<form", "<input", "<textarea", "<select", "fetch(",
                    "XMLHttpRequest", "sendBeacon", "contenteditable",
                    "sessionStorage", "indexedDB", "document.cookie", "WebSocket")
        for onde, txt in textos.items():
            baixo = txt.lower()
            for p in proibido:
                assert p.lower() not in baixo, f"`{p}` em {onde}"

        # localStorage: só a chave do tema e a do atalho do estudo, em todo lugar
        assert js.count('CHAVE_TEMA = "concursos:tema"') == 1
        assert js.count('CHAVE_ESTUDO = "concursos:meu-estudo"') == 1
        usos = 0
        for onde, txt in textos.items():
            for m in re.finditer(r"localStorage(.{0,40})", txt):
                usos += 1
                assert re.match(r'\.(getItem|setItem|removeItem)\((CHAVE_TEMA|CHAVE_ESTUDO|'
                                r'"concursos:tema")[,)]',
                                m.group(1)), f"localStorage fora do tema em {onde}: {m.group(0)}"
        assert usos >= 3, "o tema deixou de ser guardado? (leitura e escrita no JS, leitura na página)"

        # e tudo o que sai do site para o NotebookLM abre em outra aba, sem `opener`
        externos = 0
        for onde, txt in textos.items():
            for tag in re.findall(r"<a\b[^>]*notebook(?:lm)?\.google\.com[^>]*>", txt):
                externos += 1
                assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag, \
                    f"{onde}: {tag}"
        assert externos >= 5, externos


def test_ancora_em_aba_fechada_abre_a_aba():
    """"ver prompt" aponta para um cartão que pode estar numa aba fechada da página
    do pacote — e âncora em painel com `display: none` não rola a lugar nenhum. O
    JS abre a aba do alvo, e tem de fazê-lo DEPOIS de ligar o clique das abas."""
    js = (ROOT.parent / "assets" / "site.js").read_text(encoding="utf-8")
    assert "function iniciarAncoraEmAba()" in js
    inicio = js[js.index('document.addEventListener("DOMContentLoaded"'):]
    assert inicio.index("iniciarSeletorAprof();") < inicio.index("iniciarAncoraEmAba();")
    # o que não existe mais não fica como código morto
    for resto in ("iniciarLightbox", ".mapa-mental", "audio", "video"):
        assert resto not in js, resto


def test_copia_do_aprofundamento_id_nao_divergiu():
    """A convenção é compartilhada por cópia entre as duas skills; se divergir,
    o site passa a ler uma estrutura diferente da que a outra skill escreve."""
    aqui = Path(__file__).resolve().parents[1] / "aprofundamento_id.py"
    # parents: [0]=tests [1]=scripts [2]=concurso-publica [3]=skills [4]=repo.
    # Instalada isoladamente (~/.claude/skills/), o irmão fica em [3]; no repo,
    # em [3] também ("skills/"). Procura nos dois e só pula se realmente não houver.
    aqui_ = Path(__file__).resolve()
    candidatos = [aqui_.parents[3] / "concurso-aprofunda" / "scripts" / "aprofundamento_id.py",
                  aqui_.parents[4] / "skills" / "concurso-aprofunda" / "scripts" / "aprofundamento_id.py"]
    fonte = next((c for c in candidatos if c.exists()), None)
    if fonte is None:
        return                      # skill instalada sem a irmã: nada a comparar
    def corpo(p):
        txt = p.read_text(encoding="utf-8")
        i = txt.find("NIVEIS = ")
        return txt[i:]
    assert corpo(aqui) == corpo(fonte), (
        "aprofundamento_id.py divergiu entre concurso-aprofunda e concurso-publica; "
        "edite o original e copie por cima")


def _modelo_real(meta: dict) -> dict:
    """Modelo vindo do COLETOR, não montado à mão.

    Montar o dicionário campo a campo é inventar o que o gerador produz — o
    antipadrão que já deixou dois defeitos verdes por anos neste repo. Aqui o
    coletor monta, e o teste só troca o `meta`.
    """
    d = tempfile.mkdtemp()
    base = Path(d) / "X_2026"
    (base / "_COMUM" / "01-EDITAL").mkdir(parents=True)
    (base / ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return sc.coletar_concurso(base)


def test_ficha_mostra_vagas_e_salario_por_cargo():
    """Num concurso multi-cargo, vagas e salário vivem em `cargos_validados[]`, não
    na raiz — o SEDES tem 3 cargos com valores diferentes e não existe número de raiz
    que os represente. Lendo só da raiz, os dois campos NUNCA renderizavam."""
    modelo = _modelo_real({"banca": "Quadrix", "cargos_validados": [
        {"sigla": "AGENTE-SOCIAL", "vagas_total": 532, "salario": 4762.97},
        {"sigla": "ASSISTENTE-SOCIAL", "vagas_total": 500, "salario": 6693.38}]})
    html = sb.pagina_capa(modelo, sb.Rotas(), "index.html")
    assert "Vagas (AC) por cargo" in html
    assert "AGENTE-SOCIAL: 532" in html and "ASSISTENTE-SOCIAL: 500" in html
    assert "R$ 6.693,38" in html, "salário numérico tem de sair como moeda"


def test_ficha_prefere_a_raiz_quando_ela_existe():
    """Concurso de cargo único continua mostrando o valor agregado, sem 'por cargo'."""
    modelo = _modelo_real({"vagas_ac": 23, "salario": "R$ 6.071,09",
                           "cargos_validados": [{"sigla": "X", "vagas_total": 99}]})
    html = sb.pagina_capa(modelo, sb.Rotas(), "index.html")
    assert "por cargo" not in html
    assert "23" in html


def test_ficha_do_previsto_diz_de_que_ano_e_o_edital():
    """No concurso previsto, vagas, salário e questões vêm do edital anterior. Sem o ano,
    a capa do BB 2027 dava as vagas de 2022 como se fossem do concurso esperado."""
    previsto = {"modo": "previsto", "edital_proxy_ano": 2022,
                "estrutura_prova": {"objetiva": {"total_questoes": 70}}}
    html = sb.pagina_capa(_modelo_real({**previsto, "cargos_validados": [
        {"sigla": "A", "vagas_ac": 1500, "salario": 3622.23},
        {"sigla": "B", "vagas_ac": 1431, "salario": 3622.23}]}), sb.Rotas(), "index.html")
    for rotulo in ("Vagas (AC) por cargo", "Salário por cargo", "Questões"):
        assert f"<dt>{rotulo} · edital de 2022</dt>" in html, rotulo
    html = sb.pagina_capa(_modelo_real({**previsto, "vagas_ac": 183, "salario": 2043.17}),
                          sb.Rotas(), "index.html")
    assert "<dt>Vagas (AC) · edital de 2022</dt>" in html
    assert "<dt>Salário · edital de 2022</dt>" in html


def test_ficha_so_cita_edital_anterior_quando_ele_existe():
    """O oficial tem os números dele, mesmo que tenha herdado o campo; e o previsto de base
    composta não tem edital anterior: a capa não inventa um ano."""
    for meta in ({"modo": "oficial", "edital_proxy_ano": 2022, "vagas_ac": 10},
                 {"modo": "previsto", "vagas_ac": 10}):
        html = sb.pagina_capa(_modelo_real(meta), sb.Rotas(), "index.html")
        assert "<dt>Vagas (AC)</dt>" in html, meta
        assert "edital de" not in html, meta


def test_collector_repassa_cargos_validados():
    """A allowlist do modelo é deliberada, mas `cargos_validados` faltava nela — e é
    de lá que vêm vagas e salário no multi-cargo."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "X_2026"
        (base / "_COMUM" / "01-EDITAL").mkdir(parents=True)
        (base / ".meta.json").write_text(json.dumps({
            "orgao": "X", "banca": "B",
            "cargos_validados": [{"sigla": "A", "vagas_total": 10, "salario": 1.5}],
            "campo_que_nao_deve_vazar": "x"}), encoding="utf-8")
        m = sc.coletar_concurso(base)
        assert m["meta"].get("cargos_validados"), m["meta"]
        assert "campo_que_nao_deve_vazar" not in m["meta"]


def test_site_mostra_a_localizacao_de_cada_fonte():
    """Num combinado, mostrar só a primeira faria o leitor procurar no livro errado
    as outras. E o texto vai inteiro: metade do vault escreve o ponteiro em prosa
    livre ('slides 12 a 21'), que a regex de página não extrai."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        dd = _mat_vault(base) / "assuntos" / "crase" / "padrao--pestana+rosenthal"
        dd.mkdir(parents=True, exist_ok=True)
        (dd / "crase--padrao--pestana+rosenthal.md").write_text(
            '---\ntitle: "Crase"\nstatus: concluido\n'
            'fontes: "Pestana, Rosenthal"\n'
            'localizacao_livro: "Pestana.pdf — págs. 78–142"\n'
            'localizacao_2: "Rosenthal — slides 12 a 21"\n---\nTexto.\n',
            encoding="utf-8")
        modelo = _rodar(base)
        ap = next(a for a in _assunto_do_modelo(modelo, "crase")["aprofundamentos"]
                  if a["aprofundamento"] == "padrao--pestana+rosenthal")
        assert ap["localizacoes"] == [
            {"fonte": "pestana", "texto": "Pestana.pdf — págs. 78–142"},
            {"fonte": "rosenthal", "texto": "Rosenthal — slides 12 a 21"},
        ], ap["localizacoes"]

        out = Path(d) / "site"
        _construir(base, out)
        html = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert "Onde está" in html, "a ficha tem de listar as duas fontes"
        # o ponteiro em prosa aparece mesmo sem casar a regex de página
        assert "slides 12 a 21" in html, html[:400]


def test_localizacao_unica_continua_dizendo_no_livro():
    """Retrocompat: os 122 arquivos de fonte única não podem mudar de forma."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        out = Path(d) / "site"
        _construir(base, out)
        html = (_dir_assunto(out, "teste_2026", "crase") / "index.html").read_text(encoding="utf-8")
        assert "No livro" in html and "Onde está" not in html, html[:400]


# --------------------------------------------------------------------------- #
# a árvore do concurso: o que é conhecido, o que é publicado, o que vira aviso
# --------------------------------------------------------------------------- #
from fixture_concurso import (  # noqa: E402
    falta_para_a_base_composta, falta_para_o_radar, montar_base_composta, montar_radar,
)

CONTRATO = Path(__file__).resolve().parents[4] / "docs" / "CONTRATO-DE-DADOS.md"


def _pulado(nome: str, motivo: str) -> None:
    """Teste que se abstém diz por quê — abstenção muda é teste que parece cobrir."""
    sys.stderr.write(f"  PULADO {nome}: {motivo}\n")


def _avisos_de_arvore(avisos: list) -> list:
    return [a for a in avisos if "fora da árvore" in a or "não virou escopo" in a]


def test_pasta_desconhecida_vira_aviso_e_o_build_segue():
    """Pasta de primeiro nível que não era seção caía num `continue` e sumia do
    site sem uma linha — foi como o `09-RADAR` nasceu fora dele. Agora entra em
    `avisos`, com nome e lugar, no modelo e no JSON do build."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "CARGO-X" / "10-SIMULADOS").mkdir()
        (base / "CARGO-X" / "10-SIMULADOS" / "simulado-1.md").write_text(
            "# Simulado\n", encoding="utf-8")
        (base / "_COMUM" / "RASCUNHOS").mkdir()
        (base / "_COMUM" / "RASCUNHOS" / "nota.md").write_text("# n\n", encoding="utf-8")
        # nome de seção digitado errado: é o caso mais provável, e o mais caro
        (base / "_COMUM" / "05-HISTORICO").mkdir()
        (base / "_COMUM" / "05-HISTORICO" / "x.md").write_text("# x\n", encoding="utf-8")
        (base / "CARGO-X" / "anotacoes-soltas.md").write_text("# a\n", encoding="utf-8")

        r = _construir(base, Path(d) / "site")
        assert r["paginas"] > 0, "o build tem de seguir"
        avisos = _avisos_de_arvore(r["avisos"])
        juntos = " | ".join(avisos)
        for esperado in ("CARGO-X/10-SIMULADOS/", "_COMUM/RASCUNHOS/",
                         "_COMUM/05-HISTORICO/", "CARGO-X/anotacoes-soltas.md"):
            assert any(a.startswith(esperado + ":") for a in avisos), \
                f"{esperado} não foi avisado: {juntos}"
        assert len(avisos) == 4, juntos
        # no modelo também: quem consome a coleta é o builder
        assert _avisos_de_arvore(_rodar(base)["avisos"]) == avisos


def test_pasta_conhecida_e_nao_publicada_nao_gera_aviso():
    """Estado, configuração, índice, status, diff e backup são conhecidos: avisar
    deles a cada build ensinaria a ignorar o aviso que importa."""
    falta = falta_para_o_radar()
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / ".notebooklm.json").write_text('{"contas": []}', encoding="utf-8")
        (base / "00-DIFF-PREVISTO-VS-OFICIAL.md").write_text("# diff\n", encoding="utf-8")
        (base / "CARGO-X" / "00-DIFF-RETIFICACAO.md").write_text("# diff\n", encoding="utf-8")
        (base / "CARGO-X" / "00-INDICE.md").write_text("# índice\n", encoding="utf-8")
        # variação de índice: a regra de não republicar sempre casou por prefixo
        (base / "CARGO-X" / "00-INDICE-CARGO-X.md").write_text("# índice\n", encoding="utf-8")
        (base / "CARGO-X" / "99-Status.md.bak").write_text("x", encoding="utf-8")
        (base / "CARGO-X" / ".obsidian").mkdir()
        (base / ".logs").mkdir()
        if falta is None:
            montar_radar(base)
        r = _construir(base, Path(d) / "site")
        assert _avisos_de_arvore(r["avisos"]) == [], r["avisos"]
        # o fixture padrão, sozinho, é uma árvore inteira conhecida
        limpo = _montar_concurso(Path(d) / "LIMPO_2026")
        assert _rodar(limpo)["avisos"] == []


def test_estudo_por_pessoa_e_conhecido_e_fica_fora_do_site_e_da_barra():
    """`{CARGO}/10-ESTUDO/{PESSOA}/` é da concurso-planeja: perfil, planos e simulados
    de UMA pessoa. Até a 0.29.0 a pasta virava aviso de "fora da árvore" a cada build;
    e as caixas dos planos não podem entrar na barra do cargo, onde somariam o
    progresso de duas pessoas que estudam o mesmo cargo."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        antes = {e["nome"]: e.get("progresso_tarefas") for e in _escopos(_rodar(base))}
        pessoa = base / "CARGO-X" / "10-ESTUDO" / "PESSOA-A"
        (pessoa / "planos").mkdir(parents=True)
        (pessoa / "perfil.md").write_text(
            "---\ntipo: perfil-de-estudo\nstatus: pendente\n---\n\n# Perfil PERFIL-NAO-PUBLICAR\n\n"
            "horas_semana:: 5-10\n", encoding="utf-8")
        (pessoa / "planos" / "2026-12-07--2026-12-13.md").write_text(
            "# Plano\n\n- [x] estudar\n- [ ] revisar\n- [ ] questões\n", encoding="utf-8")
        out = Path(d) / "site"
        r = _construir(base, out)
        assert _avisos_de_arvore(r["avisos"]) == [], r["avisos"]
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        assert "PERFIL-NAO-PUBLICAR" not in todo, "o perfil da pessoa foi publicado"
        depois = {e["nome"]: e.get("progresso_tarefas") for e in _escopos(_rodar(base))}
        assert depois == antes, f"as caixas do plano da pessoa entraram na barra: {antes} → {depois}"


def test_banco_de_questoes_e_conhecido_e_fica_fora_do_site():
    """`_COMUM/11-BANCO-QUESTOES/` é da concurso-simula: um JSON por prova e o resumo
    `00-BANCO.md`. Sem a entrada na árvore, a pasta virava aviso de "fora da árvore" a
    cada build; e o resumo não vira página enquanto a de simulado não existe."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        antes = {e["nome"]: e.get("progresso_tarefas") for e in _escopos(_rodar(base))}
        banco = base / "_COMUM" / "11-BANCO-QUESTOES"
        banco.mkdir(parents=True)
        (banco / "prova-x-2023-a.json").write_text('{"tipo": "banco-de-questoes"}',
                                                   encoding="utf-8")
        (banco / "00-BANCO.md").write_text(
            "---\ntipo: banco-de-questoes\n---\n\n# Banco BANCO-NAO-PUBLICAR\n\n"
            "- [ ] uma caixa que não é progresso\n", encoding="utf-8")
        out = Path(d) / "site"
        r = _construir(base, out)
        assert _avisos_de_arvore(r["avisos"]) == [], r["avisos"]
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        assert "BANCO-NAO-PUBLICAR" not in todo, "o resumo do banco virou página"
        depois = {e["nome"]: e.get("progresso_tarefas") for e in _escopos(_rodar(base))}
        assert depois == antes, f"o banco entrou na barra: {antes} → {depois}"


# --------------------------------------------------------------------------- #
# estudo de cada pessoa — só com o `sim` dela no perfil
# --------------------------------------------------------------------------- #
from fixture_concurso import (  # noqa: E402
    DATA_DO_BUILD, concurso_com_estudo, falta_para_o_estudo,
)

ESTUDO = Path("bb_2027_previsto") / "agente-comercial" / "estudo"


def _construir_em(base: Path, out: Path, hoje: str = DATA_DO_BUILD) -> dict:
    r = subprocess.run(
        [sys.executable, str(ROOT / "site_builder.py"),
         "--concurso-dir", str(base), "--out", str(out), "--hoje", hoje],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _html_do_site(out: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))


def _trocar_escolha(perfil: Path, valor: str) -> None:
    texto = perfil.read_text(encoding="utf-8")
    texto = re.sub(r"^publicar_no_site::.*$", f"publicar_no_site:: {valor}", texto, flags=re.M)
    perfil.write_text(texto, encoding="utf-8")


def test_plano_de_varios_cargos_mostra_em_cada_cargo_so_o_dele():
    """O plano e o painel de quem estuda dois concursos são um só, na pasta da pessoa
    (concurso-planeja 0.11.0). O site de cada concurso mostra os itens daquele cargo e
    diz onde está o resto: o item do outro concurso traz links para o conteúdo de lá, e
    resolvidos aqui pelo nome do arquivo (`01-lingua-portuguesa`) abririam o mapa DESTE
    concurso."""
    if falta_para_o_estudo():
        return
    from fixture_concurso import _modulos_do_estudo
    painel, tp, _ = _modulos_do_estudo()
    import test_varios_cargos as tv                         # noqa: E402
    with tv.dois_concursos(publicar_no_site="sim") as (raiz, c, outro, pessoa):
        i, f = "2026-12-07", "2026-12-13"
        ck = tp.novo_checkin(raiz, pessoa, i, f, tv._dias(i, 7, "2h"))
        assert tp.planejar_(ck, "--aplicar")[0] == 0
        assert tp.rodar(painel, pessoa, "--hoje", DATA_DO_BUILD, "--aplicar")[0] == 0
        out = raiz / "site"
        _construir_em(c, out)
        h = (out / ESTUDO / "pessoa-a" / "index.html").read_text(encoding="utf-8")
        texto = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
        assert "junta mais de um cargo" in texto, texto[:600]
        assert "— BB · " in texto and "— OUT · " not in texto, "item do outro concurso na página"
        assert outro.name not in h, "link para a pasta do outro concurso"
        # o painel leva a seção deste cargo, não a do outro
        assert not re.search(r"<h[1-6][^>]*>[^<]*OUT · ", h), "seção do outro cargo no painel"
        assert re.search(r"<h[1-6][^>]*>[^<]*BB · ", h), "a seção deste cargo sumiu do painel"


def test_evolucao_da_pessoa_em_graficos_do_painel():
    """A seção Evolução desenha o que a planeja gravou no `00-PAINEL.json` v2, sem refazer
    conta: o tempo de cada dia do plano, a nota de cada simulado corrigido, o acerto por
    matéria e as causas. Cor só por classe (o tema pinta), números numa tabela recolhida,
    e o que não existe não aparece. Painel da v1 vira aviso, não gráfico quebrado."""
    falta = falta_para_o_estudo()
    if falta:
        _pulado("test_evolucao_da_pessoa_em_graficos_do_painel", falta)
        return
    rel = "bb_2027_previsto/agente-comercial/estudo/pessoa-a/index.html"
    with concurso_com_estudo() as e:
        dados = json.loads((e.pessoa / "00-PAINEL.json").read_text(encoding="utf-8"))
        res = json.loads(next(e.inscricao.rglob("resultado.json")).read_text(encoding="utf-8"))
        out = e.raiz / "site"
        r = _construir_em(e.c, out)
        h = (out / rel).read_text(encoding="utf-8")
        assert 'id="evolucao"' in h
        [per] = dados["periodos"]
        assert 'aria-label="Tempo por dia: planejado e feito"' in h
        for d in per["por_dia"]:
            assert f"<td>{d['data'][8:10]}/{d['data'][5:7]}</td>" in h, d
        # a nota do simulado vem do resultado, pelo JSON do painel
        pct = res["total"]["percentual"]
        assert f">{pct:g}%</text>" in h and f"<td>{pct}%</td>" in h, pct
        assert "Acerto por matéria" in h and "Causas dos erros e brancos" in h
        # um período só: o gráfico por período não aparece (os números já estão na barra)
        assert 'aria-label="Tempo por período"' not in h
        # cor nunca no SVG: só classe
        for svg in re.findall(r"<svg class=\"grafico-svg\".*?</svg>", h, re.S):
            assert not re.search(r"(fill|stroke|style)=", svg), svg[:200]
            assert not re.search(r"#[0-9a-fA-F]{3,6}\b", svg), svg[:200]
        assert h.count('<details class="grafico-numeros">') >= 3
        # por matéria: do que mais vale na prova ao que menos vale, com os pontos
        bloco = h.split('id="por-materia"')[1].split("</section>")[0]
        pontos = [float(x.replace(",", ".")) for x in re.findall(r"· ([\d.]+) pts", bloco)]
        assert pontos and pontos == sorted(pontos, reverse=True), pontos
        assert not [a for a in r["avisos"] if "versão 1" in a], r["avisos"]

        # painel da v1: aviso na página e no build, nenhum gráfico
        dados["versao"] = 1
        (e.pessoa / "00-PAINEL.json").write_text(json.dumps(dados), encoding="utf-8")
        r = _construir_em(e.c, out)
        h = (out / rel).read_text(encoding="utf-8")
        assert 'id="evolucao"' in h and "grafico-svg" not in h and "painel.py --aplicar" in h
        assert any("versão 1" in a for a in r["avisos"]), r["avisos"]

    # simulado montado e não corrigido: sem nota, sem causas — mas o tempo por dia fica
    with concurso_com_estudo(corrigir=False) as e:
        out = e.raiz / "site"
        _construir_em(e.c, out)
        h = (out / rel).read_text(encoding="utf-8")
        assert 'aria-label="Tempo por dia: planejado e feito"' in h
        assert "Nota dos simulados" not in h and "Causas dos erros" not in h


def test_versao_substituida_nao_publica_estudo():
    """Edital saiu e a oficial foi amarrada pelo `reconciliar.py`. A prevista vira registro:
    o perfil dela ainda diz `sim` (a skill nunca escreve na versão anterior), mas a página
    de estudo não sai mais por ela, porque mostraria um plano velho e passaria por cima do
    que a pessoa escolher na oficial. O build avisa."""
    falta = falta_para_o_estudo()
    if falta:
        _pulado("test_versao_substituida_nao_publica_estudo", falta)
        return
    with concurso_com_estudo() as e:
        oficial = e.c.parent / "BB_2027"
        shutil.copytree(e.c, oficial, ignore=shutil.ignore_patterns("10-ESTUDO"))
        meta = json.loads((oficial / ".meta.json").read_text(encoding="utf-8"))
        meta["modo"] = "oficial"
        meta.pop("versao", None)
        (oficial / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        rec = ROOT.parents[1] / "concurso-prep" / "scripts" / "reconciliar.py"
        r = subprocess.run([sys.executable, str(rec), "--anterior", str(e.c), "--nova", str(oficial),
                            "--aplicar", "--backup-dir", str(e.raiz / "bk")],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-1500:]
        out = e.raiz / "site"
        res = _construir_em(e.c, out)
        assert not (out / "bb_2027_previsto" / "agente-comercial" / "estudo").exists()
        assert "pessoa-a" not in _html_do_site(out).lower()
        assert any("substituída por BB_2027" in a for a in res["avisos"]), res["avisos"]
        man = json.loads((out / "bb_2027_previsto" / ".concurso.json").read_text(encoding="utf-8"))
        assert man["estudo"] == []


def test_estudo_a_um_clique_da_pagina_inicial_e_da_capa():
    """O caminho até a página da pessoa passava por início → concurso → cargo → estudo
    → pessoa. Agora o início e a capa têm o bloco `#estudo` com um card por pessoa, e
    todo o site tem o link "Estudo" no cabeçalho. Quem não publica não aparece em nada
    disso, e o botão "abrir sempre aqui" não é campo de entrada."""
    falta = falta_para_o_estudo()
    if falta:
        _pulado("test_estudo_a_um_clique_da_pagina_inicial_e_da_capa", falta)
        return
    alvo = "bb_2027_previsto/agente-comercial/estudo/pessoa-a/index.html"
    with concurso_com_estudo() as e:
        out = e.raiz / "site"
        _construir_em(e.c, out)
        inicio = (out / "index.html").read_text(encoding="utf-8")
        assert 'id="estudo"' in inicio and f'href="{alvo}"' in inicio, "o card no início"
        assert "plano em curso" in inicio
        assert '<meta name="robots" content="noindex, nofollow">' in inicio
        capa = (out / "bb_2027_previsto" / "index.html").read_text(encoding="utf-8")
        assert 'id="estudo"' in capa and 'href="agente-comercial/estudo/pessoa-a/index.html"' in capa
        materia = next((out / "bb_2027_previsto").rglob("materias/*/index.html"))
        h = materia.read_text(encoding="utf-8")
        assert re.search(r'class="topo-estudo" href="(\.\./)+index\.html#estudo"', h), \
            "o cabeçalho de qualquer página leva ao bloco"
        pessoa = (out / alvo).read_text(encoding="utf-8")
        assert f'class="lembrar-estudo" type="button" data-rota="{alvo}"' in pessoa
        for pg in (inicio, capa, pessoa):
            for proibido in ("<form", "<input", "<textarea"):
                assert proibido not in pg, proibido
        man = json.loads((out / "bb_2027_previsto" / ".concurso.json").read_text(encoding="utf-8"))
        assert [x["rota"] for x in man["estudo"]] == [alvo], man["estudo"]
        quebrados, orfas = _auditar_links(out)
        assert not quebrados, quebrados

    with concurso_com_estudo(publicar="não") as e:
        out = e.raiz / "site"
        _construir_em(e.c, out)
        todo = _html_do_site(out)
        assert 'id="estudo"' not in todo and "topo-estudo" not in todo, \
            "sem ninguém publicando, nem o bloco nem o link"
        man = json.loads((out / "bb_2027_previsto" / ".concurso.json").read_text(encoding="utf-8"))
        assert man["estudo"] == []


def test_md2html_comentario_embed_de_imagem_e_ancora_do_resolvedor():
    """O plano da planeja fecha cada item com `<!-- plano:ID -->`, que o Obsidian esconde
    e o site mostrava como texto. O embed de imagem só vira `<img>` onde a página pede
    (o caderno do simulado). E o resolvedor que já devolve a âncora (o tópico `#tN`)
    não ganha o slug do cabeçalho por cima."""
    def r(alvo, ancora=""):
        return "rec/q1.png" if alvo.endswith(".png") else ("m.html#t3" if ancora else "d.html")
    h = md2html.converter("- [ ] **Estudo** · 1 h — x <!-- plano:2026-12-28.1 -->\n",
                          wikilink_resolver=r)
    assert "plano:2026" not in h and "&lt;!--" not in h, h
    # o comentário CITADO em código inline é texto, não comentário: a nota de temas da
    # planeja explica "não apague a linha `<!-- tema:… -->`" e o site mostrava `` vazio
    h = md2html.converter("não apague a linha `<!-- tema:… -->` abaixo\n")
    assert "<code>&lt;!-- tema:… --&gt;</code>" in h, h
    assert md2html.converter("![[a/recortes/q1.png]]\n", wikilink_resolver=r).count("<img") == 0
    h = md2html.converter("![[a/recortes/q1.png]]\n", wikilink_resolver=r, embutir_imagens=True)
    assert '<img src="rec/q1.png" alt="q1.png" loading="lazy">' in h, h
    h = md2html.converter("[[mapa#3. Segurança 🔴|tópico]]\n", wikilink_resolver=r)
    assert '<a href="m.html#t3">tópico</a>' in h, h


def test_topico_do_mapa_e_alcancado_pelo_caminho_e_pelo_numero():
    """O mapa é registrado pelo caminho, nunca pelo nome (`01-lingua-portuguesa` se
    repete entre versões), e o cabeçalho numerado vira o id do tópico na aba Plano."""
    rotas = sb.Rotas()
    rotas.registrar_mapa("c/comum/materias/lp/index.html",
                         "BB/_COMUM/03-MAPAS-COMUNS/01-lingua-portuguesa.md")
    res = rotas.resolvedor("c/cargo/estudo/pessoa-a/index.html")
    alvo = "30_AREAS/CONCURSOS/BB/_COMUM/03-MAPAS-COMUNS/01-lingua-portuguesa"
    assert res(alvo, "2. Crase 🔴") == "../../../comum/materias/lp/index.html#t2"
    assert res(alvo, "Padrão da banca") == "../../../comum/materias/lp/index.html"
    assert res("01-lingua-portuguesa", "2. Crase") is None, "pelo nome, não"


def test_link_para_baralho_sem_cartao_cai_na_pagina_e_nao_em_ancora_inexistente():
    """O wikilink do baralho ia para `#flashcards` mesmo sem quiz na página — o quiz só
    sai com cartão legível, e a âncora ficava sem alvo."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (dir_aprof_crase(base) / f"flashcards-{NOME_BASE_CRASE}.md").write_text(
            "---\ntipo: flashcards\n---\n#flashcards\n\nsem cartão nenhum\n", encoding="utf-8")
        md = dir_aprof_crase(base) / f"{NOME_BASE_CRASE}.md"
        md.write_text(md.read_text(encoding="utf-8")
                      + f"\nVer [[flashcards-{NOME_BASE_CRASE}]].\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        quebrados, _ = _auditar_links(out)
        assert not quebrados, quebrados


def test_estudo_so_vai_ao_site_com_o_sim_escrito_no_perfil():
    """O site da casa abre sem senha: sem `publicar_no_site:: sim`, nada da pessoa vai
    para lá, e o hub do cargo nem menciona o estudo. A resposta fora de sim/não fica de
    fora com um aviso no JSON (não só no stderr)."""
    falta = falta_para_o_estudo()
    if falta:
        _pulado("test_estudo_so_vai_ao_site_com_o_sim_escrito_no_perfil", falta)
        return
    with concurso_com_estudo(publicar=None) as e:
        perfil = e.pessoa / "perfil.md"
        for valor, aviso in (("", False), ("não", False), ("talvez", True), ("sim", False)):
            _trocar_escolha(perfil, valor)
            out = e.raiz / f"site-{valor or 'vazio'}"
            r = _construir_em(e.c, out)
            avisos = [a for a in r["avisos"] if "publicar_no_site" in a]
            todo = _html_do_site(out)
            if valor == "sim":
                assert (out / ESTUDO / "pessoa-a" / "index.html").is_file()
                assert "Estudo de cada pessoa" in todo and not avisos, avisos
                continue
            assert not (out / ESTUDO).exists(), f"{valor!r}: a pasta de estudo foi publicada"
            assert "Estudo de cada pessoa" not in todo, f"{valor!r}: o hub cita o estudo"
            assert "Plano de estudo" not in todo and "SIM-01" not in todo
            assert bool(avisos) == aviso, (valor, r["avisos"])
            if aviso:
                assert "talvez" in avisos[0] and "PESSOA-A" in avisos[0], avisos


def test_pagina_da_pessoa_com_plano_painel_e_simulado_corrigido():
    """Plano do período (com o que a planeja deu como feito, pela caixa OU pela
    mensagem), simulados, barras por matéria e painel. Os links do plano e dos tópicos
    a rever vão para o tópico na aba Plano; nada tem campo de entrada; o perfil e os
    check-ins não chegam ao site; e a barra da pessoa não muda a do cargo."""
    falta = falta_para_o_estudo()
    if falta:
        _pulado("test_pagina_da_pessoa_com_plano_painel_e_simulado_corrigido", falta)
        return
    with concurso_com_estudo() as e:
        out = e.raiz / "site"
        r = _construir_em(e.c, out)
        assert not [a for a in r["avisos"] if "10-ESTUDO" in a], r["avisos"]
        pessoa = out / ESTUDO / "pessoa-a"
        paginas = [out / ESTUDO / "index.html", pessoa / "index.html"] + [
            pessoa / "sim-01" / d / "index.html" for d in ("resultado", "caderno", "folha")]
        for pg in paginas:
            assert pg.is_file(), pg
        quebrados, orfas = _auditar_links(out)
        assert not quebrados and not orfas, (quebrados, orfas)

        h = (pessoa / "index.html").read_text(encoding="utf-8")
        assert re.search(r'href="[^"]*materias/[^"]+/index\.html#t\d+"', h), \
            "o plano leva ao tópico na aba Plano da matéria"
        assert "plano:2026-12-07" not in h, "o comentário do item não aparece"
        # a caixa marcada no Obsidian e a dada como feita no check-in: as duas contam
        plano = h[h.index('id="plano"'):h.index('id="simulados"')]
        assert plano.count('class="tarefa feito"') == 2, plano.count('class="tarefa feito"')
        conta = re.search(r'Plano de 07/12 a 13/12</span><span class="medidor-conta">(\d+)/(\d+)', h)
        assert conta and conta.group(1) == "2" and int(conta.group(2)) == len(e.itens), conta
        assert 'unidades estudadas' in h and "Painel" in h
        assert "passaria" in h or "não passaria" in h, "a situação do simulado corrigido"

        res = (pessoa / "sim-01" / "resultado" / "index.html").read_text(encoding="utf-8")
        assert re.search(r'href="[^"]*materias/lingua-portuguesa/index\.html#t2"', res), \
            "o tópico a rever leva ao tópico no site"

        hub = (out / "bb_2027_previsto" / "agente-comercial" / "index.html").read_text(encoding="utf-8")
        assert 'href="estudo/index.html"' in hub

        # o card do índice: o período fica só no rótulo da barra (antes vinha duas vezes,
        # "plano de 07/12 a 13/12" e, logo abaixo, o mesmo em caixa alta)
        ind = (out / ESTUDO / "index.html").read_text(encoding="utf-8")
        visivel = re.sub(r"<[^>]+>", " ", ind).lower()      # sem tags nem aria-label
        assert visivel.count("de 07/12 a 13/12") == 1, visivel.count("de 07/12 a 13/12")
        assert "plano em curso" in ind
        out2 = e.raiz / "site-antes"
        _construir_em(e.c, out2, hoje="2026-12-01")
        assert "plano começa em 07/12" in (out2 / ESTUDO / "index.html").read_text(encoding="utf-8")

        todo = _html_do_site(out)
        for pg in paginas:
            t = pg.read_text(encoding="utf-8")
            assert '<meta name="robots" content="noindex, nofollow">' in t, pg
            for proibido in ("<form", "<input", "fetch(", "<textarea"):
                assert proibido not in t, f"{pg}: {proibido}"
        for pessoal in ("trabalho seg a sex", "varejo", "Check-in"):
            assert pessoal not in todo, f"do perfil ou do check-in: {pessoal!r}"
        jsons = [p.name for p in out.rglob("*.json") if p.name != ".concurso.json"]
        assert not jsons, f"JSON da pessoa ou da simula no site: {jsons}"

        recortes = sorted((e.inscricao / "simulados" / "SIM-01" / "recortes").glob("*.png"))
        cad = (pessoa / "sim-01" / "caderno" / "index.html").read_text(encoding="utf-8")
        for png in recortes:
            assert (pessoa / "sim-01" / "recortes" / png.name).is_file(), png.name
            assert f'<img src="../recortes/{png.name}"' in cad, png.name
        if not recortes:
            _pulado("recortes do caderno", "sem poppler: o simulado saiu sem recorte")

        # a barra do cargo é a mesma sem a pasta de estudo
        antes = {x["nome"]: x.get("progresso_tarefas") for x in _escopos(_rodar(e.c))}
        estudo = e.c / "AGENTE-COMERCIAL" / "10-ESTUDO"
        estudo.rename(e.raiz / "10-ESTUDO-fora")
        try:
            sem = {x["nome"]: x.get("progresso_tarefas") for x in _escopos(_rodar(e.c))}
        finally:
            (e.raiz / "10-ESTUDO-fora").rename(estudo)
        assert antes == sem, f"o estudo da pessoa entrou na barra do cargo: {sem} → {antes}"


def test_gabarito_nunca_chega_ao_site():
    """O simulado montado e não corrigido vai para o site (caderno e folha, para abrir
    ou imprimir); o gabarito não. Ele mora no banco de questões, que o site não lê, e
    nenhum JSON — do banco ou da pasta da pessoa — é copiado. Um marcador posto no
    gabarito de todas as questões do banco não pode aparecer em arquivo nenhum do site."""
    falta = falta_para_o_estudo()
    if falta:
        _pulado("test_gabarito_nunca_chega_ao_site", falta)
        return
    with concurso_com_estudo(corrigir=False, banco=True) as e:
        banco = e.c / "_COMUM" / "11-BANCO-QUESTOES"
        provas = sorted(banco.glob("*.json"))
        assert provas, "o fixture traz o banco da simula"
        for arq in provas:
            d = json.loads(arq.read_text(encoding="utf-8"))
            for q in d["questoes"]:
                q["gabarito"] = "MARCADOR-DO-GABARITO"
            arq.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        out = e.raiz / "site"
        _construir_em(e.c, out)
        pessoa = out / ESTUDO / "pessoa-a"
        assert (pessoa / "sim-01" / "caderno" / "index.html").is_file()
        assert (pessoa / "sim-01" / "folha" / "index.html").is_file()
        assert not (pessoa / "sim-01" / "resultado").exists()
        assert "ainda não corrigido" in (pessoa / "index.html").read_text(encoding="utf-8")
        for arq in out.rglob("*"):
            if arq.is_file():
                assert b"MARCADOR-DO-GABARITO" not in arq.read_bytes(), arq
        assert not [p for p in out.rglob("*") if "banco" in p.name.lower()]


def test_pasta_da_raiz_sem_nada_reconhecido_vira_um_aviso_so():
    """Na raiz toda pasta é candidata a escopo; a que não tem seção nem matéria
    era descartada calada. Um aviso pela pasta — não um por filho dela."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "ANOTACOES" / "sub").mkdir(parents=True)
        (base / "ANOTACOES" / "a.md").write_text("# a\n", encoding="utf-8")
        (base / "ANOTACOES" / "sub" / "b.md").write_text("# b\n", encoding="utf-8")
        (base / "CARGO-VAZIO").mkdir()               # vazia: nada a dizer
        (base / "leia-me.txt").write_text("x", encoding="utf-8")
        avisos = _avisos_de_arvore(_rodar(base)["avisos"])
        assert [a.split(":")[0] for a in avisos] == ["ANOTACOES/", "leia-me.txt"], avisos


def test_layout_achatado_nao_e_pasta_desconhecida():
    """Matéria solta na raiz (o `_GERAL`) e matéria em pasta de layout anterior
    dentro do cargo são publicadas como matéria — não são 'fora da árvore'."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "TESTE_2026"
        for raiz in (base / "portugues", base / "CARGO-X" / "direito"):
            p = raiz / "assuntos" / "crase" / "padrao--pestana"
            p.mkdir(parents=True)
            (p / "crase--padrao--pestana--TESTE_2026.md").write_text(
                '---\ntitle: "Crase"\naprofundamento: "padrao--pestana"\n'
                'nivel: padrao\nfontes: "Pestana"\nstatus: revisar\n---\nResumo.\n',
                encoding="utf-8")
        m = sc.coletar_concurso(base)
        assert _avisos_de_arvore(m["avisos"]) == [], m["avisos"]


def test_secoes_e_derivada_da_arvore():
    """Um lugar só: `SECOES` sai da `ARVORE`. Seção publicada sem entrada na
    árvore (ou o contrário) é a tabela voltando a morar em dois lugares."""
    de_escopo = [e for e in sc.ARVORE if e.onde == "escopo"]
    com_secao = {sc._chave_da_entrada(e.nome) for e in de_escopo if e.secao}
    assert set(sc.SECOES) == com_secao
    for e in sc.ARVORE:
        assert e.onde in ("concurso", "escopo"), e
        assert e.dona and e.porque, f"{e.nome}: toda entrada diz quem escreve e por quê"
        assert not e.secao or e.publicada, f"{e.nome}: seção é sempre publicada"
    nomes = [(e.onde, e.nome.lower()) for e in sc.ARVORE]
    assert len(nomes) == len(set(nomes)), "entrada repetida na ARVORE"
    assert sc.SECOES["09-RADAR"][:3] == ("09", "Radar", "radar")
    slugs = [s[2] for s in sc.SECOES.values() if s[4] not in ("mapas",)]
    assert len(slugs) == len(set(slugs)), f"duas seções com a mesma rota: {slugs}"


def _tabela_do_contrato(marcador: str) -> list[dict]:
    """As linhas da tabela que vem logo depois de `<!-- arvore:<marcador> -->`."""
    txt = CONTRATO.read_text(encoding="utf-8")
    assert f"<!-- arvore:{marcador} -->" in txt, f"marcador arvore:{marcador} sumiu do contrato"
    bloco = txt.split(f"<!-- arvore:{marcador} -->", 1)[1].lstrip("\n")
    linhas = []
    for linha in bloco.split("\n"):
        if not linha.startswith("|"):
            break
        cels = [c.strip() for c in linha.strip().strip("|").split("|")]
        if set(cels[0]) <= set("-: ") or cels[0].lower().startswith("caminho"):
            continue
        nome = re.match(r"`([^`]+)`", cels[0])
        assert nome, f"primeira coluna sem nome entre crases: {linha}"
        assert re.match(r"\*\*(sim|não)\*\*", cels[3]), \
            f"coluna 'No site' tem de começar com **sim** ou **não**: {linha}"
        linhas.append({"nome": nome.group(1), "dona": cels[1].strip("`"),
                       "publicada": cels[3].startswith("**sim**"), "site": cels[3]})
    return linhas


def test_tabela_do_contrato_e_a_arvore_do_codigo():
    """A documentação não deriva do código: toda pasta de primeiro nível citada na
    tabela do contrato existe na `ARVORE`, e vice-versa — com a mesma dona, o
    mesmo sim/não e, quando é seção, o rótulo que o site mostra."""
    if not CONTRATO.exists():
        return _pulado("test_tabela_do_contrato_e_a_arvore_do_codigo",
                       "skill instalada fora do repositório: não há docs/CONTRATO-DE-DADOS.md")
    for onde in ("concurso", "escopo"):
        tabela = {l["nome"]: l for l in _tabela_do_contrato(onde)}
        arvore = {e.nome: e for e in sc.ARVORE if e.onde == onde}
        assert set(tabela) == set(arvore), (
            f"[{onde}] só no contrato: {sorted(set(tabela) - set(arvore))} · "
            f"só no código: {sorted(set(arvore) - set(tabela))}")
        for nome, e in arvore.items():
            linha = tabela[nome]
            assert linha["publicada"] == e.publicada, f"{nome}: sim/não diverge do código"
            assert linha["dona"] == e.dona, f"{nome}: dona {linha['dona']!r} ≠ {e.dona!r}"
            if e.secao and e.secao[4] in ("documentos", "radar"):
                assert f"**{e.secao[1]}**" in linha["site"], \
                    f"{nome}: o contrato não nomeia a seção {e.secao[1]!r}"


def test_backups_sao_contados_no_json_do_build():
    """O site já ignorava os backups; agora diz quantos são e quanto pesam, nas
    quatro formas que as skills produzem — e nada além disso."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        zero = _construir(base, Path(d) / "antes")
        assert zero["backups_no_conteudo"] == {"arquivos": 0, "bytes": 0}
        aprof = dir_aprof_crase(base)
        casos = {
            base / "_COMUM" / "04-MATERIAIS" / "livros-recomendados.md.bak": b"12345",
            base / "_COMUM" / "04-MATERIAIS" / "livros-recomendados.md.2.bak": b"123",
            aprof / "_fonte-notebooklm.bak.md": b"1234567",
            aprof / "_fonte-notebooklm.2.bak.md": b"12",
            base / "_COMUM" / "01-EDITAL" / "edital-original.pdf.bak": b"1",
        }
        for arq, conteudo in casos.items():
            arq.write_bytes(conteudo)
        (base / "_COMUM" / "04-MATERIAIS" / "embake.md").write_text("# não é backup\n",
                                                                     encoding="utf-8")
        out = Path(d) / "site"
        r = _construir(base, out)
        assert r["backups_no_conteudo"] == {"arquivos": 5, "bytes": 18}, r["backups_no_conteudo"]
        assert _rodar(base)["backups_no_conteudo"] == {"arquivos": 5, "bytes": 18}
        publicados = [p.name for p in out.rglob("*") if ".bak" in p.name]
        assert not publicados, f"backup publicado: {publicados}"
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        assert ".bak" not in todo, "backup citado numa página"
        assert _avisos_de_arvore(r["avisos"]) == []


def test_backup_bak_md_numa_secao_nao_vira_pagina():
    """`x.bak.md` é um `.md`: olhando só a extensão ele virava documento da seção
    (e, num mapa, uma matéria a mais)."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        (base / "_COMUM" / "01-EDITAL" / "edital-resumo.bak.md").write_text(
            "# Resumo antigo\n\nBACKUP-NAO-PUBLICAR\n", encoding="utf-8")
        (base / "CARGO-X" / "03-MAPAS-MATERIAS" / "01-portugues.bak.md").write_text(
            "---\nmateria: Backup\n---\n# Backup\n\n## 1. Tópico\n", encoding="utf-8")
        m = _rodar(base)
        docs = [doc["arquivo"] for e in _escopos(m) for s in e["secoes"]
                for doc in s["documentos"]]
        assert "edital-resumo.bak.md" not in docs, docs
        assert not [mat["slug"] for mat in _materias(m) if "bak" in mat["slug"]]
        out = Path(d) / "site"
        _construir(base, out)
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        assert "BACKUP-NAO-PUBLICAR" not in todo


def test_json_de_trabalho_e_pasta_oculta_nao_viram_anexo():
    """JSON numa seção é dado de trabalho (base composta, `.parsed.json`, estado),
    nunca conteúdo — e o que está sob pasta oculta da seção também não."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        edital = base / "_COMUM" / "01-EDITAL"
        (edital / "certos.json").write_text("{}", encoding="utf-8")
        (edital / "documentos-oficiais").mkdir()
        (edital / "documentos-oficiais" / "contrato.pdf").write_bytes(b"%PDF-1.4 c")
        (edital / "documentos-oficiais" / "contrato.parsed.json").write_text("{}", encoding="utf-8")
        (edital / ".trabalho").mkdir()
        (edital / ".trabalho" / "rascunho.pdf").write_bytes(b"%PDF-1.4 r")
        (edital / ".trabalho" / "rascunho.md").write_text("# OCULTO-NAO-PUBLICAR\n",
                                                           encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        assert not list(out.rglob("*.json")) or \
            [p.name for p in out.rglob("*.json")] == [".concurso.json"], \
            [p.name for p in out.rglob("*.json")]
        assert not list(out.rglob("rascunho*")), "arquivo de pasta oculta publicado"
        assert (out / "teste_2026" / "comum" / "edital" / "arquivos"
                / "documentos-oficiais" / "contrato.pdf").exists()
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        assert "OCULTO-NAO-PUBLICAR" not in todo and "certos.json" not in todo
        assert "parsed.json" not in todo


# --------------------------------------------------------------------------- #
# subpastas de seção: anexos agrupados e homônimos sem colisão
# --------------------------------------------------------------------------- #
def test_anexos_de_subpasta_saem_agrupados_e_homonimos_nao_colidem():
    """`01-EDITAL/edital-original.pdf` e
    `01-EDITAL/documentos-oficiais/edital-original.pdf` são dois arquivos. A cópia
    já os separava pela subpasta; a página não: a lista era uma só e mostrava
    apenas o nome, então saíam duas linhas idênticas — e um wikilink que DIZ a
    subpasta caía no primeiro registrado."""
    falta = falta_para_a_base_composta()
    if falta:
        return _pulado("test_anexos_de_subpasta_saem_agrupados_e_homonimos_nao_colidem", falta)
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        montar_base_composta(base)
        (base / "_COMUM" / "01-EDITAL" / "edital-resumo.md").write_text(
            "---\ntipo: documentacao\n---\n# Resumo do edital\n\n"
            "- raiz: [[_COMUM/01-EDITAL/edital-original.pdf|o da raiz]]\n"
            "- oficial: [[_COMUM/01-EDITAL/documentos-oficiais/edital-original.pdf|o oficial]]\n"
            "- absoluto: [[30_AREAS/CARREIRA/CONCURSOS/TESTE_2026/_COMUM/01-EDITAL/"
            "documentos-oficiais/edital-original.pdf|pelo caminho do vault]]\n"
            "- nu: [[termo-de-referencia.pdf|só o nome]]\n", encoding="utf-8")
        out = Path(d) / "site"
        _construir(base, out)
        sec = out / "teste_2026" / "comum" / "edital"

        # os dois arquivos existem, cada um com o seu conteúdo
        raiz = sec / "arquivos" / "edital-original.pdf"
        oficial = sec / "arquivos" / "documentos-oficiais" / "edital-original.pdf"
        assert raiz.read_bytes() == b"%PDF-1.4 x"
        assert oficial.read_bytes() == b"%PDF-1.4 OFICIAL da subpasta"

        # o wikilink com caminho vai ao arquivo que ele nomeia — era aqui a colisão:
        # o índice é por basename, e o da subpasta resolvia para o da raiz
        r = (sec / "edital-resumo" / "index.html").read_text(encoding="utf-8")
        alvo = {rot: href for href, rot in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>([^<]+)</a>', r)}
        assert alvo["o da raiz"] == "../arquivos/edital-original.pdf", alvo
        assert alvo["o oficial"] == "../arquivos/documentos-oficiais/edital-original.pdf", \
            f"o wikilink para o PDF da subpasta caiu no homônimo da raiz: {alvo['o oficial']}"
        assert alvo["pelo caminho do vault"] == alvo["o oficial"], alvo
        assert alvo["só o nome"] == "../arquivos/documentos-oficiais/termo-de-referencia.pdf"

        # a página separa os grupos e dá nome ao da subpasta
        h = (sec / "index.html").read_text(encoding="utf-8")
        grupo = re.search(r'<h3 class="grupo-anexos" data-subpasta="documentos-oficiais">'
                          r'Documentos oficiais<span class="meta">2 · [^<]+</span></h3>', h)
        assert grupo, "os anexos da subpasta não ganharam grupo com rótulo"
        antes, depois = h[:grupo.start()], h[grupo.end():]
        assert 'href="arquivos/edital-original.pdf"' in antes
        assert 'href="arquivos/documentos-oficiais/edital-original.pdf"' in depois
        assert 'href="arquivos/documentos-oficiais/termo-de-referencia.pdf"' in depois
        assert h.count("⤓ Baixar") == 3, "raiz + 2 da subpasta, e nenhum JSON"
        quebrados, orfas = _auditar_links(out)
        assert not quebrados and not orfas, (quebrados, orfas)


def test_documentos_homonimos_em_subpastas_nao_se_sobrepoem():
    """A rota do documento é `{seção}/{slug}/`, sem a subpasta: dois `.md` de mesmo
    nome caíam na MESMA rota e a página de um sobrescrevia a do outro."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        hist = base / "_COMUM" / "05-HISTORICO-CONCURSO"
        for sub, marca in (("provas-anteriores", "CONTEUDO-DAS-PROVAS"),
                           ("editais-anteriores", "CONTEUDO-DOS-EDITAIS")):
            (hist / sub).mkdir(exist_ok=True)
            # a marca fica no corpo, fora do primeiro parágrafo — que o índice da
            # seção exibe como resumo, e esconderia a página sobrescrita
            (hist / sub / "2019.md").write_text(
                f"# Ano 2019\n\nIntrodução.\n\n## Detalhe\n\n{marca}\n", encoding="utf-8")
        # a prova, antes de qualquer chave do modelo: as duas páginas existem
        antes = Path(d) / "site-antes"
        _construir(base, antes)
        publicado = "\n".join(p.read_text(encoding="utf-8") for p in
                              (antes / "teste_2026" / "comum" / "historico").rglob("index.html"))
        for marca in ("CONTEUDO-DAS-PROVAS", "CONTEUDO-DOS-EDITAIS"):
            assert marca in publicado, f"um dos dois `2019.md` sobrescreveu o outro: falta {marca}"
        m = _rodar(base)
        sec = next(s for e in _escopos(m) for s in e["secoes"] if s["slug"] == "historico")
        doc = {x["subpasta"]: x for x in sec["documentos"] if x["arquivo"] == "2019.md"}
        assert len(doc) == 2 and doc["editais-anteriores"]["slug"] != doc["provas-anteriores"]["slug"]
        assert doc["provas-anteriores"]["grupo"] == "Provas anteriores"
        slugs = [x["slug"] for x in sec["documentos"]]
        assert len(slugs) == len(set(slugs)), slugs

        out = Path(d) / "site"
        _construir(base, out)
        pag = out / "teste_2026" / "comum" / "historico"
        textos = {x["subpasta"]: (pag / x["slug"] / "index.html").read_text(encoding="utf-8")
                  for x in doc.values()}
        assert "CONTEUDO-DAS-PROVAS" in textos["provas-anteriores"]
        assert "CONTEUDO-DOS-EDITAIS" in textos["editais-anteriores"]
        # e o índice da seção diz de onde cada um veio
        h = (pag / "index.html").read_text(encoding="utf-8")
        assert "Provas anteriores" in h and "Editais anteriores" in h
        quebrados, orfas = _auditar_links(out)
        assert not quebrados and not orfas, (quebrados, orfas)


def test_slug_de_documento_da_raiz_da_secao_nao_muda():
    """As URLs que já existem ficam: quem está na raiz da seção guarda o slug limpo;
    só o homônimo da subpasta leva o nome dela."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        mat = base / "_COMUM" / "04-MATERIAIS"
        (mat / "leis-baixadas" / "livros-recomendados.md").write_text(
            "# Homônimo da subpasta\n", encoding="utf-8")
        m = _rodar(base)
        sec = next(s for e in _escopos(m) for s in e["secoes"]
                   if e["tipo"] == "comum" and s["slug"] == "materiais")
        por_sub = {x["subpasta"]: x["slug"] for x in sec["documentos"]
                   if x["arquivo"] == "livros-recomendados.md"}
        assert por_sub == {"": "livros-recomendados",
                           "leis-baixadas": "leis-baixadas-livros-recomendados"}, por_sub


# --------------------------------------------------------------------------- #
# base composta (concurso inaugural) e radar: pastas escritas por outras skills
# --------------------------------------------------------------------------- #
def test_base_composta_publica_o_dossie_e_os_pdfs_nunca_os_json():
    """A árvore do concurso inaugural, gerada pelo `compor_base.py` e pelo template
    reais: o dossiê vira documento, os PDFs de `documentos-oficiais/` e de
    `editais-de-referencia/` viram anexo da seção — e a base composta, o
    `certos.json` e os `.parsed.json` ficam no vault."""
    falta = falta_para_a_base_composta()
    if falta:
        return _pulado("test_base_composta_publica_o_dossie_e_os_pdfs_nunca_os_json", falta)
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        composta = montar_base_composta(base)
        assert composta["base_previsao"] == "composta", "o fixture é a saída do compor_base"
        edital = base / "_COMUM" / "01-EDITAL"
        refs = base / "_COMUM" / "05-HISTORICO-CONCURSO" / "editais-de-referencia"
        assert (edital / "base-composta.json").exists()
        assert len(list(refs.glob("*.parsed.json"))) == 2

        out = Path(d) / "site"
        r = _construir(base, out)
        comum = out / "teste_2026" / "comum"
        dossie = (comum / "edital" / "dossie-evidencias" / "index.html").read_text(encoding="utf-8")
        assert "Dossiê de evidências" in dossie and "{{" not in dossie
        for pdf in refs.glob("*.pdf"):
            assert (comum / "historico" / "arquivos" / "editais-de-referencia"
                    / pdf.name).exists(), pdf.name
        hist = (comum / "historico" / "index.html").read_text(encoding="utf-8")
        assert 'data-subpasta="editais-de-referencia">Editais de referência' in hist
        assert 'data-subpasta="provas-anteriores">Provas anteriores' in hist

        json_publicados = sorted(p.name for p in out.rglob("*.json"))
        assert json_publicados == [".concurso.json"], json_publicados
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        for nome in ("base-composta.json", "certos.json", ".parsed.json"):
            assert nome not in todo, f"{nome} citado numa página"
        m = _rodar(base)
        anexos = [a["arquivo"] for e in _escopos(m) for s in e["secoes"] for a in s["anexos"]]
        assert not [a for a in anexos if a.endswith(".json")], anexos
        assert _avisos_de_arvore(r["avisos"]) == [], r["avisos"]
        assert m["descartados_placeholder"] == [], "o dossiê preenchido não é arcabouço"
        quebrados, orfas = _auditar_links(out)
        assert not quebrados and not orfas, (quebrados, orfas)


def test_radar_vira_secao_com_linha_do_tempo_e_itens():
    """`_COMUM/09-RADAR/` (escrito pelo `radar_gravar.py` real) não era seção: a
    pasta inteira ficava fora do site, calada. Vira a seção Radar — os itens lidos
    do frontmatter, do mais novo para o mais antigo, e a linha do tempo a um clique
    —, e nem a configuração nem o estado saem do vault."""
    falta = falta_para_o_radar()
    if falta:
        return _pulado("test_radar_vira_secao_com_linha_do_tempo_e_itens", falta)
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        gravado = montar_radar(base)
        notas = [Path(n).stem for n in gravado["notas_criadas"]]
        assert len(notas) >= 2 and gravado["criticos"], "o fixture precisa de item crítico"
        radar = base / "_COMUM" / "09-RADAR"
        for interno in ("radar.json", ".radar-estado.json", ".radar-ultimo-resultado.json",
                        ".radar-classificado.json"):
            assert (radar / interno).exists(), f"o gravador real não deixou {interno}"

        m = _rodar(base)
        comum = next(e for e in _escopos(m) if e["tipo"] == "comum")
        sec = next(s for s in comum["secoes"] if s["slug"] == "radar")
        assert (sec["ordinal"], sec["rotulo"], sec["registro"], sec["modo"]) == \
            ("09", "Radar", "consulta", "radar")
        assert sec["anexos"] == [], sec["anexos"]
        itens = [x for x in sec["documentos"] if x.get("radar")]
        assert sorted(Path(x["arquivo"]).stem for x in itens) == sorted(notas)
        critico = next(x for x in itens if x["radar"]["critico"])
        assert critico["radar"]["classe"] == "edital" and critico["radar"]["relevancia"] == "alta"
        assert critico["radar"]["confirmado"] is False
        assert critico["radar"]["url"].startswith("https://")
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", critico["radar"]["data"])
        assert [x["arquivo"] for x in sec["documentos"] if not x.get("radar")] == \
            ["00-LINHA-DO-TEMPO.md"]

        out = Path(d) / "site"
        r = _construir(base, out)
        pag = out / "teste_2026" / "comum" / "radar"
        h = (pag / "index.html").read_text(encoding="utf-8")
        assert "<h1>Radar</h1>" in h
        linhas = re.findall(r'<li class="item-radar[^"]*">.*?</li>', h, re.S)
        assert len(linhas) == len(itens)
        datas = [re.search(r'radar-data">(\d\d)/(\d\d)/(\d{4})<', l).groups()[::-1] for l in linhas]
        assert datas == sorted(datas, reverse=True), f"itens fora de ordem: {datas}"
        do_critico = next(l for l in linhas if "item-radar critico" in l)
        assert ">crítico<" in do_critico and ">edital<" in do_critico
        assert "não confirmado em fonte oficial" in do_critico
        fonte = re.search(r'<a href="(https://[^"]+)"[^>]*>', do_critico)
        assert fonte and 'target="_blank"' in fonte.group(0) \
            and 'rel="noopener noreferrer"' in fonte.group(0)
        # cada item e a linha do tempo têm página; a linha do tempo NÃO é embutida
        for x in sec["documentos"]:
            assert (pag / x["slug"] / "index.html").exists(), x["slug"]
        assert '<a class="botao" href="linha-do-tempo/index.html">Linha do tempo completa</a>' in h
        assert "## Registros" not in h and "Uma linha por notícia" not in h
        assert "relevância média" in h and "relevância media" not in h
        # a nota abre com um callout do Obsidian: o marcador não vaza para a página
        nota = (pag / critico["slug"] / "index.html").read_text(encoding="utf-8")
        assert "[!" not in nota and 'class="callout callout-warning"' in nota
        # da linha do tempo chega-se à nota de cada item (wikilink com caminho)
        lt = (pag / "linha-do-tempo" / "index.html").read_text(encoding="utf-8")
        for x in itens:
            assert f'href="../{x["slug"]}/index.html"' in lt, x["slug"]
        assert "wikilink-morto" not in lt, "wikilink da linha do tempo sem destino"
        # o hub do comum leva à seção
        hub = (out / "teste_2026" / "comum" / "index.html").read_text(encoding="utf-8")
        assert 'href="radar/index.html"' in hub

        # configuração e estado nunca saem do vault
        nomes = [p.name for p in out.rglob("*")]
        assert not [n for n in nomes if "radar" in n and n.endswith(".json")], nomes
        todo = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
        for interno in ("radar.json", "radar-estado", "radar-classificado", "file://"):
            assert interno not in todo, f"{interno} vazou para uma página"
        assert _avisos_de_arvore(r["avisos"]) == [], r["avisos"]
        quebrados, orfas = _auditar_links(out)
        assert not quebrados and not orfas, (quebrados, orfas)


def test_callout_do_obsidian_nao_vaza_o_marcador():
    """`> [!warning] Título` é sintaxe do Obsidian. O conversor a tratava como texto
    e a página exibia `[!warning]` — no topo de toda nota do radar, que abre assim."""
    h = md2html.converter("> [!warning] edital · relevância alta\n> Fonte: gran\n")
    assert "[!" not in h, h
    assert '<blockquote class="callout callout-warning">edital · relevância alta<br>Fonte: gran' in h
    # sem título, some só o marcador; e citação comum segue como era
    assert md2html.converter("> [!info]\n> Corpo.\n").strip() == \
        '<blockquote class="callout callout-info">Corpo.</blockquote>'
    assert md2html.converter("> Citação [comum].\n").strip() == \
        "<blockquote>Citação [comum].</blockquote>"
    css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
    assert "blockquote.callout-warning" in css


def test_radar_so_com_configuracao_nao_vira_secao():
    """Radar configurado e ainda sem notícia: a pasta tem `radar.json` e estado,
    nada publicável. Sem seção vazia, e sem aviso — a pasta é conhecida."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        radar = base / "_COMUM" / "09-RADAR"
        radar.mkdir()
        (radar / "radar.json").write_text('{"concurso": "TESTE_2026"}', encoding="utf-8")
        (radar / ".radar-estado.json").write_text("{}", encoding="utf-8")
        m = _rodar(base)
        assert not [s for e in _escopos(m) for s in e["secoes"] if s["slug"] == "radar"]
        assert m["avisos"] == []
        out = Path(d) / "site"
        _construir(base, out)
        assert not (out / "teste_2026" / "comum" / "radar").exists()


def test_item_do_radar_le_o_frontmatter_e_nao_confia_no_endereco():
    """O título é string JSON (manchete tem aspas dentro) e o endereço da fonte
    vira `href`: só passa se for http(s) — o frontmatter também se edita à mão."""
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        itens = base / "_COMUM" / "09-RADAR" / "itens"
        itens.mkdir(parents=True)
        cabeca = ('---\ntitle: "Banca diz \\"sem previsão\\" para o edital"\n'
                  'tipo: noticia-concurso\nconcurso: TESTE_2026\nclasse: {classe}\n'
                  'relevancia: {rel}\norigem: oficial\nconfirmado_em_fonte_oficial: true\n'
                  'fonte: govbr\nurl: "{url}"\npublicado_em: 2026-11-30T10:00:00-03:00\n'
                  'data: 2026-12-01\n---\n\n# t\n\n## Resumo\n\nTexto do resumo.\n')
        (itens / "2026-11-30-a.md").write_text(cabeca.format(
            classe="retificacao", rel="alta", url="https://www.gov.br/x?a=1&b=2"), encoding="utf-8")
        (itens / "2026-11-30-b.md").write_text(cabeca.format(
            classe="retificacao", rel="media", url="javascript:alert(1)"), encoding="utf-8")
        m = sc.coletar_concurso(base)
        sec = next(s for e in _escopos(m) for s in e["secoes"] if s["slug"] == "radar")
        a, b = sorted(sec["documentos"], key=lambda x: x["arquivo"])
        assert a["titulo"] == 'Banca diz "sem previsão" para o edital', a["titulo"]
        assert a["radar"]["data"] == "2026-11-30" and a["radar"]["confirmado"] is True
        assert a["radar"]["critico"] is True and b["radar"]["critico"] is False
        assert a["radar"]["url"] == "https://www.gov.br/x?a=1&b=2"
        assert b["radar"]["url"] is None
        out = Path(d) / "site"
        sb.construir(m, out)
        h = (out / "teste_2026" / "comum" / "radar" / "index.html").read_text(encoding="utf-8")
        assert "javascript:" not in h
        assert 'href="https://www.gov.br/x?a=1&amp;b=2"' in h
        assert "confirmado em fonte oficial" in h


def test_regra_de_evento_critico_e_a_da_concurso_radar():
    """`CLASSES_CRITICAS_RADAR` é cópia da regra da radar; divergir faria o site
    marcar como crítico o que a linha do tempo não marca."""
    falta = falta_para_o_radar()
    if falta:
        return _pulado("test_regra_de_evento_critico_e_a_da_concurso_radar", falta)
    fonte = (Path(__file__).resolve().parents[3] / "concurso-radar" / "scripts"
             / "radar_comum.py")
    if not fonte.exists():
        fonte = (Path(__file__).resolve().parents[4] / "skills" / "concurso-radar"
                 / "scripts" / "radar_comum.py")
    m = re.search(r"^CLASSES_CRITICAS\s*=\s*\(([^)]*)\)", fonte.read_text(encoding="utf-8"), re.M)
    assert m, "a radar não define mais CLASSES_CRITICAS"
    assert tuple(re.findall(r'"([^"]+)"', m.group(1))) == sc.CLASSES_CRITICAS_RADAR


def test_site_com_radar_e_base_composta_continua_so_leitura():
    """As páginas novas passam pela mesma varredura do resto: nada de formulário,
    campo ou requisição, e link para fora só em outra aba, sem `opener`."""
    falta = falta_para_o_radar() or falta_para_a_base_composta()
    if falta:
        return _pulado("test_site_com_radar_e_base_composta_continua_so_leitura", falta)
    with tempfile.TemporaryDirectory() as d:
        base = _montar_concurso(Path(d) / "TESTE_2026")
        montar_radar(base)
        montar_base_composta(base)
        out = Path(d) / "site"
        _construir(base, out)
        for pag in out.rglob("*.html"):
            h = pag.read_text(encoding="utf-8")
            for proibido in ("<form", "<input", "<textarea", "<select", "fetch(",
                             "XMLHttpRequest", "sendBeacon"):
                assert proibido not in h, f"{pag.relative_to(out)}: {proibido}"
        # o link da fonte, que a seção Radar monta, abre fora e sem `opener`
        radar = (out / "teste_2026" / "comum" / "radar" / "index.html").read_text(encoding="utf-8")
        fontes = re.findall(r'<a [^>]*href="https?://[^"]*"[^>]*>', radar)
        assert fontes, "a seção Radar não trouxe o link de nenhuma fonte"
        for tag in fontes:
            assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag, tag
        css = (ROOT.parent / "assets" / "site.css").read_text(encoding="utf-8")
        for regra in re.findall(r"\.(?:lista-radar|radar-nota|grupo-anexos)[^{]*\{([^}]*)\}", css):
            assert not re.search(r"#[0-9a-fA-F]{3,8}\b", regra), f"cor fixa: {regra}"


def _aprofundamento_com_nome_de_midia(d: Path, slug: str) -> Path:
    """Assunto cujo slug começa como nome de mídia baixada (`teste-`, `tabela-`,
    `report-`), com a nota, o baralho e duas mídias antigas em `.md` ao lado."""
    pasta = d / "assuntos" / slug / "padrao--livro"
    pasta.mkdir(parents=True)
    nota = pasta / f"{slug}--padrao--livro--TESTE_2026.md"
    nota.write_text(
        '---\ntitle: "Assunto"\nmateria: "Estatística"\n'
        'localizacao_livro: "Livro.pdf — págs. 10–20"\nstatus: concluido\n---\n'
        'Resumo real do assunto, sem placeholders.\n', encoding="utf-8")
    (pasta / f"flashcards-{slug}--padrao--livro--TESTE_2026.md").write_text(
        "#flashcards\n", encoding="utf-8")
    (pasta / f"report-{slug}--padrao--livro--TESTE_2026.md").write_text(
        "relatório baixado\n", encoding="utf-8")
    (pasta / f"teste-{slug}--padrao--livro--TESTE_2026.md").write_text(
        "teste baixado\n", encoding="utf-8")
    return nota


def test_arquivo_principal_acha_a_nota_de_assunto_com_nome_de_midia():
    """A nota de `teste-de-hipoteses` começa com `teste-`, o mesmo prefixo do teste
    baixado do NotebookLM; a de `tabela-verdade`, com `tabela-`. A lista de exclusão
    as descartava junto com a mídia, a função devolvia `None` e o assunto ficava sem
    pacote, sem aviso. O nome canônico (slug do assunto, que é a pasta de cima)
    decide antes da exclusão."""
    from aprofundamento_id import arquivo_principal
    for slug in ("teste-de-hipoteses", "tabela-verdade", "report-de-auditoria"):
        with tempfile.TemporaryDirectory() as d:
            nota = _aprofundamento_com_nome_de_midia(Path(d), slug)
            achado = arquivo_principal(nota.parent)
            assert achado == nota, (slug, achado and achado.name)


def _run_standalone():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    falhas = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except AssertionError as e:
            falhas += 1
            print(f"  FAIL  {fn.__name__}: {e}")
        except Exception as e:
            falhas += 1
            print(f"  ERROR {fn.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(fns) - falhas}/{len(fns)} testes passaram.")
    return falhas


if __name__ == "__main__":
    sys.exit(1 if _run_standalone() else 0)

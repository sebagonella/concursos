#!/usr/bin/env python3
"""
test_smoke.py - Smoke tests da skill concurso-aprofunda (Subsistemas A + B + flashcards).

Roda com pytest ou standalone:
    python scripts/tests/test_smoke.py
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import textmatch as tm  # noqa: E402


# ------------------------- textmatch ------------------------- #
def test_normalizar_remove_acento():
    assert tm.normalizar("Concordância Verbal") == "concordancia verbal"


def test_score_match_alto_para_titulo_igual():
    assert tm.score_match("Crase", "Crase") >= 0.99


def test_score_match_parcial():
    s = tm.score_match("Regência verbal", "Regência Verbal e Nominal")
    assert 0.6 <= s <= 1.0


def test_densidade_detecta_pagina_relevante():
    termos = tm.tokens_significativos("concordância verbal sujeito")
    pagina_rel = "O verbo concorda com o sujeito. Concordância verbal é regra."
    pagina_irr = "A crase é a fusão de duas vogais idênticas."
    assert tm.densidade_termos(pagina_rel, termos) > tm.densidade_termos(pagina_irr, termos)


# ------------------------- book_index ------------------------- #
def _make_book(path: Path):
    """Cria um TXT com form-feeds simulando páginas + sumário."""
    paginas = [
        "SUMARIO\nConcordancia Verbal ........ 3\nCrase ........ 5\n",   # p1
        "Prefacio do livro.",                                            # p2
        "Concordancia Verbal\nO verbo concorda com o sujeito em numero.", # p3
        "Casos especiais de concordancia verbal.",                       # p4
        "Crase\nCrase e a fusao da preposicao a com artigo.",            # p5
        "Casos de crase facultativa.",                                   # p6
    ]
    path.write_text("\f".join(paginas), encoding="utf-8")


def test_book_index_localiza_por_toc():
    with tempfile.TemporaryDirectory() as d:
        livro = Path(d) / "livro.txt"
        _make_book(livro)
        assuntos = Path(d) / "a.json"
        assuntos.write_text(json.dumps({
            "materia": "Português", "assuntos": ["Concordância verbal", "Crase"]
        }), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "book_index.py"),
             "--livro", str(livro), "--assuntos", str(assuntos), "--json"],
            capture_output=True, text=True)
        out = json.loads(r.stdout)
        cv = out["localizacoes"]["Concordância verbal"]
        assert cv["metodo"] == "toc"
        assert cv["paginas"][0] == 3


def test_book_index_nao_encontrado_vira_pendencia():
    with tempfile.TemporaryDirectory() as d:
        livro = Path(d) / "livro.txt"
        _make_book(livro)
        assuntos = Path(d) / "a.json"
        assuntos.write_text(json.dumps({
            "materia": "Português", "assuntos": ["Tópico Inexistente XYZ"]
        }), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "book_index.py"),
             "--livro", str(livro), "--assuntos", str(assuntos), "--json"],
            capture_output=True, text=True)
        out = json.loads(r.stdout)
        assert out["localizacoes"]["Tópico Inexistente XYZ"]["confianca"] == "nao_encontrado"
        assert any("NÃO LOCALIZADO" in p for p in out["pendencias"])


def _indexar(d: Path, *extra):
    """Roda o indexador sobre o livro de teste, com `--out` em `d/mapa.json`."""
    livro = d / "livro.txt"
    if not livro.exists():
        _make_book(livro)
    assuntos = d / "a.json"
    assuntos.write_text(json.dumps({
        "materia": "Português", "assuntos": ["Concordância verbal", "Crase"]
    }), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(ROOT / "book_index.py"), "--livro", str(livro),
         "--assuntos", str(assuntos), "--out", str(d / "mapa.json"), *extra],
        capture_output=True, text=True)


def _curar(mapa: Path, paginas: list) -> bytes:
    """O que se faz com o mapa depois de gerado: conferir no livro e corrigir à mão."""
    m = json.loads(mapa.read_text(encoding="utf-8"))
    m["localizacoes"]["Crase"] = {"paginas": paginas, "confianca": "alta",
                                  "metodo": "leitura verificada"}
    mapa.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
    return mapa.read_bytes()


def test_book_index_nao_sobrescreve_mapa_corrigido_a_mao():
    """Regressão: `--out` gravava por cima sem conferir, e com "OK: mapa salvo".

    O mapa é corrigido depois de gerado — nos 9 `mapa-localizacao*.json` do vault,
    nenhuma das 58 localizações tem `toc` ou `densidade`, os únicos métodos que o
    script emite. Rodar o indexador de novo (o modo seletivo faz isso a cada
    tópico) trocava a página conferida pelo palpite, sem backup.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        mapa = d / "mapa.json"
        assert _indexar(d).returncode == 0          # primeira vez: grava
        curado = _curar(mapa, [1018, 1045])

        r = _indexar(d)                              # segunda: não pode gravar
        assert mapa.read_bytes() == curado, "o mapa corrigido à mão foi sobrescrito"
        assert r.returncode == 3, (r.returncode, r.stderr)
        assert "NÃO gravado" in r.stderr
        # e está no JSON, não só no stderr — com o mapa recalculado junto, para o
        # trabalho da execução não se perder
        out = json.loads(r.stdout)
        assert out["gravacao"]["estado"] == "ja_existia", out["gravacao"]
        assert out["gravacao"]["localizacao_diferente"] == ["Crase"]
        assert out["localizacoes"]["Crase"]["metodo"] == "toc"
        assert not list(d.glob("*.bak")), "não gravou, então não há o que guardar"


def test_book_index_forcar_grava_com_backup_que_nao_apaga_backup():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        mapa = d / "mapa.json"
        _indexar(d)
        curado1 = _curar(mapa, [1018, 1045])
        r = _indexar(d, "--forcar", "--json")
        assert r.returncode == 0, r.stderr
        out = json.loads(r.stdout)
        assert out["gravacao"]["estado"] == "forcado"
        assert out["gravacao"]["backup"] == str(d / "mapa.json.bak")
        assert json.loads(mapa.read_text(encoding="utf-8"))["localizacoes"]["Crase"][
            "metodo"] == "toc"
        assert "gravacao" not in mapa.read_text(encoding="utf-8"), \
            "o relato da execução não faz parte do mapa"
        assert (d / "mapa.json.bak").read_bytes() == curado1

        curado2 = _curar(mapa, [77, 78])
        assert _indexar(d, "--forcar").returncode == 0
        assert (d / "mapa.json.bak").read_bytes() == curado1, "o 2º --forcar apagou o 1º backup"
        assert (d / "mapa.json.2.bak").read_bytes() == curado2


def test_book_index_regravar_o_mesmo_mapa_nao_e_conflito():
    """Existente e IGUAL não é trabalho de ninguém a proteger: sai 0, sem backup."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assert _indexar(d).returncode == 0
        r = _indexar(d, "--json")
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["gravacao"]["estado"] == "inalterado"
        assert not list(d.glob("*.bak"))


# ------------------------- build_subject_md ------------------------- #
def test_build_subject_gera_md_com_ponteiro():
    with tempfile.TemporaryDirectory() as d:
        mapa = Path(d) / "mapa.json"
        mapa.write_text(json.dumps({
            "livro": "livro.pdf", "materia": "Português",
            "localizacoes": {"Crase": {"paginas": [5, 6], "confianca": "alta", "metodo": "toc"}},
        }), encoding="utf-8")
        out = Path(d) / "assuntos"
        r = subprocess.run(
            [sys.executable, str(ROOT / "build_subject_md.py"),
             "--mapa", str(mapa), "--out-dir", str(out), "--concurso", "X_2026",
             "--legado-plano"],
            capture_output=True, text=True)
        assert r.returncode == 0
        md = (out / "crase" / "crase.md").read_text(encoding="utf-8")
        assert "páginas **5–6**" in md
        assert "{RESUMO}" in md  # placeholder para o agente preencher


# ------------------------- flashcards_gen ------------------------- #
def test_flashcards_descarta_invalidos_e_duplicados():
    with tempfile.TemporaryDirectory() as d:
        cards = Path(d) / "c.json"
        cards.write_text(json.dumps({
            "assunto": "Crase", "materia": "Português",
            "cards": [
                {"front": "O que é crase?", "back": "Fusão de a+a.", "tag": "def"},
                {"front": "", "back": "vazio", "tag": ""},
                {"front": "O que é crase?", "back": "duplicado", "tag": ""},
            ],
        }), encoding="utf-8")
        out = Path(d) / "cr"
        r = subprocess.run(
            [sys.executable, str(ROOT / "flashcards_gen.py"),
             "--cards", str(cards), "--out-dir", str(out)],
            capture_output=True, text=True)
        res = json.loads(r.stdout)
        assert res["cards_validos"] == 1
        assert res["cards_descartados"] == 2
        md = (out / "flashcards-crase.md").read_text(encoding="utf-8")
        assert "\n?\n" in md   # separador em linha própria (formato multiline correto)
        assert (out / "flashcards-crase.md").exists()
        assert (out / "flashcards-crase.csv").exists()


def test_build_subject_usa_paginas_relevantes_quando_embutido():
    """Assunto de confiança média com paginas_relevantes deve usar as específicas."""
    with tempfile.TemporaryDirectory() as d:
        mapa = Path(d) / "mapa.json"
        mapa.write_text(json.dumps({
            "livro": "l.pdf", "materia": "P",
            "localizacoes": {"Gêneros": {"paginas": [100, 200], "confianca": "media",
                                          "metodo": "toc", "paginas_relevantes": [110, 130]}},
        }), encoding="utf-8")
        out = Path(d) / "a"
        subprocess.run([sys.executable, str(ROOT / "build_subject_md.py"),
                        "--mapa", str(mapa), "--out-dir", str(out), "--legado-plano"],
                       capture_output=True, text=True)
        md = (out / "generos" / "generos.md").read_text(encoding="utf-8")
        assert "110" in md and "130" in md  # usou as relevantes


def test_book_coverage_detecta_gaps():
    with tempfile.TemporaryDirectory() as d:
        mapa = Path(d) / "mapa.json"
        mapa.write_text(json.dumps({
            "livro": "l.pdf", "materia": "P", "total_paginas": 1000,
            "localizacoes": {
                "A": {"paginas": [100, 200], "confianca": "alta"},
                "B": {"paginas": [800, 900], "confianca": "alta"},
            },
        }), encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "book_coverage.py"),
                            "--mapa", str(mapa), "--min-gap", "30"],
                           capture_output=True, text=True)
        # gap pré-textual (1-99), gap 201-799, e final 901-1000
        assert "201" in r.stdout and "799" in r.stdout


def test_reuse_finder_acha_aproveitavel_e_ignora_arcabouco():
    with tempfile.TemporaryDirectory() as d:
        conc = Path(d) / "CONCURSOS"
        # SEDES tem crase preenchida (aproveitável) e pontuacao só arcabouço
        base = conc / "SEDES_2026" / "C" / "03-MAPAS-MATERIAS" / "port" / "assuntos"
        (base / "crase").mkdir(parents=True)
        (base / "crase" / "crase.md").write_text(
            '---\ntitle: "Crase"\nlocalizacao_livro: "Pestana.pdf — págs. 1018–1045"\n'
            'status: concluido\n---\nConteúdo real preenchido sobre crase.\n', encoding="utf-8")
        (base / "pontuacao").mkdir(parents=True)
        (base / "pontuacao" / "pontuacao.md").write_text(
            '---\ntitle: "Pontuação"\nlocalizacao_livro: "Pestana.pdf — págs. 890–929"\n'
            'status: nao-iniciado\n---\n{RESUMO_COMPLETO}\n', encoding="utf-8")
        assuntos = Path(d) / "a.json"
        assuntos.write_text(json.dumps({"assuntos": ["Crase", "Pontuação", "Regência"]}),
                            encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "reuse_finder.py"),
                            "--vault-concursos", str(conc), "--livro", "Pestana.pdf",
                            "--assuntos", str(assuntos), "--concurso-atual", "TJDFT_2027"],
                           capture_output=True, text=True)
        out = json.loads(r.stdout)
        assert "Crase" in out["reaproveitaveis"]          # preenchida -> aproveita
        assert "Pontuação" in out["sem_fonte"]            # arcabouço -> não aproveita
        assert "Regência" in out["sem_fonte"]             # inexistente -> não aproveita


def test_notebooklm_pack_gera_pacote_por_assunto():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "crase"
        base.mkdir(parents=True)
        (base / "crase.md").write_text(
            '---\ntitle: "Crase"\nmateria: "Português"\n'
            'localizacao_livro: "Pestana.pdf — págs. 1018–1045"\nstatus: concluido\n---\n'
            'Resumo real da crase, sem placeholders.\n', encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "SEDES_2026", "--materia", "Português"],
                           capture_output=True, text=True)
        out = json.loads(r.stdout)
        assert out["gerados"] == 1
        import recursos_notebooklm as rnb
        pack = (base / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert "SEDES_2026 — Crase" in pack       # nome do notebook
        assert "Audio Overview" in pack            # roteiro do áudio
        assert "Foque em Crase" in pack
        assert "Construa o mapa mental" in pack    # prompt de mapa mental fino
        # uma seção de prompt por recurso da tabela, com o título que ela dá
        titulos = re.findall(r"^## \d+\. (.+)$", pack, re.MULTILINE)
        for r in rnb.RECURSOS:
            assert rnb.titulo_secao(r) in titulos, (r.chave, titulos)
        assert len(_blocos_de_prompt(pack)) == len(rnb.RECURSOS) == 6
        # mídia não é mais guardada: nada de wikilink para arquivo, nada de
        # "salve como", e nenhuma caixa para marcar
        assert "[[" not in pack, "wikilink para mídia local"
        assert "Arquivos gerados" not in pack and "Salve" not in pack
        assert "- [ ]" not in pack and "Checklist" not in pack
        # o limite do NotebookLM é por consumo: não há número de áudios por dia
        assert "3/dia" not in pack and "por dia" in pack
        # o produto mudou de nome; a orientação diz isso UMA vez e segue em frente
        assert pack.count("Gemini Notebook") == 1
        assert "NotebookLM (Gemini Notebook)" in pack
        # nenhum marcador do template ficou por preencher
        assert not re.search(r"\{[A-Z_]{3,}\}", pack), re.findall(r"\{[A-Z_]{3,}\}", pack)


def _secao(pack: str, trecho_do_titulo: str) -> str:
    """O texto de UMA seção H2 do pacote (sem a linha do título)."""
    for bloco in re.split(r"^##\s+", pack, flags=re.MULTILINE)[1:]:
        titulo, _, resto = bloco.partition("\n")
        if trecho_do_titulo in titulo:
            return resto
    raise AssertionError(f"seção não encontrada: {trecho_do_titulo}")


def test_secao_de_registro_nao_tem_bloco_cercado():
    """O primeiro bloco cercado sob um H2 É o prompt daquela seção — para o site e
    para a automação. Um comando de exemplo cercado na seção "Como registrar" viraria
    um sétimo "prompt", com botão de copiar, na página do pacote."""
    import recursos_notebooklm as rnb
    with tempfile.TemporaryDirectory() as d:
        pack = _pack_de_um_assunto(Path(d)).read_text(encoding="utf-8")
        secao = _secao(pack, "Como registrar um recurso gerado")
        assert "```" not in secao, "bloco cercado na seção de registro"
        assert "registrar_recurso.py" in secao, "a seção tem de dizer como registrar"
        # a tabela sai da tabela de recursos: os seis, com a chave do frontmatter
        for r in rnb.RECURSOS:
            assert f"| `{r.chave}` | `{rnb.chave_link(r.chave)}` |" in secao, r.chave
        # e os dois hosts aceitos estão ditos onde o usuário vai colar o link
        for host in rnb.HOSTS_NOTEBOOKLM:
            assert host in secao, host


def test_tabela_de_recursos_e_a_unica_lista():
    """Template, gerador e registrador derivam de `recursos_notebooklm.RECURSOS`.

    A lista dos recursos repetida em três lugares é o defeito que este teste impede:
    recurso novo na tabela tem de aparecer no template (título e prompt), no gerador
    (função de prompt) e no registrador (`--recurso`) — ou a suíte cai."""
    import recursos_notebooklm as rnb
    import notebooklm_pack as nlp
    tpl = (ROOT.parent / "assets/templates/fonte-notebooklm.md.tpl").read_text(encoding="utf-8")
    assert rnb.CHAVES == ("audio", "video", "mapa_mental", "cartoes", "teste", "relatorio")
    assert set(nlp.PROMPTS) == set(rnb.CHAVES)
    for r in rnb.RECURSOS:
        assert tpl.count("{TITULO_%s}" % r.chave.upper()) == 1, r.chave
        assert tpl.count("{PROMPT_%s}" % r.chave.upper()) == 1, r.chave
    # as chaves de link e a tabela de registro NÃO estão escritas no template:
    # saem dos dois marcadores, que o gerador preenche da tabela
    assert tpl.count("{NOTEBOOKLM_LINKS}") == 1 and tpl.count("{TABELA_RECURSOS}") == 1
    assert not re.search(r"^notebooklm_link_", tpl, re.MULTILINE)
    assert nlp.CAMPOS_FIXOS_NB[2:] == rnb.CHAVES_LINK
    ajuda = subprocess.run([sys.executable, str(ROOT / "registrar_recurso.py"), "--help"],
                           capture_output=True, text=True).stdout
    assert "{" + ",".join(rnb.CHAVES) + "}" in ajuda.replace("\n", "").replace(" ", ""), ajuda


def test_titulos_das_secoes_casam_com_o_parser_da_automacao():
    """A `concurso-notebooklm` acha o prompt de cada recurso pelo TÍTULO da seção —
    desde a 0.7.0 dela, com a `recurso_da_secao` desta mesma tabela, de que guarda
    cópia sincronizada. Dois riscos, os dois silenciosos:

    - um recurso trocar de título e ela deixar de achar o prompt (o recurso seria
      pulado, "o pacote não traz prompt");
    - dois títulos casarem com o mesmo recurso e o prompt de um ser enviado como
      se fosse do outro.

    E ela manda o usuário gerar o mapa mental com o prompt da seção
    "Mapa mental (Mind Map)" do pacote: o título tem de continuar esse.
    """
    import recursos_notebooklm as rnb
    sys.path.insert(0, str(ROOT.parents[1] / "concurso-notebooklm" / "scripts"))
    import pacote as pac_mod
    import plano as plano_mod
    with tempfile.TemporaryDirectory() as d:
        caminho = _pack_de_um_assunto(Path(d))
        txt = caminho.read_text(encoding="utf-8")
        pac = pac_mod.ler(caminho)
        assert set(pac.prompts) == set(rnb.CHAVES), pac.prompts.keys()
        assert len(set(pac.prompts.values())) == len(rnb.CHAVES), "dois recursos, um prompt"
        assert pac.prompts["audio"].startswith("Foque em Crase")
        assert "Construa o mapa mental" in pac.prompts["mapa_mental"]
        assert "videoaula" in pac.prompts["video"]
        assert pac.prompts["relatorio"].startswith("Gere um guia de estudos")
        assert rnb.POR_CHAVE["mapa_mental"].titulo in plano_mod.MAPA_MENTAL_FORA
        assert re.search(r"^## 3\. .*Mind Map", txt, re.MULTILINE), "a seção 3 é o mapa mental"
        # e os campos do frontmatter chegam a ela como o gerador os escreve
        assert pac.status == "nao-criado" and pac.nome_notebook
        assert pac.link_de("audio") == ""


def test_pack_emite_notebooklm_url_para_o_site_ler():
    """A `concurso-publica` só mostra o botão "Abrir no NotebookLM" se
    `notebooklm_url:` estiver preenchida no pack. O template nunca emitia a chave, o
    que deixava o botão inalcançável em 100% dos casos — não havia como o usuário
    preencher um campo que não existia."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "crase"
        base.mkdir(parents=True)
        (base / "crase.md").write_text(
            '---\ntitle: "Crase"\nmateria: "Português"\n---\nResumo real.\n',
            encoding="utf-8")
        subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                        "--assuntos-dir", str(Path(d) / "assuntos"),
                        "--concurso", "SEDES_2026", "--materia", "Português"],
                       capture_output=True, text=True)
        pack = (base / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert 'notebooklm_url: ""' in pack
        assert "notebooklm_status: nao-criado" in pack


def test_regerar_pack_nao_apaga_o_link_digitado_a_mao():
    """Regressão do risco que acompanha a chave nova: `notebooklm_pack.py` reescreve
    o pack sempre que o conteúdo muda, e acrescentar a chave ao template faz TODO
    pack existente contar como mudado. Sem herdar o valor, a URL que o usuário
    digitou iria para o `.bak.md` e o botão desapareceria do site sem erro — a única
    informação do pacote que não é regerável."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "crase"
        base.mkdir(parents=True)
        (base / "crase.md").write_text(
            '---\ntitle: "Crase"\nmateria: "Português"\n---\nResumo real.\n',
            encoding="utf-8")
        args = [sys.executable, str(ROOT / "notebooklm_pack.py"),
                "--assuntos-dir", str(Path(d) / "assuntos"),
                "--concurso", "SEDES_2026", "--materia", "Português"]
        subprocess.run(args, capture_output=True, text=True)

        # o usuário cria o notebook e cola o link, e marca o status
        pack_f = base / "_fonte-notebooklm.md"
        txt = pack_f.read_text(encoding="utf-8")
        txt = txt.replace('notebooklm_url: ""',
                          'notebooklm_url: "https://notebooklm.google.com/notebook/abc"')
        txt = txt.replace("notebooklm_status: nao-criado", "notebooklm_status: criado")
        pack_f.write_text(txt, encoding="utf-8")

        # o resumo muda e o pacote é regerado
        (base / "crase.md").write_text(
            '---\ntitle: "Crase"\nmateria: "Português"\n---\nOutro resumo, revisado.\n',
            encoding="utf-8")
        subprocess.run(args, capture_output=True, text=True)

        novo = pack_f.read_text(encoding="utf-8")
        assert "https://notebooklm.google.com/notebook/abc" in novo
        assert "notebooklm_status: criado" in novo


def test_notebooklm_pack_pula_arcabouco():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "vazio"
        base.mkdir(parents=True)
        (base / "vazio.md").write_text(
            '---\ntitle: "Vazio"\nstatus: nao-iniciado\n---\n{RESUMO_COMPLETO}\n',
            encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos")],
                           capture_output=True, text=True)
        out = json.loads(r.stdout)
        assert out["gerados"] == 0
        assert any("vazio" in x for x in out["pulados_sem_preenchimento"])


def test_fix_notebooklm_preserva_e_atualiza():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "crase"
        base.mkdir(parents=True)
        # resumo com "progresso" do usuário
        (base / "crase.md").write_text(
            '---\ntitle: "Crase"\nmateria: "Português"\nstatus: concluido\n---\n'
            'Resumo real.\n<!-- MEU PROGRESSO -->\n', encoding="utf-8")
        # pack antigo com .mp3 e link preenchido
        (base / "_fonte-notebooklm.md").write_text(
            "# antigo\npodcast-crase.mp3\n[[podcast-crase.mp3]]\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "fix_notebooklm_packs.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "BB_2027_PREVISTO", "--materia", "Português"],
                           capture_output=True, text=True)
        assert r.returncode == 0
        # backup criado, progresso preservado, pack novo no lugar do antigo
        assert (base / "_fonte-notebooklm.bak.md").exists()
        assert "MEU PROGRESSO" in (base / "crase.md").read_text(encoding="utf-8")
        novo = (base / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert "podcast-crase.mp3" not in novo, "sobrou conteúdo do pacote antigo"
        assert "`crase.md`" in novo, "a nota do assunto é a fonte do pacote"
        assert "BB_2027_PREVISTO" in novo



def test_fix_notebooklm_enxerga_o_layout_de_aprofundamentos():
    """Regressão: o migrador não achava um único pacote do vault — e saía com 0.

    O inventário reimplementava a regra de layout procurando `{assunto}/{assunto}.md`,
    o formato plano legado. Como todos os 158 pacotes do vault vivem em
    `{assunto}/{nivel}--{fonte}/`, ele imprimia "Nenhum assunto encontrado" e
    encerrava **com sucesso**: migração que não migra e não reclama. O teste antigo
    passava porque o fixture usava o layout que o gerador não emite mais.
    """
    with tempfile.TemporaryDirectory() as d:
        pasta = Path(d) / "assuntos" / "crase" / "padrao--pestana"
        pasta.mkdir(parents=True)
        (pasta / "crase--padrao--pestana--X_2026.md").write_text(
            '---\ntitle: "Crase"\naprofundamento: "padrao--pestana"\nnivel: padrao\n'
            'fontes: "Pestana"\nstatus: concluido\n---\nResumo real.\n', encoding="utf-8")
        (pasta / "_fonte-notebooklm.md").write_text(
            "# antigo\npodcast-crase.mp3\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "fix_notebooklm_packs.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "X_2026", "--materia", "P"],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert "Aprofundamentos encontrados: 1" in r.stdout, r.stdout
        novo = (pasta / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert "podcast-crase.mp3" not in novo, "sobrou conteúdo do pacote antigo"
        assert "`crase--padrao--pestana--X_2026.md`" in novo, novo[:400]
        assert (pasta / "_fonte-notebooklm.bak.md").exists(), "backup do gerador"


def test_fix_notebooklm_falha_alto_quando_nao_acha_nada():
    """Sair 0 sem escrever nada escondeu o bug do layout por versões. Pasta sem
    aprofundamento é erro, não sucesso silencioso."""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "assuntos").mkdir()
        r = subprocess.run([sys.executable, str(ROOT / "fix_notebooklm_packs.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "X_2026", "--materia", "P"],
                           capture_output=True, text=True)
        assert r.returncode == 1, (r.returncode, r.stdout)


def test_fix_notebooklm_sem_leis_dir_nao_apaga_as_leis_da_lista_de_fontes():
    """44 dos 158 packs do vault listam leis como fonte a subir. Regenerar sem
    `--leis-dir` as apaga em silêncio — e o pack é onde o usuário lê o que subir."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        leis = d / "leis"
        leis.mkdir()
        (leis / "lei-8742-1993-loas.pdf").write_bytes(b"%PDF-1.4\n")
        pasta = d / "assuntos" / "bpc" / "padrao--lei-8742"
        pasta.mkdir(parents=True)
        (pasta / "bpc--padrao--lei-8742--X_2026.md").write_text(
            '---\ntitle: "BPC"\naprofundamento: "padrao--lei-8742"\nnivel: padrao\n'
            'fontes: "Lei 8.742/1993"\nstatus: concluido\n---\n'
            # com o ponto do milhar, que é como se escreve de verdade: escrever
            # "Lei 8742" aqui mascarava o falso negativo da heurística
            "O art. 20 da Lei nº 8.742/1993 define o BPC.\n", encoding="utf-8")
        cmd = [sys.executable, str(ROOT / "fix_notebooklm_packs.py"),
               "--assuntos-dir", str(d / "assuntos"), "--concurso", "X_2026",
               "--materia", "P", "--leis-dir", str(leis)]
        assert subprocess.run(cmd, capture_output=True, text=True).returncode == 0
        com = (pasta / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert "lei-8742-1993-loas.pdf" in com, "a lei tem de entrar na lista de fontes"


def test_niveis_geram_templates_diferentes():
    """padrao e detalhado devem produzir estruturas de seções distintas."""
    with tempfile.TemporaryDirectory() as d:
        mapa = Path(d) / "m.json"
        mapa.write_text(json.dumps({
            "livro": "L.pdf", "materia": "P",
            "localizacoes": {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}},
        }), encoding="utf-8")
        out = Path(d) / "assuntos"
        for nivel, fonte in (("padrao", "Livro A (Alfa)"), ("detalhado", "Livro B (Beta)")):
            r = subprocess.run([sys.executable, str(ROOT / "build_subject_md.py"),
                                "--mapa", str(mapa), "--out-dir", str(out),
                                "--fontes", fonte, "--nivel", nivel],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stderr
        base = out / "crase"
        assert (base / "padrao--alfa").is_dir()
        assert (base / "detalhado--beta").is_dir()
        det = next((base / "detalhado--beta").glob("crase*.md")).read_text(encoding="utf-8")
        pad = next((base / "padrao--alfa").glob("crase*.md")).read_text(encoding="utf-8")
        # só o detalhado tem as seções aprofundadas
        for secao in ("Exemplos resolvidos", "Questões comentadas", "Divergências"):
            assert secao in det, secao
            assert secao not in pad, secao
        assert "nivel: detalhado" in det and "nivel: padrao" in pad


def test_varias_fontes_numa_execucao_geram_um_aprofundamento():
    with tempfile.TemporaryDirectory() as d:
        mapa = Path(d) / "m.json"
        mapa.write_text(json.dumps({
            "livro": "L.pdf", "materia": "P",
            "localizacoes": {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}},
        }), encoding="utf-8")
        out = Path(d) / "assuntos"
        r = subprocess.run([sys.executable, str(ROOT / "build_subject_md.py"),
                            "--mapa", str(mapa), "--out-dir", str(out),
                            "--fontes", "Livro A (Alfa),Livro B (Beta)", "--nivel", "detalhado"],
                           capture_output=True, text=True)
        rel = json.loads(r.stdout)
        assert rel["aprofundamento"] == "detalhado--alfa+beta"
        assert len(rel["fontes"]) == 2
        assert (out / "crase" / "detalhado--alfa+beta").is_dir()


def test_notebooklm_pack_gera_um_por_aprofundamento():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "crase" / "aprofundamentos"
        for ident, nivel in (("alfa--padrao", "padrao"), ("beta--detalhado", "detalhado")):
            p = base / ident
            p.mkdir(parents=True)
            (p / f"crase--{ident}.md").write_text(
                f'---\ntitle: "Crase"\naprofundamento: "{ident}"\nnivel: {nivel}\n'
                f'fontes: "Fonte X"\nstatus: concluido\n---\nConteúdo real.\n',
                encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "X_2026", "--materia", "P"],
                           capture_output=True, text=True)
        out = json.loads(r.stdout)
        assert out["gerados"] == 2, out
        # o prompt do detalhado é diferente do padrão
        det = (base / "beta--detalhado" / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        pad = (base / "alfa--padrao" / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert "APROFUNDADO" in det and "APROFUNDADO" not in pad
        # este é o único fixture antigo que exercita o caminho que vazava: era o
        # nível `detalhado` que injetava `fontes:` dentro do prompt
        assert ".pdf" not in det and "Fonte X" not in det, det


def _blocos_de_prompt(pack: str) -> list[str]:
    """Todo bloco cercado do pacote — é o que o usuário cola no NotebookLM."""
    return re.findall(r"^```\s*\n(.*?)^```", pack, re.MULTILINE | re.DOTALL)


# padrões que denunciam um prompt mandando consultar a OBRA em vez da nota do vault
PROIBIDO_NO_PROMPT = (
    re.compile(r"\.pdf\b", re.I),
    re.compile(r"\bp[áa]gs?\.", re.I),
    re.compile(r"\bp[áa]ginas?\b", re.I),
    re.compile(r"\bcap[íi]tulos?\b", re.I),
    re.compile(r"\btrecho do livro\b", re.I),
    re.compile(r"Baseie-se nas fontes", re.I),   # a formulação que injetava `fontes:`
    re.compile(r"localizacao_livro", re.I),
)
# palavras comuns demais para acusar vazamento da fonte
GENERICOS = {"lei", "livro", "material", "proprio", "próprio", "para", "concursos",
             "gramatica", "gramática", "manual", "plano", "edicao", "edição"}


def _termos(s: str) -> set:
    return set(re.findall(r"[\wÀ-ÿ]{2,}", (s or "").lower()))


def test_prompt_nunca_manda_consultar_o_livro():
    """Guarda sistêmica: subir o livro é OPCIONAL, então prompt que o nomeia manda
    o modelo usar uma fonte que pode não estar no notebook.

    Regressão real: o áudio nível `detalhado` injetava
    `Baseie-se nas fontes: A-Gramatica-para-Concursos-Fernando-Pestana.pdf.` — um
    PDF marcado como *(Referência)* opcional na própria seção de fontes do pacote.

    Este teste vale para os prompts que ainda serão escritos: varre TODOS os blocos
    cercados de TODAS as combinações e falha se algum nomear obra, PDF ou página.
    Com seis recursos por aprofundamento, são os seis — nos dois níveis.
    """
    import recursos_notebooklm as rnb
    casos = [
        # (ident no padrão {nivel}--{fonte}, nivel, fontes, localizacao_livro)
        ("padrao--pestana", "padrao", "A Gramática para Concursos (Pestana)",
         "A-Gramatica-para-Concursos-Fernando-Pestana.pdf — págs. 192–682"),
        ("detalhado--pestana", "detalhado", "A-Gramatica-para-Concursos-Fernando-Pestana.pdf",
         "A-Gramatica-para-Concursos-Fernando-Pestana.pdf — págs. 192–682"),
        ("padrao--lei-8742", "padrao", "Lei nº 8.742/1993", "lei-8742-1993-loas.pdf — art. 20"),
        ("padrao--proprio", "padrao", "material próprio", ""),
    ]
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "assuntos" / "crase"
        for ident, nivel, fontes, loc in casos:
            p = base / ident
            p.mkdir(parents=True)
            extra = f'localizacao_livro: "{loc}"\n' if loc else ""
            (p / f"crase--{ident}.md").write_text(
                f'---\ntitle: "Crase"\naprofundamento: "{ident}"\nnivel: {nivel}\n'
                f'fontes: "{fontes}"\n{extra}status: concluido\n---\nConteúdo real.\n',
                encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "X_2026", "--materia", "P"],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["gerados"] == len(casos)

        for ident, _, fontes, loc in casos:
            pack = (base / ident / "_fonte-notebooklm.md").read_text(encoding="utf-8")
            blocos = _blocos_de_prompt(pack)
            assert len(blocos) == len(rnb.RECURSOS) == 6, (ident, len(blocos))

            nota = f"crase--{ident}.md"
            clausula = f'Baseie-se na nota "{nota}" deste notebook.'
            # termos que SÓ o frontmatter de fonte conhece. O que o título do
            # assunto já diz é legítimo — num assunto "Lei 8.742/1993" citar a lei
            # no prompt é o próprio tema, não vazamento da obra.
            so_da_fonte = {t for t in _termos(f"{fontes} {loc}")
                           if len(t) > 3 and t not in _termos("Crase")
                           and t not in GENERICOS}

            for bloco in blocos:
                # TODO prompt ancora na nota, que é sempre o item 1 das fontes
                assert nota in bloco, (ident, bloco)
                # tirar a cláusula ANTES de varrer: o nome da nota carrega o slug
                # da fonte (`--pestana--`), e a varredura acusaria a própria frase
                # que este teste exige.
                corpo = bloco.replace(clausula, "")
                for padrao in PROIBIDO_NO_PROMPT:
                    assert not padrao.search(corpo), (ident, padrao.pattern, corpo)
                vazou = sorted(so_da_fonte & _termos(corpo))
                assert not vazou, (ident, "termo que só `fontes:` conhece", vazou)


def test_prompt_cabe_no_campo_do_estudio():
    """O campo "Customize" do Estúdio trunca. Prompt que estoura perde o fim —
    e o fim é onde ficam as instruções de conteúdo.

    Vale para os seis recursos e para os DOIS níveis: o teste media só o
    `detalhado`, e o prompt de áudio do `padrao` era o mais comprido de todos."""
    titulo = "Noções de RCP (reanimação cardiopulmonar) e cadeia de sobrevivência"
    with tempfile.TemporaryDirectory() as d:
        # pior caso realista: nome de assunto e de aprofundamento longos
        base = Path(d) / "assuntos" / "nocoes-de-rcp-e-cadeia-de-sobrevivencia"
        for nivel in ("padrao", "detalhado"):
            ident = f"{nivel}--samu-sp+cruz-vermelha"
            p = base / ident
            p.mkdir(parents=True)
            (p / f"{base.name}--{ident}--SEDES_2026.md").write_text(
                f'---\ntitle: "{titulo}"\naprofundamento: "{ident}"\nnivel: {nivel}\n'
                'fontes: "Manual do SAMU-192, CICV"\nstatus: concluido\n---\nReal.\n',
                encoding="utf-8")
        subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                        "--assuntos-dir", str(Path(d) / "assuntos"),
                        "--concurso", "SEDES_2026", "--materia", "M"],
                       capture_output=True, text=True)
        for nivel in ("padrao", "detalhado"):
            pack = (base / f"{nivel}--samu-sp+cruz-vermelha" / "_fonte-notebooklm.md")
            blocos = _blocos_de_prompt(pack.read_text(encoding="utf-8"))
            assert len(blocos) == 6, (nivel, len(blocos))
            # medido neste pior caso: 517 chars no maior. O teto dá folga sem virar
            # teste que nunca morde.
            for bloco in blocos:
                assert len(bloco.strip()) <= 550, (nivel, len(bloco.strip()), bloco[:120])


def test_todo_prompt_muda_com_o_nivel():
    """`padrao` é revisão; `detalhado` é tratamento exaustivo — nos SEIS recursos.

    Só o áudio variava: um aprofundamento detalhado saía com mapa mental, vídeo e
    relatório pedindo "o que mais cai", que é o pedido do nível de revisão."""
    import notebooklm_pack as nlp
    import recursos_notebooklm as rnb
    nota = "crase--padrao--pestana--X_2026.md"
    for r in rnb.RECURSOS:
        pad = nlp.PROMPTS[r.chave]("Crase", "padrao", nota)
        det = nlp.PROMPTS[r.chave]("Crase", "detalhado", nota)
        assert pad != det, f"o prompt de {r.chave} é o mesmo nos dois níveis"
        for nivel, prompt in (("padrao", pad), ("detalhado", det)):
            assert "Crase" in prompt and nlp.clausula_fonte(nota) in prompt, (r.chave, nivel)
        # o detalhado pede o que o padrão não pede
        assert re.search(r"exce[çc][õo]es|caso especial|casos especiais", det), (r.chave, det)
    # nível desconhecido não inventa um terceiro texto: cai no de revisão
    assert nlp.PROMPTS["audio"]("Crase", "", nota) == nlp.PROMPTS["audio"]("Crase", "padrao", nota)


def test_clausula_de_fonte_nomeia_a_nota_e_nada_mais():
    import notebooklm_pack as nlp
    assert nlp.clausula_fonte("crase--padrao--pestana--SEDES_2026.md") == (
        'Baseie-se na nota "crase--padrao--pestana--SEDES_2026.md" deste notebook.')


def _pack_de_um_assunto(d: Path, extra_fm: str = "") -> Path:
    """Gera um pacote de verdade e devolve o caminho dele."""
    p = d / "assuntos" / "crase" / "padrao--pestana"
    p.mkdir(parents=True, exist_ok=True)
    (p / "crase--padrao--pestana--X_2026.md").write_text(
        '---\ntitle: "Crase"\naprofundamento: "padrao--pestana"\nnivel: padrao\n'
        'fontes: "Pestana"\nstatus: concluido\n---\nReal.\n', encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                    "--assuntos-dir", str(d / "assuntos"),
                    "--concurso", "X_2026", "--materia", "M"],
                   capture_output=True, text=True)
    return p / "_fonte-notebooklm.md"


def test_regerar_preserva_todo_o_bloco_notebooklm():
    """Regressão: regerar o pacote apagava tudo que a automação escreveu.

    `herdar_campos()` herdava exatamente DUAS chaves. Qualquer campo novo — o id do
    notebook, a data, o que a integração precisa para não recriar o notebook — ia
    para o `.bak.md` na regeração seguinte, em silêncio. É o mesmo defeito que a
    função foi criada para evitar com o `notebooklm_url`, repetido. A herança agora
    é por PREFIXO: campo novo sobrevive sem ninguém lembrar de vir aqui.
    """
    with tempfile.TemporaryDirectory() as d:
        pack = _pack_de_um_assunto(Path(d))
        # a automação escreve o que só ela sabe
        txt = pack.read_text(encoding="utf-8")
        txt = txt.replace('notebooklm_url: ""',
                          'notebooklm_url: "https://notebooklm.google.com/notebook/abc"\n'
                          'notebooklm_id: "abc-123"\n'
                          'notebooklm_gerado_em: "2026-07-31"')
        txt = txt.replace("notebooklm_status: nao-criado", "notebooklm_status: completo")
        pack.write_text(txt, encoding="utf-8")

        # o gerador roda de novo — como rodou nos 158 pacotes do vault
        _pack_de_um_assunto(Path(d))

        novo = pack.read_text(encoding="utf-8")
        assert 'notebooklm_url: "https://notebooklm.google.com/notebook/abc"' in novo, "a URL"
        assert "notebooklm_status: completo" in novo, "o status"
        assert 'notebooklm_id: "abc-123"' in novo, "o id do notebook"
        assert 'notebooklm_gerado_em: "2026-07-31"' in novo, "a data"


def test_frontmatter_do_pack_novo_nao_tem_linha_vazia():
    """O bloco de campos herdados fica vazio no caso comum; o placeholder não pode
    deixar uma linha solta no meio do YAML."""
    with tempfile.TemporaryDirectory() as d:
        fm = _pack_de_um_assunto(Path(d)).read_text(encoding="utf-8").split("---")[1]
        assert not any(l == "" for l in fm.strip("\n").split("\n")), repr(fm)


def test_campo_notebooklm_vazio_nao_e_herdado_como_lixo():
    """Chave presente mas vazia não pode virar `notebooklm_id: ""` para sempre."""
    with tempfile.TemporaryDirectory() as d:
        pack = _pack_de_um_assunto(Path(d))
        pack.write_text(pack.read_text(encoding="utf-8").replace(
            'notebooklm_url: ""', 'notebooklm_url: ""\nnotebooklm_id: ""'), encoding="utf-8")
        _pack_de_um_assunto(Path(d))
        assert "notebooklm_id" not in pack.read_text(encoding="utf-8")


def test_pack_declara_nome_do_notebook_e_arquivos_no_frontmatter():
    """O nome do notebook e o link de cada recurso são CONTRATO, não prosa.

    A `concurso-publica` extraía identificador por regex do texto corrido e falhava:
    o roteiro do mapa mental e o do report chegavam vazios ao site, e o nome do
    notebook não chegava nunca. Declarados no frontmatter, a leitura é
    determinística — e é o que o site e a automação consomem.
    """
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "assuntos" / "crase" / "padrao--pestana"
        p.mkdir(parents=True)
        (p / "crase--padrao--pestana--X_2026.md").write_text(
            '---\ntitle: "Crase"\naprofundamento: "padrao--pestana"\nnivel: padrao\n'
            'fontes: "Pestana"\nstatus: concluido\n---\nReal.\n', encoding="utf-8")
        subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                        "--assuntos-dir", str(Path(d) / "assuntos"),
                        "--concurso", "X_2026", "--materia", "M"],
                       capture_output=True, text=True)
        import recursos_notebooklm as rnb
        pack = (p / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        base = "crase--padrao--pestana--X_2026"
        assert 'nome_notebook: "X_2026 — Crase — padrao--pestana"' in pack, "nome do notebook"
        # O link de cada recurso: seis chaves planas, em lugar fixo, VAZIAS ENTRE
        # ASPAS até haver link — a chave existir é o que permite colar o endereço à
        # mão sem adivinhar o nome dela.
        fm = pack.split("\n---\n", 1)[0]
        chaves = re.findall(r"^(notebooklm_link_[a-z_]+): (.*)$", fm, re.MULTILINE)
        assert chaves == [(c, '""') for c in rnb.CHAVES_LINK], chaves
        assert fm.index("notebooklm_url:") < fm.index("notebooklm_link_audio:") \
            < fm.index("nome_notebook:"), "os links têm lugar fixo, depois do link do notebook"
        # Os nomes de arquivo de mídia saíram: nada é baixado, e ninguém mais os
        # consome (a `concurso-notebooklm` 0.7.0 acha a mídia antiga pelo nome da
        # convenção). Chave que nomeia arquivo inexistente é contrato falso.
        assert "arquivo_" not in fm, re.findall(r"^arquivo_\w+", fm, re.MULTILINE)


# ---------------- convenção de aprofundamento (aprofundamento_id) ---------------- #
import aprofundamento_id as aid  # noqa: E402


def test_id_aprofundamento_uma_fonte():
    assert aid.id_aprofundamento(["A Gramática para Concursos (Pestana)"],
                                 "padrao") == "padrao--pestana"


def test_id_aprofundamento_varias_fontes_numera_na_ordem():
    got = aid.id_aprofundamento(["Lei nº 12.846/2013", "Decreto nº 11.129/2022"], "padrao")
    assert got == "padrao--lei-12846+dec-11129"


def test_id_aprofundamento_rejeita_nivel_invalido():
    try:
        aid.id_aprofundamento(["x"], "profundo")
    except ValueError:
        return
    raise AssertionError("nível inválido deveria levantar ValueError")


def test_slug_fonte_livro_usa_autor():
    assert aid.slug_fonte("A-Gramatica-para-Concursos-Fernando-Pestana.pdf") == "pestana"


def test_slug_fonte_ignora_ano_e_edicao():
    # o último token do nome é '2012'; ano/edição nunca identificam a fonte
    assert aid.slug_fonte("Administracao-de-Marketing-Kotler-e-Keller-14ed-2012.pdf") == "keller"


def test_slug_fonte_normas():
    assert aid.slug_fonte("Lei nº 8.742/1993") == "lei-8742"
    assert aid.slug_fonte("Lei Complementar nº 105/2001") == "lc-105"
    assert aid.slug_fonte("Lei Distrital 6.938/2021") == "leidf-6938"
    assert aid.slug_fonte("Decreto nº 7.053/2009") == "dec-7053"
    assert aid.slug_fonte("Resolução CMN nº 4.893/2021") == "res-cmn-4893"
    assert aid.slug_fonte("Res. Conjunta CNAS/CONANDA nº 1/2009") == "res-conj-cnas-conanda-1"


def test_slug_fonte_norma_dentro_de_parenteses():
    assert aid.slug_fonte("PRSAC do BB (Resolução CMN nº 4.945/2021)") == "res-cmn-4945"


def test_override_de_slug_vence_a_derivacao():
    got = aid.id_aprofundamento(["qualquer coisa"], "detalhado", fontes_slug=["kotler"])
    assert got == "detalhado--kotler"


def test_parse_id_ida_e_volta():
    ident = aid.id_aprofundamento(["Lei nº 7.716/1989", "STF ADO 26"], "detalhado")
    info = aid.parse_id(ident)
    assert info["nivel"] == "detalhado"
    assert info["n_fontes"] == 2
    assert info["fontes"] == ["lei-7716", "stf-ado-26"]


def test_parse_id_recusa_pasta_que_nao_e_aprofundamento():
    for nome in ("aprofundamentos", "cards.json", "crase", "pestana--padrao"):
        assert aid.parse_id(nome) is None
        assert not aid.eh_pasta_aprofundamento(nome)


def test_nome_base_espelha_a_pasta():
    ident = "padrao--pestana"
    assert aid.nome_base("crase", ident) == "crase--padrao--pestana"
    assert (aid.nome_base("crase", ident, "SEDES_2026")
            == "crase--padrao--pestana--SEDES_2026")


def test_slug_suspeito_pega_ano_e_vazio():
    assert aid.slug_suspeito("2012")
    assert aid.slug_suspeito("")
    assert aid.slug_suspeito("fonte")
    assert not aid.slug_suspeito("pestana")
    # token reservado: escolha declarada, não derivação que deu errado
    assert not aid.slug_suspeito(aid.FONTE_PROPRIA)


# ---------------- aprofundamento sem fonte externa ---------------- #
def test_id_aprofundamento_proprio_nos_dois_niveis():
    """Material escrito do conhecimento do Claude, sem livro nem norma."""
    assert aid.id_aprofundamento([], "padrao", proprio=True) == "padrao--proprio"
    assert aid.id_aprofundamento(None, "detalhado", proprio=True) == "detalhado--proprio"
    info = aid.parse_id("padrao--proprio")
    assert info["nivel"] == "padrao" and info["fontes"] == ["proprio"]
    assert aid.eh_pasta_aprofundamento("detalhado--proprio")
    assert aid.eh_proprio("padrao--proprio")
    assert not aid.eh_proprio("padrao--pestana")


def test_lista_de_fontes_vazia_nao_e_o_mesmo_que_sem_fonte():
    """A distinção é o ponto: lista vazia significa que a DERIVAÇÃO falhou, e o
    fallback `fonte` existe para isso ficar visível (`slug_suspeito` o acusa).
    Sem essa separação, um material deliberadamente sem fonte se disfarçaria de
    erro de configuração — e o inverso também."""
    assert aid.id_aprofundamento([], "padrao") == "padrao--fonte"
    assert aid.slug_suspeito("fonte")
    assert aid.id_aprofundamento([], "padrao", proprio=True) == "padrao--proprio"


def test_rotulo_do_proprio_descreve_o_artefato():
    """No path o token é `proprio`; na tela vira o que a coisa é."""
    assert aid.rotulo("padrao--proprio") == "Padrão — material próprio"
    assert aid.rotulo("detalhado--proprio") == "Detalhado — material próprio"
    assert aid.rotulo("padrao--pestana") == "Padrão — pestana"


# ---------------- flashcards: nome de arquivo casa com o wikilink ---------------- #
def test_flashcards_usam_nome_base_do_aprofundamento():
    """Regressão: flashcards_gen gerava 'flashcards-{assunto}.md' enquanto o
    build_subject_md apontava o wikilink para 'flashcards-{assunto}--{id}'.
    Resultado: link quebrado e dois arquivos homônimos no vault."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cards = d / "cards.json"
        cards.write_text(json.dumps({
            "assunto": "Crase", "materia": "Português",
            "cards": [{"front": "P?", "back": "R.", "tag": "conceito"}],
        }), encoding="utf-8")
        out = subprocess.run(
            [sys.executable, str(ROOT / "flashcards_gen.py"), "--cards", str(cards),
             "--out-dir", str(d / "ap"), "--aprofundamento", "detalhado--pestana",
             "--concurso", "SEDES_2026"],
            capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        gerados = {Path(p).name for p in json.loads(out.stdout)["gerados"]}
        assert "flashcards-crase--detalhado--pestana--SEDES_2026.md" in gerados
        assert "flashcards-crase--detalhado--pestana--SEDES_2026.csv" in gerados


def test_flashcards_sem_aprofundamento_mantem_nome_legado():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cards = d / "cards.json"
        cards.write_text(json.dumps({
            "assunto": "Crase", "cards": [{"front": "P?", "back": "R.", "tag": "t"}],
        }), encoding="utf-8")
        out = subprocess.run(
            [sys.executable, str(ROOT / "flashcards_gen.py"), "--cards", str(cards),
             "--out-dir", str(d / "ap")], capture_output=True, text=True)
        gerados = {Path(p).name for p in json.loads(out.stdout)["gerados"]}
        assert "flashcards-crase.md" in gerados


def _gerar_flashcards(d: Path, front: str, extra: list[str] | None = None):
    """Roda o flashcards_gen com UM cartão, na mesma out-dir/nome-base."""
    cards = d / "cards.json"
    cards.write_text(json.dumps({
        "assunto": "Crase", "cards": [{"front": front, "back": "R.", "tag": "t"}],
    }), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(ROOT / "flashcards_gen.py"), "--cards", str(cards),
         "--out-dir", str(d / "ap")] + (extra or []),
        capture_output=True, text=True)


def test_flashcards_nao_regeneram_baralho_existente():
    """Regressão: o `write_text` era incondicional, então a segunda execução
    apagava o baralho anterior — sem backup, sem aviso, sem `--forcar`.

    O plugin Spaced Repetition grava o histórico de revisão dentro do próprio
    .md (comentário <!--SR:…-->), então regerar o baralho zera semanas de revisão
    e o arquivo continua lá. Até aqui a regra "flashcards se acrescentam, nunca se
    regeneram" existia só como prosa no SKILL.md.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _gerar_flashcards(d, "P1?")
        md = d / "ap" / "flashcards-crase.md"
        assert "P1?" in md.read_text(encoding="utf-8")

        r = _gerar_flashcards(d, "P2?")
        conteudo = md.read_text(encoding="utf-8")
        assert "P1?" in conteudo, "o baralho anterior foi sobrescrito"
        assert "P2?" not in conteudo

        rel = json.loads(r.stdout)
        assert rel["gerados"] == [], rel["gerados"]
        assert [Path(p).name for p in rel["ja_existiam"]] == [
            "flashcards-crase.md", "flashcards-crase.csv"], rel["ja_existiam"]
        assert "não regerado" in r.stderr


def test_flashcards_forcar_regenera_com_backup():
    """`--forcar` é a saída explícita — e mesmo ela guarda o baralho antigo."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _gerar_flashcards(d, "P1?")
        _gerar_flashcards(d, "P2?", ["--forcar"])

        md = d / "ap" / "flashcards-crase.md"
        assert "P2?" in md.read_text(encoding="utf-8")
        # o backup preserva o que o histórico de revisão ancorava
        assert "P1?" in (d / "ap" / "flashcards-crase.md.bak").read_text(encoding="utf-8")
        assert "P1?" in (d / "ap" / "flashcards-crase.csv.bak").read_text(encoding="utf-8")



# ---------- formato que o plugin Spaced Repetition lê de verdade (0.17.0) ---------- #
def _parse_como_o_plugin(texto: str) -> list[tuple[str, str]]:
    """Porte do laço `parse()` do plugin (v1.15.4, com a configuração do vault:
    `?` simples, `??` reverso, `::`/`:::` de uma linha, sem marcador de fim).
    Devolve [(tipo, texto do cartão)]. É o oráculo destes testes: afirmar "o plugin
    lê assim" sem rodar a lógica dele foi o que deixou o `??` passar por um ano."""
    cards, card, tipo = [], "", None
    for linha in texto.replace("\r\n", "\n").split("\n"):
        if linha.startswith("<!--") and not linha.startswith("<!--SR:"):
            continue
        if not linha.strip():
            if tipo:
                cards.append((tipo, card.rstrip()))
            card, tipo = "", None
            continue
        card = f"{card}\n{linha.rstrip()}" if card else linha.rstrip()
        if ":::" in linha:
            cards.append(("linha-reverso", linha)); card, tipo = "", None
        elif "::" in linha:
            cards.append(("linha", linha)); card, tipo = "", None
        elif linha.strip() == "?" and len(card) > 1:
            tipo = "simples"
        elif linha.strip() == "??" and len(card) > 1:
            tipo = "reverso"
    if tipo and card:
        cards.append((tipo, card.rstrip()))
    return cards


def _gerar_baralho(d: Path, cards: list[dict], extra: list[str] | None = None,
                   materia: str = "Língua Portuguesa"):
    spec = d / "cards.json"
    spec.write_text(json.dumps({"assunto": "Crase", "materia": materia, "cards": cards}),
                    encoding="utf-8")
    r = subprocess.run(
        [sys.executable, str(ROOT / "flashcards_gen.py"), "--cards", str(spec),
         "--out-dir", str(d / "ap")] + (extra or []),
        capture_output=True, text=True)
    return r, d / "ap" / "flashcards-crase.md"


def test_flashcards_saem_como_cartao_simples_nao_reverso():
    """`??` é o separador de cartão REVERSO na configuração do plugin: cada baralho
    dobrava (2.836 cartões no vault viravam 5.672 revisões)."""
    with tempfile.TemporaryDirectory() as d:
        r, md = _gerar_baralho(Path(d), [{"front": "P1?", "back": "R1."},
                                         {"front": "P2?", "back": "R2."}])
        lidos = _parse_como_o_plugin(md.read_text(encoding="utf-8"))
        assert [t for t, _ in lidos] == ["simples", "simples"], lidos

        r, md = _gerar_baralho(Path(d), [{"front": "casa", "back": "house"}],
                               ["--forcar", "--reverso"])
        assert [t for t, _ in _parse_como_o_plugin(md.read_text(encoding="utf-8"))] == ["reverso"]


def test_flashcards_baralho_por_concurso_e_materia():
    """Todos os 177 arquivos levavam só `#flashcards`: um baralho único misturando
    SEDES e BB. O plugin usa a PRIMEIRA tag `flashcards…` do arquivo, então
    frontmatter e corpo têm de dizer a mesma coisa."""
    with tempfile.TemporaryDirectory() as d:
        r, md = _gerar_baralho(Path(d), [{"front": "P?", "back": "R."}],
                               ["--concurso", "BB_2027_PREVISTO"])
        txt = md.read_text(encoding="utf-8")
        tag = "flashcards/bb_2027_previsto/lingua-portuguesa"
        assert f"tags: [{tag}, concurso/aprofundamento]" in txt, txt
        assert f"\n#{tag}\n" in txt
        assert "\n#flashcards\n" not in txt and "[flashcards," not in txt
        assert json.loads(r.stdout)["baralho"] == "#" + tag


def test_flashcards_sem_concurso_avisa_no_json():
    with tempfile.TemporaryDirectory() as d:
        r, _ = _gerar_baralho(Path(d), [{"front": "P?", "back": "R."}])
        rel = json.loads(r.stdout)
        assert rel["baralho"] == "#flashcards/lingua-portuguesa"
        assert any("sem --concurso" in a for a in rel["avisos"]), rel["avisos"]


def test_flashcards_linha_em_branco_nao_corta_a_resposta():
    """Linha em branco encerra o cartão no plugin: 35 parágrafos de resposta em 3
    baralhos do SEDES ficavam fora do cartão."""
    with tempfile.TemporaryDirectory() as d:
        r, md = _gerar_baralho(Path(d), [
            {"front": "Há crase em *cara a cara*?",
             "back": "**Não.** É repetição enfática.\n\n*cara a cara*, *gota a gota*."}])
        lidos = _parse_como_o_plugin(md.read_text(encoding="utf-8"))
        assert len(lidos) == 1 and "gota a gota" in lidos[0][1], lidos
        assert any("linha em branco" in a for a in json.loads(r.stdout)["avisos"])


def test_flashcards_dois_pontos_duplos_nao_viram_cartao_de_uma_linha():
    """`::` em qualquer linha vira cartão de uma linha no plugin — inclusive no meio
    de uma resposta multi-linha, que perdia o resto."""
    with tempfile.TemporaryDirectory() as d:
        _, md = _gerar_baralho(Path(d), [
            {"front": "Qual a sintaxe?", "back": "No C++ usa-se std::vector.\nSegunda linha."}])
        lidos = _parse_como_o_plugin(md.read_text(encoding="utf-8"))
        assert [t for t, _ in lidos] == ["simples"], lidos
        assert "Segunda linha." in lidos[0][1]


_BARALHO_REVISADO = (
    '---\ntitle: "Flashcards — Crase"\ntipo: flashcards\nmateria: "Língua Portuguesa"\n'
    "tags: [flashcards/sedes_2026/lingua-portuguesa, concurso/aprofundamento]\n---\n\n"
    "# Flashcards — Crase\n\n#flashcards/sedes_2026/lingua-portuguesa\n\n"
    "O que é crase?\n?\nFusão de a + a.\n<!--SR:!2026-12-20,14,270-->\n\n"
    "Há crase antes de verbo?\n?\nNão.\n<!--SR:!2026-12-09,3,250-->\n")


def test_flashcards_acrescentar_soma_sem_tocar_no_historico():
    """O histórico de revisão mora no comentário `<!--SR:…-->` dentro do .md. A
    mescla mandava "preservar as frentes e rodar o gerador" — que, sem `--forcar`,
    acrescentava 0 cartões e, com ele, apagava o histórico."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "ap").mkdir()
        md = d / "ap" / "flashcards-crase.md"
        md.write_text(_BARALHO_REVISADO, encoding="utf-8")
        csv_ = d / "ap" / "flashcards-crase.csv"
        csv_.write_text("O que é crase?;Fusão de a + a.;crase\r\n", encoding="utf-8")

        r, _ = _gerar_baralho(d, [
            {"front": "O que é crase?", "back": "Resposta reescrita."},      # já existe
            {"front": "Há crase antes de masculino?", "back": "Em regra, não."}],
            ["--acrescentar", "--concurso", "SEDES_2026"])
        txt = md.read_text(encoding="utf-8")
        assert txt.startswith(_BARALHO_REVISADO), "o que já existia mudou"
        assert txt.count("<!--SR:") == 2 and "Resposta reescrita" not in txt
        lidos = _parse_como_o_plugin(txt)
        assert len(lidos) == 3 and "masculino" in lidos[2][1], lidos
        rel = json.loads(r.stdout)
        assert rel["acrescentados"] == {str(md): 1, str(csv_): 1}, rel
        assert rel["gerados"] == [] and rel["backups"] == []
        assert csv_.read_text(encoding="utf-8").count("\n") == 2

        r, _ = _gerar_baralho(d, [{"front": "O que é crase?", "back": "x"}], ["--acrescentar"])
        assert md.read_text(encoding="utf-8") == txt                 # idempotente
        assert json.loads(r.stdout)["acrescentados"][str(md)] == 0


def test_flashcards_segundo_forcar_nao_apaga_o_backup():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _gerar_flashcards(d, "P1?")
        _gerar_flashcards(d, "P2?", ["--forcar"])
        r = _gerar_flashcards(d, "P3?", ["--forcar"])
        ap = d / "ap"
        assert "P1?" in (ap / "flashcards-crase.md.bak").read_text(encoding="utf-8")
        assert "P2?" in (ap / "flashcards-crase.md.2.bak").read_text(encoding="utf-8")
        assert len(json.loads(r.stdout)["backups"]) == 2


# ---------- migrar_baralhos: o que já está no vault ---------- #
# Saída literal do gerador até a 0.16 (cabeçalho e separador), com a resposta do
# segundo cartão cortada pela linha em branco — como nos 3 baralhos do SEDES.
_BARALHO_LEGADO = (
    '---\ntitle: "Flashcards — Crase"\ntipo: flashcards\nmateria: "Língua Portuguesa"\n'
    "tags: [flashcards, concurso/aprofundamento]\n---\n\n# Flashcards — Crase\n\n"
    "> Baralho do plugin **Spaced Repetition** do Obsidian.\n"
    "> Para revisar: instale o plugin, abra a paleta de comandos e rode\n"
    '> "Spaced Repetition: Review flashcards", ou clique no baralho na barra lateral.\n\n'
    "#flashcards\n\n"
    "O que é crase?\n??\nFusão de a + a.  <!-- def -->\n<!--SR:!2026-12-20,14,270-->\n\n"
    "Há crase em *cara a cara*?\n??\n**Não.** É repetição enfática.\n\n"
    "*cara a cara*, *gota a gota*. (Rosenthal, p. 417)  <!-- crase -->\n")


def _concurso_com_baralho(d: Path) -> Path:
    pasta = d / "SEDES_2026" / "_COMUM" / "03-APROFUNDAMENTO" / "lingua-portuguesa" \
        / "assuntos" / "crase" / "padrao--pestana"
    pasta.mkdir(parents=True)
    f = pasta / "flashcards-crase--padrao--pestana--SEDES_2026.md"
    f.write_text(_BARALHO_LEGADO, encoding="utf-8")
    return f


def _migrar(d: Path, *extra):
    r = subprocess.run([sys.executable, str(ROOT / "migrar_baralhos.py"),
                        "--concurso-dir", str(d / "SEDES_2026"), *extra],
                       capture_output=True, text=True)
    return json.loads(r.stdout)


def test_migrar_baralhos_simula_por_padrao():
    with tempfile.TemporaryDirectory() as d:
        f = _concurso_com_baralho(Path(d))
        rel = _migrar(Path(d))
        assert f.read_text(encoding="utf-8") == _BARALHO_LEGADO
        assert rel["aplicado"] is False and rel["n_migrados"] == 1
        assert rel["separadores_trocados"] == 2 and rel["com_historico_sr"] == 1
        assert list(rel["orfaos"].values()) == [1] and rel["backups"] == []


def test_migrar_baralhos_troca_separador_e_tag_e_mais_nada():
    with tempfile.TemporaryDirectory() as d:
        f = _concurso_com_baralho(Path(d))
        rel = _migrar(Path(d), "--aplicar")
        txt = f.read_text(encoding="utf-8")
        tag = "flashcards/sedes_2026/lingua-portuguesa"
        assert f"tags: [{tag}, concurso/aprofundamento]" in txt and f"\n#{tag}\n" in txt
        assert "\n??\n" not in txt and txt.count("\n?\n") == 2
        assert "<!--SR:!2026-12-20,14,270-->" in txt            # histórico intacto
        assert "---\n\n# Flashcards — Crase" in txt             # nem um branco a menos
        # fora separador e tag, o arquivo é o mesmo
        desfeito = txt.replace("\n?\n", "\n??\n").replace(tag, "flashcards")
        assert desfeito == _BARALHO_LEGADO
        assert f.with_name(f.name + ".bak").read_text(encoding="utf-8") == _BARALHO_LEGADO
        assert [t for t, _ in _parse_como_o_plugin(txt)] == ["simples", "simples"]

        rel2 = _migrar(Path(d), "--aplicar")                    # idempotente
        assert rel2["n_migrados"] == 0 and rel2["ja_no_formato"] == 1
        assert not f.with_name(f.name + ".2.bak").exists()


def test_migrar_baralhos_une_a_resposta_cortada_so_quando_pedido():
    with tempfile.TemporaryDirectory() as d:
        f = _concurso_com_baralho(Path(d))
        _migrar(Path(d), "--aplicar")
        cortado = _parse_como_o_plugin(f.read_text(encoding="utf-8"))
        assert "gota a gota" not in cortado[1][1]               # ainda cortada
        rel = _migrar(Path(d), "--aplicar", "--unir-orfaos")
        inteiro = _parse_como_o_plugin(f.read_text(encoding="utf-8"))
        assert len(inteiro) == 2 and "gota a gota" in inteiro[1][1], inteiro
        assert rel["orfaos"] == {} and rel["n_migrados"] == 1


def test_build_subject_md_gera_pasta_no_padrao_atual():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        mapa = d / "mapa.json"
        mapa.write_text(json.dumps({
            "materia": "Português", "livro": "L.pdf",
            "localizacoes": {"Crase": {"paginas": [10, 20], "confianca": "alta",
                                       "metodo": "toc"}},
        }), encoding="utf-8")
        out = subprocess.run(
            [sys.executable, str(ROOT / "build_subject_md.py"), "--mapa", str(mapa),
             "--out-dir", str(d / "assuntos"), "--nivel", "detalhado",
             "--concurso", "SEDES_2026",
             "--fontes", "A Gramática (Pestana)"], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        alvo = (d / "assuntos" / "crase" / "detalhado--pestana"
                / "crase--detalhado--pestana--SEDES_2026.md")
        assert alvo.exists(), f"não gerou no padrão atual: {list((d/'assuntos').rglob('*'))}"
        # não deve mais existir o nível intermediário 'aprofundamentos/'
        assert not (d / "assuntos" / "crase" / "aprofundamentos").exists()


def test_build_subject_md_avisa_quando_slug_da_fonte_e_ruim():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        mapa = d / "mapa.json"
        mapa.write_text(json.dumps({
            "materia": "M", "livro": "2012.pdf",
            "localizacoes": {"X": {"paginas": [1, 2], "confianca": "alta"}},
        }), encoding="utf-8")
        out = subprocess.run(
            [sys.executable, str(ROOT / "build_subject_md.py"), "--mapa", str(mapa),
             "--out-dir", str(d / "a"), "--fontes", "2012.pdf"],
            capture_output=True, text=True)
        assert json.loads(out.stdout)["avisos"], "deveria avisar sobre slug suspeito"


def _rodar_build(d, extra):
    return subprocess.run(
        [sys.executable, str(ROOT / "build_subject_md.py"),
         "--out-dir", str(d / "assuntos"), "--concurso", "TESTE_2026"] + extra,
        capture_output=True, text=True)


def test_build_subject_md_proprio_dispensa_livro():
    """Aprofundamento sem fonte externa, nos dois níveis, a partir de uma lista
    de assuntos — sem `mapa-localizacao.json`, que só o livro produz."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        lista = d / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        for nivel in ("padrao", "detalhado"):
            out = _rodar_build(d, ["--assuntos", str(lista), "--proprio",
                                   "--nivel", nivel, "--materia", "Português"])
            assert out.returncode == 0, out.stderr
            alvo = (d / "assuntos" / "crase" / f"{nivel}--proprio"
                    / f"crase--{nivel}--proprio--TESTE_2026.md")
            assert alvo.exists(), list((d / "assuntos").rglob("*"))
            txt = alvo.read_text(encoding="utf-8")
            # sem livro não há página nem citação — e o material NÃO pode se
            # disfarçar de localização que falhou
            assert "localizacao_livro" not in txt
            assert "Trechos-âncora" not in txt
            assert "Ler as páginas" not in txt
            assert "não localizado" not in txt
            assert "Onde conferir" in txt
            assert 'fontes: "material próprio"' in txt


def _vault_com_mapa(d: Path) -> Path:
    base = d / "SEDES_2026"
    (base / "_COMUM" / "03-MAPAS-COMUNS").mkdir(parents=True)
    (base / "_COMUM" / "03-MAPAS-COMUNS" / "01-portugues.md").write_text(
        '---\nmateria_id: lingua-portuguesa\n---\n'
        '# 📚 Mapa de Estudo — Língua Portuguesa\n\n'
        '## 1. Crase 🔴\n\n### Subtópicos derivados\n\n'
        '- [ ] Regra geral: quando há artigo\n- [ ] Casos proibidos\n\n'
        '#### Detalhe\n\n- [ ] Antes de masculino\n\n'
        '### Material recomendado\n\n- Livro: X.\n\n'
        '## 2. Pontuação\n\n### Subtópicos derivados — TEORIA\n\n- [ ] Vírgula\n\n'
        '### Subtópicos derivados — PRÁTICA\n\n- [ ] Ponto e vírgula\n\n'
        '## 3. Sem subtópicos\n\n### Material recomendado\n\n- Livro: Y.\n',
        encoding="utf-8")
    return base


def _rodar_topico(base, *extra):
    return subprocess.run(
        [sys.executable, str(ROOT / "assuntos_do_topico.py"),
         "--concurso-dir", str(base), "--materia-id", "lingua-portuguesa"] + list(extra),
        capture_output=True, text=True)


def test_assuntos_do_topico_extrai_so_o_topico_pedido():
    with tempfile.TemporaryDirectory() as d:
        base = _vault_com_mapa(Path(d))
        out = _rodar_topico(base, "--topico", "1")
        assert out.returncode == 0, out.stderr
        r = json.loads(out.stdout)
        assert r["topico_id"] == "crase"
        assert r["topico"] == "1. Crase"          # emoji de prioridade some
        assert r["materia"] == "Língua Portuguesa"   # do H1, não do nome do arquivo
        # "Regra geral: quando há artigo" -> o assunto é o tema antes dos dois-pontos
        assert r["assuntos"] == ["Regra geral", "Casos proibidos", "Antes de masculino"]
        assert "Vírgula" not in r["assuntos"]     # não vaza do tópico 2


def test_assuntos_do_topico_soma_blocos_com_sufixo():
    with tempfile.TemporaryDirectory() as d:
        base = _vault_com_mapa(Path(d))
        r = json.loads(_rodar_topico(base, "--topico", "2").stdout)
        assert r["assuntos"] == ["Vírgula", "Ponto e vírgula"]


def test_assuntos_do_topico_aceita_numero_slug_e_trecho():
    with tempfile.TemporaryDirectory() as d:
        base = _vault_com_mapa(Path(d))
        for alvo in ("1", "crase", "Crase"):
            assert json.loads(_rodar_topico(base, "--topico", alvo).stdout)["topico_id"] \
                == "crase", alvo


def test_assuntos_do_topico_falha_alto_quando_nao_existe():
    """Devolver lista vazia faria a etapa seguinte gerar nada e parecer que o
    tópico simplesmente não tem assunto."""
    with tempfile.TemporaryDirectory() as d:
        base = _vault_com_mapa(Path(d))
        out = _rodar_topico(base, "--topico", "99")
        assert out.returncode == 2
        assert "não encontrado" in out.stderr
        assert "1. Crase" in out.stderr          # lista o que existe


def test_assuntos_do_topico_ignora_marcadores_do_obsidian_tasks():
    """Regressão: marcar o subtópico como concluído no Obsidian renomeava o assunto.

    O plugin Tasks acrescenta `✅ 2026-07-30` ao fim da linha. Como o corte nos
    dois-pontos só limpava itens do formato "Tema: explicação", num item SEM `:`
    a data ia parar dentro do nome — o slug virava
    `criacao-de-brasilia-...-plano-de-metas-2026-07-30` e deixava de casar com a
    pasta já existente no vault, fazendo o assunto parecer não aprofundado.
    """
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "SEDES_2026"
        (base / "_COMUM" / "03-MAPAS-COMUNS").mkdir(parents=True)
        (base / "_COMUM" / "03-MAPAS-COMUNS" / "01-df.md").write_text(
            '---\nmateria_id: conhecimentos-df\n---\n'
            '# 📚 Mapa de Estudo — Conhecimentos do DF\n\n'
            '## 1. Conhecimentos do DF\n\n### Subtópicos derivados\n\n'
            # concluído: o caso real, item SEM dois-pontos
            '- [x] Criação de Brasília, plano de metas ✅ 2026-07-30\n'
            # agendado + vencimento, ainda em aberto
            '- [ ] Geografia do DF ➕ 2026-07-01 📅 2026-08-15\n'
            # prioridade do Tasks, sem data
            '- [ ] Realidade étnica ⏫\n'
            # item COM dois-pontos: já sobrevivia, tem de continuar sobrevivendo
            '- [x] Política e organização: acumula competências ✅ 2026-07-30\n'
            # emoji que NÃO é do Tasks pertence ao nome e não pode ser cortado
            '- [ ] Mnemônicos 🧠 do bloco\n',
            encoding="utf-8")
        out = subprocess.run(
            [sys.executable, str(ROOT / "assuntos_do_topico.py"),
             "--concurso-dir", str(base), "--materia-id", "conhecimentos-df",
             "--topico", "1"], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        assuntos = json.loads(out.stdout)["assuntos"]
        assert assuntos == ["Criação de Brasília, plano de metas",
                            "Geografia do DF",
                            "Realidade étnica",
                            "Política e organização",
                            "Mnemônicos 🧠 do bloco"], assuntos
        # o que o bug produzia não pode reaparecer em nenhum deles
        assert not any("2026-" in a for a in assuntos), assuntos


def test_assuntos_do_topico_avisa_quando_topico_nao_tem_subtopicos():
    with tempfile.TemporaryDirectory() as d:
        base = _vault_com_mapa(Path(d))
        out = _rodar_topico(base, "--topico", "3")
        assert out.returncode == 0
        assert json.loads(out.stdout)["assuntos"] == []
        assert "nada a aprofundar" in out.stderr


def test_build_subject_md_nao_destroi_resumo_ja_escrito():
    """Regressão do defeito mais caro possível: o `.md` é onde mora o resumo
    escrito à mão, e o script gravava por cima SEM PERGUNTAR. Rodar a matéria de
    novo trocava o texto pronto por arcabouço com os {PLACEHOLDER} de volta — e o
    modo seletivo (um tópico por vez) é justamente reexecutar a mesma matéria."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        lista = d / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        args = ["--assuntos", str(lista), "--proprio", "--materia", "Português"]
        assert _rodar_build(d, args).returncode == 0
        alvo = (d / "assuntos" / "crase" / "padrao--proprio"
                / "crase--padrao--proprio--TESTE_2026.md")
        alvo.write_text(alvo.read_text(encoding="utf-8").replace(
            "{RESUMO}", "Resumo que levou horas para escrever."), encoding="utf-8")

        out = _rodar_build(d, args)                    # segunda execução
        assert out.returncode == 0, out.stderr
        txt = alvo.read_text(encoding="utf-8")
        assert "Resumo que levou horas para escrever." in txt
        assert "{RESUMO}" not in txt
        rel = json.loads(out.stdout)
        assert rel["gerados"] == 0 and rel["ja_existiam"], rel

        out = _rodar_build(d, args + ["--forcar"])     # regenerar de propósito
        assert out.returncode == 0, out.stderr
        assert "{RESUMO}" in alvo.read_text(encoding="utf-8")
        assert alvo.with_suffix(".md.bak").exists()
        assert "Resumo que levou horas" in \
            alvo.with_suffix(".md.bak").read_text(encoding="utf-8")


def test_build_subject_md_aceita_assuntos_em_json():
    """`book_index.py` consome `{"materia","assuntos":[...]}`; o build lia TXT.
    Formatos diferentes para a mesma lista obrigavam a converter à mão entre uma
    etapa e a seguinte."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        spec = d / "assuntos.json"
        spec.write_text(json.dumps({"materia": "Português", "assuntos": ["Crase"]},
                                   ensure_ascii=False), encoding="utf-8")
        out = _rodar_build(d, ["--assuntos", str(spec), "--proprio"])
        assert out.returncode == 0, out.stderr
        txt = (d / "assuntos" / "crase" / "padrao--proprio"
               / "crase--padrao--proprio--TESTE_2026.md").read_text(encoding="utf-8")
        assert 'materia: "Português"' in txt


def test_build_subject_md_exige_mapa_ou_assuntos():
    with tempfile.TemporaryDirectory() as d:
        out = _rodar_build(Path(d), ["--proprio"])
        assert out.returncode != 0
        assert "--mapa" in out.stderr and "--assuntos" in out.stderr


def test_build_subject_md_grava_o_vinculo_com_o_topico():
    """O elo assunto->tópico do edital: a skill lê o mapa para saber quais
    assuntos existem, então ela SABE de que tópico cada um veio — só não
    registrava. Sem isso o site não tem como agrupar por tópico."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        lista = d / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        out = _rodar_build(d, ["--assuntos", str(lista), "--proprio",
                               "--materia", "Português",
                               "--materia-id", "lingua-portuguesa",
                               "--topico-id", "estrutura-morfossintatica",
                               "--topico", "5. Estrutura morfossintática"])
        assert out.returncode == 0, out.stderr
        txt = (d / "assuntos" / "crase" / "padrao--proprio"
               / "crase--padrao--proprio--TESTE_2026.md").read_text(encoding="utf-8")
        assert "materia_id: lingua-portuguesa" in txt
        assert "topico_id: [estrutura-morfossintatica]" in txt
        assert 'topico: ["5. Estrutura morfossintática"]' in txt


def test_build_subject_md_sem_topico_emite_lista_vazia_e_avisa():
    """`[]` é "ainda não vinculado"; `[""]` seria lixo que o leitor teria de
    aprender a ignorar. E a ausência do vínculo tem de ser dita, não suposta."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        lista = d / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        out = _rodar_build(d, ["--assuntos", str(lista), "--proprio",
                               "--materia", "Português"])
        txt = (d / "assuntos" / "crase" / "padrao--proprio"
               / "crase--padrao--proprio--TESTE_2026.md").read_text(encoding="utf-8")
        assert "topico_id: []" in txt and "topico: []" in txt
        assert 'tags: [concurso/aprofundamento, portugues, crase' in txt   # sem item vazio
        assert any("topico-id" in a for a in json.loads(out.stdout)["avisos"])


def _vault_falso_com_vinculos(d: Path, topico_id="criancas"):
    ap = d / "assuntos" / "eca" / "padrao--lei-8069"
    ap.mkdir(parents=True)
    md = ap / "eca--padrao--lei-8069--X.md"
    md.write_text('---\ntitle: "ECA"\nmateria: "Direitos"\nstatus: revisar\n---\n'
                  "Resumo do usuário.\n- [x] feito\n- [ ] aberto\n", encoding="utf-8")
    v = d / "v.json"
    v.write_text(json.dumps({"concurso": "X", "materias": [{
        "materia_id": "direitos-violacoes-vulnerabilidades",
        "pasta_aprofundamento": "direitos-violacoes",
        "mapas_candidatos": [{"slug": "direitos-violacoes-vulnerabilidades",
                              "topicos": [{"id": "criancas", "numero": 1,
                                           "titulo": "Crianças e adolescentes"}]}],
        "assuntos": [{"slug": "eca", "arquivos": [str(md)],
                      "topico_id": [topico_id] if topico_id else []}],
    }]}, ensure_ascii=False), encoding="utf-8")
    return md, v


def _rodar_aplicar(v, *extra):
    return subprocess.run(
        [sys.executable, str(ROOT / "aplicar_vinculos.py"), "--vinculos", str(v)]
        + list(extra), capture_output=True, text=True)


def test_aplicar_vinculos_dry_run_nao_escreve():
    with tempfile.TemporaryDirectory() as d:
        md, v = _vault_falso_com_vinculos(Path(d))
        antes = md.read_text(encoding="utf-8")
        out = _rodar_aplicar(v)
        assert out.returncode == 0, out.stderr
        assert md.read_text(encoding="utf-8") == antes
        assert not md.with_suffix(".bak.md").exists()


def test_aplicar_vinculos_grava_e_preserva_o_trabalho_do_usuario():
    """Dentro desses arquivos mora o resumo escrito à mão e o progresso (os
    checkboxes). O script só acrescenta metadado — corpo passa intacto, e há
    backup porque reescrever arquivo do usuário sem rede é como se perde coisa."""
    with tempfile.TemporaryDirectory() as d:
        md, v = _vault_falso_com_vinculos(Path(d))
        out = _rodar_aplicar(v, "--aplicar")
        assert out.returncode == 0, out.stderr
        txt = md.read_text(encoding="utf-8")
        assert "materia_id: direitos-violacoes-vulnerabilidades" in txt
        assert "topico_id: [criancas]" in txt
        assert 'topico: ["1. Crianças e adolescentes"]' in txt
        assert "Resumo do usuário." in txt
        assert "- [x] feito" in txt and "- [ ] aberto" in txt
        # `.md.bak`, e não `.bak.md`: o collector do site varre `*.md` e escolhe
        # o principal por ordem alfabética — `x.bak.md` vinha ANTES de `x.md` e
        # era servido no lugar do arquivo real, sem o vínculo recém-gravado
        assert md.with_suffix(".md.bak").exists()
        assert not md.with_suffix(".bak.md").exists()
        assert len(list(md.parent.glob("*.md"))) == 1


def test_aplicar_vinculos_recusa_topico_inexistente():
    """Gravar um id que o mapa não tem faria o site agrupar por um tópico que
    não existe — e ninguém veria, porque o assunto simplesmente sumiria da
    lista. Vira pendência ruidosa, com exit code."""
    with tempfile.TemporaryDirectory() as d:
        md, v = _vault_falso_com_vinculos(Path(d), topico_id="topico-inventado")
        out = _rodar_aplicar(v, "--aplicar")
        assert out.returncode == 2
        assert "inexistente" in out.stderr
        assert "materia_id" not in md.read_text(encoding="utf-8")


def test_aplicar_vinculos_aceita_assunto_sem_topico():
    """`[]` é estado legítimo — "ainda não vinculado" — e o site tem um balde
    visível para ele. Não é erro e não pode virar exceção."""
    with tempfile.TemporaryDirectory() as d:
        md, v = _vault_falso_com_vinculos(Path(d), topico_id=None)
        out = _rodar_aplicar(v, "--aplicar")
        assert out.returncode == 0, out.stderr
        assert "topico_id: []" in md.read_text(encoding="utf-8")
        assert "SEM tópico" in out.stdout


def test_parse_id_ainda_le_o_formato_anterior():
    """Vault não migrado não pode ficar ilegível para o site."""
    info = aid.parse_id("detalhado--2f--f1-lei-7716--f2-stf-ado-26")
    assert info["nivel"] == "detalhado"
    assert info["fontes"] == ["lei-7716", "stf-ado-26"]
    assert info["formato"] == "0.3"


def test_nome_base_com_concurso_e_unico_entre_concursos():
    """O Obsidian resolve wikilink por nome: dois concursos com o mesmo livro
    e o mesmo assunto não podem gerar arquivos homônimos."""
    ident = aid.id_aprofundamento(["A Gramática (Pestana)"], "padrao")
    a = aid.nome_base("crase", ident, "SEDES_2026")
    b = aid.nome_base("crase", ident, "BB_2027_PREVISTO")
    assert a != b


def test_id_nao_carrega_informacao_redundante():
    """Contador de fontes e índice posicional não diferenciam nada — não entram."""
    ident = aid.id_aprofundamento(["Lei nº 1/2020", "Lei nº 2/2020"], "padrao")
    assert "2f" not in ident and "f1-" not in ident and "f2-" not in ident


def test_migrador_recusa_pasta_com_dois_md_principais():
    """Regressão: pasta com arcabouço órfão + conteúdo preenchido fazia o migrador
    escolher o primeiro em ordem alfabética, trocando conteúdo por arcabouço."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        pasta = d / "CONCURSOS" / "X_2026" / "m" / "assuntos" / "crase" / "padrao--1f--f1-pestana"
        pasta.mkdir(parents=True)
        fm = ('---\ntitle: "Crase"\nconcurso: "X_2026"\n'
              'localizacao_livro: "L.pdf — págs. 1–9"\nstatus: revisar\n---\n')
        (pasta / "crase--padrao--1f--f1-pestana.md").write_text(fm + "conteudo real\n",
                                                               encoding="utf-8")
        (pasta / "crase--padrao--pestana--X_2026.md").write_text(fm + "{DESENVOLVIMENTO}\n",
                                                                 encoding="utf-8")
        out = subprocess.run(
            [sys.executable, str(ROOT / "migrar_aprofundamentos.py"),
             "--raiz", str(d / "CONCURSOS"), "--dry-run"],
            capture_output=True, text=True)
        rel = json.loads(out.stdout)
        assert rel["resumo"].get("PENDENCIA"), "deveria recusar a pasta ambígua"
        motivos = " ".join(m for i in rel["itens"] for m in i.get("motivos", []))
        assert "mais de um .md principal" in motivos, motivos


# ------------------- renomear_aprof (máquina compartilhada) ------------------- #
def test_migrador_usa_a_mesma_reescrita_de_link_do_modulo():
    """A regra de layout mora num lugar só.

    Copiar a reescrita de wikilink para o outro consumidor reproduziria o modo de
    falha do fix_notebooklm_packs.py: uma cópia que deriva do original e um dia
    acha zero, calada. Identidade de objeto, não igualdade de comportamento —
    para o teste falhar já na cópia, antes de a cópia divergir.
    """
    import migrar_aprofundamentos as migr
    import renomear_aprof as ren
    assert migr.reescrever_referencias is ren.reescrever_referencias
    assert migr.mapa_de_links is ren.mapa_de_links
    assert migr.planejar_movimentos is ren.planejar_movimentos
    assert migr.atualizar_frontmatter is ren.atualizar_frontmatter
    assert migr.PREFIXOS_RENOMEAR is ren.PREFIXOS_RENOMEAR

    import notebooklm_pack as nlp
    assert nlp.frontmatter_sem_linha_vazia is ren.frontmatter_sem_linha_vazia


def test_mapa_de_links_cobre_path_e_stem_nos_tres_finais():
    """O índice referencia por path a partir de 'assuntos/'; o Obsidian, por stem.
    E o pipe aparece cru, escapado (tabela) e ausente (link sem alias)."""
    import renomear_aprof as ren
    de = Path("/v/CONCURSOS/X/m/assuntos/crase/padrao--a/crase--padrao--a--X.md")
    mapa = ren.mapa_de_links([(de, "crase--padrao--a+b--X.md")], "padrao--a+b")

    rel_antigo = "assuntos/crase/padrao--a/crase--padrao--a--X"
    rel_novo = "assuntos/crase/padrao--a+b/crase--padrao--a+b--X"
    for fim in ("|", "\\|", "]]"):
        assert mapa[rel_antigo + fim] == rel_novo + fim, f"path com final {fim!r}"
        assert mapa["[[crase--padrao--a--X" + fim] == "[[crase--padrao--a+b--X" + fim


def test_sidecar_do_notebooklm_viaja_com_o_aprofundamento():
    """`_notebooklm-estado.json` guarda o notebook_id: perdê-lo obriga a recriar o
    notebook do zero. No layout legado-plano ele caía no `continue` de 'arquivo
    alheio' e ficava para trás."""
    import renomear_aprof as ren
    with tempfile.TemporaryDirectory() as d:
        origem = Path(d) / "assuntos" / "crase"
        origem.mkdir(parents=True)
        md = origem / "crase.md"
        md.write_text("---\ntitle: x\n---\n", encoding="utf-8")
        (origem / "_notebooklm-estado.json").write_text("{}", encoding="utf-8")
        (origem / "anotacao-solta.md").write_text("minha", encoding="utf-8")

        movs = dict(ren.planejar_movimentos(origem, md, "crase--padrao--a--X",
                                            formato="legado-plano"))
        nomes = {p.name: novo for p, novo in movs.items()}
        assert nomes.get("_notebooklm-estado.json") == "_notebooklm-estado.json"
        assert "anotacao-solta.md" not in nomes, "arquivo alheio não pode viajar"


def test_gerar_para_pasta_nao_toca_nos_irmaos():
    """Regenerar o pack de UMA pasta não pode espalhar .bak.md pelas outras — foi
    para isso que gerar_para_pasta() saiu de dentro do main()."""
    import notebooklm_pack as nlp
    tpl = (ROOT.parent / "assets/templates/fonte-notebooklm.md.tpl").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as d:
        assunto = Path(d) / "assuntos" / "crase"
        fm = ('---\ntitle: "Crase"\nmateria: "Português"\nconcurso: "X_2026"\n'
              'nivel: padrao\naprofundamento: "{ident}"\n---\n\nResumo real.\n')
        for ident in ("padrao--a", "padrao--b"):
            p = assunto / ident
            p.mkdir(parents=True)
            (p / f"crase--{ident}--X_2026.md").write_text(fm.format(ident=ident),
                                                          encoding="utf-8")

        alvo = assunto / "padrao--a"
        r = nlp.gerar_para_pasta(alvo, assunto, concurso="X_2026", tpl=tpl)
        assert r["estado"] == "gerado", r
        assert (alvo / "_fonte-notebooklm.md").exists()
        assert not (assunto / "padrao--b" / "_fonte-notebooklm.md").exists(), \
            "gerou o pacote do irmão"


# --------------------- ampliar_aprofundamento (fontes novas) --------------------- #
def _vault_aprof(d: Path, *, fontes="Livro A (Alfa)", nivel="padrao",
                 concurso="X_2026", com_midia=False, com_url=False) -> Path:
    """Um aprofundamento montado pelos GERADORES REAIS, dentro de .../CONCURSOS/.

    Fixture montada à mão inventa o que o gerador não produz — o antipadrão que já
    deixou dois defeitos verdes por anos neste repo.
    """
    raiz = d / "CONCURSOS" / concurso / "_COMUM" / "03-APROFUNDAMENTO" / "portugues"
    out = raiz / "assuntos"
    mapa = d / "m.json"
    mapa.write_text(json.dumps({
        "livro": "L.pdf", "materia": "Português",
        "localizacoes": {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}},
    }), encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "build_subject_md.py"),
                        "--mapa", str(mapa), "--out-dir", str(out), "--fontes", fontes,
                        "--nivel", nivel, "--concurso", concurso,
                        "--materia", "Português"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    aprof = next(p for p in (out / "crase").iterdir() if p.is_dir())
    md = next(aprof.glob("crase--*.md"))

    # o arcabouço vem com placeholders; o pacote pula quem não foi preenchido
    txt = md.read_text(encoding="utf-8")
    txt = re.sub(r"\{[A-Z_]{3,}\}", "conteúdo real escrito à mão", txt)
    md.write_text(txt, encoding="utf-8")

    cards = aprof / "cards.json"
    cards.write_text(json.dumps({
        "assunto": "Crase", "materia": "Português",
        "cards": [{"front": "O que é crase?", "back": "Fusão de duas vogais idênticas."}],
    }), encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "flashcards_gen.py"),
                        "--cards", str(cards), "--out-dir", str(aprof),
                        "--aprofundamento", aprof.name, "--concurso", concurso],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                    "--assuntos-dir", str(out), "--concurso", concurso,
                    "--materia", "Português"], capture_output=True, text=True)

    if com_midia:
        (aprof / f"podcast-{md.stem}.m4a").write_bytes(b"audio")
    if com_url:
        pack = aprof / "_fonte-notebooklm.md"
        p = pack.read_text(encoding="utf-8")
        p = p.replace('notebooklm_url: ""',
                      'notebooklm_url: "https://notebook.google.com/notebook/abc-123"')
        p = p.replace("notebooklm_status: nao-criado",
                      'notebooklm_status: criado\nnotebooklm_id: "abc-123"')
        pack.write_text(p, encoding="utf-8")
        # regera para o pacote passar a declarar a mídia que acabou de existir
        subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                        "--assuntos-dir", str(out), "--concurso", concurso,
                        "--materia", "Português"], capture_output=True, text=True)
    return aprof


def _ampliar(aprof: Path, *extra, fonte="Livro B (Beta)"):
    return subprocess.run(
        [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
         "--aprof-dir", str(aprof), "--fonte", fonte, *extra],
        capture_output=True, text=True)


def test_ampliar_renomeia_pasta_e_todos_os_nomes_base():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        assunto = aprof.parent
        r = _ampliar(aprof, "--aplicar")
        novo = assunto / "padrao--alfa+beta"
        assert novo.is_dir(), r.stdout
        assert not aprof.exists(), "o id antigo tem de deixar de existir no modo ampliar"
        nomes = sorted(p.name for p in novo.iterdir())
        assert "crase--padrao--alfa+beta--X_2026.md" in nomes, nomes
        assert "flashcards-crase--padrao--alfa+beta--X_2026.md" in nomes, nomes
        assert "flashcards-crase--padrao--alfa+beta--X_2026.csv" in nomes, nomes
        assert not any("alfa--" in n and "+beta" not in n for n in nomes), nomes


def test_ampliar_renomeia_midia_para_o_pacote_continuar_achando():
    """Se a mídia não viaja com o nome novo, `plano.ja_feito()` não a acha e a
    automação regera áudio/vídeo que já existem — queima de quota.

    A `concurso-notebooklm` não baixa mais mídia (0.7.0), mas a que já está na pasta
    de um vault não migrado conta como recurso JÁ FEITO, achada pelo nome da
    convenção (`{prefixo}-{nota do assunto}`): a pasta é MOVIDA, e o que estiver nela
    vai junto com o nome-base novo. O que mudou é o que conta como "recurso gerado" — ver
    `test_ampliar_marca_como_obsoleto_o_recurso_que_tem_link`."""
    sys.path.insert(0, str(ROOT.parents[1] / "concurso-notebooklm" / "scripts"))
    import pacote as pac_mod
    import plano as plano_mod
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d), com_midia=True, com_url=True)
        _ampliar(aprof, "--aplicar")
        novo = aprof.parent / "padrao--alfa+beta"
        pac = pac_mod.ler(novo / "_fonte-notebooklm.md")
        nome = "podcast-crase--padrao--alfa+beta--X_2026.m4a"
        assert (novo / nome).is_file(), "a mídia não viajou com o nome novo"
        assert "arquivo_podcast" not in pac.campos
        assert nome in plano_mod.ja_feito(pac, "audio"), "a mídia renomeada tem de ser achada"


def test_ampliar_mantem_o_md_principal_como_fonte_do_pacote():
    sys.path.insert(0, str(ROOT.parents[1] / "concurso-notebooklm" / "scripts"))
    import pacote as pac_mod
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        _ampliar(aprof, "--aplicar")
        novo = aprof.parent / "padrao--alfa+beta"
        pac = pac_mod.ler(novo / "_fonte-notebooklm.md")
        _, faltando = pac_mod.resolver_fontes(pac, None)
        assert faltando == [], f"o notebook seria criado sem a fonte principal: {faltando}"


def test_ampliar_preserva_url_e_id_do_notebook():
    """A única informação do pacote que não dá para regerar."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d), com_url=True)
        _ampliar(aprof, "--aplicar")
        pack = (aprof.parent / "padrao--alfa+beta" / "_fonte-notebooklm.md").read_text(
            encoding="utf-8")
        assert "abc-123" in pack, pack[:400]
        assert "padrao--alfa+beta" in pack, "o nome do notebook tem de acompanhar"


def test_ampliar_avisa_da_nota_obsoleta_dentro_do_notebook():
    """`garantir_fontes()` só ADICIONA fonte: o notebook fica com a nota antiga e a
    nova, e o modelo passa a gerar mídia sobre material contraditório."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d), com_url=True)
        antiga = next(aprof.glob("crase--*.md")).name
        r = _ampliar(aprof, "--aplicar")
        rel = json.loads(r.stdout)
        pend = " ".join(p for i in rel["itens"] for p in i.get("pendencias", []))
        assert antiga in pend and "ADICIONA" in pend, pend
        pack = (aprof.parent / "padrao--alfa+beta" / "_fonte-notebooklm.md").read_text(
            encoding="utf-8")
        assert f'notebooklm_fonte_obsoleta: "{antiga}"' in pack, pack[:600]


def test_ampliar_reescreve_wikilink_no_indice_da_materia():
    """O índice vive FORA de assuntos/ e aponta pelo path completo."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        md = next(aprof.glob("crase--*.md"))
        rel = f"assuntos/crase/{aprof.name}/{md.stem}"
        indice = aprof.parents[2] / "00-INDICE-PORTUGUES.md"
        indice.write_text(f"- [[{rel}|Crase]]\n- [[{md.stem}]]\n", encoding="utf-8")
        _ampliar(aprof, "--aplicar")
        txt = indice.read_text(encoding="utf-8")
        assert "padrao--alfa+beta" in txt, txt
        assert "padrao--alfa/" not in txt and "--padrao--alfa--" not in txt, txt


def test_ampliar_recusa_destino_existente():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        (aprof.parent / "padrao--alfa+beta").mkdir()
        r = _ampliar(aprof, "--aplicar")
        assert r.returncode == 2, r.stdout
        assert json.loads(r.stdout)["resumo"].get("CONFLITO") == 1
        assert aprof.exists(), "não pode ter mexido na origem"


def test_ampliar_avisa_permutacao_das_mesmas_fontes():
    """`a+b` e `b+a` seriam dois caminhos para o mesmo conjunto."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        (aprof.parent / "padrao--beta+alfa").mkdir()
        r = _ampliar(aprof, "--aplicar")
        assert r.returncode == 2
        motivos = " ".join(m for i in json.loads(r.stdout)["itens"]
                           for m in i.get("motivos", []))
        assert "outra ordem" in motivos, motivos
        r2 = _ampliar(aprof, "--aplicar", "--permitir-permutacao")
        assert (aprof.parent / "padrao--alfa+beta").is_dir(), r2.stdout


def test_ampliar_dry_run_e_o_padrao():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        antes = sorted(p.name for p in aprof.iterdir())
        r = _ampliar(aprof)
        assert "DRY-RUN" in r.stdout
        assert sorted(p.name for p in aprof.iterdir()) == antes
        assert not (aprof.parent / "padrao--alfa+beta").exists()


def test_ampliar_falha_alto_quando_nao_acha_nada():
    """Sair 0 sem achar nada foi o que escondeu a migração que não rodou."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        r = subprocess.run(
            [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
             "--assuntos-dir", str(aprof.parents[1]),
             "--aprofundamento", "padrao--nao-existe", "--fonte", "X"],
            capture_output=True, text=True)
        assert r.returncode == 1, r.stdout


def test_ampliar_preserva_o_corpo_do_md():
    """Ampliar mexe na identidade, não no texto: o resumo é do usuário."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        md = next(aprof.glob("crase--*.md"))
        corpo_antes = md.read_text(encoding="utf-8").split("\n---\n", 1)[1]
        _ampliar(aprof, "--aplicar")
        novo = next((aprof.parent / "padrao--alfa+beta").glob("crase--*.md"))
        corpo = novo.read_text(encoding="utf-8").split("\n---\n", 1)[1]
        # só o wikilink dos flashcards muda, porque o par dele foi renomeado
        assert corpo.replace("alfa+beta", "alfa") == corpo_antes


def test_ampliar_registra_a_localizacao_da_fonte_nova():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        _ampliar(aprof, "--aplicar", "--localizacao", "Beta — pp. 210 a 240")
        txt = next((aprof.parent / "padrao--alfa+beta").glob("crase--*.md")).read_text(
            encoding="utf-8")
        assert 'localizacao_2: "Beta — pp. 210 a 240"' in txt, txt[:500]
        assert "localizacao_livro:" in txt, "a fonte 1 continua onde estava"


def test_fonte_sem_localizacao_vira_pendencia_e_nao_pagina_inventada():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        r = _ampliar(aprof, "--aplicar")
        pend = " ".join(p for i in json.loads(r.stdout)["itens"]
                        for p in i.get("pendencias", []))
        assert "sem --localizacao" in pend, pend
        txt = next((aprof.parent / "padrao--alfa+beta").glob("crase--*.md")).read_text(
            encoding="utf-8")
        assert "localizacao_2:" not in txt, "não pode inventar ponteiro"


def test_ampliar_rebaixa_status_para_revisar():
    """Declarar-se concluído antes da mescla é afirmação falsa que o site publica."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        md = next(aprof.glob("crase--*.md"))
        md.write_text(md.read_text(encoding="utf-8").replace(
            "status: nao-iniciado", "status: concluido"), encoding="utf-8")
        _ampliar(aprof, "--aplicar")
        txt = next((aprof.parent / "padrao--alfa+beta").glob("crase--*.md")).read_text(
            encoding="utf-8")
        assert 'status: "revisar"' in txt, txt[:400]


def test_derivar_mantem_o_antigo_intacto_e_nao_leva_a_url():
    """O par assimétrico: duas pastas apontando para o mesmo notebook fariam
    `garantir_fontes` subir a nota da variante para dentro do notebook do original."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d), com_midia=True, com_url=True)
        _registrar(aprof, "--recurso", "video", "--link", LINK_B)
        md = next(aprof.glob("crase--*.md"))
        rel = f"assuntos/crase/{aprof.name}/{md.stem}"
        indice = aprof.parents[2] / "00-INDICE-PORTUGUES.md"
        indice.write_text(f"- [[{rel}|Crase]]\n", encoding="utf-8")

        _ampliar(aprof, "--modo", "derivar", "--aplicar")
        novo = aprof.parent / "padrao--alfa+beta"
        assert aprof.is_dir() and novo.is_dir(), "os dois têm de conviver"
        assert "abc-123" in (aprof / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert "abc-123" not in (novo / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        # o recurso é do notebook do ORIGINAL: o link dele não vai para a variante
        assert 'notebooklm_link_video: ""' in (novo / "_fonte-notebooklm.md").read_text(
            encoding="utf-8")
        assert not (novo / "_notebooklm-estado.json").exists()
        assert not list(novo.glob("podcast-*")), "mídia não é copiada por padrão"
        # o wikilink de fora ainda resolve para o original: não se mexe nele
        assert rel in indice.read_text(encoding="utf-8")
        assert 'derivado_de: "padrao--alfa"' in next(novo.glob("crase--*.md")).read_text(
            encoding="utf-8")


def test_ampliar_em_lote_pega_todos_os_assuntos_com_aquele_id():
    """O caso real é a matéria inteira recebendo a mesma segunda fonte."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        assuntos = aprof.parents[1]
        outro = assuntos / "regencia" / "padrao--alfa"
        outro.mkdir(parents=True)
        (outro / "regencia--padrao--alfa--X_2026.md").write_text(
            '---\ntitle: "Regência"\nconcurso: "X_2026"\nnivel: padrao\n'
            'aprofundamento: "padrao--alfa"\nfontes: "Livro A (Alfa)"\n---\nTexto.\n',
            encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
             "--assuntos-dir", str(assuntos), "--aprofundamento", "padrao--alfa",
             "--fonte", "Livro B (Beta)", "--aplicar"], capture_output=True, text=True)
        assert json.loads(r.stdout)["resumo"].get("AMPLIAR") == 2, r.stdout
        assert (assuntos / "crase" / "padrao--alfa+beta").is_dir()
        assert (assuntos / "regencia" / "padrao--alfa+beta").is_dir()


def test_ampliar_em_lote_grava_a_localizacao_de_cada_assunto():
    """O ponteiro é POR ASSUNTO. Um `--localizacao` só gravaria a mesma página nos
    11 assuntos da matéria — que é a página certa de um e errada de dez."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        aprof = _vault_aprof(d)
        assuntos = aprof.parents[1]
        outro = assuntos / "regencia" / "padrao--alfa"
        outro.mkdir(parents=True)
        (outro / "regencia--padrao--alfa--X_2026.md").write_text(
            '---\ntitle: "Regência"\nconcurso: "X_2026"\nnivel: padrao\n'
            'localizacao_livro: "A.pdf — págs. 1–9"\n'
            'aprofundamento: "padrao--alfa"\nfontes: "Livro A (Alfa)"\n---\nTexto.\n',
            encoding="utf-8")
        mapa = _mapa(d, "beta.json", "B.pdf", {
            "Crase": {"paginas": [100, 120], "confianca": "alta", "metodo": "toc"},
            "Regência": {"paginas": [300, 340], "confianca": "alta", "metodo": "toc"},
        })
        r = subprocess.run(
            [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
             "--assuntos-dir", str(assuntos), "--aprofundamento", "padrao--alfa",
             "--fonte", "Livro B (Beta)", "--mapa", str(mapa), "--aplicar"],
            capture_output=True, text=True)
        assert json.loads(r.stdout)["resumo"].get("AMPLIAR") == 2, r.stdout
        crase = next((assuntos / "crase" / "padrao--alfa+beta").glob("crase--*.md")).read_text(
            encoding="utf-8")
        reg = next((assuntos / "regencia" / "padrao--alfa+beta").glob("regencia--*.md")).read_text(
            encoding="utf-8")
        assert 'localizacao_2: "B.pdf — págs. 100–120"' in crase, crase[:500]
        assert 'localizacao_2: "B.pdf — págs. 300–340"' in reg, reg[:500]


def test_ampliar_em_lote_recusa_localizacao_unica():
    """Regressão: o modo em lote ACEITAVA `--localizacao` e gravava o mesmo ponteiro
    em todos os assuntos.

    O teste vizinho cobre o caminho certo (`--mapa`, página por assunto); este cobre
    o errado, que era o único não barrado. Verificado antes da correção: dois
    assuntos numa `--assuntos-dir` recebiam `localizacao_2` idêntica em `crase` e
    `regencia` — a página certa de um e errada do outro. O código só sugeria o
    `--mapa` no texto de ajuda, e sugestão não segura ninguém: é página inventada
    entrando no vault sem virar pendência.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        aprof = _vault_aprof(d)
        assuntos = aprof.parents[1]
        outro = assuntos / "regencia" / "padrao--alfa"
        outro.mkdir(parents=True)
        (outro / "regencia--padrao--alfa--X_2026.md").write_text(
            '---\ntitle: "Regência"\nconcurso: "X_2026"\nnivel: padrao\n'
            'aprofundamento: "padrao--alfa"\nfontes: "Livro A (Alfa)"\n---\nTexto.\n',
            encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
             "--assuntos-dir", str(assuntos), "--aprofundamento", "padrao--alfa",
             "--fonte", "Livro B (Beta)",
             "--localizacao", "B.pdf — págs. 100–120", "--aplicar"],
            capture_output=True, text=True)
        assert r.returncode != 0, r.stdout
        assert "--localizacao não vale no modo em lote" in r.stderr, r.stderr
        assert "--mapa" in r.stderr, r.stderr
        # e nada foi movido: a recusa é ANTES de qualquer escrita
        assert (assuntos / "crase" / "padrao--alfa").is_dir()
        assert not (assuntos / "crase" / "padrao--alfa+beta").exists()


def test_ampliar_alvo_unico_ainda_aceita_localizacao():
    """A recusa é do LOTE. Com `--aprof-dir` há um assunto só, e aí o atalho é
    legítimo — barrar os dois tiraria o caminho que a própria ajuda oferece."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        r = subprocess.run(
            [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
             "--aprof-dir", str(aprof), "--fonte", "Livro B (Beta)",
             "--localizacao", "B.pdf — págs. 100–120", "--aplicar"],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        txt = next((aprof.parent / "padrao--alfa+beta").glob("crase--*.md")).read_text(
            encoding="utf-8")
        assert 'localizacao_2: "B.pdf — págs. 100–120"' in txt, txt[:400]


def test_ampliar_nao_inventa_pagina_para_assunto_fora_do_mapa():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        aprof = _vault_aprof(d)
        mapa = _mapa(d, "beta.json", "B.pdf", {})      # não cobre "Crase"
        r = subprocess.run(
            [sys.executable, str(ROOT / "ampliar_aprofundamento.py"),
             "--aprof-dir", str(aprof), "--fonte", "Livro B (Beta)",
             "--mapa", str(mapa), "--aplicar"], capture_output=True, text=True)
        txt = next((aprof.parent / "padrao--alfa+beta").glob("crase--*.md")).read_text(
            encoding="utf-8")
        assert "localizacao_2:" not in txt, "gravou página de outro assunto"
        pend = " ".join(p for i in json.loads(r.stdout)["itens"]
                        for p in i.get("pendencias", []))
        assert "sem --localizacao" in pend, pend


def test_mapa_e_localizacao_nao_convivem():
    """Teriam de concordar, e não há como saber qual vale."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        aprof = _vault_aprof(d)
        mapa = _mapa(d, "beta.json", "B.pdf", {})
        r = _ampliar(aprof, "--mapa", str(mapa), "--localizacao", "B — p.1")
        assert r.returncode != 0 and "não os dois" in r.stderr, r.stderr


def test_slug_da_fonte_e_sempre_ecoado():
    """slug_suspeito() não acusa slug plausível-e-errado (um PDF com nome corrompido
    deriva `indleycintra`): a defesa é o usuário ver o slug antes de aplicar."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        r = _ampliar(aprof)
        assert "'beta'" in " ".join(json.loads(r.stdout)["slugs_derivados"]), r.stdout


def test_ampliar_recusa_fonte_que_ja_esta_no_aprofundamento():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        r = _ampliar(aprof, "--aplicar", fonte="Livro A (Alfa)")
        assert r.returncode == 2
        assert "já estão neste aprofundamento" in r.stdout


# ----------------------- localização multi-fonte ----------------------- #
def _mapa(d: Path, nome: str, livro: str, locs: dict) -> Path:
    p = d / nome
    p.write_text(json.dumps({"livro": livro, "materia": "Português",
                             "localizacoes": locs}), encoding="utf-8")
    return p


def _build(d: Path, mapas: list, fontes: str, nivel="padrao"):
    cmd = [sys.executable, str(ROOT / "build_subject_md.py"),
           "--out-dir", str(d / "assuntos"), "--fontes", fontes,
           "--nivel", nivel, "--concurso", "X_2026", "--materia", "Português"]
    for m in mapas:
        cmd += ["--mapa", str(m)]
    return subprocess.run(cmd, capture_output=True, text=True)


def test_uma_fonte_gera_o_arquivo_de_sempre():
    """Os 3 slots novos são placeholders de FIM DE LINHA: com uma fonte só têm de
    render vazio e não deixar linha em branco no YAML nem quebrar o blockquote.
    122 arquivos do vault estão na forma singular."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        m = _mapa(d, "m1.json", "L.pdf",
                  {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}})
        assert _build(d, [m], "Livro A (Alfa)").returncode == 0
        txt = next((d / "assuntos" / "crase" / "padrao--alfa").glob("crase--*.md")).read_text(
            encoding="utf-8")
        fm = txt.split("---\n")[1]
        assert "\n\n" not in fm, f"linha em branco no frontmatter:\n{fm}"
        assert "localizacao_2" not in txt
        assert 'localizacao_livro: "L.pdf — págs. 1–9"\nconfianca_localizacao:' in txt
        assert "\n- [ ] Ler as páginas 1–9 do livro\n- [ ] Revisar" in txt
        # o callout continua com exatamente as duas linhas de sempre
        assert "confiança alta).\n> \n" in txt or "confiança alta).\n>\n" in txt, \
            repr(txt[txt.index("> 📍"):][:200])
        assert not re.search(r"\{[A-Z_]{3,}\}", txt.split("## 🎯")[0]), "placeholder solto"


def test_build_subject_aceita_um_mapa_por_fonte():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        m1 = _mapa(d, "m1.json", "Pestana.pdf",
                   {"Crase": {"paginas": [78, 142], "confianca": "alta", "metodo": "toc"}})
        m2 = _mapa(d, "m2.json", "Rosenthal.pdf",
                   {"Crase": {"paginas": [210, 240], "confianca": "media", "metodo": "densidade"}})
        r = _build(d, [m1, m2], "A Gramática (Pestana),Gramática (Rosenthal)")
        assert r.returncode == 0, r.stderr
        txt = next((d / "assuntos" / "crase" / "padrao--pestana+rosenthal").glob(
            "crase--*.md")).read_text(encoding="utf-8")
        assert 'localizacao_livro: "Pestana.pdf — págs. 78–142"' in txt
        assert 'localizacao_2: "Rosenthal.pdf — págs. 210–240"' in txt, txt[:600]
        assert "**Também em:** *Rosenthal.pdf* — páginas **210–240**" in txt
        # um item de checklist por fonte: o progresso do site é contagem de checkbox,
        # e uma caixa só torna "li a segunda fonte" um estado que não existe
        assert "- [ ] Ler as páginas 78–142 do livro\n- [ ] Ler as páginas 210–240 de *Rosenthal.pdf*" in txt


def test_build_subject_recusa_mapa_e_fontes_desalinhados():
    """Pareamento posicional só é confiável se os comprimentos casam: um mapa a
    mais gravaria a página do livro errado."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        locs = {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}}
        m1, m2 = _mapa(d, "m1.json", "A.pdf", locs), _mapa(d, "m2.json", "B.pdf", locs)
        m3 = _mapa(d, "m3.json", "C.pdf", locs)
        r = _build(d, [m1, m2, m3], "Livro A (Alfa),Livro B (Beta)")
        assert r.returncode != 0
        assert "mesma ordem" in r.stderr, r.stderr


def test_assunto_nao_localizado_na_segunda_fonte_nao_some():
    """Omitir seria falso negativo: o leitor não saberia se a fonte não cobre o
    assunto ou se ninguém procurou."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        m1 = _mapa(d, "m1.json", "A.pdf",
                   {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}})
        m2 = _mapa(d, "m2.json", "B.pdf", {})
        assert _build(d, [m1, m2], "Livro A (Alfa),Livro B (Beta)").returncode == 0
        txt = next((d / "assuntos" / "crase" / "padrao--alfa+beta").glob(
            "crase--*.md")).read_text(encoding="utf-8")
        assert 'localizacao_2: "B.pdf — não localizado"' in txt, txt[:600]
        assert "Não localizado em** *B.pdf*" in txt


def test_assunto_que_so_existe_no_segundo_livro_entra():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        m1 = _mapa(d, "m1.json", "A.pdf",
                   {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}})
        m2 = _mapa(d, "m2.json", "B.pdf",
                   {"Regência": {"paginas": [5, 8], "confianca": "alta", "metodo": "toc"}})
        assert _build(d, [m1, m2], "Livro A (Alfa),Livro B (Beta)").returncode == 0
        assert (d / "assuntos" / "regencia" / "padrao--alfa+beta").is_dir()


def test_localizacoes_le_a_forma_singular():
    """Retrocompat passiva: os 122 arquivos de fonte única já são documentos válidos."""
    assert aid.localizacoes({"localizacao_livro": "L.pdf — págs. 1–9"}) == ["L.pdf — págs. 1–9"]
    assert aid.localizacoes({}) == []
    # para no primeiro buraco: localizacao_3 sem a 2 é frontmatter quebrado, e
    # adivinhar a qual fonte o valor pertence seria fingir precisão
    assert aid.localizacoes({"localizacao_livro": "A", "localizacao_3": "C"}) == ["A"]
    assert aid.chave_localizacao(0) == "localizacao_livro"
    assert aid.chave_localizacao(1) == "localizacao_2"


def test_conferir_localizacoes_acusa_fonte_sem_ponteiro():
    """'3 fontes no id, 2 localizações' é a meia-verdade que a regra manda expor."""
    fm = {"localizacao_livro": "A — p.1"}
    avisos = aid.conferir_localizacoes(fm, "padrao--alfa+beta")
    assert avisos and "beta" in avisos[0], avisos
    assert aid.conferir_localizacoes({"localizacao_livro": "A"}, "padrao--alfa") == []
    assert aid.localizacoes_por_fonte(
        {"localizacao_livro": "A", "localizacao_2": "B"},
        "padrao--alfa+beta") == [("alfa", "A"), ("beta", "B")]


def test_pacote_lista_uma_referencia_por_fonte():
    """Num combinado, o recorte de UMA fonte não representa o material."""
    import notebooklm_pack as nlp
    with tempfile.TemporaryDirectory() as d:
        md = Path(d) / "crase--padrao--alfa+beta--X.md"
        md.write_text("x", encoding="utf-8")
        lista = nlp.montar_lista_fontes(
            md, [], {"localizacao_livro": "A.pdf — págs. 1–9",
                     "localizacao_2": "B.pdf — págs. 20–30"})
        assert lista.count("*(Referência)*") == 2, lista
        assert "A.pdf" in lista and "B.pdf" in lista
        assert lista.splitlines()[2].startswith("3."), lista


def test_migrador_nao_rebaixa_um_combinado_a_fonte_unica():
    import migrar_aprofundamentos as migr
    fontes, tipo = migr.fontes_do_assunto(
        {"localizacao_livro": "A.pdf — págs. 1–9", "localizacao_2": "B.pdf — págs. 20–30"})
    assert fontes == ["A.pdf", "B.pdf"] and tipo == "livro", fontes


def _assunto_no_disco(base: Path, corpo: str) -> Path:
    """Um aprofundamento como a skill o cria: pasta `{nivel}--{fonte}` com o `.md`
    de nome-base repetindo o identificador."""
    p = base / "portugues" / "assuntos" / "crase" / "padrao--pestana"
    p.mkdir(parents=True)
    md = p / "crase--padrao--pestana--TESTE_2026.md"
    md.write_text('---\ntitle: "Crase"\nfontes: "Pestana"\n---\n' + corpo,
                  encoding="utf-8")
    return md


def test_assunto_sem_a_secao_de_tarefas_falha_alto():
    """16 assuntos de norma do vault foram escritos com uma estrutura própria
    (`Estrutura da norma`, `Artigos-chave`, `Pegadinhas Quadrix`) que não existe
    em template nenhum, e perderam a seção `📝 Para estudar depois` — onde vivem
    100% das tarefas. Cinco matérias inteiras apareceram no site sem tarefa
    nenhuma, e nada avisou."""
    import validar_assuntos as va
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        md = _assunto_no_disco(base, "## 🧩 Estrutura da norma\n\nTexto.\n")
        assert va.faltantes(md) == ["Para estudar depois"]

        bloco = va.secao_de_tarefas(md, "crase")
        assert "- [ ] Ler Pestana" in bloco, "a leitura sai do `fontes:` declarado"
        assert "flashcards" not in bloco, "sem arquivo de flashcards, sem link morto"
        va.inserir(md, bloco)
        assert va.faltantes(md) == []
        assert "Estrutura da norma" in md.read_text(encoding="utf-8"), \
            "o resumo do usuário não pode ser reescrito"
        # backup em `.md.bak`: `.bak.md` ordenaria ANTES do original e viraria o
        # arquivo principal do aprofundamento
        assert (md.parent / (md.name + ".bak")).exists()
        assert not list(md.parent.glob("*.bak.md"))


def test_link_dos_flashcards_usa_o_arquivo_que_existe():
    """`[[flashcards-crase]]` nasceria morto: o nome real carrega o identificador
    do aprofundamento, que é a convenção que impede dois `crase.md` de colidirem."""
    import validar_assuntos as va
    with tempfile.TemporaryDirectory() as d:
        md = _assunto_no_disco(Path(d), "## 🧩 Estrutura da norma\n\nTexto.\n")
        (md.parent / "flashcards-crase--padrao--pestana--TESTE_2026.md").write_text(
            "cartões", encoding="utf-8")
        bloco = va.secao_de_tarefas(md, "crase")
        assert "[[flashcards-crase--padrao--pestana--TESTE_2026]]" in bloco


# ---------------- fontes: id × frontmatter × notebook ---------------- #
def test_nome_legivel_reproduz_o_id():
    """O `fontes:` tem de ser projeção do id, nunca o contrário.

    Medido no vault: 111 dos 177 `fontes:` reproduzem o id ao passar por
    `slug_fonte`, e 66 NÃO — porque `"…Kotler-e-Keller-14ed…"` deriva `keller`
    (último token significativo) enquanto o id diz `kotler`. Derivar id ← texto é
    ambíguo em obra de dois autores; texto ← id é determinístico.
    """
    import aprofundamento_id as aid
    for slug_fonte_esperado in ("kotler", "pestana", "lei-8742", "res-cnas-109"):
        legivel = aid.nome_legivel(slug_fonte_esperado)
        assert legivel, f"nome vazio para {slug_fonte_esperado}"
        assert aid.slug(legivel).startswith(slug_fonte_esperado.split("-")[0]), \
            f"{slug_fonte_esperado} -> {legivel!r} não volta ao slug"


def test_conferir_fontes_acusa_divergencia_com_o_id():
    """Espelho de `conferir_localizacoes`, para o par (id × campo `fontes:`).

    Sem isto, o campo pode dizer uma coisa e o id outra sem que nada perceba — e
    é do campo que o site tirava a contagem exibida.
    """
    import aprofundamento_id as aid
    assert aid.conferir_fontes({"fontes": "Pestana, Rosenthal"},
                               "padrao--pestana+rosenthal") == []
    assert aid.conferir_fontes({"fontes": "Pestana"},
                               "padrao--pestana+rosenthal"), "1 no campo, 2 no id: devia acusar"
    assert aid.conferir_fontes({"fontes": "Pestana, Rosenthal, Abreu"},
                               "padrao--pestana+rosenthal"), "3 no campo, 2 no id: devia acusar"
    # material próprio: o template grava texto fixo, e isso não é divergência
    assert aid.conferir_fontes({"fontes": "material próprio"}, "padrao--proprio") == []
    # vírgula DENTRO de parênteses não separa fonte — é o mesmo defeito que
    # inflava o selo do site, e reproduzi-lo aqui seria trocar um contador
    # errado por outro. Caso real do vault (`seguranca-cibernetica`):
    assert aid.conferir_fontes(
        {"fontes": "Resolução CMN nº 4.893/2021 (redação vigente, atualizada em 2025)"},
        "padrao--res-cmn-4893") == [], "vírgula em parênteses virou duas fontes"


def test_lei_casa_mesmo_com_numero_formatado_no_corpo():
    """`8.742` no corpo e `8742` no nome do arquivo são a MESMA lei.

    A heurística casava substring crua, então o ponto do milhar quebrava o
    casamento — e o teste que existia escrevia "Lei 8742" sem ponto, mascarando
    o falso negativo. Escrever o número formatado é o normal em texto.
    """
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "lei-8742-1993-loas.pdf").write_bytes(b"%PDF-1.4\n")
        achadas = pack.leis_relacionadas("O art. 20 da Lei nº 8.742/1993 define o BPC.", leis)
        assert "lei-8742-1993-loas.pdf" in achadas, achadas


def test_apelido_consagrado_casa_a_norma():
    """"CDC" é referência à Lei 8.078, e o corpo pode nunca escrever o número.

    Caso real: `produtos-bancarios` cita "CDC" seis vezes e não escreve "8.078"
    nenhuma — a heurística por número deixava o CDC fora do notebook do assunto
    que mais depende dele.
    """
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "lei-8078-1990-cdc.md").write_text("…", encoding="utf-8")
        corpo = "A oferta vincula o fornecedor (CDC, art. 30), e a recusa é abusiva."
        assert pack.leis_relacionadas(corpo, leis) == ["lei-8078-1990-cdc.md"]


def test_sigla_de_orgao_nao_puxa_norma():
    """"BACEN" nomeia o órgão, não a circular que ele editou.

    Sem esta separação, toda menção ao Banco Central arrastava duas circulares
    específicas (7 assuntos do vault), e "SUAS" — o sistema — arrastava a NOB
    (21 assuntos).
    """
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "carta-circular-bacen-4001-2020.md").write_text("…", encoding="utf-8")
        assert pack.leis_relacionadas("Cabe ao BACEN fiscalizar as instituições.",
                                      leis) == []


def test_numero_de_pagina_nao_puxa_lei():
    """Página é número, e número solto não identifica norma.

    Caso real do vault: `ortografia-oficial` do BB cita "Cap. 3 — Ortografia
    105–142" e "(p. 105)" — números de PÁGINA do Pestana. A heurística casava
    `105` com `lei-complementar-105-2001-sigilo-bancario` e mandava a LC do
    sigilo bancário para o notebook de ortografia. O número só vale quando vem
    acompanhado da palavra que o qualifica como norma.
    """
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "lei-complementar-105-2001-sigilo-bancario.pdf").write_bytes(b"%PDF-1.4\n")
        corpo = "Cap. 3 — Ortografia 105–142. Estuda-se por memória (p. 105)."
        assert pack.leis_relacionadas(corpo, leis) == [], \
            "número de página puxou a lei"
        # e a citação de verdade continua casando
        assert pack.leis_relacionadas(
            "Nos termos da Lei Complementar nº 105/2001, o sigilo…", leis) == [
            "lei-complementar-105-2001-sigilo-bancario.pdf"]


def test_artigo_nao_puxa_resolucao_de_mesmo_numero():
    """`art. 109` não é a Resolução CNAS 109."""
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "resolucao-cnas-109-2009-tipificacao.pdf").write_bytes(b"%PDF-1.4\n")
        assert pack.leis_relacionadas("Conforme o art. 109 do estatuto…", leis) == []


def test_ano_no_nome_do_arquivo_nao_casa_sozinho():
    """Arquivo cujo primeiro número É o ano casa com qualquer texto que cite o ano.

    `pnas-2004-texto-integral.pdf` existe no vault e seu primeiro grupo de 3–5
    dígitos é **2004** — então qualquer corpo que mencione o ano 2004, ainda que
    falando de outra coisa, arrastava a PNAS inteira para o notebook.
    """
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "pnas-2004-texto-integral.pdf").write_bytes(b"%PDF-1.4\n")
        achadas = pack.leis_relacionadas(
            "A Constituição de 1988 e o cenário de 2004 mudaram o desenho.", leis)
        assert achadas == [], f"casou só pelo ano: {achadas}"


def _vault_migracao(d: Path) -> Path:
    """Vault mínimo: um concurso, uma lei baixada, um assunto que a cita."""
    conc = d / "T_2026"
    leis = conc / "_COMUM/04-MATERIAIS/leis-baixadas"
    leis.mkdir(parents=True)
    (leis / "lei-8742-1993-loas.pdf").write_bytes(b"%PDF-1.4\n")
    pasta = conc / "_COMUM/03-APROFUNDAMENTO/m/assuntos/bpc/padrao--lei-8742"
    pasta.mkdir(parents=True)
    (pasta / "bpc--padrao--lei-8742--T_2026.md").write_text(
        '---\ntitle: "BPC"\naprofundamento: "padrao--lei-8742"\nnivel: padrao\n'
        'fontes: "Lei nº 8.742/1993"\n---\n\nO art. 20 da Lei nº 8.742/1993 define o BPC.\n',
        encoding="utf-8")
    return conc


def test_migracao_declara_as_leis_sugeridas():
    """A heurística deixa de adivinhar a cada geração: a decisão fica gravada."""
    import migrar_fontes_notebook as mig
    with tempfile.TemporaryDirectory() as d:
        conc = _vault_migracao(Path(d))
        achados = mig.varrer(conc)
        assert len(achados) == 1, achados
        assert achados[0]["sugeridas"] == ["lei-8742-1993-loas.pdf"], achados[0]
        mig.gravar_campo(achados[0]["md"], achados[0]["sugeridas"])
        txt = achados[0]["md"].read_text(encoding="utf-8")
        assert "fontes_notebook: [lei-8742-1993-loas.pdf]" in txt, txt[:300]
        assert achados[0]["md"].with_name(achados[0]["md"].name + ".bak").exists()


def test_migracao_e_idempotente_e_nao_sobrescreve_decisao():
    """Rodar duas vezes não pode apagar o que a pessoa declarou à mão.

    Depois da primeira passada o campo existe; a segunda tem de VER isso e não
    tocar — senão a decisão humana é substituída pelo palpite da heurística a
    cada execução.
    """
    import migrar_fontes_notebook as mig
    with tempfile.TemporaryDirectory() as d:
        conc = _vault_migracao(Path(d))
        a1 = mig.varrer(conc)
        mig.gravar_campo(a1[0]["md"], a1[0]["sugeridas"])
        a2 = mig.varrer(conc)
        assert a2[0]["ja_declarado"] is True, a2[0]
        assert a2[0]["sugeridas"] == [], "não devia nem calcular sugestão"
        # e uma decisão manual de "só a nota" sobrevive
        md = a2[0]["md"]
        md.write_text(md.read_text(encoding="utf-8")
                      .replace("fontes_notebook: [lei-8742-1993-loas.pdf]",
                               "fontes_notebook: []"), encoding="utf-8")
        a3 = mig.varrer(conc)
        assert a3[0]["ja_declarado"] is True, "`[]` é decisão, não ausência"


def test_migracao_falha_alto_sem_alvo():
    """Varrer e não achar nada é falha, não sucesso."""
    import migrar_fontes_notebook as mig
    with tempfile.TemporaryDirectory() as d:
        sys.argv = ["m", "--concurso-dir", d]
        assert mig.main() == 2


def test_fontes_notebook_le_lista_yaml_com_colchetes():
    """As duas skills leem o MESMO campo, e precisam ler igual.

    A `concurso-publica` usa `lista_yaml`, que tolera `[a, b]`; aqui o split era
    direto, então um campo gravado no formato YAML inline virava `['[a.pdf',
    'b.pdf]']` — nomes com colchete que nunca casariam com arquivo em disco, e a
    falha seria silenciosa (viraria "fonte faltando" sem motivo aparente).
    """
    import notebooklm_pack as pack
    esperado = ["a.pdf", "b.pdf"]
    for valor in ("a.pdf, b.pdf", "[a.pdf, b.pdf]", '["a.pdf", "b.pdf"]'):
        achado = pack.leis_relacionadas("x", None, fm={"fontes_notebook": valor})
        assert achado == esperado, f"{valor!r} -> {achado}"


def test_mesma_norma_em_md_e_pdf_entra_uma_vez_so():
    """`.md` e `.pdf` da mesma norma são o mesmo texto, não duas fontes.

    Medido: 9 pacotes do vault sobem a mesma norma duas vezes — um deles manda 9
    fontes que são a nota + 4 leis × 2 containers. O `.md` vence: é texto puro,
    menor, e o modelo ingere melhor.
    """
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        (leis / "lei-13709-2018-lgpd.md").write_text("# LGPD\n", encoding="utf-8")
        (leis / "lei-13709-2018-lgpd.pdf").write_bytes(b"%PDF-1.4\n")
        achadas = pack.leis_relacionadas("Conforme a Lei nº 13.709/2018 (LGPD).", leis)
        assert achadas == ["lei-13709-2018-lgpd.md"], achadas


def test_fontes_notebook_declarado_vence_a_heuristica():
    """Declaração explícita substitui adivinhação — a heurística vira sugestão."""
    import notebooklm_pack as pack
    with tempfile.TemporaryDirectory() as d:
        leis = Path(d) / "leis"
        leis.mkdir()
        for n in ("lei-8742-1993-loas.pdf", "resolucao-cnas-109-2009-tipificacao.pdf"):
            (leis / n).write_bytes(b"%PDF-1.4\n")
        fm = {"fontes_notebook": "resolucao-cnas-109-2009-tipificacao.pdf"}
        achadas = pack.leis_relacionadas("Lei nº 8.742/1993 e mais texto.", leis, fm=fm)
        assert achadas == ["resolucao-cnas-109-2009-tipificacao.pdf"], achadas


def test_validador_falha_quando_nao_acha_nada():
    """Varrer e sair com sucesso sobre zero arquivos é o defeito do
    `fix_notebooklm_packs`, que achava 0 dos 158 pacotes e passava."""
    import validar_assuntos as va
    with tempfile.TemporaryDirectory() as d:
        assert va.varrer(Path(d)) == []
        r = subprocess.run([sys.executable, str(ROOT / "validar_assuntos.py"),
                            "--concurso-dir", d], capture_output=True, text=True)
        assert r.returncode == 2, r.stdout + r.stderr
        assert "nenhum aprofundamento" in r.stderr


def test_ponteiro_que_cobre_o_documento_inteiro_vira_pendencia():
    """Regressão: `pp. 1–9` num documento de 9 páginas saía LIMPO.

    Medido na Lei 11.340: a densidade devolveu essa faixa para 8 dos 10 assuntos, e
    nenhum virou pendência — só `confianca: baixa` gerava uma, e por densidade o
    teto é `media` quando o score passa de 0.35. Ponteiro que aponta para tudo é
    ausência de localização com aparência de localização, que é pior do que "não
    encontrado": o "não encontrado" pelo menos avisa.
    """
    import book_index as bi
    loc = {"paginas": [1, 9], "confianca": bi.CONF_MEDIA, "metodo": "densidade"}
    motivo = bi.rebaixar_se_cobre_tudo(loc, 9)
    assert motivo, "cobrir 9 de 9 páginas tem de virar pendência"
    assert loc["confianca"] == bi.CONF_BAIXA, loc
    assert "100%" in motivo and "9 págs" in motivo, motivo


def test_ponteiro_util_nao_e_rebaixado():
    """Ausente, vazio e desconhecido são três coisas: faixa estreita continua boa."""
    import book_index as bi
    loc = {"paginas": [10, 20], "confianca": bi.CONF_ALTA, "metodo": "toc"}
    assert bi.rebaixar_se_cobre_tudo(loc, 300) == ""
    assert loc["confianca"] == bi.CONF_ALTA
    # e o limiar não é "qualquer coisa grande": 7 de 10 ainda passa
    loc2 = {"paginas": [1, 7], "confianca": bi.CONF_MEDIA, "metodo": "densidade"}
    assert bi.rebaixar_se_cobre_tudo(loc2, 10) == ""


def test_copia_do_aprofundamento_id_nao_divergiu():
    """O guard existia numa skill só — e o arquivo afirmava existir nas duas.

    `aprofundamento_id.py` é fonte de verdade AQUI e tem cópia sincronizada na
    `concurso-publica`. O cabeçalho da cópia diz "há teste de smoke nas duas skills
    que falha se as cópias divergirem"; havia em uma. Quem editasse o original e
    rodasse só esta suíte — o caminho natural, já que o original mora aqui — passava
    verde deixando o site lendo uma estrutura diferente da que esta skill escreve.

    A comparação começa em `NIVEIS = ` porque a cópia tem 10 linhas de cabeçalho
    próprias, dizendo que é cópia.
    """
    daqui = ROOT / "aprofundamento_id.py"
    # parents: [0]=tests [1]=scripts [2]=concurso-aprofunda [3]=skills [4]=repo
    aqui_ = Path(__file__).resolve()
    candidatos = [aqui_.parents[3] / "concurso-publica" / "scripts" / "aprofundamento_id.py",
                  aqui_.parents[4] / "skills" / "concurso-publica" / "scripts" / "aprofundamento_id.py"]
    copia = next((c for c in candidatos if c.exists()), None)
    if copia is None:
        return                      # skill instalada sem a irmã: nada a comparar

    def corpo(p):
        txt = p.read_text(encoding="utf-8")
        return txt[txt.find("NIVEIS = "):]

    assert corpo(daqui) == corpo(copia), (
        "aprofundamento_id.py divergiu entre concurso-aprofunda e concurso-publica; "
        "edite o original (esta skill) e copie por cima da cópia")


# ------------------- escritas destrutivas (0.18.0) ------------------- #
def _aprof_com_localizacao_faltando(d: Path) -> Path:
    """Duas fontes no id e UM mapa: é o que o `build_subject_md.py` gera quando só a
    primeira fonte foi indexada — e a forma dos 13 aprofundamentos do vault que o
    validador acusa sem que lhes falte seção nenhuma (`padrao--samu-sp+cruz-vermelha`,
    `padrao--lc-94+dec-7469`)."""
    m = _mapa(d, "m1.json", "A.pdf",
              {"Crase": {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}})
    r = _build(d, [m], "Livro A (Alfa),Livro B (Beta)")
    assert r.returncode == 0, r.stderr
    return next((d / "assuntos" / "crase" / "padrao--alfa+beta").glob("crase--*.md"))


def _validar(d: Path, *extra):
    return subprocess.run([sys.executable, str(ROOT / "validar_assuntos.py"),
                           "--materia-dir", str(d), *extra],
                          capture_output=True, text=True)


def test_corrigir_nao_duplica_a_secao_que_ja_existe():
    """Regressão: `--corrigir` acrescentava a seção de tarefas a TODO arquivo acusado.

    Seção ausente e incoerência de frontmatter chegavam numa lista só, e o laço
    chamava `inserir()` para qualquer item dela. Os 13 aprofundamentos do vault que
    só têm localização faltando ganhariam uma segunda `📝 Para estudar depois` a
    cada execução (1 → 2 → 3), com saída 0 e "✓ seção acrescentada".
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        md = _aprof_com_localizacao_faltando(d)
        # o usuário já estudou: uma caixa marcada na seção que NÃO pode ser duplicada
        md.write_text(md.read_text(encoding="utf-8").replace(
            "- [ ] Resolver questões", "- [x] Resolver questões"), encoding="utf-8")
        antes = md.read_text(encoding="utf-8")
        assert antes.count("Para estudar depois") == 1 and "- [x] Resolver" in antes

        for rodada in (1, 2):                      # e rodar de novo não muda nada
            r = _validar(d, "--corrigir")
            assert md.read_text(encoding="utf-8") == antes, \
                f"rodada {rodada}: o arquivo foi reescrito sem lhe faltar seção"
            assert not list(md.parent.glob("*.bak")), "backup de uma escrita indevida"
            # o que ele não sabe consertar é DITO, e a saída não finge sucesso
            assert r.returncode == 1, (rodada, r.returncode, r.stdout)
            assert "sem ponteiro de página" in r.stdout
            assert "NÃO corrigido" in r.stdout
            assert "seção acrescentada" not in r.stdout


def test_corrigir_insere_so_a_secao_que_falta_e_e_idempotente():
    """Falta a seção E há incoerência: uma se conserta, a outra se reporta."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        md = _aprof_com_localizacao_faltando(d)
        txt = md.read_text(encoding="utf-8")
        # escrito fora do template: a seção de tarefas sumiu, o rodapé ficou
        ini, fim = txt.index("## 📝 Para estudar depois"), txt.index("\n---\n<!-- fonte-notebooklm")
        md.write_text(txt[:ini].rstrip("\n") + "\n" + txt[fim:], encoding="utf-8")
        original = md.read_bytes()

        r = _validar(d, "--corrigir")
        depois = md.read_text(encoding="utf-8")
        assert depois.count("## 📝 Para estudar depois") == 1
        assert depois.index("Para estudar depois") < depois.index("<!-- fonte-notebooklm")
        assert "seção acrescentada" in r.stdout and "NÃO corrigido" in r.stdout
        assert r.returncode == 1, "a localização que falta continua faltando"
        assert md.with_name(md.name + ".bak").read_bytes() == original

        r2 = _validar(d, "--corrigir")
        assert md.read_text(encoding="utf-8") == depois, "a 2ª rodada mexeu no arquivo"
        assert not md.with_name(md.name + ".2.bak").exists(), "backup sem escrita"
        assert "seção acrescentada" not in r2.stdout and r2.returncode == 1


def test_corrigir_sai_0_quando_conserta_tudo_e_a_ajuda_diz_o_backup_certo():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        md = _assunto_no_disco(d, "## 🧩 Estrutura da norma\n\nTexto.\n")
        assert _validar(d).returncode == 1
        r = _validar(d, "--corrigir")
        assert r.returncode == 0, r.stdout
        assert f"backup em {md.name}.bak" in r.stdout
        r2 = _validar(d, "--corrigir")
        assert r2.returncode == 0 and "0 com pendência" in r2.stdout
    # a ajuda prometia `.bak.md`, que é justamente o nome que o código evita
    ajuda = subprocess.run([sys.executable, str(ROOT / "validar_assuntos.py"), "--help"],
                           capture_output=True, text=True).stdout
    assert ".bak.md" not in ajuda and ".md.bak" in ajuda, ajuda


def test_inserir_recusa_secao_que_ja_existe():
    """A conferência mora em `inserir()`, não só em quem chama: foi o chamador que
    errou. Vale também para a seção escrita um nível abaixo (`###`)."""
    import validar_assuntos as va
    with tempfile.TemporaryDirectory() as d:
        md = _assunto_no_disco(Path(d), "### 📝 Para estudar depois\n\n- [x] Ler\n")
        antes = md.read_bytes()
        assert va.faltantes(md) == []
        assert va.inserir(md, va.secao_de_tarefas(md, "crase")) is None
        assert md.read_bytes() == antes and not list(md.parent.glob("*.bak"))


def test_build_subject_md_segundo_forcar_nao_apaga_o_resumo_original():
    """Regressão: o backup tinha nome fixo (`.md.bak`) e era gravado por cima.

    O 1º `--forcar` guardava o resumo; o 2º guardava, no MESMO arquivo, o arcabouço
    que o 1º tinha gerado — e a única cópia do texto escrito à mão deixava de existir.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        lista = d / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        args = ["--assuntos", str(lista), "--proprio", "--materia", "Português"]
        assert _rodar_build(d, args).returncode == 0
        alvo = (d / "assuntos" / "crase" / "padrao--proprio"
                / "crase--padrao--proprio--TESTE_2026.md")
        alvo.write_text(alvo.read_text(encoding="utf-8").replace(
            "{RESUMO}", "Resumo que levou horas para escrever."), encoding="utf-8")

        r1 = json.loads(_rodar_build(d, args + ["--forcar"]).stdout)
        r2 = json.loads(_rodar_build(d, args + ["--forcar"]).stdout)
        bak1, bak2 = alvo.with_name(alvo.name + ".bak"), alvo.with_name(alvo.name + ".2.bak")
        assert "Resumo que levou horas" in bak1.read_text(encoding="utf-8"), \
            "o 2º --forcar gravou por cima do backup do resumo original"
        assert "{RESUMO}" in bak2.read_text(encoding="utf-8")
        # o nome deixou de ser previsível, então o relatório diz onde foi parar
        assert r1["backups"] == [str(bak1)] and r2["backups"] == [str(bak2)], (r1, r2)


def test_backup_de_um_script_nao_apaga_o_de_outro():
    """Cinco scripts gravavam o backup do `.md` principal no MESMO nome fixo.

    `--forcar` no arcabouço e depois qualquer um dos outros deixava no `.md.bak` a
    versão já regenerada. O nome agora sai de `backup.py` em todos.
    """
    import migrar_fontes_notebook as mig
    # validar_assuntos --corrigir
    with tempfile.TemporaryDirectory() as d:
        md = _assunto_no_disco(Path(d), "## 🧩 Estrutura da norma\n\nTexto.\n")
        bak = md.with_name(md.name + ".bak")
        bak.write_text("RESUMO ORIGINAL", encoding="utf-8")
        antes = md.read_bytes()
        assert _validar(Path(d), "--corrigir").returncode == 0
        assert bak.read_text(encoding="utf-8") == "RESUMO ORIGINAL", "validar_assuntos"
        assert md.with_name(md.name + ".2.bak").read_bytes() == antes
    # migrar_fontes_notebook
    with tempfile.TemporaryDirectory() as d:
        achado = mig.varrer(_vault_migracao(Path(d)))[0]
        md = achado["md"]
        bak = md.with_name(md.name + ".bak")
        bak.write_text("RESUMO ORIGINAL", encoding="utf-8")
        antes = md.read_bytes()
        mig.gravar_campo(md, achado["sugeridas"])
        assert bak.read_text(encoding="utf-8") == "RESUMO ORIGINAL", "migrar_fontes_notebook"
        assert md.with_name(md.name + ".2.bak").read_bytes() == antes
    # aplicar_vinculos --aplicar
    with tempfile.TemporaryDirectory() as d:
        md, v = _vault_falso_com_vinculos(Path(d))
        bak = md.with_name(md.name + ".bak")
        bak.write_text("RESUMO ORIGINAL", encoding="utf-8")
        antes = md.read_bytes()
        assert _rodar_aplicar(v, "--aplicar").returncode == 0
        assert bak.read_text(encoding="utf-8") == "RESUMO ORIGINAL", "aplicar_vinculos"
        assert md.with_name(md.name + ".2.bak").read_bytes() == antes
        assert len(list(md.parent.glob("*.md"))) == 1, "backup não pode terminar em .md"


def test_o_nome_do_backup_mora_num_lugar_so():
    """A regra "não pega por analogia": cada script montava o nome do backup por
    conta própria, e foi assim que cinco deles sobrescreviam. Quem precisa de backup
    importa de `backup.py` — e nenhum outro script volta a montar o nome na mão."""
    import backup
    import flashcards_gen
    import migrar_baralhos
    assert flashcards_gen.caminho_de_backup is backup.caminho_de_backup
    assert migrar_baralhos.caminho_de_backup is backup.caminho_de_backup
    na_mao = re.compile(r'with_suffix\("\.md\.bak"\)|name \+ "\.bak"\)\.write')
    culpados = [p.name for p in sorted(ROOT.glob("*.py"))
                if p.name != "backup.py" and na_mao.search(p.read_text(encoding="utf-8"))]
    assert not culpados, f"backup com nome montado na mão (sobrescreve): {culpados}"
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "x.md"
        f.write_text("1", encoding="utf-8")
        nomes = []
        for conteudo in ("2", "3", "4"):
            nomes.append(backup.guardar(f).name)
            f.write_text(conteudo, encoding="utf-8")
        assert nomes == ["x.md.bak", "x.md.2.bak", "x.md.3.bak"], nomes
        assert (Path(d) / "x.md.bak").read_text(encoding="utf-8") == "1", "o original"


# Dois endereços de recurso, um por host aceito. O primeiro carrega tudo o que um
# leitor de frontmatter por linha poderia estragar: `?`, `=`, `&` e `#`.
LINK_A = "https://notebooklm.google.com/notebook/abc-123?artifactId=a1&hl=pt-BR#audio"
LINK_B = "https://notebook.google.com/notebook/abc-123/audio/2"
# O pacote como a 0.18.0 o gerava (quatro recursos, `arquivo_*`, checklist): saída
# real do gerador antigo, congelada. O vault tem pacotes assim até serem regenerados.
PACOTE_V1 = Path(__file__).resolve().parent / "fixture-pacote-0.18.0.md"


def _registrar(pasta: Path, *args):
    """Roda o registrador. Devolve (exit code, o JSON) — e confere que a saída é
    UMA linha, que é o que um chamador automático vai ler."""
    r = subprocess.run([sys.executable, str(ROOT / "registrar_recurso.py"),
                        "--pasta", str(pasta), *args], capture_output=True, text=True)
    linhas = r.stdout.strip().split("\n")
    assert len(linhas) == 1, (r.stdout, r.stderr)
    return r.returncode, json.loads(linhas[0])


def _regerar_pack(aprof: Path) -> dict:
    r = subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                        "--assuntos-dir", str(aprof.parents[1]), "--concurso", "X_2026",
                        "--materia", "Português"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _mudar_o_assunto(aprof: Path, titulo: str) -> None:
    """Muda o título do assunto — o que faz o pacote inteiro (nome do notebook,
    prompts, perguntas) precisar ser regenerado."""
    md = next(aprof.glob("crase--*.md"))
    md.write_text(re.sub(r'^title: ".*"$', f'title: "{titulo}"',
                         md.read_text(encoding="utf-8"), count=1, flags=re.M),
                  encoding="utf-8")


def test_regerar_pack_guarda_todas_as_geracoes_do_backup():
    """Regressão: `_fonte-notebooklm.bak.md` era sobrescrito a cada regeneração.

    A 2ª regeneração destruía a única cópia do pacote original. O `.bak.md` segue
    sendo o backup MAIS RECENTE (há leitores que dependem desse nome exato); o que
    já estava nele desce para `_fonte-notebooklm.md.bak`, `.md.2.bak`…
    """
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        geracoes = []
        for n, titulo in ((1, "Crase I"), (2, "Crase II"), (3, "Crase III")):
            pack.write_text(pack.read_text(encoding="utf-8") + f"\nANOTACAO-{n}\n",
                            encoding="utf-8")
            geracoes.append(pack.read_bytes())
            _mudar_o_assunto(aprof, titulo)
            rel = _regerar_pack(aprof)
            assert rel["gerados"] == 1, rel
            assert rel["backups"] == [str(aprof / "_fonte-notebooklm.bak.md")]
        assert (aprof / "_fonte-notebooklm.bak.md").read_bytes() == geracoes[2], "a mais recente"
        assert (aprof / "_fonte-notebooklm.md.bak").read_bytes() == geracoes[0], \
            "a 2ª regeneração destruiu o pacote original"
        assert (aprof / "_fonte-notebooklm.md.2.bak").read_bytes() == geracoes[1]
        assert rel["backups_anteriores"] == [str(aprof / "_fonte-notebooklm.md.2.bak")]
        # nenhuma geração nova termina em `.md`: apareceria no Obsidian e no site
        assert sorted(p.name for p in aprof.glob("_fonte-notebooklm*.md")) == [
            "_fonte-notebooklm.bak.md", "_fonte-notebooklm.md"]
        import notebooklm_pack as nlp
        assert nlp.arquivo_principal(aprof).name.startswith("crase--")


def test_regerar_pack_sem_mudanca_nao_reescreve_nem_com_link_registrado():
    """Regerar sem ter mudado nada no assunto não pode reescrever o pacote.

    Era a caixa marcada do checklist que fazia o pacote contar como "mudou"; o
    checklist saiu, e o que o usuário passa a gravar no pacote é o LINK de cada
    recurso. Vale a mesma garantia: link registrado não faz o pacote ser reescrito
    (nem espalha `.bak.md`), e quando o assunto muda de verdade o link volta.
    """
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        assert "- [ ]" not in pack.read_text(encoding="utf-8"), \
            "o pacote não tem mais caixa para marcar"
        rc, _ = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        assert rc == 0
        registrado = pack.read_bytes()

        # 1) nada mudou no assunto: o pacote não pode nem ser reescrito
        rel = _regerar_pack(aprof)
        assert pack.read_bytes() == registrado, "regerar sem mudança mexeu no pacote"
        assert rel["gerados"] == 0 and rel["inalterados"] == 1, rel
        assert not (aprof / "_fonte-notebooklm.bak.md").exists()

        # 2) o assunto mudou: o pacote é regenerado, e o link e o estado voltam
        _mudar_o_assunto(aprof, "Crase revisada")
        rel = _regerar_pack(aprof)
        novo = pack.read_text(encoding="utf-8")
        assert "Crase revisada" in novo, "não regenerou"
        assert f'notebooklm_link_audio: "{LINK_A}"' in novo
        assert "notebooklm_status: criado" in novo
        assert novo.count("notebooklm_link_audio:") == 1, "chave de link duplicada"


def test_caixa_marcada_no_pacote_antigo_nao_some_calada():
    """O checklist de seis caixas saiu do pacote ("gerado e salvo" — nada mais é
    salvo). Quem marcou caixa num pacote ANTIGO não tem mais onde recebê-la de
    volta: a marcação vai no JSON (`marcacoes_nao_reaplicadas`) e fica no backup.

    O pacote antigo é a saída real do gerador da 0.18.0, congelada no fixture."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        txt = PACOTE_V1.read_text(encoding="utf-8")
        assert txt.count("- [ ] ") == 6, "o fixture não é o pacote de seis caixas"
        txt = txt.replace("- [ ] Notebook criado com as fontes",
                          "- [x] Notebook criado com as fontes ✅ 2026-11-02")
        txt = txt.replace("- [ ] 🎧 Podcast gerado e salvo", "- [x] 🎧 Podcast gerado e salvo")
        txt = txt.replace('notebooklm_url: ""',
                          'notebooklm_url: "https://notebooklm.google.com/notebook/abc"')
        txt = txt.replace("notebooklm_status: nao-criado", 'notebooklm_status: "completo"')
        pack.write_text(txt, encoding="utf-8")

        rel = _regerar_pack(aprof)
        novo = pack.read_text(encoding="utf-8")
        assert rel["gerados"] == 1 and rel["marcacoes_preservadas"] == 0, rel
        assert rel["marcacoes_nao_reaplicadas"] == {str(pack): [
            "- [x] Notebook criado com as fontes ✅ 2026-11-02",
            "- [x] 🎧 Podcast gerado e salvo"]}, rel
        assert "- [x]" in (aprof / "_fonte-notebooklm.bak.md").read_text(encoding="utf-8")
        # o pacote antigo vira o novo sem perder o que só ele sabia
        assert "- [" not in novo and "Arquivos gerados" not in novo
        assert 'notebooklm_url: "https://notebooklm.google.com/notebook/abc"' in novo
        # estado antigo, gravado ENTRE ASPAS, continua o que era: traduzi-lo é da migração
        assert "notebooklm_status: completo" in novo
        assert len(_blocos_de_prompt(novo)) == 6


def test_marcacao_sem_tarefa_correspondente_e_reportada():
    """Tarefa marcada cujo texto não existe no pacote novo não se inventa em lugar
    nenhum — e também não some calada: vai no JSON, e fica no backup."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        pack.write_text(pack.read_text(encoding="utf-8")
                        + "\n- [x] Ouvir o podcast no ônibus\n", encoding="utf-8")
        _mudar_o_assunto(aprof, "Crase revisada")
        rel = _regerar_pack(aprof)
        assert rel["marcacoes_nao_reaplicadas"] == {
            str(pack): ["- [x] Ouvir o podcast no ônibus"]}, rel
        assert "Ouvir o podcast" in (aprof / "_fonte-notebooklm.bak.md").read_text(
            encoding="utf-8")


def test_geracoes_do_backup_do_pacote_viajam_e_nao_sao_derivadas():
    """Os nomes novos (`_fonte-notebooklm.md.bak`, `.md.2.bak`) têm de receber o
    mesmo tratamento que `_fonte-notebooklm.bak.md` já tinha por nome exato."""
    import renomear_aprof as ren
    with tempfile.TemporaryDirectory() as d:
        # legado plano: só viaja o que pertence ao aprofundamento
        origem = Path(d) / "assuntos" / "crase"
        origem.mkdir(parents=True)
        md = origem / "crase.md"
        md.write_text("---\ntitle: x\n---\n", encoding="utf-8")
        for nome in ("_fonte-notebooklm.md.bak", "_fonte-notebooklm.md.2.bak"):
            (origem / nome).write_text("g", encoding="utf-8")
        nomes = {p.name: novo for p, novo in ren.planejar_movimentos(
            origem, md, "crase--padrao--a--X", formato="legado-plano")}
        assert nomes.get("_fonte-notebooklm.md.bak") == "_fonte-notebooklm.md.bak"
        assert nomes.get("_fonte-notebooklm.md.2.bak") == "_fonte-notebooklm.md.2.bak"
    with tempfile.TemporaryDirectory() as d:
        # derivar: o backup do pacote do original guarda a URL do notebook DELE
        aprof = _vault_aprof(Path(d), com_url=True)
        (aprof / "_fonte-notebooklm.md.bak").write_text("abc-123", encoding="utf-8")
        _ampliar(aprof, "--modo", "derivar", "--aplicar")
        novo = aprof.parent / "padrao--alfa+beta"
        assert novo.is_dir()
        assert sorted(p.name for p in novo.glob("_fonte-notebooklm*")) == [
            "_fonte-notebooklm.md"], sorted(p.name for p in novo.iterdir())


def test_reuse_finder_localizacao_vazia_nao_casa_com_livro_nenhum():
    """Regressão: `"" in norm(livro)` é sempre verdadeiro.

    Aprofundamento de norma e material próprio não têm `localizacao_livro` — 42 dos
    177 do vault — e todos saíam como "já aprofundado com este mesmo livro", para
    QUALQUER livro. O fixture é a saída real do `build_subject_md.py --proprio`.
    """
    import reuse_finder as rf
    assert rf.livro_bate("", "Gramatica-Pestana.pdf") is False
    assert rf.livro_bate("Pestana.pdf — págs. 1–9", "") is False
    assert rf.livro_bate("Pestana.pdf — págs. 1018–1045", "Pestana.pdf") is True
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        lista = d / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        out = d / "CONCURSOS" / "SEDES_2026" / "_COMUM" / "03-APROFUNDAMENTO" / "p" / "assuntos"
        r = subprocess.run([sys.executable, str(ROOT / "build_subject_md.py"),
                            "--assuntos", str(lista), "--proprio", "--out-dir", str(out),
                            "--concurso", "SEDES_2026", "--materia", "Português"],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        md = out / "crase" / "padrao--proprio" / "crase--padrao--proprio--SEDES_2026.md"
        txt = re.sub(r"\{[A-Z_]{3,}\}", "conteúdo real", md.read_text(encoding="utf-8"))
        md.write_text(txt.replace("status: nao-iniciado", "status: concluido"),
                      encoding="utf-8")
        assert "localizacao_livro" not in txt, "o fixture deixou de ser o caso vazio"

        assuntos = d / "a.json"
        assuntos.write_text(json.dumps({"assuntos": ["Crase"]}), encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "reuse_finder.py"),
                            "--vault-concursos", str(d / "CONCURSOS"),
                            "--livro", "Gramatica-Pestana.pdf", "--assuntos", str(assuntos),
                            "--concurso-atual", "BB_2027_PREVISTO"],
                           capture_output=True, text=True)
        rel = json.loads(r.stdout)
        assert rel["reaproveitaveis"] == {}, \
            f"material sem livro casou com um livro: {rel['reaproveitaveis']}"
        assert rel["sem_fonte"] == ["Crase"]


# ------------------- recursos do NotebookLM por link (0.19.0) ------------------- #
def test_link_do_recurso_so_https_e_host_exato():
    """A regra de endereço, que vale para quem grava e para quem lê.

    "Host exatamente" é o que impede o botão "Abrir" do site de levar para outro
    lugar: subdomínio forjado, credencial antes do `@`, porta, e a barra invertida —
    que o navegador lê como `/` e o `urlsplit` lê como parte do host.
    """
    import recursos_notebooklm as rnb
    bons = [LINK_A, LINK_B,
            "https://notebooklm.google.com/notebook/x",
            "https://NotebookLM.Google.com/notebook/x",     # host não tem caixa
            "https://notebook.google.com/"]
    ruins = [
        "", "   ", None,
        "http://notebooklm.google.com/notebook/x",          # sem TLS
        "//notebooklm.google.com/notebook/x",               # sem esquema
        "notebooklm.google.com/notebook/x",
        "ftp://notebooklm.google.com/x",
        "javascript:alert(1)",
        "https://notebooklm.google.com.evil.example/x",     # sufixo forjado
        "https://evil.example/notebooklm.google.com",       # host no caminho
        "https://sub.notebooklm.google.com/x",              # subdomínio
        "https://docs.google.com/document/d/x",             # outro produto
        "https://notebooklm.google.com@evil.example/x",     # credencial
        "https://evil.example\\@notebooklm.google.com/x",   # barra invertida
        "https://notebooklm.google.com:8443/x",             # porta
        "https://notebooklm.google.com/a b",                # espaço
        'https://notebooklm.google.com/a"b',                # fecharia o valor do YAML
        "https://notebooklm.google.com/x\nnotebooklm_status: criado",
        " https://notebooklm.google.com/x",
    ]
    for u in bons:
        assert rnb.link_invalido(u) == "", (u, rnb.link_invalido(u))
    for u in ruins:
        assert rnb.link_invalido(u), f"aceitou {u!r}"


def test_registrar_grava_o_link_e_o_notebook_passa_a_criado():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        antes = pack.read_text(encoding="utf-8").split("\n")

        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        assert rc == 0 and rel["estado"] == "registrado", rel
        assert rel["chave"] == "notebooklm_link_audio" and rel["link"] == LINK_A
        # registrar o primeiro link é a prova de que o notebook existe
        assert rel["status"] == "criado" and rel["status_anterior"] == "nao-criado", rel

        depois = pack.read_text(encoding="utf-8").split("\n")
        mudou = [(a, b) for a, b in zip(antes, depois) if a != b]
        assert len(antes) == len(depois) and mudou == [
            ("notebooklm_status: nao-criado", "notebooklm_status: criado"),
            ('notebooklm_link_audio: ""', f'notebooklm_link_audio: "{LINK_A}"'),
        ], mudou      # só as duas linhas; comentário, ordem e corpo intactos

        # o segundo recurso não mexe mais no estado
        rc, rel = _registrar(aprof, "--recurso", "relatorio", "--link", LINK_B)
        assert rc == 0 and rel["status"] == "criado" and "status_anterior" not in rel, rel

        # e o endereço chega inteiro a quem lê o frontmatter por linha
        import notebooklm_pack as nlp
        fm = nlp.ler_frontmatter(pack)
        assert fm["notebooklm_link_audio"] == LINK_A, fm["notebooklm_link_audio"]
        assert fm["notebooklm_link_relatorio"] == LINK_B
        assert not list(aprof.glob("*.bak")), "primeiro registro não é sobrescrita"


def test_registrar_nao_troca_um_link_por_outro_sem_forcar():
    """Preservar trabalho do usuário: pula o existente, diz no JSON, e `--forcar`
    faz backup — no primeiro nome livre, para o segundo `--forcar` não apagar o
    backup do primeiro."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        assert _registrar(aprof, "--recurso", "audio", "--link", LINK_A)[0] == 0
        com_a = pack.read_bytes()

        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_B)
        assert rc == 3 and rel["estado"] == "pulado", (rc, rel)
        assert rel["link_registrado"] == LINK_A and rel["link_recusado"] == LINK_B, rel
        assert "--forcar" in rel["motivo"]
        assert pack.read_bytes() == com_a, "pulou mas escreveu"
        assert not list(aprof.glob("*.bak"))

        # o mesmo link de novo não é conflito, nem escrita
        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        assert rc == 0 and rel["estado"] == "inalterado", rel
        assert pack.read_bytes() == com_a and not list(aprof.glob("*.bak"))

        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_B, "--forcar")
        bak1 = aprof / "_fonte-notebooklm.md.bak"
        assert rc == 0 and rel["estado"] == "registrado", rel
        assert rel["link_anterior"] == LINK_A and rel["backup"] == str(bak1), rel
        assert bak1.read_bytes() == com_a
        com_b = pack.read_bytes()
        assert f'notebooklm_link_audio: "{LINK_B}"'.encode() in com_b

        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A, "--forcar")
        bak2 = aprof / "_fonte-notebooklm.md.2.bak"
        assert rc == 0 and rel["backup"] == str(bak2), rel
        assert bak1.read_bytes() == com_a, "o 2º --forcar apagou o backup do 1º"
        assert bak2.read_bytes() == com_b
        # backup não termina em `.md`: não vira o arquivo principal nem vai ao site
        import notebooklm_pack as nlp
        assert nlp.arquivo_principal(aprof).name.startswith("crase--")


def test_registrar_recusa_endereco_de_fora_sem_escrever():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        antes = pack.read_bytes()
        for ruim in ("http://notebooklm.google.com/notebook/x",
                     "https://notebooklm.google.com.evil.example/x",
                     "https://evil.example\\@notebooklm.google.com/x", ""):
            rc, rel = _registrar(aprof, "--recurso", "video", "--link", ruim)
            assert rc == 2 and rel["estado"] == "recusado" and rel["motivo"], (ruim, rc, rel)
            assert pack.read_bytes() == antes, f"escreveu um endereço recusado: {ruim!r}"
        # recurso fora da tabela nem chega ao arquivo: o argparse recusa
        r = subprocess.run([sys.executable, str(ROOT / "registrar_recurso.py"),
                            "--pasta", str(aprof), "--recurso", "podcast", "--link", LINK_A],
                           capture_output=True, text=True)
        assert r.returncode == 2 and pack.read_bytes() == antes


def test_registrar_limpar_tira_o_link_com_backup():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        _registrar(aprof, "--recurso", "teste", "--link", LINK_A)
        com_link = pack.read_bytes()

        rc, rel = _registrar(aprof, "--recurso", "teste", "--limpar")
        assert rc == 0 and rel["estado"] == "limpo" and rel["link_anterior"] == LINK_A, rel
        assert Path(rel["backup"]).read_bytes() == com_link
        txt = pack.read_text(encoding="utf-8")
        assert 'notebooklm_link_teste: ""' in txt, "a chave fica, vazia entre aspas"
        # tirar um link não desfaz o notebook: o estado não volta atrás
        assert "notebooklm_status: criado" in txt and rel["status"] == "criado"

        rc, rel = _registrar(aprof, "--recurso", "teste", "--limpar")
        assert rc == 0 and rel["estado"] == "inalterado", rel
        assert len(list(aprof.glob("_fonte-notebooklm.md*.bak"))) == 1, "backup sem escrita"


def _marcar_estado(pack: Path, estado: str, migradas: str | None = None) -> None:
    """Põe o pacote no estado dado, como a migração das mídias antigas o deixará:
    `notebooklm_status` e a lista `notebooklm_midias_migradas`, que não tem lugar
    fixo no template e por isso viaja no bloco dos demais campos."""
    txt = pack.read_text(encoding="utf-8")
    assert "notebooklm_status: nao-criado" in txt
    txt = txt.replace("notebooklm_status: nao-criado", f"notebooklm_status: {estado}")
    if migradas is not None:
        txt = txt.replace('notebooklm_url: ""',
                          f'notebooklm_url: ""\nnotebooklm_midias_migradas: "{migradas}"')
    pack.write_text(txt, encoding="utf-8")


def test_registrar_conferir_so_vira_criado_com_todas_as_migradas():
    """`conferir` é o estado que a migração deixa onde havia mídia baixada: alguém
    tem de conferir se o recurso ainda existe no notebook e registrar o link. Só
    sai dele quando TODO recurso migrado tem link — e a lista sobrevive à
    regeneração do pacote no meio do caminho."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        _marcar_estado(pack, "conferir", "audio,video")

        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        assert rc == 0 and rel["status"] == "conferir", rel
        assert rel["falta_conferir"] == ["video"] and "status_anterior" not in rel, rel

        # recurso que não estava na lista não conta para a conferência
        rc, rel = _registrar(aprof, "--recurso", "teste", "--link", LINK_B)
        assert rel["status"] == "conferir" and rel["falta_conferir"] == ["video"], rel

        _mudar_o_assunto(aprof, "Crase revisada")
        _regerar_pack(aprof)
        assert 'notebooklm_midias_migradas: "audio,video"' in pack.read_text(encoding="utf-8")

        rc, rel = _registrar(aprof, "--recurso", "video", "--link", LINK_B)
        assert rc == 0 and rel["status"] == "criado", rel
        assert rel["status_anterior"] == "conferir" and "falta_conferir" not in rel, rel
        assert "notebooklm_status: criado" in pack.read_text(encoding="utf-8")


def test_registrar_nao_inventa_estado():
    """Só duas transições existem. O resto fica como está — inclusive `conferir`
    sem lista (não há como saber o que falta) e os estados antigos."""
    casos = [
        # (estado gravado, lista de migradas, linha que tem de continuar no pacote)
        ("conferir", None, "notebooklm_status: conferir"),
        ("conferir", "audio, slides", "notebooklm_status: conferir"),   # nome que não é recurso
        ("gerando", None, "notebooklm_status: gerando"),
        ('"completo"', None, 'notebooklm_status: "completo"'),          # antigo, com aspas
        ("parcial", None, "notebooklm_status: parcial"),
    ]
    for estado, migradas, linha in casos:
        with tempfile.TemporaryDirectory() as d:
            aprof = _vault_aprof(Path(d))
            pack = aprof / "_fonte-notebooklm.md"
            _marcar_estado(pack, estado, migradas)
            rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
            assert rc == 0 and rel["estado"] == "registrado", (estado, rel)
            assert "status_anterior" not in rel, (estado, rel)
            assert rel["status"] == estado.strip('"'), (estado, rel)
            txt = pack.read_text(encoding="utf-8")
            assert linha in txt, (estado, "a linha do estado foi reescrita")
            assert f'notebooklm_link_audio: "{LINK_A}"' in txt
            if estado == "conferir":
                assert rel.get("conferencia"), "ficar em `conferir` sem dizer por quê"


def test_registrar_em_pacote_antigo_acrescenta_a_chave():
    """O vault tem pacotes de antes dos links. Registrar neles não pode exigir
    regerar primeiro — e a regeneração seguinte põe a chave no lugar fixo, uma só."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        v1 = PACOTE_V1.read_text(encoding="utf-8")
        assert "notebooklm_link_" not in v1, "o fixture não é o pacote antigo"
        pack.write_text(v1, encoding="utf-8")

        rc, rel = _registrar(aprof, "--recurso", "mapa_mental", "--link", LINK_A)
        assert rc == 0 and rel["estado"] == "registrado" and rel["status"] == "criado", rel
        linhas = pack.read_text(encoding="utf-8").split("\n")
        i = linhas.index('notebooklm_url: ""')
        assert linhas[i + 1] == f'notebooklm_link_mapa_mental: "{LINK_A}"', linhas[i:i + 3]
        # tudo o mais continua sendo o pacote antigo, linha por linha
        resto = [l for l in linhas if not l.startswith("notebooklm_link_mapa_mental")]
        assert resto == v1.replace("notebooklm_status: nao-criado",
                                   "notebooklm_status: criado").split("\n")

        _regerar_pack(aprof)
        novo = pack.read_text(encoding="utf-8")
        assert novo.count("notebooklm_link_mapa_mental:") == 1
        assert f'notebooklm_link_mapa_mental: "{LINK_A}"' in novo
        assert 'notebooklm_link_audio: ""' in novo, "virou pacote novo, com as seis chaves"


def test_registrar_falha_alto_sem_pacote_ou_com_chave_duplicada():
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        # chave repetida: cada leitor escolheria um valor; gravar seria adivinhar
        txt = pack.read_text(encoding="utf-8").replace(
            'notebooklm_link_audio: ""',
            f'notebooklm_link_audio: ""\nnotebooklm_link_audio: "{LINK_B}"')
        pack.write_text(txt, encoding="utf-8")
        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        assert rc == 1 and rel["estado"] == "erro" and "2 vezes" in rel["motivo"], rel
        assert pack.read_text(encoding="utf-8") == txt and not list(aprof.glob("*.bak"))

        pack.unlink()
        rc, rel = _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        assert rc == 1 and rel["estado"] == "erro", rel
        assert "notebooklm_pack.py" in rel["motivo"]
        assert not pack.exists(), "criou um pacote do nada"


def test_chave_notebooklm_vazia_sem_aspas_nao_engole_a_linha_seguinte():
    r"""Regressão: `CHAVE_NB` usava `\s*` depois dos dois-pontos, e com MULTILINE o
    `\s*` atravessa a quebra de linha.

    Uma chave `notebooklm_*:` de valor vazio SEM aspas — o que sobra quando se apaga
    um link à mão no Obsidian — herdava a LINHA SEGUINTE inteira como valor, e a
    chave seguinte deixava de existir: o gerador reemitia
    `notebooklm_id: "notebooklm_gerado_em: "2026-07-31""` e a data sumia. Defeito
    latente com duas chaves herdadas; com seis links em sequência, apagar o do
    áudio passaria o do vídeo para o lugar dele.
    """
    with tempfile.TemporaryDirectory() as d:
        pack = _pack_de_um_assunto(Path(d))
        txt = pack.read_text(encoding="utf-8")
        assert 'notebooklm_url: ""' in txt
        pack.write_text(txt.replace(
            'notebooklm_url: ""',
            'notebooklm_url: ""\nnotebooklm_id:\nnotebooklm_gerado_em: "2026-07-31"'),
            encoding="utf-8")
        _pack_de_um_assunto(Path(d))            # o gerador roda de novo
        novo = pack.read_text(encoding="utf-8")
        assert 'notebooklm_gerado_em: "2026-07-31"' in novo, "a chave seguinte foi engolida"
        assert "notebooklm_id" not in novo, "valor vazio herdado como lixo"
        assert "notebooklm_gerado_em: \"2026-07-31\"\"" not in novo


def test_link_apagado_a_mao_nao_puxa_o_do_vizinho():
    """O mesmo defeito, na forma que os seis links em sequência lhe dariam."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        _registrar(aprof, "--recurso", "video", "--link", LINK_B)
        # o usuário apaga o link do áudio no Obsidian, aspas incluídas
        pack.write_text(pack.read_text(encoding="utf-8").replace(
            f'notebooklm_link_audio: "{LINK_A}"', "notebooklm_link_audio:"), encoding="utf-8")
        _mudar_o_assunto(aprof, "Crase revisada")
        _regerar_pack(aprof)
        novo = pack.read_text(encoding="utf-8")
        assert 'notebooklm_link_audio: ""' in novo, "o áudio herdou o que não era dele"
        assert f'notebooklm_link_video: "{LINK_B}"' in novo, "o link do vídeo sumiu"
        assert novo.count("notebooklm_link_video:") == 1


def test_template_proprio_sem_o_marcador_de_links_nao_perde_o_link():
    """`--template` próprio, escrito antes dos links: sem `{NOTEBOOKLM_LINKS}` não há
    lugar fixo. O link registrado vai no bloco dos demais campos — uma vez só — em
    vez de ir para o `.bak.md` na primeira regeneração."""
    import notebooklm_pack as nlp
    tpl = (ROOT.parent / "assets/templates/fonte-notebooklm.md.tpl").read_text(encoding="utf-8")
    antigo = tpl.replace("{NOTEBOOKLM_LINKS}\n", "")
    assert "{NOTEBOOKLM_LINKS}" not in antigo and "{NOTEBOOKLM_EXTRA}" in antigo
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        pack = aprof / "_fonte-notebooklm.md"
        _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        _mudar_o_assunto(aprof, "Crase revisada")
        r = nlp.gerar_para_pasta(aprof, aprof.parent, concurso="X_2026", tpl=antigo)
        assert r["estado"] == "gerado", r
        novo = pack.read_text(encoding="utf-8")
        assert novo.count("notebooklm_link_audio:") == 1, novo[:900]
        assert f'notebooklm_link_audio: "{LINK_A}"' in novo
        # e de volta ao template atual, a chave volta para o lugar fixo, uma só
        nlp.gerar_para_pasta(aprof, aprof.parent, concurso="X_2026", tpl=tpl)
        novo = pack.read_text(encoding="utf-8")
        assert novo.count("notebooklm_link_audio:") == 1
        assert f'notebooklm_link_audio: "{LINK_A}"' in novo


def test_assunto_nao_nasce_com_tarefa_de_gerar_midia():
    """"(Etapa NotebookLM) Gerar podcast/mapa mental" era pendência de GERAÇÃO de
    conteúdo contada como tarefa de ESTUDO: entrava na barra de progresso do site e
    ficava eternamente desmarcada em quem não usa o NotebookLM. Sai dos quatro
    templates de assunto e da seção que o validador reinsere."""
    import validar_assuntos as va
    tpls = sorted((ROOT.parent / "assets" / "templates").glob("assunto*.md.tpl"))
    assert len(tpls) == 4, [p.name for p in tpls]
    for tpl in tpls:
        tarefas = [l for l in tpl.read_text(encoding="utf-8").split("\n")
                   if l.lstrip().startswith("- [ ]")]
        assert tarefas, f"{tpl.name}: a seção de tarefas sumiu"
        assert not any("NotebookLM" in l or "podcast" in l.lower() for l in tarefas), \
            (tpl.name, tarefas)
    with tempfile.TemporaryDirectory() as d:
        # o arcabouço que o gerador real escreve, nos dois níveis e nos dois tipos
        for extra in ([], ["--nivel", "detalhado"]):
            lista = Path(d) / "assuntos.txt"
            lista.write_text("Crase\n", encoding="utf-8")
            r = _rodar_build(Path(d), ["--assuntos", str(lista), "--proprio",
                                       "--materia", "Português", *extra])
            assert r.returncode == 0, r.stderr
        gerados = list((Path(d) / "assuntos").rglob("crase--*.md"))
        assert len(gerados) == 2, gerados
        for md in gerados:
            assert "Etapa NotebookLM) Gerar" not in md.read_text(encoding="utf-8"), md.name
        md = _assunto_no_disco(Path(d) / "v", "## 🧩 Estrutura da norma\n\nTexto.\n")
        bloco = va.secao_de_tarefas(md, "crase")
        assert "NotebookLM" not in bloco and "podcast" not in bloco, bloco
        assert bloco.count("- [ ]") == 2, bloco      # ler + resolver questões


def test_ampliar_marca_como_obsoleto_o_recurso_que_tem_link():
    """Recurso gerado com o conjunto de fontes antigo fica obsoleto quando a fonte
    nova entra. O que diz que um recurso existe é o LINK no pacote — não mais um
    arquivo de mídia na pasta, que deixou de ser guardado."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        _registrar(aprof, "--recurso", "relatorio", "--link", LINK_B)
        r = _ampliar(aprof, "--aplicar")
        item = json.loads(r.stdout)["itens"][0]
        assert item["recursos_com_link"] == ["audio", "relatorio"], item
        assert any("registrar_recurso.py --forcar" in a for a in item.get("avisos", [])), item
        pack = (aprof.parent / "padrao--alfa+beta" / "_fonte-notebooklm.md").read_text(
            encoding="utf-8")
        # os links viajam com o pacote (é com eles que se acha o recurso a refazer)…
        assert f'notebooklm_link_audio: "{LINK_A}"' in pack
        assert f'notebooklm_link_relatorio: "{LINK_B}"' in pack
        # …e a marca diz QUAIS ficaram obsoletos, pelos nomes da tabela
        assert 'notebooklm_midias_obsoletas: "audio,relatorio"' in pack, pack[:1500]


def test_ampliar_midia_baixada_sem_link_nao_vira_recurso_obsoleto():
    """A marca de obsolescência saía dos ARQUIVOS da pasta. Mídia baixada do modelo
    antigo, sem link registrado, não é mais "recurso gerado": viaja junto (a pasta
    é movida), é dita no relatório, e não entra na marca."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d), com_midia=True)
        r = _ampliar(aprof, "--aplicar")
        item = json.loads(r.stdout)["itens"][0]
        assert item["recursos_com_link"] == [], item
        assert item["midias_locais"] == ["podcast-crase--padrao--alfa--X_2026.m4a"], item
        assert any("modelo antigo" in a for a in item.get("avisos", [])), item
        novo = aprof.parent / "padrao--alfa+beta"
        assert (novo / "podcast-crase--padrao--alfa+beta--X_2026.m4a").exists()
        assert "notebooklm_midias_obsoletas" not in (novo / "_fonte-notebooklm.md").read_text(
            encoding="utf-8")


def test_copiar_midias_nao_tem_mais_efeito_e_avisa():
    """`--copiar-midias` copiava a mídia baixada para a variante derivada. Não há
    mais mídia guardada, e o pacote (onde estão os links) nunca é copiado numa
    derivação. A flag continua aceita, para não quebrar comando antigo, mas DIZ que
    não fez nada — no JSON e no stderr."""
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d), com_midia=True)
        _registrar(aprof, "--recurso", "audio", "--link", LINK_A)
        r = _ampliar(aprof, "--modo", "derivar", "--copiar-midias", "--aplicar")
        rel = json.loads(r.stdout)
        assert any("--copiar-midias" in a and "não tem mais efeito" in a
                   for a in rel.get("avisos", [])), rel.get("avisos")
        assert "AVISO" in r.stderr and "--copiar-midias" in r.stderr
        novo = aprof.parent / "padrao--alfa+beta"
        assert novo.is_dir() and aprof.is_dir()
        assert not list(novo.glob("podcast-*")), "copiou mídia baixada para a variante"
        # a variante nasce sem recurso: pacote novo, sem os links do original
        pack = (novo / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert LINK_A not in pack and 'notebooklm_link_audio: ""' in pack
        assert LINK_A in (aprof / "_fonte-notebooklm.md").read_text(encoding="utf-8")
    # sem a flag, nada de aviso
    with tempfile.TemporaryDirectory() as d:
        aprof = _vault_aprof(Path(d))
        r = _ampliar(aprof, "--modo", "derivar", "--aplicar")
        assert "avisos" not in json.loads(r.stdout) and "AVISO" not in r.stderr


# onde começa o corpo comparável de `recursos_notebooklm.py`: fim do docstring
MARCA_CORPO_RECURSOS = '"""\nimport re\n'


def test_copia_dos_recursos_notebooklm_nao_divergiu():
    """`recursos_notebooklm.py` é fonte de verdade AQUI e tem cópia sincronizada na
    `concurso-publica`: a tabela dos recursos e a regra de endereço têm de ser as
    mesmas para quem grava o link e para quem o publica. A comparação começa no
    fim do docstring (imports incluídos) porque a cópia tem cabeçalho próprio,
    dizendo que é cópia."""
    daqui = ROOT / "recursos_notebooklm.py"
    aqui_ = Path(__file__).resolve()
    rel = Path("concurso-publica") / "scripts" / "recursos_notebooklm.py"
    candidatos = [aqui_.parents[3] / rel, aqui_.parents[4] / "skills" / rel]
    copia = next((c for c in candidatos if c.exists()), None)
    if copia is None:
        return                      # skill instalada sem a irmã: nada a comparar

    def corpo(p):
        txt = p.read_text(encoding="utf-8")
        return txt[txt.index(MARCA_CORPO_RECURSOS):]

    assert "RECURSOS = (" in corpo(daqui) and "def link_invalido" in corpo(daqui)
    assert corpo(daqui) == corpo(copia), (
        "recursos_notebooklm.py divergiu entre concurso-aprofunda e concurso-publica; "
        "edite o original (esta skill) e copie por cima da cópia")


def test_skill_md_nao_cita_flag_que_o_script_nao_tem():
    """O `SKILL.md` mandava rodar `propor_vinculos.py --materia-id <slug>`, flag que
    o script nunca teve — o argparse recusa e o agente fica sem o passo. Confere,
    contra o `--help` de cada script, toda flag citada na MESMA linha (e nas de
    continuação) de uma chamada `scripts/<nome>.py` do `SKILL.md`."""
    skill = (ROOT.parent / "SKILL.md").read_text(encoding="utf-8")
    chamadas = re.findall(r"scripts/([a-z_]+)\.py((?:[^\n]*\\\n)*[^\n]*)", skill)
    assert len(chamadas) >= 10, "a varredura do SKILL.md deixou de achar as chamadas"
    ajuda, erros = {}, []
    for script, resto in chamadas:
        if script not in ajuda:
            ajuda[script] = subprocess.run(
                [sys.executable, str(ROOT / f"{script}.py"), "--help"],
                capture_output=True, text=True).stdout
        for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]+", resto):
            if not re.search(rf"{flag}(?![a-z-])", ajuda[script]):
                erros.append(f"{script}.py {flag}")
    assert not erros, f"SKILL.md cita flag inexistente: {sorted(set(erros))}"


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


def test_pacote_e_gerado_para_assunto_com_nome_de_midia():
    """O efeito do defeito acima no gerador: a pasta era pulada como "sem .md
    principal", que é justamente o motivo que o gerador NÃO reporta."""
    with tempfile.TemporaryDirectory() as d:
        nota = _aprofundamento_com_nome_de_midia(Path(d), "teste-de-hipoteses")
        r = subprocess.run([sys.executable, str(ROOT / "notebooklm_pack.py"),
                            "--assuntos-dir", str(Path(d) / "assuntos"),
                            "--concurso", "TESTE_2026", "--materia", "Estatística"],
                           capture_output=True, text=True)
        out = json.loads(r.stdout)
        assert out["gerados"] == 1, out
        pack = (nota.parent / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert nota.stem in pack, "o pacote aponta para a nota do assunto"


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

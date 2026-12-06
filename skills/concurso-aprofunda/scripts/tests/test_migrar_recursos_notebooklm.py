#!/usr/bin/env python3
"""
test_migrar_recursos_notebooklm.py — trava a migração da mídia baixada para o
recurso por link (`migrar_recursos_notebooklm.py`).

Roda standalone:
    python3 skills/concurso-aprofunda/scripts/tests/test_migrar_recursos_notebooklm.py

O script tira arquivo do vault do usuário, então o que está travado aqui é o que
não pode dar errado em silêncio:

  - **simulação é o padrão** e não muda um byte da árvore;
  - **nada é apagado sem cópia conferida** (SHA-256), e uma parada no meio é
    retomável sem duplicar;
  - **nenhum link é inventado**: a pasta que tinha mídia fica em `conferir`;
  - **a pasta sem notebook registrado não perde a mídia** sem flag própria;
  - **segunda passada = zero mudanças**, também com pacotes antigos e novos lado a lado.

A árvore de teste sai dos GERADORES REAIS da skill (`build_subject_md.py`,
`flashcards_gen.py`, `notebooklm_pack.py`) e é "envelhecida" com o pacote real da
0.18.0 (`fixture-pacote-0.18.0.md`) e com a tarefa que os templates daquela versão
geravam — fixture montado à mão já deixou defeito verde por anos neste repo.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import migrar_recursos_notebooklm as mig  # noqa: E402
import notebooklm_pack as nlp  # noqa: E402
from recursos_notebooklm import CHAVES, CHAVES_LINK  # noqa: E402

TPL = (ROOT.parent / "assets/templates/fonte-notebooklm.md.tpl").read_text(encoding="utf-8")
# O pacote como a 0.18.0 o gerava: saída real do gerador antigo, congelada.
PACOTE_V1 = Path(__file__).resolve().parent / "fixture-pacote-0.18.0.md"

# A tarefa que saiu dos templates na 0.19.0. Texto EXATO, tirado de
#   git show e88539c:skills/concurso-aprofunda/assets/templates/assunto.md.tpl            (linha 56)
#   git show e88539c:skills/concurso-aprofunda/assets/templates/assunto-detalhado.md.tpl   (linha 79)
#   git show e88539c:skills/concurso-aprofunda/assets/templates/assunto-proprio.md.tpl     (linha 58)
#   git show e88539c:skills/concurso-aprofunda/assets/templates/assunto-proprio-detalhado.md.tpl (linha 78)
# e da seção que `validar_assuntos.py --corrigir` reinseria (mesmo commit, linha 135).
# Nos quatro templates e em todo o histórico o texto é este, e só este.
TAREFA_ANTIGA = "- [ ] (Etapa NotebookLM) Gerar podcast/mapa mental a partir deste .md"
# A última tarefa que os templates atuais geram — a antiga vinha logo depois dela.
ULTIMA_TAREFA = "- [ ] Resolver questões da banca sobre "

URL_NB = "https://notebooklm.google.com/notebook/abc-123"
LINK_AUDIO = "https://notebooklm.google.com/notebook/abc-123?artifactId=a1"
CONCURSO = "X_2026"


# --------------------------------------------------------------------------- #
# Árvore de teste — pelos geradores reais
# --------------------------------------------------------------------------- #
def _rodar(script: str, *args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / script), *map(str, args)],
                          capture_output=True, text=True)


def _montar(d: Path, assuntos=("Crase", "Regência", "Concordância"), *,
            niveis=("padrao",), concurso=CONCURSO) -> Path:
    """Um concurso com aprofundamentos montados pelos geradores reais.

    Devolve a pasta do concurso (`…/CONCURSOS/X_2026`). Os pacotes saem no formato
    ATUAL; quem quer o formato antigo chama `_envelhecer` na pasta.
    """
    conc = d / "CONCURSOS" / concurso
    out = conc / "_COMUM" / "03-APROFUNDAMENTO" / "portugues" / "assuntos"
    mapa = d / "m.json"
    mapa.write_text(json.dumps({
        "livro": "L.pdf", "materia": "Português",
        "localizacoes": {a: {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}
                         for a in assuntos},
    }), encoding="utf-8")
    for nivel in niveis:
        r = _rodar("build_subject_md.py", "--mapa", mapa, "--out-dir", out,
                   "--fontes", "Livro A (Alfa)", "--nivel", nivel,
                   "--concurso", concurso, "--materia", "Português")
        assert r.returncode == 0, r.stderr
    for aprof in sorted(p for p in out.glob("*/*--*") if p.is_dir()):
        md = nlp.arquivo_principal(aprof)
        # o arcabouço vem com placeholders; o pacote pula quem não foi preenchido
        md.write_text(re.sub(r"\{[A-Z_]{3,}\}", "conteúdo real escrito à mão",
                             md.read_text(encoding="utf-8")), encoding="utf-8")
        cards = aprof / "cards.json"
        cards.write_text(json.dumps({
            "assunto": aprof.parent.name, "materia": "Português",
            "cards": [{"front": "O que é?", "back": "Uma resposta."}],
        }), encoding="utf-8")
        r = _rodar("flashcards_gen.py", "--cards", cards, "--out-dir", aprof,
                   "--aprofundamento", aprof.name, "--concurso", concurso)
        assert r.returncode == 0, r.stderr
    r = _rodar("notebooklm_pack.py", "--assuntos-dir", out, "--concurso", concurso,
               "--materia", "Português")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["gerados"] == len(assuntos) * len(niveis), r.stdout
    return conc


def _aprof(conc: Path, assunto: str = "crase", ident: str = "padrao--alfa") -> Path:
    return conc / "_COMUM" / "03-APROFUNDAMENTO" / "portugues" / "assuntos" / assunto / ident


def _pacote_antigo(aprof: Path) -> str:
    """O pacote da 0.18.0 para ESTA pasta.

    Para `crase/padrao--alfa` é o fixture byte a byte. Para os demais assuntos é o
    mesmo texto com o slug e o título trocados — o gerador antigo não está mais no
    repositório, e a troca só alcança o que ele derivava do assunto.
    """
    txt = PACOTE_V1.read_text(encoding="utf-8")
    slug, titulo = aprof.parent.name, nlp.ler_frontmatter(nlp.arquivo_principal(aprof))["title"]
    if slug != "crase":
        txt = txt.replace("crase--", f"{slug}--").replace(", crase]", f", {slug}]")
        txt = txt.replace("Crase", titulo)
    if aprof.name != "padrao--alfa":
        txt = txt.replace("padrao--alfa", aprof.name)
    return txt


def _envelhecer(aprof: Path, *, status: str = "nao-criado", url: str = "",
                nb_id: str = "", tarefa: bool = True) -> Path:
    """Deixa a pasta como a 0.18.0 a deixava: pacote antigo e a tarefa na nota."""
    txt = _pacote_antigo(aprof)
    assert "notebooklm_link_" not in txt and 'notebooklm_url: ""' in txt
    if url:
        txt = txt.replace('notebooklm_url: ""', f'notebooklm_url: "{url}"')
    if nb_id:
        txt = txt.replace("notebooklm_url:", f'notebooklm_id: "{nb_id}"\nnotebooklm_url:', 1)
    if status != "nao-criado":
        txt = txt.replace("notebooklm_status: nao-criado", f"notebooklm_status: {status}")
    (aprof / "_fonte-notebooklm.md").write_text(txt, encoding="utf-8")
    if tarefa:
        _por_tarefa_antiga(nlp.arquivo_principal(aprof))
    return aprof


def _por_tarefa_antiga(md: Path, linha: str = TAREFA_ANTIGA) -> bytes:
    """Põe a tarefa onde os templates antigos a punham: depois da última tarefa da
    seção. Devolve os bytes de ANTES — que é o que a remoção tem de devolver."""
    antes = md.read_bytes()
    linhas = antes.decode("utf-8").split("\n")
    i = max(n for n, l in enumerate(linhas) if l.startswith(ULTIMA_TAREFA))
    linhas.insert(i + 1, linha)
    md.write_bytes("\n".join(linhas).encode("utf-8"))
    return antes


def _por_midia(aprof: Path, *tipos: str) -> list[Path]:
    """Mídia baixada com o nome que o pacote antigo mandava usar."""
    base = nlp.arquivo_principal(aprof).stem
    nomes = {"podcast": f"podcast-{base}.m4a", "video": f"video-{base}.mp4",
             "mapa": f"mapa-mental-{base}.png", "report": f"report-{base}.md",
             "podcast-bak": f"podcast-{base}.m4a.bak", "slides": f"slides-{base}.pdf"}
    feitos = []
    for t in tipos:
        p = aprof / nomes[t]
        p.write_bytes(f"conteudo de {nomes[t]}".encode("utf-8") * 50)
        feitos.append(p)
    return feitos


def _hash_da_arvore(raiz: Path) -> dict:
    """{caminho relativo: sha256} de TUDO sob `raiz` (links incluídos, sem seguir)."""
    out = {}
    for atual, dirs, arquivos in os.walk(raiz, followlinks=False):
        for nome in sorted(dirs) + sorted(arquivos):
            p = Path(atual) / nome
            rel = p.relative_to(raiz).as_posix()
            if p.is_symlink():
                out[rel] = "link:" + os.readlink(p)
            elif p.is_dir():
                out[rel] = "dir"
            else:
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


# --------------------------------------------------------------------------- #
# O gerador: simular e sobrepor campos
# --------------------------------------------------------------------------- #
def test_gerador_simulado_nao_escreve_e_devolve_o_mesmo_pacote():
    """`gerar_para_pasta(simular=True)` é o que deixa a migração dizer o que faria
    sem tocar no vault: devolve o texto e os nomes de backup, e não grava nada."""
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _envelhecer(_aprof(conc), status="completo", url=URL_NB)
        antes = _hash_da_arvore(conc)

        r = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO,
                                 materia="Português", tpl=TPL, simular=True)
        assert _hash_da_arvore(conc) == antes, "a simulação escreveu no vault"
        assert r["estado"] == "gerado" and r["backup"].endswith("_fonte-notebooklm.bak.md"), r
        assert "backup_anterior" not in r

        real = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO,
                                    materia="Português", tpl=TPL)
        assert real["estado"] == "gerado" and real["backup"] == r["backup"]
        assert (aprof / "_fonte-notebooklm.md").read_text(encoding="utf-8") == r["texto"], \
            "o pacote simulado não é o que o gerador grava"
        assert "texto" not in real

        # pacote em dia: a simulação também diz `inalterado`
        r = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO,
                                 materia="Português", tpl=TPL, simular=True)
        assert r["estado"] == "inalterado", r


def test_gerador_simulado_preve_a_geracao_de_backup_que_desce():
    """Com um `.bak.md` diferente já na pasta, a regeneração o desce para o primeiro
    nome livre. A simulação tem de prever os DOIS nomes, sem mover nada."""
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _envelhecer(_aprof(conc))
        (aprof / "_fonte-notebooklm.bak.md").write_text("geração anterior", encoding="utf-8")
        (aprof / "_fonte-notebooklm.md.bak").write_text("a mais antiga", encoding="utf-8")
        antes = _hash_da_arvore(conc)
        r = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO,
                                 materia="Português", tpl=TPL, simular=True)
        assert _hash_da_arvore(conc) == antes
        assert r["backup_anterior"].endswith("_fonte-notebooklm.md.2.bak"), r
        real = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO,
                                    materia="Português", tpl=TPL)
        assert (real["backup"], real["backup_anterior"]) == (r["backup"], r["backup_anterior"])
        assert (aprof / "_fonte-notebooklm.md.2.bak").read_text(encoding="utf-8") == \
            "geração anterior"


def test_campos_sobrepostos_saem_no_lugar_do_template_e_sao_estaveis():
    """O estado e `notebooklm_midias_migradas` entram PELO gerador. Gravados por
    fora, cairiam noutra linha do frontmatter e a regeneração seguinte reescreveria
    o pacote (e faria backup) sem nada ter mudado — o contrário de idempotente."""
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _envelhecer(_aprof(conc), status='"completo"', url=URL_NB, nb_id="abc-123")
        pack = aprof / "_fonte-notebooklm.md"
        r = nlp.gerar_para_pasta(
            aprof, aprof.parent, concurso=CONCURSO, materia="Português", tpl=TPL,
            campos={"notebooklm_status": "conferir",
                    "notebooklm_midias_migradas": "audio,video"})
        assert r["estado"] == "gerado", r
        txt = pack.read_text(encoding="utf-8")
        assert "notebooklm_status: conferir" in txt
        assert txt.count("notebooklm_status:") == 1, "o estado antigo ficou no pacote"
        assert 'notebooklm_midias_migradas: "audio,video"' in txt
        # o que só o pacote antigo sabia continua lá
        assert f'notebooklm_url: "{URL_NB}"' in txt and 'notebooklm_id: "abc-123"' in txt
        assert all(f'{c}: ""' in txt for c in CHAVES_LINK), "não virou o pacote de seis links"

        # a regeneração seguinte, SEM os campos, herda tudo e não reescreve
        r = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO,
                                 materia="Português", tpl=TPL)
        assert r["estado"] == "inalterado", r
        # valor vazio tira o campo; chave fora do prefixo é erro de quem chama
        r = nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO, materia="Português",
                                 tpl=TPL, campos={"notebooklm_midias_migradas": ""})
        assert "notebooklm_midias_migradas" not in pack.read_text(encoding="utf-8")
        try:
            nlp.sobrepor_campos(nlp.campos_do_texto(""), {"title": "x"})
        except ValueError:
            pass
        else:
            raise AssertionError("sobrepôs campo que não é do bloco notebooklm_*")


def test_campo_sobreposto_de_link_vai_para_a_chave_fixa():
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _aprof(conc)
        nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO, materia="Português",
                             tpl=TPL, campos={"notebooklm_link_audio": LINK_AUDIO})
        txt = (aprof / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert txt.count("notebooklm_link_audio:") == 1
        assert f'notebooklm_link_audio: "{LINK_AUDIO}"' in txt
        assert nlp.campos_do_texto(txt)["links"] == {"audio": LINK_AUDIO}


# --------------------------------------------------------------------------- #
# O cenário: um vault misto, com tudo o que a migração encontra no vault real
# --------------------------------------------------------------------------- #
def _nome_midia(aprof: Path, tipo: str) -> str:
    base = nlp.arquivo_principal(aprof).stem
    return {"podcast": f"podcast-{base}.m4a", "video": f"video-{base}.mp4",
            "mapa": f"mapa-mental-{base}.png", "report": f"report-{base}.md"}[tipo]


def _cenario(d: Path) -> tuple[Path, Path]:
    """Devolve (pasta do concurso, pasta de backup — que ainda não existe).

    Seis aprofundamentos, três no formato antigo e três no atual:

      crase/padrao           antigo · "completo" · url + id · podcast, vídeo e um
                             podcast `.m4a.bak` · tarefa antiga · sidecar da automação
      regencia/padrao        antigo · parcial · SEM notebook · podcast, vídeo, mapa mental
      concordancia/padrao    antigo · completo · url · sem mídia · tarefa antiga MARCADA
      crase/detalhado        atual · nao-criado · nada a fazer
      regencia/detalhado     atual · completo sem endereço (regenerado na 0.19.0)
      concordancia/detalhado atual · url · link do áudio JÁ registrado · podcast e
                             relatório ainda na pasta

    E, fora das pastas de aprofundamento, o que não pode ser tocado.
    """
    conc = _montar(d, niveis=("padrao", "detalhado"))
    materia = conc / "_COMUM" / "03-APROFUNDAMENTO" / "portugues"

    a = _envelhecer(_aprof(conc, "crase"), status='"completo"', url=URL_NB, nb_id="abc-123")
    _por_midia(a, "podcast", "video", "podcast-bak")
    (a / "_notebooklm-estado.json").write_text('{"notebook_id": "abc-123", "tarefas": []}',
                                               encoding="utf-8")
    (a / "_fonte-notebooklm.bak.md").write_text("pacote de duas gerações atrás\n",
                                                encoding="utf-8")
    (a / f"flashcards-{nlp.arquivo_principal(a).stem}.md.bak").write_text("baralho antigo\n",
                                                                         encoding="utf-8")

    b = _envelhecer(_aprof(conc, "regencia"), status="parcial")
    _por_midia(b, "podcast", "video", "mapa")

    c = _envelhecer(_aprof(conc, "concordancia"), status="completo", url=URL_NB + "-c",
                    tarefa=False)
    _por_tarefa_antiga(nlp.arquivo_principal(c),
                       TAREFA_ANTIGA.replace("- [ ]", "- [x]") + " ✅ 2026-11-02")

    e = _aprof(conc, "regencia", "detalhado--alfa") / "_fonte-notebooklm.md"
    e.write_text(e.read_text(encoding="utf-8").replace(
        "notebooklm_status: nao-criado", "notebooklm_status: completo"), encoding="utf-8")

    f = _aprof(conc, "concordancia", "detalhado--alfa")
    pack = f / "_fonte-notebooklm.md"
    txt = pack.read_text(encoding="utf-8")
    txt = txt.replace('notebooklm_url: ""', f'notebooklm_url: "{URL_NB}-f"')
    txt = txt.replace('notebooklm_link_audio: ""', f'notebooklm_link_audio: "{LINK_AUDIO}"')
    txt = txt.replace("notebooklm_status: nao-criado", "notebooklm_status: criado")
    pack.write_text(txt, encoding="utf-8")
    _por_midia(f, "podcast", "report")

    # --- fora das pastas de aprofundamento: nada disto é da migração ---
    (materia / "00-INDICE-portugues.md").write_text(
        "# Português\n\n"
        "- [ ] (Etapa NotebookLM) gerar os podcasts da matéria inteira\n"
        f"- ouvir: ![[{_nome_midia(a, 'podcast')}]]\n"
        f"- não migra: [[{_nome_midia(b, 'podcast')}]]\n", encoding="utf-8")
    (materia / "00-INDICE-portugues.md.bak").write_text("índice antigo\n", encoding="utf-8")
    (materia / "mapa-localizacao.json").write_text('{"livro": "L.pdf"}', encoding="utf-8")
    (materia / "mapa-localizacao-alfa.json").write_text('{"livro": "L.pdf"}', encoding="utf-8")
    (materia / "podcast-solto-fora-de-aprofundamento.m4a").write_bytes(b"nao e daqui")
    (conc / ".meta.json").write_text('{"materias": []}', encoding="utf-8")
    return conc, d / "fora-do-vault" / "backup"


def _rel(conc: Path, p: Path) -> str:
    return p.relative_to(conc).as_posix()


def _pack(aprof: Path) -> str:
    return (aprof / "_fonte-notebooklm.md").read_text(encoding="utf-8")


def _fm(aprof: Path) -> str:
    """Só o frontmatter do pacote — o corpo também fala em "conferir" e "completo"."""
    return _pack(aprof).split("\n---\n", 1)[0]


def _sem_aplicado(rel: dict) -> dict:
    return {k: v for k, v in rel.items() if k != "aplicado"}


# --------------------------------------------------------------------------- #
# Simulação e aplicação
# --------------------------------------------------------------------------- #
def test_simulacao_nao_altera_um_byte_da_arvore():
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        antes = _hash_da_arvore(conc)
        rel, rc = mig.migrar(conc, bkp)
        assert rc == 0 and rel["aplicado"] is False, rel.get("erro")
        assert _hash_da_arvore(conc) == antes, "a simulação escreveu no vault"
        assert not bkp.exists() and not bkp.parent.exists(), "a simulação criou o backup"
        # e diz o que faria — os números do cenário, contados à mão
        assert rel["antes"]["pastas_de_aprofundamento"] == 6
        assert rel["antes"]["pacotes"] == 6 and rel["antes"]["pacotes_formato_antigo"] == 3
        assert rel["depois"]["pacotes_formato_antigo"] == 0
        assert rel["antes"]["midia_arquivos"] == 8 and rel["depois"]["midia_arquivos"] == 3
        assert rel["antes"]["linhas_etapa_notebooklm"] == 4      # 2 notas + índice + marcada
        assert rel["depois"]["linhas_etapa_notebooklm"] == 2
        assert rel["antes"]["arquivos_de_backup"] == 3 and rel["depois"]["arquivos_de_backup"] == 0
        assert rel["antes"]["sidecars"] == rel["depois"]["sidecars"] == 1


def test_aplicar_produz_exatamente_o_json_da_simulacao():
    """A simulação é o que se lê antes de decidir aplicar: se ela dissesse uma
    coisa e a aplicação fizesse outra, não serviria para nada. O `depois` da
    simulação é PREVISTO; o da aplicação é MEDIDO no disco — têm de ser iguais."""
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        simulado, rc = mig.migrar(conc, bkp)
        assert rc == 0
        aplicado, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, aplicado.get("erro") or aplicado.get("divergencias")
        assert aplicado["aplicado"] is True and "erro" not in aplicado
        assert _sem_aplicado(aplicado) == _sem_aplicado(simulado)
        assert aplicado["depois"] == mig.contagens(mig.ler_arvore(conc.resolve()))


def test_pacotes_regenerados_pelo_gerador_e_estados_traduzidos():
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        pac = rel["pacotes"]
        assert len(pac["regenerados"]) == 5 and pac["criados"] == [] and pac["inalterados"] == 1
        assert pac["pulados"] == []

        # todo pacote ficou no formato atual, e o que só ele sabia continua lá
        pastas = sorted((conc / "_COMUM").glob("03-APROFUNDAMENTO/*/assuntos/*/*--*"))
        assert len(pastas) == 6
        for aprof in pastas:
            txt = _pack(aprof)
            assert all(f"{c}:" in txt for c in CHAVES_LINK), aprof
            assert "Arquivos gerados" not in txt and "- [ ]" not in txt
        crase = _fm(_aprof(conc, "crase"))
        assert f'notebooklm_url: "{URL_NB}"' in crase and 'notebooklm_id: "abc-123"' in crase
        # nenhum link foi inventado: as seis chaves seguem vazias onde estavam vazias
        assert all(f'{c}: ""' in crase for c in CHAVES_LINK)

        # a pasta que tinha mídia: a conferir, com a lista do que conferir
        assert "notebooklm_status: conferir" in crase
        assert 'notebooklm_midias_migradas: "audio,video"' in crase
        assert {"pacote": _rel(conc, _aprof(conc, "crase") / "_fonte-notebooklm.md"),
                "estado_anterior": "completo",
                "midias_migradas": "audio,video"} in pac["a_conferir"]

        # as demais: o estado antigo traduzido pelo que o pacote sabe do notebook
        traduzidos = {t["pacote"].split("/assuntos/")[1].rsplit("/", 1)[0]: (t["de"], t["para"])
                      for t in pac["estados_traduzidos"]}
        assert traduzidos == {
            "regencia/padrao--alfa": ("parcial", "nao-criado"),         # sem endereço
            "concordancia/padrao--alfa": ("completo", "criado"),        # com endereço
            "regencia/detalhado--alfa": ("completo", "nao-criado"),
        }, traduzidos
        assert "notebooklm_status: criado" in _fm(_aprof(conc, "concordancia"))
        assert "notebooklm_status: nao-criado" in _fm(_aprof(conc, "regencia"))
        assert rel["depois"]["pacotes_por_status"] == {"conferir": 2, "criado": 1,
                                                       "nao-criado": 3}
        # estado novo fica como está
        assert "notebooklm_status: nao-criado" in _fm(_aprof(conc, "crase", "detalhado--alfa"))
        assert rel["antes"]["pacotes_com_notebooklm_url"] == 3 == \
            rel["depois"]["pacotes_com_notebooklm_url"], "um endereço de notebook se perdeu"


def test_midia_sai_do_vault_com_copia_conferida_e_manifesto():
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        crase, conco = _aprof(conc, "crase"), _aprof(conc, "concordancia", "detalhado--alfa")
        esperadas = {}
        for aprof, tipos in ((crase, ("podcast", "video")), (conco, ("podcast", "report"))):
            for t in tipos:
                arq = aprof / _nome_midia(aprof, t)
                esperadas[_rel(conc, arq)] = arq.read_bytes()
        bak = crase / (_nome_midia(crase, "podcast") + ".bak")
        esperadas[_rel(conc, bak)] = bak.read_bytes()

        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        assert sorted(m["arquivo"] for m in rel["midia"]["movidos"]) == sorted(esperadas)
        for caminho, conteudo in esperadas.items():
            assert not (conc / caminho).exists(), f"ficou no vault: {caminho}"
            assert (bkp / caminho).read_bytes() == conteudo, f"backup diferente: {caminho}"

        manifesto = json.loads((bkp / "manifesto.json").read_text(encoding="utf-8"))
        assert manifesto["concurso"] == CONCURSO
        por_caminho = {a["caminho"]: a for a in manifesto["arquivos"]}
        assert sorted(por_caminho) == sorted(esperadas)
        for caminho, conteudo in esperadas.items():
            item = por_caminho[caminho]
            assert item["bytes"] == len(conteudo)
            assert item["sha256"] == hashlib.sha256(conteudo).hexdigest()
            assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$", item["data"]), item
        recursos = {Path(c).name.split("-")[0]: a["recurso"] for c, a in por_caminho.items()}
        assert recursos == {"podcast": "audio", "video": "video", "report": "relatorio"}
        # a mídia com nome de backup saiu COMO MÍDIA, e não com os backups
        assert por_caminho[_rel(conc, bak)]["recurso"] == "audio"
        assert not (bkp / "backups-do-conteudo" / _rel(conc, bak)).exists()
        assert _rel(conc, bak) not in rel["backups"]["movidos"]
        # nada de provisório para trás
        assert not [p for p in bkp.rglob("*") if p.name.startswith(".copiando-")]


def test_pasta_sem_notebook_nao_perde_a_midia_sem_flag_propria():
    """O caso que não se apaga por padrão: mídia na pasta e NENHUM notebook
    registrado. O backup seria a única cópia — o vault real tem uma pasta assim,
    com podcast, vídeo e mapa mental."""
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        reg = _aprof(conc, "regencia")
        midias = {n: (reg / n).read_bytes() for n in (
            _nome_midia(reg, "podcast"), _nome_midia(reg, "video"), _nome_midia(reg, "mapa"))}
        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        assert rel["sem_notebook"] == [{
            "pasta": _rel(conc, reg), "arquivos": sorted(midias),
            "bytes": sum(map(len, midias.values())), "migrada": False}], rel["sem_notebook"]
        for nome, conteudo in midias.items():
            assert (reg / nome).read_bytes() == conteudo, f"a mídia saiu: {nome}"
            assert not (bkp / _rel(conc, reg) / nome).exists()
        assert {m["arquivo"] for m in rel["midia"]["mantidos"]} == \
            {_rel(conc, reg / n) for n in midias}
        assert all("sem notebook" in m["motivo"] for m in rel["midia"]["mantidos"])
        # o pacote dela é regenerado normalmente, sem marca de conferência
        fm = _fm(reg)
        assert all(f"{c}:" in fm for c in CHAVES_LINK)
        assert "notebooklm_midias_migradas" not in fm
        assert "notebooklm_status: nao-criado" in fm

        # com a flag, a mídia vai — e aí o pacote passa a dizer o que conferir
        rel, rc = mig.migrar(conc, bkp, aplicar=True, incluir_sem_notebook=True)
        assert rc == 0, rel.get("erro")
        assert rel["sem_notebook"][0]["migrada"] is True
        for nome, conteudo in midias.items():
            assert not (reg / nome).exists()
            assert (bkp / _rel(conc, reg) / nome).read_bytes() == conteudo
        fm = _fm(reg)
        assert 'notebooklm_midias_migradas: "audio,video,mapa_mental"' in fm
        assert "notebooklm_status: conferir" in fm
        assert all(f'{c}: ""' in fm for c in CHAVES_LINK), "inventou link"


def test_midia_local_de_recurso_que_ja_tem_link_nao_fica_a_conferir():
    """Mídia baixada + link já registrado: o arquivo sai do vault, mas não há o
    que conferir — o recurso já está registrado. Só o relatório, que não tem
    link, entra em `notebooklm_midias_migradas`."""
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        aprof = _aprof(conc, "concordancia", "detalhado--alfa")
        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        fm = _fm(aprof)
        assert 'notebooklm_midias_migradas: "relatorio"' in fm, fm
        assert "notebooklm_status: conferir" in fm
        assert f'notebooklm_link_audio: "{LINK_AUDIO}"' in fm
        assert rel["midia"]["com_link_registrado"] == [
            {"pasta": _rel(conc, aprof), "recursos": ["audio"]}]
        assert not list(aprof.glob("podcast-*")) and not list(aprof.glob("report-*"))
    # e se TODA a mídia da pasta já tem link, o pacote nem entra em `conferir`
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _aprof(conc)
        nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO, materia="Português",
                             tpl=TPL, campos={"notebooklm_link_audio": LINK_AUDIO,
                                              "notebooklm_status": "criado"})
        _por_midia(aprof, "podcast")
        antes = _pack(aprof)
        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        assert _pack(aprof) == antes, "pacote reescrito sem ter o que conferir"
        assert rel["pacotes"]["a_conferir"] == [] and len(rel["midia"]["movidos"]) == 1


def test_segunda_passada_e_zero_mudancas_tambem_em_vault_misto():
    """Idempotência. O cenário tem pacotes antigos e novos lado a lado, mídia a
    migrar, mídia que fica (sem notebook) e tarefas que não são tocadas."""
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        vault, backup = _hash_da_arvore(conc), _hash_da_arvore(bkp)

        for aplicar in (False, True, True):
            rel, rc = mig.migrar(conc, bkp, aplicar=aplicar)
            assert rc == 0, rel.get("erro")
            assert _hash_da_arvore(conc) == vault, "a segunda passada mexeu no vault"
            assert _hash_da_arvore(bkp) == backup, "a segunda passada mexeu no backup"
            assert rel["pacotes"]["regenerados"] == [] and rel["pacotes"]["criados"] == []
            assert rel["pacotes"]["inalterados"] == 6
            assert rel["pacotes"]["estados_traduzidos"] == []
            assert rel["midia"]["movidos"] == [] and rel["tarefas"]["removidas"] == []
            assert rel["backups"]["movidos"] == [] and rel["espaco_necessario_bytes"] == 0
            assert rel["antes"] == rel["depois"]
            # o que ficou pendente continua sendo DITO a cada passada
            assert len(rel["sem_notebook"]) == 1 and len(rel["midia"]["mantidos"]) == 3
            assert len(rel["tarefas"]["nao_tocadas"]) == 2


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

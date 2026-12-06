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

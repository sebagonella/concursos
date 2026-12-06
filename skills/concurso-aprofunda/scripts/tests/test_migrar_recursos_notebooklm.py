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
import ast
import contextlib
import hashlib
import json
import os
import re
import shutil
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
        # `arquivo_principal` não acha a nota de um assunto cujo slug começa com
        # prefixo de mídia (`teste-de-hipoteses`): aí vale o nome que o gerador deu
        md = nlp.arquivo_principal(aprof) or next(aprof.glob(f"{aprof.parent.name}--*.md"))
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
    sem_principal = sum(1 for p in out.glob("*/*--*")
                        if p.is_dir() and nlp.arquivo_principal(p) is None)
    assert json.loads(r.stdout)["gerados"] == len(assuntos) * len(niveis) - sem_principal, r.stdout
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


def test_estado_novo_ou_desconhecido_fica_como_esta_e_id_vale_como_notebook():
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d))
        # em geração, com endereço e sem mídia: estado de hoje, não se mexe
        _envelhecer(_aprof(conc, "crase"), status="gerando", url=URL_NB)
        # estado que ninguém grava: não é traduzido, é DITO
        _envelhecer(_aprof(conc, "regencia"), status="pronto")
        # antigo, sem `notebooklm_url` mas com o id que a automação grava
        _envelhecer(_aprof(conc, "concordancia"), status="parcial", nb_id="xyz-9")
        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        assert "notebooklm_status: gerando" in _fm(_aprof(conc, "crase"))
        assert "notebooklm_status: pronto" in _fm(_aprof(conc, "regencia"))
        assert "notebooklm_status: criado" in _fm(_aprof(conc, "concordancia"))
        assert 'notebooklm_id: "xyz-9"' in _fm(_aprof(conc, "concordancia"))
        assert [e["estado"] for e in rel["pacotes"]["estados_desconhecidos"]] == ["pronto"]
        assert [(t["de"], t["para"]) for t in rel["pacotes"]["estados_traduzidos"]] == [
            ("parcial", "criado")]


def test_link_invalido_nao_conta_como_recurso_registrado():
    """Endereço que o site recusaria não prova que o recurso existe: a mídia
    daquele recurso entra em `midias_migradas`, o endereço é dito no relatório —
    e continua no pacote, porque não é a migração que apaga o que o usuário colou."""
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _aprof(conc)
        ruim = "https://evil.example/notebook/abc"
        nlp.gerar_para_pasta(aprof, aprof.parent, concurso=CONCURSO, materia="Português",
                             tpl=TPL, campos={"notebooklm_url": URL_NB,
                                              "notebooklm_link_video": ruim})
        _por_midia(aprof, "video")
        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        fm = _fm(aprof)
        assert 'notebooklm_midias_migradas: "video"' in fm and "notebooklm_status: conferir" in fm
        assert f'notebooklm_link_video: "{ruim}"' in fm
        assert [(li["chave"], bool(li["motivo"])) for li in rel["pacotes"]["links_invalidos"]] \
            == [("notebooklm_link_video", True)]
        assert rel["midia"]["com_link_registrado"] == []


# --------------------------------------------------------------------------- #
# Concurso e matéria: do pacote, da nota, ou a pasta é pulada
# --------------------------------------------------------------------------- #
def _tirar_campo(arq: Path, chave: str) -> None:
    txt = arq.read_text(encoding="utf-8")
    novo = re.sub(rf"^{chave}:.*\n", "", txt, count=1, flags=re.M)
    assert novo != txt, f"{arq.name} não tinha `{chave}:`"
    arq.write_text(novo, encoding="utf-8")


def test_concurso_e_materia_vem_do_pacote_ou_da_nota_e_sem_eles_a_pasta_e_pulada():
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d))
        # 1) só a NOTA sabe: o pacote antigo perdeu as duas chaves
        a = _envelhecer(_aprof(conc, "crase"), status="completo", url=URL_NB)
        _tirar_campo(a / "_fonte-notebooklm.md", "concurso")
        _tirar_campo(a / "_fonte-notebooklm.md", "materia")
        # 2) só o PACOTE sabe — e o que ele diz é o que nomeou o notebook
        b = _envelhecer(_aprof(conc, "regencia"))
        _tirar_campo(nlp.arquivo_principal(b), "concurso")
        _tirar_campo(nlp.arquivo_principal(b), "materia")
        # 3) ninguém sabe a matéria: pula, não chuta
        c = _envelhecer(_aprof(conc, "concordancia"), status="completo", url=URL_NB,
                        tarefa=False)
        _tirar_campo(c / "_fonte-notebooklm.md", "materia")
        _tirar_campo(nlp.arquivo_principal(c), "materia")
        _por_midia(c, "podcast")
        intacta = _hash_da_arvore(c)

        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        for aprof in (a, b):
            fm = _fm(aprof)
            assert 'materia: "Português"' in fm and f'concurso: "{CONCURSO}"' in fm, fm
            assert all(f"{k}:" in fm for k in CHAVES_LINK)
        assert rel["pacotes"]["pulados"] == [{
            "pasta": _rel(conc, c),
            "motivo": "nem o pacote nem a nota do assunto declaram a matéria"}]
        # na pasta pulada, nem o pacote nem a mídia são tocados
        assert _hash_da_arvore(c) == intacta
        assert [m["motivo"].split(":")[0] for m in rel["midia"]["mantidos"]] == ["pasta pulada"]
        assert rel["depois"]["pacotes_formato_antigo"] == 1


def test_nota_por_preencher_e_pulada_pelo_gerador_com_a_midia_no_lugar():
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",))
        aprof = _envelhecer(_aprof(conc), status="completo", url=URL_NB)
        md = nlp.arquivo_principal(aprof)
        md.write_text(md.read_text(encoding="utf-8") + "\n{RESUMO_COMPLETO}\n", encoding="utf-8")
        _por_midia(aprof, "podcast")
        intacta = _hash_da_arvore(aprof)
        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        assert "placeholder" in rel["pacotes"]["pulados"][0]["motivo"], rel["pacotes"]["pulados"]
        # a nota não é da regra "pasta pulada": a tarefa antiga sai dela do mesmo jeito
        mudou = {k for k, v in _hash_da_arvore(aprof).items() if intacta.get(k) != v}
        assert mudou == {md.name}, mudou
        assert (aprof / _nome_midia(aprof, "podcast")).exists()


# --------------------------------------------------------------------------- #
# Inventário por prefixo
# --------------------------------------------------------------------------- #
def test_midia_e_reconhecida_pelo_prefixo_e_nao_pela_extensao():
    midia = {
        "podcast-crase--padrao--alfa--X.m4a": "audio",
        "podcast-x.m4a.bak": "audio",                       # renomeada para gerar de novo
        "podcast-x.m4a.parcial": "audio",                   # download que morreu no meio
        "video-x.mp4.m4a.desconhecido": "video",            # container que o site não lê
        "resumo-audio-x.mp3": "audio",
        "mapa-mental-x.png": "mapa_mental",
        "mapa-x.svg": "mapa_mental",
        "report-x.md": "relatorio",
        "relatorio-x.pdf": "relatorio",
        "teste-x.md": "teste",
        "quiz-x.txt": "teste",
        "slides-x.pdf": mig.OUTROS,
        "infografico-x.png": mig.OUTROS,
        "tabela-dados-x.csv": mig.OUTROS,
    }
    for nome, recurso in midia.items():
        assert mig.classificar_midia(nome, "crase") == recurso, nome
    nunca = [
        "mapa-localizacao.json", "mapa-localizacao-pestana.json",
        "mapa-localizacao.json.bak", "mapa-localizacao.json.2.bak",
        "mapa-rosenthal.json",                              # o `--mapa` de uma 2ª fonte
        "crase--padrao--alfa--X_2026.md", "crase.md",       # a nota (atual e legado plano)
        "flashcards-crase--padrao--alfa--X_2026.md",
        "flashcards-crase--padrao--alfa--X_2026.csv",       # o do Anki
        "flashcards-crase--padrao--alfa--X_2026.md.bak",
        "cards.json", "_fonte-notebooklm.md", "_fonte-notebooklm.bak.md",
        "_fonte-notebooklm.md.2.bak", "_notebooklm-estado.json",
        "00-INDICE-portugues.md", "podcast.m4a", "podcasts-da-semana.md", "videoaula.mp4",
        ".tmp-abc.md",
    ]
    for nome in nunca:
        assert mig.classificar_midia(nome, "crase") == "", nome
    # o assunto cujo slug COMEÇA com prefixo de mídia: a nota dele não é mídia
    assert mig.classificar_midia("teste-de-hipoteses--padrao--alfa--X_2026.md",
                                 "teste-de-hipoteses") == ""
    assert mig.classificar_midia("teste-teste-de-hipoteses--padrao--alfa--X_2026.md",
                                 "teste-de-hipoteses") == "teste"


def test_prefixos_de_midia_sao_os_do_site_e_os_da_skill():
    """Uma tabela só, travada dos dois lados. O que o site conta como mídia
    baixada (`CATALOGO_MIDIAS`) e a migração não reconhecesse continuaria sendo
    contado depois de migrar; e o que a skill mandava gravar tem de estar aqui."""
    import ampliar_aprofundamento as amp
    import renomear_aprof as ren
    nossos = set(mig.PREFIXOS_MIDIA)
    assert {p.rstrip("-") for p in amp.PREFIXOS_MIDIA} <= nossos
    assert {p.rstrip("-") for p in ren.PREFIXOS_RENOMEAR} - {"flashcards"} <= nossos
    assert "flashcards" not in nossos, "o baralho do vault não é mídia"
    assert set(mig.PREFIXOS_MIDIA.values()) <= set(CHAVES) | {mig.OUTROS}

    aqui = Path(__file__).resolve()
    rel = Path("concurso-publica") / "scripts" / "site_collector.py"
    coletor = next((c for c in (aqui.parents[3] / rel, aqui.parents[4] / "skills" / rel)
                    if c.exists()), None)
    if coletor is None:
        return                      # skill instalada sem a irmã: nada a comparar
    catalogo = next(
        ast.literal_eval(no.value) for no in ast.parse(coletor.read_text(encoding="utf-8")).body
        if isinstance(no, ast.Assign)
        and any(getattr(t, "id", "") == "CATALOGO_MIDIAS" for t in no.targets))
    do_site = {pref: chave for chave, (prefixos, *_resto) in catalogo.items()
               for pref in prefixos}
    assert set(do_site) == nossos, (
        f"prefixos de mídia divergiram — só no site: {sorted(set(do_site) - nossos)}; "
        f"só na migração: {sorted(nossos - set(do_site))}")
    # tipo do catálogo do site -> recurso de hoje; o que não tem par é "outros"
    recurso_de = {"podcast": "audio", "video": "video", "mapa_mental": "mapa_mental",
                  "report": "relatorio", "teste": "teste"}
    for pref, tipo in do_site.items():
        assert mig.PREFIXOS_MIDIA[pref] == recurso_de.get(tipo, mig.OUTROS), pref


def test_so_a_midia_sai_da_pasta_e_tipo_sem_recurso_vai_como_outros():
    """No disco: a pasta com tudo o que NÃO é mídia ao lado da mídia."""
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase", "Teste de hipóteses"))
        aprof = _envelhecer(_aprof(conc), status="completo", url=URL_NB, tarefa=False)
        base = nlp.arquivo_principal(aprof).stem
        fica = {
            "mapa-localizacao.json": b'{"livro": "L.pdf"}',
            "mapa-localizacao-alfa.json": b"{}",
            "mapa-rosenthal.json": b"{}",
            "_notebooklm-estado.json": b'{"notebook_id": "abc-123"}',
            # (o nome ordena DEPOIS da nota: `arquivo_principal` pega o primeiro `.md`)
            "zz-anotacoes-minhas.md": b"# minhas\n",
        }
        for nome, dados in fica.items():
            (aprof / nome).write_bytes(dados)
        intocados = [nlp.arquivo_principal(aprof), aprof / "cards.json",
                     aprof / f"flashcards-{base}.md", aprof / f"flashcards-{base}.csv",
                     *(aprof / n for n in fica)]
        antes = {p.name: p.read_bytes() for p in intocados}
        _por_midia(aprof, "podcast", "podcast-bak", "slides")
        # o assunto de slug `teste-…`: `arquivo_principal` não acha a nota, a pasta
        # é pulada — e a nota, que começa com prefixo de mídia, NÃO é levada
        th = _aprof(conc, "teste-de-hipoteses")
        assert nlp.arquivo_principal(th) is None
        nota_th = th / "teste-de-hipoteses--padrao--alfa--X_2026.md"
        assert nota_th.exists()
        th_antes = _hash_da_arvore(th)

        bkp = Path(d) / "bkp"
        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        assert {p.name: p.read_bytes() for p in intocados} == antes
        assert sorted(Path(m["arquivo"]).name for m in rel["midia"]["movidos"]) == sorted([
            f"podcast-{base}.m4a", f"podcast-{base}.m4a.bak", f"slides-{base}.pdf"])
        assert rel["midia"]["por_recurso"] == {
            "audio": {"arquivos": 2, "bytes": rel["midia"]["por_recurso"]["audio"]["bytes"]},
            mig.OUTROS: {"arquivos": 1, "bytes": rel["midia"]["por_recurso"][mig.OUTROS]["bytes"]}}
        # "outros" sai do vault, mas não é recurso: não entra na lista a conferir
        assert 'notebooklm_midias_migradas: "audio"' in _fm(aprof)
        manifesto = json.loads((bkp / "manifesto.json").read_text(encoding="utf-8"))
        assert sorted(a["recurso"] for a in manifesto["arquivos"]) == ["audio", "audio", "outros"]

        assert _hash_da_arvore(th) == th_antes, "mexeu na pasta sem .md principal"
        assert [p["pasta"] for p in rel["pacotes"]["pulados"]] == [_rel(conc, th)]


# --------------------------------------------------------------------------- #
# A tarefa "(Etapa NotebookLM)"
# --------------------------------------------------------------------------- #
def test_remover_tarefa_so_tira_a_linha_exata_e_nao_deixa_branco_duplo():
    alvo = TAREFA_ANTIGA.encode("utf-8")
    assert mig.TAREFAS_ANTIGAS == (TAREFA_ANTIGA,), "o texto removido não é o dos templates"
    casos = [
        # (antes, depois, quantas)
        (b"- [ ] Ler\n" + alvo + b"\n\n---\n", b"- [ ] Ler\n\n---\n", 1),
        # sozinha entre duas linhas em branco: uma delas vai junto
        (b"## Para estudar\n\n" + alvo + b"\n\n---\nfim\n", b"## Para estudar\n\n---\nfim\n", 1),
        # última linha do arquivo, com e sem quebra final (o `assunto-proprio-detalhado`)
        (b"- [ ] Ler\n" + alvo + b"\n", b"- [ ] Ler\n", 1),
        (b"- [ ] Ler\n" + alvo, b"- [ ] Ler\n", 1),
        # CRLF fica CRLF
        (b"- [ ] Ler\r\n" + alvo + b"\r\n\r\n---\r\n", b"- [ ] Ler\r\n\r\n---\r\n", 1),
        # duas vezes (o `--corrigir` do validador reinseria a seção)
        (alvo + b"\nmeio\n" + alvo + b"\n", b"meio\n", 2),
    ]
    for antes, depois, quantas in casos:
        assert mig.remover_tarefa(antes) == (depois, quantas), antes
        assert b"\n\n\n" not in depois and b"\r\n\r\n\r\n" not in depois
    nao_e_ela = [
        alvo.replace(b"- [ ]", b"- [x]"),                 # marcada
        alvo.replace(b"- [ ]", b"- [X]") + " ✅ 2026-11-02".encode("utf-8"),
        alvo + b" ",                                      # espaço no fim: alguém editou
        b"  " + alvo,                                     # recuada: virou subtarefa
        alvo.replace(b"- [ ]", b"* [ ]"),
        alvo.replace(b"podcast/mapa mental", b"podcast"),
        b"> " + alvo,
        alvo[:-1],
    ]
    for linha in nao_e_ela:
        dados = b"antes\n" + linha + b"\ndepois\n"
        assert mig.remover_tarefa(dados) == (dados, 0), linha


def test_tarefa_antiga_sai_da_nota_e_o_resto_fica_byte_a_byte():
    """As quatro formas de nota que os templates geram (livro e material próprio,
    nos dois níveis), pelo gerador real. A nota da 0.18.0 é a de hoje mais UMA
    linha — então tirar a linha tem de devolver, byte a byte, a nota de hoje."""
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase",), niveis=("padrao", "detalhado"))
        assuntos = _aprof(conc).parents[1]
        lista = Path(d) / "assuntos.txt"
        lista.write_text("Crase\n", encoding="utf-8")
        for nivel in ("padrao", "detalhado"):
            r = _rodar("build_subject_md.py", "--assuntos", lista, "--proprio", "--nivel", nivel,
                       "--materia", "Português", "--out-dir", assuntos, "--concurso", CONCURSO)
            assert r.returncode == 0, r.stderr
        pastas = sorted(p for p in (assuntos / "crase").iterdir() if p.is_dir())
        assert [p.name for p in pastas] == ["detalhado--alfa", "detalhado--proprio",
                                           "padrao--alfa", "padrao--proprio"]
        originais = {}
        for aprof in pastas:
            md = nlp.arquivo_principal(aprof)
            md.write_text(re.sub(r"\{[A-Z_]{3,}\}", "conteúdo", md.read_text(encoding="utf-8")),
                          encoding="utf-8")
            originais[md] = _por_tarefa_antiga(md)
            assert md.read_bytes().count(TAREFA_ANTIGA.encode("utf-8")) == 1
        # o `assunto-proprio-detalhado` antigo TERMINAVA na tarefa
        assert any(md.read_bytes().rstrip(b"\n").endswith(TAREFA_ANTIGA.encode("utf-8"))
                   for md in originais), "nenhuma nota termina na tarefa: o fixture não cobre"

        bkp = Path(d) / "bkp"
        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        assert sorted(t["arquivo"] for t in rel["tarefas"]["removidas"]) == \
            sorted(_rel(conc, md) for md in originais)
        assert all(t["linhas"] == 1 for t in rel["tarefas"]["removidas"])
        assert rel["tarefas"]["nao_tocadas"] == []
        for md, original in originais.items():
            assert md.read_bytes() == original, f"sobrou diferença em {md.name}"
            # a nota de ANTES está no backup, com a linha
            guardada = bkp / "backups-do-conteudo" / (_rel(conc, md) + ".bak")
            assert TAREFA_ANTIGA.encode("utf-8") in guardada.read_bytes()
            assert not md.with_name(md.name + ".bak").exists()
        assert rel["antes"]["linhas_etapa_notebooklm"] == 4
        assert rel["depois"]["linhas_etapa_notebooklm"] == 0


def test_tarefa_marcada_ou_com_outro_texto_nao_e_tocada_e_e_listada():
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d))
        marcada = TAREFA_ANTIGA.replace("- [ ]", "- [x]")
        editada = "- [ ] (Etapa NotebookLM) Gerar só o podcast"
        notas = {}
        for assunto, linha in (("crase", marcada), ("regencia", editada),
                               ("concordancia", TAREFA_ANTIGA + "  ")):
            md = nlp.arquivo_principal(_aprof(conc, assunto))
            _por_tarefa_antiga(md, linha)
            notas[md] = (md.read_bytes(), linha)
        # o texto EXATO num arquivo que não é nota de assunto: também não é daqui
        indice = _aprof(conc).parents[2] / "00-INDICE-portugues.md"
        indice.write_text(f"# Índice\n\n{TAREFA_ANTIGA}\n", encoding="utf-8")
        antes = _hash_da_arvore(conc)

        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        assert rel["tarefas"]["removidas"] == []
        for md, (dados, _linha) in notas.items():
            assert md.read_bytes() == dados, f"mexeu em {md.name}"
        assert indice.read_bytes() == f"# Índice\n\n{TAREFA_ANTIGA}\n".encode("utf-8")
        assert _hash_da_arvore(conc) == antes, "nada havia para mudar neste vault"
        achadas = {(Path(t["arquivo"]).name.split("--")[0], t["motivo"], t["texto"])
                   for t in rel["tarefas"]["nao_tocadas"]}
        assert achadas == {
            ("crase", "marcada", marcada),
            ("regencia", "texto diferente", editada),
            ("concordancia", "texto diferente", TAREFA_ANTIGA),     # `texto` vem sem as pontas
            ("00-INDICE-portugues.md", "fora de nota de assunto", TAREFA_ANTIGA),
        }, achadas
        assert all(t["linha"] > 0 for t in rel["tarefas"]["nao_tocadas"])
        assert rel["antes"]["linhas_etapa_notebooklm"] == 4 == \
            rel["depois"]["linhas_etapa_notebooklm"]


# --------------------------------------------------------------------------- #
# Wikilinks para a mídia que saiu
# --------------------------------------------------------------------------- #
def test_wikilink_para_midia_movida_e_listado_e_nao_reescrito():
    with tempfile.TemporaryDirectory() as d:
        conc = _montar(Path(d), assuntos=("Crase", "Regência"))
        a = _envelhecer(_aprof(conc, "crase"), status="completo", url=URL_NB, tarefa=False)
        b = _envelhecer(_aprof(conc, "regencia"), tarefa=False)        # sem notebook: fica
        _por_midia(a, "podcast", "video", "report")
        _por_midia(b, "podcast")
        pod, vid, rep = (_nome_midia(a, t) for t in ("podcast", "video", "report"))
        # o pacote antigo já traz wikilinks para a mídia ("Arquivos gerados")
        assert f"[[{pod}]]" in _pack(a)

        nota = nlp.arquivo_principal(a)
        nota.write_text(nota.read_text(encoding="utf-8") + f"\nOuvir: ![[{pod}]]\n",
                        encoding="utf-8")
        plano = conc / "_COMUM" / "02-CRONOGRAMA.md"
        plano.write_text(
            f"| dia | o quê |\n|---|---|\n| 1 | [[{vid}\\|vídeo da crase]] |\n"
            f"- relatório: [[{rep[:-3]}]] e [[pasta/qualquer/{rep}#Regras|as regras]]\n"
            f"- fica onde está: [[{_nome_midia(b, 'podcast')}]]\n"
            f"- não é mídia: [[{nota.stem}]] e [[flashcards-{nota.stem}]]\n", encoding="utf-8")
        textos = {p: p.read_bytes() for p in (nota, plano)}

        rel, rc = mig.migrar(conc, Path(d) / "bkp", aplicar=True)
        assert rc == 0, rel.get("erro")
        for p, dados in textos.items():
            assert p.read_bytes() == dados, f"reescreveu wikilink em {p.name}"
        achados = sorted((Path(w["arquivo"]).name, w["link"], Path(w["midia"]).name)
                         for w in rel["wikilinks_pendentes"])
        assert achados == sorted([
            (nota.name, f"![[{pod}]]", pod),
            ("02-CRONOGRAMA.md", f"[[{vid}\\|vídeo da crase]]", vid),
            ("02-CRONOGRAMA.md", f"[[{rep[:-3]}]]", rep),
            ("02-CRONOGRAMA.md", f"[[pasta/qualquer/{rep}#Regras|as regras]]", rep),
        ]), achados
        assert all(w["linha"] > 0 for w in rel["wikilinks_pendentes"])
        # os do pacote não são pendência: o pacote foi regenerado sem eles
        assert "[[" not in _pack(a)


# --------------------------------------------------------------------------- #
# Recolher os backups
# --------------------------------------------------------------------------- #
def _backups_na_arvore(raiz: Path) -> list[str]:
    return sorted(p.relative_to(raiz).as_posix() for p in raiz.rglob("*")
                  if p.is_file() and (p.name.endswith(".bak") or p.name.endswith(".bak.md")))


def test_backups_sao_recolhidos_inclusive_os_que_a_migracao_criou():
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        crase = _aprof(conc, "crase")
        nota = nlp.arquivo_principal(crase)
        pacote_antigo, nota_antiga = (crase / "_fonte-notebooklm.md").read_bytes(), nota.read_bytes()
        ja_havia = _backups_na_arvore(conc)
        assert len(ja_havia) == 4          # 3 de conteúdo + o podcast `.m4a.bak`

        rel, rc = mig.migrar(conc, bkp, aplicar=True)
        assert rc == 0, rel.get("erro")
        assert _backups_na_arvore(conc) == [], "sobrou backup ao lado do conteúdo"
        guardados = bkp / "backups-do-conteudo"
        movidos = rel["backups"]["movidos"]
        assert rel["backups"]["arquivos"] == len(movidos) == 10
        for caminho in movidos:
            assert (guardados / caminho).is_file(), caminho
        r = _rel(conc, crase)
        # o pacote da 0.18.0, inteiro, é o backup mais recente…
        assert (guardados / r / "_fonte-notebooklm.bak.md").read_bytes() == pacote_antigo
        # …e o `.bak.md` que já estava lá desceu, não foi sobrescrito
        assert (guardados / r / "_fonte-notebooklm.md.bak").read_text(encoding="utf-8") == \
            "pacote de duas gerações atrás\n"
        assert (guardados / r / (nota.name + ".bak")).read_bytes() == nota_antiga
        assert (guardados / "_COMUM/03-APROFUNDAMENTO/portugues/00-INDICE-portugues.md.bak"
                ).read_text(encoding="utf-8") == "índice antigo\n"

        manifesto = json.loads((guardados / "manifesto.json").read_text(encoding="utf-8"))
        assert sorted(a["caminho"] for a in manifesto["arquivos"]) == sorted(movidos)
        for item in manifesto["arquivos"]:
            dados = (guardados / item["caminho"]).read_bytes()
            assert item["bytes"] == len(dados)
            assert item["sha256"] == hashlib.sha256(dados).hexdigest()
            assert "recurso" not in item and item["data"]
        assert rel["backups"]["bytes"] == sum(a["bytes"] for a in manifesto["arquivos"])


def test_so_backups_faz_apenas_o_ultimo_passo():
    with tempfile.TemporaryDirectory() as d:
        conc, bkp = _cenario(Path(d))
        antes = _hash_da_arvore(conc)
        simulado, rc = mig.migrar(conc, bkp, so_backups=True)
        assert rc == 0 and _hash_da_arvore(conc) == antes and not bkp.exists()
        rel, rc = mig.migrar(conc, bkp, so_backups=True, aplicar=True)
        assert rc == 0, rel.get("erro")
        assert _sem_aplicado(rel) == _sem_aplicado(simulado)
        assert rel["modo"] == "so-backups"
        assert "pacotes" not in rel and "midia" not in rel and "tarefas" not in rel

        depois = _hash_da_arvore(conc)
        sumiram = sorted(set(antes) - set(depois))
        assert sumiram == sorted(rel["backups"]["movidos"]) and len(sumiram) == 3
        assert {k: v for k, v in antes.items() if k not in sumiram} == depois, \
            "--so-backups mexeu em algo além dos backups"
        # a mídia com nome de backup não é backup de conteúdo: fica, e é dita
        bak = _aprof(conc, "crase") / (_nome_midia(_aprof(conc, "crase"), "podcast") + ".bak")
        assert bak.exists()
        assert [i["arquivo"] for i in rel["backups"]["ignorados"]] == [_rel(conc, bak)]
        assert rel["antes"]["arquivos_de_backup"] == 3 and rel["depois"]["arquivos_de_backup"] == 0
        assert rel["depois"]["pacotes_formato_antigo"] == 3, "regenerou pacote"
        assert not (bkp / "manifesto.json").exists(), "manifesto de mídia sem mídia movida"
        for caminho in sumiram:
            assert (bkp / "backups-do-conteudo" / caminho).is_file()

        # de novo: nada a fazer, nada escrito
        backup = _hash_da_arvore(bkp)
        rel, rc = mig.migrar(conc, bkp, so_backups=True, aplicar=True)
        assert rc == 0 and rel["backups"]["movidos"] == []
        assert _hash_da_arvore(conc) == depois and _hash_da_arvore(bkp) == backup

    # e serve num concurso que nem tem aprofundamento
    with tempfile.TemporaryDirectory() as d:
        conc = Path(d) / "CONCURSOS" / "Y_2026"
        (conc / "_COMUM" / "01-EDITAL").mkdir(parents=True)
        (conc / "_COMUM" / "01-EDITAL" / "analise.md.bak").write_text("x", encoding="utf-8")
        rel, rc = mig.migrar(conc, Path(d) / "bkp", so_backups=True, aplicar=True)
        assert rc == 0 and rel["backups"]["movidos"] == ["_COMUM/01-EDITAL/analise.md.bak"]
        rel, rc = mig.migrar(conc, Path(d) / "bkp")
        assert rc == 2 and "nenhuma pasta de aprofundamento" in rel["erro"]


def test_backup_nunca_apaga_backup_nem_no_destino():
    """Dois backups com o MESMO caminho e conteúdo diferente (a migração de hoje e
    a de um outro dia, na mesma pasta de backup): o segundo ganha outro nome."""
    with tempfile.TemporaryDirectory() as d:
        conc = Path(d) / "CONCURSOS" / "Y_2026"
        conc.mkdir(parents=True)
        bkp = Path(d) / "bkp"
        for geracao in ("primeira", "segunda", "terceira"):
            (conc / "nota.md.bak").write_text(geracao, encoding="utf-8")
            rel, rc = mig.migrar(conc, bkp, so_backups=True, aplicar=True)
            assert rc == 0, rel.get("erro")
        guardados = bkp / "backups-do-conteudo"
        assert (guardados / "nota.md.bak").read_text(encoding="utf-8") == "primeira"
        assert (guardados / "nota.md.bak.bak").read_text(encoding="utf-8") == "segunda"
        assert (guardados / "nota.md.bak.2.bak").read_text(encoding="utf-8") == "terceira"
        manifesto = json.loads((guardados / "manifesto.json").read_text(encoding="utf-8"))
        assert [a.get("guardado_como") for a in manifesto["arquivos"]] == [
            None, "nota.md.bak.bak", "nota.md.bak.2.bak"]
        # o mesmo conteúdo de novo: é a retomada — nada é copiado outra vez
        (conc / "nota.md.bak").write_text("segunda", encoding="utf-8")
        antes = _hash_da_arvore(bkp)
        rel, rc = mig.migrar(conc, bkp, so_backups=True, aplicar=True)
        assert rc == 0 and rel["backups"]["ja_no_backup"] == 1
        assert rel["espaco_necessario_bytes"] == 0
        assert _hash_da_arvore(bkp) == antes and not (conc / "nota.md.bak").exists()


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

#!/usr/bin/env python3
"""Testes do transportar_aprofundamento.py: o aprofundamento vai da versão anterior
do concurso para a oficial, por cópia.

O aprofundamento sai dos GERADORES REAIS (build_subject_md, flashcards_gen,
notebooklm_pack), e a tabela de equivalência dos tópicos sai do `continuidade.py`
da concurso-planeja, de verdade: fixture que inventa o que o gerador não produz é
teste que se autoconfirma.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))

TRANSPORTAR = ROOT / "transportar_aprofundamento.py"
CONTINUIDADE = ROOT.parents[1] / "concurso-planeja" / "scripts" / "continuidade.py"
ANT, NOVA, CARGO = "X_2026_PREVISTO", "X_2026", "CARGO-A"
LIT_CRASE = "Emprego do sinal indicativo de crase."
LIT_PONT = "Emprego dos sinais de pontuação."


def _rodar(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})


def _meta(c: Path, **extra) -> None:
    meta = {"materias": [{"materia_id": "portugues", "nome": "Português",
                          "cargos_ids": [CARGO]}], **extra}
    (c / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def _mapa(c: Path, topicos: list[tuple[int, str, str]]) -> None:
    """Mapa como a concurso-prep grava: `## N. Título` com os literais do edital."""
    pasta = c / "_COMUM" / "03-MAPAS-COMUNS"
    pasta.mkdir(parents=True, exist_ok=True)
    corpo = "".join(f"## {n}. {t}\n\n### Tópicos do edital (literais)\n- {lit}\n\n"
                    "### Subtópicos derivados\n\n- [ ] Regra geral\n\n"
                    for n, t, lit in topicos)
    (pasta / "01-portugues.md").write_text(
        "---\nmateria_id: portugues\n---\n# Mapa de Estudo — Português\n\n" + corpo,
        encoding="utf-8")


def _aprofundar(c: Path, assunto: str, topico_id: str, topico: str) -> Path:
    """Um aprofundamento pelos geradores reais, com o corpo escrito "pelo agente"."""
    out = c / "_COMUM" / "03-APROFUNDAMENTO" / "portugues" / "assuntos"
    mapa = c.parent / f"loc-{assunto}.json"
    mapa.write_text(json.dumps({
        "livro": "L.pdf", "materia": "Português",
        "localizacoes": {assunto: {"paginas": [1, 9], "confianca": "alta", "metodo": "toc"}},
    }), encoding="utf-8")
    r = _rodar(ROOT / "build_subject_md.py", "--mapa", mapa, "--out-dir", out,
               "--fontes", "Livro A (Alfa)", "--concurso", c.name, "--materia", "Português",
               "--materia-id", "portugues", "--topico-id", topico_id, "--topico", topico)
    assert r.returncode == 0, r.stderr
    pasta = next(p for p in (out / assunto.lower()).iterdir() if p.is_dir())
    md = next(pasta.glob(f"{assunto.lower()}--*.md"))
    md.write_text(re.sub(r"\{[A-Z_]{3,}\}", "conteúdo real escrito à mão",
                         md.read_text(encoding="utf-8")), encoding="utf-8")
    cards = pasta / "cards.json"
    cards.write_text(json.dumps({"assunto": assunto, "materia": "Português",
                                 "cards": [{"front": f"O que é {assunto}?", "back": "Isto."}]}),
                     encoding="utf-8")
    r = _rodar(ROOT / "flashcards_gen.py", "--cards", cards, "--out-dir", pasta,
               "--aprofundamento", pasta.name, "--concurso", c.name)
    assert r.returncode == 0, r.stderr
    r = _rodar(ROOT / "notebooklm_pack.py", "--assuntos-dir", out, "--concurso", c.name,
               "--materia", "Português")
    assert r.returncode == 0, r.stderr
    return pasta


def _acrescentar(md: Path, texto: str) -> None:
    md.write_text(md.read_text(encoding="utf-8") + texto, encoding="utf-8")


def _cenario(d: Path, *, pontuacao_mantida: bool = True, com_tabela: bool = True):
    """Prevista com dois assuntos aprofundados (crase e pontuação), um índice e uma
    aferição; a oficial reescreve o título da crase (o literal é o mesmo) e, se
    `pontuacao_mantida` é falso, troca o literal da pontuação (fica sem par)."""
    raiz = d / "CONCURSOS"
    ant, nova = raiz / ANT, raiz / NOVA
    for c in (ant, nova):
        (c / CARGO).mkdir(parents=True)
    _meta(ant, modo="previsto")
    _meta(nova, modo="oficial", reconciliado_de=ANT)
    _mapa(ant, [(1, "Crase", LIT_CRASE), (2, "Pontuação", LIT_PONT)])
    _mapa(nova, [(1, "Ortografia", "Ortografia oficial."),
                 (2, "Emprego do acento grave", LIT_CRASE),
                 (3, "Pontuação" if pontuacao_mantida else "Sinais gráficos",
                  LIT_PONT if pontuacao_mantida else "Uso de aspas e parênteses em textos.")])
    crase = _aprofundar(ant, "Crase", "crase", "1. Crase")
    pont = _aprofundar(ant, "Pontuacao", "pontuacao", "2. Pontuação")

    materia = crase.parents[2]
    crase_md = next(crase.glob("crase--*.md"))
    pont_md = next(pont.glob("pontuacao--*.md"))
    rel_pacote = crase.relative_to(ant) / "_fonte-notebooklm"
    # o que o agente escreve: o índice da matéria, a aferição e links entre notas
    (materia / "00-INDICE-PORTUGUES.md").write_text(
        f"---\nconcurso: {ANT}\n---\n# Índice\n\n"
        f"- [[{crase_md.relative_to(ant).with_suffix('')}|Crase]]\n"
        f"- [[{pont_md.relative_to(ant).with_suffix('')}|Pontuação]]\n", encoding="utf-8")
    (materia / "00-AFERICAO-PROVA-2023.md").write_text(
        f"---\nconcurso: {ANT}\n---\n# Aferição\n\nMaterial aferido: [[{crase_md.stem}]]\n",
        encoding="utf-8")
    leis = ant / "_COMUM" / "04-MATERIAIS" / "leis-baixadas"
    leis.mkdir(parents=True)
    (leis / "lei-da-crase.pdf").write_bytes(b"pdf")
    (leis / "lei-so-da-prevista.pdf").write_bytes(b"pdf")
    leis_nova = nova / "_COMUM" / "04-MATERIAIS" / "leis-baixadas"
    leis_nova.mkdir(parents=True)
    (leis_nova / "lei-da-crase.pdf").write_bytes(b"pdf novo")
    _acrescentar(crase_md,
                 f"\n- Relacionado: [[{pont_md.stem}|Pontuação]] · [[00-INDICE-PORTUGUES]]"
                 f"\n- Pacote: [[{rel_pacote}]]"
                 f"\n- Aferição: [[{ANT}/{materia.relative_to(ant)}/00-AFERICAO-PROVA-2023|1ª]]"
                 f"\n- Lei: [[30_AREAS/CARREIRA/CONCURSOS/{ANT}/_COMUM/04-MATERIAIS/leis-baixadas/lei-da-crase.pdf]]"
                 f"\n- Outra: [[30_AREAS/CARREIRA/CONCURSOS/{ANT}/_COMUM/04-MATERIAIS/leis-baixadas/lei-so-da-prevista.pdf]]\n")
    if com_tabela:
        r = _rodar(CONTINUIDADE, "--concurso-dir", nova, "--cargo", CARGO, "--aplicar",
                   "--backup-dir", d / "bk", "--hoje", "2026-12-08")
        assert r.returncode == 0, r.stdout + r.stderr
    return ant, nova, crase, pont


def _transportar(nova: Path, *extra) -> tuple[int, dict]:
    r = _rodar(TRANSPORTAR, "--concurso-dir", nova, *extra)
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        raise AssertionError(r.stdout + r.stderr)


def _hash(pasta: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(pasta.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(pasta)).encode() + p.read_bytes())
    return h.hexdigest()


def _destino(nova: Path, pasta_ant: Path, ant: Path) -> Path:
    return nova / pasta_ant.relative_to(ant)


# --------------------------------------------------------------------------- #
def test_simula_por_padrao_e_nao_grava():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, _ = _cenario(Path(d))
        rc, out = _transportar(nova)
        assert rc == 0, out
        assert out["aplicado"] is False and out["resumo"]["copiados"] == 2, out["resumo"]
        assert not (nova / "_COMUM" / "03-APROFUNDAMENTO").exists(), "a simulação gravou"


def test_copia_com_o_nome_e_o_topico_da_versao_nova_e_a_anterior_fica_intacta():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, _ = _cenario(Path(d))
        antes = _hash(ant)
        rc, out = _transportar(nova, "--aplicar")
        assert rc == 0 and out["anterior_intacta"] is True, out
        assert _hash(ant) == antes, "a versão anterior mudou"

        dest = _destino(nova, crase, ant)
        nomes = sorted(p.name for p in dest.iterdir())
        assert f"crase--padrao--alfa--{NOVA}.md" in nomes, nomes
        assert f"flashcards-crase--padrao--alfa--{NOVA}.md" in nomes, nomes
        assert f"flashcards-crase--padrao--alfa--{NOVA}.csv" in nomes, nomes
        assert not any(ANT in n for n in nomes), nomes

        md = (dest / f"crase--padrao--alfa--{NOVA}.md").read_text(encoding="utf-8")
        assert f'concurso: "{NOVA}"' in md
        # o título mudou no edital; o literal é o mesmo: o par é certo
        assert "topico_id: [emprego-do-acento-grave]" in md, md[:600]
        assert 'topico: ["2. Emprego do acento grave"]' in md, md[:600]
        fc = (dest / f"flashcards-crase--padrao--alfa--{NOVA}.md").read_text(encoding="utf-8")
        assert "flashcards/x_2026/portugues" in fc and "x_2026_previsto" not in fc, fc[:400]
        mudados = [c["topicos_mudados"] for c in out["copiados"]]
        assert {"crase": "emprego-do-acento-grave"} in mudados, mudados


def test_o_pacote_do_notebooklm_continua_descrevendo_o_notebook_que_existe():
    """`nome_notebook`, as fontes e os prompts ficam com o nome de lá: renomear faria a
    concurso-notebooklm criar notebooks em dobro. Só o `concurso:` muda."""
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, _ = _cenario(Path(d))
        original = (crase / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        _transportar(nova, "--aplicar")
        copia = (_destino(nova, crase, ant) / "_fonte-notebooklm.md").read_text(encoding="utf-8")
        assert f'concurso: "{NOVA}"' in copia
        assert f'nome_notebook: "{ANT} — Crase — padrao--alfa"' in copia, copia[:1500]
        assert f"crase--padrao--alfa--{ANT}.md" in copia, "a fonte do notebook mudou de nome"
        assert copia.replace(f'concurso: "{NOVA}"', f'concurso: "{ANT}"', 1) == original


def test_afericao_nao_viaja_e_o_link_para_ela_fica_na_anterior():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, _ = _cenario(Path(d))
        rc, out = _transportar(nova, "--aplicar")
        materia_nova = _destino(nova, crase, ant).parents[1].parent
        assert not (materia_nova / "00-AFERICAO-PROVA-2023.md").exists()
        assert (materia_nova / "00-INDICE-PORTUGUES.md").is_file()
        assert any("00-AFERICAO" in x for x in out["nao_copiados_afericoes"]), out
        md = next(_destino(nova, crase, ant).glob("crase--*.md")).read_text(encoding="utf-8")
        assert f"[[{ANT}/_COMUM/03-APROFUNDAMENTO/portugues/00-AFERICAO-PROVA-2023|1ª]]" in md


def test_links_apontam_para_a_copia_sem_ficar_ambiguos():
    """Copiado, o alvo existe nas duas versões: o link que não diz o concurso fica
    ambíguo no Obsidian. Na cópia, ele ganha a pasta do concurso."""
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, pont = _cenario(Path(d))
        _transportar(nova, "--aplicar")
        dest = _destino(nova, crase, ant)
        md = next(dest.glob("crase--*.md")).read_text(encoding="utf-8")
        assert f"[[pontuacao--padrao--alfa--{NOVA}|Pontuação]]" in md, md[-900:]
        assert f"[[{NOVA}/_COMUM/03-APROFUNDAMENTO/portugues/00-INDICE-PORTUGUES]]" in md
        assert f"[[{NOVA}/{crase.relative_to(ant)}/_fonte-notebooklm]]" in md
        # a lei que a oficial também tem passa a ser a dela; a que só a prevista tem, não
        assert f"CONCURSOS/{NOVA}/_COMUM/04-MATERIAIS/leis-baixadas/lei-da-crase.pdf]]" in md
        assert f"CONCURSOS/{ANT}/_COMUM/04-MATERIAIS/leis-baixadas/lei-so-da-prevista.pdf]]" in md
        indice = (dest.parents[1].parent / "00-INDICE-PORTUGUES.md").read_text(encoding="utf-8")
        assert f"concurso: {NOVA}" in indice
        assert f"crase--padrao--alfa--{NOVA}|Crase]]" in indice, indice
        assert ANT not in indice.split("---", 2)[2], indice


def test_topico_sem_par_vira_pendencia_e_nao_e_copiado():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, pont = _cenario(Path(d), pontuacao_mantida=False)
        rc, out = _transportar(nova, "--aplicar")
        assert rc == 0, out
        assert out["resumo"]["copiados"] == 1, out["resumo"]
        p = [x for x in out["pendencias"] if "pontuacao" in x["aprofundamento"]]
        assert p and p[0]["motivo"] in ("sem_par", "par_provavel"), out["pendencias"]
        assert not _destino(nova, pont, ant).exists()
        # o link para o que não foi copiado continua na anterior, que existe
        md = next(_destino(nova, crase, ant).glob("crase--*.md")).read_text(encoding="utf-8")
        assert f"[[pontuacao--padrao--alfa--{ANT}|Pontuação]]" in md


def test_sem_tabela_de_equivalencia_recusa_e_diz_o_comando():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, _, _ = _cenario(Path(d), com_tabela=False)
        rc, out = _transportar(nova)
        assert rc == 2 and out["recusado"] == "sem_equivalencias", out
        assert "continuidade.py" in out["motivo"], out


def test_versao_que_nao_nasceu_de_reconciliacao_recusa():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, _, _ = _cenario(Path(d))
        rc, out = _transportar(ant)
        assert rc == 2 and out["recusado"] == "sem_versao_anterior", out


def test_o_que_ja_existe_na_nova_e_pulado_nunca_sobrescrito():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, crase, _ = _cenario(Path(d))
        dest = _destino(nova, crase, ant)
        dest.mkdir(parents=True)
        (dest / "meu.md").write_text("escrito na oficial", encoding="utf-8")
        rc, out = _transportar(nova, "--aplicar")
        assert [x["motivo"] for x in out["pendencias"]] == ["ja_existe_na_nova"], out["pendencias"]
        assert sorted(p.name for p in dest.iterdir()) == ["meu.md"]


def test_rodar_de_novo_nao_duplica_nem_sobrescreve():
    with tempfile.TemporaryDirectory() as d:
        ant, nova, _, _ = _cenario(Path(d))
        _transportar(nova, "--aplicar")
        antes = _hash(nova)
        rc, out = _transportar(nova, "--aplicar")
        assert rc == 0 and out["resumo"]["copiados"] == 0, out["resumo"]
        assert _hash(nova) == antes


def test_usa_a_maquina_de_renomear_compartilhada():
    """A regra de layout mora num lugar só (renomear_aprof.py)."""
    import renomear_aprof as ren
    import transportar_aprofundamento as tr
    assert tr.planejar_movimentos is ren.planejar_movimentos
    assert tr.reescrever_wikilinks_entre_concursos is ren.reescrever_wikilinks_entre_concursos
    assert tr.PREFIXO_PACOTE is ren.PREFIXO_PACOTE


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

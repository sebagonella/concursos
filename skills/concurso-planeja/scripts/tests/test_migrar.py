#!/usr/bin/env python3
"""Testes da pasta própria da pessoa (planeja 0.10.0): a migração do formato antigo e a
recusa de quem está inscrita em mais de um cargo.

O formato antigo é montado a partir da saída real dos geradores (o cenário do
test_planejar): o mesmo perfil, os mesmos planos e check-ins, só que tudo dentro do cargo,
como a 0.9.x gravava — e o link `checkin:` do plano apontando para lá."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent))

import migrar_pessoa                                        # noqa: E402
import perfil                                               # noqa: E402
import test_planejar as tp                                  # noqa: E402
from planeja_comum import partes                            # noqa: E402

PERIODO = "2026-12-07--2026-12-13"


def _arvore(p: Path) -> dict[str, str]:
    return {str(f.relative_to(p)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(p.rglob("*")) if f.is_file()}


def _brutas_das_duas(pessoa: Path, insc: Path) -> dict:
    a = perfil.respostas_brutas((pessoa / "perfil.md").read_text(encoding="utf-8"))
    b = perfil.respostas_brutas((insc / "perfil-do-cargo.md").read_text(encoding="utf-8"))
    return {"campos": {**a["campos"], **b["campos"]}, "materias": b["materias"]}


def para_o_formato_antigo(c: Path, pessoa: Path, concurso: Path | None = None) -> Path:
    """A pasta da pessoa como a 0.9.x a gravava: tudo em `{CARGO}/10-ESTUDO/{PESSOA}/`."""
    concurso = concurso or c
    insc = tp.inscricao(concurso)
    brutas = _brutas_das_duas(pessoa, insc)
    frente_cargo, _ = partes((insc / "perfil-do-cargo.md").read_text(encoding="utf-8"))
    frente = (frente_cargo.replace("tipo: perfil-do-cargo", "tipo: perfil-de-estudo")
              .replace("questionario_versao: 3", "questionario_versao: 2"))
    meta = json.loads((concurso / ".meta.json").read_text(encoding="utf-8"))
    antigo = frente + "\n# Perfil de estudo — PESSOA-A\n\n" + perfil.corpo_md(meta, tp.CARGO)
    assert perfil.dono_do_texto(antigo) is None, "o formato antigo tem o perfil inteiro"
    antigo, _ = perfil.planejar_preenchimento(antigo, brutas, forcar=False)
    (insc / "perfil.md").write_text(antigo, encoding="utf-8")
    (insc / "perfil-do-cargo.md").unlink()
    de = "30_AREAS/CARREIRA/CONCURSOS/_PESSOAS/PESSOA-A"
    para = f"30_AREAS/CARREIRA/CONCURSOS/{concurso.name}/{tp.CARGO}/10-ESTUDO/PESSOA-A"
    for x in ("checkins", "planos", "00-PAINEL.md", "00-PAINEL.json"):
        if (pessoa / x).exists():
            shutil.move(str(pessoa / x), str(insc / x))
    for md in (insc / "planos").glob("*.md") if (insc / "planos").is_dir() else []:
        md.write_text(md.read_text(encoding="utf-8").replace(de, para), encoding="utf-8")
    (pessoa / "perfil.md").unlink()
    if not any(pessoa.iterdir()):
        pessoa.rmdir()
    return insc


def migrar(raiz: Path, c: Path, *extra) -> tuple[int, dict]:
    return tp.rodar(migrar_pessoa, "--concursos-dir", c.parent, "--pessoa", "PESSOA-A",
                    "--backup-dir", raiz / "bk", *extra)


def _com_plano_e_painel(raiz: Path, pessoa: Path) -> dict:
    ck = tp.novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", tp.SEMANA_1)
    rc, out = tp.planejar_(ck, "--aplicar")
    assert rc == 0, out
    feito = tp.itens(pessoa, PERIODO)[0]["id"]
    tp.marcar(pessoa, PERIODO, {feito: "x 2026-12-07"})
    rc, out = tp.rodar(tp.painel, pessoa, "--hoje", "2026-12-10", "--aplicar")
    assert rc == 0, out
    return {"md": (pessoa / "planos" / f"{PERIODO}.md").read_text(encoding="utf-8"),
            "json": json.loads((pessoa / "planos" / f"{PERIODO}.json").read_text(encoding="utf-8")),
            "painel": json.loads((pessoa / "00-PAINEL.json").read_text(encoding="utf-8")),
            "perfil": tp.perfil.ler_da_pessoa(pessoa)}


def test_migrar_leva_a_pasta_antiga_e_o_plano_refeito_sai_igual():
    """A pasta no formato antigo vai para `_PESSOAS/`: o perfil se divide pelo dono de
    cada resposta, os planos e check-ins chegam iguais (com o link do check-in apontando
    para o lugar novo) e os simulados ficam no cargo. A prova: o plano refeito depois da
    migração é o mesmo plano, item por item."""
    with tp.cenario() as (raiz, c, pessoa):
        antes = _com_plano_e_painel(raiz, pessoa)
        insc = para_o_formato_antigo(c, pessoa)
        (insc / "simulados" / "SIM-01").mkdir(parents=True)
        (insc / "simulados" / "SIM-01" / "caderno.md").write_text("# Caderno\n", encoding="utf-8")
        arvore_antes = _arvore(c.parent)

        rc, out = migrar(raiz, c)
        assert rc == 0 and out["status"] == "A-FAZER" and not out["aplicado"], out
        assert _arvore(c.parent) == arvore_antes, "sem --aplicar, nada muda"
        assert out["links_trocados"] == 1, out
        assert out["ficam"] == [f"{c.name}/{tp.CARGO}/10-ESTUDO/PESSOA-A/simulados"], out

        rc, out = migrar(raiz, c, "--aplicar")
        assert rc == 0 and out["aplicado"] and "divergiu" not in out, out
        assert not (insc / "perfil.md").exists() and not (insc / "planos").exists()
        assert (insc / "simulados" / "SIM-01" / "caderno.md").is_file(), "os simulados ficam no cargo"
        assert (raiz / "bk" / c.name / tp.CARGO / "10-ESTUDO" / "PESSOA-A" / "perfil.md").is_file(), \
            "o perfil antigo foi para o backup, fora do vault"
        depois = tp.perfil.ler_da_pessoa(pessoa)
        assert depois["completo"], depois["pendencias"]
        assert depois["respostas"] == antes["perfil"]["respostas"], "cada resposta chegou à sua nota"
        assert depois["materias"] == antes["perfil"]["materias"]
        md = (pessoa / "planos" / f"{PERIODO}.md").read_text(encoding="utf-8")
        assert md == antes["md"], "o plano chegou igual, com o link do check-in no lugar novo"

        # a prova: o plano refeito sobre a pasta migrada é o mesmo
        (pessoa / "planos" / f"{PERIODO}.md").unlink()
        (pessoa / "planos" / f"{PERIODO}.json").unlink()
        rc, out = tp.planejar_(pessoa / "checkins" / f"{PERIODO}.md", "--aplicar")
        assert rc == 0, out
        novo = json.loads((pessoa / "planos" / f"{PERIODO}.json").read_text(encoding="utf-8"))
        for k in ("itens", "ciclo", "pendencias", "fase", "concurso", "cargo", "pessoa"):
            assert novo[k] == antes["json"][k], k
        rc, out = tp.rodar(tp.painel, pessoa, "--hoje", "2026-12-10")
        assert rc == 0, out


def test_migrar_recusa_sem_gravar():
    with tp.cenario() as (raiz, c, pessoa):
        rc, out = migrar(raiz, c)
        assert rc == 2 and out["erro"] == "destino_existe", out

        _com_plano_e_painel(raiz, pessoa)
        para_o_formato_antigo(c, pessoa)
        # a mesma pessoa, no formato antigo, noutro concurso, com outra resposta pessoal
        outro = c.parent / "OUTRO_2027"
        shutil.copytree(c, outro)
        insc2 = tp.inscricao(outro)
        shutil.rmtree(insc2 / "planos")
        shutil.rmtree(insc2 / "checkins")
        for x in ("00-PAINEL.md", "00-PAINEL.json"):
            (insc2 / x).unlink()
        p2 = insc2 / "perfil.md"
        p2.write_text(p2.read_text(encoding="utf-8").replace(
            "horas_semana:: de 5 a 10 h", "horas_semana:: de 15 a 20 h"), encoding="utf-8")
        arvore = _arvore(c.parent)
        rc, out = migrar(raiz, c, "--aplicar")
        assert rc == 2 and out["erro"] == "respostas_divergem" and "horas_semana" in out["mensagem"], out

        p2.write_text(p2.read_text(encoding="utf-8").replace(
            "horas_semana:: de 15 a 20 h", "horas_semana:: de 5 a 10 h"), encoding="utf-8")
        shutil.copytree(tp.inscricao(c) / "planos", insc2 / "planos")
        arvore = _arvore(c.parent)
        rc, out = migrar(raiz, c, "--aplicar")
        assert rc == 2 and out["erro"] == "varias_pastas_com_plano", out
        assert _arvore(c.parent) == arvore, "a recusa não grava nada"

        shutil.rmtree(insc2 / "planos")
        rc, out = migrar(raiz, c, "--aplicar")
        assert rc == 0 and len(out["de"]) == 2, "as duas pastas migram: um perfil, duas inscrições"
        assert (insc2 / "perfil-do-cargo.md").is_file() and (tp.inscricao(c) / "perfil-do-cargo.md").is_file()

        rc, out = migrar(raiz, c)
        assert rc == 2 and out["erro"] == "destino_existe", "migrar duas vezes é recusado"
    with tp.cenario() as (raiz, c, pessoa):
        shutil.rmtree(pessoa)
        rc, out = migrar(raiz, c)
        assert rc == 2 and out["erro"] == "nada_a_migrar", out


def test_inscrita_em_dois_concursos_o_checkin_e_um_so_e_pergunta_a_divisao():
    """Até a 0.10.0 o check-in recusava quem estava inscrita em dois cargos
    (`varios_cargos`). Desde a fase 5b ele é um só, com a pergunta da divisão do tempo;
    o cadastro no segundo cargo diz o que fazer, e o perfil do cargo pede a inscrição."""
    with tp.cenario() as (raiz, c, pessoa):
        outro = c.parent / "OUTRO_2027"
        shutil.copytree(c, outro, ignore=shutil.ignore_patterns("10-ESTUDO"))
        rc, out = tp.rodar(tp.iniciar_pessoa, "--concurso-dir", outro, "--cargo", tp.CARGO,
                           "--pessoa", "PESSOA-A", "--aplicar")
        assert rc == 0 and out["notas"]["pessoa"]["status"] == "PULADO", out
        assert any(c.name in a and "--inscricao" in a for a in out["avisos"]), out["avisos"]
        rc, out = tp.rodar(tp.checkin, "novo", "--pessoa-dir", pessoa, "--inicio", "2026-12-07",
                           "--fim", "2026-12-13", "--hoje", "2026-12-06", "--aplicar")
        assert rc == 0, out
        texto = (pessoa / "checkins" / "2026-12-07--2026-12-13.md").read_text(encoding="utf-8")
        # a mesma sigla nos dois: o rótulo do concurso vira o nome da pasta
        assert f"divisao_entre: [{c.name}, {outro.name}]" in texto, texto[:500]
        assert "divisao:: " in texto and "concurso: " not in texto, texto[:500]
        rc, out = tp.rodar(perfil, "ler", pessoa)
        assert rc == 2 and out["erro"] == "varios_cargos" and "--inscricao" in out["mensagem"], out
        rc, out = tp.rodar(perfil, "ler", pessoa, "--inscricao", f"{outro.name}/{tp.CARGO}")
        assert rc == 0 and out["concurso"] == outro.name, out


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

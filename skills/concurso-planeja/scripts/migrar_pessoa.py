#!/usr/bin/env python3
"""migrar_pessoa.py — leva a pasta de estudo de uma pessoa do formato antigo para o novo.

Até a 0.9.x, tudo o que era de uma pessoa morava no cargo:

    {CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/perfil.md, checkins/, planos/, 00-PAINEL.*

Desde a 0.10.0 (ADR de 08/12/2026, "a pessoa tem pasta própria"), a pessoa tem DUAS:

    _PESSOAS/{PESSOA}/perfil.md, checkins/, planos/, 00-PAINEL.*     o que é dela
    {CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/perfil-do-cargo.md, simulados/
                                                                     a inscrição no cargo

O que este script faz, por pessoa:

- **Divide o perfil.** Cada resposta vai para a nota dona dela (`perfil.Campo.dono`): a
  rotina, o tempo e o jeito de estudar para `_PESSOAS/{PESSOA}/perfil.md`; o nível nas
  matérias, a banca e a meta para o `perfil-do-cargo.md` de cada cargo. Vai o texto como a
  pessoa escreveu; o que ela anotou fora das linhas `campo::` fica no backup, não é
  levado (avisado no JSON).
- **Move** `checkins/`, `planos/` e `00-PAINEL.*` para a pasta da pessoa. O conteúdo vai
  igual, conferido por hash; a única troca é o link que aponta para a pasta antiga (o
  `checkin:` do plano), que passa a apontar para a nova — contado no JSON.
- **Os simulados ficam** na inscrição: são da prova daquele cargo.

Recusa, sem gravar nada:
- a pasta da pessoa já existe (`destino_existe`) — nunca mescla em cima;
- nenhuma pasta no formato antigo (`nada_a_migrar`);
- a mesma pergunta pessoal respondida diferente em dois cargos (`respostas_divergem`) —
  qual vale é decisão da pessoa, não do script;
- planos ou check-ins em mais de uma pasta (`varias_pastas_com_plano`).

Simulação por padrão; `--aplicar` grava. Antes de mover ou apagar, cada arquivo vai para o
backup FORA do vault (`~/.local/share/concursos/backup/<data>-migrar-pessoa/`). Saída: um
JSON no stdout. Código 0 = feito (ou nada a fazer); 1 = o resultado não é o que a
simulação previu; 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import iniciar_pessoa                                       # noqa: E402
import perfil                                               # noqa: E402
from planeja_comum import (                                 # noqa: E402
    ARQ_PERFIL, ARQ_PERFIL_CARGO, PASTA_ESTUDO, PASTA_PESSOAS, ErroPlaneja, backup_dir_padrao,
    caminho_legivel, discursiva_presente, gravar_atomico, guardar_backup, ler_meta,
    materias_do_cargo, partes,
    recusa_do_backup_dir, sha, slug_pessoa, substituido_por, tags_do_frontmatter, vault_de,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
A_MOVER = ("checkins", "planos")
ARQS_PAINEL = ("00-PAINEL.md", "00-PAINEL.json")
TAG_AREA, TAG_ESTUDO = "area/carreira", "concurso/estudo"


def pastas_antigas(concursos_dir: Path, pessoa: str) -> list[dict]:
    """As pastas da pessoa no formato antigo: `perfil.md` com tudo, no cargo."""
    saida = []
    for conc in sorted(concursos_dir.iterdir()):
        if not conc.is_dir() or conc.name.startswith((".", "_")) or not (conc / ".meta.json").is_file():
            continue
        for p in sorted(conc.glob(f"*/{PASTA_ESTUDO}/{pessoa}/{ARQ_PERFIL}")):
            texto = p.read_text(encoding="utf-8")
            if perfil.dono_do_texto(texto) is not None:
                continue            # já é de um dono só: não é o formato antigo
            saida.append({"concurso_dir": conc, "cargo": p.parents[2].name, "dir": p.parent,
                          "texto": texto, "viva": not substituido_por(conc)})
    return saida


def _rel_no_vault(p: Path, concursos_dir: Path) -> str:
    raiz = vault_de(concursos_dir) or concursos_dir.parent
    return p.relative_to(raiz).as_posix()


def trocar_links(texto: str, de: str, para: str) -> tuple[str, int]:
    """Os links para o que se moveu (`…/10-ESTUDO/X/checkins/…`, `planos/`, `00-PAINEL`)
    passam a apontar para a pasta da pessoa. Só esses: o link para os simulados continua
    certo, porque eles ficam."""
    n = 0
    for sub in (*[f"{a}/" for a in A_MOVER], "00-PAINEL"):
        alvo = f"{de}/{sub}"
        n += texto.count(alvo)
        texto = texto.replace(alvo, f"{para}/{sub}")
    return texto, n


def planejar(concursos_dir: Path, pessoa: str) -> dict:
    """Tudo o que a migração faria, sem gravar. Recusa (ErroPlaneja) antes de qualquer
    escrita."""
    destino = concursos_dir / PASTA_PESSOAS / pessoa
    if destino.exists():
        raise ErroPlaneja("destino_existe",
                          f"{PASTA_PESSOAS}/{pessoa}/ já existe: a migração nunca mescla em cima "
                          "(confira à mão o que está lá)")
    antigas = pastas_antigas(concursos_dir, pessoa)
    if not antigas:
        raise ErroPlaneja("nada_a_migrar",
                          f"{pessoa} não tem pasta no formato antigo ({{CARGO}}/{PASTA_ESTUDO}/"
                          f"{pessoa}/{ARQ_PERFIL} com o perfil inteiro)")

    # as respostas pessoais: iguais em todas as pastas, ou recusa
    pessoais: dict[str, tuple[str, str]] = {}
    divergem = []
    for a in antigas:
        brutas = perfil.respostas_brutas(a["texto"])
        a["brutas"] = brutas
        for cid, v in brutas["campos"].items():
            c = perfil.CAMPO_POR_ID.get(cid)
            if c is None or c.dono != perfil.PESSOA:
                continue
            if cid in pessoais and perfil._norm(pessoais[cid][0]) != perfil._norm(v):
                divergem.append(f"{cid}: {pessoais[cid][0]!r} ({pessoais[cid][1]}) × {v!r} "
                                f"({a['concurso_dir'].name}/{a['cargo']})")
            pessoais.setdefault(cid, (v, f"{a['concurso_dir'].name}/{a['cargo']}"))
    if divergem:
        raise ErroPlaneja("respostas_divergem",
                          "a mesma pergunta pessoal tem respostas diferentes: " + "; ".join(divergem))

    com_plano = [a for a in antigas
                 if any((a["dir"] / x).exists() for x in (*A_MOVER, *ARQS_PAINEL))]
    if len(com_plano) > 1:
        raise ErroPlaneja("varias_pastas_com_plano",
                          "planos ou check-ins em mais de uma pasta: "
                          + ", ".join(f"{a['concurso_dir'].name}/{a['cargo']}" for a in com_plano)
                          + " — junte à mão antes de migrar")

    # a nota da pessoa nasce com o contexto da inscrição viva (a duração da prova na
    # pergunta do simulado; a discursiva, se algum cargo tem)
    base = next((a for a in antigas if a["viva"]), antigas[-1])
    meta = ler_meta(base["concurso_dir"])
    frente_base, _ = partes(base["texto"])
    try:
        dia = date.fromisoformat(perfil._frontmatter_valor(frente_base, "data")[:10])
    except ValueError:
        dia = date.today()
    disc = any(discursiva_presente(ler_meta(a["concurso_dir"]), a["cargo"]) for a in antigas)
    nota_pessoa = iniciar_pessoa.renderizar(meta, base["concurso_dir"].name, base["cargo"], pessoa,
                                            [TAG_AREA, TAG_ESTUDO], dia, perfil.PESSOA)
    nota_pessoa, ops_p = perfil.planejar_preenchimento(
        nota_pessoa, {"campos": {k: v for k, (v, _) in pessoais.items()}, "materias": {}},
        forcar=False, com_discursiva=disc)

    escritas: list[dict] = [{"destino": destino / ARQ_PERFIL, "conteudo": nota_pessoa,
                             "origem": None, "o_que": "perfil da pessoa"}]
    avisos: list[str] = []
    for a in antigas:
        frente, _ = partes(a["texto"])
        meta_a = ler_meta(a["concurso_dir"])
        nota_cargo = iniciar_pessoa.renderizar(
            meta_a, a["concurso_dir"].name, a["cargo"], pessoa, tags_do_frontmatter(frente), dia,
            perfil.CARGO)
        do_cargo = {"campos": {k: v for k, v in a["brutas"]["campos"].items()
                               if (c := perfil.CAMPO_POR_ID.get(k)) and c.dono == perfil.CARGO},
                    "materias": {k: v for k, v in a["brutas"]["materias"].items()
                                 if k in {m["materia_id"] for m in materias_do_cargo(meta_a, a["cargo"])}}}
        nota_cargo, _ = perfil.planejar_preenchimento(nota_cargo, do_cargo, forcar=False)
        escritas.append({"destino": a["dir"] / ARQ_PERFIL_CARGO, "conteudo": nota_cargo,
                         "origem": None, "o_que": "perfil do cargo"})
        fora = sorted(set(a["brutas"]["materias"]) - set(do_cargo["materias"]))
        if fora:
            avisos.append(f"{a['concurso_dir'].name}/{a['cargo']}: matérias do perfil que o cargo "
                          f"não tem mais (ficam no backup): {', '.join(fora)}")

    # o que se move, com o link para a pasta antiga trocado
    movidos: list[dict] = []
    links = 0
    for a in com_plano:
        de, para = _rel_no_vault(a["dir"], concursos_dir), _rel_no_vault(destino, concursos_dir)
        arquivos = [f for x in A_MOVER if (a["dir"] / x).is_dir()
                    for f in sorted((a["dir"] / x).rglob("*")) if f.is_file()]
        arquivos += [a["dir"] / x for x in ARQS_PAINEL if (a["dir"] / x).is_file()]
        for f in arquivos:
            rel = f.relative_to(a["dir"])
            texto = f.read_text(encoding="utf-8") if f.suffix in (".md", ".json") else None
            novo, n = trocar_links(texto, de, para) if texto is not None else (None, 0)
            links += n
            movidos.append({"origem": f, "destino": destino / rel, "conteudo": novo,
                            "sha_origem": sha(f), "links_trocados": n})
    return {"pessoa": pessoa, "destino": destino, "antigas": antigas, "escritas": escritas,
            "movidos": movidos, "links_trocados": links, "avisos": avisos,
            "respostas_pessoais": len(ops_p)}


def aplicar(plano: dict, concursos_dir: Path, backup_dir: Path) -> list[dict]:
    """Backup de tudo o que muda, depois grava, depois apaga a origem. Devolve os backups."""
    backups = []
    origens = [a["dir"] / ARQ_PERFIL for a in plano["antigas"]] + [m["origem"] for m in plano["movidos"]]
    for f in origens:
        backups.append(guardar_backup(f, concursos_dir, backup_dir))
    for e in plano["escritas"]:
        gravar_atomico(e["destino"], e["conteudo"])
    for m in plano["movidos"]:
        m["destino"].parent.mkdir(parents=True, exist_ok=True)
        if m["conteudo"] is None:
            shutil.copy2(m["origem"], m["destino"])
        else:
            gravar_atomico(m["destino"], m["conteudo"])
    for f in origens:
        f.unlink()
    for a in plano["antigas"]:
        for x in A_MOVER:
            d = a["dir"] / x
            if d.is_dir() and not any(d.rglob("*")):
                shutil.rmtree(d)
    return backups


def conferir(plano: dict) -> list[str]:
    """O que foi gravado é o que a simulação previu, e o que se moveu chegou igual (fora o
    link trocado, que a simulação já contou)."""
    problemas = []
    for e in plano["escritas"]:
        if e["destino"].read_text(encoding="utf-8") != e["conteudo"]:
            problemas.append(f"{e['destino'].name}: o arquivo gravado não é o que a simulação previu")
    for m in plano["movidos"]:
        if m["conteudo"] is None:
            if sha(m["destino"]) != m["sha_origem"]:
                problemas.append(f"{m['destino'].name}: chegou diferente da origem")
        elif m["destino"].read_text(encoding="utf-8") != m["conteudo"]:
            problemas.append(f"{m['destino'].name}: chegou diferente do previsto")
    return problemas


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concursos-dir", required=True, help="a pasta CONCURSOS do vault")
    ap.add_argument("--pessoa", required=True, help="o nome da pasta da pessoa (UPPERCASE)")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-migrar-pessoa")
    a = ap.parse_args(argv)

    concursos = Path(a.concursos_dir).expanduser().resolve()
    pessoa = slug_pessoa(a.pessoa)
    saida: dict = {"pessoa": pessoa, "aplicado": False}
    try:
        if pessoa != a.pessoa:
            raise ErroPlaneja("pessoa_invalida", f"--pessoa {a.pessoa!r}: use o nome da pasta, {pessoa!r}")
        plano = planejar(concursos, pessoa)
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("migrar-pessoa")).resolve()
        if (problema := recusa_do_backup_dir(concursos, backup_dir)):
            raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO

    rel = lambda p: p.relative_to(concursos).as_posix()     # noqa: E731
    saida.update({
        "pasta_da_pessoa": rel(plano["destino"]),
        "de": [rel(x["dir"]) for x in plano["antigas"]],
        "notas": [{"arquivo": rel(e["destino"]), "o_que": e["o_que"]} for e in plano["escritas"]],
        "movidos": [{"de": rel(m["origem"]), "para": rel(m["destino"]),
                     **({"links_trocados": m["links_trocados"]} if m["links_trocados"] else {})}
                    for m in plano["movidos"]],
        "links_trocados": plano["links_trocados"],
        "ficam": sorted({rel(s) for x in plano["antigas"] for s in (x["dir"] / "simulados",)
                         if s.is_dir()}),
        "avisos": plano["avisos"] + ["o que estava escrito no perfil fora das linhas `campo::` "
                                     "não é levado: confira no backup"],
        "status": "A-FAZER",
        "backup_dir": caminho_legivel(backup_dir),
    })
    if a.aplicar:
        bks = aplicar(plano, concursos, backup_dir)
        saida["backups"] = len(bks)
        saida["aplicado"] = True
        saida["status"] = "FEITO"
        divergiu = conferir(plano)
        if divergiu:
            saida["divergiu"] = divergiu
        saida["proximo_passo"] = (f"refazer o painel: python3 {caminho_legivel(AQUI / 'painel.py')} "
                                  f"{caminho_legivel(plano['destino'])} --aplicar")
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        return SAIDA_DIVERGIU if divergiu else SAIDA_OK
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

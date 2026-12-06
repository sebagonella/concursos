#!/usr/bin/env python3
"""matriz_prova.py — quantas questões e quantos pontos cada matéria vale, POR CARGO.

Grava em `.meta.json`, dentro do campo que já guarda o que é próprio de cada cargo:

    estrutura_prova_por_cargo[CARGO].objetiva = {
        "materias": [{"materia_id", "nome", "questoes", "valor_questao", "bloco", "fonte"}],
        "total_questoes": int, "total_pontos": float,
        "origem": "matriz_prova.py", "gravado_em": "AAAA-MM-DD"}

Existe porque a distribuição era prosa espalhada em três formas, e quem a lia era o
modelo. No BB_2027_PREVISTO:

    materias[].questoes          os números do Agente de TECNOLOGIA (Conhecimentos
                                 Bancários = 5); o Agente Comercial tem 10
    cargos_gerados[].especificos os específicos de cada cargo, com os pontos
    estrutura_prova.objetiva     os blocos com `valor_questao` — os básicos são comuns,
                                 mas os específicos listados são os do Tecnologia

O planejador de estudo (concurso-planeja) e o corretor de simulado precisam do peso
de cada matéria para UM cargo, e ler isso de prosa é o que deixou o cronograma com
uma rotina suposta. A precedência é fixa, da fonte mais específica para a mais geral:

    1. cargos_gerados[slug=CARGO].especificos   (questões e pontos do próprio cargo)
    2. estrutura_prova.objetiva.blocos[].disciplinas   (questões e valor por questão)
    3. materias[].questoes / .questoes_est      (com o peso do grupo, se houver) —
       marcada como `fonte` fraca quando a matéria é dividida entre cargos

Matéria do cargo que nenhuma fonte cobre vira pendência, e cargo com pendência NÃO é
gravado: número inventado é pior que número ausente, porque o ausente avisa.

Simulação por padrão; `--aplicar` grava, com backup do `.meta.json` FORA do vault.
Cargo que já tem matriz igual é `IGUAL`; diferente é `CONFLITO` e fica (`--forcar` troca).
Saída: JSON no stdout. Código 0 = feito (ou nada a fazer); 1 = o resultado não é o que a
simulação previu; 2 = recusado, nada gravado.

Uso:
    python matriz_prova.py <pasta-do-concurso> [--cargo CARGO] [--aplicar] [--forcar]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
RAIZ_PADRAO_DO_BACKUP = Path.home() / ".local/share/concursos/backup"
BLOCO_ESPECIFICOS, BLOCO_GERAIS = "Conhecimentos Específicos", "Conhecimentos Gerais"


def _norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def _arred(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def materias_do_cargo(meta: dict, cargo: str) -> list[dict]:
    return [m for m in meta.get("materias") or []
            if isinstance(m, dict) and cargo in (m.get("cargos_ids") or []) and m.get("materia_id")]


def cargos(meta: dict) -> list[str]:
    vistos: list[str] = []
    for m in meta.get("materias") or []:
        for c in (m.get("cargos_ids") or []) if isinstance(m, dict) else []:
            if c not in vistos:
                vistos.append(c)
    return vistos


def _bloco_dos_especificos(meta: dict) -> str:
    """O nome do bloco que reúne os específicos, lido dos blocos — não suposto. É o
    bloco que contém uma disciplina de matéria `especificos_*`."""
    tipo_por_nome = {_norm(m.get("nome", "")): str(m.get("tipo") or "")
                     for m in meta.get("materias") or [] if isinstance(m, dict)}
    for b in ((meta.get("estrutura_prova") or {}).get("objetiva") or {}).get("blocos") or []:
        for d in b.get("disciplinas") or []:
            if tipo_por_nome.get(_norm(d.get("nome", "")), "").startswith("especificos"):
                return str(b.get("bloco") or BLOCO_ESPECIFICOS)
    return BLOCO_ESPECIFICOS


def _peso_do_grupo(meta: dict, tipo: str) -> float | None:
    """O formato do SEDES: `objetiva.conhecimentos_gerais.peso` e
    `.conhecimentos_especificos.peso`, sem disciplina por disciplina."""
    obj = (meta.get("estrutura_prova") or {}).get("objetiva") or {}
    chave = "conhecimentos_gerais" if tipo == "gerais" else "conhecimentos_especificos"
    return _num((obj.get(chave) or {}).get("peso"))


def propor(meta: dict, cargo: str) -> dict:
    """A matriz de UM cargo, com a fonte de cada linha e o que falta. Não grava."""
    alvo = materias_do_cargo(meta, cargo)
    por_nome = {_norm(m["nome"]): m for m in alvo if m.get("nome")}
    linhas: dict[str, dict] = {}
    avisos: list[str] = []

    # 1. o recorte do próprio cargo
    cg = next((c for c in meta.get("cargos_gerados") or []
               if isinstance(c, dict) and c.get("slug") == cargo), None)
    bloco_esp = _bloco_dos_especificos(meta)
    for e in (cg or {}).get("especificos") or []:
        m = por_nome.get(_norm(e.get("nome", "")))
        q, pts = _num(e.get("questoes")), _num(e.get("pontos"))
        if not m:
            avisos.append(f"cargos_gerados: {e.get('nome')!r} não casa com matéria do cargo")
            continue
        if not q:
            continue
        linhas[m["materia_id"]] = {"materia_id": m["materia_id"], "nome": m["nome"],
                                   "questoes": int(q),
                                   "valor_questao": _arred(pts / q) if pts is not None else None,
                                   "bloco": bloco_esp, "fonte": "cargos_gerados"}

    # 2. os blocos da prova
    for b in ((meta.get("estrutura_prova") or {}).get("objetiva") or {}).get("blocos") or []:
        for d in b.get("disciplinas") or []:
            m = por_nome.get(_norm(d.get("nome", "")))
            if not m or m["materia_id"] in linhas:
                continue
            q = _num(d.get("questoes"))
            if not q:
                continue
            v = _num(d.get("valor_questao"))
            if v is None and _num(d.get("subtotal_pontos")) is not None:
                v = _num(d.get("subtotal_pontos")) / q
            linhas[m["materia_id"]] = {"materia_id": m["materia_id"], "nome": m["nome"],
                                       "questoes": int(q), "valor_questao": _arred(v),
                                       "bloco": str(b.get("bloco") or ""), "fonte": "blocos"}

    # 3. o número da própria matéria (mais fraco: no multi-cargo pode ser de outro)
    for m in alvo:
        if m["materia_id"] in linhas:
            continue
        q = _num(m.get("questoes")) or _num(m.get("questoes_est"))
        if not q:
            continue
        tipo = "gerais" if str(m.get("tipo") or "") == "gerais" else "especificos"
        linhas[m["materia_id"]] = {"materia_id": m["materia_id"], "nome": m["nome"],
                                   "questoes": int(q), "valor_questao": _peso_do_grupo(meta, tipo),
                                   "bloco": BLOCO_GERAIS if tipo == "gerais" else bloco_esp,
                                   "fonte": "materias"}
        if len(m.get("cargos_ids") or []) > 1:
            avisos.append(f"{m['materia_id']}: o número vem de `materias[]`, que é dividida "
                          f"entre {len(m['cargos_ids'])} cargos — confira se vale para {cargo}")

    pendencias = []
    ordem = [m["materia_id"] for m in alvo]
    for mid in ordem:
        if mid not in linhas:
            pendencias.append(f"{mid}: nenhuma fonte diz quantas questões a matéria tem para {cargo}")
        elif linhas[mid]["valor_questao"] is None:
            pendencias.append(f"{mid}: sem valor por questão para {cargo}")
    materias = [linhas[mid] for mid in ordem if mid in linhas]
    total_q = sum(x["questoes"] for x in materias)
    total_p = (sum(x["questoes"] * x["valor_questao"] for x in materias)
               if materias and all(x["valor_questao"] is not None for x in materias) else None)
    obj = (meta.get("estrutura_prova") or {}).get("objetiva") or {}
    # Soma que não fecha é pendência, não aviso: no SEDES os cargos CUIDADOR e
    # ASSISTENTE não têm as próprias matérias específicas no `.meta.json`, e a matriz
    # deles somava 46 e 33 das 60 questões — com cara de completa.
    esperado = _num(obj.get("total_questoes"))
    if esperado and materias and int(esperado) != total_q:
        pendencias.append(f"a soma dá {total_q} questões e a prova declara {int(esperado)}: "
                          "falta matéria do cargo no .meta.json, ou um número está errado")
    esperado_p = _num(obj.get("total_pontos"))
    if esperado_p and total_p is not None and abs(esperado_p - total_p) > 0.01:
        pendencias.append(f"a soma dá {total_p:g} pontos e a prova declara {esperado_p:g}")
    return {"cargo": cargo, "materias": materias, "total_questoes": total_q,
            "total_pontos": _arred(total_p), "pendencias": pendencias, "avisos": avisos}


def _so_a_matriz(objetiva: dict | None) -> dict | None:
    """O que se compara entre a gravada e a proposta: as linhas e os totais, não a data."""
    if not isinstance(objetiva, dict) or "materias" not in objetiva:
        return None
    return {"materias": [{k: x.get(k) for k in ("materia_id", "questoes", "valor_questao", "bloco")}
                         for x in objetiva.get("materias") or []],
            "total_questoes": objetiva.get("total_questoes"),
            "total_pontos": objetiva.get("total_pontos")}


def planejar(meta: dict, alvo_cargos: list[str], forcar: bool) -> list[dict]:
    ops = []
    epc = meta.get("estrutura_prova_por_cargo") or {}
    for c in alvo_cargos:
        p = propor(meta, c)
        atual = _so_a_matriz(((epc.get(c) or {}) if isinstance(epc, dict) else {}).get("objetiva"))
        if p["pendencias"]:
            status = "INCOMPLETO"
        elif atual is None:
            status = "A-FAZER"
        elif atual == _so_a_matriz(p):
            status = "IGUAL"
        else:
            status = "A-FAZER" if forcar else "CONFLITO"
        p["status"] = status
        p["ja_gravada"] = atual
        ops.append(p)
    return ops


def aplicar(meta: dict, ops: list[dict], hoje: str) -> dict:
    novo = json.loads(json.dumps(meta))
    epc = novo.get("estrutura_prova_por_cargo")
    if not isinstance(epc, dict):
        epc = {}
    for op in ops:
        if op["status"] != "A-FAZER":
            continue
        bloco = epc.get(op["cargo"]) if isinstance(epc.get(op["cargo"]), dict) else {}
        bloco["objetiva"] = {"materias": op["materias"], "total_questoes": op["total_questoes"],
                             "total_pontos": op["total_pontos"], "origem": "matriz_prova.py",
                             "gravado_em": hoje}
        epc[op["cargo"]] = bloco
    novo["estrutura_prova_por_cargo"] = epc
    return novo


def recusa_do_backup_dir(concurso: Path, backup_dir: Path) -> str:
    b, c = backup_dir.resolve(), concurso.resolve()
    if b == c or c in b.parents:
        return "fica dentro da pasta do concurso"
    vault = next((a for a in (c, *c.parents) if (a / ".obsidian").is_dir()), None)
    if vault is not None and (b == vault or vault in b.parents):
        return "fica dentro do vault"
    if b in c.parents:
        return "é um ancestral da pasta do concurso"
    return ""


def gravar_atomico(destino: Path, conteudo: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=destino.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(conteudo)
        os.replace(tmp, destino)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("concurso_dir")
    ap.add_argument("--cargo", action="append", help="só este cargo (repetível); padrão: todos")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true", help="troca matriz já gravada e diferente")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-matriz-prova/<CONCURSO>")
    a = ap.parse_args(argv)

    concurso = Path(a.concurso_dir).expanduser().resolve()
    arq = concurso / ".meta.json"
    saida: dict = {"concurso": concurso.name, "aplicado": False}

    def recusar(codigo: str, msg: str) -> int:
        saida.update({"erro": codigo, "mensagem": msg})
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {msg}", file=sys.stderr)
        return SAIDA_RECUSADO

    try:
        bruto = arq.read_text(encoding="utf-8")
        meta = json.loads(bruto)
    except (OSError, ValueError) as e:
        return recusar("meta_ilegivel", f"{arq}: {e}")
    if not isinstance(meta, dict):
        return recusar("meta_ilegivel", f"{arq} não é um objeto")
    todos = cargos(meta)
    alvo = a.cargo or todos
    fora = [c for c in alvo if c not in todos]
    if fora:
        return recusar("cargo_desconhecido", f"cargo(s) sem matéria no .meta.json: {fora} "
                                             f"(cargos: {', '.join(todos) or 'nenhum'})")
    backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir else
                  RAIZ_PADRAO_DO_BACKUP / f"{date.today().isoformat()}-matriz-prova" / concurso.name)
    problema = recusa_do_backup_dir(concurso, backup_dir)
    if problema:
        return recusar("backup_dir_recusado", f"--backup-dir {problema}")

    ops = planejar(meta, alvo, a.forcar)
    saida["cargos"] = ops
    a_fazer = [op for op in ops if op["status"] == "A-FAZER"]
    if a.aplicar and a_fazer:
        novo = aplicar(meta, ops, date.today().isoformat())
        backup_dir.mkdir(parents=True, exist_ok=True)
        copia, n = backup_dir / ".meta.json", 1
        while copia.exists():
            n += 1
            copia = backup_dir / f".meta.json.{n}"
        shutil.copy2(arq, copia)
        if hashlib.sha256(copia.read_bytes()).digest() != hashlib.sha256(arq.read_bytes()).digest():
            return recusar("backup_nao_confere", str(copia))
        gravar_atomico(arq, json.dumps(novo, ensure_ascii=False, indent=2) + "\n")
        saida["aplicado"] = True
        saida["backup"] = str(copia).replace(str(Path.home()), "~")
        depois = planejar(json.loads(arq.read_text(encoding="utf-8")), [op["cargo"] for op in a_fazer], False)
        if any(op["status"] != "IGUAL" for op in depois):
            saida["divergiu"] = ["a matriz relida não é a que foi gravada"]
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    for op in ops:
        if op["status"] in ("INCOMPLETO", "CONFLITO"):
            print(f"AVISO: {op['cargo']}: {op['status']} — não gravado", file=sys.stderr)
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

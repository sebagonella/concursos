#!/usr/bin/env python3
"""correcao_prova.py — a regra de correção da objetiva, POR CARGO, como contrato.

Grava em `.meta.json`, ao lado da matriz da prova (e não dentro dela: o `matriz_prova.py`
reescreve o bloco `objetiva` inteiro, e a regra iria junto):

    estrutura_prova_por_cargo[CARGO].correcao = {
        "tipo": "multipla_escolha" | "certo_errado",
        "alternativas": 5,                 # só na múltipla escolha
        "penalidade_por_erro": 0,          # fração do valor da questão que um erro tira
                                           # (Cebraspe: 1 — um erro anula um acerto)
        "minimos": [                       # o que elimina, em forma de conta
            {"escopo": "total", "percentual": 50},
            {"escopo": "bloco", "alvo": "Conhecimentos Básicos", "percentual": 50},
            {"escopo": "materia", "alvo": "lingua-portuguesa", "percentual": 30},
            {"escopo": "cada_bloco", "percentual": 50},
            {"escopo": "cada_materia", "maior_que_pontos": 0}],
        "fonte": "7.4 do edital", "origem": "correcao_prova.py", "gravado_em": "AAAA-MM-DD"}

Existe porque a regra estava só em prosa (`estrutura_prova.objetiva.criterios_eliminacao`:
"Aproveitamento inferior a 50% …", "Nota 0 (zero) em qualquer uma das disciplinas"), e o
corretor de simulado (concurso-simula) precisa dela em conta: nota com a penalidade da
banca e "passaria ou seria eliminada". Ler prosa por regex é o que este repositório já
pagou caro para deixar de fazer: quem lê a prosa é o agente, que escreve a regra num JSON;
este script confere a regra contra a matriz do cargo (bloco e matéria têm de existir nela)
e grava.

Sem `--de`, mostra para cada cargo a matriz, os critérios do edital e a regra gravada —
é o que o agente lê para escrever o JSON. Com `--de`, simula; `--aplicar` grava, com
backup do `.meta.json` FORA do vault. Regra igual é `IGUAL`; diferente é `CONFLITO` e
fica (`--forcar` troca). Cargo sem matriz é recusado: a regra se refere a blocos e
matérias que só a matriz define.

Saída: JSON no stdout. Código 0 = feito (ou nada a fazer); 1 = o resultado não é o que a
simulação previu; 2 = recusado, nada gravado.

Uso:
    python correcao_prova.py <pasta-do-concurso> [--cargo CARGO]
    python correcao_prova.py <pasta-do-concurso> --de regra.json [--cargo CARGO] [--aplicar] [--forcar]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from matriz_prova import (                                  # noqa: E402
    RAIZ_PADRAO_DO_BACKUP, SAIDA_DIVERGIU, SAIDA_OK, SAIDA_RECUSADO, gravar_atomico,
    recusa_do_backup_dir,
)

TIPOS = ("multipla_escolha", "certo_errado")
ESCOPOS = {"total": False, "cada_bloco": False, "cada_materia": False,
           "bloco": True, "materia": True}              # escopo → exige `alvo`
CHAVES_DA_REGRA = {"tipo", "alternativas", "penalidade_por_erro", "minimos", "fonte"}
CHAVES_DO_MINIMO = {"escopo", "alvo", "percentual", "maior_que_pontos"}


class Recusa(Exception):
    def __init__(self, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def matriz_do_cargo(meta: dict, cargo: str) -> dict | None:
    epc = meta.get("estrutura_prova_por_cargo") or {}
    obj = ((epc.get(cargo) or {}) if isinstance(epc, dict) else {}).get("objetiva")
    return obj if isinstance(obj, dict) and obj.get("materias") else None


def cargos_com_matriz(meta: dict) -> list[str]:
    epc = meta.get("estrutura_prova_por_cargo") or {}
    return sorted(c for c in epc if matriz_do_cargo(meta, c)) if isinstance(epc, dict) else []


def validar(regra, matriz: dict) -> tuple[dict, list[str]]:
    """(regra normalizada, problemas). A regra só vale contra a matriz do cargo."""
    probs: list[str] = []
    if not isinstance(regra, dict):
        return {}, ["a regra não é um objeto JSON"]
    sobra = sorted(set(regra) - CHAVES_DA_REGRA)
    if sobra:
        probs.append(f"chave(s) que a regra não tem: {sobra}")
    tipo = regra.get("tipo")
    if tipo not in TIPOS:
        probs.append(f"tipo {tipo!r}: use {' ou '.join(TIPOS)}")
    norm: dict = {"tipo": tipo}
    if tipo == "multipla_escolha":
        alt = regra.get("alternativas")
        if not (isinstance(alt, int) and not isinstance(alt, bool) and 2 <= alt <= 6):
            probs.append(f"alternativas {alt!r}: um inteiro de 2 a 6")
        norm["alternativas"] = alt
    elif tipo == "certo_errado" and "alternativas" in regra:
        probs.append("certo_errado não tem `alternativas`")
    pen = _num(regra.get("penalidade_por_erro", 0))
    if pen is None or not 0 <= pen <= 1:
        probs.append(f"penalidade_por_erro {regra.get('penalidade_por_erro')!r}: de 0 a 1 "
                     "(fração do valor da questão que um erro tira; Cebraspe = 1)")
    norm["penalidade_por_erro"] = pen

    blocos = {m.get("bloco") for m in matriz.get("materias") or [] if m.get("bloco")}
    materias = {m.get("materia_id") for m in matriz.get("materias") or [] if m.get("materia_id")}
    minimos = regra.get("minimos", [])
    if not isinstance(minimos, list):
        probs.append("minimos: uma lista")
        minimos = []
    norm["minimos"] = []
    for i, m in enumerate(minimos, 1):
        onde = f"mínimo {i}"
        if not isinstance(m, dict):
            probs.append(f"{onde}: não é um objeto")
            continue
        sobra = sorted(set(m) - CHAVES_DO_MINIMO)
        if sobra:
            probs.append(f"{onde}: chave(s) que o mínimo não tem: {sobra}")
        esc = m.get("escopo")
        if esc not in ESCOPOS:
            probs.append(f"{onde}: escopo {esc!r}: use {', '.join(ESCOPOS)}")
            continue
        item: dict = {"escopo": esc}
        if ESCOPOS[esc]:
            alvo = m.get("alvo")
            validos = blocos if esc == "bloco" else materias
            if alvo not in validos:
                probs.append(f"{onde}: {esc} {alvo!r} não está na matriz do cargo "
                             f"({', '.join(sorted(map(str, validos)))})")
            item["alvo"] = alvo
        elif "alvo" in m:
            probs.append(f"{onde}: o escopo {esc} não tem `alvo`")
        tem_p, tem_z = "percentual" in m, "maior_que_pontos" in m
        if tem_p == tem_z:
            probs.append(f"{onde}: um, e só um, de `percentual` (mínimo, em % dos pontos do "
                         "escopo) ou `maior_que_pontos` (nota estritamente acima de)")
        elif tem_p:
            p = _num(m["percentual"])
            if p is None or not 0 < p <= 100:
                probs.append(f"{onde}: percentual {m['percentual']!r}: de 0 (exclusive) a 100")
            item["percentual"] = p
        else:
            z = _num(m["maior_que_pontos"])
            if z is None or z < 0:
                probs.append(f"{onde}: maior_que_pontos {m['maior_que_pontos']!r}: um número ≥ 0")
            item["maior_que_pontos"] = z
        norm["minimos"].append(item)
    if regra.get("fonte") is not None:
        if not isinstance(regra["fonte"], str) or not regra["fonte"].strip():
            probs.append("fonte: um texto curto (o item do edital)")
        norm["fonte"] = regra.get("fonte")
    return norm, probs


def _so_a_regra(r: dict | None) -> dict | None:
    if not isinstance(r, dict):
        return None
    return {k: v for k, v in r.items() if k not in ("origem", "gravado_em")}


def planejar(meta: dict, alvo: list[str], regra, forcar: bool) -> list[dict]:
    ops = []
    epc = meta.get("estrutura_prova_por_cargo") or {}
    for c in alvo:
        matriz = matriz_do_cargo(meta, c)
        atual = _so_a_regra(((epc.get(c) or {}) if isinstance(epc, dict) else {}).get("correcao"))
        if matriz is None:
            ops.append({"cargo": c, "status": "SEM-MATRIZ", "problemas": [
                "o cargo não tem matriz da prova (rode o matriz_prova.py antes)"]})
            continue
        norm, probs = validar(regra, matriz)
        if probs:
            status = "INVALIDA"
        elif atual is None:
            status = "A-FAZER"
        elif atual == norm:
            status = "IGUAL"
        else:
            status = "A-FAZER" if forcar else "CONFLITO"
        ops.append({"cargo": c, "status": status, "regra": norm, "problemas": probs,
                    "ja_gravada": atual})
    return ops


def aplicar(meta: dict, ops: list[dict], hoje: str) -> dict:
    novo = json.loads(json.dumps(meta))
    epc = novo["estrutura_prova_por_cargo"]
    for op in ops:
        if op["status"] == "A-FAZER":
            epc[op["cargo"]]["correcao"] = dict(op["regra"], origem="correcao_prova.py",
                                                gravado_em=hoje)
    return novo


def mostrar(meta: dict, alvo: list[str]) -> list[dict]:
    """O que o agente lê para escrever a regra: a matriz, os critérios do edital e o que
    já está gravado."""
    obj = (meta.get("estrutura_prova") or {}).get("objetiva") or {}
    epc = meta.get("estrutura_prova_por_cargo") or {}
    out = []
    for c in alvo:
        matriz = matriz_do_cargo(meta, c) or {}
        out.append({
            "cargo": c,
            "blocos": sorted({m.get("bloco") for m in matriz.get("materias") or [] if m.get("bloco")}),
            "materias": [m.get("materia_id") for m in matriz.get("materias") or []],
            "total_pontos": matriz.get("total_pontos"),
            "alternativas_por_questao": obj.get("alternativas_por_questao"),
            "criterios_eliminacao": obj.get("criterios_eliminacao") or [],
            "gravada": ((epc.get(c) or {}) if isinstance(epc, dict) else {}).get("correcao"),
        })
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("concurso_dir")
    ap.add_argument("--cargo", action="append", help="só este cargo (repetível); padrão: os que têm matriz")
    ap.add_argument("--de", help="JSON com a regra (um objeto), escrita pelo agente a partir do edital")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true", help="troca regra já gravada e diferente")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-correcao-prova/<CONCURSO>")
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
        meta = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return recusar("meta_ilegivel", f"{arq}: {e}")
    if not isinstance(meta, dict):
        return recusar("meta_ilegivel", f"{arq} não é um objeto")
    epc = meta.get("estrutura_prova_por_cargo")
    todos = sorted(epc) if isinstance(epc, dict) else []
    alvo = a.cargo or cargos_com_matriz(meta)
    fora = [c for c in alvo if c not in todos]
    if fora:
        return recusar("cargo_desconhecido", f"cargo(s) fora de estrutura_prova_por_cargo: {fora} "
                                             f"(cargos: {', '.join(todos) or 'nenhum'})")
    if not alvo:
        return recusar("sem_matriz", "nenhum cargo tem matriz da prova (rode o matriz_prova.py antes)")

    if not a.de:
        if a.aplicar:
            return recusar("sem_regra", "--aplicar sem --de: não há regra para gravar")
        saida["cargos"] = mostrar(meta, alvo)
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        return SAIDA_OK
    try:
        regra = json.loads(Path(a.de).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return recusar("regra_ilegivel", f"{a.de}: {e}")

    backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir else
                  RAIZ_PADRAO_DO_BACKUP / f"{date.today().isoformat()}-correcao-prova" / concurso.name)
    problema = recusa_do_backup_dir(concurso, backup_dir)
    if problema:
        return recusar("backup_dir_recusado", f"--backup-dir {problema}")

    ops = planejar(meta, alvo, regra, a.forcar)
    saida["cargos"] = ops
    ruins = [op for op in ops if op["status"] in ("INVALIDA", "SEM-MATRIZ")]
    if ruins:
        # regra que não fecha com a matriz de um cargo não é gravada em nenhum: a mesma
        # regra valendo para uns e não para outros é o meio-termo que ninguém confere
        saida.update({"erro": "regra_invalida",
                      "mensagem": "; ".join(f"{op['cargo']}: {p}" for op in ruins for p in op["problemas"])})
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {saida['mensagem']}", file=sys.stderr)
        return SAIDA_RECUSADO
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
        depois = planejar(json.loads(arq.read_text(encoding="utf-8")),
                          [op["cargo"] for op in a_fazer], regra, False)
        if any(op["status"] != "IGUAL" for op in depois):
            saida["divergiu"] = ["a regra relida não é a que foi gravada"]
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    for op in ops:
        if op["status"] == "CONFLITO":
            print(f"AVISO: {op['cargo']}: CONFLITO — já há outra regra gravada; não gravado "
                  "(--forcar troca)", file=sys.stderr)
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

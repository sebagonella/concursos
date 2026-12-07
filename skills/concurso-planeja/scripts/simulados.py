#!/usr/bin/env python3
"""simulados.py — os simulados de UMA pessoa, lidos da pasta dela. Não é executável.

Quem monta e corrige é a concurso-simula (`montar_simulado.py`, `corrigir_simulado.py`);
aqui só se LÊ o que ela grava em `{CARGO}/10-ESTUDO/{PESSOA}/simulados/SIM-NN/`:

    simulado.json    o simulado montado: escopo, questões, data
    resultado.json   a correção: nota, matérias, tópicos, mínimos, data em que foi feito
    resultado.md     as linhas `causa-NN::` que a pessoa escreveu sobre cada erro

O contrato é de arquivo, não de import: cada skill é instalada sozinha, e a planeja
funciona sem a simula (o plano cai para a prova anterior em PDF). O formato está em
`docs/CONTRATO-DE-DADOS.md` (Simulado).
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from planeja_comum import PASTA_ESTUDO, ler_meta, sem_acento   # noqa: E402

PASTA = "simulados"
PASTA_BANCO = "11-BANCO-QUESTOES"
RE_SIM = re.compile(r"^SIM-(\d{2,})$")
CAUSAS = ("conteudo", "interpretacao", "distracao", "tempo")
RE_CAUSA = re.compile(r"^causa-(\d{1,3})::[ \t]*(.*?)[ \t]*$", re.M)


def _json(p: Path) -> dict | None:
    try:
        dados = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def ler_causas(texto: str) -> dict:
    """`causas` (`n` → causa canônica) e `invalidas` (o que não é uma das quatro: a pessoa
    escreveu, e não se troca pela mais parecida)."""
    causas, invalidas = {}, []
    for m in RE_CAUSA.finditer(texto or ""):
        bruto = m.group(2).strip()
        if not bruto:
            continue
        v = sem_acento(bruto).lower()
        if v in CAUSAS:
            causas[int(m.group(1))] = v
        else:
            invalidas.append({"questao": int(m.group(1)), "texto": bruto})
    return {"causas": causas, "invalidas": invalidas}


def _data(valor) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10]) if valor else None
    except ValueError:
        return None


def da_pasta(pessoa_dir: Path) -> list[dict]:
    """Os simulados de uma pasta de pessoa, em ordem de número."""
    pasta = pessoa_dir / PASTA
    saida = []
    for d in sorted(pasta.iterdir(), key=lambda d: d.name) if pasta.is_dir() else []:
        m = RE_SIM.match(d.name)
        if not (d.is_dir() and m):
            continue
        dados = _json(d / "simulado.json") or {}
        res = _json(d / "resultado.json")
        lidas = {"causas": {}, "invalidas": []}
        if res is not None:
            try:
                lidas = ler_causas((d / "resultado.md").read_text(encoding="utf-8"))
            except OSError:
                pass
        revisar = [q["n"] for q in (res or {}).get("questoes") or []
                   if q.get("situacao") in ("erro", "branco")]
        saida.append({
            "id": d.name, "numero": int(m.group(1)), "pasta": d,
            "escopo": dados.get("escopo"), "incompleto": bool(dados.get("incompleto")),
            "criado_em": _data(dados.get("criado_em")), "questoes": len(dados.get("questoes") or []),
            "resultado": res,
            "feito_em": _data((res or {}).get("feito_em")) or _data((res or {}).get("corrigido_em")),
            "corrigido_em": _data((res or {}).get("corrigido_em")),
            "causas": {n: c for n, c in lidas["causas"].items() if n in revisar},
            "causas_invalidas": [c for c in lidas["invalidas"] if c["questao"] in revisar],
            "sem_causa": [n for n in revisar if n not in lidas["causas"]],
        })
    return saida


def da_cadeia(pessoa_dir: Path) -> list[dict]:
    """Os simulados da pessoa nesta versão do concurso e nas anteriores (`reconciliado_de`),
    os mais antigos primeiro. Cada um leva `versao`."""
    concurso_dir, cargo, pessoa = pessoa_dir.parents[2], pessoa_dir.parents[1].name, pessoa_dir.name
    cadeia, vistos = [concurso_dir], {concurso_dir.name}
    anterior = ler_meta(concurso_dir).get("reconciliado_de")
    while isinstance(anterior, str) and anterior and anterior not in vistos:
        vistos.add(anterior)
        cadeia.insert(0, concurso_dir.parent / anterior)
        anterior = ler_meta(concurso_dir.parent / anterior).get("reconciliado_de")
    saida = []
    for versao in cadeia:
        d = pessoa_dir if versao == concurso_dir else versao / cargo / PASTA_ESTUDO / pessoa
        saida += [dict(s, versao=versao.name) for s in da_pasta(d)]
    return saida


def pendente(sims: list[dict]) -> dict | None:
    """O simulado completo montado e ainda não corrigido, o de número menor."""
    return next((s for s in sims if s["escopo"] == "completo" and s["resultado"] is None), None)


def tem_banco_de_treino(concurso_dir: Path) -> bool:
    """O banco de questões da concurso-simula tem alguma prova de treino."""
    pasta = concurso_dir / "_COMUM" / PASTA_BANCO
    return any((_json(p) or {}).get("uso") == "treino" for p in sorted(pasta.glob("*.json")))

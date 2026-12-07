#!/usr/bin/env python3
"""progresso.py — o que a pessoa fez, lido dos planos DELA e dos check-ins DELA.

O progresso é da pessoa, nunca das caixas das notas de conteúdo (duas pessoas estudam o
mesmo cargo). Um item do plano conta como feito quando:

    - a caixa dele está marcada no plano (`- [x] … <!-- plano:ID -->`) — quem usa o
      Obsidian; o `[-]` (cancelado) do plugin Tasks NÃO conta; ou
    - o número dele está em `feitos::` no check-in seguinte — quem responde por mensagem.

    - é o simulado (ou a correção dele) de um `SIM-NN` que já tem resultado da
      concurso-simula — o resultado prova que foi feito, e a data é a de quando foi feito.

É uma união: a resposta por mensagem não desmarca caixa, e vice-versa. O item é lido
pelo id do comentário, nunca pela prosa da linha — a pessoa pode reescrever o texto.

A data em que foi feito é a do `✅ AAAA-MM-DD` que o plugin Tasks escreve ao marcar; sem
ela, a data para a qual o item foi planejado. É dela que contam as revisões.

Quando o edital sai, a pasta da pessoa fica na versão anterior (nada é movido) e o perfil
nasce na nova. O histórico então segue a cadeia `reconciliado_de`, só lendo: a unidade
estudada na prevista, com a mesma chave na oficial, não volta ao plano.
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import checkin as ck                                        # noqa: E402
import simulados as sm                                      # noqa: E402
from planeja_comum import PASTA_ESTUDO, ler_meta            # noqa: E402

RE_ITEM_DO_PLANO = re.compile(
    r"^\s*[-*]\s*\[(?P<x>[^\]])\].*?<!--\s*plano:(?P<id>\d{4}-\d{2}-\d{2}\.\d+)\s*-->(?P<cauda>.*)$")
RE_FEITO_EM = re.compile(r"✅\s*(\d{4}-\d{2}-\d{2})")


def marcas_do_plano(md: Path) -> dict[str, dict]:
    """{id: {"feito": bool, "feito_em": "AAAA-MM-DD" | None}} das caixas do plano."""
    try:
        texto = md.read_text(encoding="utf-8")
    except OSError:
        return {}
    saida = {}
    for linha in texto.splitlines():
        m = RE_ITEM_DO_PLANO.match(linha)
        if not m:
            continue
        data = RE_FEITO_EM.search(linha)
        saida[m.group("id")] = {"feito": m.group("x") in "xX",
                                "feito_em": data.group(1) if data else None}
    return saida


def feitos_por_checkin(pessoa_dir: Path) -> dict[str, str]:
    """{id do item: nome do check-in que o deu como feito}."""
    saida = {}
    for md in sorted((pessoa_dir / ck.PASTA_CHECKINS).glob("*.md")):
        try:
            lido = ck.ler(md.read_text(encoding="utf-8"))
        except OSError:
            continue
        for i in lido["feitos"]:
            saida.setdefault(i, md.stem)
    return saida


def historico(pessoa_dir: Path, antes_de: date | None = None) -> tuple[list[dict], list[str]]:
    """Todos os itens dos planos que começam antes de `antes_de`, cada um com `feito`
    e `feito_em` (date). Devolve também os avisos (plano sem `.md`, item sumido)."""
    pelo_checkin = feitos_por_checkin(pessoa_dir)
    corrigidos = {s["id"]: s for s in sm.da_pasta(pessoa_dir) if s["resultado"] is not None}
    itens, avisos = [], []
    for p in ck.planos_da_pessoa(pessoa_dir):
        if antes_de is not None and p["inicio"] >= antes_de:
            continue
        marcas = marcas_do_plano(p["md"])
        if not p["md"].exists():
            avisos.append(f"planos/{p['nome']}.md não existe: as caixas dele não podem ser lidas")
        for it in p["itens"]:
            m = marcas.get(it["id"])
            if m is None and p["md"].exists() and it["id"] not in pelo_checkin:
                avisos.append(f"planos/{p['nome']}: o item {it['id']} sumiu do .md "
                              "(conta como não feito)")
            sim = corrigidos.get(it.get("simulado")) if it.get("tipo") in ("simulado", "correcao") else None
            feito = bool(m and m["feito"]) or it["id"] in pelo_checkin or sim is not None
            quando = (m or {}).get("feito_em") if feito else None
            if feito and not quando and sim is not None:
                d_sim = sim["feito_em"] if it["tipo"] == "simulado" else sim["corrigido_em"]
                quando = d_sim.isoformat() if d_sim else None
            try:
                feito_em = date.fromisoformat(quando) if quando else date.fromisoformat(it["data"])
            except ValueError:
                feito_em = date.fromisoformat(it["data"])
            itens.append(dict(it, plano=p["nome"], feito=feito,
                              feito_em=feito_em if feito else None))
    return itens, avisos


def historico_da_cadeia(pessoa_dir: Path, antes_de: date | None = None
                        ) -> tuple[list[dict], list[str]]:
    """O histórico da pessoa nesta versão do concurso e nas anteriores (`reconciliado_de`),
    as mais antigas primeiro. Cada item leva `versao` (a pasta do concurso de onde veio)."""
    concurso_dir, cargo, pessoa = pessoa_dir.parents[2], pessoa_dir.parents[1].name, pessoa_dir.name
    cadeia, vistos = [], {concurso_dir.name}
    anterior = ler_meta(concurso_dir).get("reconciliado_de")
    while isinstance(anterior, str) and anterior and anterior not in vistos:
        vistos.add(anterior)
        cadeia.insert(0, concurso_dir.parent / anterior)
        anterior = ler_meta(concurso_dir.parent / anterior).get("reconciliado_de")
    itens, avisos = [], []
    for versao in cadeia + [concurso_dir]:
        d = pessoa_dir if versao == concurso_dir else versao / cargo / PASTA_ESTUDO / pessoa
        if not d.is_dir():
            continue
        its, avs = historico(d, antes_de)
        itens += [dict(i, versao=versao.name) for i in its]
        avisos += [a if versao == concurso_dir else f"{versao.name}: {a}" for a in avs]
    return itens, avisos

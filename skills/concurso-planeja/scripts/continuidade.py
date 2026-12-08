#!/usr/bin/env python3
"""continuidade.py — casa os tópicos de uma versão do concurso com os da versão nova.

Quando o edital sai, a concurso-prep gera a oficial ao lado da prevista, com mapas novos.
O plano reconhece o que a pessoa estudou pela chave da unidade (`materia/topico`, ou
`materia/topico/assunto`), e o `topico` é o slug do título do mapa: se o edital oficial
reescreve o título, a chave muda e o estudo feito na prevista deixa de ser reconhecido.

Este script propõe, para cada tópico de cada versão anterior (cadeia `reconciliado_de`),
o tópico da versão viva que é o mesmo, pelo literal do edital que o mapa guarda debaixo de
"### Tópicos do edital (literais)":

    certo     a mesma chave, ou o mesmo literal do edital num tópico só
    provavel  literal parecido (a regra do `diff_editais.py` da concurso-prep) — ESPERA
              confirmação: o plano não usa até alguém decidir
    sem_par   nenhum tópico da nova é o mesmo (saiu do edital, ou mudou demais)

O script prepara, quem julga é o agente ou a pessoa: as decisões vêm num JSON
(`--decisoes`, `{"materia/topico": "materia/topico-novo" | null}`) e valem como `certo`
(ou `sem_par`, com null). Decisão gravada antes é preservada nas execuções seguintes.

Grava `{CONCURSO}/{CARGO}/10-ESTUDO/equivalencias.json` (do cargo, não da pessoa: o mapa é
o mesmo para todas). Sem `--aplicar`, só simula. O arquivo anterior vai para o backup fora
do vault antes de ser reescrito.

Uso:
    python3 continuidade.py --concurso-dir <VERSÃO VIVA> --cargo <CARGO> \\
        [--decisoes decisoes.json] [--aplicar] [--backup-dir <dir>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from conteudo import achar_mapa, topicos_do_mapa                       # noqa: E402
from planeja_comum import (PASTA_ESTUDO, ErroPlaneja,                  # noqa: E402
                           backup_dir_padrao, caminho_legivel,
                           gravar_atomico, guardar_backup, ler_meta, materias_do_cargo,
                           recusa_do_backup_dir, substituido_por)

SAIDA_OK, SAIDA_RECUSADO = 0, 2
ARQ_EQUIVALENCIAS = "equivalencias.json"
DADOS_VERSAO = 1

# --------------------------------------------------------------------------- #
# a regra de "mesmo tema" da concurso-prep (`diff_editais.py`). Copiada, e não importada,
# porque cada skill é instalada sozinha; um teste confere as duas nos mesmos pares.
# --------------------------------------------------------------------------- #
LIMIAR_SIMILAR = 0.72


def normalizar(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _contencao(a: str, b: str) -> float:
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    menor = ta if len(ta) <= len(tb) else tb
    return len(ta & tb) / len(menor)


def sao_o_mesmo_tema(a: str, b: str, limiar: float = LIMIAR_SIMILAR) -> tuple[bool, float]:
    s = SequenceMatcher(None, a, b).ratio()
    if s >= limiar:
        return True, s
    c = _contencao(a, b)
    if c >= 0.80 and s >= 0.45:
        return True, round(max(s, c), 2)
    return False, s


# --------------------------------------------------------------------------- #
# leitura
# --------------------------------------------------------------------------- #
def caminho(concurso_dir: Path, cargo: str) -> Path:
    return concurso_dir / cargo / PASTA_ESTUDO / ARQ_EQUIVALENCIAS


def ler(concurso_dir: Path, cargo: str) -> dict | None:
    """O arquivo gravado, ou None (não existe ou não se lê)."""
    try:
        dados = json.loads(caminho(concurso_dir, cargo).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def anteriores(concurso_dir: Path) -> list[Path]:
    """As versões anteriores pela cadeia `reconciliado_de`, a mais antiga primeiro."""
    saida, vistos = [], {concurso_dir.name}
    ant = ler_meta(concurso_dir).get("reconciliado_de")
    while isinstance(ant, str) and ant and ant not in vistos:
        vistos.add(ant)
        saida.insert(0, concurso_dir.parent / ant)
        ant = ler_meta(concurso_dir.parent / ant).get("reconciliado_de")
    return saida


def topicos_da_versao(concurso_dir: Path, cargo: str) -> dict[str, dict]:
    """{"materia/topico": {...}} de todos os mapas das matérias do cargo nesta versão."""
    saida: dict[str, dict] = {}
    for m in materias_do_cargo(ler_meta(concurso_dir), cargo):
        mid = m["materia_id"]
        mapa, _ = achar_mapa(concurso_dir, cargo, mid)
        if mapa is None:
            continue
        for t in topicos_do_mapa(mapa):
            lits = [x for x in t.get("literais", []) if x]
            texto = normalizar(" ".join(lits) or t["titulo"])
            saida[f"{mid}/{t['id']}"] = {
                "materia_id": mid, "topico_id": t["id"], "titulo": t["titulo"],
                "literais": lits, "norm_literais": frozenset(normalizar(x) for x in lits),
                "texto": texto}
    return saida


# --------------------------------------------------------------------------- #
# o casamento
# --------------------------------------------------------------------------- #
def casar(antigos: dict[str, dict], novos: dict[str, dict]) -> dict[str, dict]:
    saida: dict[str, dict] = {}
    for k, a in antigos.items():
        if k in novos:
            saida[k] = {"para": k, "confianca": "certo", "criterio": "mesma chave"}
            continue
        iguais = [n for n, b in novos.items() if a["norm_literais"]
                  and b["norm_literais"] == a["norm_literais"]]
        if len(iguais) == 1:
            saida[k] = {"para": iguais[0], "confianca": "certo",
                        "criterio": "mesmo literal do edital"}
            continue
        if len(iguais) > 1:
            saida[k] = {"para": None, "confianca": "provavel",
                        "criterio": "o mesmo literal em mais de um tópico", "candidatos": iguais}
            continue
        # parecido: primeiro na mesma matéria; noutra só se a matéria sumiu
        pool = {n: b for n, b in novos.items() if b["materia_id"] == a["materia_id"]} or novos
        notas = sorted(((s, n) for n, b in pool.items()
                        for mesmo, s in [sao_o_mesmo_tema(a["texto"], b["texto"])] if mesmo),
                       reverse=True)
        if not notas:
            saida[k] = {"para": None, "confianca": "sem_par",
                        "criterio": "nenhum tópico da versão nova é parecido"}
            continue
        melhor = notas[0]
        empate = [n for s, n in notas if s == melhor[0]]
        saida[k] = {"para": melhor[1] if len(empate) == 1 else None, "confianca": "provavel",
                    "criterio": "literal parecido", "score": round(melhor[0], 2),
                    "candidatos": [n for _, n in notas[:3]]}
    return saida


def aplicar_decisoes(tabela: dict[str, dict], decisoes: dict, antigos: dict, novos: dict,
                     origem: str = "decisao") -> list[str]:
    problemas = []
    for k, v in decisoes.items():
        if k not in antigos:
            problemas.append(f"{k}: não é tópico da versão anterior")
            continue
        if v is not None and (not isinstance(v, str) or v not in novos):
            problemas.append(f"{k} → {v}: não é tópico da versão nova")
            continue
        tabela[k] = {"para": v, "confianca": "certo" if v else "sem_par",
                     "criterio": "decisão", "origem": origem}
    return problemas


def _descreve(chave: str, t: dict | None) -> dict:
    if t is None:
        return {"chave": chave}
    return {"chave": chave, "titulo": t["titulo"], "literais": t["literais"]}


def propor(concurso_dir: Path, cargo: str, decisoes: dict | None = None) -> dict:
    if not (concurso_dir / cargo).is_dir():
        raise ErroPlaneja("cargo_inexistente", f"{concurso_dir.name}/{cargo} não existe")
    if viva := substituido_por(concurso_dir):
        raise ErroPlaneja("versao_substituida",
                          f"{concurso_dir.name} foi substituída por {viva}: rode na versão viva")
    cadeia = anteriores(concurso_dir)
    if not cadeia:
        raise ErroPlaneja("sem_versao_anterior",
                          f"{concurso_dir.name} não declara `reconciliado_de`: não há o que casar")
    novos = topicos_da_versao(concurso_dir, cargo)
    if not novos:
        raise ErroPlaneja("sem_topicos", f"{concurso_dir.name}/{cargo}: nenhum mapa com tópicos")
    gravado = ler(concurso_dir, cargo) or {}
    de: dict[str, dict] = {}
    relatorio: dict[str, dict] = {}
    problemas: list[str] = []
    for v in cadeia:
        antigos = topicos_da_versao(v, cargo)
        tabela = casar(antigos, novos)
        # a decisão de antes se preserva; a de agora passa por cima dela
        anteriores_decididos = {k: e["para"] for k, e in
                                ((gravado.get("de") or {}).get(v.name, {}).get("topicos") or {}).items()
                                if e.get("origem") == "decisao"}
        problemas += [f"(decisão gravada) {p}" for p in
                      aplicar_decisoes(tabela, anteriores_decididos, antigos, novos)]
        if decisoes:
            # decisão de outra versão da cadeia é de outra; só vale a que casa uma chave daqui
            problemas += aplicar_decisoes(tabela, {k: x for k, x in decisoes.items()
                                                   if k in antigos}, antigos, novos)
        de[v.name] = {"topicos": dict(sorted(tabela.items()))}
        contagem = {c: sum(1 for e in tabela.values() if e["confianca"] == c)
                    for c in ("certo", "provavel", "sem_par")}
        relatorio[v.name] = {
            **contagem,
            "renomeados": [{"de": _descreve(k, antigos[k]), "para": _descreve(e["para"], novos[e["para"]]),
                            "criterio": e["criterio"]}
                           for k, e in tabela.items()
                           if e["confianca"] == "certo" and e["para"] and e["para"] != k],
            "pendentes": [{"de": _descreve(k, antigos[k]), "sugestao": e["para"],
                           "score": e.get("score"), "criterio": e["criterio"],
                           "candidatos": [_descreve(c, novos.get(c)) for c in e.get("candidatos", [])]}
                          for k, e in tabela.items() if e["confianca"] == "provavel"],
            "sem_par": [_descreve(k, antigos[k]) for k, e in tabela.items()
                        if e["confianca"] == "sem_par"]}
    if decisoes:
        todas = {k for v in cadeia for k in topicos_da_versao(v, cargo)}
        problemas += [f"{k}: não é tópico de nenhuma versão anterior" for k in decisoes
                      if k not in todas]
    return {"dados": {"versao_dados": DADOS_VERSAO, "concurso": concurso_dir.name,
                      "cargo": cargo, "de": de},
            "relatorio": relatorio, "problemas": problemas}


def gravar(concurso_dir: Path, cargo: str, decisoes: dict | None, aplicar: bool,
           backup_dir: Path, hoje: date) -> dict:
    p = propor(concurso_dir, cargo, decisoes)
    if p["problemas"] and decisoes:
        raise ErroPlaneja("decisoes_invalidas", "; ".join(p["problemas"]))
    destino = caminho(concurso_dir, cargo)
    gravado = ler(concurso_dir, cargo)
    dados = p["dados"]
    igual = gravado is not None and {k: v for k, v in gravado.items() if k != "gerado_em"} == dados
    dados = dict(dados, gerado_em=(gravado or {}).get("gerado_em") if igual else hoje.isoformat())
    saida = {"arquivo": caminho_legivel(destino), "status": "IGUAL" if igual else
             ("REESCREVER" if destino.exists() else "CRIAR"), "aplicado": False,
             "por_versao": p["relatorio"], "problemas": p["problemas"]}
    if aplicar and not igual:
        if destino.exists():
            if problema := recusa_do_backup_dir(concurso_dir, backup_dir):
                raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
            b = guardar_backup(destino, concurso_dir.parent, backup_dir.resolve())
            saida["backup"] = caminho_legivel(Path(b["backup"]))
        gravar_atomico(destino, json.dumps(dados, ensure_ascii=False, indent=1) + "\n")
        saida["aplicado"] = True
    return saida


# --------------------------------------------------------------------------- #
# a tradução, usada pelo progresso
# --------------------------------------------------------------------------- #
def traduzir(unidade: str, tabela: dict[str, dict]) -> tuple[str, str]:
    """(chave na versão nova, estado). Estado: `traduzida` (par certo), `pendente` (par
    provável esperando decisão), `sem_par`, ou `fora` (o tópico não está na tabela)."""
    pedacos = unidade.split("/")
    topico = "/".join(pedacos[:2])
    e = tabela.get(topico)
    if e is None:
        return unidade, "fora"
    if e.get("confianca") == "certo" and e.get("para"):
        return "/".join([e["para"], *pedacos[2:]]), "traduzida"
    return unidade, "pendente" if e.get("confianca") == "provavel" else "sem_par"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concurso-dir", required=True, help="a versão viva do concurso")
    ap.add_argument("--cargo", required=True)
    ap.add_argument("--decisoes", help='JSON {"materia/topico": "materia/topico-novo" | null}')
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--backup-dir",
                    help="padrão: ~/.local/share/concursos/backup/<data>-equivalencias")
    ap.add_argument("--hoje", help="AAAA-MM-DD (testes)")
    a = ap.parse_args(argv)
    try:
        decisoes = None
        if a.decisoes:
            try:
                decisoes = json.loads(Path(a.decisoes).expanduser().read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise ErroPlaneja("json_ilegivel", str(e)) from e
            if not isinstance(decisoes, dict):
                raise ErroPlaneja("decisoes_invalidas", "o JSON de decisões é um objeto")
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("equivalencias"))
        hoje = date.fromisoformat(a.hoje) if a.hoje else date.today()
        saida = gravar(Path(a.concurso_dir).expanduser().resolve(), a.cargo, decisoes,
                       a.aplicar, backup_dir, hoje)
    except ErroPlaneja as e:
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

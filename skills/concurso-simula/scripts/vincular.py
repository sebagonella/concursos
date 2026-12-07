#!/usr/bin/env python3
"""vincular.py — liga cada questão do banco a um tópico do mapa da matéria.

O script prepara e confere; quem julga é o agente, como na concurso-afere:

  preparar   lista as questões sem tópico, com o enunciado, as alternativas e o gabarito, e
             os tópicos do mapa de cada matéria (`## N. Título` → `topico_id`, o mesmo id
             que o planejador e o aprofundamento usam);
  aplicar    lê o JSON do agente e grava o vínculo no banco. Recusa o lote inteiro se um
             id de questão não existir, se o tópico não for do mapa daquela matéria ou se
             faltar a confiança — vínculo a tópico inventado seria pior que nenhum.

Questão que não cabe em tópico nenhum leva `topico_id: null` e o motivo. Questão que já
tem tópico é pulada (reportado no JSON); `--forcar` revincula, com backup do banco fora do
vault.

    python3 vincular.py preparar --concurso-dir <dir> [--prova <id>] [--materia <id>] [--todas]
    python3 vincular.py aplicar  --concurso-dir <dir> --de vinculos.json [--aplicar] [--forcar]

Formato do JSON do agente:
    {"vinculos": [
       {"id": "prova-bb-2023-agente-comercial-a#12", "topico_id": "taxas-de-juros",
        "confianca": "alta"},
       {"id": "prova-bb-2023-agente-comercial-a#13", "topico_id": null,
        "motivo": "cobra conteúdo fora do edital"}]}
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from simula_comum import (                                  # noqa: E402
    SAIDA_OK, SAIDA_RECUSADO, ErroSimula, backup_dir_padrao, bancos, caminho_legivel,
    conteudo, gravar_atomico, guardar_backup, json_do_banco, ler_banco, ler_meta,
    mapa_da_materia, recusa_do_backup_dir, rel,
)
from resumo_banco import gravar_resumo                      # noqa: E402

CONFIANCAS = ("alta", "media", "baixa")


def topicos_por_materia(concurso_dir: Path, materias: set[str]) -> dict[str, dict]:
    meta = ler_meta(concurso_dir)
    saida = {}
    for mid in sorted(m for m in materias if m):
        mapa = mapa_da_materia(concurso_dir, meta, mid)
        saida[mid] = {"mapa": rel(mapa, concurso_dir) if mapa else None,
                      "topicos": [{"id": t["id"], "numero": t["numero"], "titulo": t["titulo"],
                                   "prioridade": t["prioridade"]}
                                  for t in (conteudo.topicos_do_mapa(mapa) if mapa else [])]}
    return saida


def preparar(concurso_dir: Path, prova: str | None, materia: str | None, todas: bool) -> dict:
    lista = bancos(concurso_dir)
    if prova:
        lista = [(p, b) for p, b in lista if p.stem == prova]
        if not lista:
            raise ErroSimula("prova_sem_banco", f"não há banco para '{prova}'")
    questoes, sem_materia, ja = [], [], 0
    for _, b in lista:
        for q in b.get("questoes") or []:
            if materia and q.get("materia_id") != materia:
                continue
            if q.get("anulada"):
                continue
            if not q.get("materia_id"):
                sem_materia.append(q["id"])
                continue
            if q.get("topico") and not todas:
                ja += 1
                continue
            questoes.append({"id": q["id"], "materia_id": q["materia_id"],
                             "conferencia": q.get("conferencia"),
                             "enunciado": q.get("enunciado"),
                             "alternativas": q.get("alternativas"),
                             "gabarito": q.get("gabarito")})
    materias = topicos_por_materia(concurso_dir, {q["materia_id"] for q in questoes})
    sem_mapa = [m for m, v in materias.items() if not v["topicos"]]
    return {"questoes": questoes, "pendentes": len(questoes), "ja_vinculadas": ja,
            "sem_materia": sem_materia, "sem_mapa": sem_mapa, "materias": materias,
            "como_responder": "JSON {\"vinculos\": [{\"id\", \"topico_id\" (de 'materias'), "
                              "\"confianca\" (alta|media|baixa)} ou {\"id\", \"topico_id\": "
                              "null, \"motivo\"}]} — depois: vincular.py aplicar --de <json>"}


def validar(dados: object, indice: dict[str, tuple[Path, dict]],
            topicos: dict[str, dict]) -> tuple[list[dict], list[str]]:
    if not isinstance(dados, dict) or not isinstance(dados.get("vinculos"), list):
        return [], ["o JSON tem de ser {\"vinculos\": [...]}"]
    ok, problemas, vistos = [], [], set()
    for i, v in enumerate(dados["vinculos"], 1):
        if not isinstance(v, dict) or not v.get("id"):
            problemas.append(f"vínculo {i}: sem id")
            continue
        qid = v["id"]
        if qid in vistos:
            problemas.append(f"{qid}: repetido no lote")
            continue
        vistos.add(qid)
        if qid not in indice:
            problemas.append(f"{qid}: questão não está no banco")
            continue
        q = indice[qid][1]
        tid = v.get("topico_id")
        if tid is None:
            if not str(v.get("motivo") or "").strip():
                problemas.append(f"{qid}: sem tópico e sem motivo")
                continue
            ok.append({"id": qid, "topico": {"topico_id": None,
                                             "motivo": str(v["motivo"]).strip()}})
            continue
        validos = {t["id"]: t for t in (topicos.get(q.get("materia_id")) or {}).get("topicos", [])}
        if tid not in validos:
            problemas.append(f"{qid}: o tópico '{tid}' não está no mapa de "
                             f"{q.get('materia_id')}")
            continue
        if v.get("confianca") not in CONFIANCAS:
            problemas.append(f"{qid}: confiança tem de ser {', '.join(CONFIANCAS)}")
            continue
        t = validos[tid]
        ok.append({"id": qid, "topico": {
            "topico_id": tid, "numero": t["numero"], "titulo": t["titulo"],
            "mapa": topicos[q["materia_id"]]["mapa"], "confianca": v["confianca"]}})
    return ok, problemas


def aplicar(concurso_dir: Path, dados: object, aplicar_: bool, forcar: bool,
            backup_dir: Path, hoje: date) -> dict:
    lista = bancos(concurso_dir)
    indice = {q["id"]: (p, q) for p, b in lista for q in b.get("questoes") or []}
    materias = {indice[v["id"]][1].get("materia_id") for v in (dados or {}).get("vinculos", [])
                if isinstance(v, dict) and v.get("id") in indice} if isinstance(dados, dict) else set()
    topicos = topicos_por_materia(concurso_dir, materias)
    vinculos, problemas = validar(dados, indice, topicos)
    if problemas:
        raise ErroSimula("vinculos_invalidos", "; ".join(problemas))

    por_arquivo: dict[Path, list[dict]] = {}
    pulados = []
    for v in vinculos:
        p, q = indice[v["id"]]
        if q.get("topico") and not forcar:
            pulados.append(v["id"])
            continue
        por_arquivo.setdefault(p, []).append(v)
    saida = {"status": "APLICAR" if por_arquivo else "PULADO", "aplicado": False,
             "vinculos": sum(len(v) for v in por_arquivo.values()),
             "pulados": pulados,
             "por_banco": {p.name: len(v) for p, v in por_arquivo.items()}}
    if pulados and not por_arquivo:
        saida["motivo"] = "todas já tinham tópico (--forcar revincula, com backup)"
    if not aplicar_ or not por_arquivo:
        return saida

    sobrescreve = any(indice[v["id"]][1].get("topico") for vs in por_arquivo.values() for v in vs)
    if sobrescreve and (problema := recusa_do_backup_dir(concurso_dir, backup_dir)):
        raise ErroSimula("backup_dir_recusado", f"--backup-dir {problema}")
    backups = []
    for p, vs in por_arquivo.items():
        banco = ler_banco(p)
        novos = {v["id"]: v["topico"] for v in vs}
        if any(q.get("topico") for q in banco["questoes"] if q["id"] in novos):
            backups.append(caminho_legivel(Path(guardar_backup(
                p, concurso_dir.parent, backup_dir.resolve())["backup"])))
        for q in banco["questoes"]:
            if q["id"] in novos:
                q["topico"] = novos[q["id"]] | {"por": "agente", "em": hoje.isoformat()}
        gravar_atomico(p, json_do_banco(banco))
    saida["aplicado"] = True
    if backups:
        saida["backups"] = backups
    saida["resumo"] = gravar_resumo(concurso_dir, True, False, backup_dir)
    return saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_p = sub.add_parser("preparar", help="questões sem tópico e os tópicos de cada mapa")
    p_p.add_argument("--concurso-dir", required=True)
    p_p.add_argument("--prova", help="o id da prova (nome do PDF sem extensão)")
    p_p.add_argument("--materia", help="só uma matéria (materia_id)")
    p_p.add_argument("--todas", action="store_true", help="inclui as que já têm tópico")
    p_p.add_argument("--saida", help="grava o JSON num arquivo em vez de imprimir")
    p_a = sub.add_parser("aplicar", help="grava os vínculos do agente")
    p_a.add_argument("--concurso-dir", required=True)
    p_a.add_argument("--de", required=True, help="o JSON com os vínculos")
    p_a.add_argument("--aplicar", action="store_true", help="grava (sem ela, só confere)")
    p_a.add_argument("--forcar", action="store_true",
                     help="revincula questão que já tem tópico (backup fora do vault)")
    p_a.add_argument("--backup-dir",
                     help="padrão: ~/.local/share/concursos/backup/<data>-banco-de-questoes")
    a = ap.parse_args(argv)
    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    try:
        if a.cmd == "preparar":
            saida = preparar(concurso_dir, a.prova, a.materia, a.todas)
            if a.saida:
                Path(a.saida).expanduser().write_text(
                    json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8")
                saida = {"saida": a.saida, "pendentes": saida["pendentes"],
                         "sem_mapa": saida["sem_mapa"], "sem_materia": saida["sem_materia"]}
        else:
            try:
                dados = json.loads(Path(a.de).expanduser().read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise ErroSimula("json_ilegivel", str(e)) from e
            backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                          else backup_dir_padrao("banco-de-questoes"))
            saida = aplicar(concurso_dir, dados, a.aplicar, a.forcar, backup_dir, date.today())
    except ErroSimula as e:
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

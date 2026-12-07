#!/usr/bin/env python3
"""extrair_banco.py — uma prova anterior vira banco de questões (`_COMUM/11-BANCO-QUESTOES/`).

O script extrai; o agente vincula (`vincular.py`). De cada questão ficam o enunciado, as
alternativas, a resposta do gabarito do caderno certo, se foi anulada, a matéria (pela
faixa da capa, casada com a matriz da prova pelo nome), o texto-base, a página e a região
de onde saiu e, quando o leitor não garante o texto, `conferencia: revisar` com o motivo.

Cada prova tem um `uso`, declarado na extração e nunca presumido:
  treino     entra nos simulados;
  medicao    reservada à aferição (concurso-afere), fica fora dos simulados;
  excluida   fora dos dois.

Banco que já existe não é refeito: PULADO, reportado no JSON. `--forcar` reextrai (backup
fora do vault) e leva os vínculos de tópico das questões cujo texto não mudou.

    python3 extrair_banco.py --concurso-dir <dir> --prova <pdf> --uso treino [--gabarito <pdf>]
                             [--aplicar] [--forcar] [--backup-dir D]

A v0.1.0 lê caderno da Cesgranrio. Prova da Quadrix ou do Cebraspe é recusada com o motivo.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import leitor_cesgranrio as leitor                         # noqa: E402
from simula_comum import (                                  # noqa: E402
    EXTRATOR_VERSAO, SAIDA_DIVERGIU, SAIDA_OK, SAIDA_RECUSADO, TIPO_BANCO, USOS, ErroSimula,
    backup_dir_padrao, bancos, caminho_legivel, dentro, gravar_atomico, guardar_backup,
    json_do_banco, ler_banco, ler_meta, materias_por_nome, norm, pasta_do_banco,
    recusa_do_backup_dir, rel, sha, sha_texto,
)
import extrair_questoes                                     # noqa: E402  (afere)
import gabarito as gab_mod                                  # noqa: E402  (afere)
import prova_id                                             # noqa: E402  (afere)
import quadrix                                              # noqa: E402  (afere)
from resumo_banco import gravar_resumo                      # noqa: E402

TAMANHO_AMOSTRA = 300


def _ano(nome: str) -> int | None:
    m = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", nome)
    return int(m.group(1)) if m else None


def gabarito_padrao(prova: Path) -> Path:
    return prova.with_name(f"{prova.stem}-gabarito{prova.suffix}")


def extrair(concurso_dir: Path, prova: Path, gabarito: Path, uso: str,
            agora: datetime) -> dict:
    """O banco da prova, sem gravar nada."""
    meta = ler_meta(concurso_dir)
    if not meta:
        raise ErroSimula("sem_meta", f"{concurso_dir.name} não tem .meta.json legível")
    if uso not in USOS:
        raise ErroSimula("uso_invalido", f"uso '{uso}': use {', '.join(USOS)}")
    for nome, p in (("prova", prova), ("gabarito", gabarito)):
        if not p.is_file():
            raise ErroSimula(f"sem_{nome}", f"{nome} não encontrado: {caminho_legivel(p)}")
        if not dentro(p, concurso_dir):
            raise ErroSimula(f"{nome}_fora_do_concurso",
                             f"o {nome} tem de estar no vault, dentro de {concurso_dir.name}: "
                             "o banco aponta para ele")
    if quadrix.banca_do_pdf(prova) != "cesgranrio":
        raise ErroSimula("banca_nao_suportada",
                         "a v0.1.0 lê caderno da Cesgranrio; a Quadrix e o Cebraspe ficam "
                         "para uma versão seguinte")

    pid, gid = prova_id.identificar(prova), prova_id.identificar(gabarito)
    divergencias = prova_id.conferir_par(pid, gid)
    if divergencias:
        # inclui o caderno sem número na capa: sem ele, a resposta sairia da tabela de
        # outro caderno (o `conferir_par` da afere recusa)
        raise ErroSimula("par_divergente", "; ".join(divergencias))
    faixas = extrair_questoes.distribuicao(prova)
    if not faixas:
        raise ErroSimula("capa_ilegivel", "a tabela de matérias e faixas da capa não foi lida")
    total = max(f.ultima for f in faixas)
    try:
        respostas = gab_mod.respostas(gabarito, pid.caderno)
        anuladas = gab_mod.anuladas(gabarito, pid.caderno)
    except gab_mod.GabaritoErro as e:
        raise ErroSimula("gabarito_ilegivel", str(e)) from e
    try:
        leitura = leitor.ler(leitor.xml_da_prova(prova), total, [f.nome for f in faixas])
    except leitor.ErroLeitura as e:
        raise ErroSimula("prova_ilegivel", str(e)) from e
    questoes, textos = leitor.questoes_prontas(leitura)

    por_nome = materias_por_nome(meta)
    materias = [{"nome": f.nome, "materia_id": por_nome.get(norm(f.nome)),
                 "de": f.primeira, "ate": f.ultima} for f in faixas]
    avisos = list(leitura["avisos"])
    for m in materias:
        if m["materia_id"] is None:
            avisos.append(f"'{m['nome']}' (questões {m['de']}–{m['ate']}) não casou com "
                          "nenhuma matéria da matriz da prova: as questões ficam sem matéria")

    ids_texto = []
    for t in textos:
        t["id"] = f"t{t['antes_da_questao']}"
        ids_texto.append((t["antes_da_questao"], t["id"]))

    def faixa_de(n: int) -> dict | None:
        return next((m for m in materias if m["de"] <= n <= m["ate"]), None)

    def texto_de(n: int, faixa: dict | None) -> str | None:
        """O último texto antes da questão, dentro da mesma matéria."""
        if faixa is None:
            return None
        cands = [tid for antes, tid in ids_texto if faixa["de"] <= antes <= n]
        return cands[-1] if cands else None

    stem = prova.stem
    saida_q = []
    for q in questoes:
        n = q["numero"]
        faixa = faixa_de(n)
        motivos = list(q["motivos"])
        anulada = n in anuladas
        resposta = respostas.get(n)
        if resposta is None and not anulada:
            motivos.append("gabarito")
        if faixa is None or faixa["materia_id"] is None:
            motivos.append("materia")
        motivos = sorted(set(motivos))
        saida_q.append({
            "id": f"{stem}#{n}",
            "numero": n,
            "materia_id": faixa["materia_id"] if faixa else None,
            "texto": texto_de(n, faixa),
            "enunciado": q["enunciado"],
            "alternativas": q["alternativas"],
            "gabarito": None if anulada else resposta,
            "anulada": anulada,
            "conferencia": "revisar" if motivos else "ok",
            "motivos": motivos,
            "paginas": q["paginas"],
            "regioes": q["regioes"],
            "sha256": sha_texto(q["enunciado"], *q["alternativas"].values()),
            "topico": None,
        })

    return {
        "tipo": TIPO_BANCO,
        "extrator_versao": EXTRATOR_VERSAO,
        "extraido_em": agora.isoformat(timespec="seconds"),
        "prova": {
            "arquivo": rel(prova, concurso_dir),
            "sha256": sha(prova),
            "gabarito": rel(gabarito, concurso_dir),
            "gabarito_sha256": sha(gabarito),
            "banca": "cesgranrio",
            "ano": _ano(prova.stem),
            "cargo_da_prova": pid.cargo,
            "versao": pid.versao,
            "caderno": pid.caderno,
            "total_questoes": total,
        },
        "uso": uso,
        "materias": materias,
        "textos": [{"id": t["id"], "antes_da_questao": t["antes_da_questao"],
                    "conteudo": t["conteudo"], "paginas": t["paginas"],
                    "regioes": t["regioes"], "figura": t["figura"]} for t in textos],
        "questoes": saida_q,
        "avisos": avisos,
    }


def _marcar_duplicadas(banco: dict, outros: list[tuple[Path, dict]]) -> list[dict]:
    """A mesma questão em outra prova do banco (mesmo texto): fica marcada, para o
    simulado não a repetir."""
    vistas = {q["sha256"]: q["id"] for _, b in outros for q in b.get("questoes") or []
              if q.get("sha256")}
    achadas = []
    for q in banco["questoes"]:
        if q["sha256"] in vistas:
            q["duplicada_de"] = vistas[q["sha256"]]
            achadas.append({"id": q["id"], "duplicada_de": q["duplicada_de"]})
    return achadas


def _levar_vinculos(novo: dict, antigo: dict) -> tuple[list[str], list[str]]:
    """Leva o tópico das questões cujo texto não mudou. (levados, perdidos)."""
    por_sha = {q.get("sha256"): q for q in antigo.get("questoes") or []}
    levados, perdidos = [], []
    for q in novo["questoes"]:
        velho = por_sha.get(q["sha256"])
        if velho and velho.get("topico"):
            q["topico"] = velho["topico"]
            levados.append(q["id"])
    novos_sha = {q["sha256"] for q in novo["questoes"]}
    for q in antigo.get("questoes") or []:
        if q.get("topico") and q.get("sha256") not in novos_sha:
            perdidos.append(q.get("id", "?"))
    return levados, perdidos


def resumo_da_saida(banco: dict) -> dict:
    qs = banco["questoes"]
    amostra, vistas = [], set()
    for q in qs:
        if q["conferencia"] == "ok" and q["materia_id"] not in vistas:
            vistas.add(q["materia_id"])
            amostra.append({"id": q["id"], "materia_id": q["materia_id"],
                            "enunciado": q["enunciado"][:TAMANHO_AMOSTRA],
                            "alternativas": {k: v[:120] for k, v in q["alternativas"].items()},
                            "gabarito": q["gabarito"]})
    return {
        "questoes": len(qs),
        "conferencia": dict(Counter(q["conferencia"] for q in qs)),
        "motivos": dict(Counter(m for q in qs for m in q["motivos"])),
        "anuladas": [q["numero"] for q in qs if q["anulada"]],
        "revisar": [{"numero": q["numero"], "motivos": q["motivos"], "paginas": q["paginas"]}
                    for q in qs if q["conferencia"] == "revisar"],
        "materias": banco["materias"],
        "textos": [{"id": t["id"], "antes_da_questao": t["antes_da_questao"],
                    "caracteres": len(t["conteudo"])} for t in banco["textos"]],
        "avisos": banco["avisos"],
        "amostra": amostra,
    }


def gravar(concurso_dir: Path, prova: Path, gabarito: Path, uso: str, aplicar: bool,
           forcar: bool, backup_dir: Path, agora: datetime) -> dict:
    destino = pasta_do_banco(concurso_dir) / f"{prova.stem}.json"
    saida: dict = {"banco": caminho_legivel(destino), "prova": rel(prova, concurso_dir)
                   if dentro(prova, concurso_dir) else caminho_legivel(prova),
                   "uso": uso, "aplicado": False}
    antigo = ler_banco(destino) if destino.exists() else None
    if antigo is not None and not forcar:
        saida["status"] = "PULADO"
        saida["motivo"] = (f"o banco desta prova já existe (uso: {antigo.get('uso')}); "
                           "--forcar reextrai com backup fora do vault e leva os vínculos")
        return saida
    if antigo is not None and (problema := recusa_do_backup_dir(concurso_dir, backup_dir)):
        raise ErroSimula("backup_dir_recusado", f"--backup-dir {problema}")

    banco = extrair(concurso_dir, prova, gabarito, uso, agora)
    outros = [(p, b) for p, b in bancos(concurso_dir) if p != destino]
    saida["duplicadas"] = _marcar_duplicadas(banco, outros)
    if antigo is not None:
        levados, perdidos = _levar_vinculos(banco, antigo)
        saida["vinculos_levados"] = len(levados)
        saida["vinculos_perdidos"] = perdidos
        saida["status"] = "REEXTRAIR"
    else:
        saida["status"] = "CRIAR"
    saida.update(resumo_da_saida(banco))

    if aplicar:
        if antigo is not None:
            b = guardar_backup(destino, concurso_dir.parent, backup_dir.resolve())
            saida["backup"] = caminho_legivel(Path(b["backup"]))
        gravar_atomico(destino, json_do_banco(banco))
        saida["aplicado"] = True
        relido = ler_banco(destino)
        if len(relido.get("questoes") or []) != len(banco["questoes"]):
            saida["divergiu"] = "o banco relido não tem as mesmas questões"
        saida["resumo"] = gravar_resumo(concurso_dir, True, False, backup_dir)
        saida["proximo_passo"] = (
            "vincular as questões aos tópicos do mapa: python3 vincular.py preparar "
            f"--concurso-dir \"{caminho_legivel(concurso_dir)}\" --prova {prova.stem}")
    return saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concurso-dir", required=True)
    ap.add_argument("--prova", required=True, help="o caderno (PDF), dentro do concurso")
    ap.add_argument("--gabarito", help="padrão: <prova>-gabarito.pdf, ao lado da prova")
    ap.add_argument("--uso", required=True, choices=sorted(USOS),
                    help="treino (simulados), medicao (aferição) ou excluida")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true",
                    help="reextrai um banco que já existe (backup fora do vault)")
    ap.add_argument("--backup-dir",
                    help="padrão: ~/.local/share/concursos/backup/<data>-banco-de-questoes")
    a = ap.parse_args(argv)
    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    prova = Path(a.prova).expanduser().resolve()
    gabarito = Path(a.gabarito).expanduser().resolve() if a.gabarito else gabarito_padrao(prova)
    backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                  else backup_dir_padrao("banco-de-questoes"))
    try:
        saida = gravar(concurso_dir, prova, gabarito, a.uso, a.aplicar, a.forcar,
                       backup_dir, datetime.now())
    except ErroSimula as e:
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

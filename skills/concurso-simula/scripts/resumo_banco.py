#!/usr/bin/env python3
"""resumo_banco.py — o resumo do banco de questões (`_COMUM/11-BANCO-QUESTOES/00-BANCO.md`).

Derivado dos JSON da pasta, e refeito por quem grava neles (`extrair_banco.py` e
`vincular.py`): provas e uso, questões por matéria, quantas têm tópico e quais esperam
conferência humana, com a página da prova original. O frontmatter guarda o hash do corpo;
resumo editado à mão não é atropelado (CONFLITO), e `--forcar` refaz com backup fora do
vault — o mesmo contrato do painel da concurso-planeja.

Uso direto (refazer só o resumo):
    python3 resumo_banco.py --concurso-dir <dir> [--aplicar] [--forcar] [--backup-dir D]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from simula_comum import (                                  # noqa: E402
    ARQ_RESUMO, SAIDA_OK, SAIDA_RECUSADO, TIPO_BANCO, USOS, ErroSimula, backup_dir_padrao,
    bancos, caminho_legivel, gravar_atomico, guardar_backup, partes, pasta_do_banco,
    recusa_do_backup_dir, tags_da_vizinhanca,
)

RE_SHA = re.compile(r"^conteudo_sha256:\s*([0-9a-f]{64})\s*$", re.M)
MOTIVOS = {
    "figura": "figura",
    "tabela": "tabela",
    "alternativas": "alternativas fora do padrão",
    "alternativas-iguais": "alternativas com o mesmo texto (fórmula achatada?)",
    "bloco-depois-da-e": "bloco depois da (E)",
    "enunciado": "enunciado vazio",
    "marca-vizinha": "a marca da questão vizinha não foi achada",
    "materia": "matéria não casada com a matriz",
    "gabarito": "sem resposta no gabarito",
}


def _sha_corpo(corpo: str) -> str:
    return hashlib.sha256(corpo.encode("utf-8")).hexdigest()


def corpo_md(concurso_dir: Path, lista: list[tuple[Path, dict]]) -> str:
    linhas = ["# Banco de questões", "",
              "> Gerado pela concurso-simula a partir das provas anteriores. **Não edite:** "
              "este resumo é refeito a cada extração e a cada vínculo. As questões estão nos "
              "`.json` desta pasta, uma prova por arquivo.", ""]
    if not lista:
        return "\n".join(linhas + ["Nenhuma prova no banco ainda.", ""])

    linhas += ["## Provas", "",
               "| Prova | Uso | Questões | Anuladas | Para conferir | Com tópico |",
               "|---|---|---:|---:|---:|---:|"]
    por_materia: dict[str, Counter] = defaultdict(Counter)
    conferir: list[str] = []
    for arq, b in lista:
        qs = b.get("questoes") or []
        anul = sum(1 for q in qs if q.get("anulada"))
        rev = [q for q in qs if q.get("conferencia") == "revisar"]
        top = sum(1 for q in qs if (q.get("topico") or {}).get("topico_id"))
        pdf = (b.get("prova") or {}).get("arquivo", "")
        nome = Path(pdf).stem or arq.stem
        # `\|`: dentro de tabela, a barra crua do rótulo vira divisória de coluna no Obsidian
        linhas.append(f"| [[{nome}.pdf\\|{nome}]] | {b.get('uso', '?')} | {len(qs)} | {anul} | "
                      f"{len(rev)} | {top} |")
        for q in qs:
            c = por_materia[q.get("materia_id") or "(sem matéria)"]
            c[b.get("uso", "?")] += 1
            c["revisar"] += q.get("conferencia") == "revisar"
            c["topico"] += bool((q.get("topico") or {}).get("topico_id"))
        for q in rev:
            motivos = ", ".join(MOTIVOS.get(m, m) for m in q.get("motivos") or [])
            paginas = ", ".join(str(p) for p in q.get("paginas") or [])
            conferir.append(f"- [[{nome}.pdf|{nome}]], questão {q['numero']} (p. {paginas}): {motivos}")

    linhas += ["", "## Por matéria", "",
               "| Matéria | Treino | Medição | Excluídas | Para conferir | Com tópico |",
               "|---|---:|---:|---:|---:|---:|"]
    for mid in sorted(por_materia):
        c = por_materia[mid]
        linhas.append(f"| {mid} | {c['treino']} | {c['medicao']} | {c['excluida']} | "
                      f"{c['revisar']} | {c['topico']} |")
    linhas += ["", "Uso: " + "; ".join(f"**{u}** {d}" for u, d in USOS.items()) + ".", ""]
    if conferir:
        linhas += ["## Para conferir", "",
                   "O leitor não garante que estas questões saíram inteiras. Confira na "
                   "página indicada da prova original antes de confiar no texto.", "",
                   *conferir, ""]
    return "\n".join(linhas)


def nota(concurso_dir: Path, lista: list[tuple[Path, dict]], hoje: date) -> str:
    corpo = corpo_md(concurso_dir, lista)
    tags = [*tags_da_vizinhanca(concurso_dir / "_COMUM"), "banco-de-questoes"]
    frente = ["---", f"tipo: {TIPO_BANCO}", f"concurso: {concurso_dir.name}",
              f"data_atualizacao: {hoje.isoformat()}", "gerado_por: resumo_banco.py",
              f"conteudo_sha256: {_sha_corpo(corpo)}", "tags:",
              *[f"  - {t}" for t in tags], "---", "", ""]
    return "\n".join(frente) + corpo


def editado_a_mao(texto: str) -> bool:
    frente, corpo = partes(texto)
    m = RE_SHA.search(frente)
    corpo = corpo[1:] if corpo.startswith("\n") else corpo
    return not m or m.group(1) != _sha_corpo(corpo)


def gravar_resumo(concurso_dir: Path, aplicar: bool, forcar: bool, backup_dir: Path,
                  hoje: date | None = None) -> dict:
    """{status: CRIAR|ATUALIZAR|IGUAL|CONFLITO, resumo, aplicado[, backup]}."""
    hoje = hoje or date.today()
    destino = pasta_do_banco(concurso_dir) / ARQ_RESUMO
    texto = nota(concurso_dir, bancos(concurso_dir), hoje)
    saida = {"resumo": caminho_legivel(destino), "aplicado": False}
    if destino.exists():
        atual = destino.read_text(encoding="utf-8")
        if editado_a_mao(atual) and not forcar:
            saida["status"] = "CONFLITO"
            saida["motivo"] = "o resumo foi editado à mão (--forcar refaz, com backup)"
            return saida
        mesmo = partes(atual)[1] == partes(texto)[1]
        saida["status"] = "IGUAL" if mesmo else "ATUALIZAR"
        if mesmo:
            return saida
    else:
        saida["status"] = "CRIAR"
    if aplicar:
        if destino.exists() and forcar and editado_a_mao(destino.read_text(encoding="utf-8")):
            if problema := recusa_do_backup_dir(concurso_dir, backup_dir):
                raise ErroSimula("backup_dir_recusado", f"--backup-dir {problema}")
            b = guardar_backup(destino, concurso_dir.parent, backup_dir.resolve())
            saida["backup"] = caminho_legivel(Path(b["backup"]))
        gravar_atomico(destino, texto)
        saida["aplicado"] = True
    return saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concurso-dir", required=True)
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true",
                    help="refaz o resumo editado à mão (backup fora do vault)")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-banco-de-questoes")
    a = ap.parse_args(argv)
    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                  else backup_dir_padrao("banco-de-questoes"))
    try:
        saida = gravar_resumo(concurso_dir, a.aplicar, a.forcar, backup_dir)
    except ErroSimula as e:
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

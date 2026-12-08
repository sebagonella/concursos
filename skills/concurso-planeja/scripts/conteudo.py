#!/usr/bin/env python3
"""conteudo.py — o que o planejador lê do concurso: matriz, mapas, assuntos, provas.

Só leitura. Cada coisa vem de onde outra skill a grava, pelo contrato dela:

    matriz da prova   `.meta.json` → `estrutura_prova_por_cargo[CARGO].objetiva`
                      (concurso-prep, `matriz_prova.py`). Sem ela o planejador recusa:
                      peso inventado é pior que peso ausente.
    tópicos           os `## N. Título` dos mapas (`03-MAPAS-MATERIAS`/`03-MAPAS-COMUNS`,
                      do cargo e do `_COMUM`), com o MESMO id que a concurso-aprofunda
                      grava em `topico_id` (`assuntos_do_topico.py`: título sem o emoji de
                      prioridade e sem o "(BLOCO …)", depois o slug). Um teste confere as
                      duas implementações contra os mesmos mapas.
    assuntos          os `.md` de `03-APROFUNDAMENTO/<matéria>/assuntos/<assunto>/<id>/`,
                      ligados ao tópico pelo `topico_id` que DECLARAM — nunca pelo nome.
    provas anteriores `05-HISTORICO-CONCURSO/provas-anteriores/*.pdf` (sem os gabaritos)
    discursiva        `{CARGO}/07-DISCURSIVA/` — `temas-provaveis.md` (temas.py) e a nota de critérios

Copiado, e não importado, da concurso-aprofunda: cada skill é instalada sozinha.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from planeja_comum import partes, vault_de                 # noqa: E402

PASTAS_MAPA = ("03-MAPAS-MATERIAS", "03-MAPAS-COMUNS")
NAO_E_MAPA = re.compile(r"^(00-INDICE|99-Status)", re.IGNORECASE)
TOPICO_NUMERADO = re.compile(r"^(\d+)\.\s*(.+)$")
PRIORIDADE_EMOJI = {"🔴": "alta", "🟠": "alta", "🟡": "media", "🟢": "base"}
NIVEL_MAIS_COMPLETO = ("detalhado", "padrao")


# --------------------------------------------------------------------------- #
# ids — a mesma regra da concurso-aprofunda
# --------------------------------------------------------------------------- #
def slug(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(texto))
    t = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def limpar_titulo(t: str) -> str:
    for e in PRIORIDADE_EMOJI:
        t = t.replace(e, "")
    t = re.sub(r"\s*\((BLOCO [^)]+)\)\s*$", "", t, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", t).strip(" —-·")


def _frontmatter(md: Path) -> tuple[dict, str]:
    try:
        texto = md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}, ""
    frente, corpo = partes(texto)
    fm: dict = {}
    for linha in frente.splitlines()[1:-1]:
        if ":" in linha and not linha.startswith((" ", "\t", "-")):
            k, _, v = linha.partition(":")
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, corpo


def lista_inline(valor: str) -> list[str]:
    """`[a, b]` → ["a", "b"]; vazio ou `[]` → []."""
    v = (valor or "").strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    return [x.strip().strip("\"'") for x in v.split(",") if x.strip().strip("\"'")]


# --------------------------------------------------------------------------- #
# matriz
# --------------------------------------------------------------------------- #
def matriz_do_cargo(meta: dict, cargo: str) -> dict | None:
    obj = ((meta.get("estrutura_prova_por_cargo") or {}).get(cargo) or {}).get("objetiva")
    if not isinstance(obj, dict) or not obj.get("materias"):
        return None
    return obj


# --------------------------------------------------------------------------- #
# mapas
# --------------------------------------------------------------------------- #
def achar_mapa(concurso_dir: Path, cargo: str, materia_id: str) -> tuple[Path | None, str]:
    """(mapa, regra). O do cargo antes do `_COMUM`; dentro de cada escopo, o
    `materia_id` do frontmatter antes do nome do arquivo."""
    for escopo in (concurso_dir / cargo, concurso_dir / "_COMUM"):
        reserva = None
        for pasta in PASTAS_MAPA:
            for md in sorted((escopo / pasta).glob("*.md")):
                if NAO_E_MAPA.match(md.stem):
                    continue
                fm, _ = _frontmatter(md)
                if (fm.get("materia_id") or "").strip() == materia_id:
                    return md, "materia_id"
                if reserva is None and slug(re.sub(r"^\d{2}[-_ ]+", "", md.stem)) == materia_id:
                    reserva = md
        if reserva is not None:
            return reserva, "nome do arquivo"
    return None, ""


def topicos_do_mapa(md: Path) -> list[dict]:
    """Cada `## N. Título`: número, título limpo, id (o `topico_id`), prioridade e o
    cabeçalho como está (para o link `[[mapa#cabeçalho]]`)."""
    _, corpo = _frontmatter(md)
    saida = []
    em_literais = False
    for linha in corpo.splitlines():
        if linha.startswith("### "):
            em_literais = bool(saida) and linha[4:].strip().lower().startswith("tópicos do edital")
            continue
        if not linha.startswith("## "):
            # o literal do edital, debaixo de "### Tópicos do edital (literais)": `> "…"` ou
            # `- …`. É a ponte entre versões do mapa (o título pode ser reescrito)
            if em_literais and (t := linha.strip().lstrip(">-* ").strip().strip('"“”').strip()):
                saida[-1]["literais"].append(t)
            continue
        em_literais = False
        cab = linha[3:].strip()
        m = TOPICO_NUMERADO.match(cab)
        if not m:
            continue
        bruto = m.group(2)
        prio = next((v for e, v in PRIORIDADE_EMOJI.items() if e in bruto), None)
        titulo = limpar_titulo(bruto)
        saida.append({"numero": int(m.group(1)), "titulo": titulo, "id": slug(titulo),
                      "prioridade": prio, "cabecalho": cab, "literais": []})
    return saida


# --------------------------------------------------------------------------- #
# assuntos aprofundados
# --------------------------------------------------------------------------- #
def assuntos(concurso_dir: Path, cargo: str) -> list[dict]:
    """Todos os aprofundamentos do cargo e do `_COMUM`, com o vínculo que declaram."""
    saida = []
    for escopo in (concurso_dir / cargo, concurso_dir / "_COMUM"):
        base = escopo / "03-APROFUNDAMENTO"
        for md in sorted(base.glob("*/assuntos/*/*/*.md")):
            if md.name.startswith(("flashcards-", "_", "notebooklm")):
                continue
            aprof_dir = md.parent
            fm, _ = _frontmatter(md)
            materia_dir = aprof_dir.parent.parent.parent.name
            fc_md = aprof_dir / f"flashcards-{md.name}"
            fc_csv = aprof_dir / f"flashcards-{md.stem}.csv"
            saida.append({
                "caminho": md,
                "materia_id": (fm.get("materia_id") or "").strip() or materia_dir,
                "topico_id": lista_inline(fm.get("topico_id", "")),
                "assunto": aprof_dir.parent.name,
                "aprofundamento": aprof_dir.name,
                "nivel": (fm.get("nivel") or aprof_dir.name.split("--")[0]).strip(),
                "titulo": (fm.get("title") or aprof_dir.parent.name).strip(),
                "localizacao": (fm.get("localizacao_livro") or "").strip(),
                "flashcards_md": fc_md if fc_md.exists() else None,
                "flashcards_csv": fc_csv if fc_csv.exists() else None,
            })
    return saida


def _ordem_de_nivel(a: dict) -> tuple:
    n = a["nivel"]
    return (NIVEL_MAIS_COMPLETO.index(n) if n in NIVEL_MAIS_COMPLETO else 9, a["aprofundamento"])


def para_estudo(aprofs: list[dict]) -> dict:
    """Do mesmo assunto, o aprofundamento mais completo (detalhado antes de padrão)."""
    return sorted(aprofs, key=_ordem_de_nivel)[0]


def para_revisao(aprofs: list[dict]) -> dict:
    """Do mesmo assunto, o resumo de revisão (padrão antes de detalhado)."""
    return sorted(aprofs, key=lambda a: (0 if a["nivel"] == "padrao" else 1,
                                         a["aprofundamento"]))[0]


# --------------------------------------------------------------------------- #
# unidades de estudo
# --------------------------------------------------------------------------- #
def unidades(concurso_dir: Path, cargo: str, materias: list[dict]) -> tuple[dict, list[str]]:
    """{materia_id: {"mapa", "regra", "unidades": [...]}} e os avisos.

    Unidade é o que cabe numa sessão: um ASSUNTO aprofundado do tópico, ou o tópico
    inteiro quando ele ainda não tem assunto. A ordem é a do mapa (a do edital); dentro
    do tópico, a alfabética do assunto — o mapa não diz outra.
    """
    todos = assuntos(concurso_dir, cargo)
    por_topico: dict[tuple[str, str], dict[str, list[dict]]] = {}
    for a in todos:
        for t in a["topico_id"]:
            por_topico.setdefault((a["materia_id"], t), {}).setdefault(a["assunto"], []).append(a)
    usados: set[tuple[str, str]] = set()
    saida, avisos = {}, []
    for m in materias:
        mid = m["materia_id"]
        mapa, regra = achar_mapa(concurso_dir, cargo, mid)
        uns: list[dict] = []
        if mapa is not None:
            for t in topicos_do_mapa(mapa):
                grupos = por_topico.get((mid, t["id"]), {})
                usados.add((mid, t["id"]))
                base = {"materia_id": mid, "topico_id": t["id"], "topico_numero": t["numero"],
                        "topico": t["titulo"], "prioridade": t["prioridade"],
                        "mapa": mapa, "cabecalho": t["cabecalho"]}
                if not grupos:
                    uns.append(dict(base, chave=f"{mid}/{t['id']}", assunto=None,
                                    estudo=None, revisao=None))
                for slug_assunto in sorted(grupos):
                    aprofs = grupos[slug_assunto]
                    uns.append(dict(base, chave=f"{mid}/{t['id']}/{slug_assunto}",
                                    assunto=slug_assunto, estudo=para_estudo(aprofs),
                                    revisao=para_revisao(aprofs)))
        else:
            avisos.append(f"{mid}: sem mapa no vault — a matéria fica fora do ciclo")
        saida[mid] = {"mapa": mapa, "regra": regra, "unidades": uns}
    soltos = sorted({a["assunto"] for a in todos
                     if a["materia_id"] in saida
                     and not any((a["materia_id"], t) in usados for t in a["topico_id"])})
    if soltos:
        avisos.append(f"{len(soltos)} assunto(s) aprofundado(s) sem `topico_id` que case com "
                      f"tópico do mapa ficam fora do plano: {', '.join(soltos[:8])}"
                      + (" …" if len(soltos) > 8 else ""))
    return saida, avisos


# --------------------------------------------------------------------------- #
# provas anteriores e discursiva
# --------------------------------------------------------------------------- #
def provas_anteriores(concurso_dir: Path, cargo: str) -> list[Path]:
    """PDFs de prova (não de gabarito) que trazem o cargo no nome. Sem nenhuma com o
    cargo no nome, nenhuma: a prova de outro cargo não serve de simulado deste."""
    alvo = cargo.lower()
    achadas = []
    for escopo in (concurso_dir / "_COMUM", concurso_dir / cargo):
        for pdf in sorted((escopo / "05-HISTORICO-CONCURSO" / "provas-anteriores").glob("*.pdf")):
            nome = pdf.stem.lower()
            if "gabarito" in nome or alvo not in nome:
                continue
            achadas.append(pdf)
    return achadas


def gabarito_de(prova: Path) -> Path | None:
    g = prova.with_name(f"{prova.stem}-gabarito.pdf")
    return g if g.exists() else None


def notas_de_discursiva(concurso_dir: Path, cargo: str) -> tuple[Path | None, Path | None]:
    """(nota de temas prováveis, nota com os critérios da banca) — cada uma, se existir.
    A de critérios é a da concurso-prep: a primeira nota de `07-DISCURSIVA/` do cargo, ou a
    do comum, que não seja a de temas."""
    pasta = concurso_dir / cargo / "07-DISCURSIVA"
    temas = pasta / "temas-provaveis.md"
    criterios = None
    for escopo in (pasta, concurso_dir / "_COMUM" / "07-DISCURSIVA"):
        mds = [md for md in sorted(escopo.glob("*.md")) if md.name != temas.name]
        if mds:
            criterios = mds[0]
            break
    return (temas if temas.exists() else None), criterios


def duracao_em_minutos(texto: str) -> int | None:
    """"5 horas" → 300; "4h30" → 270; "4 horas e 30 minutos" → 270; "4,5 h" → 270."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*h(?:oras?)?(?:\s*(?:e\s*)?(\d{1,2})\s*(?:min(?:utos?)?)?)?",
                  str(texto or "").lower())
    if not m:
        return None
    total = float(m.group(1).replace(",", ".")) * 60 + (int(m.group(2)) if m.group(2) else 0)
    return int(round(total)) or None


# --------------------------------------------------------------------------- #
# links
# --------------------------------------------------------------------------- #
def wikilink(alvo: Path, concurso_dir: Path, rotulo: str = "", ancora: str = "") -> str:
    """`[[caminho/no/vault|rótulo]]`, pelo caminho a partir da raiz do vault: o nome do
    mapa (`01-lingua-portuguesa`) se repete entre concursos, e o link só pelo nome
    abriria o mapa de outro concurso."""
    raiz = vault_de(concurso_dir) or concurso_dir.parent
    rel = alvo.relative_to(raiz).as_posix()
    if rel.endswith(".md"):
        rel = rel[:-3]
    if ancora:
        rel += f"#{ancora}"
    return f"[[{rel}|{rotulo}]]" if rotulo else f"[[{rel}]]"

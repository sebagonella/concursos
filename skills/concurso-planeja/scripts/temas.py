#!/usr/bin/env python3
"""temas.py — os temas prováveis da discursiva de um cargo, cada um com a base que o sustenta.

A nota é `{CONCURSO}/{CARGO}/07-DISCURSIVA/temas-provaveis.md`. Quem escolhe os temas é o
agente; quem valida e escreve a nota é este script. Tema sem base declarada não entra:
"provável" sem o porquê é palpite, e palpite treinado vira hábito na prova.

Cada tema é um H2 seguido do id numa linha própria — é pelo id que o plano de estudo sabe
qual tema a pessoa já treinou, então a pessoa pode reescrever o título e o recorte à vontade:

    ## Inclusão financeira e cidadania
    <!-- tema:inclusao-financeira-e-cidadania -->

    Recorte em uma ou duas frases.

    - **Base — já cobrado pela banca:** o texto ([[caminho/no/vault|rótulo]])

As bases possíveis (TIPOS_DE_BASE) e o que cada uma exige como fonte — um arquivo DO
CONCURSO, pelo caminho a partir da pasta dele, que tem de existir:

    edital      o conteúdo ou o critério da prova           mapa, edital
    cargo       a atribuição do cargo, como o edital a diz  edital
    banca       tema que a banca já cobrou                  prova anterior, análise da banca
    radar       notícia do radar do concurso                nota de `_COMUM/09-RADAR/`
    atualidade  fato público recente                        arquivo do concurso ou endereço http(s)

Subcomandos:
    ler <nota>                                  os temas, em JSON (id, título, bases, problemas)
    gravar --concurso-dir D --cargo C --de J    J é o JSON do agente:
           [--aplicar] [--forcar] [--backup-dir B]
        {"temas": [{"id": "...", "titulo": "...", "recorte": "...",
                    "bases": [{"tipo": "banca", "texto": "...",
                               "fonte": "_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/x.pdf"}]}]}

`gravar` simula por padrão. Nota que ainda não existe nasce com todos os temas. Nota que já
existe é preservada: os temas novos (id que ela não tem) são ACRESCENTADOS ao fim, e os que
ela já tem ficam como estão (`PULADO`), mesmo que o JSON os traga diferentes — `--forcar`
reescreve a nota inteira, com backup fora do vault.

Código 0 = feito (ou nada a fazer); 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from planeja_comum import (                                 # noqa: E402
    ErroPlaneja, backup_dir_padrao, caminho_legivel, gravar_atomico, guardar_backup, ler_meta,
    nome_do_cargo, partes, recusa_do_backup_dir, tags_da_vizinhanca, vault_de,
)

SAIDA_OK, SAIDA_RECUSADO = 0, 2
PASTA_DISCURSIVA = "07-DISCURSIVA"
ARQ_TEMAS = "temas-provaveis.md"
TIPO_NOTA = "temas-de-discursiva"
TIPOS_DE_BASE = {
    "edital": "conteúdo do edital",
    "cargo": "atribuição do cargo",
    "banca": "já cobrado pela banca",
    "radar": "notícia do radar",
    "atualidade": "atualidade",
}
ROTULO_PARA_TIPO = {v: k for k, v in TIPOS_DE_BASE.items()}
RE_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RE_H2 = re.compile(r"^##\s+(?P<titulo>.+?)\s*$")
RE_ID_LINHA = re.compile(r"^<!--\s*tema:(?P<id>[^\s>]+)\s*-->\s*$")
RE_BASE = re.compile(r"^\s*[-*]\s*\*\*Base\s*[—-]\s*(?P<rotulo>[^:*]+):\*\*\s*(?P<texto>.*)$")
TAMANHO_TITULO = 140
TAMANHO_RECORTE = 400


def nota_de_temas(concurso_dir: Path, cargo: str) -> Path:
    return concurso_dir / cargo / PASTA_DISCURSIVA / ARQ_TEMAS


# --------------------------------------------------------------------------- #
# ler
# --------------------------------------------------------------------------- #
def ler(texto: str) -> dict:
    """{"temas": [{id, titulo, recorte, bases: [{tipo, texto}]}], "problemas": [...]}.

    Tema sem id não conta (o plano não teria como saber se foi treinado) e vira problema;
    id repetido vale a primeira vez."""
    _, corpo = partes(texto)
    linhas = corpo.splitlines()
    temas: list[dict] = []
    problemas: list[str] = []
    vistos: set[str] = set()
    i = 0
    while i < len(linhas):
        m = RE_H2.match(linhas[i])
        if not m:
            i += 1
            continue
        titulo = m.group("titulo").strip()
        j = i + 1
        while j < len(linhas) and not linhas[j].strip():
            j += 1
        mid = RE_ID_LINHA.match(linhas[j]) if j < len(linhas) else None
        fim = next((k for k in range(i + 1, len(linhas)) if RE_H2.match(linhas[k])), len(linhas))
        if not mid:
            problemas.append(f"«{titulo}»: sem a linha <!-- tema:id --> logo abaixo do título — "
                             "o plano não usa este tema")
            i = fim
            continue
        tid = mid.group("id")
        if tid in vistos:
            problemas.append(f"«{titulo}»: o id {tid} se repete — vale o primeiro")
            i = fim
            continue
        vistos.add(tid)
        bases, recorte = [], []
        for linha in linhas[j + 1:fim]:
            b = RE_BASE.match(linha)
            if b:
                bases.append({"tipo": ROTULO_PARA_TIPO.get(b.group("rotulo").strip(), ""),
                              "texto": b.group("texto").strip()})
            elif linha.strip() and not bases:
                recorte.append(linha.strip())
        if not bases:
            problemas.append(f"«{titulo}» ({tid}): sem nenhuma linha de base")
        temas.append({"id": tid, "titulo": titulo, "recorte": " ".join(recorte), "bases": bases})
        i = fim
    return {"temas": temas, "problemas": problemas}


def ler_nota(nota: Path) -> dict:
    try:
        return ler(nota.read_text(encoding="utf-8"))
    except OSError:
        return {"temas": [], "problemas": [f"{nota.name} não pôde ser lida"]}


# --------------------------------------------------------------------------- #
# validar e escrever
# --------------------------------------------------------------------------- #
def _fonte_no_concurso(fonte: str, concurso_dir: Path) -> Path | None:
    alvo = (concurso_dir / fonte).resolve()
    if concurso_dir.resolve() not in alvo.parents:
        return None
    for candidato in (alvo, alvo.with_name(alvo.name + ".md")):
        if candidato.is_file():
            return candidato
    return None


def validar(dados: object, concurso_dir: Path) -> tuple[list[dict], list[str]]:
    """(temas normalizados, problemas). Qualquer problema recusa a gravação inteira: o
    agente corrige o JSON e roda de novo — nada de nota com meio tema."""
    if not isinstance(dados, dict) or not isinstance(dados.get("temas"), list) or not dados["temas"]:
        return [], ["o JSON precisa de uma lista \"temas\" com pelo menos um tema"]
    temas, problemas, ids = [], [], set()
    for n, t in enumerate(dados["temas"], 1):
        onde = f"tema {n}"
        if not isinstance(t, dict):
            problemas.append(f"{onde}: não é um objeto")
            continue
        tid, titulo = str(t.get("id") or "").strip(), " ".join(str(t.get("titulo") or "").split())
        recorte = " ".join(str(t.get("recorte") or "").split())
        if not RE_ID.match(tid):
            problemas.append(f"{onde}: id \"{tid}\" inválido (minúsculas, números e hífen)")
        elif tid in ids:
            problemas.append(f"{onde}: id {tid} repetido")
        ids.add(tid)
        onde = f"tema {tid or n}"
        if not titulo or len(titulo) > TAMANHO_TITULO or titulo.startswith("#"):
            problemas.append(f"{onde}: título vazio, longo demais (máx. {TAMANHO_TITULO}) ou "
                             "começando com #")
        if len(recorte) > TAMANHO_RECORTE:
            problemas.append(f"{onde}: recorte com mais de {TAMANHO_RECORTE} caracteres")
        bases = t.get("bases")
        if not isinstance(bases, list) or not bases:
            problemas.append(f"{onde}: sem base — tema provável precisa dizer por que é provável")
            bases = []
        normais = []
        for b in bases:
            if not isinstance(b, dict):
                problemas.append(f"{onde}: base que não é objeto")
                continue
            tipo = str(b.get("tipo") or "")
            texto = " ".join(str(b.get("texto") or "").split())
            fonte = str(b.get("fonte") or "").strip()
            if tipo not in TIPOS_DE_BASE:
                problemas.append(f"{onde}: tipo de base \"{tipo}\" desconhecido "
                                 f"({', '.join(TIPOS_DE_BASE)})")
                continue
            if not texto:
                problemas.append(f"{onde}: base {tipo} sem texto")
            if not fonte:
                problemas.append(f"{onde}: base {tipo} sem fonte")
                continue
            if fonte.startswith(("http://", "https://")):
                if tipo != "atualidade":
                    problemas.append(f"{onde}: base {tipo} aponta para fora do vault — só a de "
                                     "atualidade pode citar endereço")
                    continue
                normais.append({"tipo": tipo, "texto": texto, "fonte": fonte, "url": True})
                continue
            alvo = _fonte_no_concurso(fonte, concurso_dir)
            if alvo is None:
                problemas.append(f"{onde}: a fonte {fonte} não existe na pasta do concurso")
                continue
            if tipo == "radar" and "09-RADAR" not in alvo.parts:
                problemas.append(f"{onde}: base radar tem de apontar para uma nota de 09-RADAR/")
                continue
            normais.append({"tipo": tipo, "texto": texto, "fonte": alvo, "url": False})
        temas.append({"id": tid, "titulo": titulo, "recorte": recorte, "bases": normais})
    return temas, problemas


def _link(base: dict, vault: Path) -> str:
    if base["url"]:
        return f"[fonte]({base['fonte']})"
    rel = base["fonte"].relative_to(vault.resolve()).as_posix()
    rotulo = base["fonte"].stem if rel.endswith(".md") else base["fonte"].name
    if rel.endswith(".md"):
        rel = rel[:-3]
    return f"[[{rel}|{rotulo}]]"


def bloco_do_tema(t: dict, vault: Path) -> list[str]:
    out = [f"## {t['titulo']}", f"<!-- tema:{t['id']} -->", ""]
    if t["recorte"]:
        out += [t["recorte"], ""]
    for b in t["bases"]:
        out.append(f"- **Base — {TIPOS_DE_BASE[b['tipo']]}:** {b['texto']} ({_link(b, vault)})")
    return out + [""]


def nota_nova(concurso_dir: Path, cargo: str, temas: list[dict], agora: datetime) -> str:
    meta = ler_meta(concurso_dir)
    vault = vault_de(concurso_dir) or concurso_dir.parent
    tags = tags_da_vizinhanca(concurso_dir / cargo) + ["discursiva"]
    if "area/carreira" not in tags:
        tags.insert(0, "area/carreira")
    frente = ["---", f"tipo: {TIPO_NOTA}", f"concurso: {concurso_dir.name}", f"cargo: {cargo}",
              f"data: {agora:%Y-%m-%d}", f"data_atualizacao: {agora:%Y-%m-%d %H:%M}", "tags:",
              *[f"  - {t}" for t in dict.fromkeys(tags)], "---", ""]
    corpo = [f"# Temas prováveis da discursiva — {nome_do_cargo(meta, cargo)}", "",
             "> Cada tema traz a base que o sustenta. O plano de estudo usa um por semana, na "
             "ordem desta nota, sem repetir para a mesma pessoa enquanto houver tema que ela "
             "não treinou. Pode reescrever o título e o recorte; não apague a linha "
             "`<!-- tema:… -->` abaixo do título: é por ela que o plano sabe qual tema já foi "
             "treinado.", ""]
    for t in temas:
        corpo += bloco_do_tema(t, vault)
    return "\n".join(frente + corpo).rstrip("\n") + "\n"


def acrescentar(texto: str, novos: list[dict], vault: Path, agora: datetime) -> str:
    frente, corpo = partes(texto)
    frente = re.sub(r"^data_atualizacao: .*$", f"data_atualizacao: {agora:%Y-%m-%d %H:%M}",
                    frente, count=1, flags=re.M)
    blocos = [l for t in novos for l in bloco_do_tema(t, vault)]
    return frente + corpo.rstrip("\n") + "\n\n" + "\n".join(blocos).rstrip("\n") + "\n"


def gravar(concurso_dir: Path, cargo: str, dados: object, aplicar: bool, forcar: bool,
           backup_dir: Path, agora: datetime) -> dict:
    if not (concurso_dir / cargo).is_dir():
        raise ErroPlaneja("cargo_inexistente", f"{concurso_dir.name}/{cargo} não existe")
    vault = vault_de(concurso_dir) or concurso_dir.parent
    temas, problemas = validar(dados, concurso_dir)
    if problemas:
        raise ErroPlaneja("temas_invalidos", "; ".join(problemas))
    nota = nota_de_temas(concurso_dir, cargo)
    saida: dict = {"nota": caminho_legivel(nota), "aplicado": False}
    if nota.exists() and not forcar:
        existentes = {t["id"] for t in ler_nota(nota)["temas"]}
        novos = [t for t in temas if t["id"] not in existentes]
        saida["temas"] = ([{"id": t["id"], "status": "PULADO"} for t in temas
                           if t["id"] in existentes]
                          + [{"id": t["id"], "status": "A-FAZER"} for t in novos])
        if not novos:
            saida["status"] = "PULADO"
            saida["motivo"] = "a nota já tem todos estes temas (--forcar reescreve, com backup)"
            return saida
        conteudo = acrescentar(nota.read_text(encoding="utf-8"), novos, vault, agora)
        saida["status"] = "ACRESCENTAR"
    else:
        if nota.exists() and (problema := recusa_do_backup_dir(concurso_dir, backup_dir)):
            raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
        conteudo = nota_nova(concurso_dir, cargo, temas, agora)
        saida["status"] = "REESCREVER" if nota.exists() else "CRIAR"
        saida["temas"] = [{"id": t["id"], "status": "A-FAZER"} for t in temas]
    saida["previa"] = conteudo
    if aplicar:
        if nota.exists() and forcar:
            b = guardar_backup(nota, concurso_dir.parent, backup_dir.resolve())
            saida["backup"] = caminho_legivel(Path(b["backup"]))
        gravar_atomico(nota, conteudo)
        saida["aplicado"] = True
        lidos = ler_nota(nota)
        faltam = [t["id"] for t in temas if t["id"] not in {x["id"] for x in lidos["temas"]}]
        if faltam or lidos["problemas"]:
            saida["divergiu"] = faltam + lidos["problemas"]
    return saida


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ler = sub.add_parser("ler", help="os temas da nota, em JSON")
    p_ler.add_argument("nota")
    p_g = sub.add_parser("gravar", help="valida o JSON do agente e escreve a nota")
    p_g.add_argument("--concurso-dir", required=True)
    p_g.add_argument("--cargo", required=True)
    p_g.add_argument("--de", required=True, help="o JSON com os temas")
    p_g.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    p_g.add_argument("--forcar", action="store_true",
                     help="reescreve a nota inteira (backup fora do vault)")
    p_g.add_argument("--backup-dir",
                     help="padrão: ~/.local/share/concursos/backup/<data>-temas-de-discursiva")
    a = ap.parse_args(argv)
    if a.cmd == "ler":
        print(json.dumps(ler_nota(Path(a.nota).expanduser()), ensure_ascii=False, indent=2))
        return SAIDA_OK
    try:
        try:
            dados = json.loads(Path(a.de).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ErroPlaneja("json_ilegivel", str(e)) from e
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("temas-de-discursiva"))
        saida = gravar(Path(a.concurso_dir).expanduser().resolve(), a.cargo, dados, a.aplicar,
                       a.forcar, backup_dir, datetime.now())
    except ErroPlaneja as e:
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

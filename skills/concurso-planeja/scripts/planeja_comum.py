#!/usr/bin/env python3
"""planeja_comum.py — o que os scripts da concurso-planeja compartilham.

Não é executável. Reúne a leitura do `.meta.json`, as matérias de um cargo, o nome da
pasta de uma pessoa, a escrita atômica e o backup FORA do vault.

O estudo é por pessoa. As caixas de marcar do vault (as tarefas das notas de assunto e
os itens dos mapas) são de uma pessoa só: no BB_2027_PREVISTO, duas pessoas estudam o
mesmo cargo, e havia 5 caixas marcadas de 1.357 — sem dizer de quem. Por isso tudo o que
é de uma pessoa mora em `{CARGO}/10-ESTUDO/{PESSOA}/`, e nada desta skill lê ou marca as
caixas das notas de conteúdo.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

PASTA_ESTUDO = "10-ESTUDO"
ARQ_PERFIL = "perfil.md"
RAIZ_PADRAO_DO_BACKUP = Path.home() / ".local" / "share" / "concursos" / "backup"
RE_SLUG = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")
# tags que não são do concurso nem do cargo: não entram na leitura da vizinhança
TAGS_QUE_NAO_SAO_DO_CONCURSO = ("concurso/radar", "concurso/reconciliacao", "concurso/estudo")


class ErroPlaneja(Exception):
    """Recusa com código estável, que vai para o JSON de saída."""

    def __init__(self, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo

    def como_json(self) -> dict:
        return {"erro": self.codigo, "mensagem": str(self)}


# --------------------------------------------------------------------------- #
# concurso e cargo
# --------------------------------------------------------------------------- #
def ler_meta(pasta: Path) -> dict:
    try:
        meta = json.loads((pasta / ".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def substituido_por(pasta: Path) -> str:
    """Nome da irmã que declara substituir esta pasta (`reconciliado_de`), ou "".

    A mesma regra do `versoes.py` da concurso-prep: a versão viva é a que nenhuma irmã
    declara como antecessora — nunca a que o sufixo do nome sugere. Copiada, e não
    importada, porque cada skill é instalada sozinha.
    """
    if not pasta.parent.is_dir():
        return ""
    for irma in sorted(pasta.parent.iterdir()):
        if irma == pasta or not irma.is_dir() or irma.name.startswith("."):
            continue
        if ler_meta(irma).get("reconciliado_de") == pasta.name:
            return irma.name
    return ""


def materias_do_cargo(meta: dict, cargo: str) -> list[dict]:
    """As matérias que o edital atribui ao cargo, na ordem do `.meta.json`.

    `materias[].cargos_ids` é o contrato (UPPERCASE, como a pasta). O nome do cargo não
    serve: rotear por ele já criou pasta `EDAS Serviço Social/`.
    """
    saida = []
    for m in meta.get("materias") or []:
        if not isinstance(m, dict):
            continue
        if cargo in (m.get("cargos_ids") or []) and m.get("materia_id") and m.get("nome"):
            saida.append({"materia_id": str(m["materia_id"]), "nome": str(m["nome"])})
    return saida


def cargos_do_concurso(meta: dict) -> list[str]:
    vistos: list[str] = []
    for m in meta.get("materias") or []:
        for c in (m.get("cargos_ids") or []) if isinstance(m, dict) else []:
            if c not in vistos:
                vistos.append(c)
    return vistos


def discursiva_presente(meta: dict, cargo: str) -> bool:
    """O cargo tem prova discursiva? O recorte por cargo manda; sem ele, a do concurso.

    `discursiva` é objeto: `{"presente": false}` é truthy, e avaliar o dict em vez do
    campo já fez o diff ignorar a retificação que desligava a discursiva.
    """
    por_cargo = (meta.get("estrutura_prova_por_cargo") or {}).get(cargo) or {}
    d = por_cargo.get("discursiva")
    if not isinstance(d, dict):
        d = (meta.get("estrutura_prova") or {}).get("discursiva")
    return isinstance(d, dict) and d.get("presente") is True


def nome_do_cargo(meta: dict, cargo: str) -> str:
    """O nome do cargo como o edital o escreve; sem ele, o slug."""
    for c in meta.get("cargos_gerados") or []:
        if isinstance(c, dict) and c.get("slug") == cargo and c.get("nome_completo"):
            return str(c["nome_completo"])
    for c in meta.get("cargos_validados") or []:
        if isinstance(c, dict) and cargo in (c.get("slug"), c.get("sigla")) and c.get("nome"):
            return str(c["nome"])
    if meta.get("cargo_slug") == cargo and isinstance(meta.get("cargo"), str):
        return meta["cargo"]
    return cargo


def duracao_da_prova(meta: dict) -> str:
    """A duração como o edital a escreve, ou "" (o texto da pergunta se vira sem ela)."""
    ep = meta.get("estrutura_prova") or {}
    d = ep.get("duracao_total") or (ep.get("objetiva") or {}).get("duracao_horas")
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return f"{d:g} horas"
    # "5 horas (provas objetivas e de Redação no mesmo período)": a pergunta já está
    # entre parênteses, e o detalhe do edital não ajuda quem responde
    return re.split(r"\s*[(;]", str(d).strip(), maxsplit=1)[0] if d else ""


# --------------------------------------------------------------------------- #
# pessoa
# --------------------------------------------------------------------------- #
def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def slug_pessoa(texto: str) -> str:
    """Apelido → nome de pasta: UPPERCASE, sem acento, só letras, dígitos e hífen.

    É a mesma convenção das pastas de concurso e cargo. O nome real da pessoa fica no
    vault e só nele: repositório, PR, log e fixture usam `PESSOA-A`, `PESSOA-B`.
    """
    s = sem_acento(texto or "").upper()
    s = re.sub(r"[^A-Z0-9]+", "-", s).strip("-")
    return re.sub(r"-{2,}", "-", s)


def pasta_da_pessoa(concurso_dir: Path, cargo: str, pessoa: str) -> Path:
    return concurso_dir / cargo / PASTA_ESTUDO / pessoa


# --------------------------------------------------------------------------- #
# frontmatter e tags
# --------------------------------------------------------------------------- #
def partes(texto: str) -> tuple[str, str]:
    """(frontmatter com as cercas, resto). Sem frontmatter: ("", texto)."""
    if not texto.startswith("---\n"):
        return "", texto
    fim = texto.find("\n---\n", 4)
    if fim < 0:
        return "", texto
    return texto[:fim + 5], texto[fim + 5:]


def tags_do_frontmatter(frente: str) -> list[str]:
    m = re.search(r"^tags:[ \t]*\[(.*?)\][ \t]*$", frente, re.M)
    if m:
        return [t.strip().strip("\"'") for t in m.group(1).split(",") if t.strip()]
    m = re.search(r"^tags:[ \t]*\n((?:[ \t]+-[ \t]+.*\n?)+)", frente, re.M)
    if not m:
        return []
    return [l.split("-", 1)[1].strip().strip("\"'") for l in m.group(1).splitlines()]


def tags_da_vizinhanca(cargo_dir: Path) -> list[str]:
    """As tags de concurso e de cargo que as notas do cargo já usam, a mais comum de cada.

    Quem sabe qual é a tag do concurso é a pasta, não uma regra: o BB usa
    `concurso/bb/previsto`, e derivar do nome da pasta daria `concurso/bb-2027-previsto`,
    que nenhuma outra nota tem.
    """
    conta_concurso: Counter = Counter()
    conta_cargo: Counter = Counter()
    for md in sorted(cargo_dir.rglob("*.md")):
        rel = md.relative_to(cargo_dir).parts
        if len(rel) > 2 or PASTA_ESTUDO in rel:
            continue
        try:
            frente, _ = partes(md.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        for t in tags_do_frontmatter(frente):
            if t.startswith("concurso/") and t not in TAGS_QUE_NAO_SAO_DO_CONCURSO:
                conta_concurso[t] += 1
            elif t.startswith("cargo/"):
                conta_cargo[t] += 1
    saida = []
    for conta in (conta_concurso, conta_cargo):
        if conta:
            saida.append(conta.most_common(1)[0][0])
    return saida


# --------------------------------------------------------------------------- #
# escrita
# --------------------------------------------------------------------------- #
def sha(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def gravar_atomico(destino: Path, conteudo: str) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=destino.parent, prefix=".tmp-", suffix=destino.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(conteudo)
        os.replace(tmp, destino)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def vault_de(pasta: Path) -> Path | None:
    return next((a for a in (pasta, *pasta.parents) if (a / ".obsidian").is_dir()), None)


def backup_dir_padrao(motivo: str) -> Path:
    return RAIZ_PADRAO_DO_BACKUP / f"{date.today().isoformat()}-{motivo}"


def recusa_do_backup_dir(concurso_dir: Path, backup_dir: Path) -> str:
    """Por que este backup_dir não serve, ou "". Backup mora FORA do vault: o `.bak` ao
    lado do conteúdo aparecia no Obsidian e era publicado pelo site."""
    b = backup_dir.resolve()
    c = concurso_dir.resolve()
    if b == c or c in b.parents:
        return "fica dentro da pasta do concurso"
    vault = vault_de(c)
    if vault is not None and (b == vault or vault in b.parents):
        return "fica dentro do vault"
    if b in c.parents:
        return "é um ancestral da pasta do concurso"
    if b.exists() and not b.is_dir():
        return "existe e não é uma pasta"
    return ""


def guardar_backup(arquivo: Path, base: Path, backup_dir: Path) -> dict:
    """Copia `arquivo` para o backup, preservando o caminho relativo a `base`. Backup
    nunca apaga backup: o nome é o primeiro livre."""
    rel = arquivo.relative_to(base)
    copia, n = backup_dir / rel, 1
    while copia.exists():
        n += 1
        copia = backup_dir / rel.with_name(f"{rel.name}.{n}")
    copia.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(arquivo, copia)
    if sha(copia) != sha(arquivo):
        raise ErroPlaneja("backup_nao_confere", str(rel))
    return {"arquivo": str(rel), "backup": str(copia), "sha256_antes": sha(arquivo)}


def caminho_legivel(p: Path) -> str:
    return str(p).replace(str(Path.home()), "~")

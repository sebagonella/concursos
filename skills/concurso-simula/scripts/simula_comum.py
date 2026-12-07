#!/usr/bin/env python3
"""simula_comum.py — o que os scripts da concurso-simula compartilham. Não é executável.

A simula não relê o que outra skill já sabe ler: a capa, o par prova × gabarito e o
gabarito vêm da concurso-afere; o mapa da matéria e os tópicos dele vêm do `conteudo.py`
da concurso-planeja; a escrita atômica e o backup fora do vault, do `planeja_comum.py`. As
skills ficam lado a lado em `skills/` (e em `.claude/skills/` depois do `install.sh`); sem
uma delas, o erro diz qual instalar.

O banco de questões mora em `_COMUM/11-BANCO-QUESTOES/`: um JSON por prova, com o que o
leitor extraiu e o que o agente vinculou, e um resumo (`00-BANCO.md`) que se lê no vault.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SKILLS = Path(__file__).resolve().parents[2]
DEPENDENCIAS = {"concurso-afere": SKILLS / "concurso-afere" / "scripts",
                "concurso-planeja": SKILLS / "concurso-planeja" / "scripts"}
_faltam = [nome for nome, d in DEPENDENCIAS.items() if not d.is_dir()]
if _faltam:
    raise SystemExit("ERRO: a concurso-simula usa " + ", ".join(_faltam)
                     + ", que não está instalada ao lado dela (bash scripts/install.sh)")
for _d in DEPENDENCIAS.values():
    if str(_d) not in sys.path:
        sys.path.append(str(_d))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import conteudo                                             # noqa: E402  (planeja)
from planeja_comum import (                                 # noqa: E402,F401
    ErroPlaneja, backup_dir_padrao, caminho_legivel, gravar_atomico, guardar_backup,
    ler_meta, partes, recusa_do_backup_dir, sha, tags_da_vizinhanca, vault_de,
)

PASTA_BANCO = "11-BANCO-QUESTOES"
ARQ_RESUMO = "00-BANCO.md"
TIPO_BANCO = "banco-de-questoes"
EXTRATOR_VERSAO = 1
USOS = {
    "treino": "entra nos simulados",
    "medicao": "reservada à aferição (concurso-afere): fica fora dos simulados",
    "excluida": "fora dos simulados e da aferição",
}
SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2


class ErroSimula(ErroPlaneja):
    """Recusa com código estável, que vai para o JSON de saída — com os detalhes que a
    recusa tiver (as pendências da folha, por exemplo), para o agente mostrar."""

    def __init__(self, codigo: str, mensagem: str, **detalhes):
        super().__init__(codigo, mensagem)
        self.detalhes = detalhes

    def como_json(self) -> dict:
        return dict(super().como_json(), **self.detalhes)


# --------------------------------------------------------------------------- #
# caminhos
# --------------------------------------------------------------------------- #
def pasta_do_banco(concurso_dir: Path) -> Path:
    return concurso_dir / "_COMUM" / PASTA_BANCO


def rel(p: Path, concurso_dir: Path) -> str:
    return p.resolve().relative_to(concurso_dir.resolve()).as_posix()


def dentro(p: Path, pasta: Path) -> bool:
    try:
        p.resolve().relative_to(pasta.resolve())
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------- #
# banco
# --------------------------------------------------------------------------- #
def ler_banco(arquivo: Path) -> dict:
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErroSimula("banco_ilegivel", f"{arquivo.name}: {e}") from e
    if not isinstance(dados, dict) or dados.get("tipo") != TIPO_BANCO:
        raise ErroSimula("banco_ilegivel", f"{arquivo.name} não é um banco de questões")
    return dados


def bancos(concurso_dir: Path) -> list[tuple[Path, dict]]:
    """Os bancos do concurso, por nome de arquivo."""
    pasta = pasta_do_banco(concurso_dir)
    return [(j, ler_banco(j)) for j in sorted(pasta.glob("*.json"))] if pasta.is_dir() else []


def json_do_banco(dados: dict) -> str:
    return json.dumps(dados, ensure_ascii=False, indent=2) + "\n"


def sha_texto(*partes_do_texto: str) -> str:
    """Impressão digital de uma questão: o texto normalizado (espaço e caixa não contam),
    para achar a mesma questão em outra prova e para levar o vínculo numa reextração."""
    t = " ".join(partes_do_texto)
    t = re.sub(r"\s+", " ", t).strip().lower()
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# matéria e mapa
# --------------------------------------------------------------------------- #
def norm(s: str) -> str:
    return re.sub(r"\s+", " ", conteudo.slug(s).replace("-", " ")).strip()


def materias_por_nome(meta: dict) -> dict[str, str]:
    """Nome da matéria, normalizado → `materia_id`, da matriz da prova de cada cargo. Um
    nome que dois cargos ligam a ids diferentes fica de fora: casar seria chutar."""
    vistos: dict[str, set[str]] = {}
    for cargo in (meta.get("estrutura_prova_por_cargo") or {}).values():
        for m in (((cargo or {}).get("objetiva") or {}).get("materias") or []):
            if m.get("nome") and m.get("materia_id"):
                vistos.setdefault(norm(m["nome"]), set()).add(m["materia_id"])
    return {n: next(iter(ids)) for n, ids in vistos.items() if len(ids) == 1}


def cargos_da_materia(meta: dict, materia_id: str) -> list[str]:
    return [c for c, v in (meta.get("estrutura_prova_por_cargo") or {}).items()
            if any(m.get("materia_id") == materia_id
                   for m in (((v or {}).get("objetiva") or {}).get("materias") or []))]


def mapa_da_materia(concurso_dir: Path, meta: dict, materia_id: str) -> Path | None:
    """O mapa da matéria: no cargo que a tem na matriz e, depois, no `_COMUM` — a mesma
    busca do planejador (`conteudo.achar_mapa`)."""
    cargos = cargos_da_materia(meta, materia_id) or sorted(
        d.name for d in concurso_dir.iterdir() if d.is_dir() and not d.name.startswith((".", "_")))
    for cargo in cargos:
        mapa, _ = conteudo.achar_mapa(concurso_dir, cargo, materia_id)
        if mapa is not None:
            return mapa
    return None

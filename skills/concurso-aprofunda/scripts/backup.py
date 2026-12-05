#!/usr/bin/env python3
"""
backup.py — o nome do backup, num lugar só (skill concurso-aprofunda).

Não é executável. É o módulo que todo script desta skill importa antes de gravar
por cima de um arquivo do usuário.

Existe por um defeito repetido em cinco scripts: cada um montava o nome do backup
por conta própria (`X.md.bak`) e gravava **por cima do backup anterior**. O segundo
`--forcar` do `build_subject_md.py` trocava o resumo original — a única cópia —
pelo arcabouço que o primeiro `--forcar` tinha gerado. E como o nome é o mesmo
entre os scripts, um apagava o backup do outro: `--forcar` no arcabouço e depois
`aplicar_vinculos.py --aplicar` deixava no `.md.bak` a versão já regenerada.

A regra é uma só: **backup nunca apaga backup**. O nome é o primeiro livre —
`X.bak`, `X.2.bak`, `X.3.bak`… —, então o `X.bak` é sempre a cópia mais antiga (a
original) e o de número mais alto é a mais recente.

O sufixo final é sempre `.bak`, **nunca** `.md`: arquivo terminado em `.md` aparece
no Obsidian, entra no `glob("*.md")` de quem procura o arquivo principal do
aprofundamento (`x.bak.md` ordena ANTES de `x.md`) e é publicado pelo site, que
ignora backup pela extensão.
"""
from pathlib import Path


def caminho_de_backup(path: Path) -> Path:
    """Primeiro nome livre: X.bak, X.2.bak, X.3.bak… Backup nunca apaga backup — o
    segundo `--forcar` destruía a única cópia do baralho original."""
    cand = path.with_name(path.name + ".bak")
    n = 2
    while cand.exists():
        cand = path.with_name(f"{path.name}.{n}.bak")
        n += 1
    return cand


def guardar(path: Path) -> Path:
    """Copia `path`, byte a byte, para o primeiro nome livre. Devolve o backup."""
    bak = caminho_de_backup(path)
    bak.write_bytes(path.read_bytes())
    return bak

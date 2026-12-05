#!/usr/bin/env python3
"""
migrar_baralhos.py - Leva os baralhos já gravados no vault para o formato da 0.17.0.

Os `flashcards-*.md` gerados até a 0.16 têm três defeitos que o gerador novo não
conserta sozinho (ele não reescreve baralho existente):

  1. separador `??` (cartão + reverso) em vez de `?`  -> o baralho dobra;
  2. tag única `#flashcards` em todos os arquivos     -> um baralho só, misturando
     concursos e matérias;
  3. resposta cortada na linha em branco              -> o parágrafo seguinte fica
     fora do cartão ("bloco órfão").

A migração é TEXTUAL e mínima: troca as linhas `??` por `?`, troca a tag (no
frontmatter e no corpo) por `flashcards/<concurso>/<materia>` e, com
`--unir-orfaos`, cola o bloco órfão no cartão que o antecede. Nada mais é tocado —
comentários `<!--SR:…-->` do histórico de revisão ficam onde estão.

Uso:
    python migrar_baralhos.py --concurso-dir <vault>/.../BB_2027_PREVISTO            # simula
    python migrar_baralhos.py --concurso-dir <...> --aplicar [--unir-orfaos]

Sem `--aplicar` nada é gravado. Com ele, cada arquivo alterado ganha um backup
(`.bak`, `.2.bak`…). Idempotente: baralho já migrado sai em `ja_no_formato`.
Stdout: relatório JSON. Exit 0 sempre que a varredura termina; 1 se a pasta não
existe ou não tem baralho nenhum.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup import caminho_de_backup  # noqa: E402
from flashcards_gen import tag_do_baralho  # noqa: E402

_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_TAG_SOLTA = re.compile(r"^#flashcards(/[\w\-/]+)?\s*$")
_NAO_E_CARTAO = ("#", ">", "<!--", "|", "```", "~~~")


def _materia(fm: str) -> str:
    m = re.search(r'^materia:\s*"?(.*?)"?\s*$', fm, re.MULTILINE)
    return m.group(1).strip() if m else ""


def _trocar_tag_do_frontmatter(fm: str, tag: str) -> str:
    """`tags: [flashcards, x]` -> `tags: [<tag>, x]`. Só a forma em linha, que é a
    única que o gerador emite; lista em bloco fica como está e é reportada."""
    def troca(m: re.Match) -> str:
        itens = [t.strip() for t in m.group(1).split(",") if t.strip()]
        itens = [tag if re.fullmatch(r"flashcards(/[\w\-/]+)?", t) else t for t in itens]
        if tag not in itens:
            itens.insert(0, tag)
        return f"tags: [{', '.join(itens)}]"
    return re.sub(r"^tags:\s*\[(.*?)\]\s*$", troca, fm, count=1, flags=re.MULTILINE)


def blocos_orfaos(corpo: str) -> list[int]:
    """Índices dos blocos que são continuação de resposta cortada.

    Órfão = bloco de texto corrido, sem separador, que vem LOGO depois de um bloco
    de cartão. É o que sobra quando a resposta tinha uma linha em branco no meio.
    """
    blocos = re.split(r"\n[ \t]*\n", corpo)
    orfaos = []
    anterior_e_cartao = False
    for i, b in enumerate(blocos):
        linhas = [l for l in b.split("\n") if l.strip()]
        tem_sep = any(l.strip() in ("?", "??") for l in linhas[1:])
        uma_linha = any("::" in l for l in linhas)
        if tem_sep or uma_linha:
            anterior_e_cartao = True
            continue
        if (linhas and anterior_e_cartao
                and not linhas[0].lstrip().startswith(_NAO_E_CARTAO)):
            orfaos.append(i)
            continue                      # órfão seguido de órfão: mesma resposta
        anterior_e_cartao = False
    return orfaos


def migrar_texto(md: str, concurso: str, unir_orfaos: bool = False) -> tuple[str, dict]:
    """(texto migrado, o que mudou). Não grava nada."""
    info = {"separadores": 0, "orfaos": 0, "orfaos_unidos": 0, "avisos": []}
    m = _FM_RE.match(md)
    fm, corpo = (m.group(1), md[m.end():]) if m else ("", md)
    cabeca = md[:m.end()] if m else ""
    tag = tag_do_baralho(concurso, _materia(fm))
    if not _materia(fm):
        info["avisos"].append("sem `materia:` no frontmatter — baralho fica no nível do concurso")

    # 1. tag
    if m:
        fm_novo = _trocar_tag_do_frontmatter(fm, tag)
        if not re.search(r"^tags:\s*\[", fm, re.MULTILINE):
            info["avisos"].append("`tags:` não está na forma em linha — confira a tag à mão")
    else:
        fm_novo = fm
    linhas = corpo.split("\n")
    achou_tag = False
    for i, l in enumerate(linhas):
        if _TAG_SOLTA.match(l.strip()):
            achou_tag = True
            if l.strip() != f"#{tag}":
                linhas[i] = f"#{tag}"
    if not achou_tag:
        info["avisos"].append("sem linha `#flashcards` no corpo — confira o baralho à mão")
    # 2. separador
    for i, l in enumerate(linhas):
        if l.strip() == "??":
            linhas[i] = "?"
            info["separadores"] += 1
    corpo_novo = "\n".join(linhas)
    # 3. órfãos
    orfaos = blocos_orfaos(corpo_novo)
    info["orfaos"] = len(orfaos)
    if orfaos and unir_orfaos:
        partes = re.split(r"(\n[ \t]*\n)", corpo_novo)      # blocos e os brancos entre eles
        for i in orfaos:
            partes[2 * i - 1] = "\n"                        # cola no bloco anterior
        corpo_novo = "".join(partes)
        info["orfaos_unidos"] = len(orfaos)
    # só o miolo do frontmatter muda; delimitadores e brancos ficam como estavam
    novo = cabeca.replace(fm, fm_novo, 1) + corpo_novo
    info["baralho"] = "#" + tag
    return novo, info


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--concurso-dir", type=Path, required=True,
                    help="pasta do concurso no vault; o nome dela vira o nível do baralho")
    ap.add_argument("--aplicar", action="store_true", help="grava (com backup); sem isto, só simula")
    ap.add_argument("--unir-orfaos", action="store_true",
                    help="cola no cartão anterior o parágrafo que a linha em branco deixou de fora")
    args = ap.parse_args()

    if not args.concurso_dir.is_dir():
        sys.stderr.write(f"ERRO: {args.concurso_dir} não é uma pasta.\n")
        sys.exit(1)
    baralhos = sorted(args.concurso_dir.rglob("flashcards-*.md"))
    if not baralhos:
        sys.stderr.write(f"ERRO: nenhum flashcards-*.md em {args.concurso_dir}.\n")
        sys.exit(1)

    rel = {"concurso": args.concurso_dir.name, "aplicado": args.aplicar,
           "baralhos": len(baralhos), "migrados": [], "ja_no_formato": 0,
           "separadores_trocados": 0, "com_historico_sr": 0,
           "orfaos": {}, "avisos": {}, "backups": []}
    for p in baralhos:
        md = p.read_text(encoding="utf-8")
        novo, info = migrar_texto(md, args.concurso_dir.name, args.unir_orfaos)
        nome = str(p.relative_to(args.concurso_dir))
        if "<!--SR:" in md:
            rel["com_historico_sr"] += 1
        if info["orfaos"] and not info["orfaos_unidos"]:
            rel["orfaos"][nome] = info["orfaos"]
        if info["avisos"]:
            rel["avisos"][nome] = info["avisos"]
        if novo == md:
            rel["ja_no_formato"] += 1
            continue
        rel["separadores_trocados"] += info["separadores"]
        rel["migrados"].append(nome)
        if args.aplicar:
            bak = caminho_de_backup(p)
            bak.write_bytes(p.read_bytes())
            rel["backups"].append(str(bak.relative_to(args.concurso_dir)))
            p.write_text(novo, encoding="utf-8")
    rel["n_migrados"] = len(rel["migrados"])
    print(json.dumps(rel, indent=2, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()

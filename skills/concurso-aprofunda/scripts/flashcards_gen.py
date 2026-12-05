#!/usr/bin/env python3
"""
flashcards_gen.py - Geração NATIVA de flashcards por assunto (sem NotebookLM).

Recebe um JSON de cards (que o agente Claude produz a partir do resumo do assunto)
e emite:
  - flashcards-{slug}.md   -> formato do plugin Spaced Repetition do Obsidian
  - flashcards-{slug}.csv  -> importável no Anki (Front;Back;Tags)

Entrada JSON:
{
  "assunto": "Concordância verbal",
  "materia": "Língua Portuguesa",
  "cards": [
    {"front": "...", "back": "...", "tag": "regra"},
    ...
  ]
}

Uso:
    python flashcards_gen.py --cards cards.json --out-dir <pasta-do-aprofundamento> \
        --aprofundamento <id> --concurso <SLUG> [--formato obsidian,anki]
        [--acrescentar | --forcar] [--reverso]

O que o plugin faz com o arquivo (lido no código dele, v1.15.4 — não é suposição):
  - `?` sozinho numa linha separa pergunta e resposta de um cartão simples;
    `??` faz o cartão E o seu reverso (resposta -> pergunta). O gerador emitia `??`
    e cada baralho dobrava de tamanho: 2.836 cartões viravam 5.672 revisões.
  - LINHA EM BRANCO encerra o cartão. Resposta com parágrafo separado por linha em
    branco era cortada ali — o resto ficava fora do cartão.
  - `::` em qualquer linha vira cartão de uma linha só, mesmo dentro de uma
    resposta multi-linha.
  - O baralho é a primeira tag do arquivo que começa com `#flashcards`. Todos os
    arquivos levavam só `#flashcards`: um baralho único misturando concursos.
    Agora é `#flashcards/<concurso>/<materia>` (frontmatter e corpo iguais).
  - O histórico de revisão mora num comentário `<!--SR:…-->` que o plugin grava
    logo abaixo de cada cartão, NO MESMO .md. Regerar o arquivo apaga o histórico;
    por isso existe `--acrescentar`, que só anexa cartões novos ao fim.

O script valida os cards (não vazios, tamanho sensato) e recusa gerar cards
duplicados. Não inventa conteúdo — só formata o que recebe.
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path


def slug(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", texto).strip("-")


def validar_cards(cards: list[dict]) -> tuple[list[dict], list[str]]:
    validos, avisos = [], []
    vistos = set()
    for i, c in enumerate(cards):
        front = (c.get("front") or "").strip()
        back = (c.get("back") or "").strip()
        if not front or not back:
            avisos.append(f"card {i}: frente ou verso vazio — descartado")
            continue
        if len(front) > 300:
            avisos.append(f"card {i}: frente muito longa ({len(front)} chars) — revise")
        if re.search(r"\n[ \t]*\n", front) or re.search(r"\n[ \t]*\n", back):
            avisos.append(f"card {i}: linha em branco no texto — o plugin encerraria o "
                          f"cartão ali; os parágrafos foram unidos em linhas seguidas")
        chave = slug(front)
        if chave in vistos:
            avisos.append(f"card {i}: duplicado ('{front[:40]}...') — descartado")
            continue
        vistos.add(chave)
        validos.append({"front": front, "back": back, "tag": (c.get("tag") or "").strip()})
    return validos, avisos


def _tag_slug(texto: str) -> str:
    """Pedaço de tag do Obsidian: minúsculo, sem acento, `_` e `-` preservados."""
    nfkd = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9_]+", "-", texto).strip("-")


def tag_do_baralho(concurso: str = "", materia: str = "") -> str:
    """`flashcards/<concurso>/<materia>` — a hierarquia vira baralho e sub-baralho.

    Sem concurso e sem matéria, sobra `flashcards` (o baralho raiz), que é o
    comportamento antigo: quem chama sem contexto não ganha um nível inventado.
    """
    partes = ["flashcards"] + [t for t in (_tag_slug(concurso), _tag_slug(materia)) if t]
    return "/".join(partes)


def _texto_de_cartao(texto: str, multilinha: bool) -> str:
    """Deixa o texto no formato que o plugin lê inteiro.

    - linha em branco encerra o cartão no plugin: parágrafos viram linhas seguidas;
    - `::` vira cartão de uma linha só em qualquer lugar: ganha um espaço de
      largura zero no meio (invisível na leitura, quebra o separador).
    """
    linhas = [l.rstrip() for l in texto.replace("\r\n", "\n").split("\n")]
    linhas = [l for l in linhas if l.strip()]
    if not multilinha:
        linhas = [" ".join(l.strip() for l in linhas)]
    return "\n".join(l.replace("::", ":​:") for l in linhas)


def _bloco(c: dict, estilo: str, reverso: bool) -> list[str]:
    tag = f"  <!-- {c['tag']} -->" if c["tag"] else ""
    if estilo == "singleline":
        sep = ":::" if reverso else "::"
        front = _texto_de_cartao(c["front"], multilinha=False)
        back = _texto_de_cartao(c["back"], multilinha=False)
        return [f"{front}{sep}{back}{tag}", ""]
    # multi-linha: o separador PRECISA estar sozinho numa linha entre P e R
    return [_texto_de_cartao(c["front"], multilinha=True),
            "??" if reverso else "?",
            f"{_texto_de_cartao(c['back'], multilinha=True)}{tag}",
            ""]


def gerar_obsidian(cards: list[dict], assunto: str, materia: str, estilo: str = "multiline",
                   concurso: str = "", reverso: bool = False) -> str:
    """Gera flashcards no formato do plugin Spaced Repetition.

    estilo='multiline' (default): pergunta, depois '?' sozinho numa linha, depois
      resposta. É o formato mais legível para respostas longas.
    estilo='singleline': 'Pergunta::Resposta' numa linha só (mais compacto).
    reverso=True troca o separador por '??' / ':::' — o plugin passa a cobrar
      também resposta -> pergunta, e o baralho dobra. Só para vocabulário e pares.
    """
    tag = tag_do_baralho(concurso, materia)
    linhas = [
        "---",
        f'title: "Flashcards — {assunto}"',
        "tipo: flashcards",
        f'materia: "{materia}"',
        f"tags: [{tag}, concurso/aprofundamento]",
        "---",
        "",
        f"# Flashcards — {assunto}",
        "",
        "> Baralho do plugin **Spaced Repetition** do Obsidian.",
        "> Para revisar: instale o plugin, abra a paleta de comandos e rode",
        '> "Spaced Repetition: Review flashcards", ou clique no baralho na barra lateral.',
        "> O plugin grava o histórico de revisão aqui mesmo, num comentário abaixo de",
        "> cada cartão — não regenere este arquivo; acrescente cartões ao fim.",
        "",
        f"#{tag}",
        "",
    ]
    for c in cards:
        linhas.extend(_bloco(c, estilo, reverso))
    return "\n".join(linhas).strip() + "\n"


# --------------------------------------------------------------------------- #
# --acrescentar: somar cartões sem tocar no que já está no baralho
# --------------------------------------------------------------------------- #
_SEPARADORES = {"?", "??"}


def frentes_do_baralho(md: str) -> set[str]:
    """Chaves (slug da frente) dos cartões que o baralho já tem.

    Lê por blocos separados por linha em branco, como o plugin: num bloco com `?`
    ou `??` sozinho numa linha, a frente é o que vem antes dele.
    """
    corpo = re.sub(r"^---\s*\n.*?\n---\s*\n", "", md, count=1, flags=re.DOTALL)
    chaves = set()
    for bloco in re.split(r"\n[ \t]*\n", corpo):
        linhas = [l for l in bloco.split("\n") if l.strip()]
        sep = next((i for i, l in enumerate(linhas) if l.strip() in _SEPARADORES), None)
        if sep:
            frente = [l for l in linhas[:sep] if not re.fullmatch(r"#[\w/\-]+", l.strip())]
            if frente:
                chaves.add(slug("\n".join(frente)))
            continue
        for l in linhas:
            if l.lstrip().startswith((">", "#", "<!--")):
                continue
            for sepi in (":::", "::"):
                if sepi in l:
                    chaves.add(slug(l.split(sepi, 1)[0]))
                    break
    chaves.discard("")
    return chaves


def acrescentar_obsidian(existente: str, cards: list[dict], estilo: str,
                         reverso: bool) -> tuple[str, int]:
    """(texto novo, nº de cartões anexados). O que já existe não muda um byte."""
    ja = frentes_do_baralho(existente)
    novos = [c for c in cards if slug(c["front"]) not in ja]
    if not novos:
        return existente, 0
    linhas: list[str] = []
    for c in novos:
        linhas.extend(_bloco(c, estilo, reverso))
    return existente.rstrip("\n") + "\n\n" + "\n".join(linhas).strip() + "\n", len(novos)


def acrescentar_anki_csv(destino: Path, cards: list[dict], assunto: str) -> int:
    with destino.open(encoding="utf-8", newline="") as f:
        ja = {slug(l[0]) for l in csv.reader(f, delimiter=";") if l}
    novos = [c for c in cards if slug(c["front"]) not in ja]
    if novos:
        cru = destino.read_bytes()
        with destino.open("a", encoding="utf-8", newline="") as f:
            if cru and not cru.endswith(b"\n"):
                f.write("\r\n")
            w = csv.writer(f, delimiter=";")
            for c in novos:
                w.writerow([c["front"], c["back"], f"{slug(assunto)} {slug(c['tag'])}".strip()])
    return len(novos)


def caminho_de_backup(path: Path) -> Path:
    """Primeiro nome livre: X.bak, X.2.bak, X.3.bak… Backup nunca apaga backup — o
    segundo `--forcar` destruía a única cópia do baralho original."""
    cand = path.with_name(path.name + ".bak")
    n = 2
    while cand.exists():
        cand = path.with_name(f"{path.name}.{n}.bak")
        n += 1
    return cand


def gerar_anki_csv(cards: list[dict], destino: Path, assunto: str):
    with destino.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        for c in cards:
            tags = f"{slug(assunto)} {slug(c['tag'])}".strip()
            w.writerow([c["front"], c["back"], tags])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--formato", default="obsidian,anki")
    ap.add_argument("--estilo", default="multiline", choices=["multiline", "singleline"],
                    help="formato Obsidian: multiline (?? em linha própria) ou singleline (::)")
    ap.add_argument("--nome-base", default="",
                    help="nome-base dos arquivos, SEM o prefixo 'flashcards-' e sem "
                         "extensão. Deve ser o mesmo nome-base do .md do aprofundamento "
                         "(ex.: 'crase--detalhado--1f--f1-pestana'), senão o wikilink "
                         "gerado pelo build_subject_md.py não resolve e dois "
                         "aprofundamentos do mesmo assunto viram arquivos homônimos. "
                         "Padrão: slug do assunto (formato legado).")
    ap.add_argument("--aprofundamento", default="",
                    help="atalho para --nome-base: id do aprofundamento "
                         "(ex.: 'detalhado--pestana'); o nome-base vira "
                         "'{slug-assunto}--{id}[--{CONCURSO}]'.")
    ap.add_argument("--concurso", default="",
                    help="slug do concurso (ex.: SEDES_2026); entra no fim do "
                         "nome-base para o arquivo ser único no vault.")
    ap.add_argument("--reverso", action="store_true",
                    help="gera também o cartão reverso (resposta -> pergunta): '??' "
                         "ou ':::'. O baralho dobra; use só para pares e vocabulário.")
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument("--acrescentar", action="store_true",
                      help="baralho já existe: anexa ao fim só os cartões cuja frente "
                           "ainda não está lá. Não reescreve nada — o histórico de "
                           "revisão (comentários <!--SR:…-->) fica intacto. É o modo "
                           "para mescla e para somar cartões.")
    modo.add_argument("--forcar", action="store_true",
                      help="regerar por cima de um baralho já existente. Faz backup "
                           "(.bak, .2.bak…) antes. APAGA o histórico de revisão, que "
                           "o plugin grava dentro do próprio .md. Para somar cartões, "
                           "use --acrescentar.")
    args = ap.parse_args()

    spec = json.loads(args.cards.read_text(encoding="utf-8"))
    assunto = spec.get("assunto", "assunto")
    materia = spec.get("materia", "")
    cards_raw = spec.get("cards", [])

    cards, avisos = validar_cards(cards_raw)
    if not cards:
        sys.stderr.write("ERRO: nenhum card válido.\n")
        for a in avisos:
            sys.stderr.write(f"  - {a}\n")
        sys.exit(1)

    formatos = {f.strip() for f in args.formato.split(",")}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    # o nome-base precisa casar com o do .md do aprofundamento: o Obsidian resolve
    # wikilinks pelo NOME do arquivo, então dois aprofundamentos do mesmo assunto
    # não podem gerar 'flashcards-{assunto}.md' os dois.
    if args.nome_base:
        s = args.nome_base
    elif args.aprofundamento:
        s = f"{slug(assunto)}--{args.aprofundamento}"
        if args.concurso:
            s = f"{s}--{args.concurso}"
    else:
        s = slug(assunto)
    gerados = []
    ja_existiam = []
    acrescentados = {}
    backups = []

    # NÃO sobrescrever baralho já existente.
    #
    # O plugin Spaced Repetition grava o histórico de revisão DENTRO do .md, num
    # comentário `<!--SR:…-->` abaixo de cada cartão. Regerar por cima apaga
    # semanas de revisão — e o arquivo continua lá, com cara de intacto. Até a
    # 0.14 o `write_text` era incondicional; depois o script passou a recusar, mas
    # a única saída era `--forcar`, que perde o histórico do mesmo jeito. Somar
    # cartões é `--acrescentar`.
    def gravar(p: Path, escrever, acrescentar) -> None:
        if p.exists() and args.acrescentar:
            acrescentados[str(p)] = acrescentar(p)
            return
        if p.exists() and not args.forcar:
            ja_existiam.append(str(p))
            return
        if p.exists():
            bak = caminho_de_backup(p)
            bak.write_bytes(p.read_bytes())
            backups.append(str(bak))
        escrever(p)
        gerados.append(str(p))

    def _acrescentar_md(p: Path) -> int:
        novo, n = acrescentar_obsidian(p.read_text(encoding="utf-8"), cards,
                                       args.estilo, args.reverso)
        if n:
            p.write_text(novo, encoding="utf-8")
        return n

    if "obsidian" in formatos:
        gravar(args.out_dir / f"flashcards-{s}.md",
               lambda p: p.write_text(
                   gerar_obsidian(cards, assunto, materia, args.estilo,
                                  args.concurso, args.reverso),
                   encoding="utf-8"),
               _acrescentar_md)
    if "anki" in formatos:
        gravar(args.out_dir / f"flashcards-{s}.csv",
               lambda p: gerar_anki_csv(cards, p, assunto),
               lambda p: acrescentar_anki_csv(p, cards, assunto))

    for j in ja_existiam:
        sys.stderr.write(
            f"AVISO: {j} já existe — não regerado. Para somar cartões use "
            f"--acrescentar (preserva o histórico de revisão); --forcar regenera "
            f"com backup e APAGA o histórico.\n")
    if not args.concurso and "obsidian" in formatos:
        avisos.append("sem --concurso: o baralho ficou em "
                      f"#{tag_do_baralho('', materia)}, misturado com o mesmo "
                      "assunto de outros concursos")

    print(json.dumps({
        "assunto": assunto, "cards_validos": len(cards),
        "cards_descartados": len(cards_raw) - len(cards),
        "baralho": "#" + tag_do_baralho(args.concurso, materia),
        # `ja_existiam` vai no relatório, não só no stderr: quem consome este
        # script é o agente, que lê o JSON — baralho pulado que só aparecesse no
        # stderr seria trabalho silenciosamente não feito.
        "avisos": avisos, "gerados": gerados, "ja_existiam": ja_existiam,
        "acrescentados": acrescentados, "backups": backups,
    }, indent=2, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
versoes.py - A cadeia de versoes de um concurso: prevista -> oficial -> retificada.

Regra: a pasta de um concurso NUNCA e' renomeada. A versao e' METADADO do
`.meta.json`:

    versao           rotulo: "V1-PREVISTO", "V2-OFICIAL", "V3-RETIFICADO"...
    reconciliado_de  nome da pasta IRMA que esta versao substitui

A oficial nasce como `{ORGAO}_{ANO}` (igual a um concurso que ja' nasce oficial) e
declara de quem veio; a prevista fica onde esta', byte a byte. Renomear a pasta era
o desenho antigo e quebrava, de uma vez, todo link por caminho, a tag dos baralhos, o
`concurso:` de cada nota, o `nome_notebook` e o radar — sete lugares que carregam o
nome da pasta.

A versao VIVA e' a que nenhuma irma declara como antecessora. Ninguem infere isso
pelo sufixo do nome: validador, radar e site perguntam aqui.

Uso:
    python versoes.py <pasta-do-concurso> [--json]
"""
import argparse
import json
import re
import sys
from pathlib import Path

SUFIXO_RE = re.compile(r"_(?:V\d+-[A-Z]+|PREVISTO|OFICIAL)$")
ROTULO_RE = re.compile(r"^V(\d+)-([A-Z]+)$")


class ErroDeCadeia(Exception):
    """A cadeia nao e' uma linha: bifurca, fecha em ciclo ou aponta para o nada."""


def ler_meta(pasta: Path) -> dict:
    try:
        meta = json.loads((pasta / ".meta.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return meta if isinstance(meta, dict) else {}


def eh_prevista(pasta: Path, meta: dict | None = None) -> bool:
    meta = ler_meta(pasta) if meta is None else meta
    if meta.get("modo"):
        return str(meta["modo"]).lower() == "previsto"
    return pasta.name.upper().endswith(("_PREVISTO", "_V1-PREVISTO"))


def rotulo(pasta: Path, meta: dict | None = None) -> str:
    """O rotulo de versao. `versao` do meta manda; o sufixo do nome e' so' reserva
    para pasta antiga, e concurso que nasceu oficial e nunca foi reconciliado e'
    simplesmente "OFICIAL"."""
    meta = ler_meta(pasta) if meta is None else meta
    if meta.get("versao"):
        return str(meta["versao"])
    m = re.search(r"_(V\d+-[A-Z]+)$", pasta.name)
    if m:
        return m.group(1)
    return "V1-PREVISTO" if eh_prevista(pasta, meta) else "OFICIAL"


def proximo_rotulo(anterior: Path, meta: dict | None = None) -> str:
    """Prevista vira V2-OFICIAL; oficial vira a proxima RETIFICADO."""
    meta = ler_meta(anterior) if meta is None else meta
    if eh_prevista(anterior, meta):
        return "V2-OFICIAL"
    m = ROTULO_RE.match(rotulo(anterior, meta))
    return f"V{(int(m.group(1)) if m else 2) + 1}-RETIFICADO"


def irmas(pasta: Path) -> list[Path]:
    """As outras pastas de concurso ao lado desta (as que tem `.meta.json`)."""
    if not pasta.parent.is_dir():
        return []
    return sorted(p for p in pasta.parent.iterdir()
                  if p.is_dir() and p != pasta and not p.name.startswith(".")
                  and (p / ".meta.json").is_file())


def antecessora(pasta: Path, meta: dict | None = None) -> Path | None:
    """A pasta que esta versao substitui (`reconciliado_de`), ou None.

    Devolve o caminho mesmo que a pasta nao exista: quem pergunta decide se isso e'
    erro (o validador acusa; a cadeia para ali)."""
    meta = ler_meta(pasta) if meta is None else meta
    nome = meta.get("reconciliado_de")
    if not nome or not isinstance(nome, str) or "/" in nome or nome == pasta.name:
        return None
    return pasta.parent / nome


def sucessoras(pasta: Path) -> list[Path]:
    """As irmas que declaram esta pasta em `reconciliado_de`. Mais de uma = bifurcacao."""
    return [p for p in irmas(pasta) if ler_meta(p).get("reconciliado_de") == pasta.name]


def viva(pasta: Path) -> Path:
    """A ponta da cadeia a partir desta pasta: a versao que ninguem substituiu."""
    vistos = {pasta}
    atual = pasta
    while True:
        seg = sucessoras(atual)
        if not seg:
            return atual
        if len(seg) > 1:
            raise ErroDeCadeia(f"{atual.name} tem {len(seg)} sucessoras "
                               f"({', '.join(p.name for p in seg)}): a cadeia bifurca")
        if seg[0] in vistos:
            raise ErroDeCadeia(f"ciclo em `reconciliado_de` passando por {seg[0].name}")
        vistos.add(seg[0])
        atual = seg[0]


def cadeia(pasta: Path) -> list[Path]:
    """Da versao mais antiga ate' a viva, passando por esta pasta."""
    inicio, vistos = pasta, {pasta}
    while True:
        ant = antecessora(inicio)
        if ant is None or not ant.is_dir() or ant in vistos:
            break
        vistos.add(ant)
        inicio = ant
    linha, atual = [inicio], inicio
    fim = viva(inicio)
    while atual != fim:
        atual = sucessoras(atual)[0]
        linha.append(atual)
    return linha


def propor_nome(anterior: Path, meta_novo: dict | None = None) -> dict:
    """Nome proposto para a pasta da versao que substitui `anterior`.

    PROPOSTA, nao derivacao: sai do nome da pasta anterior sem o sufixo
    (`ANPD_2027_PREVISTO` -> `ANPD_2027`), porque e' o ano que o dono ja' escolheu.
    O ano do edital parseado pode ser outro (edital de dezembro, prova no ano
    seguinte) — isso vira aviso, e quem decide e' `--nome-novo`.
    """
    base = SUFIXO_RE.sub("", anterior.name)
    saida = {"nome": None, "motivo": "", "aviso": None}
    if base == anterior.name:
        saida["motivo"] = ("a pasta anterior nao tem sufixo de versao (ja' e' a oficial): "
                           "o nome da proxima nao se deduz — informe --nome-novo")
        return saida
    saida["nome"] = base
    saida["motivo"] = f"nome da pasta anterior ({anterior.name}) sem o sufixo de versao"
    sigla, ano = (meta_novo or {}).get("orgao_sigla"), (meta_novo or {}).get("ano")
    if sigla and ano:
        do_edital = f"{str(sigla).upper()}_{ano}"
        if do_edital != base:
            saida["aviso"] = (f"o edital diz {do_edital}; mantive {base}, que e' o nome que a "
                              "pasta anterior ja' usa — passe --nome-novo se quiser outro")
    return saida


def descrever(pasta: Path) -> dict:
    """Tudo o que a cadeia sabe sobre esta pasta, para `--json` e para os outros scripts."""
    meta = ler_meta(pasta)
    saida = {"pasta": pasta.name, "versao": rotulo(pasta, meta),
             "prevista": eh_prevista(pasta, meta), "reconciliado_de": None,
             "antecessora_existe": None, "substituida_por": [], "viva": None,
             "e_a_viva": None, "cadeia": [], "erro": None}
    ant = antecessora(pasta, meta)
    if ant is not None:
        saida["reconciliado_de"] = ant.name
        saida["antecessora_existe"] = ant.is_dir()
    saida["substituida_por"] = [p.name for p in sucessoras(pasta)]
    try:
        saida["viva"] = viva(pasta).name
        saida["e_a_viva"] = saida["viva"] == pasta.name
        saida["cadeia"] = [{"pasta": p.name, "versao": rotulo(p)} for p in cadeia(pasta)]
    except ErroDeCadeia as e:
        saida["erro"] = str(e)
    return saida


def main():
    ap = argparse.ArgumentParser(description="Cadeia de versoes de um concurso")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if not (args.pasta / ".meta.json").is_file():
        sys.stderr.write(f"ERRO: {args.pasta} nao tem .meta.json\n")
        sys.exit(3)
    d = descrever(args.pasta.resolve())
    if args.json:
        print(json.dumps(d, indent=2, ensure_ascii=False))
    else:
        print(f"{d['pasta']} — {d['versao']}")
        if d["erro"]:
            print(f"  ERRO: {d['erro']}")
        else:
            print("  cadeia: " + " -> ".join(f"{c['pasta']} ({c['versao']})" for c in d["cadeia"]))
            print(f"  viva: {d['viva']}" + ("" if d["e_a_viva"] else "  (esta pasta foi substituida)"))
    sys.exit(1 if d["erro"] else 0)


if __name__ == "__main__":
    main()

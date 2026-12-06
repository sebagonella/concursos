#!/usr/bin/env python3
"""radar_transportar.py — leva o radar de uma versão do concurso para a que a substitui.

Na reconciliação a pasta do concurso NÃO é renomeada: a versão oficial nasce ao lado
(`ANPD_2027`) e declara `reconciliado_de: ANPD_2027_PREVISTO` no `.meta.json`. O radar
fica onde estava — e continua rodando lá, porque é ele quem avisa do edital — até este
script levá-lo. O nome do concurso está DENTRO do radar (`concurso:` de cada nota, os
links da linha do tempo, o `radar.json`, o estado), então levar é copiar trocando o
identificador, não mover.

O que vai, de `<anterior>/_COMUM/09-RADAR/` para `<nova>/_COMUM/09-RADAR/`:

    itens/*.md            cópia, com o identificador e as tags do concurso trocados
    00-LINHA-DO-TEMPO.md  idem — é a memória do que já foi visto
    .radar-estado.json    `concurso` trocado; vistos, pendentes e erros por fonte seguem
    radar.json            `concurso` e `tags` trocados — POR ÚLTIMO: é ele que liga o
                          radar na pasta nova e faz a anterior passar a ser pulada

A pasta anterior não recebe uma escrita sequer (o hash do radar dela é conferido antes e
depois). O lote e o último resultado (`.radar-classificado.json`,
`.radar-ultimo-resultado.json`) não vão: são de uma execução, não do concurso.

Simulação por padrão; `--aplicar` grava. Destino que já existe e difere é CONFLITO e fica
como está; `--forcar` troca, guardando a versão da pasta nova no backup, FORA do vault.
Linha do tempo e estado da nova que já contêm tudo o que a anterior tinha contam como
feitos, mesmo que tenham crescido depois.

Saída: um JSON no stdout. Código 0 = feito (ou nada a fazer); 1 = o resultado não é o que
a simulação previu; 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from radar_comum import (                                   # noqa: E402
    ARQ_CONFIG, ARQ_ESTADO, ARQ_LINHA_DO_TEMPO, PASTA_ITENS, RE_MARCA_LINHA, RE_TAG, ErroRadar,
    carregar_config, gravar_atomico, pasta_radar, tags_da_nota, validar_config,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
RAIZ_PADRAO_DO_BACKUP = Path.home() / ".local" / "share" / "concursos" / "backup"
# tags que são da nota e não do concurso: não entram na troca nem na leitura da vizinhança
TAGS_QUE_NAO_SAO_DO_CONCURSO = ("concurso/radar", "concurso/reconciliacao")


def sha(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def hash_da_arvore(raiz: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(raiz.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(raiz)).encode() + b"\0" + sha(p).encode() + b"\n")
    return h.hexdigest()


def ler_meta(pasta: Path) -> dict:
    try:
        meta = json.loads((pasta / ".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def descende_de(nova: Path, anterior: Path) -> bool:
    """A `nova` substitui a `anterior`, direto ou por uma versão no meio?"""
    atual, vistos = nova, set()
    while atual.name not in vistos:
        vistos.add(atual.name)
        de = ler_meta(atual).get("reconciliado_de")
        if not isinstance(de, str) or not de:
            return False
        if de == anterior.name:
            return True
        atual = atual.parent / de
    return False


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


def tags_da_vizinhanca(nova: Path) -> dict:
    """As tags `concurso/…` que as notas da pasta nova já usam. As do radar têm de ser
    as mesmas das notas vizinhas — e quem sabe quais são é a pasta, não uma regra."""
    conta: Counter = Counter()
    lidos = 0
    for md in sorted(nova.rglob("*.md")):
        rel = md.relative_to(nova).parts
        if len(rel) > 3 or "09-RADAR" in rel or rel[-1].startswith("00-DIFF"):
            continue
        try:
            frente, _ = partes(md.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        lidos += 1
        for t in tags_do_frontmatter(frente):
            if t.startswith("concurso/") and t not in TAGS_QUE_NAO_SAO_DO_CONCURSO:
                conta[t] += 1
    return {"notas_lidas": lidos, "contagem": dict(conta.most_common())}


def trocar_tags(frente: str, velhas: list[str], novas: list[str]) -> str:
    """Troca, na lista `tags:` do frontmatter, as tags do concurso antigo pelas do novo:
    as novas entram no lugar da primeira velha, as outras velhas saem."""
    if not velhas or velhas == novas:
        return frente
    saida, entrou, na_lista = [], False, False
    for linha in frente.split("\n"):
        if re.match(r"^tags:[ \t]*$", linha):
            na_lista = True
            saida.append(linha)
            continue
        m = re.match(r"^([ \t]+-[ \t]+)(.*?)[ \t]*$", linha) if na_lista else None
        if m is None:
            na_lista = na_lista and not linha.strip()
            saida.append(linha)
            continue
        tag = m.group(2).strip("\"'")
        if tag not in velhas:
            if tag not in novas or not entrou:
                saida.append(linha)
            continue
        if not entrou:
            saida.extend(m.group(1) + t for t in novas)
            entrou = True
    return "\n".join(saida)


def trocar_identificador(texto: str, velho: str, novo: str) -> tuple[str, int]:
    """Troca o nome da pasta do concurso só onde ele é a palavra inteira."""
    padrao = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(velho) + r"(?![A-Za-z0-9_-])")
    return padrao.subn(novo, texto)


def nota_transportada(texto: str, velho: str, novo: str, tags_velhas, tags_novas) -> tuple[str, int]:
    frente, resto = partes(texto)
    frente = trocar_tags(frente, tags_velhas, tags_novas)
    return trocar_identificador(frente + resto, velho, novo)


# --------------------------------------------------------------------------- #
# plano
# --------------------------------------------------------------------------- #
def _op(arquivo: str, conteudo: str, destino: Path, forcar: bool, **extra) -> dict:
    op = {"arquivo": arquivo, "status": "A-FAZER", "motivo": "não existe na pasta nova",
          "_conteudo": conteudo, **extra}
    if destino.is_file():
        atual = destino.read_text(encoding="utf-8", errors="replace")
        if atual == conteudo:
            op.update(status="JA-OK", motivo="igual")
        elif forcar:
            op.update(motivo="difere do que já está na pasta nova — --forcar troca e guarda "
                             "o da nova no backup", troca=True)
        else:
            op.update(status="CONFLITO", motivo="já existe na pasta nova e é diferente: fica "
                                                "o da nova (--forcar troca, com backup)")
    return op


def planejar(anterior: Path, nova: Path, tags_novas: list[str], forcar: bool) -> list[dict]:
    r_ant, r_nova = pasta_radar(anterior), pasta_radar(nova)
    cfg_bruta = json.loads((r_ant / ARQ_CONFIG).read_text(encoding="utf-8"))
    cfg = carregar_config(anterior)
    tags_velhas = [t for t in tags_da_nota(cfg) if t.startswith("concurso/")
                   and t not in TAGS_QUE_NAO_SAO_DO_CONCURSO]
    velho, novo = anterior.name, nova.name
    ops: list[dict] = []

    for nota in sorted((r_ant / PASTA_ITENS).glob("*.md")) if (r_ant / PASTA_ITENS).is_dir() else []:
        texto, n = nota_transportada(nota.read_text(encoding="utf-8"), velho, novo,
                                     tags_velhas, tags_novas)
        ops.append(_op(f"{PASTA_ITENS}/{nota.name}", texto, r_nova / PASTA_ITENS / nota.name,
                       forcar, trocas=n))

    lt = r_ant / ARQ_LINHA_DO_TEMPO
    if lt.is_file():
        texto, n = nota_transportada(lt.read_text(encoding="utf-8"), velho, novo,
                                     tags_velhas, tags_novas)
        op = _op(ARQ_LINHA_DO_TEMPO, texto, r_nova / ARQ_LINHA_DO_TEMPO, forcar, trocas=n)
        destino = r_nova / ARQ_LINHA_DO_TEMPO
        if op["status"] != "JA-OK" and destino.is_file():
            # a linha do tempo só cresce pelo fim: se a da nova já tem todas as marcas
            # da anterior, o transporte foi feito e ela seguiu andando
            ja = set(RE_MARCA_LINHA.findall(destino.read_text(encoding="utf-8", errors="replace")))
            falta = set(RE_MARCA_LINHA.findall(texto)) - ja
            if not falta:
                op.update(status="JA-OK", motivo="a da pasta nova já tem todas as linhas "
                                                 "da anterior (e seguiu crescendo)")
                op.pop("troca", None)
            else:
                op["linhas_que_faltam_na_nova"] = len(falta)
        ops.append(op)

    est = r_ant / ARQ_ESTADO
    if est.is_file():
        try:
            estado = json.loads(est.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ErroRadar("estado_corrompido", f"{est.name} da pasta anterior: {e}") from e
        if not isinstance(estado, dict):
            raise ErroRadar("estado_corrompido", f"{est.name} da pasta anterior não é um objeto")
        estado["concurso"] = novo
        texto = json.dumps(estado, ensure_ascii=False, indent=2) + "\n"
        op = _op(ARQ_ESTADO, texto, r_nova / ARQ_ESTADO, forcar,
                 vistos=len(estado.get("vistos") or {}), pendentes=len(estado.get("pendentes") or {}))
        destino = r_nova / ARQ_ESTADO
        if op["status"] != "JA-OK" and destino.is_file():
            try:
                la = json.loads(destino.read_text(encoding="utf-8"))
            except ValueError:
                la = None
            if (isinstance(la, dict) and la.get("concurso") == novo
                    and set(estado.get("vistos") or {}) <= set(la.get("vistos") or {})):
                op.update(status="JA-OK", motivo="o estado da pasta nova já conhece tudo o que "
                                                 "a anterior tinha visto")
                op.pop("troca", None)
        ops.append(op)

    cfg_nova = dict(cfg_bruta)
    cfg_nova["concurso"] = novo
    cfg_nova["tags"] = list(tags_novas)   # sempre explícitas: as notas levadas já as usam
    validar_config(cfg_nova, novo)        # ErroRadar se a troca deixou a config inválida
    ops.append(_op(ARQ_CONFIG, json.dumps(cfg_nova, ensure_ascii=False, indent=2) + "\n",
                   r_nova / ARQ_CONFIG, forcar))
    return ops


def recusa_do_backup_dir(nova: Path, anterior: Path, backup_dir: Path) -> str:
    b = backup_dir.resolve()
    for c in (nova, anterior):
        if b == c or c in b.parents:
            return f"fica dentro da pasta do concurso ({c.name})"
        if b in c.parents:
            return f"é um ancestral da pasta do concurso ({c.name})"
    vault = next((a for a in (anterior, *anterior.parents) if (a / ".obsidian").is_dir()), None)
    if vault is not None and vault in b.parents:
        return "fica dentro do vault"
    if b.exists() and not b.is_dir():
        return "existe e não é uma pasta"
    return ""


def guardar(destino: Path, nova: Path, backup_dir: Path, manifesto: list[dict]) -> None:
    """Copia para o backup, fora do vault, o arquivo da pasta nova que vai ser trocado."""
    rel = destino.relative_to(nova)
    copia, n = backup_dir / rel, 1
    while copia.exists():
        n += 1
        copia = backup_dir / rel.with_name(f"{rel.name}.{n}")
    copia.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(destino, copia)
    if sha(copia) != sha(destino):
        raise ErroRadar("backup_nao_confere", str(rel))
    manifesto.append({"arquivo": str(rel), "backup": str(copia.relative_to(backup_dir)),
                      "sha256_antes": sha(destino), "bytes_antes": destino.stat().st_size})


def executar(ops: list[dict], anterior: Path, nova: Path, backup_dir: Path) -> list[dict]:
    r_nova, manifesto = pasta_radar(nova), []
    for op in ops:                        # o radar.json é o último da lista, de propósito
        if op["status"] != "A-FAZER":
            continue
        destino = (r_nova / op["arquivo"]).resolve()
        if destino == anterior or anterior in destino.parents or nova not in destino.parents:
            raise ErroRadar("destino_recusado", f"tentativa de escrever fora da pasta nova: {destino}")
        if destino.is_file():
            guardar(destino, nova, backup_dir, manifesto)
        gravar_atomico(destino, op["_conteudo"])
        shutil.copymode(pasta_radar(anterior) / op["arquivo"], destino)   # o temporário nasce 600
    if manifesto:
        arq = backup_dir / "manifesto.json"
        antigo = json.loads(arq.read_text(encoding="utf-8")) if arq.is_file() else []
        gravar_atomico(arq, json.dumps(antigo + manifesto, ensure_ascii=False, indent=1) + "\n")
    return manifesto


def publico(ops: list[dict]) -> list[dict]:
    return [{k: v for k, v in op.items() if not k.startswith("_")} for op in ops]


def contagem(ops: list[dict]) -> dict:
    return dict(sorted(Counter(op["status"] for op in ops).items()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Leva o radar para a versão que substitui o concurso.")
    ap.add_argument("--anterior", required=True, help="pasta da versão onde o radar está hoje")
    ap.add_argument("--nova", required=True, help="pasta da versão que a substitui")
    ap.add_argument("--tags", help="tags do concurso nas notas da pasta nova, separadas por "
                                   "vírgula (padrão: as que as notas dela já usam)")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem isto, só simula)")
    ap.add_argument("--forcar", action="store_true",
                    help="troca o que já existe e difere na pasta nova, com backup fora do vault")
    ap.add_argument("--backup-dir", help="onde guardar o que --forcar troca (fora do vault)")
    args = ap.parse_args(argv)

    anterior, nova = Path(args.anterior).expanduser(), Path(args.nova).expanduser()
    saida: dict = {"aplicado": False, "recusado": [], "avisos": []}

    def recusar(*motivos: str) -> int:
        saida["recusado"] = list(motivos)
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        for m in motivos:
            print(f"RECUSADO: {m}", file=sys.stderr)
        return SAIDA_RECUSADO

    for nome, pasta in (("--anterior", anterior), ("--nova", nova)):
        if not pasta.is_dir():
            return recusar(f"{nome} não é uma pasta: {pasta}")
    anterior, nova = anterior.resolve(), nova.resolve()
    saida.update(anterior=anterior.name, nova=nova.name)
    if anterior == nova:
        return recusar("--anterior e --nova são a mesma pasta")
    if anterior.parent != nova.parent:
        return recusar("as duas versões têm de ser pastas irmãs")
    if not (pasta_radar(anterior) / ARQ_CONFIG).is_file():
        return recusar(f"{anterior.name} não tem {ARQ_CONFIG}: não há radar para levar")
    if not descende_de(nova, anterior):
        return recusar(f"{nova.name} não declara `reconciliado_de: {anterior.name}` no .meta.json "
                       "(nem por uma versão no meio): rode antes a reconciliação da concurso-prep")

    try:
        cfg = carregar_config(anterior)
        tags_velhas = [t for t in tags_da_nota(cfg) if t.startswith("concurso/")
                       and t not in TAGS_QUE_NAO_SAO_DO_CONCURSO]
        viz = tags_da_vizinhanca(nova)
        if args.tags is not None:
            tags_novas = [t.strip() for t in args.tags.split(",") if t.strip()]
            ruins = [t for t in tags_novas if not RE_TAG.match(t)]
            if ruins or not tags_novas:
                return recusar(f"--tags inválidas: {ruins or 'lista vazia'}")
            origem = "informadas em --tags"
        elif viz["contagem"]:
            tags_novas = [next(iter(viz["contagem"]))]
            origem = f"a mais usada nas notas de {nova.name} ({viz['contagem'][tags_novas[0]]} nota(s))"
            if len(viz["contagem"]) > 1:
                saida["avisos"].append("as notas da pasta nova usam mais de uma tag de concurso "
                                       f"({viz['contagem']}): confira a escolhida ou passe --tags")
        elif cfg["tags"]:
            tags_novas = list(tags_velhas)
            origem = "as mesmas da anterior (nenhuma nota da pasta nova tem tag `concurso/…`)"
            saida["avisos"].append(f"mantive as tags da anterior ({', '.join(tags_velhas)}): a pasta "
                                   "nova não tem nota com tag de concurso — passe --tags se forem outras")
        else:
            tags_novas = ["concurso/" + nova.name.lower().replace("_", "-")]
            origem = "o padrão do radar, derivado do nome da pasta nova (a anterior também usava o padrão)"
        saida["tags"] = {"anterior": tags_velhas, "nova": tags_novas, "origem": origem}

        backup_dir = (Path(args.backup_dir).expanduser() if args.backup_dir else
                      RAIZ_PADRAO_DO_BACKUP / f"{date.today().isoformat()}-radar-transporte" / nova.name)
        problema = recusa_do_backup_dir(nova, anterior, backup_dir)
        if problema:
            return recusar(f"--backup-dir {problema}")

        antes = hash_da_arvore(pasta_radar(anterior))
        ops = planejar(anterior, nova, tags_novas, args.forcar)
        saida["contagem"] = {"antes": contagem(ops)}
        pend = next((op.get("pendentes") for op in ops if op["arquivo"] == ARQ_ESTADO), 0)
        if not (pasta_radar(anterior) / ARQ_ESTADO).is_file():
            saida["avisos"].append(f"a pasta anterior não tem {ARQ_ESTADO} nesta máquina: o que foi "
                                   "descartado por relevância baixa pode reaparecer — o estado é "
                                   "arquivo oculto e mora onde o job diário roda; rode o transporte lá")
        if pend:
            saida["avisos"].append(f"{pend} item(ns) ainda sem classificar seguem no estado: a "
                                   "próxima execução do radar na pasta nova os entrega")
        if args.aplicar and any(op["status"] == "A-FAZER" for op in ops):
            manifesto = executar(ops, anterior, nova, backup_dir.resolve())
            saida["aplicado"] = True
            if manifesto:
                saida["backup_dir"] = str(backup_dir).replace(str(Path.home()), "~")
            ops = planejar(anterior, nova, tags_novas, False)
            saida["contagem"]["depois"] = contagem(ops)
        saida["operacoes"] = publico(ops)
        depois = hash_da_arvore(pasta_radar(anterior))
        saida["anterior_intacta"] = antes == depois
        saida["radar_ativo_em"] = (nova.name if (pasta_radar(nova) / ARQ_CONFIG).is_file()
                                   else anterior.name)
    except ErroRadar as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO

    divergiu = []
    if not saida["anterior_intacta"]:
        divergiu.append("o radar da pasta anterior mudou durante o transporte (o job diário "
                        "rodou?): confira e rode de novo")
    if saida["aplicado"] and any(op["status"] == "A-FAZER" for op in ops):
        divergiu.append("ficou operação por fazer depois de aplicar")
    if divergiu:
        saida["divergiu"] = divergiu
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    conflitos = sum(1 for op in ops if op["status"] == "CONFLITO")
    if conflitos:
        print(f"AVISO: {conflitos} arquivo(s) em conflito ficaram como estão na pasta nova",
              file=sys.stderr)
    return SAIDA_DIVERGIU if divergiu else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

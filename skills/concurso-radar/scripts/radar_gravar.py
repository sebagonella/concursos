#!/usr/bin/env python3
"""radar_gravar.py — única porta de escrita do radar no vault. Determinístico, sem IA.

Recebe o lote que o agente classificou e a pasta do concurso; valida, cria as notas e
acrescenta as linhas. O agente nunca escreve `.md` à mão.

    radar_gravar.py --concurso-dir <pasta> --lote <classificado.json | ->  [--dry-run]
    radar_gravar.py --concurso-dir <pasta> --ultimo-resultado [--depois-de NS] [--linha-de-log]

Lote classificado — só o JULGAMENTO; os fatos vêm do que o coletor guardou:

    {"concurso": "ANPD_2027_PREVISTO",
     "itens": [{"id": "…16 hex…", "classe": "banca", "relevancia": "alta",
                "confirmado_em_fonte_oficial": true,
                "resumo": "até duas frases, com as suas palavras",
                "acao_sugerida": "opcional"}]}

Título, URL, data e fonte NÃO são lidos do lote do agente: saem do item pendente no
estado, pelo `id`. Um endereço retranscrito errado é link quebrado para sempre.

O que este script garante, e os testes cobram:

- esquema inválido falha alto e NADA é escrito (classe ou relevância fora da lista é
  erro, não palpite);
- nota que já existe não é sobrescrita: pula e reporta em `ja_existiam`;
- a linha do tempo só ganha linhas no fim; nenhum byte existente é tocado;
- relevância `baixa` não vira nota nem linha: fica só marcada como vista, e contada;
- o item só passa de pendente a visto DEPOIS que nota e linha estão no disco;
- nada é escrito fora de `{CONCURSO}/_COMUM/09-RADAR/`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from radar_coletar import marcar_vistos                     # noqa: E402
from radar_comum import (                                   # noqa: E402
    ARQ_LINHA_DO_TEMPO, ARQ_RESULTADO, CLASSES, CLASSES_CRITICAS, PASTA_ITENS, PASTA_RADAR,
    RE_ID_ITEM, RE_MARCA_LINHA, RELEVANCIAS, ErroRadar, agora, carregar_config,
    carregar_estado, data_local_de, gravar_json, normalizar, ordem_do_lote, pasta_radar,
    recusar_se_substituido, salvar_estado, slug_de, tags_da_nota, truncar,
)

TEMPLATES = Path(__file__).resolve().parents[1] / "assets" / "templates"

CHAVES_LOTE = {"concurso", "itens"}
CHAVES_JULGAMENTO = {"id", "classe", "relevancia", "confirmado_em_fonte_oficial",
                     "resumo", "acao_sugerida"}
# o agente pode devolver os fatos junto (eco do lote coletado); são aceitos e ignorados
CHAVES_ECO = {"fonte", "origem", "titulo", "url", "publicado_em", "resumo_fonte"}
RESUMO_MAX = 600
ACAO_MAX = 240
# trecho contíguo igual ao da fonte, a partir do qual o "resumo" é transcrição
COPIA_MAX = 80


# --------------------------------------------------------------------------- #
# texto que vai para o Markdown
# --------------------------------------------------------------------------- #
def sem_ligacao(texto: str) -> str:
    """Uma linha só, com colchete e chave trocados por parêntese. Vale também para o
    frontmatter: `[[x]]` é link no Obsidian até dentro de uma propriedade, e o validador
    da concurso-prep — que varre todo `.md` da pasta do concurso — acusa `[[x]]` sem
    destino como link quebrado e `{ALGO}` como placeholder esquecido."""
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", texto or "")
    t = re.sub(r"\s+", " ", t).strip()
    return t.translate(str.maketrans("[]{}", "()()"))


def md_seguro(texto: str) -> str:
    """Título e resumo vêm da internet ou de um modelo: no corpo de uma nota, além do
    que `sem_ligacao` trata, `#x` vira tag e `|` quebra o alias do wikilink."""
    t = (sem_ligacao(texto).replace("|", "/")
         .replace("<", "‹").replace(">", "›").replace("`", "'"))
    return re.sub(r"#(?=\S)", r"\\#", t)


def url_md(url: str) -> str:
    return (url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
               .replace("<", "%3C").replace(">", "%3E"))


def preencher(nome_tpl: str, valores: dict) -> str:
    """Uma passada só: valor que contenha `{OUTRA_CHAVE}` não é reinterpretado."""
    tpl = (TEMPLATES / nome_tpl).read_text(encoding="utf-8")
    return re.sub(r"\{([A-Z_]+)\}", lambda m: str(valores.get(m.group(1), m.group(0))), tpl)


def eh_critico(classe: str, relevancia: str) -> bool:
    return classe in CLASSES_CRITICAS and relevancia == "alta"


def selo(confirmado: bool) -> str:
    return "confirmado em fonte oficial" if confirmado else "não confirmado em fonte oficial"


# --------------------------------------------------------------------------- #
# validação
# --------------------------------------------------------------------------- #
def validar_lote(lote, cfg: dict, estado: dict) -> list[dict]:
    """Devolve os itens prontos para gravar (fatos do coletor + julgamento do agente)
    ou levanta `ErroRadar` com TODOS os problemas de uma vez."""
    problemas: list[str] = []
    if not isinstance(lote, dict):
        raise ErroRadar("lote_invalido", "o lote classificado tem de ser um objeto JSON")
    extras = {k for k in lote if not k.startswith("_")} - CHAVES_LOTE
    if extras:
        problemas.append(f"chave(s) desconhecida(s) no lote: {sorted(extras)}")
    if lote.get("concurso") != cfg["concurso"]:
        problemas.append(f"`concurso` do lote é {lote.get('concurso')!r}; a pasta é "
                         f"{cfg['concurso']!r}")
    itens = lote.get("itens")
    if not isinstance(itens, list):
        raise ErroRadar("lote_invalido", "`itens` tem de ser lista", problemas)

    prontos: list[dict] = []
    ids: set[str] = set()
    for n, it in enumerate(itens):
        rot = f"itens[{n}]"
        if not isinstance(it, dict):
            problemas.append(f"{rot}: tem de ser objeto")
            continue
        iid = it.get("id")
        if not isinstance(iid, str) or not RE_ID_ITEM.match(iid):
            problemas.append(f"{rot}: `id` ausente ou fora do formato (16 hex)")
            continue
        rot = f"item {iid}"
        if iid in ids:
            problemas.append(f"{rot}: repetido no lote")
            continue
        ids.add(iid)

        ext = set(it) - CHAVES_JULGAMENTO - CHAVES_ECO
        if ext:
            problemas.append(f"{rot}: chave(s) desconhecida(s) {sorted(ext)}")
        pend = estado["pendentes"].get(iid)
        if pend is None:
            motivo = ("já foi gravado ou confirmado — lote reenviado?" if iid in estado["vistos"]
                      else "o coletor não emitiu este id")
            problemas.append(f"{rot}: não está pendente ({motivo})")
            continue

        classe, rel = it.get("classe"), it.get("relevancia")
        if classe not in CLASSES:
            problemas.append(f"{rot}: `classe` {classe!r} fora de {list(CLASSES)}")
        if rel not in RELEVANCIAS:
            problemas.append(f"{rot}: `relevancia` {rel!r} fora de {list(RELEVANCIAS)}")
        conf = it.get("confirmado_em_fonte_oficial")
        if not isinstance(conf, bool):
            problemas.append(f"{rot}: `confirmado_em_fonte_oficial` tem de ser true ou false")
        elif conf and classe == "rumor":
            problemas.append(f"{rot}: `rumor` com `confirmado_em_fonte_oficial: true` se "
                             "contradiz — ou é confirmado, ou é rumor")

        resumo = it.get("resumo")
        if resumo is not None and not isinstance(resumo, str):
            problemas.append(f"{rot}: `resumo` tem de ser texto")
            resumo = ""
        resumo = re.sub(r"\s+", " ", resumo or "").strip()
        if rel in ("alta", "media") and not resumo:
            problemas.append(f"{rot}: relevância {rel} exige `resumo`")
        if len(resumo) > RESUMO_MAX:
            problemas.append(f"{rot}: `resumo` com {len(resumo)} caracteres (máx. {RESUMO_MAX}"
                             " — são até duas frases)")
        if resumo and pend.get("origem") == "imprensa":
            a, b = normalizar(resumo), normalizar(pend.get("resumo_fonte") or "")
            igual = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(
                0, len(a), 0, len(b)).size
            if igual >= COPIA_MAX:
                problemas.append(f"{rot}: `resumo` repete {igual} caracteres seguidos do trecho "
                                 "da fonte — escreva com as suas palavras, sem transcrever")

        acao = it.get("acao_sugerida")
        if acao is not None and not isinstance(acao, str):
            problemas.append(f"{rot}: `acao_sugerida` tem de ser texto")
            acao = ""
        acao = re.sub(r"\s+", " ", acao or "").strip()
        if len(acao) > ACAO_MAX:
            problemas.append(f"{rot}: `acao_sugerida` com {len(acao)} caracteres (máx. {ACAO_MAX})")

        prontos.append({**pend, "classe": classe, "relevancia": rel, "confirmado": conf,
                        "resumo": resumo, "acao_sugerida": acao})

    if problemas:
        raise ErroRadar("lote_invalido", f"{len(problemas)} problema(s); nada foi gravado",
                        problemas)
    return prontos


# --------------------------------------------------------------------------- #
# montagem
# --------------------------------------------------------------------------- #
def _dia_do_item(item: dict) -> tuple[str, bool]:
    """`(AAAA-MM-DD, veio_da_fonte)`. Sem data de publicação, vale a da coleta — e a
    linha diz isso, em vez de fingir que é a data do fato."""
    d = data_local_de(item.get("publicado_em"))
    if d:
        return d.isoformat(), True
    c = data_local_de(item.get("coletado_em"))
    return (c.isoformat() if c else agora().date().isoformat()), False


def ids_das_notas(pasta_itens: Path) -> dict[str, Path]:
    achados: dict[str, Path] = {}
    if not pasta_itens.is_dir():
        return achados
    for md in sorted(pasta_itens.glob("*.md")):
        try:
            cabeca = md.read_text(encoding="utf-8")[:4000]
        except OSError:
            continue
        m = re.search(r"^radar_id:\s*([0-9a-f]{16})\s*$", cabeca, re.M)
        if m:
            achados.setdefault(m.group(1), md)
    return achados


def nome_da_nota(item: dict, pasta_itens: Path) -> Path:
    dia, _ = _dia_do_item(item)
    slug = slug_de(item["titulo"]) or f"item-{item['id'][:8]}"
    alvo = pasta_itens / f"{dia}-{slug}.md"
    if alvo.exists():           # outra notícia com o mesmo título no mesmo dia
        alvo = pasta_itens / f"{dia}-{slug}-{item['id'][:6]}.md"
    return alvo


def texto_da_nota(item: dict, cfg: dict, quando: datetime) -> str:
    dia_pub = data_local_de(item.get("publicado_em"))
    dia_col = data_local_de(item.get("coletado_em")) or quando.date()
    acao = md_seguro(item["acao_sugerida"])
    return preencher("noticia.md.tpl", {
        "TITULO_YAML": json.dumps(sem_ligacao(item["titulo"]), ensure_ascii=False),
        "TITULO": md_seguro(item["titulo"]),
        "CONCURSO": cfg["concurso"],
        "CLASSE": item["classe"],
        "RELEVANCIA": item["relevancia"],
        "ORIGEM": item["origem"],
        "CONFIRMADO": "true" if item["confirmado"] else "false",
        "FONTE": item["fonte"],
        "URL_YAML": json.dumps(item["url"], ensure_ascii=False),
        "URL_MD": url_md(item["url"]),
        "PUBLICADO_EM": item.get("publicado_em") or "",
        "COLETADO_EM": item.get("coletado_em") or quando.isoformat(),
        "RADAR_ID": item["id"],
        "DATA": quando.date().isoformat(),
        "DATA_ATUALIZACAO": quando.strftime("%Y-%m-%d %H:%M"),
        "TAGS": "\n".join(f"  - {t}" for t in tags_da_nota(cfg, item["classe"])),
        "CALLOUT": "warning" if eh_critico(item["classe"], item["relevancia"]) else "info",
        "SELO": selo(item["confirmado"]),
        "PUBLICADO_LEGIVEL": dia_pub.strftime("%d/%m/%Y") if dia_pub
                             else "data não informada pela fonte",
        "COLETADO_LEGIVEL": dia_col.strftime("%d/%m/%Y"),
        "RESUMO": md_seguro(item["resumo"]),
        "BLOCO_ACAO": f"\n## Ação sugerida\n\n{acao}\n" if acao else "",
    })


def linha_do_item(item: dict, cfg: dict, nota: Path) -> str:
    dia, da_fonte = _dia_do_item(item)
    quando = dia if da_fonte else f"{dia} (data da coleta)"
    critico = "**[CRÍTICO]** " if eh_critico(item["classe"], item["relevancia"]) else ""
    alvo = f"{cfg['concurso']}/{PASTA_RADAR.as_posix()}/{PASTA_ITENS}/{nota.stem}"
    return (f"- {quando} · {critico}**{item['classe']}** · {item['relevancia']} · "
            f"{selo(item['confirmado'])} · [[{alvo}|{md_seguro(truncar(item['titulo'], 140))}]]"
            f" — {md_seguro(truncar(item['resumo'], 200))} · "
            f"[{item['fonte']}]({url_md(item['url'])}) <!-- radar:{item['id']} -->")


# --------------------------------------------------------------------------- #
# gravação
# --------------------------------------------------------------------------- #
def gravar(concurso_dir, lote, *, quando: datetime | None = None, dry_run: bool = False) -> dict:
    concurso_dir = Path(concurso_dir).expanduser()
    if not concurso_dir.is_dir():
        raise ErroRadar("concurso_inexistente", f"pasta do concurso não existe: {concurso_dir}")
    concurso_dir = concurso_dir.resolve()
    cfg = carregar_config(concurso_dir)
    recusar_se_substituido(concurso_dir)
    estado = carregar_estado(concurso_dir, cfg["concurso"])
    quando = quando or agora()
    itens = sorted(validar_lote(lote, cfg, estado), key=ordem_do_lote)

    base = pasta_radar(concurso_dir)
    pasta_itens = base / PASTA_ITENS
    linha_tempo = base / ARQ_LINHA_DO_TEMPO
    existentes = ids_das_notas(pasta_itens)
    texto_lt = linha_tempo.read_text(encoding="utf-8") if linha_tempo.is_file() else None
    marcas = set(RE_MARCA_LINHA.findall(texto_lt or ""))

    def rel(p: Path) -> str:
        return p.relative_to(concurso_dir).as_posix()

    notas_criadas: list[str] = []
    ja_existiam: list[str] = []
    criticos: list[dict] = []
    linhas: list[str] = []
    destino: dict[str, str] = {}
    descartados = 0

    for item in itens:
        iid = item["id"]
        if item["relevancia"] == "baixa":
            descartados += 1
            destino[iid] = "descartado-baixa"
            continue
        destino[iid] = "nota"
        if iid in existentes:               # já gravada (job que morreu depois de escrever)
            nota = existentes[iid]
            ja_existiam.append(rel(nota))
        else:
            nota = nome_da_nota(item, pasta_itens)
            if nota.exists():
                # o nome com sufixo também está tomado: não é desta execução, não se toca
                ja_existiam.append(rel(nota))
            else:
                if not dry_run:
                    pasta_itens.mkdir(parents=True, exist_ok=True)
                    with open(nota, "x", encoding="utf-8") as f:   # "x": nunca por cima
                        f.write(texto_da_nota(item, cfg, quando))
                existentes[iid] = nota
                notas_criadas.append(rel(nota))
        if iid not in marcas:
            linhas.append(linha_do_item(item, cfg, nota))
            marcas.add(iid)
        if eh_critico(item["classe"], item["relevancia"]):
            criticos.append({"id": iid, "classe": item["classe"], "titulo": item["titulo"],
                             "url": item["url"], "confirmado_em_fonte_oficial": item["confirmado"],
                             "acao_sugerida": item["acao_sugerida"], "nota": rel(nota)})

    if linhas and not dry_run:
        if texto_lt is None:
            cabeca = preencher("linha-do-tempo.md.tpl", {
                "CONCURSO": cfg["concurso"], "DATA": quando.date().isoformat(),
                "DATA_ATUALIZACAO": quando.strftime("%Y-%m-%d %H:%M"),
                "TAGS": "\n".join(f"  - {t}" for t in tags_da_nota(cfg)),
            })
            with open(linha_tempo, "x", encoding="utf-8") as f:
                f.write(cabeca + "\n".join(linhas) + "\n")
        else:
            # modo "a": o que o usuário escreveu acima fica byte a byte como estava
            with open(linha_tempo, "a", encoding="utf-8") as f:
                f.write(("" if texto_lt.endswith("\n") or not texto_lt else "\n")
                        + "\n".join(linhas) + "\n")

    if not dry_run:
        # só agora, com nota e linha no disco, o item deixa de ser pendente
        marcar_vistos(estado, itens, destino, quando.isoformat())
        salvar_estado(concurso_dir, estado)
    restantes = len(estado["pendentes"]) - (len(itens) if dry_run else 0)

    resultado = {
        "concurso": cfg["concurso"], "gravado_em": quando.isoformat(), "dry_run": dry_run,
        "notas_criadas": notas_criadas, "ja_existiam": ja_existiam,
        "linhas_acrescentadas": len(linhas), "descartados_baixa": descartados,
        "criticos": criticos, "pendentes_restantes": max(0, restantes),
    }
    if not dry_run:
        gravar_json(base / ARQ_RESULTADO, resultado)
    return resultado


# --------------------------------------------------------------------------- #
# o que o job lê depois que o agente termina
# --------------------------------------------------------------------------- #
def ultimo_resultado(concurso_dir, depois_de_ns: int | None = None) -> dict:
    arq = pasta_radar(Path(concurso_dir)) / ARQ_RESULTADO
    if not arq.is_file():
        raise ErroRadar("sem_resultado", "o gravador ainda não rodou neste concurso")
    if depois_de_ns is not None and arq.stat().st_mtime_ns < depois_de_ns:
        raise ErroRadar("resultado_antigo",
                        "o gravador não rodou nesta execução — o agente terminou sem gravar")
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErroRadar("resultado_ilegivel", str(e)) from e


def linha_de_log(resultado: dict) -> str:
    """A linha do Log do Dia para os eventos críticos; vazia quando não há nenhum. O
    título vem da internet e vai parar num argumento de linha de comando e numa nota:
    sai sem quebra de linha, colchete ou barra vertical."""
    partes = []
    for c in resultado.get("criticos") or []:
        txt = f"{c.get('classe')}: {md_seguro(truncar(c.get('titulo') or '', 140))}"
        if not c.get("confirmado_em_fonte_oficial"):
            txt += " (não confirmado em fonte oficial)"
        if c.get("acao_sugerida"):
            txt += f" — ação sugerida: {md_seguro(truncar(c['acao_sugerida'], 160))}"
        partes.append(txt)
    if not partes:
        return ""
    return truncar(f"Radar {resultado.get('concurso')} — EVENTO CRÍTICO: " + "; ".join(partes), 700)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gravador determinístico da concurso-radar.")
    ap.add_argument("--concurso-dir", required=True, help="pasta do concurso no vault")
    ap.add_argument("--lote", metavar="ARQUIVO", help="lote classificado (JSON); `-` lê do stdin")
    ap.add_argument("--dry-run", action="store_true", help="valida e mostra, sem escrever")
    ap.add_argument("--ultimo-resultado", action="store_true",
                    help="imprime o resultado da última gravação")
    ap.add_argument("--depois-de", type=int, metavar="NS",
                    help="com --ultimo-resultado: falha se ele for anterior a este instante (ns)")
    ap.add_argument("--linha-de-log", action="store_true",
                    help="com --ultimo-resultado: só a linha dos eventos críticos")
    args = ap.parse_args(argv)
    try:
        if args.ultimo_resultado:
            res = ultimo_resultado(args.concurso_dir, args.depois_de)
            if args.linha_de_log:
                linha = linha_de_log(res)
                if linha:
                    print(linha)
            else:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if not args.lote:
            ap.error("informe --lote <arquivo|-> ou --ultimo-resultado")
        try:
            bruto = sys.stdin.read() if args.lote == "-" else \
                Path(args.lote).expanduser().read_text(encoding="utf-8")
            lote = json.loads(bruto)
        except (OSError, ValueError) as e:
            raise ErroRadar("lote_ilegivel", f"{args.lote}: {e}") from e
        saida = gravar(args.concurso_dir, lote, dry_run=args.dry_run)
    except ErroRadar as e:
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        for p in e.problemas:
            print(f"  - {p}", file=sys.stderr)
        return 3 if e.codigo in ("sem_resultado", "resultado_antigo") else 2
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

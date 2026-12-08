#!/usr/bin/env python3
"""painel.py — o painel de estudo de UMA pessoa: `{CARGO}/10-ESTUDO/{PESSOA}/00-PAINEL.md`.

O painel é DERIVADO: tudo nele sai dos planos da pessoa (o que foi planejado e o que foi
marcado ou dado como feito no check-in, pelo id — progresso.py), dos check-ins (o tempo
declarado), do perfil (o nível) e da matriz da prova. Ninguém precisa escrever nele, e ele
é refeito a cada plano. Mostra:

    tempo        por período: declarado no check-in, planejado e feito
    por matéria  pontos na prova, nível declarado, sessões feitas, unidades estudadas,
                 revisões feitas e a data do último estudo
    simulados    a nota de cada simulado corrigido (concurso-simula), o acerto por matéria
                 somado, os tópicos que mais erraram, as causas que a pessoa anotou, e o
                 que foi planejado e feito
    discursiva   tema e situação de cada uma
    lacunas      matéria sem nenhuma sessão feita, o que ficou sem marcar no plano mais
                 recente, revisões não feitas, simulado montado e não corrigido, erro sem
                 causa anotada

Derivado não quer dizer descartável: o hash do corpo vai no frontmatter. Painel editado à
mão (o hash não confere) é `CONFLITO` e não é tocado; `--forcar` refaz com backup fora do
vault. Painel igual ao que sairia é `IGUAL`.

Ao lado, `00-PAINEL.json`: os mesmos números em dado, para a automação (a página de
estudo da `concurso-publica`). O que a automação consome é contrato, não prosa — e o
"feito" de um item é uma união (caixa marcada, `feitos::` do check-in, simulado
corrigido) que só esta skill sabe calcular; refazê-la no site, pelas caixas, daria zero
para sempre a quem responde por mensagem. O JSON acompanha a nota: é gravado quando ela
é, ou quando ela já está igual e o JSON não; com a nota em `CONFLITO`, nenhum dos dois.

Uso:
    python painel.py <{CARGO}/10-ESTUDO/{PESSOA}> [--aplicar] [--forcar] [--hoje D]

Grava `00-PAINEL.md` e `00-PAINEL.json`.

Código 0 = feito (ou nada a fazer); 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import checkin as ck                                        # noqa: E402
import conteudo                                             # noqa: E402
import fase as fs                                           # noqa: E402
import perfil as pf                                         # noqa: E402
import progresso                                            # noqa: E402
import simulados as sm                                      # noqa: E402
from planeja_comum import (                                 # noqa: E402
    ARQ_PERFIL, PASTA_ESTUDO, ErroPlaneja, backup_dir_padrao, caminho_legivel, gravar_atomico,
    guardar_backup, ler_meta, nome_do_cargo, partes, recusa_do_backup_dir, tags_do_frontmatter,
)

SAIDA_OK, SAIDA_RECUSADO = 0, 2
ARQ_PAINEL = "00-PAINEL.md"
ARQ_PAINEL_JSON = "00-PAINEL.json"
TIPO_DADOS = "painel-de-estudo-dados"
DADOS_VERSAO = 2
TIPO_NOTA = "painel-de-estudo"
RE_SHA = re.compile(r"^conteudo_sha256:\s*([0-9a-f]{64})\s*$", re.M)
TOPICOS_NO_PAINEL = 10


def fmt_min(m: int) -> str:
    h, r = divmod(int(m), 60)
    if not h:
        return f"{r} min"
    return f"{h} h" + (f" {r:02d}" if r else "")


def fmt_num(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def _dm(iso: str) -> str:
    return f"{date.fromisoformat(iso):%d/%m}"


def _pct(a: int, b: int) -> str:
    return f"{round(100 * a / b)}%" if b else "—"


def _sha_corpo(corpo: str) -> str:
    return hashlib.sha256(corpo.encode("utf-8")).hexdigest()


def _situacao(it: dict, hoje: date, feminino: bool = False) -> str:
    o = "a" if feminino else "o"
    if it["feito"]:
        return f"feit{o} em {it['feito_em']:%d/%m}"
    return f"agendad{o}" if date.fromisoformat(it["data"]) >= hoje else f"não feit{o}"


def _declarado(pessoa_dir: Path, concurso_dir: Path, cargo: str, pessoa: str, versao: str,
               plano: str) -> dict[str, int] | None:
    """O tempo que a pessoa disse ter em cada dia, no check-in do período."""
    base = pessoa_dir if versao == concurso_dir.name \
        else concurso_dir.parent / versao / cargo / PASTA_ESTUDO / pessoa
    md = base / ck.PASTA_CHECKINS / f"{plano}.md"
    try:
        dias = ck.ler(md.read_text(encoding="utf-8"))["dias"]
    except OSError:
        return None
    return {d: int(v.get("minutos") or 0) for d, v in dias.items()}


def _por_dia(its: list[dict], declarado: dict[str, int] | None) -> list[dict]:
    """Planejado e feito de cada dia, com o declarado do check-in. O feito conta no dia
    para o qual o item foi planejado: o check-in por mensagem diz o que foi feito, não
    quando, e é o planejado × feito do mesmo dia que o gráfico compara."""
    datas = sorted(set(declarado or {}) | {it["data"] for it in its})
    return [{"data": d,
             "declarado_min": None if declarado is None else declarado.get(d, 0),
             "planejado_min": sum(int(it.get("minutos") or 0) for it in its if it["data"] == d),
             "feito_min": sum(int(it.get("minutos") or 0) for it in its
                              if it["data"] == d and it["feito"])}
            for d in datas]


# --------------------------------------------------------------------------- #
# cálculo
# --------------------------------------------------------------------------- #
def montar(pessoa_dir: Path, hoje: date) -> dict:
    concurso_dir, cargo, pessoa = ck.validar_pessoa_dir(pessoa_dir)
    meta = ler_meta(concurso_dir)
    texto_pf = (pessoa_dir / ARQ_PERFIL).read_text(encoding="utf-8")
    perfil = pf.ler(texto_pf)
    hist, avisos = progresso.historico_da_cadeia(pessoa_dir)
    matriz = conteudo.matriz_do_cargo(meta, cargo)
    materias = (matriz or {}).get("materias") or []
    uns, av = conteudo.unidades(concurso_dir, cargo, materias) if materias else ({}, [])
    avisos += av

    # tempo, por plano
    periodos: list[dict] = []
    for chave in dict.fromkeys((it["versao"], it["plano"]) for it in hist):
        its = [it for it in hist if (it["versao"], it["plano"]) == chave]
        decl = _declarado(pessoa_dir, concurso_dir, cargo, pessoa, *chave)
        periodos.append({
            "versao": chave[0], "plano": chave[1],
            "declarado": None if decl is None else sum(decl.values()),
            "por_dia": _por_dia(its, decl),
            "planejado": sum(int(it.get("minutos") or 0) for it in its),
            "feito": sum(int(it.get("minutos") or 0) for it in its if it["feito"]),
            "itens": len(its), "itens_feitos": sum(1 for it in its if it["feito"]),
            "feitos": [it["id"] for it in its if it["feito"]],
            "fim": max(it["data"] for it in its)})
    periodos.sort(key=lambda p: p["plano"])

    # por matéria, na língua do conteúdo de hoje (as mesmas regras do planejar.py)
    chaves = {u["chave"] for d in uns.values() for u in d["unidades"]}
    traduzido, sumidas = progresso.traduzir_para_o_conteudo(hist, chaves) if materias else (hist, [])
    avisos += progresso.aviso_de_sumidas(sumidas)
    por_materia = []
    for m in materias:
        mid = m["materia_id"]
        estudos = [it for it in traduzido if it.get("tipo") == "estudo"
                   and it.get("materia_id") == mid and it["feito"]]
        revisoes = [it for it in hist if it.get("tipo") == "revisao"
                    and it.get("materia_id") == mid and it["feito"]]
        unidades = (uns.get(mid) or {}).get("unidades", [])
        estudadas = {it.get("unidade") for it in estudos}
        por_materia.append({
            "materia_id": mid, "materia": m.get("nome") or mid,
            "pontos": round(float(m["questoes"]) * float(m["valor_questao"]), 2),
            "nivel": (perfil["materias"].get(mid) or {}).get("nivel"),
            # a sessão conta como foi feita: o tópico desdobrado foi UMA sessão
            "sessoes_feitas": sum(1 for it in hist if it.get("tipo") == "estudo"
                                  and it.get("materia_id") == mid and it["feito"]),
            "revisoes_feitas": len(revisoes),
            "unidades_estudadas": sum(1 for u in unidades if u["chave"] in estudadas),
            "unidades": len(unidades),
            "ultimo_estudo": max((it["feito_em"] for it in estudos), default=None)})

    simulados = [it for it in hist if it.get("tipo") == "simulado"]
    discursivas = [it for it in hist if it.get("tipo") == "discursiva"]
    sims = sm.da_cadeia(pessoa_dir)
    desempenho = desempenho_nos_simulados(concurso_dir, sims)

    lacunas: list[str] = []
    if hist:
        sem = [m["materia"] for m in por_materia if not m["sessoes_feitas"]]
        if sem:
            lacunas.append("matérias da prova sem nenhuma sessão de estudo feita: "
                           + ", ".join(sem))
        ult = periodos[-1]
        em_curso = date.fromisoformat(ult["fim"]) >= hoje
        p_ini, p_fim = ult["plano"].split("--")
        txt = (f"plano mais recente ({_dm(p_ini)} a {_dm(p_fim)}): {ult['itens_feitos']} de "
               f"{ult['itens']} itens feitos")
        if not em_curso and ult["itens_feitos"] < ult["itens"]:
            txt += " — o que ficou sem marcar volta no próximo plano, de onde parou"
        elif em_curso:
            txt += " (em curso)"
        lacunas.append(txt)
        rev_nao = [it for it in hist if it.get("tipo") == "revisao" and not it["feito"]
                   and date.fromisoformat(it["data"]) < hoje]
        if rev_nao:
            lacunas.append(f"{len(rev_nao)} revisão(ões) planejada(s) e não feita(s): a atrasada "
                           "é absorvida pela etapa seguinte, nunca acumula")
    for x in sims:
        if x["resultado"] is None:
            quando = f" em {x['criado_em']:%d/%m}" if x["criado_em"] else ""
            lacunas.append(f"{x['id']} montado{quando} e ainda não corrigido (concurso-simula)")
            continue
        if x["sem_causa"]:
            lacunas.append(f"{x['id']}: {len(x['sem_causa'])} erro(s) ou branco(s) sem a causa anotada "
                           "no resultado — é ela que diz se o remédio é estudar, ler ou treinar prova")
        for c in x["causas_invalidas"]:
            lacunas.append(f"{x['id']}, questão {c['questao']}: \"{c['texto']}\" não é uma das causas "
                           f"({', '.join(sm.CAUSAS)})")

    comeco = min([date.fromisoformat(it["data"]) for it in hist] + [hoje])
    fase, avisos_fase = fs.fase_do_periodo(meta, comeco, hoje, hoje)
    frente_pf, _ = partes(texto_pf)
    return {"concurso_dir": concurso_dir, "cargo": cargo, "pessoa": pessoa, "meta": meta,
            "hoje": hoje, "matriz": matriz, "periodos": periodos, "por_materia": por_materia,
            "simulados": simulados, "sims": sims, "desempenho": desempenho,
            "discursivas": discursivas, "lacunas": lacunas,
            "fase": fase, "avisos": avisos + avisos_fase, "tags": tags_do_frontmatter(frente_pf)}


def desempenho_nos_simulados(concurso_dir: Path, sims: list[dict]) -> dict:
    """O que os resultados dizem, somados: por matéria, por tópico e as causas."""
    corrigidos = [x for x in sims if x["resultado"]]
    materias: dict[str, dict] = {}
    topicos: dict[tuple, dict] = {}
    causas = {c: 0 for c in sm.CAUSAS}
    sem_causa = 0
    cabecalhos: dict[str, dict] = {}
    for x in corrigidos:
        r = x["resultado"]
        for m in r.get("materias") or []:
            mid = m.get("materia_id")
            conta = int(m.get("acertos") or 0) + int(m.get("erros") or 0) + int(m.get("brancos") or 0)
            agg = materias.setdefault(mid, {"materia_id": mid, "materia": m.get("nome") or mid,
                                            "questoes": 0, "acertos": 0, "ultimo": None})
            agg["questoes"] += conta
            agg["acertos"] += int(m.get("acertos") or 0)
            agg["ultimo"] = m.get("percentual")
        for t in r.get("topicos") or []:
            if not t.get("topico_id"):
                continue
            chave = (t.get("materia_id"), t["topico_id"])
            agg = topicos.setdefault(chave, {k: t.get(k) for k in ("materia_id", "materia", "topico_id",
                                                                    "titulo", "numero", "mapa")}
                                     | {"questoes": 0, "erros": 0, "brancos": 0, "simulados": []})
            agg["questoes"] += int(t.get("questoes") or 0)
            agg["erros"] += int(t.get("erros") or 0)
            agg["brancos"] += int(t.get("brancos") or 0)
            if (t.get("erros") or t.get("brancos")) and x["id"] not in agg["simulados"]:
                agg["simulados"].append(x["id"])
        for c in x["causas"].values():
            causas[c] += 1
        sem_causa += len(x["sem_causa"])         # a inválida já está aqui: não tem causa válida
    a_rever = sorted((t for t in topicos.values() if t["erros"] + t["brancos"]),
                     key=lambda t: (-(t["erros"] + t["brancos"]), str(t["materia"]), t["numero"] or 999))
    for t in a_rever[:TOPICOS_NO_PAINEL]:
        mapa = t.get("mapa")
        if mapa and mapa not in cabecalhos:
            md = concurso_dir / mapa
            cabecalhos[mapa] = ({x["id"]: x["cabecalho"] for x in conteudo.topicos_do_mapa(md)}
                                if md.is_file() else {})
        t["cabecalho"] = (cabecalhos.get(mapa) or {}).get(t["topico_id"]) if mapa else None
    return {"corrigidos": len(corrigidos), "materias": list(materias.values()),
            "topicos": a_rever[:TOPICOS_NO_PAINEL], "topicos_a_rever": len(a_rever),
            "causas": causas, "sem_causa": sem_causa}


# --------------------------------------------------------------------------- #
# texto
# --------------------------------------------------------------------------- #
def _prova(meta: dict, hoje: date, fase: dict | None) -> str:
    d = fs.data_da_prova(meta)
    if d is None:
        return "sem data de prova" + (" (concurso previsto)" if meta.get("modo") == "previsto"
                                      else "")
    txt = f"prova em {d:%d/%m/%Y} (faltam {(d - hoje).days} dias)"
    if fase:
        txt += f" · fase {fase['numero']} de {fase['de']}: {fase['nome']}"
    return txt


def corpo_md(p: dict) -> str:
    hoje = p["hoje"]
    orgao = p["meta"].get("orgao_sigla") or p["concurso_dir"].name
    out = [f"# Painel de estudo — {p['pessoa']}", "",
           f"> {orgao} · {nome_do_cargo(p['meta'], p['cargo'])} · "
           f"{_prova(p['meta'], hoje, p['fase'])} · atualizado em {hoje:%d/%m/%Y}", "",
           "Gerado pelo `painel.py` a partir dos planos e dos check-ins, a cada plano novo. Não "
           "edite: o que for escrito aqui à mão faz o próximo painel parar e pedir confirmação.",
           ""]
    if not p["periodos"]:
        out += ["Ainda não há plano: o painel se enche a partir do primeiro.", ""]
    out += ["## Tempo", ""]
    if p["periodos"]:
        out += ["| Período | Declarado no check-in | Planejado | Feito | Feito do planejado |",
                "|---|---|---|---|---|"]
        t_dec = t_pla = t_fei = 0
        for per in p["periodos"]:
            ini, fim = per["plano"].split("--")
            rot = f"{_dm(ini)} a {_dm(fim)}"
            if per["versao"] != p["concurso_dir"].name:
                rot += f" ({per['versao']})"
            dec = per["declarado"]
            t_dec += dec or 0
            t_pla += per["planejado"]
            t_fei += per["feito"]
            out.append(f"| {rot} | {fmt_min(dec) if dec is not None else '—'} | "
                       f"{fmt_min(per['planejado'])} | {fmt_min(per['feito'])} | "
                       f"{_pct(per['feito'], per['planejado'])} |")
        out += [f"| **Total** | {fmt_min(t_dec)} | {fmt_min(t_pla)} | {fmt_min(t_fei)} | "
                f"{_pct(t_fei, t_pla)} |", ""]
    else:
        out += ["Nenhum período planejado.", ""]
    out += ["## Por matéria", ""]
    if p["matriz"] is None:
        out += ["Sem a matriz da prova do cargo no `.meta.json`: grave com a concurso-prep "
                "(`matriz_prova.py`).", ""]
    else:
        out += ["| Matéria | Pontos na prova | Nível declarado | Sessões feitas | Unidades estudadas "
                "| Revisões feitas | Último estudo |", "|---|---|---|---|---|---|---|"]
        for m in p["por_materia"]:
            nivel = "—" if m["nivel"] is None else str(m["nivel"])
            ult = f"{m['ultimo_estudo']:%d/%m}" if m["ultimo_estudo"] else "—"
            out.append(f"| {m['materia']} | {fmt_num(m['pontos'])} | {nivel} | "
                       f"{m['sessoes_feitas']} | {m['unidades_estudadas']} de {m['unidades']} | "
                       f"{m['revisoes_feitas']} | {ult} |")
        out.append("")
    out += ["## Simulados", ""]
    out += _simulados_md(p)
    if p["simulados"]:
        out += ["### Nos planos", "", "| Planejado para | Simulado | Situação |", "|---|---|---|"]
        for it in p["simulados"]:
            qual = it.get("simulado") or it.get("prova") or "a montar"
            out.append(f"| {_dm(it['data'])} | {qual} | {_situacao(it, hoje)} |")
        out.append("")
    elif not p["sims"]:
        out += ["Nenhum simulado planejado ainda.", ""]
    out += ["## Discursiva", ""]
    if p["discursivas"]:
        out += ["| Planejada para | Tema | Situação |", "|---|---|---|"]
        for it in p["discursivas"]:
            out.append(f"| {_dm(it['data'])} | {it.get('tema') or '—'} | {_situacao(it, hoje, True)} |")
        out.append("")
    else:
        out += ["Nenhuma discursiva planejada ainda.", ""]
    if p["lacunas"]:
        out += ["## Lacunas", ""] + [f"- {l}" for l in p["lacunas"]] + [""]
    return "\n".join(out).rstrip("\n") + "\n"


def _sim_nao(r: dict) -> str:
    v = r.get("passaria")
    txt = "—" if v is None else ("sim" if v else "não")
    return txt + (" (indicativo)" if v is not None and r.get("indicativo") else "")


def _simulados_md(p: dict) -> list[str]:
    sims, d = p["sims"], p["desempenho"]
    if not sims:
        return []
    c = p["concurso_dir"]
    out = ["| Simulado | Feito em | Questões | Nota | Passaria | Erros e brancos | Sem causa |",
           "|---|---|---|---|---|---|---|"]
    for x in sims:
        rot = x["id"] + (" (parcial)" if x["escopo"] == "parcial" else "")
        if x["versao"] != c.name:
            rot += f" ({x['versao']})"
        r = x["resultado"]
        if r is None:
            out.append(f"| {rot} | — | {x['questoes']} | ainda não corrigido | — | — | — |")
            continue
        t = r.get("total") or {}
        pct = f" ({fmt_num(t['percentual'])}%)" if t.get("percentual") is not None else ""
        feito = f"{x['feito_em']:%d/%m}" if x["feito_em"] else "—"
        out.append(f"| {rot} | {feito} | {t.get('questoes', x['questoes'])} | "
                   f"{fmt_num(t.get('pontos', 0))} de {fmt_num(t.get('maximo', 0))}{pct} | {_sim_nao(r)} | "
                   f"{int(t.get('erros') or 0) + int(t.get('brancos') or 0)} | "
                   f"{len(x['sem_causa'])} |")
    out.append("")
    if not d["corrigidos"]:
        return out
    out += ["### Por matéria, nos simulados", "", "| Matéria | Questões | Acertos | No último |",
            "|---|---|---|---|"]
    for m in d["materias"]:
        ult = f"{fmt_num(m['ultimo'])}%" if m["ultimo"] is not None else "—"
        out.append(f"| {m['materia']} | {m['questoes']} | {m['acertos']} ({_pct(m['acertos'], m['questoes'])}) "
                   f"| {ult} |")
    out.append("")
    if d["topicos"]:
        mais = d["topicos_a_rever"] - len(d["topicos"])
        out += ["### Tópicos a rever", "",
                "Os tópicos do mapa com mais erros e brancos nos simulados"
                + (f" (os {len(d['topicos'])} primeiros de {d['topicos_a_rever']})" if mais > 0 else "")
                + ".", "", "| Matéria | Tópico | Erros e brancos | Questões | Em |", "|---|---|---|---|---|"]
        for t in d["topicos"]:
            rot = f"{t['numero']}. {t['titulo']}"
            if t.get("mapa") and (c / t["mapa"]).is_file():
                # dentro de tabela, a barra do rótulo vai escapada: crua, o Obsidian a toma
                # por divisória de coluna e a linha sai com uma coluna a mais
                rot = conteudo.wikilink(c / t["mapa"], c, rot, t.get("cabecalho") or "").replace("|", "\\|")
            out.append(f"| {t['materia']} | {rot} | {t['erros'] + t['brancos']} | {t['questoes']} | "
                       f"{', '.join(t['simulados'])} |")
        out.append("")
    cs = d["causas"]
    total = sum(cs.values()) + d["sem_causa"]
    if total:
        out += ["### Causas dos erros", "",
                " · ".join(f"{k}: {v}" for k, v in cs.items()) + f" · sem causa: {d['sem_causa']}", "",
                "Conteúdo pede estudo do tópico; interpretação, ler o enunciado com mais cuidado; "
                "distração e tempo, treino de prova.", ""]
    return out


def nota(p: dict) -> str:
    corpo = corpo_md(p)
    frente = ["---", f"tipo: {TIPO_NOTA}", f"pessoa: {p['pessoa']}",
              f"concurso: {p['concurso_dir'].name}", f"cargo: {p['cargo']}",
              f"data: {p['hoje'].isoformat()}", "gerado_por: painel.py",
              f"conteudo_sha256: {_sha_corpo(corpo)}", "tags:",
              *[f"  - {t}" for t in p["tags"]], "---", "", ""]
    return "\n".join(frente) + corpo


def _simulado_em_dado(x: dict) -> dict:
    r = x["resultado"]
    tot = r.get("total") or {}
    causas = {c: 0 for c in sm.CAUSAS}
    for c in x["causas"].values():
        causas[c] += 1
    return {"id": x["id"], "versao": x["versao"], "escopo": r.get("escopo"),
            "indicativo": bool(r.get("indicativo")),
            "feito_em": x["feito_em"].isoformat() if x["feito_em"] else None,
            "total": {k: tot.get(k) for k in ("questoes", "acertos", "erros", "brancos",
                                              "pontos", "maximo", "percentual")},
            "passaria": r.get("passaria"),
            "materias": [{"materia_id": m.get("materia_id"), "materia": m.get("nome"),
                          "questoes": m.get("questoes"), "acertos": m.get("acertos"),
                          "percentual": m.get("percentual")} for m in r.get("materias") or []],
            "causas": causas, "sem_causa": len(x["sem_causa"])}


def dados(p: dict) -> dict:
    """Os números do painel, em dado: o contrato que a página de estudo do site lê. Só o
    que a nota já mostra — nada do perfil além do nível que ela também traz."""
    def _iso(d):
        return d.isoformat() if d else None
    return {
        "tipo": TIPO_DADOS, "versao": DADOS_VERSAO, "gerado_por": "painel.py",
        "pessoa": p["pessoa"], "concurso": p["concurso_dir"].name, "cargo": p["cargo"],
        "data": p["hoje"].isoformat(),
        "periodos": [{"plano": per["plano"], "versao": per["versao"],
                      "inicio": per["plano"].split("--")[0], "fim": per["plano"].split("--")[1],
                      "declarado_min": per["declarado"], "planejado_min": per["planejado"],
                      "feito_min": per["feito"], "itens": per["itens"],
                      "itens_feitos": per["itens_feitos"], "feitos": per["feitos"],
                      "por_dia": per["por_dia"]}
                     for per in p["periodos"]],
        # só os corrigidos, do mais antigo ao mais novo: é a evolução que o site desenha
        "simulados": [_simulado_em_dado(x) for x in p["sims"] if x["resultado"]],
        "por_materia": None if p["matriz"] is None else [
            {"materia_id": m["materia_id"], "materia": m["materia"], "pontos": m["pontos"],
             "nivel": m["nivel"], "unidades": m["unidades"],
             "unidades_estudadas": m["unidades_estudadas"],
             "sessoes_feitas": m["sessoes_feitas"], "revisoes_feitas": m["revisoes_feitas"],
             "ultimo_estudo": _iso(m["ultimo_estudo"])}
            for m in p["por_materia"]],
    }


def editado_a_mao(texto: str) -> bool:
    frente, corpo = partes(texto)
    m = RE_SHA.search(frente)
    corpo = corpo[1:] if corpo.startswith("\n") else corpo
    return not m or m.group(1) != _sha_corpo(corpo)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pessoa_dir", help="{CARGO}/10-ESTUDO/{PESSOA}")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true",
                    help="refaz o painel editado à mão (backup fora do vault)")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-painel-de-estudo")
    ap.add_argument("--hoje", help="data do painel (padrão: hoje)")
    a = ap.parse_args(argv)
    pessoa_dir = Path(a.pessoa_dir).expanduser().resolve()
    saida: dict = {"aplicado": False}
    try:
        try:
            hoje = date.fromisoformat(a.hoje) if a.hoje else date.today()
        except ValueError as e:
            raise ErroPlaneja("data_invalida", str(e)) from e
        p = montar(pessoa_dir, hoje)
        destino = pessoa_dir / ARQ_PAINEL
        conteudo_novo = nota(p)
        saida.update({"pessoa": p["pessoa"], "concurso": p["concurso_dir"].name,
                      "cargo": p["cargo"], "painel": caminho_legivel(destino)})
        if not destino.exists():
            saida["status"] = "CRIAR"
        else:
            atual = destino.read_text(encoding="utf-8")
            if atual == conteudo_novo:
                saida["status"] = "IGUAL"
            elif editado_a_mao(atual) and not a.forcar:
                saida["status"] = "CONFLITO"
                saida["motivo"] = ("o painel foi editado à mão (o hash do corpo não confere): "
                                   "nada foi tocado — --forcar refaz, com backup")
            else:
                saida["status"] = "ATUALIZAR"
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("painel-de-estudo"))
        precisa_backup = destino.exists() and saida["status"] == "ATUALIZAR" \
            and editado_a_mao(destino.read_text(encoding="utf-8"))
        if precisa_backup and (problema := recusa_do_backup_dir(p["concurso_dir"], backup_dir)):
            raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
        destino_json = pessoa_dir / ARQ_PAINEL_JSON
        json_novo = json.dumps(dados(p), ensure_ascii=False, indent=2) + "\n"
        try:
            json_atual = destino_json.read_text(encoding="utf-8")
        except OSError:
            json_atual = None
        if saida["status"] == "CONFLITO":
            saida["status_json"] = "PULADO"      # acompanha a nota, que não foi tocada
        elif json_atual == json_novo:
            saida["status_json"] = "IGUAL"
        else:
            saida["status_json"] = "CRIAR" if json_atual is None else "ATUALIZAR"
        if a.aplicar and saida["status"] in ("CRIAR", "ATUALIZAR"):
            if precisa_backup:
                b = guardar_backup(destino, p["concurso_dir"].parent, backup_dir.resolve())
                saida["backup"] = caminho_legivel(Path(b["backup"]))
            gravar_atomico(destino, conteudo_novo)
            saida["aplicado"] = True
        if a.aplicar and saida["status_json"] in ("CRIAR", "ATUALIZAR"):
            gravar_atomico(destino_json, json_novo)
            saida["aplicado_json"] = True
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    saida.update({"periodos": len(p["periodos"]), "lacunas": p["lacunas"], "fase": p["fase"],
                  "avisos": p["avisos"]})
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

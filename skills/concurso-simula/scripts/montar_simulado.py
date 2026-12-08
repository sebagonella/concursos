#!/usr/bin/env python3
"""montar_simulado.py — um simulado para UMA pessoa, montado do banco de questões.

Grava em `{CARGO}/10-ESTUDO/{PESSOA}/simulados/SIM-NN/`:

    caderno.md              as questões, por bloco e matéria, com o texto-base junto — SEM gabarito
    folha-de-respostas.md   uma linha `NN::` por questão, para a pessoa preencher
    simulado.json           que questão do banco é cada número, a semente e o tempo — sem gabarito
    recortes/               a imagem da prova original das questões que o leitor não garante

De onde vêm as questões:
- só das provas com `uso: treino` no banco, nunca da anulada, da que ficou sem matéria nem
  da que ficou sem resposta (o corretor não teria como corrigi-la);
- quantas de cada matéria, da matriz da prova do cargo (`estrutura_prova_por_cargo`), na
  ordem dela; `--materia` monta só algumas, `--questoes` troca a quantidade de cada uma;
- nenhuma que a pessoa já viu: as dos simulados dela (nesta versão do concurso e nas
  anteriores) e as das provas anteriores que ela fez inteiras pelo plano de estudo;
- texto-base inteiro: as questões de um mesmo texto entram juntas, até onde a conta deixa.

Falta de questão não se completa com nada: a matéria sai com menos, o JSON e o caderno
avisam, e o simulado fica `incompleto`. O gabarito fica no banco, onde o corretor o lê:
nada na pasta da pessoa entrega a resposta.

A questão que o leitor marcou para conferência (figura, tabela, fórmula achatada) entra
como recorte da página original (`recorte.py`); sem o poppler, ou com o PDF trocado desde
a extração, entra o texto com o aviso e a página da prova.

A mesma entrada dá o mesmo simulado: a semente padrão sai do concurso, do cargo, da pessoa
e do número do simulado, então a simulação e o `--aplicar` montam o mesmo caderno. Nada é
sobrescrito: cada simulado é uma pasta nova, gravada de uma vez.

Saída: JSON no stdout. Código 0 = feito (ou simulado); 1 = o resultado não é o que a
simulação previu; 2 = recusado, nada gravado.

Uso:
    python montar_simulado.py --concurso-dir <CONCURSO> --cargo <CARGO> --pessoa <PESSOA>
        [--materia ID ...] [--questoes N] [--semente N] [--data AAAA-MM-DD] [--aplicar]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import recorte                                              # noqa: E402
from simula_comum import (                                  # noqa: E402
    SAIDA_DIVERGIU, SAIDA_OK, SAIDA_RECUSADO, ErroSimula, bancos, conteudo, ler_meta, rel,
    tags_da_vizinhanca,
)
from planeja_comum import (                                 # noqa: E402  (planeja)
    ARQ_PERFIL_CARGO, PASTA_ESTUDO, duracao_da_prova, nome_do_cargo, pasta_da_inscricao,
    pasta_da_pessoa, substituido_por,
)
import progresso                                            # noqa: E402  (planeja)

PASTA_SIMULADOS = "simulados"
PASTA_RECORTES = "recortes"
ARQ_CADERNO, ARQ_FOLHA, ARQ_SIMULADO = "caderno.md", "folha-de-respostas.md", "simulado.json"
TIPO_SIMULADO = "simulado"
RE_SIM = re.compile(r"^SIM-(\d{2,})$")
TAG_AREA, TAG_ESTUDO = "area/carreira", "concurso/estudo"


# --------------------------------------------------------------------------- #
# o que a pessoa já viu
# --------------------------------------------------------------------------- #
def pastas_da_cadeia(concurso_dir: Path, cargo: str, pessoa: str) -> list[Path]:
    """A pasta da pessoa nesta versão do concurso e nas anteriores (`reconciliado_de`) —
    a mesma cadeia do histórico do planejador."""
    cadeia, vistos = [concurso_dir], {concurso_dir.name}
    anterior = ler_meta(concurso_dir).get("reconciliado_de")
    while isinstance(anterior, str) and anterior and anterior not in vistos:
        vistos.add(anterior)
        cadeia.append(concurso_dir.parent / anterior)
        anterior = ler_meta(concurso_dir.parent / anterior).get("reconciliado_de")
    return [c / cargo / PASTA_ESTUDO / pessoa for c in cadeia]


def simulados_da_pessoa(pessoa_dir: Path) -> list[tuple[Path, dict]]:
    pasta = pessoa_dir / PASTA_SIMULADOS
    saida = []
    for d in sorted(pasta.iterdir()) if pasta.is_dir() else []:
        if not (d.is_dir() and RE_SIM.match(d.name)):
            continue
        try:
            dados = json.loads((d / ARQ_SIMULADO).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = None
        saida.append((d, dados if isinstance(dados, dict) else {}))
    return saida


def ja_vistas(concurso_dir: Path, cargo: str, pessoa: str) -> dict:
    ids, shas, provas, avisos, sims = set(), set(), set(), [], []
    for d in pastas_da_cadeia(concurso_dir, cargo, pessoa):
        for pasta, dados in simulados_da_pessoa(d):
            sims.append(pasta)
            if not dados.get("questoes"):
                avisos.append(f"{rel(pasta, concurso_dir.parent)}: sem {ARQ_SIMULADO} legível — "
                              "as questões dele não podem ser evitadas")
            for q in dados.get("questoes") or []:
                ids.add(q.get("id"))
                if q.get("sha256"):
                    shas.add(q["sha256"])
    # os planos moram na pasta da pessoa; todo simulado feito conta, de qualquer versão
    pessoa_dir = pasta_da_pessoa(concurso_dir.parent, pessoa)
    itens, _ = progresso.historico(pessoa_dir) if pessoa_dir.is_dir() else ([], [])
    for it in itens:
        if it.get("tipo") == "simulado" and it.get("feito") and it.get("prova"):
            provas.add(it["prova"])
    return {"ids": ids, "shas": shas, "provas": provas, "simulados": sims, "avisos": avisos}


def proximo_id(pessoa_dir: Path) -> str:
    usados = [int(m.group(1)) for d, _ in simulados_da_pessoa(pessoa_dir)
              if (m := RE_SIM.match(d.name))]
    pasta = pessoa_dir / PASTA_SIMULADOS
    if pasta.is_dir():      # uma pasta SIM-NN sem simulado.json também ocupa o número
        usados += [int(m.group(1)) for d in pasta.iterdir() if (m := RE_SIM.match(d.name))]
    return f"SIM-{max(usados, default=0) + 1:02d}"


# --------------------------------------------------------------------------- #
# o banco
# --------------------------------------------------------------------------- #
def candidatas(concurso_dir: Path) -> tuple[list[dict], dict, list[str]]:
    """As questões de treino que podem entrar num simulado, e os textos-base delas."""
    qs, textos, avisos = [], {}, []
    for arq, b in bancos(concurso_dir):
        if b.get("uso") != "treino":
            continue
        for t in b.get("textos") or []:
            textos[(arq.stem, t.get("id"))] = t
        for q in b.get("questoes") or []:
            if q.get("anulada") or not q.get("materia_id") or not q.get("gabarito"):
                continue        # sem resposta no banco, o corretor não teria como corrigir
            qs.append(dict(q, _banco=arq.stem, _prova=b.get("prova") or {}))
    return qs, textos, avisos


def sortear(pool: list[dict], n: int, rng: random.Random) -> list[dict]:
    """`n` questões do pool, com as de um mesmo texto-base juntas. Os grupos inteiros
    entram primeiro, em ordem sorteada; se a conta não fechar com grupos inteiros, o que
    falta sai do começo dos grupos que sobraram."""
    grupos: dict[tuple, list[dict]] = {}
    for q in sorted(pool, key=lambda q: (q["_banco"], q["numero"])):
        chave = (q["_banco"], q["texto"]) if q.get("texto") else (q["_banco"], f"#{q['numero']}")
        grupos.setdefault(chave, []).append(q)
    ordem = list(grupos.values())
    rng.shuffle(ordem)
    escolhidas: list[dict] = []
    for g in ordem:
        if len(escolhidas) + len(g) <= n:
            escolhidas += g
    ids = {q["id"] for q in escolhidas}
    for g in ordem:
        falta = n - len(escolhidas)
        if falta <= 0:
            break
        resto = [q for q in g if q["id"] not in ids]
        escolhidas += resto[:falta]
        ids |= {q["id"] for q in resto[:falta]}
    return sorted(escolhidas, key=lambda q: (q["_banco"], q["numero"]))


# --------------------------------------------------------------------------- #
# montagem (sem escrever nada)
# --------------------------------------------------------------------------- #
def montar(concurso_dir: Path, cargo: str, pessoa: str, materias: list[str] | None = None,
           questoes: int | None = None, semente: int | None = None) -> dict:
    meta = ler_meta(concurso_dir)
    if not meta:
        raise ErroSimula("meta_ilegivel", f"{concurso_dir.name}/.meta.json ausente ou ilegível")
    viva = substituido_por(concurso_dir)
    if viva:
        raise ErroSimula("versao_substituida", f"{concurso_dir.name} foi substituído por {viva}: "
                                               "monte o simulado na versão viva")
    matriz = conteudo.matriz_do_cargo(meta, cargo)
    if matriz is None:
        raise ErroSimula("sem_matriz", f"o cargo {cargo} não tem matriz da prova no .meta.json "
                                       "(concurso-prep: matriz_prova.py)")
    pessoa_dir = pasta_da_inscricao(concurso_dir, cargo, pessoa)
    if not (pessoa_dir / ARQ_PERFIL_CARGO).is_file():
        pasta = concurso_dir / cargo / PASTA_ESTUDO
        existem = sorted(d.name for d in pasta.iterdir() if d.is_dir()) if pasta.is_dir() else []
        raise ErroSimula("pessoa_desconhecida", f"{pessoa} não tem perfil do cargo em {cargo}/{PASTA_ESTUDO}/ "
                                                f"(pessoas: {', '.join(existem) or 'nenhuma'}; "
                                                "concurso-planeja: iniciar_pessoa.py)")
    linhas = [m for m in matriz["materias"] if m.get("materia_id")]
    if materias:
        fora = [m for m in materias if m not in {x["materia_id"] for x in linhas}]
        if fora:
            raise ErroSimula("materia_fora_da_matriz", f"{fora} não está na matriz do cargo {cargo} "
                                                       f"({', '.join(x['materia_id'] for x in linhas)})")
        linhas = [x for x in linhas if x["materia_id"] in materias]
    if questoes is not None and questoes < 1:
        raise ErroSimula("questoes_invalido", "--questoes tem de ser 1 ou mais")

    vistas = ja_vistas(concurso_dir, cargo, pessoa)
    cands, textos, avisos = candidatas(concurso_dir)
    avisos += vistas["avisos"]
    if not cands:
        raise ErroSimula("sem_banco", "o banco não tem questão de treino (concurso-simula: "
                                      "extrair_banco.py --uso treino)")
    sim_id = proximo_id(pessoa_dir)
    if semente is None:
        semente = int(hashlib.sha256(f"{concurso_dir.name}/{cargo}/{pessoa}/{sim_id}".encode())
                      .hexdigest()[:8], 16)
    rng = random.Random(semente)

    def pool_de(mid: str) -> list[dict]:
        pool, shas = [], set()
        for q in sorted(cands, key=lambda q: (q["_banco"], q["numero"])):
            if q["materia_id"] != mid or q["id"] in vistas["ids"]:
                continue
            if Path(q["_prova"].get("arquivo") or "").name in vistas["provas"]:
                continue
            s = q.get("sha256")
            if s and (s in vistas["shas"] or s in shas):     # a mesma questão em outra prova
                continue
            shas.add(s)
            pool.append(q)
        return pool

    escolha, por_materia, faltas = [], [], []
    pools = {x["materia_id"]: pool_de(x["materia_id"]) for x in matriz["materias"] if x.get("materia_id")}
    for x in linhas:
        pedidas = questoes or int(x.get("questoes") or 0)
        sel = sortear(pools[x["materia_id"]], pedidas, rng)
        por_materia.append({"materia_id": x["materia_id"], "nome": x.get("nome") or x["materia_id"],
                            "bloco": x.get("bloco"), "pedidas": pedidas, "montadas": len(sel),
                            "disponiveis": len(pools[x["materia_id"]])})
        if len(sel) < pedidas:
            faltas.append(f"{x.get('nome') or x['materia_id']}: {len(sel)} de {pedidas} — o banco de "
                          "treino não tem mais questões desta matéria que a pessoa ainda não viu")
        escolha += [dict(q, _linha=x) for q in sel]
    if not escolha:
        raise ErroSimula("sem_questoes", "nenhuma questão de treino que a pessoa ainda não viu "
                                         "nas matérias pedidas")

    usadas = {}
    for q in escolha:
        usadas[q["materia_id"]] = usadas.get(q["materia_id"], 0) + 1
    restam = min((len(pools[x["materia_id"]]) - usadas.get(x["materia_id"], 0))
                 // max(1, int(x.get("questoes") or 1))
                 for x in matriz["materias"] if x.get("materia_id"))

    for n, q in enumerate(escolha, 1):
        q["n"] = n
    total_matriz = int(matriz.get("total_questoes") or sum(int(x.get("questoes") or 0)
                                                            for x in matriz["materias"]))
    dur = conteudo.duracao_em_minutos(duracao_da_prova(meta))
    completo = not materias and questoes is None
    if dur is None:
        tempo = None
        avisos.append("a duração da prova não está no .meta.json: o caderno sai sem tempo")
    elif completo:
        tempo = dur
    else:
        tempo = max(5, int(round(dur * len(escolha) / max(1, total_matriz) / 5)) * 5)
    return {
        "concurso_dir": concurso_dir, "meta": meta, "cargo": cargo, "pessoa": pessoa,
        "pessoa_dir": pessoa_dir, "id": sim_id, "semente": semente,
        "escopo": "completo" if completo else "parcial",
        "incompleto": bool(faltas), "faltas": faltas,
        "tempo_minutos": tempo, "materias": por_materia, "questoes": escolha, "textos": textos,
        "avisos": faltas + avisos, "restam_completos": max(0, restam), "ja_feitos": len(vistas["simulados"]),
    }


# --------------------------------------------------------------------------- #
# recortes
# --------------------------------------------------------------------------- #
def precisa_de_recorte(q: dict) -> bool:
    return q.get("conferencia") == "revisar" and bool(q.get("regioes"))


def pdfs_confiaveis(plano: dict) -> dict[str, str]:
    """Banco → "" se o PDF da prova é o mesmo da extração, ou o motivo de não recortar."""
    c = plano["concurso_dir"]
    estado: dict[str, str] = {}
    for q in plano["questoes"]:
        b = q["_banco"]
        if b in estado:
            continue
        pdf = c / (q["_prova"].get("arquivo") or "")
        if not recorte.disponivel():
            estado[b] = "o poppler (pdftoppm) não está instalado"
        elif not pdf.is_file():
            estado[b] = f"o PDF da prova não está em {q['_prova'].get('arquivo')}"
        elif hashlib.sha256(pdf.read_bytes()).hexdigest() != q["_prova"].get("sha256"):
            estado[b] = f"{pdf.name} mudou desde a extração: as regiões do banco podem não bater"
        else:
            estado[b] = ""
    return estado


def a_recortar(plano: dict) -> list[tuple[str, dict, list[dict]]]:
    """(nome-base do arquivo, dono, regiões) de cada recorte: questões e textos com figura."""
    itens, textos_vistos = [], set()
    for q in plano["questoes"]:
        t = plano["textos"].get((q["_banco"], q.get("texto"))) if q.get("texto") else None
        if t and t.get("figura") and t.get("regioes") and (q["_banco"], t["id"]) not in textos_vistos:
            textos_vistos.add((q["_banco"], t["id"]))
            itens.append((f"texto-q{q['n']:02d}", {"banco": q["_banco"], "texto": t["id"]}, t["regioes"]))
        if precisa_de_recorte(q):
            itens.append((f"q{q['n']:02d}", {"banco": q["_banco"], "questao": q["id"]}, q["regioes"]))
    return itens


# --------------------------------------------------------------------------- #
# o que vai para o vault
# --------------------------------------------------------------------------- #
def _fmt_tempo(minutos: int | None) -> str:
    if not minutos:
        return "sem tempo definido"
    h, m = divmod(int(minutos), 60)
    return f"{h}h{m:02d}" if h and m else (f"{h}h" if h else f"{m} min")


def _frontmatter(tipo: str, plano: dict, hoje: date, tags: list[str], extra: dict) -> str:
    linhas = ["---", f"tipo: {tipo}", "status: pendente", f"simulado: {plano['id']}",
              f"pessoa: {plano['pessoa']}", f"concurso: {plano['concurso_dir'].name}",
              f"cargo: {plano['cargo']}"]
    linhas += [f"{k}: {v}" for k, v in extra.items()]
    linhas += [f"data: {hoje.isoformat()}", f"data_atualizacao: {hoje.isoformat()} 00:00", "tags:"]
    linhas += [f"  - {t}" for t in tags] + ["---", ""]
    return "\n".join(linhas)


def _embed(png: Path, concurso_dir: Path) -> str:
    return "!" + conteudo.wikilink(png, concurso_dir)


def _faixa(ns: list[int]) -> str:
    return f"questão {ns[0]}" if len(ns) == 1 else f"questões {ns[0]} a {ns[-1]}"


def caderno_md(plano: dict, hoje: date, tags: list[str], pngs: dict[str, list[Path]],
               sem_recorte: dict[str, str], final: Path) -> str:
    c, meta = plano["concurso_dir"], plano["meta"]
    n_total = len(plano["questoes"])
    folha = conteudo.wikilink(final / ARQ_FOLHA, c, "folha de respostas")
    out = [_frontmatter("simulado-caderno", plano, hoje, tags,
                        {"escopo": plano["escopo"], "questoes": n_total,
                         "tempo_minutos": plano["tempo_minutos"] or "null"})]
    out.append(f"# Simulado {plano['id']} — {nome_do_cargo(meta, plano['cargo'])}\n")
    out.append(f"> {meta.get('orgao') or meta.get('orgao_sigla') or plano['concurso_dir'].name} · "
               f"{n_total} questões · {_fmt_tempo(plano['tempo_minutos'])} · sem consulta\n")
    out.append(f"Faça de uma vez, em {_fmt_tempo(plano['tempo_minutos'])}, sem consulta. Marque as "
               f"respostas na {folha} (ou anote as letras e mande por mensagem). O gabarito não está "
               "aqui: a correção vem depois.\n")
    if plano["escopo"] == "completo" and (meta.get("estrutura_prova") or {}).get("discursiva", {}).get("presente"):
        out.append("Na prova, esse tempo inclui a redação: se for fazê-la junto, reserve a parte "
                   "dela.\n")
    if plano["incompleto"]:
        out.append("> [!warning] Simulado incompleto\n> " + "\n> ".join(plano["faltas"]) + "\n")
    bloco_atual = None
    textos_postos = set()
    for x in plano["materias"]:
        qs = [q for q in plano["questoes"] if q["materia_id"] == x["materia_id"]]
        if not qs:
            continue
        if x.get("bloco") and x["bloco"] != bloco_atual:
            bloco_atual = x["bloco"]
            out.append(f"## {bloco_atual}\n")
        out.append(f"### {x['nome']} — {_faixa([q['n'] for q in qs])}\n")
        for q in qs:
            chave_t = (q["_banco"], q.get("texto"))
            if q.get("texto") and chave_t not in textos_postos:
                textos_postos.add(chave_t)
                t = plano["textos"].get(chave_t) or {}
                ns = [p["n"] for p in qs if (p["_banco"], p.get("texto")) == chave_t]
                out.append(f"**Texto** — para a{'s' if len(ns) > 1 else ''} {_faixa(ns)}\n")
                imgs = pngs.get(f"texto-q{q['n']:02d}")
                if imgs:
                    out.append("\n".join(_embed(p, c) for p in imgs) + "\n")
                else:
                    out.append("\n".join("> " + l if l.strip() else ">" for l in
                                         str(t.get("conteudo") or "").splitlines()) + "\n")
            imgs = pngs.get(f"q{q['n']:02d}")
            if imgs:
                out.append(f"**{q['n']}.** *(reproduzida da prova original, onde é a questão "
                           f"{q['numero']})*\n")
                out.append("\n".join(_embed(p, c) for p in imgs) + "\n")
                continue
            out.append(f"**{q['n']}.** {q.get('enunciado', '').strip()}\n")
            if precisa_de_recorte(q):
                pdf = c / (q["_prova"].get("arquivo") or "")
                paginas = ", ".join(str(p) for p in q.get("paginas") or [])
                link = conteudo.wikilink(pdf, c, "prova original") if pdf.is_file() else "prova original"
                out.append(f"> [!warning] O texto desta questão pode ter saído incompleto "
                           f"({', '.join(q.get('motivos') or [])}): confira na página {paginas} da "
                           f"{link}, questão {q['numero']}. {sem_recorte.get(q['_banco'], '')}\n")
            out.append("\n".join(f"- ({k}) {v}" for k, v in (q.get("alternativas") or {}).items()) + "\n")
    return "\n".join(out)


def folha_md(plano: dict, hoje: date, tags: list[str], final: Path) -> str:
    c = plano["concurso_dir"]
    largura = len(str(len(plano["questoes"])))
    letras = sorted({k for q in plano["questoes"] for k in (q.get("alternativas") or {})}) or list("ABCDE")
    cad = conteudo.wikilink(final / ARQ_CADERNO, c, "caderno")
    out = [_frontmatter("simulado-folha", plano, hoje, tags, {"questoes": len(plano["questoes"])})]
    out.append(f"# Folha de respostas — {plano['id']}\n")
    out.append(f"Das questões do {cad}. Escreva a letra de cada resposta depois de `::` "
               f"({', '.join(letras[:-1])} ou {letras[-1]}). Deixe em branco a que não respondeu — "
               "em branco não é chute. Ao terminar, anote a data e quanto tempo levou.\n")
    out.append("data:: \ntempo_gasto_minutos:: \n")
    for x in plano["materias"]:
        qs = [q for q in plano["questoes"] if q["materia_id"] == x["materia_id"]]
        if qs:
            out.append(f"## {x['nome']} ({_faixa([q['n'] for q in qs])})\n")
            out.append("\n".join(f"{q['n']:0{largura}d}:: " for q in qs) + "\n")
    return "\n".join(out)


def simulado_json(plano: dict, hoje: date, pngs: dict[str, list[Path]], final: Path) -> dict:
    c = plano["concurso_dir"]
    return {
        "tipo": TIPO_SIMULADO, "versao": 1, "id": plano["id"], "concurso": c.name,
        "cargo": plano["cargo"], "pessoa": plano["pessoa"], "criado_em": hoje.isoformat(),
        "semente": plano["semente"], "escopo": plano["escopo"], "incompleto": plano["incompleto"],
        "tempo_minutos": plano["tempo_minutos"], "materias": plano["materias"],
        "questoes": [{"n": q["n"], "id": q["id"], "materia_id": q["materia_id"], "banco": q["_banco"],
                      "numero": q["numero"], "texto": q.get("texto"), "sha256": q.get("sha256"),
                      "recorte": [rel(p, c) for p in pngs.get(f"q{q['n']:02d}", [])]}
                     for q in plano["questoes"]],
        "avisos": plano["avisos"],
    }


def gravar(plano: dict, hoje: date) -> dict:
    """Grava a pasta do simulado de uma vez: tudo numa pasta temporária ao lado, e um
    rename no fim. Ou o simulado inteiro, ou nada."""
    c, pessoa_dir = plano["concurso_dir"], plano["pessoa_dir"]
    pasta = pessoa_dir / PASTA_SIMULADOS
    pasta.mkdir(parents=True, exist_ok=True)
    final = pasta / plano["id"]
    if final.exists():
        raise ErroSimula("simulado_existe", f"{rel(final, c)} já existe")
    tags = [TAG_AREA] + tags_da_vizinhanca(c / plano["cargo"]) + [TAG_ESTUDO]
    sem_recorte = pdfs_confiaveis(plano)
    tmp = Path(tempfile.mkdtemp(dir=pasta, prefix=f".tmp-{plano['id']}-"))
    falhas: list[str] = []
    try:
        pngs: dict[str, list[Path]] = {}
        for nome, dono, regioes in a_recortar(plano):
            b = dono["banco"]
            if sem_recorte.get(b):
                falhas.append(f"{nome}: {sem_recorte[b]}")
                continue
            pdf = c / (next(q for q in plano["questoes"] if q["_banco"] == b)["_prova"]["arquivo"])
            feitos = []
            try:
                for i, r in enumerate(regioes, 1):
                    arq = f"{nome}-{i}.png"
                    recorte.recortar(pdf, r, tmp / PASTA_RECORTES / arq)
                    feitos.append(final / PASTA_RECORTES / arq)
            except recorte.ErroRecorte as e:
                falhas.append(f"{nome}: {e}")
                continue
            pngs[nome] = feitos
        (tmp / ARQ_CADERNO).write_text(caderno_md(plano, hoje, tags, pngs, sem_recorte, final),
                                       encoding="utf-8", newline="\n")
        (tmp / ARQ_FOLHA).write_text(folha_md(plano, hoje, tags, final), encoding="utf-8", newline="\n")
        dados = simulado_json(plano, hoje, pngs, final)
        (tmp / ARQ_SIMULADO).write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8", newline="\n")
        os.chmod(tmp, pasta.stat().st_mode & 0o777)
        os.rename(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    arquivos = sorted(rel(p, c) for p in final.rglob("*") if p.is_file())
    return {"arquivos": arquivos, "falhas_de_recorte": falhas, "recortados": len(pngs)}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def resumo(plano: dict) -> dict:
    c = plano["concurso_dir"]
    conferir = [{"n": q["n"], "id": q["id"], "motivos": q.get("motivos") or [],
                 "paginas": q.get("paginas") or []} for q in plano["questoes"] if precisa_de_recorte(q)]
    estado = pdfs_confiaveis(plano)
    return {
        "status": "CRIAR", "simulado": plano["id"],
        "pasta": rel(plano["pessoa_dir"] / PASTA_SIMULADOS / plano["id"], c),
        "escopo": plano["escopo"], "incompleto": plano["incompleto"],
        "questoes": len(plano["questoes"]), "tempo_minutos": plano["tempo_minutos"],
        "semente": plano["semente"], "materias": plano["materias"],
        "recortes": {"a_fazer": len(a_recortar(plano)),
                     "impedidos": {b: m for b, m in estado.items() if m}},
        "conferir": conferir, "avisos": plano["avisos"],
        "ja_feitos": plano["ja_feitos"], "restam_completos": plano["restam_completos"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concurso-dir", required=True)
    ap.add_argument("--cargo", required=True, help="a pasta do cargo, em UPPERCASE")
    ap.add_argument("--pessoa", required=True, help="a pasta da pessoa em 10-ESTUDO/")
    ap.add_argument("--materia", action="append", help="só esta matéria (repetível); padrão: a matriz inteira")
    ap.add_argument("--questoes", type=int, help="quantas de cada matéria (padrão: as da matriz)")
    ap.add_argument("--semente", type=int, help="padrão: derivada do concurso, cargo, pessoa e número")
    ap.add_argument("--data", help="AAAA-MM-DD das notas (padrão: hoje)")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    a = ap.parse_args(argv)

    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    saida: dict = {"concurso": concurso_dir.name, "cargo": a.cargo, "pessoa": a.pessoa, "aplicado": False}
    try:
        hoje = date.fromisoformat(a.data) if a.data else date.today()
        plano = montar(concurso_dir, a.cargo, a.pessoa, a.materia, a.questoes, a.semente)
        saida.update(resumo(plano))
        if a.aplicar:
            feito = gravar(plano, hoje)
            saida.update(feito, aplicado=True)
            relido = json.loads((plano["pessoa_dir"] / PASTA_SIMULADOS / plano["id"] / ARQ_SIMULADO)
                                .read_text(encoding="utf-8"))
            if [q["id"] for q in relido["questoes"]] != [q["id"] for q in plano["questoes"]]:
                saida["divergiu"] = ["o simulado relido não é o que foi montado"]
    except ErroSimula as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    except ValueError as e:
        saida.update({"erro": "data_invalida", "mensagem": str(e)})
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
    for aviso in saida.get("avisos") or []:
        print(f"AVISO: {aviso}", file=sys.stderr)
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

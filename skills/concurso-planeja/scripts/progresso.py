#!/usr/bin/env python3
"""progresso.py — o que a pessoa fez, lido dos planos DELA e dos check-ins DELA.

O progresso é da pessoa, nunca das caixas das notas de conteúdo (duas pessoas estudam o
mesmo cargo). Um item do plano conta como feito quando:

    - a caixa dele está marcada no plano (`- [x] … <!-- plano:ID -->`) — quem usa o
      Obsidian; o `[-]` (cancelado) do plugin Tasks NÃO conta; ou
    - o número dele está em `feitos::` no check-in seguinte — quem responde por mensagem.

    - é o simulado (ou a correção dele) de um `SIM-NN` que já tem resultado da
      concurso-simula — o resultado prova que foi feito, e a data é a de quando foi feito.

É uma união: a resposta por mensagem não desmarca caixa, e vice-versa. O item é lido
pelo id do comentário, nunca pela prosa da linha — a pessoa pode reescrever o texto.

A data em que foi feito é a do `✅ AAAA-MM-DD` que o plugin Tasks escreve ao marcar; sem
ela, a data para a qual o item foi planejado. É dela que contam as revisões.

Os planos moram na pasta da pessoa (`_PESSOAS/{PESSOA}/planos/`), e cada um diz de que
concurso é. Quando o edital sai, a inscrição da versão anterior fica onde está e o perfil
do cargo nasce na nova; os planos continuam na mesma pasta. A unidade estudada na prevista
não volta ao plano. Se o edital reescreveu o título do tópico, a chave mudou: o
`continuidade.py` grava o par de cada tópico (`10-ESTUDO/equivalencias.json` do cargo, na
versão viva), e o histórico das versões anteriores é lido traduzido por ele.
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import checkin as ck                                        # noqa: E402
import continuidade                                         # noqa: E402
import simulados as sm                                      # noqa: E402
from planeja_comum import (                                 # noqa: E402
    cadeia_da_inscricao, inscricao_unica, inscricoes, ler_meta, materias_do_cargo,
    pasta_da_inscricao,
)

RE_ITEM_DO_PLANO = re.compile(
    r"^\s*[-*]\s*\[(?P<x>[^\]])\].*?<!--\s*plano:(?P<id>\d{4}-\d{2}-\d{2}\.\d+)\s*-->(?P<cauda>.*)$")
RE_FEITO_EM = re.compile(r"✅\s*(\d{4}-\d{2}-\d{2})")


def marcas_do_plano(md: Path) -> dict[str, dict]:
    """{id: {"feito": bool, "feito_em": "AAAA-MM-DD" | None}} das caixas do plano."""
    try:
        texto = md.read_text(encoding="utf-8")
    except OSError:
        return {}
    saida = {}
    for linha in texto.splitlines():
        m = RE_ITEM_DO_PLANO.match(linha)
        if not m:
            continue
        data = RE_FEITO_EM.search(linha)
        saida[m.group("id")] = {"feito": m.group("x") in "xX",
                                "feito_em": data.group(1) if data else None}
    return saida


def feitos_por_checkin(pessoa_dir: Path) -> dict[str, str]:
    """{id do item: nome do check-in que o deu como feito}. Os ids são únicos na pasta da
    pessoa: o id é o dia, e dois planos nunca cobrem o mesmo dia."""
    saida = {}
    for md in sorted((pessoa_dir / ck.PASTA_CHECKINS).glob("*.md")):
        try:
            lido = ck.ler(md.read_text(encoding="utf-8"))
        except OSError:
            continue
        for i in lido["feitos"]:
            saida.setdefault(i, md.stem)
    return saida


def historico(pessoa_dir: Path, antes_de: date | None = None,
              planos: list[dict] | None = None) -> tuple[list[dict], list[str]]:
    """Todos os itens dos planos que começam antes de `antes_de`, cada um com `feito`,
    `feito_em` (date) e `versao` (o concurso do plano). Devolve também os avisos (plano
    sem `.md`, item sumido). O simulado feito é lido na inscrição do plano."""
    pelo_checkin = feitos_por_checkin(pessoa_dir)
    concursos_dir = pessoa_dir.parent.parent
    corrigidos_de: dict[Path, dict] = {}
    itens, avisos = [], []
    for p in planos if planos is not None else ck.planos_da_pessoa(pessoa_dir):
        if antes_de is not None and p["inicio"] >= antes_de:
            continue
        marcas = marcas_do_plano(p["md"])
        if not p["md"].exists():
            avisos.append(f"planos/{p['nome']}.md não existe: as caixas dele não podem ser lidas")
        for it in p["itens"]:
            # o plano de vários cargos diz em cada item de que concurso e cargo ele é; o de
            # um cargo só, no topo
            versao, cargo = it.get("concurso") or p["concurso"], it.get("cargo") or p["cargo"]
            insc = pasta_da_inscricao(concursos_dir / versao, cargo, pessoa_dir.name)
            if insc not in corrigidos_de:
                corrigidos_de[insc] = {s["id"]: s for s in sm.da_pasta(insc)
                                       if s["resultado"] is not None}
            corrigidos = corrigidos_de[insc]
            m = marcas.get(it["id"])
            if m is None and p["md"].exists() and it["id"] not in pelo_checkin:
                avisos.append(f"planos/{p['nome']}: o item {it['id']} sumiu do .md "
                              "(conta como não feito)")
            sim = corrigidos.get(it.get("simulado")) if it.get("tipo") in ("simulado", "correcao") else None
            feito = bool(m and m["feito"]) or it["id"] in pelo_checkin or sim is not None
            quando = (m or {}).get("feito_em") if feito else None
            if feito and not quando and sim is not None:
                d_sim = sim["feito_em"] if it["tipo"] == "simulado" else sim["corrigido_em"]
                quando = d_sim.isoformat() if d_sim else None
            try:
                feito_em = date.fromisoformat(quando) if quando else date.fromisoformat(it["data"])
            except ValueError:
                feito_em = date.fromisoformat(it["data"])
            itens.append(dict(it, plano=p["nome"], versao=versao, cargo_do_item=cargo,
                              feito=feito, feito_em=feito_em if feito else None))
    return itens, avisos


def historico_da_cadeia(pessoa_dir: Path, antes_de: date | None = None,
                        insc: dict | None = None) -> tuple[list[dict], list[str]]:
    """O histórico da pessoa numa inscrição viva (a única, se não for dada): os planos da
    versão viva do concurso e das anteriores (`reconciliado_de`), os mais antigos
    primeiro, com o das anteriores na língua da viva. Cada item leva `versao` (o
    concurso do item) e `cargo_do_item`.

    O estudo e a revisão contam de qualquer cargo do MESMO concurso: o `materia_id` é
    único no `.meta.json`, então a unidade de uma matéria do `_COMUM` tem a mesma chave
    nos cargos, e foi estudada uma vez só. Simulado, correção e discursiva são do cargo.
    Entre concursos nada se compartilha (a equivalência é a fase 5c)."""
    insc = insc or inscricao_unica(pessoa_dir)
    concurso_dir, cargo = insc["concurso_dir"], insc["cargo"]
    atual = concurso_dir.name
    versoes = [v for v, _ in cadeia_da_inscricao(insc["dir"])]
    # o que é de alguma inscrição viva da pessoa não é "de fora": no plano de vários
    # cargos, os itens do outro concurso são esperados
    conhecidos = {(v, i["cargo"]) for i in inscricoes(pessoa_dir)
                  for v, _ in cadeia_da_inscricao(i["dir"])}
    planos, avisos = [], []
    for p in ck.planos_da_pessoa(pessoa_dir):
        pares = {(it.get("concurso") or p["concurso"], it.get("cargo") or p["cargo"])
                 for it in p["itens"]} or {(p["concurso"], p["cargo"])}
        do_concurso = any(v in versoes for v, _ in pares)
        if do_concurso:
            planos.append(p)
        if any(par in conhecidos for par in pares):
            continue
        if do_concurso:
            avisos.append(f"planos/{p['nome']} é de {p['concurso'] or '?'}/{p['cargo'] or '?'}, "
                          f"cargo em que a pessoa não está inscrita: só o estudo e as revisões "
                          f"dele contam em {atual}/{cargo} (o concurso é o mesmo)")
        else:
            avisos.append(f"planos/{p['nome']} é de {p['concurso'] or '?'}/{p['cargo'] or '?'}, "
                          f"fora da inscrição {atual}/{cargo}: fica de fora do histórico")
    its_todos, avs = historico(pessoa_dir, antes_de, planos)
    avisos += avs
    # de outro cargo do mesmo concurso, só o estudo das matérias que este cargo também
    # tem: a do outro cargo não é deste, e lida aqui viraria "unidade que sumiu"
    mids = {m["materia_id"] for m in materias_do_cargo(ler_meta(concurso_dir), cargo)}
    its_todos = [i for i in its_todos if i["versao"] in versoes
                 and (i["cargo_do_item"] == cargo
                      or (i.get("tipo") in ("estudo", "revisao") and i.get("materia_id") in mids))]
    equivalencias = (continuidade.ler(concurso_dir, cargo) or {}).get("de") or {}
    itens = []
    for versao in versoes:
        its = [i for i in its_todos if i["versao"] == versao]
        if versao != atual and its:
            its, avs = _na_lingua_da_versao_viva(its, versao, equivalencias.get(versao),
                                                 atual, cargo)
            avisos += avs
        itens += its
    return itens, avisos


def _na_lingua_da_versao_viva(its: list[dict], versao: str, tabela: dict | None,
                              viva: str, cargo: str) -> tuple[list[dict], list[str]]:
    """Os itens de uma versão anterior com as chaves da viva, pelo `equivalencias.json`.
    O item traduzido guarda a chave de lá em `unidade_na_versao`. Sem a tabela, nada muda
    e o aviso diz o comando; par provável não decidido não é usado (nunca chute)."""
    com_unidade = [i for i in its if i.get("unidade") and i.get("tipo") in ("estudo", "revisao")]
    if not com_unidade:
        return its, []
    cmd = (f"python3 <concurso-planeja>/scripts/continuidade.py --concurso-dir <{viva}> "
           f"--cargo {cargo}")
    if tabela is None:
        return its, [f"o estudo feito em {versao} é lido com as chaves de lá: tópico que o "
                     f"edital reescreveu não é reconhecido até casar as versões ({cmd})"]
    topicos = tabela.get("topicos") or {}
    saida, pendentes = [], set()
    for it in its:
        u = it.get("unidade")
        if not u or it.get("tipo") not in ("estudo", "revisao"):
            saida.append(it)
            continue
        nova, estado = continuidade.traduzir(u, topicos)
        if estado == "traduzida" and nova != u:
            mid, tid = nova.split("/")[:2]
            saida.append(dict(it, unidade=nova, materia_id=mid, topico_id=tid,
                              unidade_na_versao=u))
            continue
        if estado == "pendente" and it.get("feito"):
            pendentes.add("/".join(u.split("/")[:2]))
        saida.append(it)
    avisos = []
    if pendentes:
        avisos.append(f"{len(pendentes)} tópico(s) estudado(s) em {versao} têm par provável "
                      f"na versão nova esperando decisão — {', '.join(sorted(pendentes)[:6])}"
                      f"{' …' if len(pendentes) > 6 else ''} ({cmd} --decisoes …)")
    return saida, avisos


def traduzir_para_o_conteudo(hist: list[dict], chaves: set[str]) -> tuple[list[dict], list[str]]:
    """O histórico na língua do conteúdo atual, e as unidades estudadas que sumiram dele.

    A unidade é `materia/topico` enquanto o tópico não tem aprofundamento, e
    `materia/topico/assunto` depois. Tópico estudado pelo mapa que ganhou assuntos passa
    o estudo e as revisões a cada assunto, com a mesma data: o conteúdo foi estudado, e o
    material novo entra pela revisão. O item herdado leva `herdado_de` e não conta como
    sessão (a sessão foi uma só).

    Unidade estudada que não está em `chaves` nem se desdobra em assuntos vai para a
    lista de sumidas: o plano e o painel avisam, nunca calam."""
    saida, sumidas = [], set()
    for it in hist:
        u = it.get("unidade")
        if not u or u in chaves or it.get("tipo") not in ("estudo", "revisao"):
            saida.append(it)
            continue
        filhas = sorted(c for c in chaves if c.startswith(u + "/")) if u.count("/") == 1 else []
        if filhas:
            saida += [dict(it, unidade=c, assunto=c.rsplit("/", 1)[1], herdado_de=u)
                      for c in filhas]
            continue
        saida.append(it)
        if it["feito"] and it.get("tipo") == "estudo":
            sumidas.add(u)
    return saida, sorted(sumidas)


def aviso_de_sumidas(sumidas: list[str]) -> list[str]:
    if not sumidas:
        return []
    return [f"{len(sumidas)} unidade(s) estudada(s) não existe(m) mais no conteúdo atual "
            "(mapa ou aprofundamento mudou): o estudo e as revisões delas ficam de fora do "
            "plano — " + ", ".join(sumidas[:8]) + (" …" if len(sumidas) > 8 else "")]

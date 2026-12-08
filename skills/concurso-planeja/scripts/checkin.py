#!/usr/bin/env python3
"""checkin.py — o check-in curto de cada período: a entrada do plano seguinte.

O perfil é respondido uma vez; o check-in, a cada plano, em uns dois minutos. Ele diz o
que só a pessoa sabe sobre o período que vem — e as rotinas variam, então é ele, e não o
perfil, que dá o tempo de cada dia:

    1. quanto tempo há em cada dia do período (e, se quiser, o horário)
    2. o que foi feito do plano anterior (os números da lista, "todos" ou "nenhum") — só
       quando há plano anterior; quem usa o Obsidian pode marcar direto no plano
    3. assunto que ficou difícil e a pessoa quer rever (opcional)
    4. o que mudou: rotina, data, prioridade (opcional)

A nota fica em `_PESSOAS/{PESSOA}/checkins/<inicio>--<fim>.md`. O contrato é o
mesmo do perfil: uma linha `campo:: valor` por resposta e uma tabela com o id de cada
linha num comentário (`<!-- dia:AAAA-MM-DD -->`); a lista do plano anterior leva o id de
cada item (`<!-- item:ID -->`), e é por ele — não pelo texto — que "1, 3" vira progresso.

Subcomandos:
    novo --pessoa-dir D --inicio AAAA-MM-DD --fim AAAA-MM-DD   cria a nota (simula; --aplicar)
    mensagem CHECKIN.md       as mesmas perguntas em texto simples, para mandar por mensagem
    ler CHECKIN.md            JSON com as respostas normalizadas e as pendências
    preencher CHECKIN.md --respostas R.json   simula; --aplicar grava; --forcar troca
                              resposta já dada (backup fora do vault)

Saída em JSON no stdout (menos `mensagem`). Código 0 = feito (ou nada a fazer); 1 = o
resultado não é o que a simulação previu; 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from planeja_comum import (                                 # noqa: E402
    ARQ_PERFIL, ARQ_PERFIL_CARGO, PASTA_PESSOAS, ErroPlaneja, backup_dir_padrao,
    caminho_legivel, e_pasta_da_pessoa, gravar_atomico, guardar_backup, inscricoes_da_pessoa,
    nome_da_inscricao, partes, recusa_do_backup_dir, rotulos_das_inscricoes, sem_acento,
    tags_do_frontmatter,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
PASTA_CHECKINS, PASTA_PLANOS = "checkins", "planos"
CHECKIN_VERSAO = 1
DIAS_MAX = 28
MINUTOS_MAX = 16 * 60
STATUS_A_RESPONDER, STATUS_RESPONDIDO = "pendente", "respondido"
DIA_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
CAMPOS = ("feitos", "rever", "divisao", "mudou")
OPCIONAIS = ("rever", "divisao", "mudou")

RE_CAMPO = re.compile(r"^(?P<id>[a-z][a-z_]*)::[ \t]*(?P<valor>.*?)[ \t]*$")
RE_DIA = re.compile(r"^\|(?P<rotulo>[^|]*?)<!--\s*dia:(?P<data>\d{4}-\d{2}-\d{2})\s*-->[ \t]*"
                    r"\|(?P<tempo>[^|]*)\|(?P<horario>[^|]*)\|[ \t]*$")
RE_ITEM_ANTERIOR = re.compile(r"^(?P<n>\d+)\.\s.*<!--\s*item:(?P<id>[0-9.-]+)\s*-->\s*$")
RE_PERIODO = re.compile(r"^(\d{4}-\d{2}-\d{2})--(\d{4}-\d{2}-\d{2})$")


# --------------------------------------------------------------------------- #
# período, planos e caminhos
# --------------------------------------------------------------------------- #
def rotulo_dia(d: date) -> str:
    return f"{DIA_SEMANA[d.weekday()]} {d:%d/%m}"


def periodo_do_nome(nome: str) -> tuple[date, date] | None:
    m = RE_PERIODO.match(nome)
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))
    except ValueError:
        return None


def planos_da_pessoa(pessoa_dir: Path) -> list[dict]:
    """Os planos já gravados, pelo JSON de cada um, em ordem de início. Cada um diz de que
    concurso (a versão) e de que cargo é: na pasta da pessoa convivem os planos da versão
    prevista e os da oficial."""
    saida = []
    for js in sorted((pessoa_dir / PASTA_PLANOS).glob("*.json")):
        per = periodo_do_nome(js.stem)
        if not per:
            continue
        try:
            dados = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = {}
        saida.append({"nome": js.stem, "inicio": per[0], "fim": per[1], "json": js,
                      "md": js.with_suffix(".md"), "itens": dados.get("itens") or [],
                      "concurso": dados.get("concurso") or "", "cargo": dados.get("cargo") or ""})
    return sorted(saida, key=lambda p: p["inicio"])


def sobrepostos(pessoa_dir: Path, inicio: date, fim: date, pasta: str) -> list[str]:
    nomes = []
    for f in sorted((pessoa_dir / pasta).glob("*.md")):
        per = periodo_do_nome(f.stem)
        if per and per != (inicio, fim) and per[0] <= fim and inicio <= per[1]:
            nomes.append(f.stem)
    return nomes


def plano_anterior(pessoa_dir: Path, inicio: date) -> dict | None:
    """O último plano que terminou antes de `inicio`, de qualquer versão do concurso: o
    primeiro check-in da oficial pergunta o que a pessoa fez do último plano da prevista.
    Leva `versao` (o concurso do plano)."""
    antes = [p for p in planos_da_pessoa(pessoa_dir) if p["fim"] < inicio]
    return dict(antes[-1], versao=antes[-1]["concurso"]) if antes else None


def descricao_item(item: dict) -> str:
    d = date.fromisoformat(item["data"])
    return f"{rotulo_dia(d)} — {item.get('resumo') or item.get('tipo', '')}"


def validar_pessoa_dir(pessoa_dir: Path) -> list[dict]:
    """As inscrições vivas da pessoa (ao menos uma), ou recusa."""
    if not e_pasta_da_pessoa(pessoa_dir) or not (pessoa_dir / ARQ_PERFIL).exists():
        raise ErroPlaneja("pessoa_invalida",
                          f"{pessoa_dir} não é a pasta de uma pessoa ({PASTA_PESSOAS}/{{PESSOA}}/ "
                          f"com {ARQ_PERFIL}) — cadastre com iniciar_pessoa.py (a pasta antiga, "
                          "no cargo, vai para lá com migrar_pessoa.py)")
    return inscricoes_da_pessoa(pessoa_dir)


# --------------------------------------------------------------------------- #
# geração — uma fonte só para a nota e para a mensagem
# --------------------------------------------------------------------------- #
def perguntas(inicio: date, fim: date, itens_anteriores: list[dict],
              concursos: list[str] | None = None) -> list[dict]:
    """As perguntas, na ordem e com a numeração que a nota e a mensagem compartilham.
    `concursos` (os rótulos, com mais de um) acrescenta a divisão do tempo."""
    ps = [{"campo": "dias", "pergunta": "Quanto tempo você tem para estudar em cada dia?",
           "ajuda": "diga o tempo — ex.: 1h30, 50 min, 0 se não der — e, se quiser, o horário"}]
    if itens_anteriores:
        ps.append({"campo": "feitos", "pergunta": "Do plano anterior, o que você fez?",
                   "ajuda": "diga os números — ex.: 1, 2, 4-6 —, \"todos\" ou \"nenhum\""})
    ps.append({"campo": "rever", "pergunta": "Algum assunto ficou difícil e você quer rever?",
               "ajuda": "opcional"})
    if concursos and len(concursos) > 1:
        exemplo = ", ".join(f"{c} {p}%" for c, p in zip(concursos, _exemplo_de_divisao(len(concursos))))
        ps.append({"campo": "divisao",
                   "pergunta": "Quer dividir o tempo entre os concursos (" + ", ".join(concursos) + ")?",
                   "ajuda": f"opcional — ex.: {exemplo}, somando 100; em branco, o plano divide "
                            "pelo que falta estudar em cada prova e pela data dela"})
    ps.append({"campo": "mudou", "pergunta": "Mudou alguma coisa — rotina, data da prova, "
                                             "prioridade?", "ajuda": "opcional"})
    for i, p in enumerate(ps, 1):
        p["n"] = i
    return ps


def _exemplo_de_divisao(n: int) -> list[int]:
    base = [100 // n] * n
    base[0] += 100 - sum(base)
    return base


def concursos_da_nota(frente: str) -> list[str]:
    """Os rótulos dos concursos que a nota do check-in pergunta na divisão (vazio: um só)."""
    v = _fm(frente, "divisao_entre")
    return [x.strip() for x in v.strip("[]").split(",") if x.strip()] if v else []


def dias_do_periodo(inicio: date, fim: date) -> list[date]:
    return [inicio + timedelta(days=i) for i in range((fim - inicio).days + 1)]


def corpo_md(inicio: date, fim: date, itens_anteriores: list[dict], nome_anterior: str,
             concursos: list[str] | None = None) -> str:
    linhas: list[str] = []
    for p in perguntas(inicio, fim, itens_anteriores, concursos):
        linhas += [f"## {p['n']}. {p['pergunta']}", ""]
        if p["campo"] == "dias":
            linhas += ["Escreva o **tempo** de cada dia (ex.: `1h30`, `50 min`, `0` se não der) "
                       "e, se quiser, o **horário**.", "",
                       "| Dia | Tempo | Horário |", "|---|---|---|"]
            linhas += [f"| {rotulo_dia(d)} <!-- dia:{d.isoformat()} --> | | |"
                       for d in dias_do_periodo(inicio, fim)]
            linhas.append("")
        elif p["campo"] == "feitos":
            linhas += [f"Do plano `{nome_anterior}`. Quem usa o Obsidian pode só marcar as caixas "
                       "no próprio plano e deixar a resposta em branco. Por mensagem: os "
                       "números (ex.: `1, 2, 4-6`), `todos` ou `nenhum`.", ""]
            linhas += [f"{i}. {descricao_item(it)} <!-- item:{it['id']} -->"
                       for i, it in enumerate(itens_anteriores, 1)]
            linhas += ["", "feitos:: ", ""]
        else:
            linhas += [f"{p['campo']}:: ", ""]
    return "\n".join(linhas).rstrip("\n") + "\n"


def texto_para_mensagem(inicio: date, fim: date, itens_anteriores: list[dict],
                        concursos: list[str] | None = None) -> str:
    out = [f"Check-in de estudo — {inicio:%d/%m} a {fim:%d/%m}", "",
           "Responda com o número na frente (ex.: \"1: seg 1h30 das 20h; ter 0; ...\").", ""]
    for p in perguntas(inicio, fim, itens_anteriores, concursos):
        out.append(f"{p['n']}. {p['pergunta']} ({p['ajuda']})")
        if p["campo"] == "dias":
            out += [f"   - {rotulo_dia(d)}:" for d in dias_do_periodo(inicio, fim)]
        elif p["campo"] == "feitos":
            out += [f"   {i}. {descricao_item(it)}" for i, it in enumerate(itens_anteriores, 1)]
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def nota_nova(pessoa_dir: Path, inicio: date, fim: date, hoje: date) -> tuple[str, dict | None]:
    inscs = validar_pessoa_dir(pessoa_dir)
    pessoa = pessoa_dir.name
    anterior = plano_anterior(pessoa_dir, inicio)
    itens = anterior["itens"] if anterior else []
    # as tags do concurso e do cargo estão no perfil do cargo; o da pessoa não tem
    tags: list[str] = []
    for insc in inscs:
        frente_perfil, _ = partes((insc["dir"] / ARQ_PERFIL_CARGO).read_text(encoding="utf-8"))
        tags += [t for t in tags_do_frontmatter(frente_perfil) if t not in tags]
    if len(inscs) == 1:
        concurso_dir, cargo = inscs[0]["concurso_dir"], inscs[0]["cargo"]
        de_quem = [f"concurso: {concurso_dir.name}", f"cargo: {cargo}"]
        versao_anterior = anterior and anterior["versao"] != concurso_dir.name
        concursos: list[str] = []
    else:
        nomes = [nome_da_inscricao(i) for i in inscs]
        rotulos = rotulos_das_inscricoes(inscs)
        concursos = list(dict.fromkeys(r.split(" · ")[0] for r in rotulos.values()))
        de_quem = [f"inscricoes: [{', '.join(nomes)}]", f"divisao_entre: [{', '.join(concursos)}]"]
        versao_anterior = (anterior and anterior["versao"]
                           and anterior["versao"] not in {i["concurso_dir"].name for i in inscs})
    frente = "\n".join([
        "---", "tipo: checkin-de-estudo", f"status: {STATUS_A_RESPONDER}", f"pessoa: {pessoa}",
        *de_quem, f"inicio: {inicio.isoformat()}",
        f"fim: {fim.isoformat()}", f"plano_anterior: {anterior['nome'] if anterior else ''}",
        *([f"plano_anterior_versao: {anterior['versao']}"] if versao_anterior else []),
        f"checkin_versao: {CHECKIN_VERSAO}", f"data: {hoje.isoformat()}",
        f"data_atualizacao: {hoje.isoformat()}", "tags:", *[f"  - {t}" for t in tags], "---", "", ""])
    corpo = "\n".join([
        f"# Check-in — {pessoa} — {inicio:%d/%m} a {fim:%d/%m}", "",
        "O plano deste período é montado a partir daqui e do seu perfil. Escreva a resposta "
        "depois do `::` (ou na tabela), sem apagar os comentários: é por eles que o "
        "planejador lê.", "", corpo_md(inicio, fim, itens, anterior["nome"] if anterior else "",
                                       concursos)])
    return frente + corpo, anterior


# --------------------------------------------------------------------------- #
# normalização
# --------------------------------------------------------------------------- #
def _norm(s: str) -> str:
    s = sem_acento(str(s)).lower().strip().strip(".!")
    return re.sub(r"\s+", " ", re.sub(r"[`*_]", "", s))


def normalizar_tempo(bruto: str) -> tuple[int | None, str]:
    """"1h30" → 90; "50 min" → 50; "2 horas" → 120; "1,5h" → 90; "1:30" → 90; "0" → 0."""
    t = _norm(bruto)
    if not t:
        return None, ""
    if t in ("0", "-", "nao", "nada", "folga", "nao da", "sem estudo", "nenhum"):
        return 0, ""
    hora_e_minuto = re.fullmatch(
        r"(\d{1,2})\s*(?:h|horas?|:)\s*(?:e\s*)?(\d{1,2})\s*(?:min(?:utos?)?)?", t)
    so_horas = re.fullmatch(r"(\d{1,2}(?:[.,]\d+)?)\s*(?:h|horas?)", t)
    so_minutos = re.fullmatch(r"(\d{1,3})\s*(?:min(?:utos?)?)?", t)
    if hora_e_minuto:
        minutos = int(hora_e_minuto.group(1)) * 60 + int(hora_e_minuto.group(2))
    elif so_horas:
        minutos = int(round(float(so_horas.group(1).replace(",", ".")) * 60))
    elif so_minutos:
        minutos = int(so_minutos.group(1))
    else:
        return None, f"não entendi o tempo: {bruto!r}"
    if minutos > MINUTOS_MAX:
        return None, f"tempo acima de {MINUTOS_MAX // 60} h num dia: {bruto!r}"
    return minutos, ""


def normalizar_feitos(bruto: str, n_itens: int) -> tuple[list[int] | None, str]:
    """"1, 2, 4-6" → [1, 2, 4, 5, 6]; "todos" → todos; "nenhum" → []."""
    t = _norm(bruto)
    if not t:
        return None, ""
    if t in ("todos", "tudo", "todas", "fiz tudo"):
        return list(range(1, n_itens + 1)), ""
    if t in ("nenhum", "nada", "nenhuma", "0", "-"):
        return [], ""
    numeros: list[int] = []
    for pedaco in re.split(r"[,;]|\s+e\s+|\s+", t):
        if not pedaco:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", pedaco)
        if not m:
            return None, f"esperado números da lista, \"todos\" ou \"nenhum\": {bruto!r}"
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if b < a or a < 1 or b > n_itens:
            return None, f"fora da lista (1 a {n_itens}): {pedaco!r}"
        numeros += [n for n in range(a, b + 1) if n not in numeros]
    return sorted(numeros), ""


# --------------------------------------------------------------------------- #
# leitura
# --------------------------------------------------------------------------- #
def _fm(frente: str, chave: str) -> str:
    m = re.search(rf"^{chave}:[ \t]*\"?([^\"\n]*)\"?[ \t]*$", frente, re.M)
    return m.group(1).strip() if m else ""


def ler(texto: str) -> dict:
    frente, corpo = partes(texto)
    dias: dict[str, dict] = {}
    itens: dict[int, str] = {}
    brutos: dict[str, str] = {}
    pendencias: list[dict] = []
    for linha in corpo.splitlines():
        m = RE_DIA.match(linha)
        if m:
            dias[m.group("data")] = {"_tempo": m.group("tempo").strip(),
                                     "horario": m.group("horario").strip()}
            continue
        m = RE_ITEM_ANTERIOR.match(linha)
        if m:
            itens[int(m.group("n"))] = m.group("id")
            continue
        m = RE_CAMPO.match(linha)
        if m and m.group("id") in CAMPOS:
            brutos[m.group("id")] = m.group("valor")

    saida_dias = {}
    for d, v in sorted(dias.items()):
        minutos, problema = normalizar_tempo(v["_tempo"])
        saida_dias[d] = {"minutos": minutos, "horario": v["horario"]}
        if problema:
            pendencias.append({"dia": d, "problema": problema})
        elif minutos is None:
            pendencias.append({"dia": d, "problema": "sem resposta"})

    feitos_ids: list[str] = []
    if "feitos" in brutos:
        numeros, problema = normalizar_feitos(brutos["feitos"], len(itens))
        if problema:
            pendencias.append({"campo": "feitos", "problema": problema})
        elif numeros is not None:
            feitos_ids = [itens[n] for n in numeros if n in itens]
        # em branco: quem usa o Obsidian marca no próprio plano — não é pendência
    if not saida_dias:
        pendencias.append({"campo": "dias", "problema": "a nota não tem a tabela de dias"})
    return {
        "pessoa": _fm(frente, "pessoa"), "concurso": _fm(frente, "concurso"),
        "cargo": _fm(frente, "cargo"), "inicio": _fm(frente, "inicio"), "fim": _fm(frente, "fim"),
        "plano_anterior": _fm(frente, "plano_anterior"),
        "plano_anterior_versao": _fm(frente, "plano_anterior_versao"),
        "status": _fm(frente, "status"),
        "dias": saida_dias, "feitos": feitos_ids,
        "feitos_respondido": bool(brutos.get("feitos", "").strip()),
        "rever": brutos.get("rever", "").strip(), "mudou": brutos.get("mudou", "").strip(),
        "divisao": brutos.get("divisao", "").strip(),
        "pendencias": pendencias, "completo": not pendencias,
    }


# --------------------------------------------------------------------------- #
# preenchimento
# --------------------------------------------------------------------------- #
def planejar_preenchimento(texto: str, respostas: dict, forcar: bool) -> tuple[str, list[dict]]:
    """(texto novo, operações). Recusa (ErroPlaneja) resposta inválida, dia fora do
    período e campo que a nota não tem — antes de mudar uma linha."""
    frente, corpo = partes(texto)
    pedidos_dias = respostas.get("dias") or {}
    pedidos_campos = respostas.get("campos") or {}
    if not isinstance(pedidos_dias, dict) or not isinstance(pedidos_campos, dict):
        raise ErroPlaneja("respostas_invalidas", "o JSON tem de ter `dias` e `campos` como objetos")
    linhas = corpo.split("\n")
    pos_dia, pos_campo, n_itens = {}, {}, 0
    for i, linha in enumerate(linhas):
        if (m := RE_DIA.match(linha)):
            pos_dia[m.group("data")] = i
        elif RE_ITEM_ANTERIOR.match(linha):
            n_itens += 1
        elif (m := RE_CAMPO.match(linha)) and m.group("id") in CAMPOS:
            pos_campo[m.group("id")] = i

    erros = []
    for d, v in pedidos_dias.items():
        if d not in pos_dia:
            erros.append(f"o dia {d} não está no período deste check-in")
        elif not isinstance(v, dict) or "tempo" not in v:
            erros.append(f"{d}: esperado objeto com `tempo` (e `horario`, opcional)")
        elif normalizar_tempo(str(v["tempo"]))[1]:
            erros.append(f"{d}: {normalizar_tempo(str(v['tempo']))[1]}")
    for c, v in pedidos_campos.items():
        if c not in pos_campo:
            erros.append(f"campo {c!r} não existe neste check-in")
        elif c == "feitos" and normalizar_feitos(str(v), n_itens)[1]:
            erros.append(f"feitos: {normalizar_feitos(str(v), n_itens)[1]}")
    if erros:
        raise ErroPlaneja("respostas_invalidas", "; ".join(erros))

    ops: list[dict] = []

    def decidir(alvo: str, atual: str, novo: str) -> str:
        if not atual.strip():
            status = "A-FAZER"
        elif _norm(atual) == _norm(novo):
            status = "IGUAL"
        else:
            status = "A-FAZER" if forcar else "CONFLITO"
        ops.append({"alvo": alvo, "status": status, "atual": atual, "novo": novo,
                    "troca_resposta": bool(atual.strip()) and status == "A-FAZER"})
        return status

    for d, v in pedidos_dias.items():
        i = pos_dia[d]
        m = RE_DIA.match(linhas[i])
        tempo, horario = m.group("tempo").strip(), m.group("horario").strip()
        if decidir(f"dia:{d}:tempo", tempo, str(v["tempo"]).strip()) == "A-FAZER":
            tempo = str(v["tempo"]).strip()
        if str(v.get("horario") or "").strip() and \
                decidir(f"dia:{d}:horario", horario, str(v["horario"]).strip()) == "A-FAZER":
            horario = str(v["horario"]).strip()
        linhas[i] = f"| {m.group('rotulo').strip()} <!-- dia:{d} --> | {tempo} | {horario} |"
    for c, v in pedidos_campos.items():
        i = pos_campo[c]
        atual = RE_CAMPO.match(linhas[i]).group("valor")
        if decidir(c, atual, str(v).strip()) == "A-FAZER":
            linhas[i] = f"{c}:: {str(v).strip()}"

    novo = frente + "\n".join(linhas)
    if any(op["status"] == "A-FAZER" for op in ops):
        novo = _atualizar_frontmatter(novo)
    return novo, ops


def _atualizar_frontmatter(texto: str) -> str:
    frente, corpo = partes(texto)
    if not frente:
        return texto
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")
    frente = re.sub(r"^data_atualizacao:.*$", f"data_atualizacao: {agora}", frente, count=1, flags=re.M)
    status = STATUS_RESPONDIDO if ler(frente + corpo)["completo"] else STATUS_A_RESPONDER
    frente = re.sub(r"^status:.*$", f"status: {status}", frente, count=1, flags=re.M)
    return frente + corpo


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _json(saida: dict) -> None:
    print(json.dumps(saida, ensure_ascii=False, indent=2))


def _cmd_novo(a) -> int:
    pessoa_dir = Path(a.pessoa_dir).expanduser().resolve()
    saida: dict = {"aplicado": False}
    try:
        try:
            inicio, fim = date.fromisoformat(a.inicio), date.fromisoformat(a.fim)
            hoje = date.fromisoformat(a.hoje) if a.hoje else date.today()
        except ValueError as e:
            raise ErroPlaneja("data_invalida", f"datas em AAAA-MM-DD: {e}") from e
        if fim < inicio or (fim - inicio).days + 1 > DIAS_MAX:
            raise ErroPlaneja("periodo_invalido",
                              f"o período vai de 1 a {DIAS_MAX} dias, com o fim depois do início")
        texto, anterior = nota_nova(pessoa_dir, inicio, fim, hoje)
        for pasta in (PASTA_PLANOS, PASTA_CHECKINS):
            outros = sobrepostos(pessoa_dir, inicio, fim, pasta)
            if outros:
                raise ErroPlaneja("periodo_sobreposto",
                                  f"o período cruza {pasta}/{', '.join(outros)}: cada dia é de um "
                                  "plano só, ou o progresso conta duas vezes")
    except ErroPlaneja as e:
        saida.update(e.como_json())
        _json(saida)
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    destino = pessoa_dir / PASTA_CHECKINS / f"{inicio.isoformat()}--{fim.isoformat()}.md"
    saida.update({"checkin": caminho_legivel(destino),
                  "plano_anterior": anterior["nome"] if anterior else None,
                  "itens_do_plano_anterior": len(anterior["itens"]) if anterior else 0,
                  "dias": (fim - inicio).days + 1})
    if destino.exists():
        saida["status"] = "PULADO"
        saida["motivo"] = "o check-in deste período já existe e nunca é regerado"
    else:
        saida["status"] = "A-FAZER"
        if a.aplicar:
            gravar_atomico(destino, texto)
            saida["aplicado"] = True
            if destino.read_text(encoding="utf-8") != texto:
                saida["divergiu"] = ["o arquivo gravado não é o que a simulação previu"]
    _json(saida)
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


def _itens_da_nota(caminho: Path, frente: str) -> list[dict]:
    nome = _fm(frente, "plano_anterior")
    if not nome:
        return []
    # todos os planos da pessoa moram na pasta dela, de qualquer versão do concurso
    js = caminho.parent.parent / PASTA_PLANOS / f"{nome}.json"
    try:
        return json.loads(js.read_text(encoding="utf-8")).get("itens") or []
    except (OSError, ValueError):
        return []


def _cmd_mensagem(a) -> int:
    p = Path(a.checkin).expanduser().resolve()
    try:
        frente, _ = partes(p.read_text(encoding="utf-8"))
        inicio, fim = date.fromisoformat(_fm(frente, "inicio")), date.fromisoformat(_fm(frente, "fim"))
    except (OSError, ValueError) as e:
        print(f"ERRO: {p}: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    sys.stdout.write(texto_para_mensagem(inicio, fim, _itens_da_nota(p, frente),
                                         concursos_da_nota(frente)))
    return SAIDA_OK


def _cmd_ler(a) -> int:
    try:
        texto = Path(a.checkin).expanduser().read_text(encoding="utf-8")
    except OSError as e:
        _json({"erro": "checkin_ilegivel", "mensagem": str(e)})
        return SAIDA_RECUSADO
    _json(ler(texto))
    return SAIDA_OK


def _cmd_preencher(a) -> int:
    p = Path(a.checkin).expanduser().resolve()
    saida: dict = {"checkin": caminho_legivel(p), "aplicado": False}
    try:
        try:
            texto = p.read_text(encoding="utf-8")
            respostas = json.loads(Path(a.respostas).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ErroPlaneja("entrada_ilegivel", str(e)) from e
        if not isinstance(respostas, dict):
            raise ErroPlaneja("respostas_invalidas", "o JSON de respostas tem de ser um objeto")
        novo, ops = planejar_preenchimento(texto, respostas, a.forcar)
        saida["operacoes"] = ops
        concursos = p.parents[2] if len(p.parents) > 2 else p.parent
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("checkin-de-estudo"))
        troca = any(op["troca_resposta"] for op in ops)
        if troca and (problema := recusa_do_backup_dir(concursos, backup_dir)):
            raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
        if a.aplicar and novo != texto:
            if troca:
                b = guardar_backup(p, concursos, backup_dir.resolve())
                saida["backup"] = dict(b, backup=caminho_legivel(Path(b["backup"])))
            gravar_atomico(p, novo)
            saida["aplicado"] = True
    except ErroPlaneja as e:
        saida.update(e.como_json())
        _json(saida)
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    depois = ler(p.read_text(encoding="utf-8") if saida["aplicado"] else novo)
    saida["pendencias_depois"] = depois["pendencias"]
    saida["completo_depois"] = depois["completo"]
    if saida["aplicado"] and p.read_text(encoding="utf-8") != novo:
        saida["divergiu"] = ["o arquivo gravado não é o que a simulação previu"]
    _json(saida)
    conflitos = sum(1 for op in ops if op["status"] == "CONFLITO")
    if conflitos:
        print(f"AVISO: {conflitos} resposta(s) já dada(s) e diferente(s) ficaram como estão "
              "(--forcar troca, com backup fora do vault)", file=sys.stderr)
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("novo", help="cria a nota do check-in do período (simula por padrão)")
    n.add_argument("--pessoa-dir", required=True)
    n.add_argument("--inicio", required=True)
    n.add_argument("--fim", required=True)
    n.add_argument("--hoje", help="data da nota (padrão: hoje)")
    n.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    n.set_defaults(func=_cmd_novo)
    m = sub.add_parser("mensagem", help="as perguntas em texto simples, para mandar por mensagem")
    m.add_argument("checkin")
    m.set_defaults(func=_cmd_mensagem)
    l_ = sub.add_parser("ler", help="respostas normalizadas e pendências (JSON)")
    l_.add_argument("checkin")
    l_.set_defaults(func=_cmd_ler)
    p = sub.add_parser("preencher", help="grava respostas de um JSON (simula por padrão)")
    p.add_argument("checkin")
    p.add_argument("--respostas", required=True,
                   help='JSON: {"dias": {"AAAA-MM-DD": {"tempo": "1h30", "horario": "20h"}}, '
                        '"campos": {"feitos": "1, 3", "rever": "...", "mudou": "..."}}')
    p.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    p.add_argument("--forcar", action="store_true", help="troca resposta já dada (com backup)")
    p.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-checkin-de-estudo")
    p.set_defaults(func=_cmd_preencher)
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())

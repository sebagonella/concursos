#!/usr/bin/env python3
"""site_estudo.py — o que o site mostra do estudo de cada pessoa.

A pessoa tem duas pastas (concurso-planeja 0.10.0): a dela, `CONCURSOS/_PESSOAS/{PESSOA}/`
(o perfil, os check-ins, os planos e o painel), e a inscrição em cada cargo,
`{CARGO}/10-ESTUDO/{PESSOA}/` (o perfil do cargo e os simulados). O cargo publica quem tem
inscrição nele; o plano e o painel vêm da pasta da pessoa, e os simulados, da inscrição.

O estudo é por pessoa e é dado pessoal: o site da casa abre em qualquer aparelho da rede,
sem senha. Por isso nada de uma pessoa é publicado sem um `sim` escrito por ela no perfil
(`publicar_no_site:: sim`, a pergunta que a `concurso-planeja` faz). Sem a linha, em
branco ou `não`: a pasta fica de fora, calada. Qualquer outra coisa também fica de fora,
mas com um aviso — o site não tem a lista de sinônimos da planeja, e a planeja grava
esta resposta na forma canônica justamente para o site comparar com a palavra.

Do que a pessoa tem, o site leva:
    o plano do período         `planos/AAAA-MM-DD--AAAA-MM-DD.md` (o que contém a data
                               do build; sem ele, o último que já começou)
    o painel                   `00-PAINEL.md`, e os números de `00-PAINEL.json`
    cada simulado              `caderno.md`, `folha-de-respostas.md`, `resultado.md` e
                               os `recortes/` que o caderno embute

E nunca: o perfil (rotina e respostas pessoais), os check-ins, nenhum JSON da simula
(`simulado.json` e `resultado.json`) e nada do banco de questões. O gabarito do simulado
não está na pasta da pessoa — a simula garante — e o banco (`_COMUM/11-BANCO-QUESTOES/`),
onde ele está, não é lido aqui.

O progresso NÃO é recalculado: um item do plano conta como feito pela caixa marcada, pelo
`feitos::` do check-in seguinte ou pelo simulado corrigido, e só a planeja sabe fazer essa
união. O site lê o resultado dela no `00-PAINEL.json` e junta as caixas marcadas no plano
(que podem ser mais novas que o painel).
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from pathlib import Path

PASTA_ESTUDO = "10-ESTUDO"
PASTA_PESSOAS = "_PESSOAS"
ARQ_PERFIL, ARQ_PERFIL_CARGO = "perfil.md", "perfil-do-cargo.md"
RE_PUBLICAR = re.compile(r"^publicar_no_site::[ \t]*(?P<valor>.*?)[ \t]*$", re.M)
RE_NOME = re.compile(r"^nome_no_plano::[ \t]*(?P<valor>.*?)[ \t]*$", re.M)
RE_ITEM_DO_PLANO = re.compile(
    r"^\s*[-*]\s*\[(?P<x>[^\]])\].*?<!--\s*plano:(?P<id>\d{4}-\d{2}-\d{2}\.\d+)\s*-->")
RE_PERIODO = re.compile(r"^(\d{4}-\d{2}-\d{2})--(\d{4}-\d{2}-\d{2})$")
RE_SIM = re.compile(r"^SIM-\d+$")
EXT_RECORTE = {".png", ".jpg", ".jpeg", ".webp", ".svg"}

# os documentos de um simulado, na ordem em que a página da pessoa os oferece
DOCS_DO_SIMULADO = (("resultado", "resultado.md", "Resultado"),
                    ("caderno", "caderno.md", "Caderno"),
                    ("folha", "folha-de-respostas.md", "Folha de respostas"))


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def escolha_de_publicar(texto_perfil: str) -> str:
    """`sim`, `nao` ou o valor escrito, normalizado. Linha ausente ou em branco é `nao`:
    a pergunta é opcional, e o padrão é não publicar."""
    m = RE_PUBLICAR.search(texto_perfil)
    if not m:
        return "nao"
    v = _sem_acento(m.group("valor")).lower().strip().strip(".!`*_ ")
    return v or "nao"


def _slug(nome: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", _sem_acento(nome).lower()).strip("-") or "pessoa"


def _frontmatter(md: Path) -> dict:
    """Chaves planas do frontmatter (as que a simula grava no resultado)."""
    try:
        texto = md.read_text(encoding="utf-8")
    except OSError:
        return {}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", texto, re.S)
    saida = {}
    for linha in (m.group(1).splitlines() if m else []):
        k, sep, v = linha.partition(":")
        if sep and not linha.startswith((" ", "\t", "-")):
            saida[k.strip()] = v.strip().strip('"').strip("'")
    return saida


def _numero(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def marcas_do_plano(md: Path) -> dict[str, bool]:
    """{id: caixa marcada} das linhas do plano, pelo comentário — nunca pela prosa."""
    try:
        texto = md.read_text(encoding="utf-8")
    except OSError:
        return {}
    return {m.group("id"): m.group("x") in "xX"
            for m in map(RE_ITEM_DO_PLANO.match, texto.splitlines()) if m}


def _planos(pessoa_dir: Path, cargo: str | None = None, concurso: str | None = None) -> list[dict]:
    """Os planos da pessoa; com `cargo`, só os daquele cargo (o plano diz de qual é). O
    plano de vários cargos (concurso-planeja 0.11.0) diz em `inscricoes` quais junta."""
    saida = []
    for js in sorted((pessoa_dir / "planos").glob("*.json")):
        m = RE_PERIODO.match(js.stem)
        if not m:
            continue
        try:
            dados = json.loads(js.read_text(encoding="utf-8"))
            inicio, fim = date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))
        except (OSError, ValueError):
            continue
        if cargo and dados.get("cargo") and dados["cargo"] != cargo:
            continue
        inscs = dados.get("inscricoes") or []
        if cargo and concurso and inscs and not any(
                (x.get("concurso"), x.get("cargo")) == (concurso, cargo) for x in inscs):
            continue
        saida.append({"nome": js.stem, "inicio": inicio, "fim": fim,
                      "md": js.with_suffix(".md"), "itens": dados.get("itens") or [],
                      "inscricoes": inscs})
    return saida


def plano_atual(planos: list[dict], hoje: date) -> dict | None:
    """O que contém `hoje`; sem ele, o último que já começou; sem nenhum começado, o
    primeiro. O site é uma foto do vault no build: o plano é o do dia do build."""
    if not planos:
        return None
    em_curso = [p for p in planos if p["inicio"] <= hoje <= p["fim"]]
    if em_curso:
        return em_curso[-1]
    comecados = [p for p in planos if p["inicio"] <= hoje]
    return comecados[-1] if comecados else planos[0]


def _simulados(pessoa_dir: Path) -> list[dict]:
    saida = []
    raiz = pessoa_dir / "simulados"
    for d in sorted(raiz.iterdir()) if raiz.is_dir() else []:
        if not (d.is_dir() and RE_SIM.match(d.name)):
            continue
        docs = [{"chave": chave, "rotulo": rotulo, "caminho": str(d / arq)}
                for chave, arq, rotulo in DOCS_DO_SIMULADO if (d / arq).is_file()]
        if not any(x["chave"] == "caderno" for x in docs):
            continue                      # simulado sem caderno não é o que a simula grava
        recortes = [str(p) for p in sorted((d / "recortes").glob("*"))
                    if p.is_file() and p.suffix.lower() in EXT_RECORTE]
        cad = _frontmatter(d / "caderno.md")
        res = _frontmatter(d / "resultado.md") if (d / "resultado.md").is_file() else {}
        saida.append({
            "id": d.name, "slug": d.name.lower(), "docs": docs, "recortes": recortes,
            "corrigido": bool(res),
            "questoes": cad.get("questoes"),
            "escopo": cad.get("escopo"),
            "feito_em": res.get("feito_em") or None,
            "pontos": _numero(res.get("pontos")), "maximo": _numero(res.get("maximo")),
            "percentual": _numero(res.get("percentual")),
            "passaria": {"true": True, "false": False}.get(str(res.get("passaria")).lower()),
            "indicativo": str(res.get("indicativo")).lower() == "true",
        })
    return saida


def _dados_do_painel(pessoa_dir: Path) -> dict | None:
    try:
        d = json.loads((pessoa_dir / "00-PAINEL.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("tipo") == "painel-de-estudo-dados" else None


def coletar_pessoa(pessoa_dir: Path, hoje: date, avisos: list[str], rotulo: str,
                   inscricao_dir: Path | None = None) -> dict | None:
    """Uma pessoa, se ela escolheu publicar; senão None (e um aviso, se a escolha não é
    sim nem não). O perfil, o plano e o painel vêm da pasta dela; os simulados, da
    inscrição no cargo."""
    inscricao_dir = inscricao_dir or pessoa_dir
    cargo = inscricao_dir.parent.parent.name if inscricao_dir != pessoa_dir else None
    concurso = inscricao_dir.parents[2].name if cargo else None
    perfil = pessoa_dir / ARQ_PERFIL
    try:
        texto_perfil = perfil.read_text(encoding="utf-8")
    except OSError:
        return None
    escolha = escolha_de_publicar(texto_perfil)
    if escolha != "sim":
        if escolha != "nao":
            avisos.append(f"{rotulo}: `publicar_no_site:: {escolha}` não é sim nem não — "
                          "nada desta pessoa foi publicado (grave a resposta com o "
                          "`perfil.py preencher` da concurso-planeja)")
        return None

    m = RE_NOME.search(texto_perfil)
    nome = (m.group("valor").strip() if m else "") or pessoa_dir.name
    dados = _dados_do_painel(pessoa_dir)
    painel_md = pessoa_dir / "00-PAINEL.md"
    if painel_md.is_file() and dados is None:
        avisos.append(f"{rotulo}: o painel não tem `00-PAINEL.json` (painel anterior à "
                      "concurso-planeja 0.5.0) — as barras da pessoa ficam de fora até o "
                      "`painel.py --aplicar`")
    elif dados is not None and (dados.get("versao") or 1) < 2:
        avisos.append(f"{rotulo}: o `00-PAINEL.json` é da versão {dados.get('versao') or 1} — os "
                      "gráficos da pessoa ficam de fora até o `painel.py --aplicar` da "
                      "concurso-planeja 0.7.0")

    # o painel de vários cargos: o tempo é da pessoa; matérias e simulados, de cada
    # inscrição — esta página mostra os desta, e a nota só com a seção dela
    painel_fora: list[str] = []
    if dados is not None and dados.get("inscricoes") and cargo:
        minha = next((x for x in dados["inscricoes"]
                      if (x.get("concurso"), x.get("cargo")) == (concurso, cargo)), None)
        painel_fora = [x.get("rotulo") or x.get("concurso") for x in dados["inscricoes"] if x is not minha]
        if minha is not None:
            dados = dict(dados, concurso=concurso, cargo=cargo,
                         por_materia=minha.get("por_materia"), simulados=minha.get("simulados") or [])

    plano = None
    atual = plano_atual(_planos(pessoa_dir, cargo, concurso), hoje)
    if atual is not None and atual["md"].is_file():
        marcas = marcas_do_plano(atual["md"])
        do_painel = next((set(p.get("feitos") or []) for p in (dados or {}).get("periodos") or []
                          if p.get("plano") == atual["nome"]), set())
        # no plano de vários cargos, esta página leva os itens desta inscrição (e os que não
        # são de cargo nenhum, como a revisão pedida); o resto fica na página do outro
        def aqui(it: dict) -> bool:
            return not atual["inscricoes"] or not cargo or not it.get("concurso") \
                or (it.get("concurso"), it.get("cargo")) == (concurso, cargo)
        fora = [it for it in atual["itens"] if it.get("id") and not aqui(it)]
        atual = dict(atual, itens=[it for it in atual["itens"] if aqui(it)])
        ids = [it["id"] for it in atual["itens"] if it.get("id")]
        # união: a caixa marcada (pode ser mais nova que o painel) e o que a planeja deu
        # como feito (check-in e simulado corrigido)
        feitos = sorted(i for i in ids if marcas.get(i) or i in do_painel)
        plano = {
            "nome": atual["nome"], "inicio": atual["inicio"].isoformat(),
            "fim": atual["fim"].isoformat(), "caminho": str(atual["md"]),
            "em_curso": atual["inicio"] <= hoje <= atual["fim"],
            "comecou": atual["inicio"] <= hoje,
            "itens": len(ids), "feitos": feitos,
            "minutos": sum(int(it.get("minutos") or 0) for it in atual["itens"]),
            "minutos_feitos": sum(int(it.get("minutos") or 0) for it in atual["itens"]
                                  if it.get("id") in feitos),
        }
        if fora:
            rot = {(x.get("concurso"), x.get("cargo")): x.get("rotulo") or x.get("concurso")
                   for x in atual["inscricoes"]}
            plano["fora"] = {"ids": [it["id"] for it in fora],
                             "rotulos": list(dict.fromkeys(rot.get((it.get("concurso"), it.get("cargo")))
                                                           or it.get("concurso") for it in fora)),
                             "aqui": rot.get((concurso, cargo)) or concurso}

    return {
        "pasta": pessoa_dir.name, "slug": _slug(pessoa_dir.name), "nome": nome,
        "dir": str(pessoa_dir),
        "painel": str(painel_md) if painel_md.is_file() else None,
        "dados": dados, "plano": plano, "simulados": _simulados(inscricao_dir),
        "painel_fora": painel_fora,
    }


def recortar_plano(md: str, fora: dict) -> str:
    """O plano de vários cargos só com os itens desta inscrição, e uma linha dizendo onde
    está o resto. Os links do outro concurso não vão para esta página: resolvidos pelo
    nome do arquivo, `01-lingua-portuguesa` abriria o mapa DESTE concurso."""
    ids = set(fora.get("ids") or [])
    linhas = [l for l in md.split("\n")
              if not ((m := RE_ITEM_DO_PLANO.match(l)) and m.group("id") in ids)]
    nota = (f"> Este plano junta mais de um cargo. Aqui estão os itens de {fora.get('aqui')}; "
            f"os outros {len(ids)} do período ({', '.join(x for x in fora.get('rotulos') or [] if x)}) "
            "estão na página de estudo de lá.")
    for i, l in enumerate(linhas):
        if l.startswith("# "):
            linhas[i + 1:i + 1] = ["", nota]
            break
    else:
        linhas[0:0] = [nota, ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas))


def recortar_painel(md: str, rotulos_fora: list[str]) -> str:
    """O painel de vários cargos só com a seção desta inscrição (e o tempo, que é da
    pessoa): as seções dos outros cargos levam links para o conteúdo de lá."""
    if not rotulos_fora:
        return md
    saida, pulando = [], False
    for l in md.split("\n"):
        if l.startswith("## "):
            pulando = any(l.startswith(f"## {r} · ") for r in rotulos_fora if r)
        if not pulando:
            saida.append(l)
    return "\n".join(saida)


def coletar_estudo(escopo_dir: Path, hoje: date) -> tuple[list[dict], list[str]]:
    """As pessoas inscritas no escopo (um cargo) que escolheram publicar, e os avisos."""
    raiz = escopo_dir / PASTA_ESTUDO
    pessoas: list[dict] = []
    avisos: list[str] = []
    if not raiz.is_dir():
        return pessoas, avisos
    concursos_dir = escopo_dir.parent.parent
    for d in sorted(raiz.iterdir()):
        if not d.is_dir() or d.name.startswith((".", "_")):
            continue
        rotulo = f"{escopo_dir.name}/{PASTA_ESTUDO}/{d.name}"
        if not (d / ARQ_PERFIL_CARGO).is_file():
            if (d / ARQ_PERFIL).is_file():
                # a pasta de antes da concurso-planeja 0.10.0: tudo da pessoa no cargo
                avisos.append(f"{rotulo}: pasta de estudo no formato antigo (o perfil e os planos "
                              f"no cargo) — nada desta pessoa foi publicado até ela ir para "
                              f"{PASTA_PESSOAS}/{d.name}/ com o migrar_pessoa.py da concurso-planeja")
            continue
        pessoa_dir = concursos_dir / PASTA_PESSOAS / d.name
        if not (pessoa_dir / ARQ_PERFIL).is_file():
            avisos.append(f"{rotulo}: tem perfil do cargo, mas {PASTA_PESSOAS}/{d.name}/{ARQ_PERFIL} "
                          "não existe — nada desta pessoa foi publicado")
            continue
        p = coletar_pessoa(pessoa_dir, hoje, avisos, rotulo, inscricao_dir=d)
        if p:
            pessoas.append(p)
    return pessoas, avisos

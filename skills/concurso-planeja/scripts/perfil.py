#!/usr/bin/env python3
"""perfil.py — o questionário de perfil de estudo: perguntas, leitura e preenchimento.

O perfil é a entrada do planejador, e a entrada de automação é contrato, não prosa. As
perguntas moram AQUI, num lugar só (`CAMPOS`), e delas saem as três formas do
questionário:

    as notas do vault     `_PESSOAS/{PESSOA}/perfil.md` (o que é da pessoa) e
                          `{CARGO}/10-ESTUDO/{PESSOA}/perfil-do-cargo.md` (o nível nas
                          matérias, a banca, a meta), uma resposta por linha `campo:: valor`
                          (o formato de campo do Obsidian) e, na do cargo, uma tabela de
                          matérias com o id de cada uma num comentário. Cada pergunta tem
                          um dono (`Campo.dono`), e é ele que diz em que nota ela mora
    o texto para mensagem `perfil.py questionario`: as mesmas perguntas, sem marcação, para
                          quem responde fora do Obsidian
    a leitura             `perfil.py ler`: as respostas normalizadas e as pendências

Quem não usa o Obsidian responde por mensagem; o agente transforma a resposta num JSON e
`perfil.py preencher` grava. Valor que não casa com as opções vira pendência — nunca é
adivinhado.

Subcomandos:
    questionario --concurso-dir D --cargo C        texto para mandar por mensagem
                                                   (--json: número → campo, para transcrever;
                                                   --so cargo: só as perguntas do cargo)
    ler PERFIL.md | _PESSOAS/X                     JSON com respostas e pendências (a pasta:
                                                   as duas notas juntas)
    preencher PERFIL.md | _PESSOAS/X --respostas R.json
                                                   simula; --aplicar grava; --forcar troca
                                                   resposta já dada (backup fora do vault)

Saída de `ler` e `preencher`: um JSON no stdout. Código 0 = feito (ou nada a fazer);
1 = o resultado não é o que a simulação previu; 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from planeja_comum import (                                 # noqa: E402
    ARQ_PERFIL, ARQ_PERFIL_CARGO, TIPO_PERFIL_CARGO, ErroPlaneja, backup_dir_padrao,
    caminho_legivel, discursiva_presente, duracao_da_prova, e_pasta_da_pessoa, gravar_atomico,
    guardar_backup, inscricao_unica, ler_meta, materias_do_cargo, partes, recusa_do_backup_dir,
    sem_acento,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
# 3: o perfil se divide entre a pasta da pessoa e a inscrição no cargo (a numeração de
# cada nota recomeça)
QUESTIONARIO_VERSAO = 3
PESSOA, CARGO = "pessoa", "cargo"
STATUS_A_RESPONDER, STATUS_RESPONDIDO = "pendente", "ativo"
RE_CAMPO = re.compile(r"^(?P<id>[a-z][a-z_]*)::[ \t]*(?P<valor>.*?)[ \t]*$")
RE_LINHA_MATERIA = re.compile(
    r"^\|(?P<nome>[^|]*?)<!--\s*materia:(?P<id>[a-z0-9-]+)\s*-->[ \t]*"
    r"\|(?P<nivel>[^|]*)\|(?P<gosta>[^|]*)\|[ \t]*$")
NIVEIS = {0: "nunca vi", 1: "vi há tempo", 2: "sei o básico", 3: "domino"}


@dataclass(frozen=True)
class Opcao:
    valor: str                      # o que o planejador lê
    rotulo: str                     # o que a pessoa lê
    aliases: tuple[str, ...] = ()   # outras formas aceitas (já sem acento e minúsculas)


@dataclass(frozen=True)
class Campo:
    id: str
    pergunta: str                   # pode ter {BANCA} e {DURACAO}
    tipo: str                       # texto | opcao | opcoes | simnao | inteiro | datas
    opcoes: tuple[Opcao, ...] = ()
    obrigatorio: bool = True
    ajuda: str = ""
    minimo: int = 0
    maximo: int = 0
    so_com_discursiva: bool = False
    # grava a opção na forma canônica ("sim", não "claro"): quem lê a linha fora desta
    # skill (o site) compara com a palavra, sem a lista de sinônimos que mora aqui
    canonico: bool = False
    # de quem é a resposta: da pessoa (vale para todo concurso que ela estudar) ou do
    # cargo (o nível nas matérias dele, a banca, a meta naquele concurso)
    dono: str = "pessoa"


@dataclass(frozen=True)
class Secao:
    titulo: str
    campos: tuple[Campo, ...] = field(default_factory=tuple)
    materias: bool = False          # a seção da tabela de matérias (do cargo)


SIM_NAO = (Opcao("sim", "sim", ("s", "yes", "claro", "uso", "tenho", "topo")),
           Opcao("nao", "não", ("n", "no", "nunca", "nao uso", "nao tenho")))

SECOES: tuple[Secao, ...] = (
    Secao("Você", (
        Campo("nome_no_plano", "Que nome usar no seu plano?", "texto"),
    )),
    Secao("Rotina", (
        Campo("compromissos_fixos",
              "O que já ocupa o seu tempo toda semana (trabalho, faculdade, filhos)? "
              "Diga os dias e os horários.", "texto"),
        Campo("horas_semana", "Numa semana típica, quantas horas dá para estudar?", "opcao", (
            Opcao("ate-5", "até 5 h", ("ate 5", "ate 5h", "menos de 5", "0-5")),
            Opcao("5-10", "de 5 a 10 h", ("5 a 10", "5 a 10h", "entre 5 e 10")),
            Opcao("10-15", "de 10 a 15 h", ("10 a 15", "10 a 15h", "entre 10 e 15")),
            Opcao("15-20", "de 15 a 20 h", ("15 a 20", "15 a 20h", "entre 15 e 20")),
            Opcao("mais-de-20", "mais de 20 h", ("mais de 20", "20+", "acima de 20")),
        )),
        Campo("melhor_horario", "Em que horário você rende mais? (pode marcar mais de um)",
              "opcoes", (
                  Opcao("manha", "manhã"), Opcao("tarde", "tarde"), Opcao("noite", "noite"),
                  Opcao("madrugada", "madrugada"),
              )),
        Campo("foco_minutos", "Quanto tempo você aguenta estudar com foco de uma vez?", "opcao", (
            Opcao("30", "uns 30 min", ("30 min", "30min", "meia hora")),
            Opcao("50", "uns 50 min", ("50 min", "50min", "1 hora", "uma hora", "1h", "60")),
            Opcao("90", "90 min ou mais", ("90 min", "90min", "1h30", "2 horas", "2h", "mais")),
        )),
        Campo("datas_sem_estudo",
              "Datas que você já sabe que não vai estudar (viagens, festas, provas).",
              "datas", ajuda="ex.: 24/12 a 01/01; 15/02 — ou escreva \"nenhuma\""),
    )),
    Secao("Experiência", (
        Campo("concursos_anteriores", "Já fez concurso? Qual, de que banca, como foi?", "texto",
              ajuda="escreva \"nunca\" se não fez", dono=CARGO),
        Campo("conhece_banca", "Já fez alguma prova da {BANCA}?", "simnao", SIM_NAO, dono=CARGO),
        Campo("formacao_experiencia",
              "Sua formação e a experiência que ajuda neste cargo "
              "(ex.: vendas, banco, atendimento, TI).", "texto"),
    )),
    Secao("Matérias do cargo", materias=True),
    Secao("Como você estuda", (
        Campo("como_aprende", "Como você aprende melhor? (pode marcar mais de um)", "opcoes", (
            Opcao("resumo", "lendo resumo", ("resumos", "ler resumo")),
            Opcao("livro", "lendo livro", ("livros", "ler livro")),
            Opcao("videoaula", "videoaula", ("video", "videos", "video aula", "aula")),
            Opcao("audio", "áudio ou podcast", ("podcast", "audios")),
            Opcao("questoes", "resolvendo questões", ("questao", "exercicios")),
            Opcao("flashcards", "flashcards", ("flashcard", "flash card", "flash cards", "cartoes")),
            Opcao("mapa_mental", "mapa mental", ("mapa mental", "mapas mentais", "mapa", "mapas")),
            Opcao("explicar", "explicando em voz alta", ("explicar", "ensinando")),
        )),
        Campo("onde_estuda", "Onde vai estudar? (pode marcar mais de um)", "opcoes", (
            Opcao("celular", "celular", ("telefone", "smartphone")),
            Opcao("computador", "computador", ("pc", "notebook", "laptop")),
            Opcao("papel", "papel impresso", ("papel", "impresso", "caderno")),
        )),
        Campo("tem_impressora", "Tem impressora em casa?", "simnao", SIM_NAO),
        Campo("anki", "Usa ou aceita usar o Anki (flashcards no celular)?", "opcao", (
            Opcao("usa", "já uso", ("ja uso", "uso", "sim, uso")),
            Opcao("aceita", "aceito usar", ("aceito", "sim", "pode ser", "topo")),
            Opcao("nao", "não quero", ("nao", "nao quero", "n")),
        )),
    )),
    Secao("Simulados e discursiva", (
        Campo("simulado_a_cada_semanas",
              "Um simulado completo leva o tempo da prova ({DURACAO}). A cada quantas semanas "
              "dá para reservar esse bloco?", "inteiro", minimo=1, maximo=12,
              ajuda="um número de 1 a 12"),
        Campo("simulado_curto", "Quer também simulados curtos, de uma matéria só?", "simnao",
              SIM_NAO),
        Campo("discursiva_ja_treinou", "Já treinou a prova discursiva (redação)?", "simnao",
              SIM_NAO, so_com_discursiva=True),
        Campo("discursiva_por_semana", "Topa escrever um texto por semana?", "simnao", SIM_NAO,
              so_com_discursiva=True),
    )),
    Secao("Meta", (
        Campo("meta", "Qual é a sua meta?", "opcao", (
            Opcao("passar-nesta", "passar nesta edição", ("passar", "aprovacao", "nesta")),
            Opcao("ganhar-base", "ganhar base para a próxima", ("base", "proxima", "treinar")),
        ), dono=CARGO),
        Campo("observacoes", "O que atrapalha ou ajuda o seu estudo? (sono, cansaço, "
              "ansiedade…)", "texto", obrigatorio=False, ajuda="opcional"),
    )),
    # Por último, para não mudar a numeração das perguntas da versão 1 do questionário.
    # Opcional e com "não" como padrão: o site da casa abre em qualquer aparelho da rede,
    # sem senha, e o plano e os simulados são dado pessoal — sem um "sim" escrito, nada
    # da pessoa vai para lá (a `concurso-publica` lê esta linha e só ela).
    Secao("Site de estudo", (
        Campo("publicar_no_site",
              "Quer ver o seu plano, o painel e os simulados no site de estudo da casa? "
              "Ele abre em qualquer aparelho ligado à rede de casa, sem senha.", "simnao",
              SIM_NAO, obrigatorio=False, canonico=True,
              ajuda="opcional; sem resposta, nada seu vai para o site"),
    )),
)


def campos(com_discursiva: bool = True, dono: str | None = None) -> list[Campo]:
    return [c for s in SECOES for c in s.campos
            if (com_discursiva or not c.so_com_discursiva) and dono in (None, c.dono)]


def _secoes(dono: str | None) -> list[Secao]:
    """As seções com o que é do `dono` (None: todas, a ordem de sempre)."""
    saida = []
    for s in SECOES:
        if s.materias:
            if dono in (None, CARGO):
                saida.append(s)
            continue
        cs = tuple(c for c in s.campos if dono in (None, c.dono))
        if cs:
            saida.append(Secao(s.titulo, cs))
    return saida


def dono_do_texto(texto: str) -> str | None:
    """De quem é a nota: CARGO (perfil do cargo), PESSOA (perfil da pessoa) ou None — a
    nota de antes da divisão, com tudo (questionário até a versão 2)."""
    frente, _ = partes(texto)
    if _frontmatter_valor(frente, "tipo") == TIPO_PERFIL_CARGO:
        return CARGO
    return None if _frontmatter_valor(frente, "cargo") else PESSOA


CAMPO_POR_ID = {c.id: c for c in campos()}


# --------------------------------------------------------------------------- #
# geração
# --------------------------------------------------------------------------- #
def _contexto(meta: dict) -> dict:
    banca = str(meta.get("banca") or "").strip() or "banca deste concurso"
    duracao = duracao_da_prova(meta) or "o tempo da prova"
    return {"BANCA": banca, "DURACAO": duracao}


def _pergunta(c: Campo, ctx: dict) -> str:
    return c.pergunta.replace("{BANCA}", ctx["BANCA"]).replace("{DURACAO}", ctx["DURACAO"])


def _opcoes_legiveis(c: Campo, com_valor: bool) -> str:
    if c.tipo not in ("opcao", "opcoes") or not c.opcoes:
        return ""
    if com_valor:
        return " · ".join(f"`{o.valor}` ({o.rotulo})" if o.valor != o.rotulo else f"`{o.valor}`"
                          for o in c.opcoes)
    return " · ".join(o.rotulo for o in c.opcoes)


def corpo_md(meta: dict, cargo: str, dono: str | None = None) -> str:
    """As perguntas na forma da nota do vault. Regra de layout mora no gerador."""
    ctx = _contexto(meta)
    com_disc = discursiva_presente(meta, cargo)
    linhas: list[str] = []
    n = 0
    for s in _secoes(dono):
        if s.materias:
            linhas += [f"## {s.titulo}", "",
                       "Para cada matéria: o seu **nível hoje** (0 nunca vi · 1 vi há tempo · "
                       "2 sei o básico · 3 domino) e se **gosta** dela (sim/não).", "",
                       "| Matéria | Nível hoje (0 a 3) | Gosta? (sim/não) |", "|---|---|---|"]
            for m in materias_do_cargo(meta, cargo):
                linhas.append(f"| {m['nome']} <!-- materia:{m['materia_id']} --> | | |")
            linhas.append("")
            continue
        cs = [c for c in s.campos if com_disc or not c.so_com_discursiva]
        if not cs:
            continue
        linhas += [f"## {s.titulo}", ""]
        for c in cs:
            n += 1
            linhas += _bloco_do_campo(c, n, ctx)
    # só as quebras: `rstrip()` comia o espaço depois do último `campo::`
    return "\n".join(linhas).rstrip("\n") + "\n"


def _bloco_do_campo(c: Campo, n: int, ctx: dict, valor: str = "") -> list[str]:
    """As linhas de uma pergunta na nota: o enunciado numerado, as opções e a linha
    `campo::`. Uma fonte só para a nota nova e para a pergunta acrescentada depois."""
    linhas = [f"**{n}. {_pergunta(c, ctx)}**"]
    dica = _opcoes_legiveis(c, com_valor=True)
    if c.tipo == "simnao":
        dica = "`sim` · `não`"
    extra = " — ".join(x for x in (dica, c.ajuda) if x)
    if extra:
        linhas.append(f"Opções: {extra}" if dica else extra[0].upper() + extra[1:])
    return linhas + [f"{c.id}:: {valor}".rstrip() if valor else f"{c.id}:: ", ""]


def _secao_do_campo(cid: str) -> Secao:
    return next(s for s in SECOES if any(c.id == cid for c in s.campos))


def _acrescentar_campo(linhas: list[str], c: Campo, valor: str) -> None:
    """Põe a pergunta que a nota não tem no fim da seção dela (ou numa seção nova, no
    fim da nota), com o número seguinte ao maior que a nota já usa. É o caminho de um
    perfil criado numa versão anterior do questionário: as respostas dadas ficam onde
    estão, e só a linha que falta é escrita."""
    numeros = [int(m.group(1)) for l in linhas if (m := re.match(r"^\*\*(\d+)\. ", l))]
    bloco = _bloco_do_campo(c, max(numeros, default=0) + 1, _contexto({}), valor)
    titulo = f"## {_secao_do_campo(c.id).titulo}"
    if titulo in linhas:
        i = linhas.index(titulo) + 1
        while i < len(linhas) and not linhas[i].startswith("## "):
            i += 1
        while i > 0 and not linhas[i - 1].strip():      # depois do último texto da seção
            i -= 1
    else:
        while linhas and not linhas[-1].strip():
            linhas.pop()
        linhas += ["", titulo]
        i = len(linhas)
    # a linha em branco que separa a pergunta da seguinte já existe, a não ser no fim
    linhas[i:i] = [""] + bloco[:-1] + ([] if i < len(linhas) else [""])


def texto_para_mensagem(meta: dict, cargo: str, dono: str | None = None) -> str:
    """O mesmo questionário, sem marcação: para mandar por mensagem a quem não usa o
    Obsidian. A numeração é a do `roteiro` — a resposta volta como "4: 10 a 15". Com
    `dono=CARGO`, só o que é do cargo: quem já tem o perfil pessoal (de outro concurso)
    não responde a rotina de novo."""
    ctx = _contexto(meta)
    com_disc = discursiva_presente(meta, cargo)
    orgao = meta.get("orgao_sigla") or meta.get("orgao") or ""
    out = [f"Questionário de estudo — {orgao} · {cargo}".strip(), "",
           "Responda cada pergunta com o número na frente (ex.: \"3: de 10 a 15 h\").", ""]
    n = 0
    for s in _secoes(dono):
        out.append(s.titulo.upper())
        if s.materias:
            out.append("Para cada matéria, diga o seu nível hoje (0 nunca vi · 1 vi há tempo · "
                       "2 sei o básico · 3 domino) e se gosta dela (sim/não):")
            for m in materias_do_cargo(meta, cargo):
                out.append(f"  - {m['nome']}:")
            out.append("")
            continue
        for c in s.campos:
            if c.so_com_discursiva and not com_disc:
                continue
            n += 1
            out.append(f"{n}. {_pergunta(c, ctx)}")
            dica = _opcoes_legiveis(c, com_valor=False) or ("sim · não" if c.tipo == "simnao" else "")
            extra = " — ".join(x for x in (dica, c.ajuda) if x)
            if extra:
                out.append(f"   ({extra})")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def roteiro(meta: dict, cargo: str, dono: str | None = None) -> dict:
    """A numeração da mensagem, em dado: qual campo é a pergunta N e quais opções ela
    aceita. É o que o agente usa para transcrever a resposta que chegou por mensagem —
    a numeração muda com o cargo (sem discursiva, as perguntas dela somem)."""
    ctx = _contexto(meta)
    com_disc = discursiva_presente(meta, cargo)
    perguntas, n = [], 0
    for c in campos(com_disc, dono):
        n += 1
        perguntas.append({"n": n, "campo": c.id, "pergunta": _pergunta(c, ctx), "tipo": c.tipo,
                          "dono": c.dono,
                          "obrigatorio": c.obrigatorio,
                          "opcoes": ([{"valor": o.valor, "rotulo": o.rotulo} for o in c.opcoes]
                                     if c.tipo in ("opcao", "opcoes", "simnao") else [])})
    return {"cargo": cargo, "questionario_versao": QUESTIONARIO_VERSAO, "perguntas": perguntas,
            "materias": materias_do_cargo(meta, cargo) if dono in (None, CARGO) else [],
            "niveis": NIVEIS}


# --------------------------------------------------------------------------- #
# normalização
# --------------------------------------------------------------------------- #
def _norm(s: str) -> str:
    s = sem_acento(str(s)).lower().strip().strip(".!")
    s = re.sub(r"[`*_]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s


def _forma(s: str) -> str:
    """Forma de comparação: "de 5 a 10 horas", "5 a 10h" e "5 a 10 h" são a mesma
    resposta. Aplicada dos dois lados — à resposta e às opções."""
    s = _norm(s)
    s = re.sub(r"^(de|uns|umas|cerca de|mais ou menos)\s+", "", s)
    s = re.sub(r"\bhoras?\b", "h", s)
    s = re.sub(r"\bminutos?\b", "min", s)
    return re.sub(r"\s+(h|min)\b", r"\1", s).strip()


def _casar_opcao(c: Campo, bruto: str) -> str | None:
    alvo = _forma(bruto)
    if c.tipo == "simnao":
        alvo = alvo.split(",")[0].strip()
    for o in c.opcoes:
        formas = {_forma(x) for x in (o.valor, o.rotulo, *o.aliases)}
        if alvo in formas:
            return o.valor
    return None


def _datas(bruto: str, referencia: date) -> tuple[list[list[str]], list[str]]:
    """'24/12 a 01/01; 15/02' → [[2026-12-24, 2027-01-01], [2027-02-15, 2027-02-15]].

    Sem ano, vale a próxima ocorrência a partir da `referencia` (o dia do perfil): quem
    escreve uma data que não vai estudar fala do futuro. Pedaço que não é data volta em
    `ruins` e vira pendência — data inventada é pior que data ausente.
    """
    t = _norm(bruto)
    if t in ("", "nenhuma", "nenhum", "nao", "nada", "-", "nao sei", "sem datas"):
        return [], []
    faixas, ruins = [], []
    for pedaco in re.split(r"[;,]|\s+e\s+", t):
        pedaco = pedaco.strip()
        if not pedaco:
            continue
        m = re.fullmatch(r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?)(?:\s*(?:a|ate|-|–)\s*"
                         r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?))?", pedaco)
        if not m:
            ruins.append(pedaco)
            continue
        try:
            ini = _data(m.group(1), referencia)
            fim = _data(m.group(2), ini) if m.group(2) else ini
        except ValueError:
            ruins.append(pedaco)
            continue
        if fim < ini:
            ruins.append(pedaco)
            continue
        faixas.append([ini.isoformat(), fim.isoformat()])
    return faixas, ruins


def _data(s: str, depois_de: date) -> date:
    partes_ = [int(x) for x in s.split("/")]
    d, m = partes_[0], partes_[1]
    if len(partes_) == 3:
        a = partes_[2] + (2000 if partes_[2] < 100 else 0)
        return date(a, m, d)
    cand = date(depois_de.year, m, d)
    return cand if cand >= depois_de else date(depois_de.year + 1, m, d)


def normalizar(c: Campo, bruto: str, referencia: date) -> tuple[object, str]:
    """(valor, problema). Vazio: (None, "") — se é pendência quem decide é `ler`."""
    if not str(bruto).strip():
        return None, ""
    if c.tipo == "texto":
        return str(bruto).strip(), ""
    if c.tipo in ("opcao", "simnao"):
        v = _casar_opcao(c, bruto)
        return (v, "") if v else (None, f"fora das opções: {bruto!r}")
    if c.tipo == "opcoes":
        valores, ruins = [], []
        for pedaco in re.split(r"[,;/]|\s+e\s+", str(bruto)):
            if not pedaco.strip():
                continue
            v = _casar_opcao(c, pedaco)
            if v is None:
                ruins.append(pedaco.strip())
            elif v not in valores:
                valores.append(v)
        if ruins:
            return None, f"fora das opções: {', '.join(repr(r) for r in ruins)}"
        return valores, ""
    if c.tipo == "inteiro":
        nums = re.findall(r"\d+", str(bruto))
        if len(nums) != 1:
            return None, f"esperado um número de {c.minimo} a {c.maximo}: {bruto!r}"
        n = int(nums[0])
        if not c.minimo <= n <= c.maximo:
            return None, f"esperado um número de {c.minimo} a {c.maximo}: {bruto!r}"
        return n, ""
    if c.tipo == "datas":
        faixas, ruins = _datas(str(bruto), referencia)
        if ruins:
            return None, f"não entendi como data: {', '.join(repr(r) for r in ruins)}"
        return faixas, ""
    raise ValueError(f"tipo de campo desconhecido: {c.tipo}")


def normalizar_nivel(bruto: str) -> tuple[int | None, str]:
    t = _norm(bruto)
    if not t:
        return None, ""
    m = re.fullmatch(r"([0-3])(?:\s*[-–(:].*|\s+.*)?", t)
    if m:
        return int(m.group(1)), ""
    for n, rotulo in NIVEIS.items():
        if t == _norm(rotulo):
            return n, ""
    return None, f"nível fora de 0 a 3: {bruto!r}"


def normalizar_gosta(bruto: str) -> tuple[str | None, str]:
    if not _norm(bruto):
        return None, ""
    v = _casar_opcao(Campo("gosta", "", "simnao", SIM_NAO), bruto)
    return (v, "") if v else (None, f"esperado sim ou não: {bruto!r}")


# --------------------------------------------------------------------------- #
# leitura
# --------------------------------------------------------------------------- #
def _frontmatter_valor(frente: str, chave: str) -> str:
    m = re.search(rf"^{chave}:[ \t]*\"?([^\"\n]*)\"?[ \t]*$", frente, re.M)
    return m.group(1).strip() if m else ""


def ler(texto: str) -> dict:
    """As respostas do perfil, normalizadas, e o que falta. Só lê o que está nas linhas
    `campo::` e na tabela: o resto da nota é da pessoa e não é contrato."""
    frente, corpo = partes(texto)
    try:
        referencia = date.fromisoformat(_frontmatter_valor(frente, "data")[:10])
    except ValueError:
        referencia = date.today()
    brutos: dict[str, str] = {}
    vistos_ids: list[str] = []
    materias: dict[str, dict] = {}
    pendencias: list[dict] = []
    for linha in corpo.splitlines():
        m = RE_CAMPO.match(linha)
        if m and m.group("id") in CAMPO_POR_ID:
            if m.group("id") in brutos:
                pendencias.append({"campo": m.group("id"), "problema": "linha repetida"})
            brutos[m.group("id")] = m.group("valor")
            vistos_ids.append(m.group("id"))
            continue
        m = RE_LINHA_MATERIA.match(linha)
        if m:
            materias[m.group("id")] = {"nome": m.group("nome").strip(),
                                       "_nivel": m.group("nivel").strip(),
                                       "_gosta": m.group("gosta").strip()}

    respostas: dict[str, object] = {}
    for cid in vistos_ids:
        c = CAMPO_POR_ID[cid]
        valor, problema = normalizar(c, brutos[cid], referencia)
        respostas[cid] = valor
        if problema:
            pendencias.append({"campo": cid, "problema": problema})
        elif valor is None and c.obrigatorio:
            pendencias.append({"campo": cid, "problema": "sem resposta"})

    saida_materias = {}
    for mid, m in materias.items():
        nivel, p1 = normalizar_nivel(m["_nivel"])
        gosta, p2 = normalizar_gosta(m["_gosta"])
        saida_materias[mid] = {"nome": m["nome"], "nivel": nivel, "gosta": gosta}
        if p1:
            pendencias.append({"materia": mid, "problema": p1})
        elif nivel is None:
            pendencias.append({"materia": mid, "problema": "nível sem resposta"})
        if p2:
            pendencias.append({"materia": mid, "problema": p2})

    dono = dono_do_texto(texto)
    return {
        "pessoa": _frontmatter_valor(frente, "pessoa"),
        "concurso": _frontmatter_valor(frente, "concurso"),
        "cargo": _frontmatter_valor(frente, "cargo"),
        "questionario_versao": _frontmatter_valor(frente, "questionario_versao"),
        "status": _frontmatter_valor(frente, "status"),
        "dono": dono,
        "respostas": respostas,
        "materias": saida_materias,
        "pendencias": pendencias,
        # o perfil da pessoa não tem tabela de matérias: ela é do cargo
        "completo": not pendencias and (dono == PESSOA or bool(saida_materias)),
    }


def ler_juntos(texto_pessoa: str, texto_cargo: str) -> dict:
    """O perfil da pessoa e o do cargo lidos como um só — o formato de `ler`, que é o que
    o planejador consome. Cada pendência diz de que nota é (`nota`)."""
    a, b = ler(texto_pessoa), ler(texto_cargo)
    return {
        "pessoa": b["pessoa"] or a["pessoa"], "concurso": b["concurso"], "cargo": b["cargo"],
        "questionario_versao": a["questionario_versao"], "status": a["status"],
        "status_do_cargo": b["status"], "dono": None,
        "respostas": {**a["respostas"], **b["respostas"]},
        "materias": b["materias"],
        "pendencias": [dict(x, nota=ARQ_PERFIL) for x in a["pendencias"]]
        + [dict(x, nota=ARQ_PERFIL_CARGO) for x in b["pendencias"]],
        "completo": a["completo"] and b["completo"],
    }


def ler_da_pessoa(pessoa_dir: Path, inscricao: dict | None = None,
                  escolha: str | None = None) -> dict:
    """O perfil inteiro de uma pessoa: o dela e o da inscrição (a dada, a que `escolha`
    nomeia — `CONCURSO/CARGO` — ou a única)."""
    insc = inscricao or inscricao_unica(pessoa_dir, escolha)
    return ler_juntos((pessoa_dir / ARQ_PERFIL).read_text(encoding="utf-8"),
                      (insc["dir"] / ARQ_PERFIL_CARGO).read_text(encoding="utf-8"))


def dividir_respostas(respostas: dict) -> dict[str, dict]:
    """{PESSOA: respostas, CARGO: respostas} — cada resposta para a nota dona dela. Campo
    desconhecido vai para a pessoa, onde a validação o recusa com o nome."""
    saida = {PESSOA: {"campos": {}, "materias": {}}, CARGO: {"campos": {}, "materias": {}}}
    for cid, v in (respostas.get("campos") or {}).items():
        c = CAMPO_POR_ID.get(cid)
        saida[c.dono if c else PESSOA]["campos"][cid] = v
    saida[CARGO]["materias"] = dict(respostas.get("materias") or {})
    return saida


def respostas_brutas(texto: str) -> dict:
    """As respostas como foram escritas, só as preenchidas, no formato que `preencher`
    aceita. Serve para levar um perfil de uma versão do concurso para a seguinte: o
    texto da pessoa vai como está, e a nova tabela de matérias recebe só os ids que
    existem nas duas."""
    _, corpo = partes(texto)
    out: dict = {"campos": {}, "materias": {}}
    for linha in corpo.splitlines():
        m = RE_CAMPO.match(linha)
        if m and m.group("id") in CAMPO_POR_ID and m.group("valor").strip():
            out["campos"][m.group("id")] = m.group("valor").strip()
            continue
        m = RE_LINHA_MATERIA.match(linha)
        if m:
            v = {k: m.group(k).strip() for k in ("nivel", "gosta") if m.group(k).strip()}
            if v:
                out["materias"][m.group("id")] = v
    return out


# --------------------------------------------------------------------------- #
# preenchimento
# --------------------------------------------------------------------------- #
def _valor_escrito(c: Campo, valor) -> str:
    """O valor como ele vai na linha `campo::` — legível para a pessoa e relido igual."""
    if c.canonico and (v := _casar_opcao(c, str(valor))):
        return next(o.rotulo for o in c.opcoes if o.valor == v)
    if isinstance(valor, list):
        return ", ".join(str(v) for v in valor)
    return str(valor).strip()


def planejar_preenchimento(texto: str, respostas: dict, forcar: bool,
                           com_discursiva: bool = False) -> tuple[str, list[dict]]:
    """(texto novo, operações). Não grava. Recusa (ErroPlaneja) resposta inválida, campo
    que o perfil não tem e matéria que a tabela não tem — antes de mudar uma linha.

    Pergunta que a nota não tem é acrescentada se for desta nota (do mesmo dono). A da
    discursiva só com `com_discursiva`: a ausência dela pode ser o cargo sem discursiva,
    e isso não se adivinha — quem chama sabe pelo `.meta.json` do cargo."""
    dono = dono_do_texto(texto)
    frente, corpo = partes(texto)
    try:
        referencia = date.fromisoformat(_frontmatter_valor(frente, "data")[:10])
    except ValueError:
        referencia = date.today()
    pedidos_campos = respostas.get("campos") or {}
    pedidos_materias = respostas.get("materias") or {}
    if not isinstance(pedidos_campos, dict) or not isinstance(pedidos_materias, dict):
        raise ErroPlaneja("respostas_invalidas", "o JSON tem de ter `campos` e `materias` como objetos")

    linhas = corpo.split("\n")
    pos_campo = {}
    pos_materia = {}
    for i, linha in enumerate(linhas):
        m = RE_CAMPO.match(linha)
        if m and m.group("id") in CAMPO_POR_ID:
            pos_campo[m.group("id")] = i
        m = RE_LINHA_MATERIA.match(linha)
        if m:
            pos_materia[m.group("id")] = i

    erros = []
    a_acrescentar = []
    for cid, valor in pedidos_campos.items():
        if cid not in pos_campo:
            # pergunta que veio numa versão posterior do questionário: a nota antiga não
            # tem a linha, e ela é acrescentada. A da discursiva, não — a ausência dela
            # pode ser o cargo sem discursiva, e isso não se adivinha.
            c = CAMPO_POR_ID.get(cid)
            if c is None or (c.so_com_discursiva and not com_discursiva):
                erros.append(f"campo {cid!r} não existe neste perfil")
                continue
            if dono is not None and c.dono != dono:
                erros.append(f"campo {cid!r} é do perfil "
                             f"{'do cargo' if c.dono == CARGO else 'da pessoa'}, não desta nota")
                continue
            a_acrescentar.append(cid)
        _, problema = normalizar(CAMPO_POR_ID[cid], _valor_escrito(CAMPO_POR_ID[cid], valor), referencia)
        if problema:
            erros.append(f"{cid}: {problema}")
    for mid, v in pedidos_materias.items():
        if mid not in pos_materia:
            erros.append(f"matéria {mid!r} não está na tabela deste perfil")
            continue
        if not isinstance(v, dict):
            erros.append(f"matéria {mid!r}: esperado objeto com `nivel` e `gosta`")
            continue
        if "nivel" in v and normalizar_nivel(str(v["nivel"]))[1]:
            erros.append(f"{mid}: {normalizar_nivel(str(v['nivel']))[1]}")
        if "gosta" in v and normalizar_gosta(str(v["gosta"]))[1]:
            erros.append(f"{mid}: {normalizar_gosta(str(v['gosta']))[1]}")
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

    for cid, valor in pedidos_campos.items():
        if cid in a_acrescentar:
            continue
        i = pos_campo[cid]
        atual = RE_CAMPO.match(linhas[i]).group("valor")
        novo = _valor_escrito(CAMPO_POR_ID[cid], valor)
        if decidir(cid, atual, novo) == "A-FAZER":
            linhas[i] = f"{cid}:: {novo}"
    for mid, v in pedidos_materias.items():
        i = pos_materia[mid]
        m = RE_LINHA_MATERIA.match(linhas[i])
        nivel, gosta = m.group("nivel").strip(), m.group("gosta").strip()
        if "nivel" in v and decidir(f"materia:{mid}:nivel", nivel, str(v["nivel"])) == "A-FAZER":
            nivel = str(v["nivel"])
        if "gosta" in v and decidir(f"materia:{mid}:gosta", gosta, str(v["gosta"])) == "A-FAZER":
            gosta = str(v["gosta"])
        linhas[i] = f"| {m.group('nome').strip()} <!-- materia:{mid} --> | {nivel} | {gosta} |"
    # por último: acrescentar desloca as linhas, e as trocas acima usam as posições lidas
    for cid in a_acrescentar:
        novo = _valor_escrito(CAMPO_POR_ID[cid], pedidos_campos[cid])
        decidir(cid, "", novo)
        ops[-1]["linha_nova"] = True
        _acrescentar_campo(linhas, CAMPO_POR_ID[cid], novo)

    novo_texto = frente + "\n".join(linhas)
    if any(op["status"] == "A-FAZER" for op in ops):
        novo_texto = _atualizar_frontmatter(novo_texto)
    return novo_texto, ops


def _atualizar_frontmatter(texto: str) -> str:
    """`status` passa a `ativo` quando o perfil fica completo; `data_atualizacao` sempre."""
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
def _cmd_questionario(a) -> int:
    concurso = Path(a.concurso_dir).expanduser().resolve()
    meta = ler_meta(concurso)
    if not meta:
        print(f"ERRO: {concurso} não tem .meta.json legível", file=sys.stderr)
        return SAIDA_RECUSADO
    if not materias_do_cargo(meta, a.cargo):
        print(f"ERRO: nenhuma matéria do .meta.json tem o cargo {a.cargo!r} em cargos_ids",
              file=sys.stderr)
        return SAIDA_RECUSADO
    if a.json:
        print(json.dumps(roteiro(meta, a.cargo, a.so), ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(texto_para_mensagem(meta, a.cargo, a.so))
    return SAIDA_OK


def _cmd_ler(a) -> int:
    p = Path(a.perfil).expanduser().resolve()
    try:
        if p.is_dir():
            if not e_pasta_da_pessoa(p):
                raise ErroPlaneja("pessoa_invalida", f"{p} não é a pasta de uma pessoa (_PESSOAS/{{PESSOA}}/)")
            lido = ler_da_pessoa(p, escolha=a.inscricao)
        else:
            lido = ler(p.read_text(encoding="utf-8"))
    except OSError as e:
        print(json.dumps({"erro": "perfil_ilegivel", "mensagem": str(e)}, ensure_ascii=False))
        return SAIDA_RECUSADO
    except ErroPlaneja as e:
        print(json.dumps(e.como_json(), ensure_ascii=False))
        return SAIDA_RECUSADO
    print(json.dumps(lido, ensure_ascii=False, indent=2))
    return SAIDA_OK


def _concursos_de(nota: Path) -> Path:
    """A pasta CONCURSOS de uma nota de perfil — a base do backup."""
    return nota.parents[2] if e_pasta_da_pessoa(nota.parent) else nota.parents[4]


def _alvos(p: Path, respostas: dict, escolha: str | None = None) -> list[tuple[Path, dict, bool]]:
    """[(nota, respostas dela, com_discursiva)]. Uma nota: tudo vai para ela. A pasta da
    pessoa: cada resposta para a nota dona dela — a da pessoa e a da inscrição (a única,
    ou a que `escolha` nomeia: com dois cargos, adivinhar gravaria no cargo errado)."""
    if not p.is_dir():
        return [(p, respostas, False)]
    if not e_pasta_da_pessoa(p):
        raise ErroPlaneja("pessoa_invalida", f"{p} não é a pasta de uma pessoa (_PESSOAS/{{PESSOA}}/)")
    insc = inscricao_unica(p, escolha)
    disc = discursiva_presente(ler_meta(insc["concurso_dir"]), insc["cargo"])
    partes_ = dividir_respostas(respostas)
    return [(p / ARQ_PERFIL, partes_[PESSOA], disc),
            (insc["dir"] / ARQ_PERFIL_CARGO, partes_[CARGO], disc)]


def _cmd_preencher(a) -> int:
    p = Path(a.perfil).expanduser().resolve()
    saida: dict = {"perfil": caminho_legivel(p), "aplicado": False}
    planos: list[tuple[Path, str, str, list[dict]]] = []
    try:
        try:
            respostas = json.loads(Path(a.respostas).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ErroPlaneja("entrada_ilegivel", str(e)) from e
        if not isinstance(respostas, dict):
            raise ErroPlaneja("respostas_invalidas", "o JSON de respostas tem de ser um objeto")
        # tudo planejado antes de gravar a primeira nota: uma recusa não deixa meio feito,
        # e a recusa diz o que há de errado nas duas notas, não só na primeira
        invalidas = []
        for nota, resp, disc in _alvos(p, respostas, a.inscricao):
            try:
                texto = nota.read_text(encoding="utf-8")
            except OSError as e:
                raise ErroPlaneja("entrada_ilegivel", str(e)) from e
            try:
                novo, ops = planejar_preenchimento(texto, resp, a.forcar, com_discursiva=disc)
            except ErroPlaneja as e:
                if e.codigo != "respostas_invalidas":
                    raise
                invalidas.append(str(e))
                continue
            planos.append((nota, texto, novo, ops))
        if invalidas:
            raise ErroPlaneja("respostas_invalidas", "; ".join(invalidas))
        ops = [dict(op, nota=caminho_legivel(n)) if len(planos) > 1 else op
               for n, _, _, os_ in planos for op in os_]
        saida["operacoes"] = ops
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("perfil-de-estudo"))
        if any(op["troca_resposta"] for op in ops):
            problema = recusa_do_backup_dir(_concursos_de(planos[0][0]), backup_dir)
            if problema:
                raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
        if a.aplicar:
            for nota, texto, novo, os_ in planos:
                if novo == texto:
                    continue
                if any(op["troca_resposta"] for op in os_):
                    b = guardar_backup(nota, _concursos_de(nota), backup_dir.resolve())
                    b["backup"] = caminho_legivel(Path(b["backup"]))
                    saida.setdefault("backups", []).append(b)
                gravar_atomico(nota, novo)
                saida["aplicado"] = True
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO

    textos = [n.read_text(encoding="utf-8") if saida["aplicado"] else novo
              for n, _, novo, _ in planos]
    depois = ler_juntos(*textos) if len(textos) == 2 else ler(textos[0])
    saida["pendencias_depois"] = depois["pendencias"]
    saida["completo_depois"] = depois["completo"]
    divergiu = [f"{caminho_legivel(n)}: o arquivo gravado não é o que a simulação previu"
                for n, texto, novo, _ in planos
                if saida["aplicado"] and novo != texto and n.read_text(encoding="utf-8") != novo]
    if divergiu:
        saida["divergiu"] = divergiu
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    conflitos = sum(1 for op in ops if op["status"] == "CONFLITO")
    if conflitos:
        print(f"AVISO: {conflitos} resposta(s) já dada(s) e diferente(s) ficaram como estão "
              "(--forcar troca, com backup fora do vault)", file=sys.stderr)
    return SAIDA_DIVERGIU if divergiu else SAIDA_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("questionario", help="texto do questionário para mandar por mensagem")
    q.add_argument("--concurso-dir", required=True)
    q.add_argument("--cargo", required=True)
    q.add_argument("--json", action="store_true",
                   help="em vez do texto: número da pergunta → campo e opções (para transcrever)")
    q.add_argument("--so", choices=(PESSOA, CARGO),
                   help="só as perguntas da pessoa ou só as do cargo (quem já tem o perfil "
                        "pessoal, de outro concurso, responde só as do cargo)")
    q.set_defaults(func=_cmd_questionario)
    l_ = sub.add_parser("ler", help="respostas normalizadas e pendências (JSON)")
    l_.add_argument("perfil", help="uma nota de perfil, ou a pasta da pessoa (_PESSOAS/X): "
                                   "o perfil dela e o do cargo, juntos")
    l_.add_argument("--inscricao", help="CONCURSO/CARGO, com a pasta da pessoa inscrita em mais de um")
    l_.set_defaults(func=_cmd_ler)
    p = sub.add_parser("preencher", help="grava respostas de um JSON (simula por padrão)")
    p.add_argument("perfil", help="uma nota de perfil, ou a pasta da pessoa (_PESSOAS/X): cada "
                                  "resposta vai para a nota dona dela")
    p.add_argument("--respostas", required=True,
                   help='JSON: {"campos": {id: valor}, "materias": {id: {"nivel": n, "gosta": "sim"}}}')
    p.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    p.add_argument("--forcar", action="store_true",
                   help="troca resposta já dada (a versão anterior vai para o backup)")
    p.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-perfil-de-estudo")
    p.add_argument("--inscricao", help="CONCURSO/CARGO, com a pasta da pessoa inscrita em mais de um: "
                                       "o perfil do cargo que recebe as respostas do cargo")
    p.set_defaults(func=_cmd_preencher)
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())

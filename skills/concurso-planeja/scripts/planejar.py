#!/usr/bin/env python3
"""planejar.py — o plano de estudo de UMA pessoa para o período do check-in.

A aritmética é do script, não do modelo: a mesma entrada dá o mesmo plano, byte a byte.
Entradas — cada uma de onde a skill dona a grava:

    perfil.md            (esta skill) foco, Anki, simulado, discursiva, nível por matéria
    checkins/<período>   (esta skill) o tempo de cada dia; o que foi feito por mensagem
    .meta.json           (concurso-prep) a matriz da prova do cargo — sem ela, recusa
    mapas e assuntos     (concurso-prep / concurso-aprofunda) tópicos e o que ler
    planos/*.json + .md  (esta skill) o que já foi planejado e o que foi marcado

Não é grade fixa: é um CICLO, porque a rotina varia. Cada matéria recebe uma fatia das
sessões proporcional a `pontos na prova × (1 − domínio)`, com o domínio vindo do nível
que a pessoa declarou (0 → 0; 1 → 0,25; 2 → 0,5; 3 → 0,8). A escolha da próxima sessão
é pelo déficit — a matéria mais atrasada em relação à sua fatia, contando o que foi
FEITO nos planos anteriores e o que já entrou neste. Quem perdeu um dia não fica
"atrasado": o item não marcado simplesmente volta, de onde parou.

O que entra em cada dia, nesta ordem:
    revisões (+1, +7 e +30 dias do estudo feito; até 1/3 do dia, 15 min cada)
    correção do simulado (no dia seguinte a ele)
    revisão pedida no check-in (no primeiro dia com tempo)
    estudo: uma sessão do tamanho do foco declarado, por unidade (um assunto aprofundado
            do tópico, ou o tópico do mapa quando ainda não há assunto), seguida de
            questões da banca
    discursiva (uma a cada 7 dias, se o cargo tem e a pessoa topou), com o próximo tema de
            `07-DISCURSIVA/temas-provaveis.md` que a pessoa ainda não treinou (temas.py)
O simulado completo ocupa o dia inteiro, no dia com mais tempo a partir do vencimento
(`simulado_a_cada_semanas` desde o último feito — pela caixa do plano ou pelo resultado da
correção). De onde ele vem, nesta ordem: o simulado da pessoa montado e ainda não corrigido
(`simulados/SIM-NN/`, da concurso-simula); um a montar do banco de questões, se houver prova
de treino (a saída pede `montar_simulado`); uma prova anterior do cargo, inteira, em PDF.

A fase do estudo (fase.py: data da prova × faixas do `config.yml` da concurso-prep, a
partir do primeiro plano da pessoa) vai no cabeçalho e no JSON; nesta versão ela informa e
não muda o ciclo. `--orientacoes` põe no plano o texto curto que o agente escreveu para o
período — e só ele: o resto do plano é do script.

Simula por padrão (JSON com a agenda); `--aplicar` grava `planos/<início>--<fim>.md` e o
`.json` ao lado, que diz o que é cada item. Plano do período que já existe é `PULADO`;
`--forcar` regera com backup fora do vault — e é recusado se o plano já tem caixa
marcada, porque regerar apagaria o progresso.

Uso:
    python planejar.py <checkins/AAAA-MM-DD--AAAA-MM-DD.md> [--aplicar] [--forcar] [--hoje D]
                       [--orientacoes arquivo.md]

Código 0 = feito (ou nada a fazer); 1 = o resultado não é o que a simulação previu;
2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import checkin as ck                                        # noqa: E402
import conteudo                                             # noqa: E402
import fase as fs                                           # noqa: E402
import perfil as pf                                         # noqa: E402
import progresso                                            # noqa: E402
import simulados as sm                                      # noqa: E402
import temas as tm                                          # noqa: E402
from planeja_comum import (                                 # noqa: E402
    ARQ_PERFIL, ARQ_PERFIL_CARGO, ErroPlaneja, backup_dir_padrao, caminho_legivel,
    discursiva_presente, duracao_da_prova, gravar_atomico, guardar_backup, inscricao_unica,
    ler_meta, nome_do_cargo, partes, recusa_do_backup_dir, sha, tags_do_frontmatter,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
PLANEJADOR_VERSAO = 3
DOMINIO_POR_NIVEL = {0: 0.0, 1: 0.25, 2: 0.5, 3: 0.8}
REVISOES = (1, 7, 30)
HORIZONTE_DE_REVISAO = 60
MIN_REVISAO = 15
MIN_DISCURSIVA = 60
MIN_SESSAO = 30
FRACAO_DO_DIA_PARA_REVISAO = 3
TAMANHO_LOCALIZACAO = 100
ORIENTACOES_MAX_LINHAS = 12
ORIENTACOES_MAX_CARACTERES = 1500
CMD_MATRIZ = "python3 <concurso-prep>/scripts/matriz_prova.py {concurso} --cargo {cargo}"


# --------------------------------------------------------------------------- #
# entradas
# --------------------------------------------------------------------------- #
def carregar(checkin_md: Path, hoje: date) -> dict:
    """Tudo o que o plano lê, validado. Recusa (ErroPlaneja) antes de calcular nada."""
    try:
        texto_ck = checkin_md.read_text(encoding="utf-8")
    except OSError as e:
        raise ErroPlaneja("checkin_ilegivel", str(e)) from e
    pessoa_dir = checkin_md.parent.parent
    concurso_dir, cargo, pessoa = ck.validar_pessoa_dir(pessoa_dir)
    insc = inscricao_unica(pessoa_dir)
    lido = ck.ler(texto_ck)
    per = ck.periodo_do_nome(checkin_md.stem)
    if checkin_md.parent.name != ck.PASTA_CHECKINS or not per \
            or (lido["inicio"], lido["fim"]) != (per[0].isoformat(), per[1].isoformat()):
        raise ErroPlaneja("checkin_invalido",
                          f"{checkin_md.name}: o nome e o frontmatter têm de dizer o mesmo período "
                          f"(checkins/AAAA-MM-DD--AAAA-MM-DD.md) — crie com checkin.py novo")
    if not lido["completo"]:
        raise ErroPlaneja("checkin_incompleto",
                          "o check-in tem pendências: " + "; ".join(
                              f"{p.get('dia') or p.get('campo')}: {p['problema']}"
                              for p in lido["pendencias"]))
    inicio, fim = per
    outros = ck.sobrepostos(pessoa_dir, inicio, fim, ck.PASTA_PLANOS)
    if outros:
        raise ErroPlaneja("periodo_sobreposto", f"o período cruza planos/{', '.join(outros)}")

    texto_pf = (pessoa_dir / ARQ_PERFIL).read_text(encoding="utf-8")
    texto_pc = (insc["dir"] / ARQ_PERFIL_CARGO).read_text(encoding="utf-8")
    perfil = pf.ler_juntos(texto_pf, texto_pc)
    if not perfil["completo"]:
        raise ErroPlaneja("perfil_incompleto",
                          "o perfil tem pendências (perfil.py ler): " + "; ".join(
                              f"{p['nota']}, {p.get('campo') or p.get('materia')}: {p['problema']}"
                              for p in perfil["pendencias"]))
    meta = ler_meta(concurso_dir)
    matriz = conteudo.matriz_do_cargo(meta, cargo)
    if matriz is None:
        raise ErroPlaneja("sem_matriz",
                          f"o .meta.json não tem a matriz da prova de {cargo} — quantas questões e "
                          "quanto vale cada matéria. Grave com a concurso-prep: "
                          + CMD_MATRIZ.format(concurso=concurso_dir, cargo=cargo))
    sem_nivel = [m["materia_id"] for m in matriz["materias"]
                 if (perfil["materias"].get(m["materia_id"]) or {}).get("nivel") is None]
    if sem_nivel:
        raise ErroPlaneja("perfil_desatualizado",
                          "o perfil não tem o nível destas matérias da matriz: "
                          + ", ".join(sem_nivel) + " — pergunte à pessoa e grave com perfil.py")
    hist, avisos_hist = progresso.historico_da_cadeia(pessoa_dir, antes_de=inicio)
    comeco = min([date.fromisoformat(it["data"]) for it in hist] + [inicio])
    fase, avisos_fase = fs.fase_do_periodo(meta, comeco, inicio, fim)
    # as tags do concurso e do cargo: as do perfil do cargo
    frente_pf, _ = partes(texto_pc)
    return {"fase": fase, "checkin_md": checkin_md, "checkin": lido, "pessoa_dir": pessoa_dir,
            "inscricao_dir": insc["dir"],
            "concurso_dir": concurso_dir, "cargo": cargo, "pessoa": pessoa, "inicio": inicio,
            "fim": fim, "perfil": perfil, "meta": meta, "matriz": matriz, "historico": hist,
            "avisos": list(avisos_hist) + avisos_fase, "tags": tags_do_frontmatter(frente_pf), "hoje": hoje,
            # o perfil são as duas notas: muda uma, muda a entrada
            "sha_perfil": hashlib.sha256((texto_pf + "\0" + texto_pc).encode()).hexdigest(),
            "sha_checkin": sha(checkin_md)}


def validar_orientacoes(texto: str) -> str:
    """O texto do agente para o período, limpo — ou recusa. Curto, sem título e sem caixa:
    o que há para marcar no plano é só o que o script pôs, com id."""
    linhas = [l.rstrip() for l in texto.strip().splitlines()]
    cheias = [l for l in linhas if l.strip()]
    if not cheias:
        raise ErroPlaneja("orientacoes_invalidas", "o arquivo de orientações está vazio")
    if len(cheias) > ORIENTACOES_MAX_LINHAS or len(texto.strip()) > ORIENTACOES_MAX_CARACTERES:
        raise ErroPlaneja("orientacoes_invalidas",
                          f"orientações longas demais (máx. {ORIENTACOES_MAX_LINHAS} linhas e "
                          f"{ORIENTACOES_MAX_CARACTERES} caracteres): é um recado, não um plano")
    for l in cheias:
        s = l.lstrip()
        if s.startswith("#") or "<!--" in s or s.startswith(("- [", "* [")) or s == "---":
            raise ErroPlaneja("orientacoes_invalidas",
                              f"linha não permitida nas orientações: \"{s[:60]}\" — sem título, "
                              "sem caixa de marcar, sem comentário e sem ---")
    return "\n".join(linhas)


# --------------------------------------------------------------------------- #
# texto
# --------------------------------------------------------------------------- #
def fmt_min(m: int) -> str:
    h, r = divmod(int(m), 60)
    if not h:
        return f"{r} min"
    return f"{h} h" + (f" {r:02d}" if r else "")


def fmt_num(x: float) -> str:
    return f"{x:g}".replace(".", ",")


NIVEL_LEGIVEL = {"padrao": "padrão", "detalhado": "detalhado"}


def _localizacao(texto: str) -> str:
    t = " ".join(texto.split())
    return t if len(t) <= TAMANHO_LOCALIZACAO else t[:TAMANHO_LOCALIZACAO - 1].rstrip() + "…"


class Redator:
    """As linhas do plano. Regra de layout mora aqui, num lugar só."""

    def __init__(self, ent: dict, nomes: dict[str, str]):
        self.c = ent["concurso_dir"]
        self.nomes = nomes
        self.anki = ent["perfil"]["respostas"].get("anki") in ("usa", "aceita")

    def _onde(self, u: dict) -> str:
        return f"{self.nomes.get(u['materia_id'], u['materia_id'])} · {u['topico_numero']}. {u['topico']}"

    def estudo(self, u: dict, minutos: int) -> tuple[str, str]:
        cab = f"**Estudo** · {fmt_min(minutos)} — {self._onde(u)}"
        if u["estudo"]:
            a = u["estudo"]
            loc = f" — {_localizacao(a['localizacao'])}" if a["localizacao"] else ""
            corpo = (f": {conteudo.wikilink(a['caminho'], self.c, a['titulo'])} "
                     f"({NIVEL_LEGIVEL.get(a['nivel'], a['nivel'])}){loc}; depois, questões da "
                     "banca sobre o assunto")
            resumo = f"Estudo · {self.nomes.get(u['materia_id'])} · {a['titulo']}"
        else:
            corpo = (f": {conteudo.wikilink(u['mapa'], self.c, 'o tópico no mapa', u['cabecalho'])}"
                     " — ainda sem aprofundamento: siga os subtópicos e o material recomendado do "
                     "mapa; depois, questões da banca sobre o tópico")
            resumo = f"Estudo · {self.nomes.get(u['materia_id'])} · {u['topico']}"
        return cab + corpo, resumo

    def revisao(self, u: dict, etapa: int) -> tuple[str, str]:
        cab = f"**Revisão +{etapa}** · {fmt_min(MIN_REVISAO)} — {self._onde(u)}"
        if u["revisao"]:
            a = u["revisao"]
            partes_ = []
            if self.anki and a["flashcards_csv"]:
                partes_.append(conteudo.wikilink(a["flashcards_csv"], self.c, "cartões para o Anki"))
            elif a["flashcards_md"]:
                partes_.append(conteudo.wikilink(a["flashcards_md"], self.c, "cartões"))
            partes_.append(conteudo.wikilink(a["caminho"], self.c, f"resumo: {a['titulo']}"))
            corpo = ": " + " · ".join(partes_)
            alvo = a["titulo"]
        else:
            corpo = (": releia os subtópicos — "
                     + conteudo.wikilink(u["mapa"], self.c, "tópico no mapa", u["cabecalho"]))
            alvo = u["topico"]
        return cab + corpo, f"Revisão +{etapa} · {self.nomes.get(u['materia_id'])} · {alvo}"

    def simulado(self, minutos: int, prova: Path | None, banca: str, sim: dict | None = None,
                 montar: bool = False) -> tuple[str, str]:
        cab = f"**Simulado completo** · {fmt_min(minutos)} — "
        if sim is not None:
            cad = conteudo.wikilink(sim["pasta"] / "caderno.md", self.c, sim["id"])
            folha = conteudo.wikilink(sim["pasta"] / "folha-de-respostas.md", self.c, "folha de respostas")
            return (cab + f"{cad}: em tempo de prova, sem consulta, de uma vez. Marque na {folha} "
                          "(ou mande as letras por mensagem)", f"Simulado completo · {sim['id']}")
        if montar:
            return (cab + "o próximo simulado do banco de questões (monte antes do dia, pela "
                          "concurso-simula): em tempo de prova, sem consulta, de uma vez",
                    "Simulado completo · a montar")
        if prova is None:
            return (cab + f"uma prova anterior da {banca or 'banca'} para o cargo, em tempo de prova "
                          "e sem consulta (o vault não tem uma que você ainda não fez)",
                    "Simulado completo")
        gab = conteudo.gabarito_de(prova)
        corpo = (f"{conteudo.wikilink(prova, self.c, prova.stem)}: em tempo de prova, sem consulta, "
                 "de uma vez" + (f". O {conteudo.wikilink(gab, self.c, 'gabarito')} é para a "
                                 "correção" if gab else ""))
        return cab + corpo, f"Simulado completo · {prova.stem}"

    def correcao(self, minutos: int, sim: dict | None = None, do_banco: bool = False) -> tuple[str, str]:
        if sim is not None or do_banco:
            # o resultado ainda não existe: link para ele, clicado no Obsidian, criaria a nota
            # vazia — e o corretor tomaria o simulado por já corrigido. Linka-se a folha.
            qual = sim["id"] if sim is not None else "simulado"
            folha = (conteudo.wikilink(sim["pasta"] / "folha-de-respostas.md", self.c, "folha")
                     if sim is not None else "folha")
            return (f"**Correção do {qual}** · {fmt_min(minutos)} — corrija a {folha} pela "
                    "concurso-simula e, no resultado que ela grava ao lado, escreva a causa de cada "
                    "erro (conteudo, interpretacao, distracao ou tempo); depois releia os tópicos a "
                    "rever", f"Correção do {qual}")
        return (f"**Correção do simulado** · {fmt_min(minutos)} — confira com o gabarito, conte os "
                "acertos por matéria e anote cada erro com o motivo (conteúdo, interpretação, "
                "distração ou tempo)", "Correção do simulado")

    def pedida(self, minutos: int, texto: str) -> tuple[str, str]:
        return (f"**Revisão pedida** · {fmt_min(minutos)} — {texto}", f"Revisão pedida · {texto}")

    def discursiva(self, minutos: int, tema: dict | None, nota_temas: Path | None,
                   nota_criterios: Path | None) -> tuple[str, str]:
        criterios = (conteudo.wikilink(nota_criterios, self.c, "critérios da banca")
                     if nota_criterios else "critérios da banca")
        if tema is None:
            return (f"**Discursiva** · {fmt_min(minutos)} — escreva um texto com um tema provável "
                    f"do cargo, no formato e no limite de linhas da prova, e corrija pelos "
                    f"{criterios}", "Discursiva")
        return (f"**Discursiva** · {fmt_min(minutos)} — tema: «{tema['titulo']}» "
                f"({conteudo.wikilink(nota_temas, self.c, 'recorte e base')}). Escreva no formato "
                f"e no limite de linhas da prova e corrija pelos {criterios}",
                f"Discursiva · {tema['titulo']}")


# --------------------------------------------------------------------------- #
# o plano
# --------------------------------------------------------------------------- #
def planejar(ent: dict) -> dict:
    perfil, ck_lido = ent["perfil"]["respostas"], ent["checkin"]
    inicio, fim, cargo = ent["inicio"], ent["fim"], ent["cargo"]
    foco = int(perfil["foco_minutos"])
    pendencias: list[str] = []
    avisos: list[str] = list(ent["avisos"])

    materias = ent["matriz"]["materias"]
    nomes = {m["materia_id"]: m.get("nome") or m["materia_id"] for m in materias}
    red = Redator(ent, nomes)
    uns, av = conteudo.unidades(ent["concurso_dir"], cargo, materias)
    avisos += av
    ordem_unidade = {u["chave"]: i for i, u in enumerate(x for d in uns.values()
                                                          for x in d["unidades"])}
    por_chave = {u["chave"]: u for d in uns.values() for u in d["unidades"]}

    # --- dias e capacidade
    dias = [date.fromisoformat(d) for d in sorted(ck_lido["dias"])]
    cap = {d: ck_lido["dias"][d.isoformat()]["minutos"] or 0 for d in dias}
    sem_estudo = [(date.fromisoformat(a), date.fromisoformat(b))
                  for a, b in perfil.get("datas_sem_estudo") or []]
    for d in dias:
        if cap[d] and any(a <= d <= b for a, b in sem_estudo):
            avisos.append(f"{d:%d/%m} está nas datas sem estudo do perfil, mas o check-in deu "
                          f"{fmt_min(cap[d])}: vale o check-in")

    # --- o que já foi feito, na língua do conteúdo de hoje (tópico que ganhou assuntos
    # passa o estudo a eles; unidade que sumiu vira aviso, nunca silêncio)
    hist, sumidas = progresso.traduzir_para_o_conteudo(ent["historico"], set(por_chave))
    avisos += progresso.aviso_de_sumidas(sumidas)
    estudado_em: dict[str, date] = {}
    sessoes_feitas: dict[str, int] = {m["materia_id"]: 0 for m in materias}
    for it in hist:
        if it.get("tipo") == "estudo" and it["feito"]:
            u = it.get("unidade")
            estudado_em[u] = max(estudado_em.get(u, it["feito_em"]), it["feito_em"])
    # as sessões contam pelo histórico como foi feito: o tópico desdobrado foi UMA sessão
    for it in ent["historico"]:
        if it.get("tipo") == "estudo" and it["feito"]:
            if it.get("materia_id") in sessoes_feitas:
                sessoes_feitas[it["materia_id"]] += 1
    revisado = {(it.get("unidade"), it.get("etapa")): it["feito_em"] for it in hist
                if it.get("tipo") == "revisao" and it["feito"]}

    # revisões pendentes: uma por unidade estudada, no máximo. A etapa ATRASADA é
    # absorvida pela seguinte quando esta vence dentro do período (a +1 esquecida vira a
    # +7) — a que ainda não atrasou fica, porque a +1 é a do dia seguinte. Sem isso
    # a fila crescia sem limite — três revisões de 15 min por sessão de estudo não cabem
    # em 1/3 do dia. Passado o horizonte, a unidade sai das revisões: dali em diante ela
    # é cobrada pelas questões e pelos simulados.
    fila_rev: list[tuple[date, int, str, int]] = []
    fora_do_horizonte = 0
    for chave, d0 in estudado_em.items():
        if chave not in por_chave:
            continue
        if d0 + timedelta(days=HORIZONTE_DE_REVISAO) < inicio:
            fora_do_horizonte += 1
            continue
        feitas = [e for e in REVISOES if (revisado.get((chave, e)) or date.min) >= d0]
        pendentes = [e for e in REVISOES if e > max(feitas, default=0)]
        if not pendentes:
            continue
        while len(pendentes) > 1 and d0 + timedelta(days=pendentes[0]) < inicio \
                and d0 + timedelta(days=pendentes[1]) <= fim:
            pendentes.pop(0)
        etapa = pendentes[0]
        if d0 + timedelta(days=etapa) <= fim:
            fila_rev.append((d0 + timedelta(days=etapa), ordem_unidade[chave], chave, etapa))
    if fora_do_horizonte:
        avisos.append(f"{fora_do_horizonte} unidade(s) estudada(s) há mais de "
                      f"{HORIZONTE_DE_REVISAO} dias saíram das revisões")

    reservas: dict[date, list[tuple[str, int, dict]]] = {d: [] for d in dias}
    livre = dict(cap)

    # --- simulado completo
    dia_simulado = None
    montar_simulado = False
    dur = conteudo.duracao_em_minutos(duracao_da_prova(ent["meta"]))
    semanas = int(perfil.get("simulado_a_cada_semanas") or 0)
    feitos_sim = [it for it in hist if it.get("tipo") == "simulado" and it["feito"]]
    sims = sm.da_pasta(ent["inscricao_dir"])
    # o simulado corrigido conta como feito mesmo sem a caixa marcada no plano
    feitos_em = [it["feito_em"] for it in feitos_sim] + [
        s["feito_em"] for s in sm.da_cadeia(ent["inscricao_dir"])
        if s["escopo"] == "completo" and s["feito_em"] and s["feito_em"] < inicio]
    if semanas:
        planos_ini = [date.fromisoformat(it["data"]) for it in hist] or [inicio]
        base = max(feitos_em) if feitos_em else min(planos_ini + [inicio])
        vence = base + timedelta(days=7 * semanas)
        if vence <= fim:
            if dur is None:
                pendencias.append("simulado vencido, mas a duração da prova não está no "
                                  ".meta.json — não há como reservar o bloco")
            else:
                cands = [d for d in dias if d >= vence and cap[d] >= dur] or \
                        [d for d in dias if cap[d] >= dur]
                if not cands:
                    pendencias.append(f"simulado vencido em {vence:%d/%m}: nenhum dia do período "
                                      f"tem {fmt_min(dur)} — reserve um bloco no próximo check-in")
                else:
                    dia_simulado = max(cands, key=lambda d: (cap[d], -d.toordinal()))
                    # de onde vem: o simulado montado e não corrigido; senão, um a montar do
                    # banco (concurso-simula); senão, uma prova anterior inteira em PDF
                    pend = sm.pendente(sims)
                    do_banco = pend is None and sm.tem_banco_de_treino(ent["concurso_dir"])
                    prova = None
                    if pend is None and not do_banco:
                        usadas = {it.get("prova") for it in feitos_sim}
                        restantes = [p for p in conteudo.provas_anteriores(ent["concurso_dir"], cargo)
                                     if p.name not in usadas]
                        prova = restantes[0] if restantes else None
                        if prova is None:
                            pendencias.append("nenhuma prova anterior do cargo no vault que a pessoa "
                                              "ainda não tenha feito")
                    if do_banco:
                        montar_simulado = True
                    reservas[dia_simulado].append(("simulado", dur, {"prova": prova, "sim": pend,
                                                                     "montar": do_banco}))
                    livre[dia_simulado] = 0
                    seguinte = next((d for d in dias if d > dia_simulado
                                     and livre[d] >= MIN_SESSAO), None)
                    if seguinte is None:
                        pendencias.append("a correção do simulado não coube no período: faça-a "
                                          "no começo do próximo")
                    else:
                        m_cor = min(foco, livre[seguinte])
                        reservas[seguinte].append(("correcao", m_cor, {"sim": pend, "montar": do_banco}))
                        livre[seguinte] -= m_cor

    # --- discursiva: uma a cada bloco de 7 dias (o último, se tiver 4 dias ou mais), com o
    # próximo tema que a pessoa ainda não treinou, na ordem da nota de temas
    nota_temas, nota_criterios = conteudo.notas_de_discursiva(ent["concurso_dir"], cargo)
    lista_temas: list[dict] = []
    if nota_temas is not None:
        lidos = tm.ler_nota(nota_temas)
        lista_temas = lidos["temas"]
        avisos += [f"{tm.ARQ_TEMAS}: {p}" for p in lidos["problemas"]]
    treinado_em: dict[str, date] = {}
    for it in hist:
        if it.get("tipo") == "discursiva" and it["feito"] and it.get("tema_id"):
            treinado_em[it["tema_id"]] = max(treinado_em.get(it["tema_id"], it["feito_em"]),
                                             it["feito_em"])
    temas_aqui: set[str] = set()

    def proximo_tema() -> dict | None:
        livres = [t for t in lista_temas if t["id"] not in temas_aqui]
        novos = [t for t in livres if t["id"] not in treinado_em]
        if novos:
            return novos[0]
        if not livres:
            return None
        if not any("já foram treinados" in a for a in avisos):
            avisos.append(f"todos os {len(lista_temas)} temas de {tm.ARQ_TEMAS} já foram "
                          "treinados: recomeçando pelo treinado há mais tempo")
        return min(livres, key=lambda t: treinado_em.get(t["id"], date.min))

    if discursiva_presente(ent["meta"], cargo) and perfil.get("discursiva_por_semana") == "sim":
        for i in range(0, len(dias), 7):
            bloco = [d for d in dias[i:i + 7] if d != dia_simulado]
            if len(dias[i:i + 7]) < 4 and i:
                continue
            cands = [d for d in bloco if livre[d] >= MIN_DISCURSIVA]
            if not cands:
                pendencias.append(f"discursiva da semana de {dias[i]:%d/%m}: nenhum dia com "
                                  f"{fmt_min(MIN_DISCURSIVA)} livre")
                continue
            d = max(cands, key=lambda x: (livre[x], -x.toordinal()))
            tema = proximo_tema()
            if tema is not None:
                temas_aqui.add(tema["id"])
            reservas[d].append(("discursiva", MIN_DISCURSIVA, {"tema": tema}))
            livre[d] -= MIN_DISCURSIVA
        if any(x[0] == "discursiva" for r in reservas.values() for x in r) and not lista_temas:
            avisos.append(f"o cargo não tem temas em 07-DISCURSIVA/{tm.ARQ_TEMAS}: a discursiva "
                          "fica sem tema definido — peça os temas ao agente (temas.py gravar)")

    # --- o ciclo
    pontos = {m["materia_id"]: float(m["questoes"]) * float(m["valor_questao"]) for m in materias}
    dominio = {mid: DOMINIO_POR_NIVEL[ent["perfil"]["materias"][mid]["nivel"]] for mid in pontos}
    peso = {mid: pontos[mid] * (1 - dominio[mid]) for mid in pontos}
    planejadas = {mid: 0 for mid in pontos}
    nesta: set[str] = set()

    def proxima_unidade(mid: str) -> dict | None:
        for u in (uns.get(mid) or {}).get("unidades", []):
            if u["chave"] not in estudado_em and u["chave"] not in nesta:
                return u
        return None

    def escolher() -> dict | None:
        ativas = [mid for mid in pontos if peso[mid] > 0 and proxima_unidade(mid)]
        if not ativas:
            return None
        total_peso = sum(peso[m] for m in ativas)
        feitas = {m: sessoes_feitas[m] + planejadas[m] for m in ativas}
        s = sum(feitas.values())
        mid = max(ativas, key=lambda m: (peso[m] / total_peso * (s + 1) - feitas[m],
                                         -list(pontos).index(m)))
        return proxima_unidade(mid)

    # --- dia a dia
    itens: list[dict] = []
    agenda: dict[str, list[dict]] = {}
    pedida = ck_lido["rever"]
    sem_unidade = False
    for d in dias:
        do_dia: list[dict] = []

        def por(tipo: str, minutos: int, texto: tuple[str, str], **extra) -> None:
            do_dia.append(dict({"id": f"{d.isoformat()}.{len(do_dia) + 1}", "data": d.isoformat(),
                                "tipo": tipo, "minutos": minutos, "resumo": texto[1],
                                "_linha": texto[0]}, **extra))

        for tipo, minutos, extra in reservas[d]:
            if tipo == "simulado":
                p, sim = extra["prova"], extra["sim"]
                por("simulado", minutos, red.simulado(minutos, p, str(ent["meta"].get("banca") or ""),
                                                      sim, extra["montar"]),
                    prova=p.name if p else None, simulado=sim["id"] if sim else None)
        if d == dia_simulado:
            agenda[d.isoformat()] = do_dia
            itens += do_dia
            continue

        # revisões
        teto = max(MIN_REVISAO, cap[d] // FRACAO_DO_DIA_PARA_REVISAO // MIN_REVISAO * MIN_REVISAO)
        fila_rev.sort()
        while fila_rev and fila_rev[0][0] <= d and teto >= MIN_REVISAO and livre[d] >= MIN_REVISAO:
            _, _, chave, etapa = fila_rev.pop(0)
            por("revisao", MIN_REVISAO, red.revisao(por_chave[chave], etapa),
                materia_id=por_chave[chave]["materia_id"], unidade=chave, etapa=etapa)
            teto -= MIN_REVISAO
            livre[d] -= MIN_REVISAO
        for tipo, minutos, extra in reservas[d]:
            if tipo == "correcao":
                sim = extra.get("sim")
                por("correcao", minutos, red.correcao(minutos, sim, extra.get("montar", False)),
                    simulado=sim["id"] if sim else None)
        if pedida and livre[d] >= MIN_SESSAO:
            m_ped = min(foco, livre[d])
            por("revisao_pedida", m_ped, red.pedida(m_ped, pedida))
            livre[d] -= m_ped
            pedida = ""
        # estudo
        while livre[d] >= MIN_SESSAO:
            u = escolher()
            if u is None:
                sem_unidade = True
                break
            m_est = foco if livre[d] >= foco else livre[d]
            if 0 < livre[d] - m_est < MIN_SESSAO and livre[d] - m_est <= 15:
                m_est = livre[d]
            por("estudo", m_est, red.estudo(u, m_est), materia_id=u["materia_id"],
                unidade=u["chave"], topico_id=u["topico_id"], assunto=u["assunto"])
            nesta.add(u["chave"])
            planejadas[u["materia_id"]] += 1
            livre[d] -= m_est
            if d + timedelta(days=1) <= fim:
                fila_rev.append((d + timedelta(days=1), ordem_unidade[u["chave"]], u["chave"], 1))
        for tipo, minutos, extra in reservas[d]:
            if tipo == "discursiva":
                tema = extra["tema"]
                por("discursiva", minutos,
                    red.discursiva(minutos, tema, nota_temas, nota_criterios),
                    **({"tema_id": tema["id"], "tema": tema["titulo"]} if tema else {}))
        if cap[d] and not do_dia:
            avisos.append(f"{d:%d/%m}: {fmt_min(cap[d])} é pouco para uma sessão "
                          f"(mínimo {fmt_min(MIN_SESSAO)})")
        agenda[d.isoformat()] = do_dia
        itens += do_dia

    sobra = [x for x in fila_rev if x[0] <= fim]
    if sobra:
        pendencias.append(f"{len(sobra)} revisão(ões) vencida(s) não couberam: as que ainda "
                          "valerem entram no próximo plano (a atrasada é absorvida pela etapa "
                          "seguinte, nunca acumula)")
    if pedida:
        pendencias.append("a revisão pedida no check-in não coube em nenhum dia")
    if sem_unidade:
        avisos.append("todas as unidades do ciclo já foram estudadas: o tempo livre fica para "
                      "revisões, questões e simulados")

    ciclo = []
    for mid in pontos:
        total = len((uns.get(mid) or {}).get("unidades", []))
        ciclo.append({"materia_id": mid, "materia": nomes[mid], "pontos": round(pontos[mid], 2),
                      "nivel": ent["perfil"]["materias"][mid]["nivel"],
                      "peso": round(peso[mid], 3), "sessoes_neste_plano": planejadas[mid],
                      "unidades_estudadas": sum(1 for u in (uns.get(mid) or {}).get("unidades", [])
                                                if u["chave"] in estudado_em),
                      "unidades": total})
    return {"itens": itens, "agenda": agenda, "ciclo": ciclo, "pendencias": pendencias,
            "avisos": avisos, "montar_simulado": montar_simulado,
            "capacidade": {d.isoformat(): cap[d] for d in dias},
            "livre": {d.isoformat(): livre[d] for d in dias}}


# --------------------------------------------------------------------------- #
# saída
# --------------------------------------------------------------------------- #
def _cabecalho_dia(d: date, minutos: int, horario: str) -> str:
    rot = ck.rotulo_dia(d)
    rot = rot[0].upper() + rot[1:]
    if not minutos:
        return f"## {rot} · sem estudo"
    return f"## {rot} · {fmt_min(minutos)}" + (f" ({horario})" if horario else "")


def _prova(meta: dict, hoje: date, fase: dict | None = None) -> str:
    d = fs.data_da_prova(meta)
    if d is None:
        return ("sem data de prova" + (" (concurso previsto)" if meta.get("modo") == "previsto"
                                       else "") + ": sem fase")
    txt = f"prova em {d:%d/%m/%Y} (faltam {(d - hoje).days} dias)"
    if fase:
        txt += (f" · fase {fase['numero']} de {fase['de']}: {fase['nome']}, até "
                f"{date.fromisoformat(fase['fim']):%d/%m}")
        if fase.get("muda_em"):
            txt += (f" — a partir de {date.fromisoformat(fase['muda_em']['dia']):%d/%m}, "
                    f"{fase['muda_em']['nome']}")
    return txt


def render_md(ent: dict, res: dict) -> str:
    inicio, fim = ent["inicio"], ent["fim"]
    total = sum(it["minutos"] for it in res["itens"])
    n_dias = sum(1 for v in res["capacidade"].values() if v)
    ck_rel = Path(ck.PASTA_CHECKINS) / ent["checkin_md"].stem
    frente = ["---", "tipo: plano-de-estudo", f"pessoa: {ent['pessoa']}",
              f"concurso: {ent['concurso_dir'].name}", f"cargo: {ent['cargo']}",
              f"inicio: {inicio.isoformat()}", f"fim: {fim.isoformat()}",
              f"checkin: \"{conteudo.wikilink(ent['pessoa_dir'] / ck_rel.with_suffix('.md'), ent['concurso_dir'])}\"",
              f"planejador_versao: {PLANEJADOR_VERSAO}", f"data: {ent['hoje'].isoformat()}",
              "tags:", *[f"  - {t}" for t in ent["tags"]], "---", ""]
    orgao = ent["meta"].get("orgao_sigla") or ent["concurso_dir"].name
    out = [f"# Plano de estudo — {inicio:%d/%m} a {fim:%d/%m}", "",
           f"> {orgao} · {nome_do_cargo(ent['meta'], ent['cargo'])} · {fmt_min(total)} planejadas em {n_dias} dia(s) · "
           f"{_prova(ent['meta'], ent['hoje'], ent['fase'])}", "",
           "Marque a caixa quando terminar. O que ficar sem marcar volta no próximo plano, de "
           "onde parou — nada fica \"atrasado\". Não apague os comentários no fim das linhas: "
           "é por eles que o próximo plano sabe o que foi feito.", ""]
    if ent.get("orientacoes"):
        out += ["## Orientações do período", "", ent["orientacoes"], ""]
    for d_iso, do_dia in res["agenda"].items():
        d = date.fromisoformat(d_iso)
        out.append(_cabecalho_dia(d, res["capacidade"][d_iso],
                                  ent["checkin"]["dias"][d_iso]["horario"]))
        out.append("")
        for it in do_dia:
            out.append(f"- [ ] {it['_linha']} <!-- plano:{it['id']} -->")
        if do_dia:
            out.append("")
    out += ["## Ciclo do período", "",
            "| Matéria | Pontos na prova | Seu nível | Sessões neste plano | Unidades estudadas |",
            "|---|---|---|---|---|"]
    for c in res["ciclo"]:
        out.append(f"| {c['materia']} | {fmt_num(c['pontos'])} | {c['nivel']} | "
                   f"{c['sessoes_neste_plano']} | {c['unidades_estudadas']} de {c['unidades']} |")
    out.append("")
    if res["pendencias"]:
        out += ["## O que não coube", ""] + [f"- {p}" for p in res["pendencias"]] + [""]
    if res["avisos"]:
        out += ["## Observações", ""] + [f"- {a}" for a in res["avisos"]] + [""]
    return "\n".join(frente + out).rstrip("\n") + "\n"


def render_json(ent: dict, res: dict) -> str:
    itens = [{k: v for k, v in it.items() if not k.startswith("_")} for it in res["itens"]]
    dados = {"planejador_versao": PLANEJADOR_VERSAO, "pessoa": ent["pessoa"],
             "concurso": ent["concurso_dir"].name, "cargo": ent["cargo"],
             "inicio": ent["inicio"].isoformat(), "fim": ent["fim"].isoformat(),
             "data": ent["hoje"].isoformat(),
             "entradas": {"perfil_sha256": ent["sha_perfil"], "checkin_sha256": ent["sha_checkin"],
                          "matriz_gravada_em": ent["matriz"].get("gravado_em"),
                          "orientacoes_sha256": (hashlib.sha256(ent["orientacoes"].encode())
                                                 .hexdigest() if ent.get("orientacoes") else None)},
             "fase": ent["fase"], "itens": itens, "ciclo": res["ciclo"], "pendencias": res["pendencias"]}
    return json.dumps(dados, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("checkin", help="checkins/AAAA-MM-DD--AAAA-MM-DD.md da pessoa")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true",
                    help="regera o plano do período (recusado se ele já tem caixa marcada)")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-plano-de-estudo")
    ap.add_argument("--hoje", help="data do plano (padrão: hoje)")
    ap.add_argument("--orientacoes",
                    help="arquivo com o recado do agente para o período (curto, sem título)")
    a = ap.parse_args(argv)
    checkin_md = Path(a.checkin).expanduser().resolve()
    saida: dict = {"checkin": caminho_legivel(checkin_md), "aplicado": False}
    try:
        try:
            hoje = date.fromisoformat(a.hoje) if a.hoje else date.today()
        except ValueError as e:
            raise ErroPlaneja("data_invalida", str(e)) from e
        ent = carregar(checkin_md, hoje)
        if a.orientacoes:
            try:
                bruto = Path(a.orientacoes).expanduser().read_text(encoding="utf-8")
            except OSError as e:
                raise ErroPlaneja("orientacoes_invalidas", str(e)) from e
            ent["orientacoes"] = validar_orientacoes(bruto)
        res = planejar(ent)
        md, js = render_md(ent, res), render_json(ent, res)
        destino = ent["pessoa_dir"] / ck.PASTA_PLANOS / f"{checkin_md.stem}.md"
        destino_js = destino.with_suffix(".json")
        saida.update({"pessoa": ent["pessoa"], "concurso": ent["concurso_dir"].name,
                      "cargo": ent["cargo"], "plano": caminho_legivel(destino)})
        existe = destino.exists() or destino_js.exists()
        if existe and not a.forcar:
            saida["status"] = "PULADO"
            saida["motivo"] = "o plano deste período já existe (--forcar regera, com backup)"
        else:
            saida["status"] = "A-FAZER"
        if existe and a.forcar:
            marcadas = [i for i, m in progresso.marcas_do_plano(destino).items() if m["feito"]]
            if marcadas:
                raise ErroPlaneja("plano_com_progresso",
                                  f"o plano já tem {len(marcadas)} item(ns) marcado(s): regerar "
                                  "apagaria o progresso. Faça um check-in para o período seguinte")
        backup_dir = (Path(a.backup_dir).expanduser() if a.backup_dir
                      else backup_dir_padrao("plano-de-estudo"))
        if existe and a.forcar and (problema := recusa_do_backup_dir(ent["concurso_dir"], backup_dir)):
            raise ErroPlaneja("backup_dir_recusado", f"--backup-dir {problema}")
        if a.aplicar and saida["status"] == "A-FAZER":
            if existe:
                saida["backup"] = [dict(b, backup=caminho_legivel(Path(b["backup"])))
                                   for b in (guardar_backup(f, ent["concurso_dir"].parent,
                                                            backup_dir.resolve())
                                             for f in (destino, destino_js) if f.exists())]
            gravar_atomico(destino_js, js)
            gravar_atomico(destino, md)
            saida["aplicado"] = True
            if destino.read_text(encoding="utf-8") != md or destino_js.read_text(encoding="utf-8") != js:
                saida["divergiu"] = ["o arquivo gravado não é o que a simulação previu"]
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    por_tipo: dict[str, int] = {}
    for it in res["itens"]:
        por_tipo[it["tipo"]] = por_tipo.get(it["tipo"], 0) + 1
    saida.update({
        "resumo": {"minutos_planejados": sum(it["minutos"] for it in res["itens"]),
                   "minutos_declarados": sum(res["capacidade"].values()),
                   "itens_por_tipo": por_tipo},
        "agenda": {d: [f"{it['id']} {it['resumo']} ({fmt_min(it['minutos'])})" for it in do_dia]
                   for d, do_dia in res["agenda"].items()},
        "fase": ent["fase"], "ciclo": res["ciclo"], "pendencias": res["pendencias"],
        "avisos": res["avisos"]})
    if res["montar_simulado"]:
        saida["montar_simulado"] = ("o simulado vence no período e não há um montado: monte com a "
                                    "concurso-simula (montar_simulado.py) e simule o plano de novo, "
                                    "para ele apontar para o caderno")
    if saida.get("aplicado"):
        saida["proximo_passo"] = ("atualizar o painel: python3 <concurso-planeja>/scripts/painel.py "
                                  f"{caminho_legivel(ent['pessoa_dir'])} --aplicar")
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

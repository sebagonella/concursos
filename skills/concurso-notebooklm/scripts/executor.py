#!/usr/bin/env python3
"""
executor.py — junta plano e porta: cria o notebook, sobe as fontes, dispara, coleta
e confere.

Puro no sentido que importa: recebe a porta como argumento e nunca a constrói. Toda
a suíte roda com a `PortaFalsa`, sem rede.

Nada é baixado. O recurso fica no notebook, e o que este módulo grava é o LINK dele
(`notebooklm_link_<recurso>`), pela mesma regra do `registrar_recurso.py` da
`concurso-aprofunda`: link diferente já registrado não é trocado sem `--forcar`.

Onde cada coisa mora, e por quê:

- **Durável e humano → frontmatter do pacote** (`notebooklm_id`, `notebooklm_url`,
  `notebooklm_status`, `notebooklm_gerado_em`, `notebooklm_link_*`). São poucos, o
  usuário os lê no Obsidian e o site os publica.
- **Volátil e de máquina → sidecar `_notebooklm-estado.json`** (os `task_id` em voo).
  Não vão para o frontmatter por três razões: são ruído num documento curado; mudam a
  cada execução, e cada mudança dispara o backup `.bak.md` do gerador; e um `task_id`
  velho é indistinguível de um vivo, porque a consulta devolve "pendente" para tarefa
  desconhecida. O nome começa com `_`, então o coletor do site já o ignora.

O sidecar é também a memória do que já foi PEDIDO. O pacote só sabe do que chegou; o
que está em voo só existe aqui — e é por isso que o plano o consulta (`em_voo`) e que
este módulo nunca troca um `task_id` vivo por outro.

As contas com quem se compartilha NUNCA entram em relatório, sidecar ou mensagem:
daqui só sai a contagem (`compartilhar`).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import pacote as pac_mod
import plano as plano_mod
import porta as porta_mod
from recursos_notebooklm import CHAVES, POR_CHAVE

SIDECAR = "_notebooklm-estado.json"

# quanto tempo uma tarefa pode ficar "pendente" antes de virar erro. A consulta
# devolve "pendente" para task_id desconhecido, então sem um teto a coleta esperaria
# para sempre por algo que já morreu.
#
# São horas de RELÓGIO, contadas do `pedido_em` do sidecar (ver `idade_em_horas`). A
# ajuda do `nlm_coleta` e a mensagem de desistência citam ESTA constante: enquanto o
# "6h" era um literal solto na ajuda, o código media outra coisa e ninguém viu.
IDADE_MAXIMA_H = 6

AVISO_SEM_ID = ("a CLI não devolveu o identificador do recurso: foi registrado o "
                "endereço do NOTEBOOK, não o do recurso")
AVISO_MAPA = ("mapa mental pode ser do tipo guardado como nota, que não abre por "
              "`artifactId`: confira se o endereço abre o mapa ou só o notebook")


@dataclass
class Relatorio:
    notebook_id: str = ""
    url: str = ""
    criou_notebook: bool = False
    fontes_subidas: list = field(default_factory=list)
    fontes_faltando: list = field(default_factory=list)
    disparadas: list = field(default_factory=list)
    pulados: list = field(default_factory=list)
    registrados: list = field(default_factory=list)   # links gravados (ou a gravar, no dry-run)
    inalterados: list = field(default_factory=list)   # recursos cujo link já era este
    pendencias: list = field(default_factory=list)    # o que precisa de gente — nomeado
    falhas: list = field(default_factory=list)
    sem_quota: list = field(default_factory=list)
    compartilhamento: dict = field(default_factory=dict)   # só contagens, nunca contas

    def como_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}

    @property
    def codigo_saida(self) -> int:
        if self.sem_quota:
            return 4                       # retomável: mesmo comando amanhã
        if self.falhas:
            return 2                       # degradação parcial
        if self.fontes_faltando:
            # Notebook criado sem a lei declarada não é sucesso. A "pendência
            # nomeada" ia só para o stdout — quem automatiza olha o código de
            # saída, e ele dizia que estava tudo bem.
            return 2
        if self.pendencias:
            return 2                       # há o que só uma pessoa decide
        if self.compartilhamento.get("falhas"):
            return 2
        return 0


# --------------------------------------------------------------------------- #
# sidecar
# --------------------------------------------------------------------------- #
def _ler_sidecar(pasta: Path) -> dict:
    """O estado volátil do pacote. Tarefa gravada até a 0.6.0 traz o tipo com o nome
    antigo (`podcast`, `report`): é lida com a chave de hoje, senão a mídia em voo na
    hora da atualização seria pedida de novo — o plano não a reconheceria."""
    p = pasta / SIDECAR
    if not p.is_file():
        return {"tarefas": []}
    try:
        dados = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"tarefas": []}
    if not isinstance(dados, dict) or not isinstance(dados.get("tarefas", []), list):
        return {"tarefas": []}
    dados.setdefault("tarefas", [])
    for t in dados["tarefas"]:
        t["tipo"] = plano_mod.NOMES_ANTIGOS.get(t.get("tipo"), t.get("tipo"))
    return dados


def _gravar_sidecar(pasta: Path, dados: dict) -> None:
    (pasta / SIDECAR).write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n",
                                 encoding="utf-8")


def _vivas(estado: dict) -> dict:
    """`{tipo: pedido_em}` das tarefas do sidecar que ainda têm o que coletar.
    Entrada sem `task_id` não conta: não há como buscá-la."""
    return {t.get("tipo"): t.get("pedido_em", "")
            for t in estado.get("tarefas", []) if t.get("task_id")}


def em_voo(pasta: Path) -> dict:
    """`{tipo: pedido_em}` do que já foi pedido nesta pasta e ainda não foi coletado.

    É o que o plano precisa para não pedir de novo (`plano.planejar`).
    """
    return _vivas(_ler_sidecar(pasta))


def idade_em_horas(pedido_em: str, agora: datetime) -> float:
    """Horas de relógio desde o pedido.

    O teto era "6 h" só no nome: `pedido_em` guardava a data sem a hora, e a conta
    `_dias(pedido, hoje) * 24 > 6` só é verdade com um dia inteiro de diferença — o
    teto real era a virada do dia. Pedida às 23:50 e coletada à 00:10, a tarefa
    tinha 20 minutos e era dada por morta (e o run seguinte a pedia de novo); pedida
    à 00:05 e coletada às 23:55, tinha 23h50 e seguia viva.

    Sidecar gravado até a 0.5.0 traz só a data. A hora não foi guardada e não se
    inventa: a data sozinha vale como o FIM daquele dia. O engano possível passa a
    ser esperar demais — nunca matar tarefa viva, que é o engano que custa quota.

    Data ilegível ou ausente devolve 0: sem saber quando foi pedida, não se desiste.
    O mesmo para data com fuso (editada à mão), que não se subtrai da hora local.
    """
    try:
        quando = datetime.fromisoformat(pedido_em)
        if len(pedido_em) <= 10:           # `AAAA-MM-DD`, sem hora
            quando += timedelta(days=1)
        return (agora - quando).total_seconds() / 3600
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- #
# estado e links no pacote
# --------------------------------------------------------------------------- #
def _assentar_estado(caminho: Path, voando: bool) -> str:
    """Grava o `notebooklm_status` que vale agora, se mudou. Devolve o que ficou."""
    pac = pac_mod.ler(caminho)
    novo = plano_mod.proximo_estado(pac, voando)
    if novo != pac.status:
        pac_mod.gravar_campos(caminho, {"notebooklm_status": novo})
    return novo


def _registrar(pac, chave: str, artefato_id: str, rel: Relatorio, *,
               forcar: bool = False, simular: bool = False) -> None:
    """Monta o endereço do recurso, grava no pacote e põe o desfecho no relatório.

    Link diferente já registrado vira PENDÊNCIA com os dois endereços — nunca troca
    silenciosa, e nunca descarte silencioso do endereço novo.
    """
    link, especifico = plano_mod.url_do_recurso(pac.notebook_id, artefato_id)
    r = pac_mod.registrar_link(pac.caminho, chave, link, forcar=forcar, simular=simular)
    estado = r["estado"]
    if estado in ("registrado", "substituido"):
        item = {"recurso": chave, "link": link, "especifico": especifico}
        if not especifico:
            item["aviso"] = AVISO_SEM_ID
        elif chave == "mapa_mental":
            item["aviso"] = AVISO_MAPA
        if estado == "substituido":
            item["link_anterior"] = r["link_anterior"]
            if r.get("backup"):
                item["backup"] = r["backup"]
        rel.registrados.append(item)
    elif estado == "inalterado":
        rel.inalterados.append(chave)
    elif estado == "pulado":
        rel.pendencias.append({
            "recurso": chave,
            "motivo": "já há outro link registrado para este recurso — não foi trocado. "
                      "Para trocar: --forcar (o pacote atual vai para backup)",
            "link_registrado": r["link_registrado"], "link_no_notebook": link})
    else:                                   # recusado | erro
        rel.falhas.append((chave, r.get("motivo", estado)))


# --------------------------------------------------------------------------- #
# compartilhamento com pessoas
# --------------------------------------------------------------------------- #
def compartilhar(nb: str, porta, contas: list) -> dict:
    """Dá acesso de leitura às contas que ainda não têm. Devolve SÓ contagens.

    As contas nunca aparecem no que esta função devolve nem no que ela deixa escapar:
    nenhum e-mail em stdout, stderr, JSON, sidecar ou mensagem de erro. Por isso todo
    erro vira contagem, com no máximo o `code` da CLI — o texto do servidor pode citar
    a conta.

    Antes de adicionar, lê quem já tem acesso: adicionar de novo rebaixaria a leitor
    quem o dono promoveu a editor, e o compartilhamento roda a cada conferência.
    """
    resumo = {"contas": len(contas), "ja_tinham": 0, "adicionadas": 0, "falhas": 0}
    if not contas:
        return resumo
    try:
        ja = {c.strip().lower() for c in porta.leitores(nb)}
    except porta_mod.ErroDaPorta as e:
        return {**resumo, "falhas": len(contas),
                "motivo": "não foi possível ler quem já tem acesso"
                          + (f" ({e.codigo})" if e.codigo else "")}
    codigos = set()
    for conta in contas:
        if conta.lower() in ja:
            resumo["ja_tinham"] += 1
            continue
        try:
            porta.compartilhar(nb, conta)
            resumo["adicionadas"] += 1
        except porta_mod.ErroDaPorta as e:
            resumo["falhas"] += 1
            codigos.add(e.codigo or "sem código")
    if codigos:
        resumo["motivo"] = "a CLI recusou: " + ", ".join(sorted(codigos))
    return resumo


# --------------------------------------------------------------------------- #
# criar, subir, disparar
# --------------------------------------------------------------------------- #
def garantir_notebook(pac, porta, rel: Relatorio, hoje: str) -> str:
    """Cria o notebook só se ainda não houver um.

    Sem esta checagem, reexecutar sobre uma matéria de 66 assuntos criaria 66
    notebooks duplicados e queimaria a quota do dia. "Já houver" inclui o notebook
    criado à mão, de que o pacote só guarda o endereço (`Pacote.notebook_id`).
    """
    if pac.notebook_id:
        rel.notebook_id = pac.notebook_id
        if not pac.campos.get("notebooklm_id"):
            # o id veio do endereço que o usuário colou: grava, para não depender
            # de reler o endereço a cada execução — e sem tocar no endereço dele
            pac_mod.gravar_campos(pac.caminho, {"notebooklm_id": pac.notebook_id})
        return pac.notebook_id
    nb = porta.criar_notebook(pac.nome_notebook)
    rel.notebook_id = nb
    rel.criou_notebook = True
    pac_mod.gravar_campos(pac.caminho, {
        "notebooklm_id": nb,
        "notebooklm_url": plano_mod.url_do_notebook(nb),
        "notebooklm_status": "criado",
        "notebooklm_gerado_em": hoje,
    })
    return nb


def garantir_fontes(pac, nb: str, porta, rel: Relatorio, leis_dir: Path | None) -> None:
    """Sobe o que falta, pelo NOME. Ressubir duplicaria a cada execução."""
    existentes, faltando = pac_mod.resolver_fontes(pac, leis_dir)
    rel.fontes_faltando = faltando
    ja_la = set(porta.listar_fontes(nb))
    for caminho in existentes:
        if caminho.name in ja_la:
            continue
        porta.subir_fonte(nb, caminho)
        rel.fontes_subidas.append(caminho.name)

    # O que subiu fica GRAVADO, não só relatado. Sem isto não há como saber com
    # que fontes um recurso foi feito sem abrir o notebook — e o relatório morre
    # no stdout da execução.
    #
    # O prefixo `notebooklm_` é deliberado: `herdar_campos` herda por prefixo, e
    # por isso estes campos sobrevivem a toda regeração futura do pacote sem
    # precisar de código novo. `ja_la` entra na conta porque uma fonte que já
    # estava no notebook também sustenta o recurso gerado.
    pac_mod.gravar_campos(pac.caminho, {
        "notebooklm_fontes_subidas": ", ".join(sorted(ja_la | set(rel.fontes_subidas))),
        "notebooklm_fontes_faltando": ", ".join(faltando),
    })


def executar(pac, tarefas: list, porta, *, leis_dir: Path | None = None,
             contas: list | None = None, agora: datetime | None = None) -> Relatorio:
    """Cria o notebook, sobe as fontes e dispara as tarefas. Não espera.

    Com `tarefas` vazia, só garante o notebook e as fontes — é o `--recursos nada`.
    Quem decide que um pacote sem tarefa NÃO deve ganhar notebook é o chamador
    (`plano.situacao`): aqui não dá para distinguir "nada" de "tudo já feito".

    `contas` são as pessoas com quem compartilhar o notebook RECÉM-CRIADO (`None`
    = não compartilhar). Notebook que já existia é compartilhado pelo `conferir`.
    """
    agora = agora or datetime.now()
    hoje = agora.date().isoformat()
    rel = Relatorio()
    nb = garantir_notebook(pac, porta, rel, hoje)
    # Compartilha LOGO depois de criar, antes de subir as fontes: se o envio de uma
    # fonte cair, a execução seguinte encontra o notebook pronto ("não foi criado
    # agora") e não o compartilharia mais — sobraria um notebook só do dono.
    if rel.criou_notebook and contas is not None:
        rel.compartilhamento = compartilhar(nb, porta, contas)
    garantir_fontes(pac, nb, porta, rel, leis_dir)
    rel.url = pac_mod.ler(pac.caminho).url or plano_mod.url_do_notebook(nb)

    estado = _ler_sidecar(pac.pasta)
    estado["notebook_id"] = nb
    tipos_sem_quota = set()
    vivas = _vivas(estado)

    for t in tarefas:
        # Tarefa em voo NUNCA é pedida de novo, venha o plano como vier. Aqui era o
        # ponto em que o `task_id` vivo era trocado pelo novo: a geração anterior
        # ficava órfã no notebook, sem ninguém para coletá-la, e a quota saía em
        # dobro. O plano já pula (`plano.planejar`); esta é a última linha, porque é
        # este módulo que escreve o sidecar.
        if t.tipo in vivas:
            rel.pulados.append((t.tipo, plano_mod.MOTIVO_EM_VOO.format(
                quando=vivas[t.tipo] or "data ignorada")))
            continue
        # a quota é POR TIPO: estourar áudio não deve impedir relatório, que tem
        # teto próprio e muito mais folgado
        if t.tipo in tipos_sem_quota:
            rel.pulados.append((t.tipo, "quota do tipo já estourou nesta execução"))
            continue
        r = porta.gerar(nb, t.tipo, t.prompt,
                        {"variante": t.variante, "idioma": "pt_BR", "nivel": pac.nivel})
        if r.estado == porta_mod.SEM_QUOTA:
            tipos_sem_quota.add(t.tipo)
            rel.sem_quota.append((t.tipo, r.detalhe))
            continue
        if r.estado == porta_mod.FALHOU:
            rel.falhas.append((t.tipo, r.detalhe))
            continue
        rel.disparadas.append((t.tipo, r.task_id))
        # o filtro só tira entrada MORTA do mesmo tipo (sem `task_id`): viva não
        # chega até aqui
        estado["tarefas"] = [x for x in estado.get("tarefas", [])
                             if x.get("tipo") != t.tipo]
        tarefa = {"tipo": t.tipo, "task_id": r.task_id,
                  "pedido_em": agora.isoformat(timespec="seconds")}
        if t.forcado:
            # regeração pedida com `--forcar`: quando chegar, o link novo substitui
            # o registrado (com backup). Sem a marca, a coleta o trataria como
            # conflito — e o pedido de forçar teria sido só gasto de cota.
            tarefa["forcado"] = True
        estado["tarefas"].append(tarefa)

    _gravar_sidecar(pac.pasta, estado)
    _assentar_estado(pac.caminho, bool(_vivas(estado)))
    return rel


# --------------------------------------------------------------------------- #
# coletar: o que ficou pronto vira link
# --------------------------------------------------------------------------- #
def coletar(pac, porta, *, agora: datetime | None = None,
            forcar_idade: bool = False) -> Relatorio:
    """Registra no pacote o link de cada geração que terminou. Não baixa nada."""
    agora = agora or datetime.now()
    rel = Relatorio(notebook_id=pac.notebook_id, url=pac.url)
    if not pac.notebook_id:
        rel.falhas.append(("*", "o pacote não tem `notebooklm_id` — nada a coletar"))
        return rel

    estado = _ler_sidecar(pac.pasta)
    pendentes = estado.get("tarefas", [])
    if not pendentes:
        return rel

    # UMA listagem por notebook. O id da tarefa é o id do recurso, então a tarefa
    # se acha na listagem pelo próprio `task_id`.
    por_id = {a.id: a for a in porta.recursos(pac.notebook_id) if a.id}
    restantes = []
    for tarefa in pendentes:
        tipo = tarefa.get("tipo", "")
        a = por_id.get(tarefa.get("task_id"))
        if a is None or a.estado not in (porta_mod.PRONTO, porta_mod.FALHOU):
            idade = idade_em_horas(tarefa.get("pedido_em", ""), agora)
            if not forcar_idade and idade > IDADE_MAXIMA_H:
                horas, minutos = divmod(int(idade * 60), 60)
                rel.falhas.append((
                    tipo,
                    f"pendente há {horas}h{minutos:02d}, além do teto de "
                    f"{IDADE_MAXIMA_H} h — dada por perdida; pode não existir mais. "
                    f"Antes de pedir de novo, rode nlm_conferir.py: se o recurso "
                    f"estiver no notebook, o link é registrado e ele não é regerado"))
                continue
            restantes.append(tarefa)
            continue
        if a.estado == porta_mod.FALHOU:
            rel.falhas.append((tipo, "a geração falhou no NotebookLM"))
            continue
        if tipo not in CHAVES or (a.tipo and a.tipo != tipo):
            # nunca gravar o endereço de um recurso na chave de outro
            rel.pendencias.append({
                "recurso": tipo, "id": a.id,
                "motivo": f"a tarefa era de `{tipo}` e o recurso que ficou pronto é "
                          f"`{a.tipo or 'desconhecido'}` — nenhum link foi gravado"})
            continue
        _registrar(pac, tipo, a.id, rel, forcar=bool(tarefa.get("forcado")))

    estado["tarefas"] = restantes
    _gravar_sidecar(pac.pasta, estado)
    _assentar_estado(pac.caminho, bool(_vivas(estado)))
    return rel


# --------------------------------------------------------------------------- #
# conferir: o que já existe no notebook vira link
# --------------------------------------------------------------------------- #
def conferir(pac, porta, *, forcar: bool = False, simular: bool = False,
             contas: list | None = None) -> Relatorio:
    """Lista os recursos do notebook e preenche os links que faltam no pacote.

    Só LEITURA na conta — a exceção é o compartilhamento, e só quando `contas` não
    é `None`. Com `simular`, lê a conta e não escreve nada: nem no pacote, nem no
    compartilhamento.

    Um recurso pronto do tipo → o link dele. DOIS do mesmo tipo → pendência com os
    identificadores de cada um, nunca escolha silenciosa: o mais novo pode ser o
    rascunho, e o mais velho o que o usuário revisou. Link diferente já registrado
    só é trocado com `forcar`.
    """
    rel = Relatorio(notebook_id=pac.notebook_id, url=pac.url)
    if not pac.notebook_id:
        rel.falhas.append(("*", "o pacote não tem notebook — nada a conferir"))
        return rel

    por_tipo: dict = {}
    for a in porta.recursos(pac.notebook_id):
        if a.tipo in POR_CHAVE:
            por_tipo.setdefault(a.tipo, []).append(a)

    for chave in CHAVES:
        todos = por_tipo.get(chave, [])
        prontos = [a for a in todos if a.estado == porta_mod.PRONTO]
        if not prontos:
            if any(a.estado in (porta_mod.PENDENTE, porta_mod.PROCESSANDO) for a in todos):
                rel.pulados.append((chave, "ainda em geração no notebook"))
            continue
        if len(prontos) > 1:
            candidatos = [{"id": a.id, "titulo": a.titulo, "criado_em": a.criado_em,
                           "link": plano_mod.url_do_recurso(pac.notebook_id, a.id)[0]}
                          for a in prontos]
            atual = pac.link_de(chave)
            if atual and any(pac_mod.mesmo_endereco(atual, c["link"]) for c in candidatos):
                rel.inalterados.append(chave)      # a escolha já foi feita, e por gente
                continue
            rel.pendencias.append({
                "recurso": chave,
                "motivo": f"{len(prontos)} recursos deste tipo no notebook — escolha um "
                          f"e registre com `registrar_recurso.py --recurso {chave} --link "
                          f"<link>` (concurso-aprofunda), ou apague o que sobra",
                "candidatos": candidatos,
                **({"link_registrado": atual} if atual else {})})
            continue
        _registrar(pac, chave, prontos[0].id, rel, forcar=forcar, simular=simular)

    if contas is not None:
        rel.compartilhamento = ({"contas": len(contas), "simulado": True} if simular
                                else compartilhar(pac.notebook_id, porta, contas))
    if not simular:
        if not pac.campos.get("notebooklm_id"):
            pac_mod.gravar_campos(pac.caminho, {"notebooklm_id": pac.notebook_id})
        _assentar_estado(pac.caminho, bool(em_voo(pac.pasta)))
    return rel

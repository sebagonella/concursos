#!/usr/bin/env python3
"""
executor.py — junta plano e porta: cria o notebook, sobe as fontes, dispara e coleta.

Puro no sentido que importa: recebe a porta como argumento e nunca a constrói. Toda
a suíte roda com a `PortaFalsa`, sem rede.

Onde cada coisa mora, e por quê:

- **Durável e humano → frontmatter do pacote** (`notebooklm_id`, `notebooklm_url`,
  `notebooklm_status`, `notebooklm_gerado_em`). São poucos, o usuário os lê no
  Obsidian e o site os publica.
- **Volátil e de máquina → sidecar `_notebooklm-estado.json`** (os `task_id` em voo).
  Não vão para o frontmatter por três razões: são ruído num documento curado; mudam a
  cada execução, e cada mudança dispara o backup `.bak.md` do gerador; e um `task_id`
  velho é indistinguível de um vivo, porque a consulta devolve "pendente" para tarefa
  desconhecida. O nome começa com `_`, então o coletor do site já o ignora.

O sidecar é também a memória do que já foi PEDIDO. O disco só sabe do que chegou; o
que está em voo só existe aqui — e é por isso que o plano o consulta (`em_voo`) e que
este módulo nunca troca um `task_id` vivo por outro.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import pacote as pac_mod
import plano as plano_mod
import porta as porta_mod

SIDECAR = "_notebooklm-estado.json"

# quanto tempo uma tarefa pode ficar "pendente" antes de virar erro. A consulta
# devolve "pendente" para task_id desconhecido, então sem um teto a coleta esperaria
# para sempre por algo que já morreu.
#
# São horas de RELÓGIO, contadas do `pedido_em` do sidecar (ver `idade_em_horas`). A
# ajuda do `nlm_coleta` e a mensagem de desistência citam ESTA constante: enquanto o
# "6h" era um literal solto na ajuda, o código media outra coisa e ninguém viu.
IDADE_MAXIMA_H = 6

# Quantas vezes um download pode cair antes de a tarefa ser dada por perdida. Sem
# teto, um `task_id` que já morreu no servidor ficaria no sidecar para sempre.
MAX_TENTATIVAS_DOWNLOAD = 3


@dataclass
class Relatorio:
    notebook_id: str = ""
    url: str = ""
    criou_notebook: bool = False
    fontes_subidas: list = field(default_factory=list)
    fontes_faltando: list = field(default_factory=list)
    disparadas: list = field(default_factory=list)
    pulados: list = field(default_factory=list)
    baixadas: list = field(default_factory=list)
    falhas: list = field(default_factory=list)
    sem_quota: list = field(default_factory=list)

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
        return 0


def _ler_sidecar(pasta: Path) -> dict:
    p = pasta / SIDECAR
    if not p.is_file():
        return {"tarefas": []}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"tarefas": []}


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


def garantir_notebook(pac, porta, rel: Relatorio, hoje: str) -> str:
    """Cria o notebook só se ainda não houver um.

    Sem esta checagem, reexecutar sobre uma matéria de 66 assuntos criaria 66
    notebooks duplicados e queimaria a quota do dia.
    """
    if pac.notebook_id:
        rel.notebook_id = pac.notebook_id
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
    # que fontes um podcast foi feito sem abrir o notebook — e o relatório morre
    # no stdout da execução.
    #
    # O prefixo `notebooklm_` é deliberado: `herdar_campos` herda por prefixo, e
    # por isso estes campos sobrevivem a toda regeração futura do pacote sem
    # precisar de código novo. `ja_la` entra na conta porque uma fonte que já
    # estava no notebook também sustenta a mídia gerada.
    pac_mod.gravar_campos(pac.caminho, {
        "notebooklm_fontes_subidas": ", ".join(sorted(ja_la | set(rel.fontes_subidas))),
        "notebooklm_fontes_faltando": ", ".join(faltando),
    })


def executar(pac, tarefas: list, porta, *, leis_dir: Path | None = None,
             publicar: bool = False, agora: datetime | None = None) -> Relatorio:
    """Cria o notebook, sobe as fontes e dispara as tarefas. Não espera.

    Com `tarefas` vazia, só garante o notebook e as fontes — é o `--midias nada`.
    Quem decide que um pacote sem tarefa NÃO deve ganhar notebook é o chamador
    (`plano.situacao`): aqui não dá para distinguir "nada" de "tudo já feito".
    """
    agora = agora or datetime.now()
    hoje = agora.date().isoformat()
    rel = Relatorio()
    nb = garantir_notebook(pac, porta, rel, hoje)
    garantir_fontes(pac, nb, porta, rel, leis_dir)

    if publicar:
        url = porta.publicar(nb)
        rel.url = url or plano_mod.url_do_notebook(nb)
        pac_mod.gravar_campos(pac.caminho, {"notebooklm_url": rel.url})
    else:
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
        # a quota é POR TIPO: estourar áudio não deve impedir report, que tem teto
        # próprio e muito mais folgado
        if t.tipo in tipos_sem_quota:
            rel.pulados.append((t.tipo, "quota do tipo já estourou nesta execução"))
            continue
        r = porta.gerar(nb, t.tipo, t.prompt,
                        {"variante": t.variante, "idioma": "pt_BR"})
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
        estado["tarefas"].append({"tipo": t.tipo, "task_id": r.task_id,
                                  "pedido_em": agora.isoformat(timespec="seconds"),
                                  "arquivo": t.arquivo})

    _gravar_sidecar(pac.pasta, estado)
    if rel.disparadas:
        pac_mod.gravar_campos(pac.caminho, {"notebooklm_status": "gerando"})
    return rel


def coletar(pac, porta, *, agora: datetime | None = None,
            forcar_idade: bool = False) -> Relatorio:
    """Baixa o que ficou pronto e nomeia pelo container REAL."""
    agora = agora or datetime.now()
    rel = Relatorio(notebook_id=pac.notebook_id, url=pac.url)
    if not pac.notebook_id:
        rel.falhas.append(("*", "o pacote não tem `notebooklm_id` — nada a coletar"))
        return rel

    estado = _ler_sidecar(pac.pasta)
    pendentes = estado.get("tarefas", [])
    if not pendentes:
        return rel

    mapa = porta.estados(pac.notebook_id)          # UMA listagem por notebook
    restantes = []
    for tarefa in pendentes:
        r = mapa.get(tarefa["task_id"])
        if r is None or not r.acabou:
            idade = idade_em_horas(tarefa.get("pedido_em", ""), agora)
            if not forcar_idade and idade > IDADE_MAXIMA_H:
                horas, minutos = divmod(int(idade * 60), 60)
                rel.falhas.append((
                    tarefa["tipo"],
                    f"pendente há {horas}h{minutos:02d}, além do teto de "
                    f"{IDADE_MAXIMA_H} h — dada por perdida; pode não existir mais"))
                continue
            restantes.append(tarefa)
            continue
        if r.estado == porta_mod.FALHOU:
            rel.falhas.append((tarefa["tipo"], r.detalhe or "geração falhou"))
            continue

        destino, retentavel = _baixar_e_nomear(pac, porta, tarefa, r, rel)
        if destino is not None:
            rel.baixadas.append(destino.name)
        elif retentavel:
            # Falha de TRANSPORTE não pode custar o `task_id`. Ele era descartado
            # junto com a tarefa: o sidecar era reescrito sem ela, `nlm_coleta`
            # passava a dizer "nada a coletar" e `nlm_run` regeraria do zero,
            # queimando quota. A mídia existe no notebook — só o download caiu.
            # Uma queda de rede no meio de 66 assuntos perdia o dia inteiro.
            tarefa["tentativas"] = int(tarefa.get("tentativas") or 0) + 1
            if tarefa["tentativas"] < MAX_TENTATIVAS_DOWNLOAD:
                restantes.append(tarefa)
            else:
                rel.falhas.append(
                    (tarefa["tipo"], f"download falhou {tarefa['tentativas']}× — "
                                     f"desistindo; a mídia pode existir no notebook"))

    estado["tarefas"] = restantes
    _gravar_sidecar(pac.pasta, estado)

    if restantes:
        novo_status = "gerando"
    elif rel.falhas:
        novo_status = "parcial"
    else:
        novo_status = "completo"
    pac_mod.gravar_campos(pac.caminho, {"notebooklm_status": novo_status})
    return rel


def _baixar_e_nomear(pac, porta, tarefa: dict, r, rel: Relatorio):
    """Baixa para um `.parcial` e só então decide o nome, pelos bytes.

    O site casa prefixo E extensão: nome com extensão errada não vira outro tipo de
    mídia — vira invisível. Por isso a extensão sai do arquivo, não da declaração; e
    quando divergir, o pacote é corrigido para parar de mentir.

    Devolve `(destino, retentavel)`. `retentavel` separa a falha de TRANSPORTE — a
    mídia existe no notebook e o download caiu — da falha TERMINAL, em que baixar de
    novo traria os mesmos bytes ruins. Só a primeira merece guardar o `task_id`.
    """
    declarado = tarefa.get("arquivo") or pac.arquivo_de(tarefa["tipo"])
    parcial = pac.pasta / f"{declarado}.parcial"
    try:
        porta.baixar(pac.notebook_id, tarefa["tipo"], r.detalhe or r.task_id, parcial)
    except Exception as e:
        rel.falhas.append((tarefa["tipo"], f"download falhou: {type(e).__name__}"))
        parcial.unlink(missing_ok=True)
        return None, True                      # transporte: a tarefa continua viva

    real = plano_mod.container_dos_bytes(parcial.open("rb").read(16), tarefa["tipo"])
    if real == ".html":
        parcial.unlink(missing_ok=True)
        rel.falhas.append((tarefa["tipo"], "o download veio HTML, não mídia"))
        return None, False                     # terminal: rebaixar de novo daria o mesmo

    esperada = Path(declarado).suffix.lower()
    nome = declarado
    if real and real != esperada:
        if real in plano_mod.EXTENSOES_ACEITAS.get(tarefa["tipo"], ()):
            nome = Path(declarado).stem + real
            pac_mod.gravar_campos(pac.caminho, {f"arquivo_{tarefa['tipo']}": nome})
            rel.falhas.append((tarefa["tipo"],
                               f"container {real} != {esperada} — pacote corrigido"))
        else:
            destino = pac.pasta / f"{declarado}{real}.desconhecido"
            parcial.replace(destino)
            rel.falhas.append((tarefa["tipo"],
                               f"container {real} não é reconhecido pelo site"))
            return None, False                 # terminal: os bytes é que não servem

    destino = pac.pasta / nome
    parcial.replace(destino)
    return destino, False

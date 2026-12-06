#!/usr/bin/env python3
"""
plano.py — decidir o que gerar, e montar o endereço do que ficou pronto.

Puro: só lê `Pacote` e checa presença de arquivo. Nenhuma rede, nenhum import da
biblioteca do NotebookLM. É aqui que mora o comportamento — a fronteira de rede
(`porta.py`) só executa o que este módulo decidiu.

Desde a 0.7.0 nada é baixado: o recurso fica no notebook e o pacote guarda o LINK
dele. E nada é gerado sem pedido explícito — não existe mais recurso padrão.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from pacote import NIVEIS, Pacote  # noqa: F401 — `NIVEIS` é reexportado para os comandos
from recursos_notebooklm import CHAVES, HOSTS_NOTEBOOKLM, POR_CHAVE

# O que a automação gera: variantes aceitas e a variante padrão de cada recurso. As
# chaves são as da tabela (`recursos_notebooklm.CHAVES`), e as variantes são as que
# o `--format` do subcomando REAL aceita — `notebooklm generate <sub> --help` da
# 0.7.3. Até a 0.6.0 o relatório anunciava `briefing` e `blog`, que a CLI recusa
# (são `briefing-doc` e `blog-post`): passou verde porque o dublê aceitava tudo.
# Cartões e teste não têm variante: quantidade e dificuldade saem do nível do
# aprofundamento, como manda o roteiro do pacote (ver `porta.PortaCLI.gerar`).
GERAVEIS = {
    "audio": (("deep-dive", "brief", "critique", "debate"), "deep-dive"),
    "video": (("explainer", "brief"), "explainer"),
    "relatorio": (("custom", "study-guide", "briefing-doc", "blog-post"), "custom"),
    "cartoes": ((), ""),
    "teste": ((), ""),
}

# O mapa mental continua MANUAL, e a razão é o que o `generate mind-map` da 0.7.3
# aceita (conferido no `--help`): não tem argumento posicional — o prompt do pacote
# só entraria por `--instructions`, que vale apenas para o tipo `note-backed` —, é
# síncrono (não tem `--no-wait`, e o resto do ciclo é disparar e coletar depois) e o
# tipo criado por padrão muda na 0.8.0. Recusar dizendo isso é diferente de ignorar.
MAPA_MENTAL_FORA = (
    "mapa mental continua manual nesta versão: o `generate mind-map` da notebooklm-py "
    "não recebe o prompt do pacote como os outros recursos (não tem argumento "
    "posicional, só `--instructions`, e só para o tipo `note-backed`), é síncrono "
    "(não tem `--no-wait`) e muda de tipo padrão na 0.8.0. Gere-o à mão no Estúdio com "
    "o prompt da seção \"Mapa mental (Mind Map)\" do pacote e registre o link: "
    "`registrar_recurso.py --pasta <pasta do pacote> --recurso mapa_mental --link "
    "<endereço>` (concurso-aprofunda). Se o mapa já existe no notebook, o "
    "`nlm_conferir.py` também preenche o link."
)
MANUAIS = {"mapa_mental": MAPA_MENTAL_FORA}

TOKENS_ESPECIAIS = ("nada", "tudo")

# Como os recursos se chamavam no `--midias` até a 0.6.0. Não são aceitos como
# apelido — uma lista com dois nomes para a mesma coisa é como a tabela deixa de
# ser uma só —, mas o erro diz o nome de hoje.
NOMES_ANTIGOS = {"podcast": "audio", "report": "relatorio"}

# A mídia BAIXADA do modelo anterior, para reconhecer o que ainda está nas pastas de
# um vault não migrado: (chave `arquivo_*` do frontmatter, prefixos do nome,
# extensões). Prefixos e extensões são os do `CATALOGO_MIDIAS` da concurso-publica,
# que é quem conta essa mídia no build — há teste que compara.
MIDIA_ANTIGA = {
    "audio": ("arquivo_podcast", ("podcast", "audio", "resumo-audio"),
              (".m4a", ".mp3", ".wav", ".ogg")),
    "video": ("arquivo_video", ("video", "resumo-video"), (".mp4", ".webm", ".mov")),
    "mapa_mental": ("arquivo_mapa_mental", ("mapa-mental", "mapa"),
                    (".png", ".jpg", ".jpeg", ".svg", ".webp")),
    "relatorio": ("arquivo_report", ("report", "relatorio"), (".md", ".pdf", ".txt")),
    "teste": ("", ("teste", "quiz"), (".md", ".pdf", ".txt")),
}

# O que há a fazer num pacote, depois de planejado. Três estados, e não dois, porque
# "sem tarefa" esconde dois casos opostos: o pacote que já tem notebook (onde conferir
# as fontes é manutenção barata e esperada) e o que nunca teve (onde criar um seria
# deixar um notebook vazio para trás).
TRABALHO, MANUTENCAO, OCIOSO = "trabalho", "manutencao", "ocioso"

MOTIVO_EM_VOO = ("já pedido em {quando} e ainda não coletado — rode nlm_coleta.py; "
                 "pedir de novo duplicaria a geração")

# O host com que os endereços são montados: o primeiro da tabela, que é o do produto
# hoje. O outro (o antigo, que a biblioteca ainda usa) redireciona para ele, e
# `pacote.mesmo_endereco` trata os dois como o mesmo. Não há host escrito aqui — nem
# em comentário: há teste que procura.
HOST = HOSTS_NOTEBOOKLM[0]


class RecursoInvalido(ValueError):
    """Argumento de --recursos que não dá para atender. Vira exit 3."""


@dataclass(frozen=True)
class Tarefa:
    tipo: str            # chave do recurso: audio | video | relatorio | cartoes | teste
    variante: str        # deep-dive, explainer, custom… ("" quando o recurso não tem)
    prompt: str          # o prompt curado, como está no pacote
    forcado: bool = False   # havia registro deste recurso e `--forcar` mandou regerar

    @property
    def rotulo(self) -> str:
        return f"{self.tipo}:{self.variante}" if self.variante else self.tipo


def parse_recursos(texto: str | None) -> list | None:
    """`"audio:debate,relatorio"` → `[("audio","debate"), ("relatorio","custom")]`.

    `None` quando nada foi pedido — e então NADA é gerado: o comando só mostra a
    situação. Não há recurso padrão. `"nada"` devolve `[]`, que é outro pedido: criar
    o notebook e subir as fontes, sem gerar recurso.

    Valida à mão porque `argparse` não valida CSV — mesmo caminho do `--formatos`
    do `fetch_lei.py`. Token inválido nomeia as opções válidas em vez de falhar seco.
    """
    bruto = (texto or "").strip()
    if not bruto:
        return None
    if bruto == "nada":
        return []
    if bruto == "tudo":
        return [(t, GERAVEIS[t][1]) for t in GERAVEIS]

    validos = ", ".join(GERAVEIS) + ", " + ", ".join(TOKENS_ESPECIAIS)
    escolhidos, vistos = [], set()
    for pedaco in bruto.split(","):
        pedaco = pedaco.strip()
        if not pedaco:
            continue
        tipo, _, variante = pedaco.partition(":")
        tipo = tipo.strip().replace("-", "_")
        variante = variante.strip()

        if tipo in MANUAIS:
            raise RecursoInvalido(MANUAIS[tipo])
        if tipo in NOMES_ANTIGOS:
            raise RecursoInvalido(
                f"`{tipo}` agora se chama `{NOMES_ANTIGOS[tipo]}` — os recursos usam as "
                f"chaves do pacote (`notebooklm_link_*`). Válidos: {validos}")
        if tipo not in GERAVEIS:
            raise RecursoInvalido(f"recurso desconhecido: {pedaco!r}. Válidos: {validos}")

        aceitas, padrao = GERAVEIS[tipo]
        if variante and not aceitas:
            raise RecursoInvalido(
                f"{tipo} não tem variante (quantidade e dificuldade saem do nível do "
                f"aprofundamento): peça só `{tipo}`")
        if variante and variante not in aceitas:
            raise RecursoInvalido(
                f"variante desconhecida para {tipo}: {variante!r}. "
                f"Válidas: {', '.join(aceitas)}")
        if tipo in vistos:
            raise RecursoInvalido(f"{tipo} pedido mais de uma vez")
        vistos.add(tipo)
        escolhidos.append((tipo, variante or padrao))
    return escolhidos


def midia_antiga(pac: Pacote, chave: str) -> str:
    """O nome da mídia baixada deste recurso que ainda está na pasta — ou `""`.

    O vault pode não ter sido migrado: a mídia que a automação baixava até a 0.6.0
    (ou que o usuário salvou à mão) segue na pasta, sem link no pacote. Ela prova
    que o recurso existe no notebook, e regerar queimaria cota por um recurso feito.

    Acha pelo nome que o pacote declara em `arquivo_*`, quando declara, e pelo nome
    da convenção (`{prefixo}-{nota do assunto}`) — o template deixa de trazer os
    `arquivo_*`, e o arquivo no disco não some por isso. A nota do assunto é a fonte
    `.md` da seção 1 do pacote: casar só o prefixo pegaria a própria nota de um
    assunto chamado `mapa-de-riscos` ou `relatorio-de-gestao`.

    É lista de ACEITE: o nome exato numa extensão do tipo. `.parcial`,
    `.desconhecido`, `.bak` e `.crdownload` já contaram como feito, um por vez,
    enquanto a regra foi "qualquer coisa com este prefixo".
    """
    if chave not in MIDIA_ANTIGA:
        return ""
    campo, prefixos, extensoes = MIDIA_ANTIGA[chave]
    bases = set()
    declarado = pac.campos.get(campo, "") if campo else ""
    if declarado:
        bases.add(Path(declarado).stem)
    for fonte in pac.fontes:
        if fonte.lower().endswith(".md"):
            bases.update(f"{p}-{fonte[:-3]}" for p in prefixos)
    if not bases or not pac.pasta.is_dir():
        return ""
    for arq in sorted(pac.pasta.iterdir()):
        if arq.is_file() and arq.suffix.lower() in extensoes and arq.stem in bases:
            return arq.name
    return ""


def ja_feito(pac: Pacote, chave: str) -> str:
    """Por que este recurso conta como já feito — ou `""` quando não conta.

    Três sinais, e basta um. Antes só o arquivo contava, e o recurso gerado à mão no
    Estúdio — com o link registrado pelo `registrar_recurso.py`, sem arquivo nenhum —
    era gerado de novo: cota queimada por um recurso que o site já exibia.

    1. link registrado no pacote (é como se guarda recurso desde a 0.7.0);
    2. mídia antiga baixada na pasta (vault ainda não migrado);
    3. a chave em `notebooklm_midias_migradas` (a migração tirou o arquivo e deixou
       o recurso para conferir).

    O que foi PEDIDO e ainda não chegou é outra coisa, e mora no sidecar: ver
    `planejar`.
    """
    if pac.link_de(chave):
        return "link já registrado no pacote"
    antiga = midia_antiga(pac, chave)
    if antiga:
        return (f"há mídia baixada na pasta ({antiga}): o recurso existe no notebook — "
                f"rode nlm_conferir.py para registrar o link")
    if chave in pac.midias_migradas:
        return ("consta em `notebooklm_midias_migradas`: havia mídia baixada — rode "
                "nlm_conferir.py para registrar o link")
    return ""


def planejar(pac: Pacote, recursos: list, forcar: bool = False,
             em_voo: dict | None = None) -> tuple[list, list]:
    """Devolve `(tarefas, pulados)` para um pacote.

    `pulados` é lista de `(tipo, motivo)` — e existe para o relatório poder dizer
    por que não fez, em vez de silenciar.

    `em_voo` é `{tipo: pedido_em}` do que já foi pedido e ainda não foi coletado —
    quem lê o sidecar é o chamador (`executor.em_voo`), para este módulo seguir sem
    disco além da presença de arquivo. Sem ele o plano só via o que chegou: retomar
    depois da quota com o mesmo comando — que é o que a saída 4 manda fazer — pedia
    tudo de novo. Medido com 3 pacotes e a quota estourando no terceiro: a retomada
    pedia 3 gerações quando só 1 faltava.

    Vale mesmo com `forcar`: forçar é regerar o que JÁ EXISTE, e o que está em voo
    já está sendo gerado — pedir outra vez não força nada, só duplica.
    """
    tarefas, pulados = [], []
    for tipo, variante in recursos:
        if tipo in (em_voo or {}):
            pulados.append((tipo, MOTIVO_EM_VOO.format(quando=em_voo[tipo] or "data ignorada")))
            continue
        feito = ja_feito(pac, tipo)
        if feito and not forcar:
            pulados.append((tipo, feito))
            continue
        prompt = pac.prompts.get(tipo, "")
        if not prompt:
            pulados.append((tipo, "o pacote não traz prompt para este recurso — "
                                  "regere-o com o notebooklm_pack.py da concurso-aprofunda"))
            continue
        tarefas.append(Tarefa(tipo=tipo, variante=variante, prompt=prompt,
                              forcado=bool(feito)))
    return tarefas, pulados


def retrato(pac: Pacote, em_voo: dict | None = None) -> dict:
    """Como está cada um dos seis recursos do pacote, sem tocar em nada.

    É o que o `nlm_run.py` mostra quando nenhum recurso foi pedido. `estado`:
    `link` · `midia-antiga` · `migrado` · `em-voo` · `falta`.
    """
    quadro = {}
    for chave in CHAVES:
        item = {"automatizado": chave in GERAVEIS}
        if pac.link_de(chave):
            item.update(estado="link", link=pac.link_de(chave))
        elif chave in (em_voo or {}):
            item.update(estado="em-voo", pedido_em=em_voo[chave])
        elif midia_antiga(pac, chave):
            item.update(estado="midia-antiga", arquivo=midia_antiga(pac, chave))
        elif chave in pac.midias_migradas:
            item.update(estado="migrado")
        else:
            item.update(estado="falta")
            if chave in GERAVEIS and not pac.prompts.get(chave):
                item["sem_prompt"] = True
        quadro[chave] = item
    return quadro


def situacao(pac: Pacote, tarefas: list, recursos: list) -> str:
    """O que há a fazer neste pacote: `TRABALHO`, `MANUTENCAO` ou `OCIOSO`.

    - `TRABALHO`: há recurso a pedir — ou, com `--recursos nada`, falta o notebook,
      que é exatamente o que `nada` pede.
    - `MANUTENCAO`: nada novo, mas o notebook existe. O pacote segue sendo executado
      para conferir as fontes (a lei que faltava e agora está no disco sobe); não
      cria nada e não gasta quota.
    - `OCIOSO`: nada a pedir e nenhum notebook. Não se toca: criar o notebook aqui
      deixava um vazio para trás a cada pacote cujo recurso já existia.
    """
    if tarefas:
        return TRABALHO
    if not recursos:                  # `--recursos nada`: o pedido É o notebook
        return MANUTENCAO if pac.notebook_id else TRABALHO
    return MANUTENCAO if pac.notebook_id else OCIOSO


def aplicar_limite(planos: list, limite: int, recursos: list) -> list:
    """Corta a lista depois do `limite`-ésimo pacote com TRABALHO.

    `planos` é lista de `(pacote, tarefas, pulados)`. O teto conta trabalho, não
    pacote: cortando os N primeiros da lista, no segundo dia os N primeiros eram os
    que já estavam prontos, e `--limite N` nunca saía deles — rodava, dizia "0
    disparadas" e parava. Pacote em manutenção antes do corte passa sem gastar o teto.
    """
    if not limite:
        return planos
    dentro, feitos = [], 0
    for plano in planos:
        pac, tarefas, _ = plano
        dentro.append(plano)
        if situacao(pac, tarefas, recursos) == TRABALHO:
            feitos += 1
            if feitos >= limite:
                break
    return dentro


# --------------------------------------------------------------------------- #
# endereços
# --------------------------------------------------------------------------- #
def url_do_notebook(notebook_id: str) -> str:
    """O endereço do notebook é derivável do id — não custa uma chamada de rede.

    O id vai percent-encodado com `safe=""`, como a biblioteca faz
    (`_sharing_manager.build_share_url`): `/`, `?`, `#` e espaço não podem sair da
    posição de caminho e reescrever o endereço.
    """
    if not notebook_id:
        return ""
    return f"https://{HOST}/notebook/{quote(notebook_id, safe='')}"


def url_do_recurso(notebook_id: str, artefato_id: str) -> tuple[str, bool]:
    """`(endereço, especifico)` de um recurso do notebook.

    Montado como a biblioteca monta o endereço de um recurso
    (`build_share_url`: `…/notebook/<id>?artifactId=<id>`). `especifico` é False
    quando não há identificador do recurso: aí o endereço é o DO NOTEBOOK, e quem
    chama tem de dizer isso no JSON — não se inventa identificador.
    """
    base = url_do_notebook(notebook_id)
    if not base or not artefato_id:
        return base, False
    return f"{base}?artifactId={quote(artefato_id, safe='')}", True


# --------------------------------------------------------------------------- #
# estado do notebook (`notebooklm_status`)
# --------------------------------------------------------------------------- #
def conferencia_completa(pac: Pacote) -> bool:
    """Todo recurso de `notebooklm_midias_migradas` já tem link?

    Mesma regra do `registrar_recurso.py`: sem a lista, ou com nome que não é
    recurso, não há como saber o que falta conferir — e então não está completa.
    """
    migradas = pac.midias_migradas
    return (bool(migradas) and all(m in POR_CHAVE for m in migradas)
            and all(pac.link_de(m) for m in migradas))


def proximo_estado(pac: Pacote, em_voo: bool) -> str:
    """O `notebooklm_status` a gravar agora — igual ao atual quando não é para mexer.

    Grava-se só `nao-criado`, `criado`, `gerando` e `conferir`. Os antigos
    `completo` e `parcial` são lidos sem quebrar e NÃO são traduzidos: o que eles
    viram é decisão da migração, não desta skill.

    `conferir` só sai por um caminho, o mesmo do `registrar_recurso.py`: vira
    `criado` quando todos os recursos migrados têm link. Uma geração em voo não o
    cobre com `gerando` — o pedido em voo está no sidecar; a conferência pendente só
    está aqui.
    """
    atual = pac.status
    if atual == "conferir":
        return "criado" if conferencia_completa(pac) else "conferir"
    if em_voo:
        return "gerando"
    if atual in ("gerando", "nao-criado") and pac.notebook_id:
        return "criado"
    return atual

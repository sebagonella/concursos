#!/usr/bin/env python3
"""
plano.py — decidir o que gerar, e com que nome salvar.

Puro: só lê `Pacote` e checa presença de arquivo. Nenhuma rede, nenhum import da
biblioteca do NotebookLM. É aqui que mora o comportamento — a fronteira de rede
(`porta.py`) só executa o que este módulo decidiu.
"""
from __future__ import annotations

import glob
import re
from dataclasses import dataclass
from pathlib import Path

from pacote import Pacote

# Cada gerável: variantes aceitas e a variante padrão.
# `mapa_mental` está FORA de propósito — ver `MAPA_MENTAL_FORA`.
GERAVEIS = {
    "podcast": (("deep-dive", "brief", "critique", "debate"), "deep-dive"),
    "video": (("explainer", "brief"), "explainer"),
    "report": (("custom", "study-guide", "briefing", "blog"), "custom"),
}

# O default é só o podcast. O mapa mental saiu do default por decisão do dono do
# repo, e a razão é técnica: a biblioteca não aceita prompt customizado para mapa
# mental (o `PROMPT_MINDMAP` do pacote não seria enviado) e o download vem em JSON,
# formato que o `CATALOGO_MIDIAS` da concurso-publica não reconhece — o arquivo
# ficaria invisível no site. Enquanto isso não se resolver, mapa mental é manual.
PADRAO = ("podcast:deep-dive",)

MAPA_MENTAL_FORA = (
    "mapa mental está fora da automação por ora: a biblioteca não aceita prompt "
    "customizado para ele e o download vem em JSON, que o site não reconhece como "
    "mídia. Gere-o à mão pelo roteiro da seção 3 do pacote."
)

TOKENS_ESPECIAIS = ("nada", "tudo")

# As extensões que o `CATALOGO_MIDIAS` da concurso-publica reconhece por tipo. Se o
# download vier num container diferente do declarado mas ainda desta lista, dá para
# renomear e o site continua enxergando; fora dela, vira pendência nomeada.
EXTENSOES_ACEITAS = {
    "podcast": (".m4a", ".mp3", ".wav", ".ogg"),
    "video": (".mp4", ".webm", ".mov"),
    "report": (".md", ".pdf", ".txt"),
}


# Os níveis de profundidade, que são o prefixo da pasta `{nivel}--{fonte}`. Quem os
# define é o `aprofundamento_id.py` da concurso-aprofunda; aqui só se FILTRA por eles
# (`--nivel`), e há teste que compara as duas listas.
NIVEIS = ("padrao", "detalhado")

# O que há a fazer num pacote, depois de planejado. Três estados, e não dois, porque
# "sem tarefa" esconde dois casos opostos: o pacote que já tem notebook (onde conferir
# as fontes é manutenção barata e esperada) e o que nunca teve (onde criar um seria
# deixar um notebook vazio para trás).
TRABALHO, MANUTENCAO, OCIOSO = "trabalho", "manutencao", "ocioso"

MOTIVO_EM_VOO = ("já pedida em {quando} e ainda não coletada — rode nlm_coleta.py; "
                 "pedir de novo duplicaria a geração")


class MidiaInvalida(ValueError):
    """Argumento de --midias que não dá para atender. Vira exit 3."""


@dataclass(frozen=True)
class Tarefa:
    tipo: str            # podcast | video | report
    variante: str        # deep-dive, explainer, custom…
    arquivo: str         # nome com que salvar, vindo do pacote
    prompt: str          # o prompt curado, como está no pacote

    @property
    def rotulo(self) -> str:
        return f"{self.tipo}:{self.variante}"


def parse_midias(texto: str | None) -> list:
    """`"podcast:debate,report"` → `[("podcast","debate"), ("report","custom")]`.

    Valida à mão porque `argparse` não valida CSV — mesmo caminho do `--formatos`
    do `fetch_lei.py`. Token inválido nomeia as opções válidas em vez de falhar seco.
    """
    bruto = (texto or ",".join(PADRAO)).strip()
    if not bruto or bruto == "nada":
        return []
    if bruto == "tudo":
        return [(t, GERAVEIS[t][1]) for t in GERAVEIS]

    escolhidas, vistos = [], set()
    for pedaco in bruto.split(","):
        pedaco = pedaco.strip()
        if not pedaco:
            continue
        tipo, _, variante = pedaco.partition(":")
        tipo = tipo.strip().replace("-", "_")
        variante = variante.strip()

        if tipo == "mapa_mental":
            raise MidiaInvalida(MAPA_MENTAL_FORA)
        if tipo not in GERAVEIS:
            validos = ", ".join(sorted(GERAVEIS)) + ", " + ", ".join(TOKENS_ESPECIAIS)
            raise MidiaInvalida(f"gerável desconhecido: {pedaco!r}. Válidos: {validos}")

        aceitas, padrao = GERAVEIS[tipo]
        if variante and variante not in aceitas:
            raise MidiaInvalida(
                f"variante desconhecida para {tipo}: {variante!r}. "
                f"Válidas: {', '.join(aceitas)}")
        if tipo in vistos:
            raise MidiaInvalida(f"{tipo} pedido mais de uma vez")
        vistos.add(tipo)
        escolhidas.append((tipo, variante or padrao))
    return escolhidas


def ja_existe(pac: Pacote, tipo: str) -> bool:
    """Presença de arquivo é o sinal de 'feito'.

    Mesma regra que o site usa para detectar mídia — um segundo lugar guardando
    'isto já foi gerado' envelheceria em desacordo com o disco. (O que foi PEDIDO e
    ainda não chegou é outra coisa, e mora no sidecar: ver `planejar`.)

    Conta o nome declarado e o mesmo nome em outra extensão que o site aceita para o
    tipo: o container real do download pode não ser o declarado, e regerar por causa
    disso queimaria quota à toa.

    É lista de ACEITE, e deixou de ser de exclusão no terceiro sufixo que o glob
    `prefixo.*` deixou passar. Na 0.4.0 foram `.parcial` (processo morto no meio do
    download) e `.desconhecido` (container que o site não lê); depois, o
    `podcast-x.m4a.bak` de quem renomeou a mídia justamente para gerar de novo. Nos
    três a resposta era "já existe", a mídia nunca era gerada e nada avisava. Excluir
    sufixo por sufixo só cobre os que já doeram; `.bak.md`, `.crdownload` e `.tmp`
    seriam os próximos.
    """
    nome = pac.arquivo_de(tipo)
    if not nome:
        return False
    if (pac.pasta / nome).is_file():
        return True
    base = Path(nome).stem
    aceitas = EXTENSOES_ACEITAS.get(tipo, ())
    return any(p.is_file() and p.stem == base and p.suffix.lower() in aceitas
               for p in pac.pasta.glob(f"{glob.escape(base)}.*"))


def planejar(pac: Pacote, midias: list, forcar: bool = False,
             em_voo: dict | None = None) -> tuple[list, list]:
    """Devolve `(tarefas, pulados)` para um pacote.

    `pulados` é lista de `(tipo, motivo)` — e existe para o relatório poder dizer
    por que não fez, em vez de silenciar.

    `em_voo` é `{tipo: pedido_em}` do que já foi pedido e ainda não foi coletado —
    quem lê o sidecar é o chamador (`executor.em_voo`), para este módulo seguir sem
    disco além da presença de arquivo. Sem ele o plano só via o disco, e mídia pedida
    não tem arquivo: retomar depois da quota com o mesmo comando — que é o que a
    saída 4 manda fazer — pedia tudo de novo. Medido com 3 pacotes e a quota
    estourando no terceiro: a retomada pedia 3 gerações quando só 1 faltava.

    Vale mesmo com `forcar`: forçar é regerar o que JÁ EXISTE, e o que está em voo
    já está sendo gerado — pedir outra vez não força nada, só duplica.
    """
    tarefas, pulados = [], []
    for tipo, variante in midias:
        if tipo in (em_voo or {}):
            pulados.append((tipo, MOTIVO_EM_VOO.format(quando=em_voo[tipo] or "data ignorada")))
            continue
        if not forcar and ja_existe(pac, tipo):
            pulados.append((tipo, "já existe arquivo na pasta"))
            continue
        arquivo = pac.arquivo_de(tipo)
        if not arquivo:
            pulados.append((tipo, f"o pacote não declara `arquivo_{tipo}`"))
            continue
        prompt = pac.prompts.get(tipo, "")
        if not prompt:
            pulados.append((tipo, "o pacote não traz prompt para este gerável"))
            continue
        tarefas.append(Tarefa(tipo=tipo, variante=variante,
                              arquivo=arquivo, prompt=prompt))
    return tarefas, pulados


def situacao(pac: Pacote, tarefas: list, midias: list) -> str:
    """O que há a fazer neste pacote: `TRABALHO`, `MANUTENCAO` ou `OCIOSO`.

    - `TRABALHO`: há mídia a pedir — ou, com `--midias nada`, falta o notebook, que é
      exatamente o que `nada` pede.
    - `MANUTENCAO`: nada novo, mas o notebook existe. O pacote segue sendo executado
      para conferir as fontes (a lei que faltava e agora está no disco sobe) e para o
      `--publicar`; não cria nada e não gasta quota.
    - `OCIOSO`: nada a pedir e nenhum notebook. Não se toca: criar o notebook aqui
      deixava um vazio para trás a cada pacote cuja mídia já estava no disco.
    """
    if tarefas:
        return TRABALHO
    if not midias:                    # `--midias nada`: o pedido É o notebook
        return MANUTENCAO if pac.notebook_id else TRABALHO
    return MANUTENCAO if pac.notebook_id else OCIOSO


def aplicar_limite(planos: list, limite: int, midias: list) -> list:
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
        if situacao(pac, tarefas, midias) == TRABALHO:
            feitos += 1
            if feitos >= limite:
                break
    return dentro


def url_do_notebook(notebook_id: str) -> str:
    """O endereço do notebook é derivável do id — não custa uma chamada de rede.

    Compartilhar publicamente é OUTRA coisa (`sharing.set_public`), tem efeito de
    acesso e fica atrás de flag própria.
    """
    if not notebook_id:
        return ""
    return f"https://notebooklm.google.com/notebook/{notebook_id}"


def extensao_de(nome: str) -> str:
    return Path(nome).suffix.lower()


# Brands do `ftyp` que identificam ÁUDIO puro dentro da família MP4. O resto da
# família (`isom`, `mp42`, `avc1`, `dash`…) é genérico e serve para os dois, então
# não decide sozinho — quem decide é o tipo da tarefa.
BRANDS_AUDIO = (b"M4A ", b"M4B ", b"F4A ", b"M4P ")
BRANDS_QUICKTIME = (b"qt  ",)


def container_dos_bytes(cabecalho: bytes, tipo: str = "") -> str:
    """Adivinha o container por assinatura, para não confiar na extensão declarada.

    A biblioteca grava no caminho que recebe: se pedirmos `.m4a` e vier MP3, o
    arquivo fica com nome errado e o site — que casa prefixo E extensão — não o vê.
    Silêncio é o pior desfecho, então a extensão sai dos bytes.

    `tipo` é a tarefa que originou o download (`podcast`/`video`/`report`), e existe
    porque a caixa `ftyp` sozinha NÃO separa áudio de vídeo: até aqui qualquer `ftyp`
    devolvia `.m4a`, inclusive o `ftypisom`/`ftypmp42` de um MP4. Como `.m4a` não está
    em `EXTENSOES_ACEITAS["video"]`, **todo vídeo baixado** virava
    `video-x.mp4.m4a.desconhecido`: sumia do site, e pior, o glob de `ja_existe`
    passava a casar o arquivo morto e a mídia nunca mais era regerada — quota
    queimada por um resultado invisível. Brand de áudio decide; brand genérico
    devolve o container coerente com a tarefa.
    """
    if len(cabecalho) >= 12 and cabecalho[4:8] == b"ftyp":
        brand = cabecalho[8:12]
        if brand in BRANDS_AUDIO:
            return ".m4a"
        if brand in BRANDS_QUICKTIME:
            return ".mov"
        # família MP4 genérica: o tipo da tarefa desempata
        if tipo == "video":
            return ".mp4"
        return ".m4a"
    if cabecalho[:3] == b"ID3" or cabecalho[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return ".mp3"
    if cabecalho[:4] == b"RIFF" and cabecalho[8:12] == b"WAVE":
        return ".wav"
    if cabecalho[:4] == b"OggS":
        return ".ogg"
    if re.match(rb"\s*(<!DOCTYPE|<html)", cabecalho, re.I):
        return ".html"
    return ""

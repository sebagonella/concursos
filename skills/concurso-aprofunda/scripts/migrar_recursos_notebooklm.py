#!/usr/bin/env python3
"""
migrar_recursos_notebooklm.py — leva um concurso da mídia BAIXADA para o recurso por LINK.

Até a 0.18.0, o que o NotebookLM gerava era baixado para a pasta de cada
aprofundamento (`podcast-….m4a`, `video-….mp4`, `mapa-mental-….png`,
`report-….md`). Desde a 0.19.0 o pacote (`_fonte-notebooklm.md`) guarda o LINK de
cada recurso e nada é baixado. Este script migra um concurso que já está no vault.

Uso:
    python migrar_recursos_notebooklm.py --concurso-dir <.../CONCURSOS/SEDES_2026>
    python migrar_recursos_notebooklm.py --concurso-dir <...> --aplicar
    python migrar_recursos_notebooklm.py --concurso-dir <...> --so-backups --aplicar

**Simula por padrão**: sem `--aplicar` nada é escrito, nem no vault nem no backup.

O que faz, nesta ordem:

  1. **Regenera os pacotes** de todas as pastas de aprofundamento, pelo gerador
     (`notebooklm_pack.gerar_para_pasta`) e com o template do repositório. Os
     campos `notebooklm_*` são herdados. Concurso e matéria vêm do frontmatter do
     pacote anterior ou, na falta, da nota do assunto; sem os dois a pasta é
     pulada e reportada.
  2. **Marca o estado** no mesmo ato, pelo gerador: a pasta que tinha mídia fica
     com `notebooklm_midias_migradas: "<recursos>"` e `notebooklm_status:
     conferir`; nas demais, `completo`/`parcial` viram `criado` (há notebook) ou
     `nao-criado` (não há). **Nenhum link é inventado.**
  3. **Tira a mídia do vault**: copia para o `--backup-dir` espelhando o caminho,
     confere o SHA-256 da cópia e só então apaga o original. Mídia é reconhecida
     pelo PREFIXO do nome (`PREFIXOS_MIDIA`), não pela extensão.
  4. **Remove a tarefa "(Etapa NotebookLM)"** das notas de assunto — só a linha
     exata que os templates antigos geravam, e só desmarcada.
  5. **Lista** (não reescreve) os wikilinks para mídia movida.
  6. **Recolhe os backups** (`*.bak`, `*.bak.md`) da árvore do concurso para
     `<backup-dir>/backups-do-conteudo/`, inclusive os que os passos acima criaram.
     `--so-backups` faz só este passo.

A marca vai ANTES de a mídia sair, e não depois: se a cópia parar no meio, o
pacote já diz `conferir`, e rodar de novo termina o serviço. Marcando depois, uma
pasta esvaziada numa execução interrompida ficaria sem marca nenhuma — a mídia no
backup, e nada no vault dizendo que ela existiu.

O que NÃO faz sem flag própria: apagar a mídia da pasta que **não tem notebook
registrado** (`notebooklm_url`, `notebooklm_id` e links vazios). Ali o backup seria
a única cópia. A pasta sai em `sem_notebook` e a mídia fica onde está;
`--incluir-sem-notebook` a migra.

Saída: UM JSON em stdout — contagens antes/depois e as listas. A simulação emite
o mesmo JSON que a aplicação emitiria, com `"aplicado": false`.
Exit codes: 0 ok (simulado ou aplicado) · 1 parou (falha de cópia ou conferência,
            espaço insuficiente, resultado diferente do previsto) · 2 recusado
            antes de começar (pasta inválida, `--backup-dir` dentro do vault…).
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import notebooklm_pack as nlp  # noqa: E402  (a regra de layout mora lá, não aqui)
from ampliar_aprofundamento import PREFIXOS_MIDIA as PREFIXOS_DA_SKILL  # noqa: E402
from backup import caminho_de_backup, guardar  # noqa: E402
from migrar_fontes_notebook import leis_dir_do  # noqa: E402
from recursos_notebooklm import (  # noqa: E402
    CHAVES, CHAVES_LINK, ESTADOS, ESTADOS_LEGADOS, chave_link, ler_estado, link_invalido,
)

PACOTE = "_fonte-notebooklm.md"
SIDECAR = "_notebooklm-estado.json"
TEMPLATE = Path(__file__).resolve().parents[1] / "assets/templates/fonte-notebooklm.md.tpl"
MANIFESTO = "manifesto.json"
SUBPASTA_BACKUPS = "backups-do-conteudo"
RAIZ_PADRAO_DO_BACKUP = Path.home() / ".local/share/concursos/backup"
SUFIXO_DO_BACKUP = "recursos-notebooklm"
# folga para o manifesto e as pastas espelhadas, além dos bytes a copiar
MARGEM_DE_ESPACO = 4 * 1024 * 1024

SAIDA_OK, SAIDA_PAROU, SAIDA_RECUSADO = 0, 1, 2

# --------------------------------------------------------------------------- #
# Mídia baixada: reconhecida pelo PREFIXO do nome
# --------------------------------------------------------------------------- #
# prefixo (sem o hífen final) -> o recurso de hoje a que aquela mídia corresponde.
#
# Os prefixos são os do `CATALOGO_MIDIAS` da `concurso-publica` — é por eles que o
# site ainda CONTA a mídia baixada (`midia_local_ignorada`), então o que ficasse de
# fora daqui continuaria sendo contado depois da migração. Os quatro que a própria
# skill mandava usar (`ampliar_aprofundamento.PREFIXOS_MIDIA`) estão entre eles, e
# o `assert` abaixo trava isso; a igualdade com o catálogo do site é travada por
# teste, porque as skills se instalam separadas e uma não importa a outra.
#
# Tipo antigo sem recurso equivalente (slides, infográfico, tabela) é OUTROS: sai
# do vault e vai para o relatório, mas não entra em `notebooklm_midias_migradas` —
# o `registrar_recurso.py` não saberia o que fazer com um nome que não é recurso, e
# o pacote ficaria em `conferir` para sempre.
OUTROS = "outros"
PREFIXOS_MIDIA = {
    "podcast": "audio", "audio": "audio", "resumo-audio": "audio",
    "video": "video", "resumo-video": "video",
    "mapa-mental": "mapa_mental", "mapa": "mapa_mental",
    "report": "relatorio", "relatorio": "relatorio",
    "teste": "teste", "quiz": "teste",
    "slides": OUTROS, "apresentacao": OUTROS,
    "infografico": OUTROS, "infografia": OUTROS,
    "tabela": OUTROS, "tabela-dados": OUTROS, "dados": OUTROS,
}
assert {p.rstrip("-") for p in PREFIXOS_DA_SKILL} <= set(PREFIXOS_MIDIA), \
    "prefixo de mídia da skill fora da tabela da migração"
assert set(PREFIXOS_MIDIA.values()) <= set(CHAVES) | {OUTROS}, "recurso que não existe"
# o mais específico primeiro: `mapa-mental-` antes de `mapa-`
_PREFIXOS_POR_TAMANHO = sorted(PREFIXOS_MIDIA, key=len, reverse=True)

# O que NUNCA é mídia, comece com o que começar. O prefixo sozinho pegaria
# `mapa-localizacao.json` (a saída do `book_index.py`) como mapa mental.
#   `_`               o pacote, os backups dele e o sidecar da automação;
#   `flashcards-`     o baralho do vault (`.md`) e o do Anki (`.csv`);
#   `mapa-localizacao`o mapa de localização, com qualquer sufixo;
#   `00-`             índice; `.` arquivo oculto ou temporário.
PREFIXOS_PROTEGIDOS = ("_", "flashcards-", "mapa-localizacao", "00-", ".")
NOMES_PROTEGIDOS = ("cards.json",)

_SUFIXO_DE_BACKUP = re.compile(r"(\.\d+)?\.bak(\.md)?$")


def eh_backup(nome: str) -> bool:
    """`X.bak`, `X.2.bak` (o que `backup.py` grava) e `X.bak.md` (o do pacote)."""
    return nome.endswith(".bak") or nome.endswith(".bak.md")


def classificar_midia(nome: str, slug_assunto: str = "") -> str:
    """O recurso a que um arquivo baixado corresponde, `OUTROS`, ou "" se não é mídia.

    Decide pelo PREFIXO, e não pela extensão: `podcast-x.m4a.bak` (a mídia que
    alguém renomeou para gerar de novo) e `video-x.mp4.m4a.desconhecido` (download
    de container estranho) são mídia do mesmo jeito, e a extensão não os pegaria.

    `slug_assunto` protege a nota: um assunto chamado `teste-de-hipoteses` tem a
    nota em `teste-de-hipoteses--padrao--…md`, que começa com um prefixo de mídia.
    """
    if nome in NOMES_PROTEGIDOS or nome.startswith(PREFIXOS_PROTEGIDOS):
        return ""
    if slug_assunto and (nome.startswith(slug_assunto + "--") or nome == slug_assunto + ".md"):
        return ""
    # JSON nunca é mídia — nem `mapa-rosenthal.json`, nem o backup dele
    if _SUFIXO_DE_BACKUP.sub("", nome).lower().endswith(".json"):
        return ""
    for prefixo in _PREFIXOS_POR_TAMANHO:
        if nome.startswith(prefixo + "-"):
            return PREFIXOS_MIDIA[prefixo]
    return ""


# --------------------------------------------------------------------------- #
# A tarefa que saiu dos templates de assunto
# --------------------------------------------------------------------------- #
# O texto que os quatro `assunto*.md.tpl` geraram da primeira versão até a 0.18.0,
# e que `validar_assuntos.py --corrigir` reinseria — conferido em todo o histórico
# dos templates: é este, e só este. Casamento EXATO: linha marcada (`- [x]`) ou
# com outro texto foi mexida por alguém, e não é este script que decide por ele.
TAREFAS_ANTIGAS = (
    "- [ ] (Etapa NotebookLM) Gerar podcast/mapa mental a partir deste .md",
)
MARCA_DA_TAREFA = "(Etapa NotebookLM)"
_ALVOS = tuple(t.encode("utf-8") for t in TAREFAS_ANTIGAS)
_CAIXA_MARCADA = re.compile(r"^\s*[-*+]\s+\[[^ \]]\]")
_WIKILINK = re.compile(r"!?\[\[([^\]|#]+)[^\]]*\]\]")


def remover_tarefa(dados: bytes) -> tuple[bytes, int]:
    """Tira as linhas de `TAREFAS_ANTIGAS`. Devolve (o arquivo sem elas, quantas).

    Trabalha em bytes e linha a linha: o resto do arquivo sai byte a byte como
    entrou, com a quebra de linha que tinha. Se a linha removida estava ENTRE duas
    linhas em branco, uma delas vai junto — senão a remoção deixaria duas seguidas.
    """
    linhas = dados.splitlines(keepends=True)
    saida, removidas, i = [], 0, 0
    while i < len(linhas):
        if linhas[i].rstrip(b"\r\n") in _ALVOS:
            removidas += 1
            antes_vazia = bool(saida) and not saida[-1].strip()
            depois_vazia = i + 1 < len(linhas) and not linhas[i + 1].strip()
            i += 2 if (antes_vazia and depois_vazia) else 1
            continue
        saida.append(linhas[i])
        i += 1
    return b"".join(saida), removidas


# --------------------------------------------------------------------------- #
# Leitura da árvore — sem seguir link simbólico
# --------------------------------------------------------------------------- #
@dataclass
class Midia:
    caminho: Path
    recurso: str
    bytes: int


@dataclass
class Pasta:
    """Uma pasta de aprofundamento, como está no disco."""
    pasta: Path
    assunto_dir: Path
    principal: Path | None
    midias: list = field(default_factory=list)

    @property
    def pacote(self) -> Path:
        return self.pasta / PACOTE

    def tem_pacote(self) -> bool:
        """Pacote de verdade — um link com esse nome não é lido nem regravado."""
        return self.pacote.is_file() and not self.pacote.is_symlink()


@dataclass
class Arvore:
    raiz: Path
    pastas: list = field(default_factory=list)
    mds: list = field(default_factory=list)        # todo `.md` que não é backup
    backups: list = field(default_factory=list)    # todo `*.bak` / `*.bak.md`
    sidecars: list = field(default_factory=list)
    links: list = field(default_factory=list)      # links simbólicos: achados, não seguidos

    def midias(self) -> list:
        return [m for p in self.pastas for m in p.midias]

    def backups_recolhiveis(self) -> list:
        """Os backups que o passo 6 leva: todos, menos o que é MÍDIA com nome de
        backup (`podcast-x.m4a.bak`), que é assunto do passo 3 — ou fica onde
        está, na pasta sem notebook."""
        midias = {m.caminho for m in self.midias()}
        return [b for b in self.backups if b not in midias]


def inventariar_midia(pasta: Path, assunto_dir: Path, principal: Path | None) -> list:
    """A mídia baixada que está DIRETAMENTE na pasta do aprofundamento."""
    achadas = []
    with os.scandir(pasta) as itens:
        for e in sorted(itens, key=lambda e: e.name):
            # link simbólico não é arquivo aqui: copiar seguiria o link, e o que
            # se apagaria é só o link
            if not e.is_file(follow_symlinks=False):
                continue
            if principal is not None and e.name == principal.name:
                continue
            recurso = classificar_midia(e.name, assunto_dir.name)
            if recurso:
                achadas.append(Midia(Path(e.path), recurso,
                                     e.stat(follow_symlinks=False).st_size))
    return achadas


def ler_arvore(raiz: Path) -> Arvore:
    """Varre o concurso UMA vez. `raiz` já tem de estar resolvida.

    `os.walk(followlinks=False)` não desce em link de pasta, mas ainda o lista; e
    link de arquivo passa por arquivo. Os dois são tirados aqui e guardados em
    `links`, para o relatório dizer o que foi deixado de lado.
    """
    arv = Arvore(raiz=raiz)
    for atual, dirs, arquivos in os.walk(raiz, followlinks=False):
        aqui = Path(atual)
        reais = []
        for d in sorted(dirs):
            if (aqui / d).is_symlink():
                arv.links.append(aqui / d)
            else:
                reais.append(d)
        dirs[:] = reais
        for nome in sorted(arquivos):
            p = aqui / nome
            if p.is_symlink():
                arv.links.append(p)
            elif not p.is_file():
                continue
            elif eh_backup(nome):
                arv.backups.append(p)
            elif nome == SIDECAR:
                arv.sidecars.append(p)
            elif nome.endswith(".md"):
                arv.mds.append(p)
        if aqui.name == "assuntos":
            for d in reais:
                # quem sabe o que é pasta de aprofundamento é o gerador
                for pasta in nlp.pastas_de_aprofundamento(aqui / d):
                    if pasta.resolve() != pasta:
                        continue        # há link no caminho: já está em `links`
                    principal = nlp.arquivo_principal(pasta)
                    arv.pastas.append(Pasta(pasta, aqui / d, principal,
                                            inventariar_midia(pasta, aqui / d, principal)))
    return arv


def formato_antigo(fm: dict) -> bool:
    """Pacote de antes dos links: falta alguma das chaves `notebooklm_link_*`."""
    return not all(c in fm for c in CHAVES_LINK)


def contagens_de_pacotes(textos: list) -> dict:
    por_status: dict = {}
    antigos = com_url = 0
    for txt in textos:
        fm = nlp.frontmatter_do_texto(txt)
        antigos += formato_antigo(fm)
        com_url += bool((fm.get("notebooklm_url") or "").strip())
        estado = ler_estado(fm.get("notebooklm_status"))
        por_status[estado] = por_status.get(estado, 0) + 1
    return {"pacotes": len(textos), "pacotes_formato_antigo": antigos,
            "pacotes_com_notebooklm_url": com_url,
            "pacotes_por_status": dict(sorted(por_status.items()))}


def _ler(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def _linhas_com_a_marca(arv: Arvore) -> int:
    midias = {m.caminho for m in arv.midias()}
    marca = MARCA_DA_TAREFA.encode("utf-8")
    return sum(sum(marca in linha for linha in md.read_bytes().splitlines())
               for md in arv.mds if md.name != PACOTE and md not in midias)


def contagens(arv: Arvore) -> dict:
    """O estado da árvore, MEDIDO no disco. É o `antes`, e o `depois` da aplicação."""
    midias = arv.midias()
    return {
        "pastas_de_aprofundamento": len(arv.pastas),
        **contagens_de_pacotes([_ler(p.pacote) for p in arv.pastas if p.tem_pacote()]),
        "midia_arquivos": len(midias),
        "midia_bytes": sum(m.bytes for m in midias),
        "linhas_etapa_notebooklm": _linhas_com_a_marca(arv),
        "arquivos_de_backup": len(arv.backups_recolhiveis()),
        "sidecars": len(arv.sidecars),
    }


# --------------------------------------------------------------------------- #
# Cópia conferida
# --------------------------------------------------------------------------- #
class Parada(Exception):
    """Falha que interrompe a migração. Diz em que passo e em que arquivo."""

    def __init__(self, passo: str, arquivo: str, motivo: str):
        super().__init__(motivo)
        self.passo, self.arquivo, self.motivo = passo, arquivo, motivo


def sha256_de(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def copiar(origem: Path, destino: Path) -> str:
    """Copia e devolve o SHA-256 do que LEU da origem. Só volta com o destino no
    disco (`fsync`): o original é apagado logo depois, com base nesta cópia."""
    h = hashlib.sha256()
    with open(origem, "rb") as fo, open(destino, "wb") as fd:
        for bloco in iter(lambda: fo.read(1 << 20), b""):
            h.update(bloco)
            fd.write(bloco)
        fd.flush()
        os.fsync(fd.fileno())
    return h.hexdigest()


def espaco_livre(caminho: Path) -> int:
    """Bytes livres no sistema de arquivos onde `caminho` ficará (ele pode ainda
    não existir: vale o primeiro ancestral que existe)."""
    p = caminho
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free


def resolver_destino(base: Path, rel: str, tamanho: int, sha) -> tuple[Path, bool]:
    """(onde guardar `rel` sob `base`, o MESMO conteúdo já está lá?).

    Arquivo presente e idêntico é a retomada depois de uma parada: nada a copiar,
    só falta apagar o original. Presente e DIFERENTE não é sobrescrito — backup
    nunca apaga backup —: vale o primeiro nome livre (`X.bak`, `X.2.bak`…).

    `sha` é uma função sem argumentos que devolve o SHA-256 da origem; só é chamada
    quando há candidato do mesmo tamanho, para a simulação não ler 1 GB à toa.
    """
    alvo = base / rel
    candidatos = itertools.chain([alvo], (
        alvo.with_name(alvo.name + (".bak" if n == 1 else f".{n}.bak"))
        for n in itertools.count(1)))
    for cand in candidatos:
        if not os.path.lexists(cand):
            return cand, False
        if (cand.is_file() and not cand.is_symlink()
                and cand.stat().st_size == tamanho and sha256_de(cand) == sha()):
            return cand, True
    raise AssertionError("inalcançável")


class Manifesto:
    """`manifesto.json` do backup: o que saiu do vault, com hash, para conferir ou
    devolver depois. Regravado (de forma atômica) a cada arquivo, ANTES de o
    original ser apagado — não existe original apagado sem linha aqui."""

    def __init__(self, caminho: Path, concurso: str):
        self.caminho = caminho
        self.dados = {"concurso": concurso, "arquivos": []}
        if caminho.exists():
            self.dados = json.loads(caminho.read_text(encoding="utf-8"))
            if not isinstance(self.dados, dict) \
                    or not isinstance(self.dados.get("arquivos"), list) \
                    or not all(isinstance(a, dict) for a in self.dados["arquivos"]):
                raise ValueError("sem a lista `arquivos`")
        self._vistos = {self._chave(a) for a in self.dados["arquivos"]}

    @staticmethod
    def _chave(item: dict) -> tuple:
        return (item.get("caminho"), item.get("sha256"), item.get("guardado_como"))

    def registrar(self, item: dict) -> None:
        if self._chave(item) in self._vistos:
            return                      # retomada: a linha já foi escrita
        self._vistos.add(self._chave(item))
        self.dados["arquivos"].append(item)
        escrever_atomico(self.caminho, json.dumps(self.dados, indent=2,
                                                  ensure_ascii=False).encode("utf-8"))


def escrever_atomico(caminho: Path, dados: bytes) -> None:
    """Temporário na mesma pasta + `os.replace`, mantendo as permissões."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(caminho.parent), prefix=".tmp-", suffix=caminho.suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(dados)
            f.flush()
            os.fsync(f.fileno())
        if caminho.exists():
            shutil.copymode(caminho, tmp)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, caminho)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def mover_para_backup(origem: Path, rel: str, base: Path, manifesto: Manifesto, *,
                      passo: str, recurso: str = "") -> None:
    """Copia, confere, registra e SÓ ENTÃO apaga o original.

    Qualquer falha vira `Parada` e o original fica intacto. A cópia é feita num
    nome provisório e só ganha o nome final depois de conferida: um arquivo com o
    nome final no backup é sempre uma cópia inteira. O provisório sai do
    `mkstemp`, e não de um sufixo fixo: `podcast-x.m4a.parcial` é nome de mídia
    que existe no vault (download interrompido da automação), e um provisório com
    esse nome passaria por cima do backup dela.
    """
    try:
        tamanho = origem.stat().st_size
        sha_origem = sha256_de(origem)
        destino, ja_esta = resolver_destino(base, rel, tamanho, lambda: sha_origem)
        if not ja_esta:
            destino.parent.mkdir(parents=True, exist_ok=True)
            fd, nome = tempfile.mkstemp(dir=str(destino.parent), prefix=".copiando-")
            os.close(fd)
            parcial = Path(nome)
            try:
                lido = copiar(origem, parcial)
                if lido != sha_origem or sha256_de(parcial) != sha_origem:
                    raise Parada(passo, rel, "a cópia não confere com o original "
                                             "(SHA-256 diferente); o original não foi apagado")
                try:
                    shutil.copystat(origem, parcial)
                except OSError:
                    pass    # data e permissão são cortesia (destino FAT/exFAT recusa);
                            # o que autoriza apagar o original é o hash, já conferido
                os.replace(parcial, destino)
            except BaseException:
                parcial.unlink(missing_ok=True)
                raise
        guardado = destino.relative_to(base).as_posix()
        manifesto.registrar({
            "caminho": rel, "bytes": tamanho, "sha256": sha_origem,
            **({"recurso": recurso} if recurso else {}),
            "data": datetime.now().isoformat(timespec="seconds"),
            **({"guardado_como": guardado} if guardado != rel else {}),
        })
        origem.unlink()
    except Parada:
        raise
    except OSError as e:
        raise Parada(passo, rel, f"{type(e).__name__}: {e}; o original não foi apagado") from e


# --------------------------------------------------------------------------- #
# Plano — tudo o que seria feito, sem escrever nada
# --------------------------------------------------------------------------- #
@dataclass
class PlanoPasta:
    info: Pasta
    rel: str
    pulo: str = ""                  # motivo; preenchido = pacote e mídia ficam como estão
    concurso: str = ""
    materia: str = ""
    leis_dir: Path | None = None
    campos: dict = field(default_factory=dict)
    gerador: dict = field(default_factory=dict)
    texto_antes: str | None = None
    texto_depois: str | None = None
    estado_de: str = ""
    estado_para: str = ""
    pendentes: list = field(default_factory=list)      # recursos a conferir
    com_link: list = field(default_factory=list)       # mídia cujo recurso já tem link
    links_invalidos: list = field(default_factory=list)
    tem_notebook: bool = False
    migra_midia: bool = False
    nome_notebook: tuple = ()       # (antes, depois), quando a regeneração o muda


@dataclass
class Plano:
    arv: Arvore
    base: Path
    so_backups: bool
    antes: dict
    pastas: list = field(default_factory=list)
    mover: list = field(default_factory=list)          # [(Midia, PlanoPasta)]
    manter: list = field(default_factory=list)         # [(Midia, PlanoPasta, motivo)]
    edicoes: list = field(default_factory=list)        # [{"arquivo", "novo", "linhas"}]
    nao_tocadas: list = field(default_factory=list)
    wikilinks: list = field(default_factory=list)
    backups: dict = field(default_factory=dict)        # rel -> (bytes, de onde vem o conteúdo)
    backups_ignorados: list = field(default_factory=list)
    midia_ja_no_backup: int = 0
    backups_ja_no_backup: int = 0
    necessario: int = 0

    def rel(self, p: Path) -> str:
        return p.relative_to(self.arv.raiz).as_posix()


def _lista(bruto: str) -> list:
    return [x.strip() for x in (bruto or "").split(",") if x.strip()]


def _mesmos_campos(antes: dict, depois: dict) -> str:
    """"" se o pacote regenerado guarda tudo o que o anterior sabia; senão, o que
    se perderia. O estado e a lista de migradas são os únicos que a migração muda."""
    perdidos = []
    if antes["url"] and depois["url"] != antes["url"]:
        perdidos.append("notebooklm_url")
    perdidos += [chave_link(c) for c, v in antes["links"].items()
                 if depois["links"].get(c) != v]
    perdidos += [k for k, v in antes["extras"].items()
                 if k != "notebooklm_midias_migradas" and depois["extras"].get(k) != v]
    return ", ".join(perdidos)


def planejar_pasta(info: Pasta, raiz: Path, tpl: str, incluir_sem_notebook: bool) -> PlanoPasta:
    """O que acontece com UMA pasta de aprofundamento. Não escreve nada."""
    pp = PlanoPasta(info=info, rel=info.pasta.relative_to(raiz).as_posix())
    pac = info.pacote
    if info.tem_pacote():
        pp.texto_antes = pp.texto_depois = _ler(pac)

    if info.principal is None:
        pp.pulo = "sem .md principal: não dá para saber de que assunto é o pacote"
        return pp
    # escrever num link gravaria no arquivo para onde ele aponta, fora da árvore
    for p in (pac, info.principal, pac.with_suffix(".bak.md")):
        if p.is_symlink():
            pp.pulo = f"`{p.name}` é link simbólico"
            return pp

    herdado = nlp.herdar_campos(pac)
    fm_pacote = nlp.frontmatter_do_texto(pp.texto_antes or "")
    fm_nota = nlp.ler_frontmatter(info.principal)
    pp.concurso = (fm_pacote.get("concurso") or fm_nota.get("concurso") or "").strip()
    pp.materia = (fm_pacote.get("materia") or fm_nota.get("materia") or "").strip()
    if not pp.concurso or not pp.materia:
        falta = " e ".join(n for n, v in (("o concurso", pp.concurso),
                                          ("a matéria", pp.materia)) if not v)
        pp.pulo = f"nem o pacote nem a nota do assunto declaram {falta}"
        return pp
    pp.leis_dir = leis_dir_do(info.pasta)

    # o que o pacote sabe do notebook
    validos = {c for c, v in herdado["links"].items() if not link_invalido(v)}
    pp.links_invalidos = [{"chave": chave_link(c), "motivo": link_invalido(v)}
                          for c, v in herdado["links"].items() if c not in validos]
    pp.tem_notebook = bool(herdado["url"] or herdado["extras"].get("notebooklm_id") or validos)
    pp.estado_de = ler_estado(herdado["status"])

    na_pasta = {m.recurso for m in info.midias}
    pp.migra_midia = bool(info.midias) and (pp.tem_notebook or incluir_sem_notebook)
    if pp.migra_midia:
        pp.com_link = [c for c in CHAVES if c in na_pasta and c in validos]
        pp.pendentes = [c for c in CHAVES if c in na_pasta and c not in validos]

    if pp.pendentes:
        ja = _lista(herdado["extras"].get("notebooklm_midias_migradas", ""))
        uniao = ([c for c in CHAVES if c in pp.pendentes or c in ja]
                 + [x for x in dict.fromkeys(ja) if x not in CHAVES])
        pp.campos = {"notebooklm_status": "conferir",
                     "notebooklm_midias_migradas": ",".join(uniao)}
    elif pp.estado_de in ESTADOS_LEGADOS:
        pp.campos = {"notebooklm_status": "criado" if pp.tem_notebook else "nao-criado"}
    pp.estado_para = pp.campos.get("notebooklm_status", pp.estado_de)

    pp.gerador = nlp.gerar_para_pasta(
        info.pasta, info.assunto_dir, concurso=pp.concurso, materia=pp.materia,
        leis_dir=pp.leis_dir, tpl=tpl, campos=pp.campos or None, simular=True)
    if pp.gerador["estado"] == "pulado":
        pp.pulo = f"o gerador pulou: {pp.gerador.get('motivo', '?')}"
    elif pp.gerador["estado"] == "gerado":
        perdidos = _mesmos_campos(herdado, nlp.campos_do_texto(pp.gerador["texto"]))
        nomes_de_backup = [pp.gerador.get("backup"), pp.gerador.get("backup_anterior")]
        if perdidos:
            pp.pulo = f"a regeneração perderia o que o pacote guarda em: {perdidos}"
        elif any(n and os.path.islink(n) for n in nomes_de_backup):
            pp.pulo = "o nome do backup do pacote é um link simbólico"
        else:
            pp.texto_depois = pp.gerador["texto"]
            # a automação acha o notebook pelo NOME: se o título do assunto mudou
            # desde a última geração, o pacote novo aponta para outro nome
            antes = fm_pacote.get("nome_notebook", "")
            depois = nlp.frontmatter_do_texto(pp.texto_depois).get("nome_notebook", "")
            if antes and antes != depois:
                pp.nome_notebook = (antes, depois)
    if pp.pulo:
        pp.migra_midia, pp.pendentes, pp.com_link, pp.campos = False, [], [], {}
        pp.estado_para = pp.estado_de
    return pp


def _planejar_notas(plano: Plano) -> None:
    """Passos 4 e 5: a tarefa antiga nas notas de assunto e os wikilinks para mídia."""
    arv = plano.arv
    notas = {p.principal for p in arv.pastas if p.principal is not None}
    midias = {m.caminho for m in arv.midias()}
    # nome pelo qual um wikilink alcança a mídia que vai sair
    movidas: dict = {}
    for m, _ in plano.mover:
        movidas[m.caminho.name] = m.caminho
        if m.caminho.suffix == ".md":
            movidas[m.caminho.stem] = m.caminho
    marca = MARCA_DA_TAREFA.encode("utf-8")

    for md in arv.mds:
        if md.name == PACOTE or md in midias:
            continue
        dados = md.read_bytes()
        tem_marca = marca in dados
        if not tem_marca and not (movidas and b"[[" in dados):
            continue
        eh_nota = md in notas
        bak = caminho_de_backup(md)
        pode_editar = eh_nota and not os.path.islink(bak)
        removidas = 0
        for n, bruta in enumerate(dados.splitlines(), start=1):
            linha = bruta.decode("utf-8", errors="replace")
            if MARCA_DA_TAREFA in linha:
                if bruta in _ALVOS and pode_editar:
                    removidas += 1
                else:
                    motivo = ("fora de nota de assunto" if bruta in _ALVOS and not eh_nota
                              else "o backup da nota cairia num link simbólico" if bruta in _ALVOS
                              else "marcada" if _CAIXA_MARCADA.match(linha)
                              else "texto diferente")
                    plano.nao_tocadas.append({"arquivo": plano.rel(md), "linha": n,
                                              "texto": linha.strip(), "motivo": motivo})
            for achado in _WIKILINK.finditer(linha) if movidas else ():
                alvo = achado.group(1).strip().rstrip("\\").strip().rsplit("/", 1)[-1]
                if alvo in movidas:
                    plano.wikilinks.append({"arquivo": plano.rel(md), "linha": n,
                                            "link": achado.group(0),
                                            "midia": plano.rel(movidas[alvo])})
        if removidas:
            novo, n = remover_tarefa(dados)
            assert n == removidas
            plano.edicoes.append({"arquivo": md, "novo": novo, "linhas": removidas,
                                  "backup": bak})


def _planejar_backups(plano: Plano) -> None:
    """Passo 6: os backups que existem e os que os passos anteriores vão criar."""
    arv, rel = plano.arv, plano.rel
    midias = {m.caminho for m in arv.midias()}
    for b in arv.backups:
        if b in midias:
            plano.backups_ignorados.append({
                "arquivo": rel(b), "motivo": "é mídia baixada com nome de backup: "
                                             "tratada como mídia, não como backup"})
        else:
            plano.backups[rel(b)] = (b.stat().st_size, b)
    for pp in plano.pastas:
        if pp.pulo or pp.gerador.get("estado") != "gerado" or not pp.gerador.get("backup"):
            continue
        pac, recente = pp.info.pacote, Path(pp.gerador["backup"])
        if pp.gerador.get("backup_anterior"):          # o `.bak.md` de antes desce
            plano.backups[rel(Path(pp.gerador["backup_anterior"]))] = (
                recente.stat().st_size, recente)
        plano.backups[rel(recente)] = (pac.stat().st_size, pac)
    for ed in plano.edicoes:
        plano.backups[rel(ed["backup"])] = (ed["arquivo"].stat().st_size, ed["arquivo"])


def _calcular_espaco(plano: Plano) -> None:
    """Quanto o backup precisa receber — sem contar o que já está lá, idêntico."""
    for m, _ in plano.mover:
        _, ja = resolver_destino(plano.base, plano.rel(m.caminho), m.bytes,
                                 lambda c=m.caminho: sha256_de(c))
        plano.midia_ja_no_backup += ja
        plano.necessario += 0 if ja else m.bytes
    base = plano.base / SUBPASTA_BACKUPS
    for rel, (tamanho, fonte) in plano.backups.items():
        _, ja = resolver_destino(base, rel, tamanho, lambda c=fonte: sha256_de(c))
        plano.backups_ja_no_backup += ja
        plano.necessario += 0 if ja else tamanho


def planejar(raiz: Path, base: Path, *, incluir_sem_notebook: bool = False,
             so_backups: bool = False, tpl: str = "") -> Plano:
    arv = ler_arvore(raiz)
    plano = Plano(arv=arv, base=base, so_backups=so_backups, antes=contagens(arv))
    if not so_backups:
        for info in arv.pastas:
            try:
                pp = planejar_pasta(info, raiz, tpl, incluir_sem_notebook)
            except Exception as e:          # pasta ilegível não derruba as outras 176
                pp = PlanoPasta(info=info, rel=plano.rel(info.pasta),
                                pulo=f"erro ao ler a pasta: {type(e).__name__}: {e}")
                if info.tem_pacote():
                    pp.texto_antes = pp.texto_depois = _ler(info.pacote)
            plano.pastas.append(pp)
            for m in info.midias:
                if pp.migra_midia:
                    plano.mover.append((m, pp))
                else:
                    motivo = (f"pasta pulada: {pp.pulo}" if pp.pulo
                              else "sem notebook registrado: o backup seria a única cópia")
                    plano.manter.append((m, pp, motivo))
        _planejar_notas(plano)
    _planejar_backups(plano)
    _calcular_espaco(plano)
    return plano


# --------------------------------------------------------------------------- #
# Relatório
# --------------------------------------------------------------------------- #
def _depois_previsto(plano: Plano) -> dict:
    """O `depois` que a aplicação tem de produzir. A aplicação MEDE o dela e compara."""
    d = dict(plano.antes)
    d["arquivos_de_backup"] = 0
    if plano.so_backups:
        return d
    d.update(contagens_de_pacotes([pp.texto_depois for pp in plano.pastas
                                   if pp.texto_depois is not None]))
    d["midia_arquivos"] -= len(plano.mover)
    d["midia_bytes"] -= sum(m.bytes for m, _ in plano.mover)
    d["linhas_etapa_notebooklm"] -= sum(e["linhas"] for e in plano.edicoes)
    return d


def _item_midia(plano: Plano, m: Midia) -> dict:
    return {"arquivo": plano.rel(m.caminho), "bytes": m.bytes, "recurso": m.recurso}


def relatorio(plano: Plano) -> dict:
    rel, arv = plano.rel, plano.arv
    saida = {
        "aplicado": False,
        "modo": "so-backups" if plano.so_backups else "completo",
        "concurso": arv.raiz.name,
        "concurso_dir": str(arv.raiz),
        "backup_dir": str(plano.base),
        "antes": plano.antes,
        "depois": _depois_previsto(plano),
    }
    if not plano.so_backups:
        gerados = [pp for pp in plano.pastas if not pp.pulo and pp.gerador["estado"] == "gerado"]
        por_recurso: dict = {}
        for m in arv.midias():
            r = por_recurso.setdefault(m.recurso, {"arquivos": 0, "bytes": 0})
            r["arquivos"] += 1
            r["bytes"] += m.bytes
        saida["pacotes"] = {
            "regenerados": [rel(pp.info.pacote) for pp in gerados if pp.texto_antes is not None],
            "criados": [rel(pp.info.pacote) for pp in gerados if pp.texto_antes is None],
            "inalterados": sum(1 for pp in plano.pastas
                               if not pp.pulo and pp.gerador["estado"] == "inalterado"),
            "pulados": [{"pasta": pp.rel, "motivo": pp.pulo} for pp in plano.pastas if pp.pulo],
            # só as traduções de estado antigo; `conferir` está em `a_conferir`
            "estados_traduzidos": [
                {"pacote": rel(pp.info.pacote), "de": pp.estado_de, "para": pp.estado_para}
                for pp in plano.pastas
                if pp.estado_de in ESTADOS_LEGADOS and not pp.pendentes and not pp.pulo],
            "a_conferir": [
                {"pacote": rel(pp.info.pacote), "estado_anterior": pp.estado_de,
                 "midias_migradas": pp.campos["notebooklm_midias_migradas"]}
                for pp in plano.pastas if pp.pendentes],
            "estados_desconhecidos": [
                {"pacote": rel(pp.info.pacote), "estado": pp.estado_de}
                for pp in plano.pastas
                if pp.estado_de and pp.estado_de not in ESTADOS + ESTADOS_LEGADOS],
            "links_invalidos": [{"pacote": rel(pp.info.pacote), **li}
                                for pp in plano.pastas for li in pp.links_invalidos],
            "nome_notebook_alterado": [
                {"pacote": rel(pp.info.pacote), "de": pp.nome_notebook[0],
                 "para": pp.nome_notebook[1]} for pp in plano.pastas if pp.nome_notebook],
            # caixa marcada no checklist do pacote antigo: o pacote novo não tem
            # checklist, então a marcação fica só no backup
            "marcacoes_nao_reaplicadas": {
                rel(pp.info.pacote): pp.gerador["marcacoes_nao_reaplicadas"]
                for pp in gerados if pp.gerador.get("marcacoes_nao_reaplicadas")},
        }
        saida["midia"] = {
            "arquivos": len(arv.midias()),
            "bytes": sum(m.bytes for m in arv.midias()),
            "por_recurso": dict(sorted(por_recurso.items())),
            "movidos": [_item_midia(plano, m) for m, _ in plano.mover],
            "mantidos": [{**_item_midia(plano, m), "motivo": motivo}
                         for m, _, motivo in plano.manter],
            # mídia local cujo recurso JÁ tem link no pacote: sai do vault, mas
            # não há o que conferir, então não entra em `midias_migradas`
            "com_link_registrado": [{"pasta": pp.rel, "recursos": pp.com_link}
                                    for pp in plano.pastas if pp.com_link],
            "ja_no_backup": plano.midia_ja_no_backup,
        }
        saida["sem_notebook"] = [
            {"pasta": pp.rel, "arquivos": [m.caminho.name for m in pp.info.midias],
             "bytes": sum(m.bytes for m in pp.info.midias), "migrada": pp.migra_midia}
            for pp in plano.pastas if pp.info.midias and not pp.pulo and not pp.tem_notebook]
        saida["tarefas"] = {
            "removidas": [{"arquivo": rel(e["arquivo"]), "linhas": e["linhas"]}
                          for e in plano.edicoes],
            "nao_tocadas": plano.nao_tocadas,
        }
        saida["wikilinks_pendentes"] = plano.wikilinks
    saida["backups"] = {
        "arquivos": len(plano.backups),
        "bytes": sum(t for t, _ in plano.backups.values()),
        "movidos": sorted(plano.backups),
        "ignorados": plano.backups_ignorados,
        "ja_no_backup": plano.backups_ja_no_backup,
    }
    saida["sidecars"] = {"arquivos": len(arv.sidecars),
                         "lista": [rel(s) for s in arv.sidecars]}
    saida["links_simbolicos"] = [rel(p) for p in arv.links]
    saida["espaco_necessario_bytes"] = plano.necessario
    return saida


# --------------------------------------------------------------------------- #
# Execução
# --------------------------------------------------------------------------- #
def _abrir_manifesto(caminho: Path, concurso: str, passo: str) -> Manifesto:
    try:
        return Manifesto(caminho, concurso)
    except (OSError, ValueError) as e:
        raise Parada(passo, str(caminho), f"manifesto ilegível ({e}); nada foi copiado") from e


def recolher_backups(raiz: Path, base: Path) -> list:
    """Passo 6, sobre a árvore como está AGORA. Devolve os caminhos relativos."""
    arv = ler_arvore(raiz)
    alvos = arv.backups_recolhiveis()
    if not alvos:
        return []
    destino = base / SUBPASTA_BACKUPS
    manifesto = _abrir_manifesto(destino / MANIFESTO, raiz.name, "backups")
    feitos = []
    for b in alvos:
        rel = b.relative_to(raiz).as_posix()
        mover_para_backup(b, rel, destino, manifesto, passo="backups")
        feitos.append(rel)
    return feitos


def executar(plano: Plano, tpl: str) -> None:
    """Aplica o plano. Levanta `Parada` na primeira falha — e para ali."""
    raiz = plano.arv.raiz
    if not plano.so_backups:
        for pp in plano.pastas:
            if pp.pulo or pp.gerador["estado"] != "gerado":
                continue
            try:
                r = nlp.gerar_para_pasta(
                    pp.info.pasta, pp.info.assunto_dir, concurso=pp.concurso,
                    materia=pp.materia, leis_dir=pp.leis_dir, tpl=tpl,
                    campos=pp.campos or None)
            except Exception as e:
                raise Parada("pacotes", pp.rel, f"{type(e).__name__}: {e}") from e
            if r.get("estado") != "gerado":
                raise Parada("pacotes", pp.rel, f"o gerador devolveu {r.get('estado')!r} "
                                                f"onde a simulação previu 'gerado'")
        if plano.mover:
            manifesto = _abrir_manifesto(plano.base / MANIFESTO, raiz.name, "midia")
            for m, _ in plano.mover:
                mover_para_backup(m.caminho, plano.rel(m.caminho), plano.base, manifesto,
                                  passo="midia", recurso=m.recurso)
        for ed in plano.edicoes:
            try:
                guardar(ed["arquivo"])
                escrever_atomico(ed["arquivo"], ed["novo"])
            except OSError as e:
                raise Parada("tarefas", plano.rel(ed["arquivo"]),
                             f"{type(e).__name__}: {e}") from e
    feitos = recolher_backups(raiz, plano.base)
    if sorted(feitos) != sorted(plano.backups):
        # não é falha de cópia: os arquivos estão no backup. É a simulação que
        # previu outra lista, e isso tem de aparecer em vez de sair como sucesso
        so_previstos = sorted(set(plano.backups) - set(feitos))
        so_feitos = sorted(set(feitos) - set(plano.backups))
        raise Parada("backups", "", f"backups recolhidos diferentes dos previstos "
                                    f"(previstos e não recolhidos: {so_previstos}; "
                                    f"recolhidos sem previsão: {so_feitos})")


# --------------------------------------------------------------------------- #
# Entrada
# --------------------------------------------------------------------------- #
def backup_dir_padrao(concurso_dir: Path) -> Path:
    return (RAIZ_PADRAO_DO_BACKUP / f"{date.today().isoformat()}-{SUFIXO_DO_BACKUP}"
            / concurso_dir.name)


def recusa_do_backup_dir(concurso_dir: Path, backup_dir: Path) -> str:
    """Por que este `--backup-dir` não serve — ou "" quando serve.

    O backup existe para tirar arquivo do vault. Dentro da pasta do concurso ele
    seria varrido pela própria migração; num ancestral dela, o espelho dos caminhos
    cairia por cima do original; e em qualquer outro canto do vault a mídia
    continuaria sendo sincronizada, que é o que se quer deixar de fazer.
    """
    c, b = concurso_dir.resolve(), backup_dir.resolve()
    if b == c:
        return "é a própria pasta do concurso"
    if c in b.parents:
        return "fica dentro da pasta do concurso"
    if b in c.parents:
        return "é um ancestral da pasta do concurso"
    vault = next((a for a in (c, *c.parents) if (a / ".obsidian").is_dir()), None)
    if vault is not None and vault in b.parents:
        return f"fica dentro do vault ({vault})"
    if b.exists() and not b.is_dir():
        return "existe e não é uma pasta"
    return ""


def migrar(concurso_dir: Path, backup_dir: Path | None = None, *, aplicar: bool = False,
           incluir_sem_notebook: bool = False, so_backups: bool = False) -> tuple[dict, int]:
    """Planeja e, com `aplicar`, executa. Devolve `(relatório, exit code)`."""
    if not concurso_dir.is_dir():
        return {"erro": f"não é uma pasta: {concurso_dir}"}, SAIDA_RECUSADO
    raiz = concurso_dir.resolve()
    base = (backup_dir or backup_dir_padrao(raiz)).resolve()
    motivo = recusa_do_backup_dir(raiz, base)
    if motivo:
        return {"erro": f"--backup-dir recusado: {motivo}", "concurso_dir": str(raiz),
                "backup_dir": str(base)}, SAIDA_RECUSADO
    try:
        tpl = "" if so_backups else TEMPLATE.read_text(encoding="utf-8")
    except OSError as e:
        return {"erro": f"template do pacote ilegível: {e}"}, SAIDA_RECUSADO

    plano = planejar(raiz, base, incluir_sem_notebook=incluir_sem_notebook,
                     so_backups=so_backups, tpl=tpl)
    if not so_backups and not plano.arv.pastas:
        # varrer e não achar nada FALHA ALTO: sair com sucesso sobre zero pastas é
        # o que fez o `fix_notebooklm_packs.py` passar sem migrar pacote nenhum
        return {"erro": f"nenhuma pasta de aprofundamento encontrada em {raiz}",
                "concurso_dir": str(raiz)}, SAIDA_RECUSADO
    rel = relatorio(plano)

    # tudo o que pode impedir a cópia é conferido ANTES de a primeira escrita
    for man in (base / MANIFESTO, base / SUBPASTA_BACKUPS / MANIFESTO):
        try:
            Manifesto(man, raiz.name)
        except (OSError, ValueError) as e:
            return {**rel, "erro": f"manifesto ilegível em {man} ({e}); nada foi escrito"}, \
                SAIDA_PAROU
    if plano.necessario:
        livre = espaco_livre(base)
        if livre < plano.necessario + MARGEM_DE_ESPACO:
            return {**rel, "erro": (
                f"espaço insuficiente em {base}: a migração precisa copiar "
                f"{plano.necessario} bytes (mais {MARGEM_DE_ESPACO} de folga) e há "
                f"{livre} livres; nada foi escrito")}, SAIDA_PAROU
    if not aplicar:
        return rel, SAIDA_OK

    rel["aplicado"] = True
    try:
        executar(plano, tpl)
    except Parada as e:
        previsto = rel["depois"]
        rel["depois"] = contagens(ler_arvore(raiz))
        return {**rel, "erro": e.motivo, "depois_previsto": previsto,
                "parou_em": {"passo": e.passo, "arquivo": e.arquivo}}, SAIDA_PAROU

    medido = contagens(ler_arvore(raiz))
    if medido != rel["depois"]:
        divergencias = {k: {"previsto": rel["depois"].get(k), "medido": medido.get(k)}
                        for k in sorted(set(medido) | set(rel["depois"]))
                        if medido.get(k) != rel["depois"].get(k)}
        rel["depois"] = medido
        return {**rel, "erro": "o resultado não é o que a simulação previu",
                "divergencias": divergencias}, SAIDA_PAROU
    return rel, SAIDA_OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Migra um concurso da mídia baixada do NotebookLM para o recurso por "
                    "link: regenera os pacotes, tira a mídia do vault (com cópia "
                    "conferida) e recolhe os backups. Simula por padrão.")
    ap.add_argument("--concurso-dir", type=Path, required=True,
                    help="a pasta do concurso (.../CONCURSOS/<CONCURSO>)")
    ap.add_argument("--aplicar", action="store_true",
                    help="grava; sem isto nada é escrito, nem no vault nem no backup")
    ap.add_argument("--backup-dir", type=Path, default=None,
                    help="para onde vão a mídia e os backups (padrão: "
                         "~/.local/share/concursos/backup/<AAAA-MM-DD>-recursos-notebooklm/"
                         "<CONCURSO>/). Não pode ficar dentro do vault")
    ap.add_argument("--relatorio", type=Path, default=None,
                    help="grava também neste arquivo o JSON que sai em stdout")
    ap.add_argument("--incluir-sem-notebook", action="store_true",
                    help="migra também a mídia da pasta SEM notebook registrado — o "
                         "backup passa a ser a única cópia")
    ap.add_argument("--so-backups", action="store_true",
                    help="faz só o último passo: recolhe os *.bak / *.bak.md da árvore "
                         "do concurso para <backup-dir>/backups-do-conteudo/")
    args = ap.parse_args(argv)

    if args.so_backups and args.incluir_sem_notebook:
        ap.error("--incluir-sem-notebook não vale com --so-backups, que não mexe em mídia")
    if args.relatorio is not None and args.concurso_dir.is_dir():
        raiz, alvo = args.concurso_dir.resolve(), args.relatorio.resolve()
        if alvo == raiz or raiz in alvo.parents:
            ap.error("--relatorio não pode ficar dentro da pasta do concurso")

    rel, codigo = migrar(args.concurso_dir, args.backup_dir, aplicar=args.aplicar,
                         incluir_sem_notebook=args.incluir_sem_notebook,
                         so_backups=args.so_backups)
    saida = json.dumps(rel, indent=2, ensure_ascii=False)
    if args.relatorio is not None:
        args.relatorio.parent.mkdir(parents=True, exist_ok=True)
        args.relatorio.write_text(saida + "\n", encoding="utf-8")
    print(saida)
    if rel.get("erro"):
        sys.stderr.write(f"ERRO: {rel['erro']}\n")
    elif not args.aplicar:
        sys.stderr.write("Simulação: nada foi escrito. Rode de novo com --aplicar para gravar.\n")
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())

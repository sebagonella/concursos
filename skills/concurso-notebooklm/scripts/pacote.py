#!/usr/bin/env python3
"""
pacote.py — ler e escrever o `_fonte-notebooklm.md`.

É o ÚNICO módulo desta skill que toca o arquivo do pacote. Todo o resto trabalha
sobre o objeto `Pacote`, o que mantém a decisão do que gerar testável sem disco e
sem rede.

O pacote é gerado pela `concurso-aprofunda` e já é contrato completo: o frontmatter
declara o nome do notebook e guarda o LINK de cada recurso, e o corpo traz as
fontes a subir e um prompt por recurso. Nada aqui recalcula esses valores — extrair
identificador de texto corrido foi exatamente o defeito que fez o roteiro do mapa
mental e o do relatório chegarem vazios ao site.

A lista dos recursos, a regra do endereço e os estados vêm de
`recursos_notebooklm.py`, cópia sincronizada da `concurso-aprofunda`: quem grava à
mão (`registrar_recurso.py`), quem grava daqui e quem publica usam a mesma tabela.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from recursos_notebooklm import (
    CHAVES, HOSTS_NOTEBOOKLM, PREFIXO_LINK, chave_link, ler_estado, link_invalido,
    recurso_da_secao,
)

FRONTMATTER = re.compile(r"^(---\s*\n)(.*?)(\n---\s*\n)", re.DOTALL)
LINHA_CHAVE = re.compile(r"^([a-z_][a-z0-9_]*):\s*(.*)$", re.MULTILINE)
ITEM_FONTE = re.compile(r"^\d+\.\s+(?:\*\((?:Refer[êe]ncia)\)\*\s*)?(.*)$", re.MULTILINE)
NOME_EM_CRASE = re.compile(r"`([^`]+)`")

# Os níveis de profundidade, que são o prefixo da pasta `{nivel}--{fonte}`. Quem os
# define é o `aprofundamento_id.py` da concurso-aprofunda; há teste que compara.
NIVEIS = ("padrao", "detalhado")

# Chaves que o template escreve SEM aspas. Gravar com aspas não quebraria ninguém
# (`ler_estado` tira), mas faria o pacote mudar de forma a cada execução.
SEM_ASPAS = ("notebooklm_status",)


@dataclass
class Pacote:
    caminho: Path
    campos: dict = field(default_factory=dict)      # frontmatter inteiro
    prompts: dict = field(default_factory=dict)     # chave do recurso → prompt
    fontes: list = field(default_factory=list)      # nomes de arquivo, na ordem

    @property
    def pasta(self) -> Path:
        return self.caminho.parent

    @property
    def nome_notebook(self) -> str:
        return self.campos.get("nome_notebook", "")

    @property
    def url(self) -> str:
        return self.campos.get("notebooklm_url", "")

    @property
    def notebook_id(self) -> str:
        """O id do notebook: o gravado, ou o que o endereço gravado carrega.

        Notebook criado À MÃO só tem `notebooklm_url` — quem grava `notebooklm_id`
        é a automação. Sem ler o id do endereço, pedir um recurso para esse pacote
        criava um SEGUNDO notebook e trocava o endereço que o usuário colou; e o
        `nlm_conferir` não teria como achar o notebook que já existe.
        """
        return self.campos.get("notebooklm_id", "") or id_do_endereco(self.url)

    @property
    def status(self) -> str:
        return ler_estado(self.campos.get("notebooklm_status"))

    @property
    def nivel(self) -> str:
        """`padrao` ou `detalhado`, do prefixo da pasta; "" se a pasta não segue a
        convenção (o pacote avulso de um teste, por exemplo)."""
        prefixo = self.pasta.name.split("--", 1)[0]
        return prefixo if prefixo in NIVEIS else ""

    def link_de(self, chave: str) -> str:
        """O link registrado para o recurso — `""` se ainda não há."""
        return self.campos.get(chave_link(chave), "")

    @property
    def midias_migradas(self) -> list:
        """Os recursos que tinham mídia baixada, segundo a migração do vault
        (`notebooklm_midias_migradas: "audio,video"`). É lista para CONFERIR, e
        por isso conta como já feito: o recurso existe no notebook, só falta o link."""
        bruto = self.campos.get("notebooklm_midias_migradas", "")
        return [x.strip() for x in bruto.split(",") if x.strip()]


def _valor(bruto: str) -> str:
    """O valor de uma linha `chave: valor`, sem aspas. `null` e `~` são vazio.

    Mesma leitura do `registrar_recurso.py`: o frontmatter também se edita à mão, e
    um `notebooklm_link_audio: null` lido como o texto "null" contaria como link.
    """
    v = bruto.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    # comentário inline do YAML só existe fora de aspas: dentro delas, o `#` é o
    # fragmento do endereço
    v = re.split(r"\s+#", v, maxsplit=1)[0].strip()
    return "" if v.lower() in ("null", "~") else v


def id_do_endereco(url: str) -> str:
    """O id do notebook dentro de um endereço `…/notebook/<id>` — ou `""`.

    Só de endereço que passa na regra da tabela: id tirado de outro host seria
    mandar a automação trabalhar num notebook que não é do NotebookLM.
    """
    if link_invalido(url):
        return ""
    m = re.match(r"^/notebook/([^/]+)/?$", urlsplit(url).path)
    return unquote(m.group(1)) if m else ""


def mesmo_endereco(a: str, b: str) -> bool:
    """Os dois endereços apontam para a mesma coisa?

    Os dois hosts da tabela são o mesmo serviço — o antigo redireciona —, então o
    link que o usuário copiou do navegador e o que a automação monta não são
    "links diferentes" só por causa do host. Tratá-los como
    diferentes faria o `nlm_conferir` acusar conflito em todo pacote registrado à mão.
    """
    if a == b:
        return True
    if link_invalido(a) or link_invalido(b):
        return False
    pa, pb = urlsplit(a), urlsplit(b)
    return ((pa.path.rstrip("/"), pa.query, pa.fragment)
            == (pb.path.rstrip("/"), pb.query, pb.fragment)
            and {pa.netloc.lower(), pb.netloc.lower()} <= set(HOSTS_NOTEBOOKLM))


def ler(caminho: Path) -> Pacote:
    """Lê o pacote. Levanta `ValueError` se não for um pacote reconhecível.

    Falhar alto é deliberado: um pacote sem frontmatter é sinal de arquivo truncado
    ou de outra coisa com o mesmo nome, e seguir em frente criaria um notebook sem
    saber para qual assunto.
    """
    if not caminho.is_file():
        raise ValueError(f"pacote inexistente: {caminho}")
    txt = caminho.read_text(encoding="utf-8")
    m = FRONTMATTER.match(txt)
    if not m:
        raise ValueError(f"pacote sem frontmatter: {caminho}")

    campos = {}
    for linha in m.group(2).split("\n"):
        if linha.lstrip().startswith("#"):
            continue                      # comentário do template
        achado = LINHA_CHAVE.match(linha)
        if achado:
            campos[achado.group(1)] = _valor(achado.group(2))

    corpo = txt[m.end():]
    return Pacote(caminho=caminho, campos=campos,
                  prompts=_prompts_do_corpo(corpo), fontes=_fontes_do_corpo(corpo))


def _prompts_do_corpo(corpo: str) -> dict:
    """Um prompt por recurso, do primeiro bloco cercado de cada seção.

    A seção é reconhecida pelo título, com a regra da tabela (`recurso_da_secao`) —
    a mesma com que o site a reconhece, e que casa também os títulos do pacote
    anterior, de quatro seções. Daí as chaves serem as da tabela (`audio`,
    `relatorio`…), não mais `podcast` e `report`.

    O texto vai para o NotebookLM como está: é o prompt curado pela skill anterior,
    ancorado na nota do vault. Reescrevê-lo aqui seria ter duas versões do mesmo
    prompt, e a do site (que o usuário copia à mão) divergiria da automatizada.
    """
    achados = {}
    for bloco in re.split(r"^##\s+", corpo, flags=re.MULTILINE)[1:]:
        linhas = bloco.split("\n")
        cercas = re.findall(r"^```\s*\n(.*?)^```", "\n".join(linhas[1:]),
                            re.MULTILINE | re.DOTALL)
        if not cercas:
            continue
        recurso = recurso_da_secao(linhas[0].strip())
        if recurso is not None:
            achados.setdefault(recurso.chave, cercas[0].strip())
    return achados


def _fontes_do_corpo(corpo: str) -> list:
    """Os nomes de arquivo da seção 1, na ordem em que devem ser subidos."""
    for bloco in re.split(r"^##\s+", corpo, flags=re.MULTILINE)[1:]:
        linhas = bloco.split("\n")
        if not re.search(r"fontes para subir", linhas[0], re.I):
            continue
        nomes = []
        for item in ITEM_FONTE.findall("\n".join(linhas[1:])):
            achado = NOME_EM_CRASE.search(item)
            if achado:
                nomes.append(achado.group(1))
        return nomes
    return []


def resolver_fontes(pac: Pacote, leis_dir: Path | None = None) -> tuple[list, list]:
    """Casa cada nome de fonte com um arquivo no disco.

    A primeira fonte é a nota do assunto, que vive ao lado do pacote; as demais são
    leis, que vivem na pasta de leis-baixadas do concurso. Devolve
    `(existentes, faltando)` — fonte que não existe vira PENDÊNCIA nomeada, nunca
    upload silencioso de menos.
    """
    existentes, faltando = [], []
    for nome in pac.fontes:
        candidatos = [pac.pasta / nome]
        if leis_dir:
            candidatos.append(Path(leis_dir) / nome)
        achado = next((c for c in candidatos if c.is_file()), None)
        (existentes.append(achado) if achado else faltando.append(nome))
    return existentes, faltando


# --------------------------------------------------------------------------- #
# escrita
# --------------------------------------------------------------------------- #
def _partes(caminho: Path) -> tuple:
    txt = caminho.read_text(encoding="utf-8")
    m = FRONTMATTER.match(txt)
    if not m:
        raise ValueError(f"pacote sem frontmatter: {caminho}")
    return m.group(1), m.group(2).split("\n"), m.group(3), txt[m.end():]


def _escrever(caminho: Path, texto: str) -> None:
    """Escrita atômica: temporário na mesma pasta + `os.replace`.

    O pacote é documento do vault, sincronizado com o Drive, e uma escrita
    interrompida no meio deixaria o usuário sem o roteiro e sem os links.
    """
    tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False,
                                      dir=str(caminho.parent),
                                      prefix=".tmp-", suffix=".md")
    try:
        tmp.write(texto)
        tmp.close()
        os.replace(tmp.name, caminho)
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise


def _linha(chave: str, valor: str) -> str:
    return f"{chave}: {valor}" if chave in SEM_ASPAS else f'{chave}: "{valor}"'


def _indices(linhas: list, chave: str) -> list:
    return [i for i, linha in enumerate(linhas)
            if (a := LINHA_CHAVE.match(linha)) and a.group(1) == chave]


def _por(linhas: list, chave: str, valor: str) -> None:
    """Troca o valor da chave na linha em que ela está, ou a acrescenta.

    Chave nova de link entra junto das outras de link (depois da última, ou do
    endereço do notebook) — é onde o template a põe; as demais vão para o fim do
    frontmatter, que é o caso do `notebooklm_id` na primeira execução.
    """
    idx = _indices(linhas, chave)
    if idx:
        linhas[idx[0]] = _linha(chave, valor)
        return
    onde = len(linhas)
    if chave.startswith(PREFIXO_LINK):
        vizinhas = [i for i, linha in enumerate(linhas)
                    if (a := LINHA_CHAVE.match(linha))
                    and (a.group(1) == "notebooklm_url" or a.group(1).startswith(PREFIXO_LINK))]
        if vizinhas:
            onde = vizinhas[-1] + 1
    linhas.insert(onde, _linha(chave, valor))


def gravar_campos(caminho: Path, campos: dict) -> None:
    """Reescreve SÓ as chaves dadas no frontmatter, preservando o resto.

    Para o que é DA AUTOMAÇÃO (`notebooklm_id`, `_status`, `_gerado_em`,
    `_fontes_*`). Link de recurso não passa por aqui: passa por `registrar_link`,
    que não troca um link por outro sem `--forcar`.
    """
    abre, linhas, fecha, resto = _partes(caminho)
    for chave, valor in campos.items():
        _por(linhas, chave, valor)
    _escrever(caminho, abre + "\n".join(linhas) + fecha + resto)


def guardar(caminho: Path) -> Path:
    """Copia o arquivo para o primeiro nome livre: `X.bak`, `X.2.bak`, `X.3.bak`…

    É o padrão do `backup.py` da `concurso-aprofunda`, copiado e não reinventado:
    backup nunca apaga backup (o segundo `--forcar` não pode levar a única cópia do
    original), e o sufixo final é `.bak`, nunca `.md` — arquivo `.md` aparece no
    Obsidian e seria lido como pacote.
    """
    bak = caminho.with_name(caminho.name + ".bak")
    n = 2
    while bak.exists():
        bak = caminho.with_name(f"{caminho.name}.{n}.bak")
        n += 1
    bak.write_bytes(caminho.read_bytes())
    return bak


def registrar_link(caminho: Path, chave: str, link: str, *, forcar: bool = False,
                   simular: bool = False) -> dict:
    """Grava o link de um recurso — sem nunca trocar um link por outro em silêncio.

    É a regra "Preservar trabalho do usuário" do repositório, com o mesmo desfecho
    do `registrar_recurso.py`: link DIFERENTE já registrado não é sobrescrito; a
    função pula e devolve os dois endereços, para o JSON do comando dizer qual era.
    Com `forcar`, substitui e guarda o pacote como estava num `.bak`.

    Devolve `{"recurso", "estado", …}`, com `estado` em:
        registrado    não havia link; gravou
        inalterado    o link registrado já é este (os dois hosts contam como o mesmo)
        pulado        há OUTRO link registrado — `link_registrado` e `link_recusado`
        substituido   havia outro e `forcar` trocou — `link_anterior` e `backup`
        recusado      o endereço não passa na regra da tabela
        erro          a chave aparece mais de uma vez no frontmatter

    `simular` faz toda a conferência e não escreve: é o `--dry-run` do `nlm_conferir`.
    Nunca levanta por causa do conteúdo; só por pacote ilegível.
    """
    rel = {"recurso": chave}
    if chave not in CHAVES:
        return {**rel, "estado": "erro", "motivo": f"`{chave}` não é recurso da tabela"}
    motivo = link_invalido(link)
    if motivo:
        return {**rel, "estado": "recusado", "link": link, "motivo": motivo}

    abre, linhas, fecha, resto = _partes(caminho)
    campo = chave_link(chave)
    idx = _indices(linhas, campo)
    if len(idx) > 1:
        # dois valores para a mesma chave: cada leitor escolheria um, e gravar em
        # qualquer dos dois seria adivinhar qual o usuário quis manter
        return {**rel, "estado": "erro",
                "motivo": f"a chave `{campo}` aparece {len(idx)} vezes no frontmatter; "
                          f"deixe uma só e rode de novo"}
    anterior = _valor(LINHA_CHAVE.match(linhas[idx[0]]).group(2)) if idx else ""

    if anterior and mesmo_endereco(anterior, link):
        return {**rel, "estado": "inalterado", "link": anterior}
    if anterior and not forcar:
        return {**rel, "estado": "pulado", "link_registrado": anterior,
                "link_recusado": link,
                "motivo": "já há outro link registrado para este recurso; use --forcar "
                          "para substituir (o pacote atual vai para backup)"}

    if simular:
        return {**rel, "estado": "substituido" if anterior else "registrado", "link": link,
                **({"link_anterior": anterior} if anterior else {})}
    # o backup é do arquivo como está no disco, e só agora, quando a escrita é certa
    bak = guardar(caminho) if anterior else None
    _por(linhas, campo, link)
    _escrever(caminho, abre + "\n".join(linhas) + fecha + resto)
    if anterior:
        return {**rel, "estado": "substituido", "link": link, "link_anterior": anterior,
                "backup": bak.name}
    return {**rel, "estado": "registrado", "link": link}

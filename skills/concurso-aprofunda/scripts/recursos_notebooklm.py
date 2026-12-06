#!/usr/bin/env python3
"""
recursos_notebooklm.py — os recursos do NotebookLM, num lugar só (fonte de verdade).

Todo aprofundamento, em qualquer nível, sai com prompt e roteiro para SEIS
recursos: resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste
e relatório. Nenhum é baixado para o vault. O que se guarda é o LINK do recurso,
numa chave plana do frontmatter do pacote (`notebooklm_link_<chave>`), e é esse
link que o site exibe.

Desta tabela derivam, sem repetir a lista:

  - o template do pacote, pelos marcadores que o gerador preenche (as seis chaves
    de link, o título de cada seção, a tabela da seção de registro);
  - o gerador (`notebooklm_pack.py`), que sabe quais chaves têm lugar fixo;
  - o registrador (`registrar_recurso.py`), que valida o recurso e o endereço;
  - o site (`concurso-publica`), que lê os links, reconhece as seções de prompt —
    as de hoje e as do pacote anterior, de quatro recursos — e valida o endereço
    outra vez na leitura, porque o frontmatter também se edita à mão.

Não é executável.

Este módulo é compartilhado: a `concurso-publica` e a `concurso-notebooklm` o usam
por cópia sincronizada, porque as skills se instalam separadas. Alterar aqui muda as
três — edite este arquivo e copie por cima das cópias; há teste nas suítes que
falha se divergirem.
"""
import re
from collections import namedtuple
from urllib.parse import urlsplit

PREFIXO_LINK = "notebooklm_link_"

# chave   — o que vai em `--recurso` e no fim da chave do frontmatter;
# rotulo  — como o recurso é chamado no site e na prosa;
# titulo  — o título da seção do pacote, sem número e sem ícone;
# padrao  — o que reconhece a seção pelo título. Casa também os títulos do pacote
#           anterior ("Podcast (Audio Overview)", "Report (Relatório / Guia de
#           estudos)"): o vault tem pacotes que ainda não foram regenerados.
#
# Os títulos de áudio, vídeo, mapa mental e relatório mantêm o nome em inglês entre
# parênteses porque é por ele que a `concurso-notebooklm` acha o prompt. Os de
# cartões e teste NÃO podem conter "podcast", "audio overview", "mapa mental",
# "mind map", "vídeo", "video overview", "report" nem "relatório": a automação os
# enviaria como prompt de outro recurso. Há teste que trava as duas coisas.
#
# Os ícones de cartões e teste não repetem os que o site já usa para outra coisa:
# 🃏 é o baralho nativo do vault (Spaced Repetition) e ✍️ é o selo de material próprio.
Recurso = namedtuple("Recurso", "chave rotulo icone titulo padrao")

RECURSOS = (
    Recurso("audio", "Resumo em áudio", "🎧", "Resumo em áudio (Audio Overview)",
            re.compile(r"audio overview|podcast|resumo em [áa]udio", re.I)),
    Recurso("video", "Resumo em vídeo", "🎬", "Resumo em vídeo (Video Overview)",
            re.compile(r"video overview|v[íi]deo", re.I)),
    Recurso("mapa_mental", "Mapa mental", "🧠", "Mapa mental (Mind Map)",
            re.compile(r"mind map|mapa mental", re.I)),
    Recurso("cartoes", "Cartões de estudo", "📇", "Cartões de estudo (Flashcards)",
            re.compile(r"flashcards|cart[õo]es de estudo", re.I)),
    Recurso("teste", "Teste", "📝", "Teste (Quiz)",
            re.compile(r"\(quiz\)|\bteste\b", re.I)),
    Recurso("relatorio", "Relatório", "📄", "Relatório (Report)",
            re.compile(r"report|relat[óo]rio", re.I)),
)

CHAVES = tuple(r.chave for r in RECURSOS)
POR_CHAVE = {r.chave: r for r in RECURSOS}


def chave_link(chave: str) -> str:
    """A chave do frontmatter do pacote que guarda o link deste recurso."""
    return PREFIXO_LINK + chave


CHAVES_LINK = tuple(chave_link(c) for c in CHAVES)


def titulo_secao(recurso: Recurso) -> str:
    """O título da seção do pacote, com o ícone — o que vem depois de `## N. `."""
    return f"{recurso.icone} {recurso.titulo}"


def recurso_da_secao(titulo: str):
    """O recurso a que um título de seção do pacote se refere, ou `None`.

    A ordem da tabela decide o empate, e nenhum título gerado empata.
    """
    for r in RECURSOS:
        if r.padrao.search(titulo or ""):
            return r
    return None


# --------------------------------------------------------------------------- #
# Endereço do recurso
# --------------------------------------------------------------------------- #
# O produto foi renomeado em 2026 e o endereço antigo redireciona: os dois hosts
# são o mesmo serviço, e só eles.
HOSTS_NOTEBOOKLM = ("notebook.google.com", "notebooklm.google.com")

# O que não pode aparecer num endereço que vai virar `chave: "valor"` numa linha de
# frontmatter e `href` numa página. Aspas fechariam o valor; espaço e caractere de
# controle não fazem parte de URL nenhuma; e a barra invertida é lida como `/` pelos
# navegadores e como parte do host pelo `urlsplit` — `https://evil.example\@notebook…`
# passaria na conferência de host e abriria outro site.
_PROIBIDO_NO_LINK = re.compile(r"[\s\x00-\x1f\x7f\"'`<>\\]")


def link_invalido(url) -> str:
    """Por que este endereço não serve como link de recurso — ou "" quando serve.

    A regra é uma só, para quem grava e para quem lê: esquema `https` e host
    EXATAMENTE um dos dois do NotebookLM. "Exatamente" exclui subdomínio
    (`notebooklm.google.com.evil.example`), credencial (`notebooklm.google.com@evil…`)
    e porta: o `netloc` inteiro tem de ser o host.
    """
    u = str(url or "")
    if not u.strip():
        return "endereço vazio"
    if _PROIBIDO_NO_LINK.search(u):
        return "endereço com espaço, aspas, barra invertida ou caractere de controle"
    try:
        partes = urlsplit(u)
    except ValueError:
        return "endereço malformado"
    if partes.scheme != "https":
        return "só `https://` é aceito"
    if partes.netloc.lower() not in HOSTS_NOTEBOOKLM:
        return (f"o host `{partes.netloc}` não é do NotebookLM "
                f"(aceitos: {', '.join(HOSTS_NOTEBOOKLM)})")
    return ""


# --------------------------------------------------------------------------- #
# Estado do notebook (`notebooklm_status`)
# --------------------------------------------------------------------------- #
# O que se GRAVA daqui em diante. `conferir` é escrito pela migração das mídias
# antigas: havia arquivo baixado, e alguém precisa conferir se o recurso ainda
# existe no notebook e registrar o link.
ESTADOS = ("nao-criado", "criado", "gerando", "conferir")
# O que ainda se LÊ: valores que a automação gravava quando a mídia era baixada.
ESTADOS_LEGADOS = ("completo", "parcial")


def ler_estado(valor) -> str:
    """O `notebooklm_status` como foi gravado, sem aspas e em minúsculas.

    Não traduz estado antigo em novo: `completo` continua `completo`. Quem lê só
    precisa não quebrar com ele; decidir o que ele vira é trabalho da migração.
    Chave ausente ou vazia é `nao-criado`.
    """
    v = str(valor or "").strip().strip('"').strip("'").strip().lower()
    return v or "nao-criado"

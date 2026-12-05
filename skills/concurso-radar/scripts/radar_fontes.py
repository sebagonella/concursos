#!/usr/bin/env python3
"""radar_fontes.py — busca e leitura das fontes do radar. Só stdlib, sem IA.

Cada tipo de fonte tem um leitor PURO (bytes -> itens), testado contra um recorte da
resposta real em `tests/fixtures/`. A rede fica numa função só (`baixar`), que os
testes substituem.

Duas regras valem para todo leitor:

- **Conteúdo que não é o esperado é erro nomeado, nunca lista vazia.** O portal do
  gov.br respondeu `200 OK` com a página "Estamos em manutenção" na coleta que gerou o
  fixture; lida como "nenhum resultado", a fonte oficial ficaria muda sem ninguém saber.
- **Nunca o texto integral.** Do feed entra o `description` (o trecho que a própria
  fonte oferece); `content:encoded` e `<content>` do Atom não são lidos.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

from radar_comum import id_de, texto_de_html, url_canonica   # noqa: E402

UA_PADRAO = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
LIMITE_BYTES = 5 * 1024 * 1024     # o feed de busca do Gran pesa 0,8 MB; 5 MB é folga

NS_ATOM = "{http://www.w3.org/2005/Atom}"
NS_DC = "{http://purl.org/dc/elements/1.1/}"


class ErroFonte(Exception):
    """Falha de UMA fonte. Quem coleta registra e segue para a próxima."""

    def __init__(self, codigo: str, detalhe: str = ""):
        super().__init__(f"{codigo}: {detalhe}" if detalhe else codigo)
        self.codigo = codigo
        self.detalhe = detalhe


@dataclass
class Resposta:
    status: int
    tipo: str = ""                  # Content-Type, sem parâmetros
    corpo: bytes = b""
    url_final: str = ""
    ultima_modificacao: str = ""    # cabeçalho Last-Modified, como veio


# --------------------------------------------------------------------------- #
# rede
# --------------------------------------------------------------------------- #
def baixar(url: str, timeout: float = 20.0, metodo: str = "GET",
           ler_corpo: bool = True) -> Resposta:
    """Uma requisição. Status HTTP de erro volta na `Resposta` (quem chama decide o que
    404 significa); falha de rede, demora e resposta gigante levantam `ErroFonte`."""
    esquema = urlsplit(url).scheme.lower()
    arquivo_ok = esquema == "file" and os.environ.get("RADAR_PERMITIR_FILE") == "1"
    if esquema not in ("http", "https") and not arquivo_ok:
        raise ErroFonte("url_invalida", f"esquema {esquema!r} não é http(s)")
    req = urllib.request.Request(url, method=metodo, headers={
        "User-Agent": os.environ.get("RADAR_USER_AGENT") or UA_PADRAO,
        "Accept": "*/*",
        "Accept-Language": "pt-BR,pt;q=0.9",
    })
    inicio = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:     # noqa: S310
            status = getattr(r, "status", None) or 200
            tipo = r.headers.get_content_type() if r.headers else ""
            partes: list[bytes] = []
            total = 0
            while ler_corpo and metodo != "HEAD":
                bloco = r.read(65536)
                if not bloco:
                    break
                total += len(bloco)
                if total > LIMITE_BYTES:
                    raise ErroFonte("resposta_grande_demais",
                                    f"passou de {LIMITE_BYTES // (1024 * 1024)} MB")
                # o timeout do socket é por operação; servidor que goteja não tem teto
                if time.monotonic() - inicio > timeout * 3:
                    raise ErroFonte("timeout", f"resposta ainda incompleta após {timeout * 3:g}s")
                partes.append(bloco)
            return Resposta(status, tipo, b"".join(partes), r.geturl(),
                            (r.headers.get("Last-Modified") or "") if r.headers else "")
    except urllib.error.HTTPError as e:
        tipo = e.headers.get_content_type() if e.headers else ""
        return Resposta(e.code, tipo, b"", url)
    except ErroFonte:
        raise
    except (socket.timeout, TimeoutError):
        raise ErroFonte("timeout", f"sem resposta em {timeout:g}s") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise ErroFonte("timeout", f"sem resposta em {timeout:g}s") from None
        raise ErroFonte("rede", str(e.reason)) from None
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise ErroFonte("rede", f"{type(e).__name__}: {e}") from None


# --------------------------------------------------------------------------- #
# utilitários dos leitores
# --------------------------------------------------------------------------- #
def _parece_html(dados: bytes) -> bool:
    ini = dados[:1024].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return ini.startswith(b"<!doctype html") or ini.startswith(b"<html")


def _titulo_html(dados: bytes) -> str:
    m = re.search(rb"<title[^>]*>(.*?)</title>", dados[:50000], re.S | re.I)
    if not m:
        return ""
    return re.sub(r"\s+", " ", m.group(1).decode("utf-8", "replace")).strip()[:120]


def _erro_se_html(dados: bytes, esperado: str) -> None:
    if _parece_html(dados):
        titulo = _titulo_html(dados)
        raise ErroFonte("conteudo_inesperado", f"esperado {esperado}, veio uma página HTML"
                        + (f" (título: {titulo!r})" if titulo else ""))


def _iso_de_rfc822(txt: str | None) -> str | None:
    if not txt or not txt.strip():
        return None
    try:
        return parsedate_to_datetime(txt.strip()).isoformat()
    except (TypeError, ValueError, IndexError):
        return None             # data ilegível fica sem data; não se chuta


def _iso_de_iso8601(txt: str | None) -> str | None:
    if not txt or not txt.strip():
        return None
    try:
        return datetime.fromisoformat(txt.strip().replace("Z", "+00:00")).isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# rss — RSS 2.0 e Atom
# --------------------------------------------------------------------------- #
def itens_rss(dados: bytes) -> list[dict]:
    if not dados.strip():
        raise ErroFonte("conteudo_inesperado", "esperado XML (RSS/Atom), veio resposta vazia")
    _erro_se_html(dados, "XML (RSS/Atom)")
    # o ElementTree expande entidades declaradas no próprio documento; feed de notícia
    # não tem motivo para declará-las, e é assim que se monta um XML-bomba
    if b"<!ENTITY" in dados.upper():
        raise ErroFonte("xml_com_entidades", "o XML declara entidades; recusado")
    try:
        raiz = ET.fromstring(dados)
    except ET.ParseError as e:
        raise ErroFonte("conteudo_inesperado", f"XML malformado: {e}") from None

    if raiz.tag == "rss":
        canal = raiz.find("channel")
        if canal is None:
            raise ErroFonte("conteudo_inesperado", "RSS sem <channel>")
        return [i for i in (_item_rss(it) for it in canal.findall("item")) if i]
    if raiz.tag == NS_ATOM + "feed":
        return [i for i in (_item_atom(e) for e in raiz.findall(NS_ATOM + "entry")) if i]
    raise ErroFonte("conteudo_inesperado", f"raiz <{raiz.tag}> não é RSS 2.0 nem Atom")


def _item_rss(it: ET.Element) -> dict | None:
    link = (it.findtext("link") or "").strip()
    if not link:
        guid = it.find("guid")
        if guid is not None and (guid.text or "").strip().startswith("http") \
                and guid.get("isPermaLink", "true") != "false":
            link = guid.text.strip()
    if not link:
        return None             # sem endereço não há como citar nem deduplicar
    return {
        "titulo": texto_de_html(it.findtext("title") or ""),
        "url": link,
        "publicado_em": _iso_de_rfc822(it.findtext("pubDate"))
                        or _iso_de_iso8601(it.findtext(NS_DC + "date")),
        # `description`, e SÓ ele: `content:encoded` é a matéria inteira
        "resumo": texto_de_html(it.findtext("description") or ""),
    }


def _item_atom(e: ET.Element) -> dict | None:
    link = ""
    for l in e.findall(NS_ATOM + "link"):
        if l.get("rel", "alternate") == "alternate" and l.get("href"):
            link = l.get("href").strip()
            break
    if not link:
        return None
    return {
        "titulo": texto_de_html(e.findtext(NS_ATOM + "title") or ""),
        "url": link,
        "publicado_em": _iso_de_iso8601(e.findtext(NS_ATOM + "published"))
                        or _iso_de_iso8601(e.findtext(NS_ATOM + "updated")),
        "resumo": texto_de_html(e.findtext(NS_ATOM + "summary") or ""),
    }


# --------------------------------------------------------------------------- #
# govbr_busca — página `@@search` do portal gov.br (Plone)
# --------------------------------------------------------------------------- #
_VAZIAS = {"img", "br", "hr", "input", "meta", "link", "area", "base", "col", "embed",
           "source", "track", "wbr"}
_IDS_DA_BUSCA = {"search-results", "search-results-wrapper", "search-results-bar",
                 "search-results-number"}
# links que existem dentro de um resultado e NÃO são o título dele
_NAO_E_TITULO = {"documentLocation", "link-location", "documentAuthor", "link-category"}


class _BuscaPlone(HTMLParser):
    """Lê a lista `searchResults` do template de busca do Plone: um resultado por
    `<li>` (Plone 5/6) ou por `<dt>` + `<dd>` (Plone 4)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pilha: list[tuple[str, frozenset]] = []
        self.titulo_pagina = ""
        self.eh_busca = False
        self.lista_vista = False
        self.resultados: list[dict] = []
        self._prof_lista: int | None = None
        self._atual: dict | None = None
        self._em_title = False
        self._em_link_titulo = False

    def _fechar_atual(self):
        if self._atual and self._atual["url"]:
            self.resultados.append(self._atual)
        self._atual = None
        self._em_link_titulo = False

    def _classes_abertas(self) -> set:
        abertas: set = set()
        for _, cls in self.pilha:
            abertas |= cls
        return abertas

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = frozenset((a.get("class") or "").split())
        if (a.get("id") or "") in _IDS_DA_BUSCA or "searchResults" in classes:
            self.eh_busca = True
        if tag == "title":
            self._em_title = True

        if self._prof_lista is None:
            if "searchResults" in classes:
                self.pilha.append((tag, classes))
                self._prof_lista = len(self.pilha)
                self.lista_vista = True
                return
        else:
            if tag in ("li", "dt") and len(self.pilha) == self._prof_lista:
                self._fechar_atual()
                self._atual = {"titulo": "", "url": "", "resumo": [], "publicado": [],
                               "modificado": [], "time": ""}
            if self._atual is not None:
                if tag == "a" and a.get("href") and not self._atual["url"] \
                        and not ((self._classes_abertas() | classes) & _NAO_E_TITULO):
                    self._atual["url"] = a["href"].strip()
                    self._em_link_titulo = True
                if tag == "time" and a.get("datetime") and not self._atual["time"]:
                    self._atual["time"] = a["datetime"].strip()

        if tag not in _VAZIAS:
            self.pilha.append((tag, classes))

    def handle_endtag(self, tag):
        if tag == "title":
            self._em_title = False
        if tag == "a":
            self._em_link_titulo = False
        for i in range(len(self.pilha) - 1, -1, -1):
            if self.pilha[i][0] == tag:
                del self.pilha[i:]
                break
        if self._prof_lista is not None and len(self.pilha) < self._prof_lista:
            self._fechar_atual()
            self._prof_lista = None

    def handle_data(self, data):
        if self._em_title:
            self.titulo_pagina += data
        if self._atual is None:
            return
        if self._em_link_titulo:
            self._atual["titulo"] += data
        abertas = self._classes_abertas()
        if "croppedDescription" in abertas:
            self._atual["resumo"].append(data)
        if "documentPublished" in abertas:
            self._atual["publicado"].append(data)
        elif "documentModified" in abertas:
            self._atual["modificado"].append(data)


def _data_br(texto: str) -> str | None:
    m = re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b", texto or "")
    if m:
        d, mes, ano = m.groups()
        try:
            return datetime(int(ano), int(mes), int(d)).date().isoformat()
        except ValueError:
            return None
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", texto or "")
    return m.group(1) if m else None


def itens_govbr_busca(dados: bytes, url_base: str) -> list[dict]:
    if not dados.strip():
        raise ErroFonte("conteudo_inesperado", "esperada a página de busca, veio resposta vazia")
    p = _BuscaPlone()
    p.feed(dados.decode("utf-8", "replace"))
    p.close()
    p._fechar_atual()
    if not p.lista_vista:
        if p.eh_busca:
            return []           # página de busca legítima, sem resultado
        titulo = re.sub(r"\s+", " ", p.titulo_pagina).strip()[:120]
        raise ErroFonte("conteudo_inesperado",
                        "a página não tem a lista de resultados da busca do gov.br"
                        + (f" (título: {titulo!r})" if titulo else ""))
    itens = []
    for r in p.resultados:
        publicado = (_iso_de_iso8601(r["time"]) or _data_br(" ".join(r["publicado"]))
                     or _data_br(" ".join(r["modificado"])))
        itens.append({
            "titulo": re.sub(r"\s+", " ", r["titulo"]).strip(),
            "url": urljoin(url_base, r["url"]),
            "publicado_em": publicado,
            "resumo": re.sub(r"\s+", " ", " ".join(r["resumo"])).strip(),
        })
    return itens


# --------------------------------------------------------------------------- #
# pncp_contrato — JSON de UM contrato na API pública do PNCP
# --------------------------------------------------------------------------- #
# O que, mudando, faz do contrato "um item novo": atualização, retificação, valor,
# vigência. Aditivo mexe em pelo menos um deles.
CAMPOS_RETRATO_PNCP = ("dataAtualizacaoGlobal", "dataAtualizacao", "numeroRetificacao",
                       "dataAssinatura", "dataVigenciaInicio", "dataVigenciaFim",
                       "valorInicial", "valorGlobal", "valorAcumulado", "numeroParcelas")


def _reais(v) -> str:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return "não informado"
    return "R$ " + f"{v:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def item_pncp_contrato(dados: bytes, fonte: dict,
                       retrato_anterior: dict | None = None) -> tuple[dict, dict]:
    """Devolve `(item, retrato)`. O id do item muda quando o retrato muda."""
    _erro_se_html(dados, "JSON do PNCP")
    try:
        c = json.loads(dados.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ErroFonte("conteudo_inesperado", f"esperado JSON do PNCP: {e}") from None
    if not isinstance(c, dict) or not c.get("numeroControlePNCP"):
        raise ErroFonte("conteudo_inesperado",
                        "JSON sem `numeroControlePNCP` — não é a resposta de um contrato")

    controle = str(c["numeroControlePNCP"])
    retrato = {k: c.get(k) for k in CAMPOS_RETRATO_PNCP}
    retrato["tipoContrato"] = (c.get("tipoContrato") or {}).get("nome")
    fornecedor = re.sub(r"\s+", " ", str(c.get("nomeRazaoSocialFornecedor") or "")).strip(" -")

    mudou = []
    if retrato_anterior:
        for k, novo in retrato.items():
            antes = retrato_anterior.get(k)
            if antes != novo:
                mudou.append(f"{k}: {antes} → {novo}")

    fatos = (f"Fornecedor: {fornecedor or 'não informado'}; "
             f"assinatura {c.get('dataAssinatura') or '?'}; "
             f"vigência {c.get('dataVigenciaInicio') or '?'} a {c.get('dataVigenciaFim') or '?'}; "
             f"valor global {_reais(c.get('valorGlobal'))}; "
             f"retificação nº {c.get('numeroRetificacao')}.")
    objeto = re.sub(r"\s+", " ", str(c.get("objetoContrato") or "")).strip()
    if mudou:
        resumo = "Mudou desde a última coleta — " + "; ".join(mudou) + ". " + fatos
    elif retrato_anterior:
        resumo = "Sem mudança desde a última coleta. " + fatos
    else:
        resumo = "Primeiro registro no radar. " + fatos + (f" Objeto: {objeto}" if objeto else "")

    rotulo = fonte.get("titulo") or f"PNCP: contrato {controle}"
    item = {
        "id": id_de("pncp", controle, json.dumps(retrato, sort_keys=True, ensure_ascii=False)),
        "titulo": f"{rotulo} — {fornecedor}" + (" (atualizado)" if mudou else ""),
        "url": fonte.get("pagina") or fonte["url"],
        "publicado_em": (c.get("dataAtualizacaoGlobal") or c.get("dataAtualizacao")
                         or c.get("dataPublicacaoPncp")),
        "resumo": resumo,
    }
    return item, retrato


# --------------------------------------------------------------------------- #
# url_existe — o arquivo passou a responder 200
# --------------------------------------------------------------------------- #
def item_url_existe(resp: Resposta, fonte: dict) -> dict | None:
    """`None` enquanto o arquivo não existe (404/410). Qualquer outro status que não
    seja sucesso é erro: 403 de bloqueio lido como "ainda não saiu" seria silêncio para
    sempre."""
    if resp.status in (404, 410):
        return None
    if resp.status not in (200, 206):
        raise ErroFonte(f"http_{resp.status}", "a sonda não conseguiu dizer se o arquivo existe")
    esperado = (fonte.get("tipo_esperado") or "").lower()
    if esperado and esperado not in (resp.tipo or "").lower():
        raise ErroFonte("conteudo_inesperado",
                        f"respondeu {resp.status} com Content-Type {resp.tipo!r}; esperado "
                        f"{esperado!r} — provável página de erro no lugar do arquivo")
    url = fonte["url"]
    nome = unquote(urlsplit(url).path.rsplit("/", 1)[-1]) or url
    resumo = f"A URL passou a responder {resp.status} ({resp.tipo or 'tipo não informado'})."
    if resp.ultima_modificacao:
        resumo += f" Last-Modified: {resp.ultima_modificacao}."
    return {
        "id": id_de("url_existe", url_canonica(url)),
        "titulo": fonte.get("titulo") or f"Arquivo publicado: {nome}",
        "url": url,
        "publicado_em": None,       # a sonda sabe que existe, não quando saiu
        "resumo": resumo,
    }


# --------------------------------------------------------------------------- #
# despacho
# --------------------------------------------------------------------------- #
def coletar_fonte(fonte: dict, baixar_fn=baixar,
                  retrato_anterior: dict | None = None) -> tuple[list[dict], dict | None]:
    """Itens crus de uma fonte (`titulo`, `url`, `publicado_em`, `resumo`, às vezes
    `id`) e, no PNCP, o retrato a guardar. Levanta `ErroFonte`."""
    tipo, url, tmo = fonte["tipo"], fonte["url"], fonte.get("timeout_s", 20.0)

    if tipo == "url_existe":
        resp = baixar_fn(url, timeout=tmo, metodo="HEAD", ler_corpo=False)
        if resp.status in (405, 501):       # servidor que não fala HEAD
            resp = baixar_fn(url, timeout=tmo, metodo="GET", ler_corpo=False)
        item = item_url_existe(resp, fonte)
        return ([item] if item else []), None

    resp = baixar_fn(url, timeout=tmo, metodo="GET", ler_corpo=True)
    if resp.status != 200:
        raise ErroFonte(f"http_{resp.status}", f"a fonte respondeu HTTP {resp.status}")
    if tipo == "rss":
        return itens_rss(resp.corpo), None
    if tipo == "govbr_busca":
        return itens_govbr_busca(resp.corpo, resp.url_final or url), None
    if tipo == "pncp_contrato":
        item, retrato = item_pncp_contrato(resp.corpo, fonte, retrato_anterior)
        return [item], retrato
    raise ErroFonte("tipo_desconhecido", str(tipo))

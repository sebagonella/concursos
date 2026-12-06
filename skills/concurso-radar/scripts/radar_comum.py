#!/usr/bin/env python3
"""radar_comum.py — o que o coletor e o gravador da concurso-radar compartilham.

Só stdlib. Nada aqui toca a rede nem decide relevância: é contrato (listas fechadas de
classe/relevância/origem), normalização de texto e de URL, leitura da configuração e
leitura/escrita do estado.

Onde cada coisa mora, por concurso:

    {CONCURSO}/_COMUM/09-RADAR/
        radar.json                  configuração — escrita pelo humano (ou por --configurar)
        .radar-estado.json          estado do coletor: vistos, pendentes, erro por fonte
        .radar-ultimo-resultado.json   o que o gravador fez da última vez
        00-LINHA-DO-TEMPO.md        uma linha por item relevante; só cresce pelo fim
        itens/AAAA-MM-DD-<slug>.md  uma nota por item de relevância alta ou média
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# --------------------------------------------------------------------------- #
# contrato: listas fechadas. Valor fora delas é erro, nunca palpite.
# --------------------------------------------------------------------------- #
CLASSES = ("edital", "retificacao", "cronograma", "banca", "vagas",
           "conteudo-programatico", "irregularidade", "resultado", "rumor", "outro")
RELEVANCIAS = ("alta", "media", "baixa")
ORIGENS = ("oficial", "imprensa")
TIPOS_FONTE = ("rss", "govbr_busca", "pncp_contrato", "url_existe")
# evento crítico = uma destas classes COM relevância alta
CLASSES_CRITICAS = ("edital", "retificacao", "irregularidade")

PASTA_RADAR = Path("_COMUM") / "09-RADAR"
ARQ_CONFIG = "radar.json"
ARQ_ESTADO = ".radar-estado.json"
ARQ_RESULTADO = ".radar-ultimo-resultado.json"
ARQ_CLASSIFICADO = ".radar-classificado.json"
ARQ_LINHA_DO_TEMPO = "00-LINHA-DO-TEMPO.md"
PASTA_ITENS = "itens"

RESUMO_FONTE_MAX = 300
MAX_POR_EXECUCAO_PADRAO = 25
VERSAO_ESTADO = 1

RE_SLUG_CONCURSO = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")
RE_ID_FONTE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RE_TAG = re.compile(r"^[a-z0-9][a-z0-9/_-]*$")
RE_ID_ITEM = re.compile(r"^[0-9a-f]{16}$")
RE_MARCA_LINHA = re.compile(r"<!--\s*radar:([0-9a-f]{16})\s*-->")

# fontes que varrem um site inteiro filtram por termo; fonte que aponta para UM objeto
# do concurso (um contrato, um arquivo) já foi escolhida a dedo pelo humano
FILTRA_TERMOS_POR_TIPO = {"rss": True, "govbr_busca": True,
                          "pncp_contrato": False, "url_existe": False}

CHAVES_FONTE = {"id", "tipo", "url", "origem", "filtrar_termos", "exigir_tambem",
                "timeout_s", "titulo", "tipo_esperado", "pagina"}
CHAVES_CONFIG = {"concurso", "termos", "termos_excluir", "fontes", "desde",
                 "max_por_execucao", "tags"}


class ErroRadar(Exception):
    """Erro que interrompe o script com mensagem nomeada (configuração, estado, lote)."""

    def __init__(self, codigo: str, detalhe: str = "", problemas: list[str] | None = None):
        super().__init__(f"{codigo}: {detalhe}" if detalhe else codigo)
        self.codigo = codigo
        self.detalhe = detalhe
        self.problemas = problemas or []

    def como_json(self) -> dict:
        d = {"erro": self.codigo, "detalhe": self.detalhe}
        if self.problemas:
            d["problemas"] = self.problemas
        return d


# --------------------------------------------------------------------------- #
# tempo
# --------------------------------------------------------------------------- #
def fuso_local():
    """Brasília. Sem a base de fusos instalada, UTC-3 fixo (não há horário de verão
    desde 2019)."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/Sao_Paulo")
    except Exception:           # noqa: BLE001 - tzdata ausente não pode derrubar o job
        return timezone(timedelta(hours=-3))


def agora() -> datetime:
    return datetime.now(fuso_local()).replace(microsecond=0)


def data_local_de(iso: str | None) -> date | None:
    """A data (em Brasília) de um carimbo ISO. `None` quando não dá para saber —
    nunca uma data inventada."""
    if not iso:
        return None
    txt = iso.strip()
    try:
        if len(txt) == 10:
            return date.fromisoformat(txt)
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:           # carimbo sem fuso (PNCP): vale a data escrita
        return dt.date()
    return dt.astimezone(fuso_local()).date()


# --------------------------------------------------------------------------- #
# texto
# --------------------------------------------------------------------------- #
def normalizar(texto: str) -> str:
    """Sem acento, sem caixa, espaços colapsados — a forma em que termos se comparam."""
    nfkd = unicodedata.normalize("NFKD", texto or "")
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem_acento.casefold()).strip()


@lru_cache(maxsize=512)
def _padrao_termo(termo: str) -> re.Pattern:
    # palavra INTEIRA: "ANPD" não casa "ANPDx" nem "xANPD"; casa "(ANPD)" e "ANPD:"
    return re.compile(r"(?<![0-9a-z])" + re.escape(normalizar(termo)) + r"(?![0-9a-z])")


def casa_termo(termo: str, texto: str) -> bool:
    if not normalizar(termo):
        return False
    return bool(_padrao_termo(termo).search(normalizar(texto)))


def casa_algum(termos: list[str], *textos: str) -> bool:
    junto = " \n ".join(t for t in textos if t)
    return any(casa_termo(t, junto) for t in termos)


class _SoTexto(HTMLParser):
    """Texto visível de um trecho de HTML. Atributos ficam de fora de propósito: o
    `alt` da imagem de capa repete o nome do órgão em TODA matéria do blog, e casar
    termo nele tornaria qualquer item candidato."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self._mudo = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._mudo += 1
        elif tag in ("p", "br", "div", "li"):
            self.partes.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._mudo:
            self._mudo -= 1

    def handle_data(self, data):
        if not self._mudo:
            self.partes.append(data)


def texto_de_html(trecho: str) -> str:
    if not trecho:
        return ""
    p = _SoTexto()
    try:
        p.feed(trecho)
        p.close()
    except Exception:           # noqa: BLE001 - HTML torto não derruba a fonte
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", trecho)).strip()
    return re.sub(r"\s+", " ", "".join(p.partes)).strip()


def truncar(texto: str, limite: int = RESUMO_FONTE_MAX) -> str:
    texto = re.sub(r"\s+", " ", texto or "").strip()
    if len(texto) <= limite:
        return texto
    corte = texto[: limite - 1]
    espaco = corte.rfind(" ")
    if espaco > limite * 0.6:
        corte = corte[:espaco]
    return corte.rstrip(" ,;:.-") + "…"


def slug_de(texto: str, limite: int = 60) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", normalizar(texto)).strip("-")
    if len(base) <= limite:
        return base
    corte = base[:limite]
    if "-" in corte[limite // 2:]:
        corte = corte[: corte.rfind("-")]
    return corte.strip("-")


# --------------------------------------------------------------------------- #
# URL e identidade
# --------------------------------------------------------------------------- #
_RASTREIO = {"fbclid", "gclid", "gclsrc", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid",
             "yclid", "_ga", "_gl", "twclid", "ttclid", "wbraid", "gbraid"}


def _sem_rastreio(query: str) -> str:
    pares = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in _RASTREIO]
    return urlencode(pares, doseq=True)


def url_limpa(url: str) -> str:
    """A URL que vai para a nota: sem fragmento e sem parâmetro de rastreamento."""
    p = urlsplit((url or "").strip())
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, _sem_rastreio(p.query), ""))


def url_canonica(url: str) -> str:
    """A base do id. Ignora esquema, porta padrão, barra final, fragmento e
    rastreamento: o mesmo link divulgado com `?utm_source=` não é notícia nova."""
    p = urlsplit((url or "").strip())
    host = (p.hostname or "").lower()
    if p.port and p.port not in (80, 443):
        host = f"{host}:{p.port}"
    caminho = p.path.rstrip("/") or "/"
    q = _sem_rastreio(p.query)
    return host + caminho + (("?" + q) if q else "")


def id_de(*partes: str) -> str:
    return hashlib.sha256("\x1f".join(partes).encode("utf-8")).hexdigest()[:16]


def id_de_url(url: str) -> str:
    return id_de("url", url_canonica(url))


def eh_http(url: str) -> bool:
    return urlsplit(url or "").scheme.lower() in ("http", "https")


# --------------------------------------------------------------------------- #
# arquivos
# --------------------------------------------------------------------------- #
def pasta_radar(concurso_dir: Path) -> Path:
    return Path(concurso_dir) / PASTA_RADAR


def gravar_atomico(caminho: Path, texto: str) -> None:
    """Escreve num temporário ao lado e troca: job interrompido não deixa JSON pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=caminho.name + ".", suffix=".tmp", dir=str(caminho.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        os.replace(tmp, caminho)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def gravar_json(caminho: Path, dados) -> None:
    gravar_atomico(caminho, json.dumps(dados, ensure_ascii=False, indent=2) + "\n")


# --------------------------------------------------------------------------- #
# configuração (radar.json)
# --------------------------------------------------------------------------- #
def _lista_de_textos(valor, nome: str, problemas: list[str], vazia_ok: bool = True) -> list[str]:
    if valor is None and vazia_ok:
        return []
    if not isinstance(valor, list) or any(not isinstance(x, str) or not x.strip() for x in valor):
        problemas.append(f"`{nome}` tem de ser lista de textos não vazios")
        return []
    if not valor and not vazia_ok:
        problemas.append(f"`{nome}` não pode ser vazia")
    return [x.strip() for x in valor]


def validar_config(cfg, nome_da_pasta: str) -> dict:
    """Devolve a configuração normalizada ou levanta `ErroRadar` listando TUDO o que
    está errado — chave desconhecida inclusive, porque `exigir_tambem` digitado errado
    é um filtro que some em silêncio."""
    problemas: list[str] = []
    if not isinstance(cfg, dict):
        raise ErroRadar("config_invalida", "radar.json tem de ser um objeto JSON")

    extras = {k for k in cfg if not k.startswith("_")} - CHAVES_CONFIG
    if extras:
        problemas.append(f"chave(s) desconhecida(s): {sorted(extras)} "
                         "(comentário leva `_` na frente)")

    if not RE_SLUG_CONCURSO.match(nome_da_pasta):
        problemas.append(f"pasta do concurso fora da convenção UPPERCASE: {nome_da_pasta!r}")
    # config copiada de outro concurso gravaria notícia de um órgão na pasta do outro
    if cfg.get("concurso") != nome_da_pasta:
        problemas.append(f"`concurso` é {cfg.get('concurso')!r}, mas a pasta é "
                         f"{nome_da_pasta!r} — configuração copiada de outro concurso?")

    termos = _lista_de_textos(cfg.get("termos"), "termos", problemas, vazia_ok=False)
    excluir = _lista_de_textos(cfg.get("termos_excluir"), "termos_excluir", problemas)

    desde = cfg.get("desde")
    if desde is not None:
        try:
            if not isinstance(desde, str) or len(desde) != 10:
                raise ValueError
            date.fromisoformat(desde)
        except ValueError:
            problemas.append(f"`desde` tem de ser data ISO AAAA-MM-DD: {desde!r}")
            desde = None

    maximo = cfg.get("max_por_execucao", MAX_POR_EXECUCAO_PADRAO)
    if isinstance(maximo, bool) or not isinstance(maximo, int) or maximo < 1:
        problemas.append("`max_por_execucao` tem de ser inteiro >= 1")
        maximo = MAX_POR_EXECUCAO_PADRAO

    tags = _lista_de_textos(cfg.get("tags"), "tags", problemas)
    for t in tags:
        if not RE_TAG.match(t):
            problemas.append(f"tag fora do padrão (minúsculas, sem acento, sem espaço): {t!r}")

    fontes_cfg = cfg.get("fontes")
    fontes: list[dict] = []
    if not isinstance(fontes_cfg, list):
        problemas.append("`fontes` tem de ser lista")
        fontes_cfg = []
    ids: set[str] = set()
    permite_file = os.environ.get("RADAR_PERMITIR_FILE") == "1"   # só para os testes
    for i, f in enumerate(fontes_cfg):
        rot = f"fontes[{i}]"
        if not isinstance(f, dict):
            problemas.append(f"{rot} tem de ser objeto")
            continue
        fid = f.get("id")
        rot = f"fonte {fid!r}" if isinstance(fid, str) else rot
        ext = {k for k in f if not k.startswith("_")} - CHAVES_FONTE
        if ext:
            problemas.append(f"{rot}: chave(s) desconhecida(s) {sorted(ext)}")
        if not isinstance(fid, str) or not RE_ID_FONTE.match(fid):
            problemas.append(f"{rot}: `id` tem de ser slug minúsculo (a-z, 0-9, hífen)")
        elif fid in ids:
            problemas.append(f"{rot}: `id` repetido")
        else:
            ids.add(fid)
        tipo = f.get("tipo")
        if tipo not in TIPOS_FONTE:
            problemas.append(f"{rot}: `tipo` {tipo!r} fora de {list(TIPOS_FONTE)}")
        if f.get("origem") not in ORIGENS:
            problemas.append(f"{rot}: `origem` {f.get('origem')!r} fora de {list(ORIGENS)}")
        url = f.get("url")
        esquema = urlsplit(url).scheme.lower() if isinstance(url, str) else ""
        if esquema not in ("http", "https") and not (permite_file and esquema == "file"):
            problemas.append(f"{rot}: `url` tem de ser http(s)")
        if "filtrar_termos" in f and not isinstance(f["filtrar_termos"], bool):
            problemas.append(f"{rot}: `filtrar_termos` tem de ser true ou false")
        tambem = _lista_de_textos(f.get("exigir_tambem"), f"{rot}.exigir_tambem", problemas)
        tmo = f.get("timeout_s", 20)
        if isinstance(tmo, bool) or not isinstance(tmo, (int, float)) or not 1 <= tmo <= 120:
            problemas.append(f"{rot}: `timeout_s` tem de ser número entre 1 e 120")
            tmo = 20
        for campo in ("titulo", "tipo_esperado", "pagina"):
            if campo in f and (not isinstance(f[campo], str) or not f[campo].strip()):
                problemas.append(f"{rot}: `{campo}` tem de ser texto não vazio")
        if isinstance(f.get("pagina"), str) and not eh_http(f["pagina"]):
            problemas.append(f"{rot}: `pagina` tem de ser http(s)")
        fontes.append({
            "id": fid, "tipo": tipo, "url": url, "origem": f.get("origem"),
            "filtrar_termos": f.get("filtrar_termos", FILTRA_TERMOS_POR_TIPO.get(tipo, True)),
            "exigir_tambem": tambem, "timeout_s": float(tmo),
            "titulo": f.get("titulo"), "tipo_esperado": f.get("tipo_esperado"),
            "pagina": f.get("pagina"),
        })

    if problemas:
        raise ErroRadar("config_invalida", f"{len(problemas)} problema(s) no radar.json",
                        problemas)
    return {"concurso": nome_da_pasta, "termos": termos, "termos_excluir": excluir,
            "desde": desde, "max_por_execucao": maximo, "tags": tags, "fontes": fontes}


def carregar_config(concurso_dir: Path) -> dict:
    concurso_dir = Path(concurso_dir)
    arq = pasta_radar(concurso_dir) / ARQ_CONFIG
    if not arq.is_file():
        raise ErroRadar("config_ausente", f"não existe {PASTA_RADAR / ARQ_CONFIG} em "
                        f"{concurso_dir.name} — crie com `/concurso-radar "
                        f"{concurso_dir.name} --configurar`")
    try:
        cfg = json.loads(arq.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        raise ErroRadar("config_invalida", f"radar.json ilegível: {e}") from e
    return validar_config(cfg, concurso_dir.name)


def tags_da_nota(cfg: dict, classe: str | None = None) -> list[str]:
    """`area/carreira` é a tag de contexto das notas vizinhas do concurso. A tag do
    concurso em si varia de pasta para pasta (`concurso/bb/previsto`,
    `concurso/sedes-2026`), então vem do `tags` do radar.json; sem ela, deriva do slug."""
    tags = ["area/carreira"]
    tags += cfg["tags"] or ["concurso/" + cfg["concurso"].lower().replace("_", "-")]
    tags.append("concurso/radar")
    if classe:
        tags.append(f"radar/{classe}")
    vistas: set[str] = set()
    return [t for t in tags if not (t in vistas or vistas.add(t))]


# --------------------------------------------------------------------------- #
# estado (.radar-estado.json)
# --------------------------------------------------------------------------- #
def estado_vazio(concurso: str) -> dict:
    return {"versao": VERSAO_ESTADO, "concurso": concurso, "ultima_execucao": None,
            "vistos": {}, "pendentes": {}, "fontes": {}}


def carregar_estado(concurso_dir: Path, concurso: str) -> dict:
    arq = pasta_radar(concurso_dir) / ARQ_ESTADO
    if not arq.exists():
        return estado_vazio(concurso)
    try:
        est = json.loads(arq.read_text(encoding="utf-8"))
        if not isinstance(est, dict):
            raise ValueError("não é objeto")
        for chave in ("vistos", "pendentes", "fontes"):
            if not isinstance(est.setdefault(chave, {}), dict):
                raise ValueError(f"`{chave}` não é objeto")
    except (ValueError, OSError) as e:
        # recomeçar do zero em silêncio reapresentaria tudo como novo; quem decide é o humano
        raise ErroRadar("estado_corrompido", f"{arq.name} ilegível ({e}). Renomeie o arquivo "
                        "para recomeçar: o gravador não duplica nota nem linha já gravada.") from e
    if est.get("concurso") not in (None, concurso):
        raise ErroRadar("estado_de_outro_concurso",
                        f"{arq.name} é de {est.get('concurso')!r}, não de {concurso!r}")
    est["concurso"] = concurso
    est.setdefault("versao", VERSAO_ESTADO)
    est.setdefault("ultima_execucao", None)
    return est


def salvar_estado(concurso_dir: Path, estado: dict) -> None:
    gravar_json(pasta_radar(concurso_dir) / ARQ_ESTADO, estado)


def substituido_por(concurso_dir: Path) -> str | None:
    """Nome da versão irmã que SUBSTITUI este concurso e já tem radar próprio — ou None.

    Na reconciliação a pasta prevista não é renomeada: a oficial nasce ao lado e declara
    `reconciliado_de: <prevista>` no `.meta.json`. Enquanto a oficial não tem
    `09-RADAR/radar.json`, o radar continua AQUI (é ele quem avisa do edital, e parar
    seria ficar cego justamente quando o edital sai). Depois do transporte
    (`radar_transportar.py`) há dois `radar.json` na cadeia, e o que vale é o da versão
    mais nova: este concurso passa a ser pulado.

    Anda a cadeia inteira (prevista -> oficial -> retificada): o radar pode ter sido
    levado direto para a terceira versão, e a do meio não ter radar.
    """
    concurso_dir = Path(concurso_dir)
    metas: dict[str, dict] = {}
    try:
        for irma in sorted(concurso_dir.parent.iterdir()):
            if not irma.is_dir() or irma.name.startswith("."):
                continue
            try:
                meta = json.loads((irma / ".meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(meta, dict):
                metas[irma.name] = meta
    except OSError:
        return None
    atual, vistos = concurso_dir.name, {concurso_dir.name}
    while True:
        seguintes = sorted(n for n, m in metas.items()
                           if m.get("reconciliado_de") == atual and n not in vistos)
        if not seguintes:
            return None
        for nome in seguintes:
            if (pasta_radar(concurso_dir.parent / nome) / ARQ_CONFIG).is_file():
                return nome
        vistos.update(seguintes)
        atual = seguintes[0]


def recusar_se_substituido(concurso_dir: Path) -> None:
    """Quem ESCREVE no radar de um concurso chama isto antes: coletor e gravador."""
    viva = substituido_por(concurso_dir)
    if viva:
        raise ErroRadar("concurso_substituido",
                        f"{Path(concurso_dir).name} foi substituído por {viva}, que já tem "
                        f"radar próprio: o radar roda lá (use a pasta {viva})")


def ids_na_linha_do_tempo(concurso_dir: Path) -> set[str]:
    """O estado é um arquivo oculto e pode não acompanhar o vault entre máquinas; a
    linha do tempo acompanha. O que já está escrito nela não é item novo."""
    arq = pasta_radar(concurso_dir) / ARQ_LINHA_DO_TEMPO
    if not arq.is_file():
        return set()
    try:
        return set(RE_MARCA_LINHA.findall(arq.read_text(encoding="utf-8")))
    except OSError:
        return set()


def ordem_do_lote(item: dict) -> tuple:
    """Mais antigo primeiro; sem data vai para o fim (não se inventa posição)."""
    d = data_local_de(item.get("publicado_em"))
    return (d.isoformat() if d else "9999-99-99", item.get("publicado_em") or "", item["id"])

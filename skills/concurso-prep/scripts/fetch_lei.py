#!/usr/bin/env python3
"""
fetch_lei.py - Baixa uma lei/decreto/resolucao de fonte oficial e gera DOIS formatos:
    - Markdown (.md)  -> ideal para o vault Obsidian (linkavel, pesquisavel, leve)
    - PDF (.pdf)      -> arquivo fiel para leitura/impressao/anexo

Motivacao (item 9 da revisao): o Planalto e a maioria dos portais oficiais servem
as leis em HTML, nao em PDF. O fluxo antigo (fetch_pdf.py --require-pdf) rejeitava
esses downloads. Este script resolve convertendo HTML -> MD e HTML -> PDF.

Uso:
    python fetch_lei.py <url> --slug lei-8742-1993-loas --out-dir <pasta> \
        [--titulo "LOAS - Lei 8.742/1993"] [--formatos md,pdf] [--timeout 30]
        [--manter-revogado] [--forcar]

Texto revogado: o Planalto mantem a redacao antiga na pagina, riscada
(<strike>, <s>, <del> ou style="text-decoration:line-through"). O padrao aqui e
OMITIR o riscado e contar quantos paragrafos sairam (frontmatter
`trechos_revogados_omitidos`). `--manter-revogado` guarda o riscado como ~~texto~~.

Arquivo existente: nunca e sobrescrito em silencio. Igual ao que seria gravado ->
"inalterado". Diferente -> preservado e exit 6; `--forcar` grava por cima depois de
copiar o antigo para `<arquivo>.bak` (ou `.2.bak`, `.3.bak`... — backup nunca
substitui backup).

Estrategia de conversao PDF (tenta em ordem, usa o primeiro disponivel):
    1. weasyprint            (HTML -> PDF, melhor fidelidade tipografica)
    2. reportlab             (a partir do texto/MD extraido; sempre disponivel aqui)
Se nenhum produtor de PDF estiver disponivel, gera so o MD e avisa (exit 2).

Exit codes:
    0 = sucesso (todos os formatos pedidos gerados)
    1 = erro de rede / URL
    2 = baixou e gerou MD, mas nao conseguiu gerar PDF
    3 = argumentos invalidos
    4 = fonte fora da whitelist (quando --whitelist e passada)
    5 = a pagina nao trouxe a lei (texto abaixo de MIN_CHARS_LEI); NADA e gravado
    6 = ja existe arquivo DIFERENTE do que seria gravado; foi preservado (--forcar)
    7 = a fonte nao e HTML (PDF ou binario); NADA e gravado — use fetch_pdf.py

Stdout: uma linha JSON com `gravados`, `inalterados`, `preservados`, `backups`,
`trechos_revogados` e `chars`.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 ConcursoPrepBot/1.3"
)


# --------------------------------------------------------------------------- #
# 1. Download
# --------------------------------------------------------------------------- #
class FonteNaoHTML(Exception):
    """A URL devolveu PDF ou outro binario. Decodificar isso como texto gravava um
    .md de 230 mil caracteres de lixo com cara de norma baixada (as circulares do
    Bacen sao servidas em PDF)."""


def baixar_html(url: str, timeout: int = 30) -> str | None:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset()
    except (URLError, HTTPError, TimeoutError) as e:
        sys.stderr.write(f"  Falha ao baixar: {type(e).__name__}: {e}\n")
        return None
    if raw.lstrip()[:5] == b"%PDF-" or b"\x00" in raw[:2048]:
        raise FonteNaoHTML(url)
    # Planalto usa latin-1 com frequencia; tentar declarado -> utf-8 -> latin-1
    for enc in filter(None, [charset, "utf-8", "latin-1"]):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# 2. HTML -> texto estruturado (paragrafos)
# --------------------------------------------------------------------------- #
_REV_INI, _REV_FIM = "\x02", "\x03"
_REV_SEG = re.compile(_REV_INI + "(.*?)" + _REV_FIM)
_RISCADO_CSS = re.compile(r"text-decoration[^;\"']*line-through", re.IGNORECASE)
# Rotulo de dispositivo no comeco de um trecho riscado: e o que sobra quando o
# Planalto risca o artigo e deixa so a nota "(Revogado pela Lei X)" sem riscar.
_ROTULO_RE = re.compile(
    r"^\s*(Art\.?\s*\d+[ºo°]?(?:-[A-Z])?\.?|§\s*\d+[ºo°]?\.?|Par[aá]grafo [uú]nico\.?"
    r"|[IVXLCDM]+\s*[-–—]|[a-z]\))", re.IGNORECASE)
_SO_NOTAS_RE = re.compile(r"^(\s*\([^()]*\)\s*)+$")


class _TextExtractor(HTMLParser):
    """Extrai texto visivel preservando quebras de paragrafo. Sem dependencias.

    Tres coisas que ja quebraram aqui:
    - `meta` e `link` estavam em _SKIP, mas sao elementos VAZIOS: nao tem tag de
      fechamento, entao o contador de "pulando" nunca voltava a zero e a pagina
      inteira saia com 0 caracteres (Lei 9.613 no Planalto).
    - texto riscado (redacao revogada) saia igual ao vigente: a LGPD baixada
      trazia o Art. 55-A seis vezes, cinco delas revogadas.
    - quebra de linha do FONTE HTML virava quebra de paragrafo, partindo artigo no
      meio da frase. Em HTML, quebra de linha dentro de texto e so espaco.
    """

    _SKIP = {"script", "style", "head", "title", "noscript"}
    _VAZIOS = {"meta", "link", "br", "hr", "img", "input", "base", "col", "area",
               "wbr", "source", "embed", "param", "track"}
    _BLOCK = {"p", "br", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"}
    # Elementos de formatacao: o navegador os mantem ativos mesmo mal aninhados
    # (<p><strike>a</p><p>b</strike>), entao sao contador, nao pilha.
    _RISCO = {"strike", "s", "del"}

    def __init__(self, manter_revogado: bool = False):
        super().__init__(convert_charrefs=True)
        self.manter_revogado = manter_revogado
        self.parts: list[str] = []
        self._skipping = 0
        self._risco_tag = 0
        self._pilha: list[tuple[str, bool]] = []   # (tag, riscado por estilo)
        self._risco_css = 0
        self.trechos_revogados = 0

    # -- pilha de elementos (so para saber onde termina um style=line-through) --
    def _fechar_ate(self, tag: str) -> None:
        for i in range(len(self._pilha) - 1, -1, -1):
            if self._pilha[i][0] == tag:
                for _, riscado in self._pilha[i:]:
                    if riscado:
                        self._risco_css -= 1
                del self._pilha[i:]
                return

    def handle_starttag(self, tag, attrs):
        if tag in self._BLOCK:
            self.parts.append("\n")
        if tag in self._VAZIOS:
            return
        if tag in self._SKIP:
            self._skipping += 1
            return
        if tag in self._RISCO:
            self._risco_tag += 1
            return
        if tag == "p":                      # <p> aberto fecha o <p> anterior
            self._fechar_ate("p")
        estilo = next((v or "" for k, v in attrs if k == "style"), "")
        riscado = bool(_RISCADO_CSS.search(estilo))
        self._pilha.append((tag, riscado))
        if riscado:
            self._risco_css += 1

    def handle_startendtag(self, tag, attrs):
        if tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._BLOCK:
            self.parts.append("\n")
        if tag in self._VAZIOS:
            return
        if tag in self._SKIP:
            if self._skipping:
                self._skipping -= 1
            return
        if tag in self._RISCO:
            if self._risco_tag:
                self._risco_tag -= 1
            return
        self._fechar_ate(tag)

    def handle_data(self, data):
        if self._skipping:
            return
        if not data.strip():
            if data:
                self.parts.append(" ")
            return
        data = re.sub(r"\s+", " ", data)
        if self._risco_tag or self._risco_css:
            self.parts.append(_REV_INI + data + _REV_FIM)
        else:
            self.parts.append(data)

    def _resolver_revogado(self, linha: str) -> str | None:
        """Devolve a linha sem o riscado (ou com ~~riscado~~); None = linha some."""
        if _REV_INI not in linha:
            return linha
        self.trechos_revogados += 1
        if self.manter_revogado:
            junto = re.sub(_REV_FIM + r"(\s*)" + _REV_INI, r"\1", linha)
            return _REV_SEG.sub(
                lambda m: f"~~{m.group(1).strip()}~~" if m.group(1).strip() else "",
                junto)
        visivel = re.sub(r"\s+", " ", _REV_SEG.sub(" ", linha)).strip()
        if not visivel:
            return None
        rot_vis = _ROTULO_RE.match(visivel)
        if rot_vis and not visivel[rot_vis.end():].strip(" .-–—"):
            # Sobrou so o rotulo ("Art. 16."): o Planalto riscou o texto e deixou
            # o numero do artigo de fora. Artigo sem texto nao e artigo.
            return None
        if _SO_NOTAS_RE.match(visivel):
            # Sobrou so nota entre parenteses. Se ela diz que o dispositivo foi
            # revogado, o rotulo riscado volta ("Art. 4º (Revogado pela Lei X)"):
            # sem ele a nota fica orfa e ninguem sabe o que foi revogado. Qualquer
            # outra nota ("Redacao dada por...") pertence a redacao antiga e some
            # com ela — a redacao nova vem no paragrafo seguinte, com a nota dela.
            if not re.search(r"revogad|vetad", visivel, re.IGNORECASE):
                return None
            riscado = " ".join(m.group(1) for m in _REV_SEG.finditer(linha))
            rot = _ROTULO_RE.match(riscado)
            return f"{rot.group(1).strip()} {visivel}" if rot else visivel
        return visivel

    def get_text(self) -> str:
        linhas = []
        for linha in "".join(self.parts).split("\n"):
            linha = self._resolver_revogado(linha)
            if linha is not None:
                linhas.append(linha)
        txt = "\n".join(linhas)
        txt = re.sub(r"[ \t]+", " ", txt)
        txt = re.sub(r"\n[ \t]+", "\n", txt)
        txt = re.sub(r"[ \t]+\n", "\n", txt)
        txt = re.sub(r"\n{3,}", "\n\n", txt)
        return txt.strip()


def extrair(html: str, manter_revogado: bool = False) -> tuple[str, int]:
    """(texto, nº de paragrafos com redacao revogada encontrados)."""
    parser = _TextExtractor(manter_revogado=manter_revogado)
    parser.feed(html)
    parser.close()
    texto = parser.get_text()
    return texto, parser.trechos_revogados


def html_para_texto(html: str, manter_revogado: bool = False) -> str:
    return extrair(html, manter_revogado)[0]


# --------------------------------------------------------------------------- #
# 3. texto -> Markdown (com leve realce de estrutura juridica)
# --------------------------------------------------------------------------- #
ART_RE = re.compile(r"^\s*(Art\.?\s*\d+[ºo\-A-Z]*)", re.IGNORECASE)
PARAG_RE = re.compile(r"^\s*(§\s*\d+[ºo]?|Par[aá]grafo [uú]nico)", re.IGNORECASE)
CAPITULO_RE = re.compile(r"^\s*(T[IÍ]TULO|CAP[IÍ]TULO|SE[ÇC][AÃ]O|LIVRO)\b", re.IGNORECASE)


def texto_para_markdown(texto: str, titulo: str, url: str,
                        trechos_revogados: int = 0,
                        manter_revogado: bool = False) -> str:
    if manter_revogado:
        chave = f"trechos_revogados_mantidos: {trechos_revogados}"
        nota = (f"> {trechos_revogados} parágrafo(s) trazem redação revogada, "
                "mantida ~~riscada~~. O que vale é o que não está riscado.")
    else:
        chave = f"trechos_revogados_omitidos: {trechos_revogados}"
        nota = (f"> {trechos_revogados} parágrafo(s) com redação revogada foram "
                "omitidos; o histórico de redações está na fonte.")
    linhas_out = [
        "---",
        f'title: "{titulo}"',
        "tipo: legislacao",
        f"fonte: {url}",
        f"baixado_em: {datetime.now().strftime('%Y-%m-%d')}",
        chave,
        "tags: [legislacao, concurso/material]",
        "---",
        "",
        f"# {titulo}",
        "",
        f"> Fonte oficial: {url}  ",
        f"> Baixado automaticamente em {datetime.now().strftime('%d/%m/%Y')}. "
        "Texto de domínio público. Confira sempre a versão vigente na fonte.",
    ]
    if trechos_revogados:
        linhas_out.append(nota)
    linhas_out.append("")
    for linha in texto.split("\n"):
        l = linha.strip()
        if not l:
            linhas_out.append("")
            continue
        if CAPITULO_RE.match(l):
            linhas_out.append(f"## {l}")
        elif ART_RE.match(l):
            m = ART_RE.match(l)
            linhas_out.append(f"**{m.group(1)}**{l[m.end():]}")
        elif PARAG_RE.match(l):
            linhas_out.append(f"- {l}")
        else:
            linhas_out.append(l)
    md = "\n".join(linhas_out)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip() + "\n"


# --------------------------------------------------------------------------- #
# 4. Geradores de PDF
# --------------------------------------------------------------------------- #
def pdf_via_weasyprint(html: str, dest: Path) -> bool:
    try:
        from weasyprint import HTML  # type: ignore
    except Exception:
        return False
    try:
        HTML(string=html).write_pdf(str(dest))
        return dest.exists() and dest.stat().st_size > 100
    except Exception as e:
        sys.stderr.write(f"  weasyprint falhou: {e}\n")
        return False


def pdf_via_reportlab(texto: str, titulo: str, dest: Path) -> bool:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.enums import TA_JUSTIFY
    except Exception:
        return False
    try:
        doc = SimpleDocTemplate(
            str(dest), pagesize=A4,
            leftMargin=2 * cm, rightMargin=2 * cm,
            topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=titulo,
        )
        styles = getSampleStyleSheet()
        body = ParagraphStyle(
            "corpo", parent=styles["Normal"], fontSize=9.5,
            leading=13, alignment=TA_JUSTIFY, spaceAfter=4,
        )
        h = ParagraphStyle("h", parent=styles["Title"], fontSize=15, spaceAfter=10)
        story = [Paragraph(_xml_escape(titulo), h), Spacer(1, 6)]
        for par in texto.split("\n"):
            par = par.strip()
            if par:
                story.append(Paragraph(_xml_escape(par), body))
            else:
                story.append(Spacer(1, 4))
        doc.build(story)
        return dest.exists() and dest.stat().st_size > 100
    except Exception as e:
        sys.stderr.write(f"  reportlab falhou: {e}\n")
        return False


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------- #
# 5. Whitelist de dominio (integra com item 12)
# --------------------------------------------------------------------------- #
def dominio_permitido(url: str, whitelist: list[str]) -> bool:
    if not whitelist:
        return True
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in whitelist)


# --------------------------------------------------------------------------- #
# 6. Arquivo existente: nunca sobrescrever em silencio
# --------------------------------------------------------------------------- #
_LINHA_DE_DATA = re.compile(r"^(baixado_em: .*|> Baixado automaticamente em .*)$", re.M)


def _sem_data(md: str) -> str:
    """O .md so difere de um dia para o outro pela data do download."""
    return _LINHA_DE_DATA.sub("", md)


def caminho_de_backup(path: Path) -> Path:
    """Primeiro nome livre: X.bak, X.2.bak, X.3.bak... Backup nunca apaga backup
    (o segundo --forcar destruia a unica copia do original). Termina sempre em
    .bak, que e o que a concurso-publica e o Obsidian ignoram."""
    cand = path.with_name(path.name + ".bak")
    n = 2
    while cand.exists():
        cand = path.with_name(f"{path.name}.{n}.bak")
        n += 1
    return cand


def fazer_backup(path: Path) -> Path:
    dest = caminho_de_backup(path)
    dest.write_bytes(path.read_bytes())
    return dest


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
# Abaixo disto nao se baixou a lei: e cabecalho, pagina de erro ou resposta vazia.
# A LOAS inteira tem ~90 mil chars; o menor decreto util passa folgado de 800.
MIN_CHARS_LEI = 800


def main():
    ap = argparse.ArgumentParser(description="Baixa lei e gera MD + PDF")
    ap.add_argument("url")
    ap.add_argument("--slug", required=True, help="nome base do arquivo (sem extensao)")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--titulo", default=None, help="titulo legivel; default = slug")
    ap.add_argument("--formatos", default="md,pdf", help="csv: md,pdf (default ambos)")
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--whitelist", default="", help="csv de dominios confiaveis (item 12)")
    ap.add_argument("--manter-revogado", action="store_true",
                    help="guarda a redacao revogada como ~~riscado~~ em vez de omitir")
    ap.add_argument("--forcar", action="store_true",
                    help="grava por cima de arquivo existente diferente (faz .bak antes)")
    args = ap.parse_args()

    formatos = {f.strip().lower() for f in args.formatos.split(",") if f.strip()}
    if not formatos <= {"md", "pdf"}:
        sys.stderr.write("ERRO: --formatos aceita apenas md,pdf\n")
        sys.exit(3)

    whitelist = [d.strip().lower() for d in args.whitelist.split(",") if d.strip()]
    if not dominio_permitido(args.url, whitelist):
        sys.stderr.write(f"BLOQUEADO: {args.url} fora da whitelist {whitelist}\n")
        sys.exit(4)

    titulo = args.titulo or args.slug
    args.out_dir.mkdir(parents=True, exist_ok=True)

    try:
        html = baixar_html(args.url, args.timeout)
    except FonteNaoHTML:
        sys.stderr.write(
            f"ERRO: {args.url} devolveu PDF/binario, nao HTML. NADA foi gravado — "
            f"baixe com fetch_pdf.py (o texto sai com pdftotext, nao daqui).\n")
        sys.exit(7)
    if html is None:
        sys.exit(1)

    texto, n_rev = extrair(html, args.manter_revogado)
    # Texto curto = nao se baixou a lei. Antes isto era um AVISO no stderr e o
    # script seguia: gravava um .md so com cabecalho (384 chars para a LOAS),
    # imprimia "OK md:" e saia com codigo 0. O arquivo entrava no vault com cara
    # de lei baixada, e nada distinguia "baixei" de "nao baixei nada".
    # Nao achar tem de falhar alto — e a mesma regra que ja vale para quem varre
    # pastas de aprofundamento.
    if len(texto) < MIN_CHARS_LEI:
        motivo = ("A pagina nao e a lei, ou a fonte nao respondeu."
                  if not n_rev else
                  f"{n_rev} paragrafo(s) estavam riscados: a norma foi revogada "
                  "inteira, ou a marcacao da pagina esta quebrada.")
        sys.stderr.write(
            f"ERRO: so {len(texto)} chars extraidos de {args.url} (minimo "
            f"{MIN_CHARS_LEI}). {motivo} "
            f"NADA foi gravado — registre pendencia e baixe manualmente.\n")
        sys.exit(5)

    rel = {"gravados": {}, "inalterados": {}, "preservados": {}, "backups": {},
           "trechos_revogados": n_rev, "revogado": "mantido" if args.manter_revogado else "omitido",
           "chars": len(texto)}

    # --- Markdown ---
    if "md" in formatos:
        md = texto_para_markdown(texto, titulo, args.url, n_rev, args.manter_revogado)
        md_path = args.out_dir / f"{args.slug}.md"
        gravar = True
        if md_path.exists():
            atual = md_path.read_text(encoding="utf-8", errors="replace")
            if _sem_data(atual) == _sem_data(md):
                gravar = False
                rel["inalterados"]["md"] = str(md_path)
                sys.stderr.write(f"= md:  {md_path} ja esta igual a fonte; nada gravado\n")
            elif not args.forcar:
                gravar = False
                rel["preservados"]["md"] = str(md_path)
                sys.stderr.write(
                    f"PRESERVADO md: {md_path} existe e difere do que seria gravado "
                    f"(anotacao sua, ou a lei mudou). Use --forcar para substituir "
                    f"(o atual vai para .bak).\n")
            else:
                rel["backups"]["md"] = str(fazer_backup(md_path))
        if gravar:
            md_path.write_text(md, encoding="utf-8")
            rel["gravados"]["md"] = str(md_path)
            sys.stderr.write(f"OK md:  {md_path} ({len(md)} chars, "
                             f"{n_rev} trecho(s) revogado(s) {rel['revogado']}s)\n")

    # --- PDF ---
    pdf_ok = True
    if "pdf" in formatos:
        pdf_path = args.out_dir / f"{args.slug}.pdf"
        if pdf_path.exists() and not args.forcar:
            # PDF nao se compara byte a byte (carrega data de criacao): existente
            # fica, e so --forcar regenera.
            rel["preservados"]["pdf"] = str(pdf_path)
            sys.stderr.write(f"PRESERVADO pdf: {pdf_path} ja existe (--forcar regenera)\n")
        else:
            if pdf_path.exists():
                rel["backups"]["pdf"] = str(fazer_backup(pdf_path))
            ok = pdf_via_weasyprint(html, pdf_path) or pdf_via_reportlab(texto, titulo, pdf_path)
            if ok:
                rel["gravados"]["pdf"] = str(pdf_path)
                sys.stderr.write(f"OK pdf: {pdf_path} ({pdf_path.stat().st_size} bytes)\n")
            else:
                pdf_ok = False
                sys.stderr.write("ERRO: nenhum gerador de PDF disponivel (weasyprint/reportlab).\n")

    print(json.dumps(rel, ensure_ascii=False))
    if "pdf" in formatos and not pdf_ok:
        sys.exit(2)
    if "md" in rel["preservados"]:
        sys.exit(6)
    sys.exit(0)


if __name__ == "__main__":
    main()

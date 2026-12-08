#!/usr/bin/env python3
"""caderno_pdf.py — o caderno do simulado de UMA pessoa em PDF, para mandar por mensagem.

Quem não usa o Obsidian vê o caderno no site, e o site só abre na rede de casa. O PDF é o
mesmo caderno num arquivo que vai por mensagem ou para a impressora: a capa, as matérias,
os textos-base por parágrafo, com o número que a questão cita ("parágrafo 3"), os
enunciados, as alternativas e os recortes da prova original como imagem. Na última página, a folha de
respostas para imprimir e o jeito de mandar as letras de volta, que o
`corrigir_simulado.py transcrever` entende.

O PDF é lido do `caderno.md` que o `montar_simulado.py` gravou, e de nada mais da pasta da
pessoa: nem do banco de questões, onde está o gabarito. Ele não substitui o caderno nem a
folha do vault; nasce ao lado deles, como `caderno.pdf`.

O PDF guarda nos metadados o hash do que o gerou (o caderno, os recortes e a versão do
gerador). Com o mesmo hash, é IGUAL e nada muda; com outro (o caderno foi remontado), é
DESATUALIZADO e fica como está. `--forcar` refaz nos dois casos, com backup fora do vault.

Precisa do `reportlab` (dependência opcional, a mesma do `fetch_lei.py` da concurso-prep).
Sem ele, recusa com `sem_reportlab` e não grava nada. A fonte é a DejaVu Sans quando a
máquina a tem, porque cobre os símbolos de matemática; sem ela, a Helvetica, e o JSON lista
em `caracteres_sem_fonte` o que ela não desenha — nunca um quadrado calado no lugar.

Saída: JSON no stdout. Código 0 = feito (ou simulado); 1 = o PDF existente ficou como
estava (desatualizado); 2 = recusado, nada gravado.

Uso:
    python caderno_pdf.py --concurso-dir <C> --cargo <CARGO> --pessoa <P> --simulado SIM-NN
        [--aplicar] [--forcar] [--backup-dir D]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from montar_simulado import (                                   # noqa: E402
    ARQ_CADERNO, ARQ_SIMULADO, PASTA_RECORTES, PASTA_SIMULADOS, RE_SIM,
)
from recorte import DPI as DPI_DO_RECORTE                       # noqa: E402
from simula_comum import (                                      # noqa: E402
    SAIDA_DIVERGIU, SAIDA_OK, SAIDA_RECUSADO, ErroPlaneja, ErroSimula, backup_dir_padrao,
    guardar_backup, recusa_do_backup_dir, rel,
)
from planeja_comum import RE_SLUG, pasta_da_inscricao, substituido_por  # noqa: E402

ARQ_PDF = "caderno.pdf"
GERADOR_VERSAO = 2
RE_HASH_NO_PDF = re.compile(rb"caderno_sha256=([0-9a-f]{64})")
RE_EMBED = re.compile(r"^!\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]\s*$")
RE_LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\\?\|([^\]]*))?\]\]")
RE_QUESTAO = re.compile(r"^\*\*(\d{1,3})\.\*\*\s*(.*)$")
RE_ALTERNATIVA = re.compile(r"^-\s+\(([A-Z])\)\s*(.*)$")
RE_CALLOUT = re.compile(r"^\[!(\w+)\]\s*(.*)$")
# o número do parágrafo, sozinho no começo da linha e seguido de dois espaços ("1  Ler no
# escuro"): é assim que o leitor da Cesgranrio entrega o texto-base, linha a linha como na
# coluna da prova
RE_MARCA_PARAGRAFO = re.compile(r"^(\d{1,2})\s{2,}(\S.*)$")
RE_CITA_LINHA = re.compile(r"\b(linhas?|lines?)\s+\d", re.I)
RE_CREDITO = re.compile(r"^(Disponível em|Disponivel em|Available (at|in|from)|Fonte:|Source:|"
                        r"Retrieved|Acesso em|Adaptado|Adapted|[A-ZÀ-Ý][A-ZÀ-Ý'-]{2,}(\s[A-ZÀ-Ý'-]+)*,\s)")
ENCLITICOS = {"o", "a", "os", "as", "lo", "la", "los", "las", "no", "na", "nos", "nas", "lhe",
              "lhes", "me", "te", "se", "vos"}
FONTES_DEJAVU = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu"),
                 Path("/usr/share/fonts/TTF"), Path("/Library/Fonts"), Path.home() / ".fonts"]


# --------------------------------------------------------------------------- #
# entrada
# --------------------------------------------------------------------------- #
def localizar(concurso_dir: Path, cargo: str, pessoa: str, sim_id: str) -> dict:
    if not (concurso_dir / ".meta.json").is_file():
        raise ErroSimula("meta_ilegivel", f"{concurso_dir.name}/.meta.json ausente")
    viva = substituido_por(concurso_dir)
    if viva:
        raise ErroSimula("versao_substituida", f"{concurso_dir.name} foi substituído por {viva}: o "
                                               "simulado da versão anterior não muda")
    for rotulo, valor in (("--cargo", cargo), ("--pessoa", pessoa)):
        if not RE_SLUG.match(valor or ""):
            raise ErroSimula("nome_invalido", f"{rotulo} {valor!r}: nome de pasta em UPPERCASE")
    if not RE_SIM.match(sim_id or ""):
        raise ErroSimula("simulado_invalido", f"--simulado {sim_id!r}: use SIM-NN")
    sim_dir = pasta_da_inscricao(concurso_dir, cargo, pessoa) / PASTA_SIMULADOS / sim_id
    caderno = sim_dir / ARQ_CADERNO
    if not caderno.is_file():
        raise ErroSimula("simulado_desconhecido", f"{rel(sim_dir, concurso_dir)}/{ARQ_CADERNO} não existe")
    try:
        dados = json.loads((sim_dir / ARQ_SIMULADO).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErroSimula("simulado_ilegivel", f"{ARQ_SIMULADO}: {e}") from e
    n_total = len(dados.get("questoes") or [])
    if not n_total:
        raise ErroSimula("simulado_ilegivel", f"{ARQ_SIMULADO} sem questões")
    return {"concurso_dir": concurso_dir, "sim_dir": sim_dir, "id": sim_id, "caderno": caderno,
            "n_total": n_total}


def frontmatter_e_corpo(texto: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n?", texto, re.S)
    if not m:
        return {}, texto
    fm = {}
    for linha in m.group(1).splitlines():
        k, sep, v = linha.partition(":")
        if sep and not linha.startswith((" ", "-")):
            fm[k.strip()] = v.strip()
    return fm, texto[m.end():]


def imagem_do_embed(alvo: str, sim_dir: Path) -> Path | None:
    """O recorte embutido: está sempre em `recortes/` do simulado (o `montar_simulado.py`
    o grava lá); o caminho do wikilink é do vault, que pode nem existir onde o PDF é feito."""
    p = sim_dir / PASTA_RECORTES / Path(alvo.strip()).name
    return p if p.is_file() else None


def ler_caderno(loc: dict) -> dict:
    """O caderno em blocos, na ordem: título, nota, cabeçalhos, texto-base, questão,
    alternativa, imagem, aviso e parágrafo."""
    fm, corpo = frontmatter_e_corpo(loc["caderno"].read_text(encoding="utf-8"))
    blocos: list[dict] = []
    imagens: list[Path] = []
    faltam: list[str] = []
    letras: set[str] = set()
    citacao: list[str] = []

    def fechar_citacao():
        if not citacao:
            return
        m = RE_CALLOUT.match(citacao[0])
        if m:
            corpo_aviso = " ".join(l for l in [m.group(2)] + citacao[1:] if l)
            blocos.append({"tipo": "aviso", "texto": corpo_aviso})
        elif blocos and blocos[-1]["tipo"] == "rotulo_texto":
            blocos.append({"tipo": "texto_base", "linhas": list(citacao)})
        else:
            blocos.append({"tipo": "nota", "texto": " ".join(l for l in citacao if l)})
        citacao.clear()

    for linha in corpo.splitlines():
        if linha.startswith(">"):
            citacao.append(linha[1:][1:] if linha[1:2] == " " else linha[1:])
            continue
        fechar_citacao()
        s = linha.strip()
        if not s:
            continue
        m = RE_EMBED.match(s)
        if m:
            img = imagem_do_embed(m.group(1), loc["sim_dir"])
            if img:
                imagens.append(img)
                blocos.append({"tipo": "imagem", "caminho": img})
            else:
                faltam.append(Path(m.group(1)).name)
                blocos.append({"tipo": "aviso", "texto": f"O recorte {Path(m.group(1)).name} não "
                                                         "está na pasta do simulado."})
            continue
        if s.startswith("# "):
            blocos.append({"tipo": "titulo", "texto": s[2:]})
        elif s.startswith("## "):
            blocos.append({"tipo": "bloco", "texto": s[3:]})
        elif s.startswith("### "):
            blocos.append({"tipo": "materia", "texto": s[4:]})
        elif (m := RE_QUESTAO.match(s)):
            blocos.append({"tipo": "questao", "n": int(m.group(1)), "texto": m.group(2)})
        elif (m := RE_ALTERNATIVA.match(s)):
            letras.add(m.group(1))
            blocos.append({"tipo": "alternativa", "letra": m.group(1), "texto": m.group(2)})
        elif s.startswith("**Texto**"):
            blocos.append({"tipo": "rotulo_texto", "texto": s})
        else:
            blocos.append({"tipo": "paragrafo", "texto": s})
    fechar_citacao()
    return {"fm": fm, "blocos": blocos, "imagens": imagens, "recortes_ausentes": faltam,
            "letras": sorted(letras) or list("ABCDE")}


def _emendar(linhas: list[str], texto_todo: str) -> str:
    """As linhas de um parágrafo numa só. A palavra cortada no fim da linha ("im-" +
    "possível") se emenda; o hífen fica quando é de verdade: o pronome ("escapou-" + "lhe")
    ou a palavra que o texto escreve com hífen em outro lugar ("dia-" + "a-dia")."""
    saida = ""
    for linha in linhas:
        linha = re.sub(r"\s+", " ", linha).strip()
        if not linha:
            continue
        m = re.search(r"(\w+)-$", saida)
        if m and re.match(r"[a-zà-ÿ]", linha):
            seguinte = re.match(r"[\wà-ÿ]+", linha).group(0)
            composta = f"{m.group(1)}-{seguinte}"
            if seguinte.lower() in ENCLITICOS or composta in texto_todo.replace(f"{m.group(1)}-\n", ""):
                saida += linha
            else:
                saida = saida[:-1] + linha
        elif saida.endswith("/") or (re.search(r"\d-$", saida) and linha[:1].isdigit()):
            saida += linha
        else:
            saida += (" " if saida else "") + linha
    return saida


def estruturar_texto(linhas: list[str], pode_juntar: bool) -> dict | None:
    """O texto-base em título, parágrafos numerados e crédito — ou None, e o PDF mantém as
    linhas como estão: quando uma questão cita a linha (juntar mudaria a linha) ou quando
    o texto não tem os parágrafos numerados 1, 2, 3… (não há como saber onde cada um
    começa)."""
    if not pode_juntar:
        return None
    marcas = []
    for i, linha in enumerate(linhas):
        m = RE_MARCA_PARAGRAFO.match(linha.strip())
        if m and int(m.group(1)) == len(marcas) + 1:
            marcas.append(i)
    if len(marcas) < 2:
        return None
    texto_todo = "\n".join(l.strip() for l in linhas)
    fim = len(linhas)
    for i in range(marcas[-1] + 1, len(linhas)):
        if RE_CREDITO.match(linhas[i].strip()):
            fim = i
            break
    paragrafos = []
    for k, ini in enumerate(marcas):
        ate = marcas[k + 1] if k + 1 < len(marcas) else fim
        primeira = RE_MARCA_PARAGRAFO.match(linhas[ini].strip()).group(2)
        paragrafos.append((k + 1, _emendar([primeira] + linhas[ini + 1:ate], texto_todo)))
    return {"titulo": _emendar(linhas[:marcas[0]], texto_todo),
            "paragrafos": paragrafos,
            "credito": _emendar(linhas[fim:], texto_todo)}


def hash_das_entradas(loc: dict, cad: dict) -> str:
    h = hashlib.sha256(f"gerador={GERADOR_VERSAO}\n".encode())
    h.update(loc["caderno"].read_bytes())
    for img in cad["imagens"]:
        h.update(img.name.encode() + b"\0" + img.read_bytes())
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
def _reportlab():
    try:
        import reportlab                                    # noqa: F401
        return True
    except ImportError:
        return False


def _fonte() -> tuple[str, str, str | None]:
    """(normal, negrito, caminho da família) — DejaVu se a máquina tem, senão Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for d in FONTES_DEJAVU:
        normal, negrito = d / "DejaVuSans.ttf", d / "DejaVuSans-Bold.ttf"
        if normal.is_file() and negrito.is_file():
            try:
                pdfmetrics.registerFont(TTFont("Caderno", str(normal)))
                pdfmetrics.registerFont(TTFont("Caderno-Negrito", str(negrito)))
                pdfmetrics.registerFontFamily("Caderno", normal="Caderno", bold="Caderno-Negrito",
                                              italic="Caderno", boldItalic="Caderno-Negrito")
                return "Caderno", "Caderno-Negrito", str(d)
            except Exception:                               # noqa: BLE001
                continue
    return "Helvetica", "Helvetica-Bold", None


def sem_fonte(cad: dict) -> list[str]:
    """Os caracteres que a Helvetica (WinAnsi) não desenha."""
    texto = "".join(b.get("texto", "") + "".join(b.get("linhas") or []) for b in cad["blocos"])
    fora = set()
    for ch in texto:
        try:
            ch.encode("cp1252")
        except UnicodeEncodeError:
            fora.add(ch)
    return sorted(fora)


def _inline(texto: str) -> str:
    """Markdown da linha → o mini-HTML do reportlab. Link vira o rótulo: no papel não se clica."""
    t = RE_LINK.sub(lambda m: m.group(2) or Path(m.group(1)).stem, texto)
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    return t


def gerar_pdf(loc: dict, cad: dict, sha: str) -> tuple[bytes, dict]:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    normal, negrito, familia = _fonte()
    base = ParagraphStyle("base", fontName=normal, fontSize=10, leading=13.5)
    st = {
        "titulo": ParagraphStyle("titulo", base, fontName=negrito, fontSize=15, leading=19, spaceAfter=6),
        "bloco": ParagraphStyle("bloco", base, fontName=negrito, fontSize=13, leading=17,
                                spaceBefore=10, spaceAfter=4),
        "materia": ParagraphStyle("materia", base, fontName=negrito, fontSize=11.5, leading=15,
                                  spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#333333")),
        "paragrafo": ParagraphStyle("paragrafo", base, spaceAfter=5),
        "nota": ParagraphStyle("nota", base, textColor=colors.HexColor("#444444"), spaceAfter=5),
        "aviso": ParagraphStyle("aviso", base, fontSize=9, leading=12, borderColor=colors.HexColor("#b26b00"),
                                borderWidth=0.6, borderPadding=4, backColor=colors.HexColor("#fff6e5"),
                                spaceBefore=4, spaceAfter=8),
        "rotulo_texto": ParagraphStyle("rotulo_texto", base, spaceBefore=4, spaceAfter=3),
        "texto_base": ParagraphStyle("texto_base", base, fontSize=9.5, leading=12.5, leftIndent=10,
                                     spaceAfter=8),
        "texto_titulo": ParagraphStyle("texto_titulo", base, fontName=negrito, fontSize=10.5,
                                       leading=14, alignment=TA_CENTER, spaceBefore=2, spaceAfter=6),
        "texto_paragrafo": ParagraphStyle("texto_paragrafo", base, fontSize=10, leading=13.5,
                                          leftIndent=22, firstLineIndent=-22, alignment=TA_JUSTIFY,
                                          spaceAfter=5),
        "texto_credito": ParagraphStyle("texto_credito", base, fontSize=8, leading=10.5,
                                        textColor=colors.HexColor("#555555"), spaceBefore=2,
                                        spaceAfter=10),
        "questao": ParagraphStyle("questao", base, spaceBefore=8, spaceAfter=3),
        "alternativa": ParagraphStyle("alternativa", base, leftIndent=26, firstLineIndent=-18,
                                      spaceAfter=1.5),
        "folha": ParagraphStyle("folha", base, fontSize=10, leading=13, alignment=TA_CENTER),
    }
    margem = 1.8 * cm
    largura_util = A4[0] - 2 * margem
    altura_util = A4[1] - 2 * margem - 0.8 * cm

    def imagem(p: Path):
        """O recorte no tamanho em que está impresso na prova original (ele é feito a
        `DPI_DO_RECORTE`), reduzido só se não couber na página."""
        img = Image(str(p))
        w, h = img.imageWidth * 72 / DPI_DO_RECORTE, img.imageHeight * 72 / DPI_DO_RECORTE
        escala = min(1.0, largura_util / w, altura_util / h)
        img.drawWidth, img.drawHeight = w * escala, h * escala
        img.hAlign = "LEFT"
        return img

    fluxo, questao_atual = [], []
    textos_por_linha: list[str] = []
    # juntar as linhas muda a linha de cada palavra: só quando nenhuma questão cita a linha
    pode_juntar = not any(RE_CITA_LINHA.search(b.get("texto", "")) for b in cad["blocos"]
                          if b["tipo"] in ("questao", "alternativa"))

    def soltar_questao():
        """A questão inteira na mesma página quando cabe; a longa (texto de mais de uma
        página) segue solta, para não abrir uma página quase vazia antes dela."""
        if questao_atual:
            if len(questao_atual) <= 8:
                fluxo.append(KeepTogether(list(questao_atual)))
            else:
                fluxo.extend(questao_atual)
            questao_atual.clear()

    for b in cad["blocos"]:
        t = b["tipo"]
        if t in ("questao", "titulo", "bloco", "materia", "rotulo_texto"):
            soltar_questao()
        if t == "imagem":
            alvo = questao_atual if questao_atual else fluxo
            alvo.append(imagem(b["caminho"]))
            continue
        if t == "texto_base":
            est = estruturar_texto(b["linhas"], pode_juntar)
            if est is None:
                fluxo.append(Paragraph("<br/>".join(_inline(l) for l in b["linhas"]), st["texto_base"]))
                textos_por_linha.append(b["linhas"][0][:60] if b["linhas"] else "")
                continue
            if est["titulo"]:
                fluxo.append(Paragraph(_inline(est["titulo"]), st["texto_titulo"]))
            for n, corpo in est["paragrafos"]:
                fluxo.append(Paragraph(f"<b>{n}.</b>&nbsp;&nbsp;{_inline(corpo)}", st["texto_paragrafo"]))
            if est["credito"]:
                fluxo.append(Paragraph(_inline(est["credito"]), st["texto_credito"]))
            continue
        if t == "questao":
            questao_atual.append(Paragraph(f"<b>{b['n']}.</b> {_inline(b['texto'])}", st["questao"]))
            continue
        if t == "alternativa":
            p = Paragraph(f"({b['letra']})&nbsp;&nbsp;{_inline(b['texto'])}", st["alternativa"])
            (questao_atual if questao_atual else fluxo).append(p)
            continue
        if t == "aviso":
            p = Paragraph("<b>Atenção:</b> " + _inline(b["texto"]), st["aviso"])
            (questao_atual if questao_atual else fluxo).append(p)
            continue
        fluxo.append(Paragraph(_inline(b["texto"]), st[t]))
    soltar_questao()

    # a folha de respostas, para imprimir
    n_total, letras = loc["n_total"], cad["letras"]
    fluxo += [PageBreak(), Paragraph(f"Folha de respostas — {loc['id']}", st["titulo"]),
              Paragraph("Marque uma letra por questão. Deixe em branco a que não respondeu — em "
                        "branco não é chute.", st["paragrafo"]),
              Paragraph("Data: ____/____/________ &nbsp;&nbsp;&nbsp; Tempo gasto: ____h____min",
                        st["paragrafo"]), Spacer(1, 6)]
    colunas = 3 if n_total > 30 else 2 if n_total > 12 else 1
    por_coluna = -(-n_total // colunas)
    larg_n = len(str(n_total))
    linhas = []
    for i in range(por_coluna):
        linha = []
        for c in range(colunas):
            n = c * por_coluna + i + 1
            linha += ([f"{n:0{larg_n}d}"] + [f"( {l} )" for l in letras]) if n <= n_total else \
                     [""] * (1 + len(letras))
            if c < colunas - 1:
                linha.append("")
        linhas.append(linha)
    larg_letra = (largura_util - colunas * 0.9 * cm - (colunas - 1) * 0.5 * cm) / (colunas * len(letras))
    larguras = []
    for c in range(colunas):
        larguras += [0.9 * cm] + [larg_letra] * len(letras)
        if c < colunas - 1:
            larguras.append(0.5 * cm)
    tabela = Table(linhas, colWidths=larguras, rowHeights=0.62 * cm, repeatRows=0)
    estilo = [("FONTNAME", (0, 0), (-1, -1), normal), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
              ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for c in range(colunas):
        col = c * (len(letras) + 2)
        estilo += [("FONTNAME", (col, 0), (col, -1), negrito),
                   ("LINEBELOW", (col, 0), (col + len(letras), -1), 0.3, colors.HexColor("#bbbbbb"))]
    tabela.setStyle(TableStyle(estilo))
    fluxo += [tabela, Spacer(1, 12),
              Paragraph("<b>Para mandar as respostas por mensagem</b>", st["paragrafo"]),
              Paragraph("O número e a letra de cada questão, assim: <b>1A 2C 3- 4E</b> (o traço é a "
                        "que ficou em branco). Diga também a data em que fez e quanto tempo levou.",
                        st["paragrafo"])]

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont(normal, 8)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(margem, 1.0 * cm, f"{loc['id']} · {cad['fm'].get('pessoa', '')}")
        canvas.drawRightString(A4[0] - margem, 1.0 * cm, f"página {doc.page}")
        canvas.restoreState()

    fd, tmp = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        doc = SimpleDocTemplate(tmp, pagesize=A4, leftMargin=margem, rightMargin=margem,
                                topMargin=margem, bottomMargin=margem + 0.4 * cm,
                                title=f"Simulado {loc['id']}", author="concurso-simula",
                                subject=f"{cad['fm'].get('concurso', '')} · {cad['fm'].get('cargo', '')}",
                                keywords=f"caderno_sha256={sha}", invariant=1)
        doc.build(fluxo, onFirstPage=rodape, onLaterPages=rodape)
        dados = Path(tmp).read_bytes()
        paginas = doc.page
    finally:
        Path(tmp).unlink(missing_ok=True)
    return dados, {"fonte": "DejaVu Sans" if familia else "Helvetica", "paginas": paginas,
                   "textos_por_linha": textos_por_linha}


# --------------------------------------------------------------------------- #
# gravar
# --------------------------------------------------------------------------- #
def gravar_bytes(destino: Path, dados: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=destino.parent, prefix=".tmp-", suffix=destino.suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(dados)
        os.replace(tmp, destino)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def hash_do_pdf(pdf: Path) -> str | None:
    try:
        m = RE_HASH_NO_PDF.search(pdf.read_bytes())
    except OSError:
        return None
    return m.group(1).decode() if m else None


def executar(a) -> tuple[int, dict]:
    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    loc = localizar(concurso_dir, a.cargo, a.pessoa, a.simulado)
    cad = ler_caderno(loc)
    sha = hash_das_entradas(loc, cad)
    destino = loc["sim_dir"] / ARQ_PDF
    saida = {"simulado": loc["id"], "pdf": rel(destino, concurso_dir), "questoes": loc["n_total"],
             "recortes": len(cad["imagens"]), "recortes_ausentes": cad["recortes_ausentes"],
             "caderno_sha256": sha, "avisos": []}
    if cad["recortes_ausentes"]:
        saida["avisos"].append(f"recortes que o caderno embute e não estão em {PASTA_RECORTES}/: "
                               + ", ".join(cad["recortes_ausentes"]) + " — o PDF leva um aviso no lugar")
    existente = hash_do_pdf(destino) if destino.is_file() else None
    if destino.is_file() and existente == sha and not a.forcar:
        saida["estado"] = "IGUAL"
        return SAIDA_OK, saida
    if destino.is_file() and not a.forcar:
        saida["estado"] = "DESATUALIZADO"
        saida["avisos"].append(f"{ARQ_PDF} já existe e não é deste caderno — ficou como estava "
                               "(--forcar refaz, com backup fora do vault)")
        return SAIDA_DIVERGIU, saida
    if not _reportlab():
        raise ErroSimula("sem_reportlab", "o PDF precisa do reportlab (pip install reportlab; é a "
                                          "dependência opcional da concurso-prep) — nada foi gravado")
    dados, info = gerar_pdf(loc, cad, sha)
    saida.update(info)
    if info["fonte"] == "Helvetica":
        faltam = sem_fonte(cad)
        saida["caracteres_sem_fonte"] = faltam
        if faltam:
            saida["avisos"].append("sem a fonte DejaVu, a Helvetica não desenha: " + " ".join(faltam)
                                   + " — instale a fonts-dejavu ou mande o caderno pelo site")
    if info["textos_por_linha"]:
        saida["avisos"].append("texto-base sem parágrafos numerados (ou com questão que cita a "
                               "linha): vai com as linhas da prova, na coluna estreita — "
                               + "; ".join(repr(t) for t in info["textos_por_linha"]))
    saida["estado"] = "SUBSTITUIR" if destino.is_file() else "NOVO"
    saida["bytes"] = len(dados)
    if not a.aplicar:
        return SAIDA_OK, saida
    if destino.is_file():
        bd = Path(a.backup_dir).expanduser() if a.backup_dir else backup_dir_padrao("caderno-pdf")
        problema = recusa_do_backup_dir(concurso_dir, bd)
        if problema:
            raise ErroSimula("backup_dir_recusado", f"--backup-dir {problema}")
        saida["backup"] = guardar_backup(destino, concurso_dir, bd.resolve())
    gravar_bytes(destino, dados)
    saida["aplicado"] = True
    return SAIDA_OK, saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concurso-dir", required=True)
    ap.add_argument("--cargo", required=True)
    ap.add_argument("--pessoa", required=True)
    ap.add_argument("--simulado", required=True, help="SIM-NN")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    ap.add_argument("--forcar", action="store_true", help="refaz o PDF que já existe, com backup")
    ap.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-caderno-pdf")
    a = ap.parse_args(argv)
    base = {"comando": "caderno_pdf", "concurso": Path(a.concurso_dir).name, "cargo": a.cargo,
            "pessoa": a.pessoa, "aplicado": False}
    try:
        rc, saida = executar(a)
    except ErroPlaneja as e:
        base.update(e.como_json())
        print(json.dumps(base, ensure_ascii=False, indent=2, default=str))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    base.update(saida)
    print(json.dumps(base, ensure_ascii=False, indent=2, default=str))
    for aviso in base.get("avisos") or []:
        print(f"AVISO: {aviso}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())

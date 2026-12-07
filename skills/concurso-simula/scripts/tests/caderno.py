"""caderno.py — um caderno da Cesgranrio sintético, no formato do `pdftohtml -xml`.

Não é teste: é a fixture dos testes do leitor e do banco. Espelha o XML que o poppler
24.02 dá para a prova A do Agente Comercial do BB 2023 (medido no arquivo real):

- página 892 × 1263, `fontspec` só dentro da primeira página;
- duas colunas, com a origem em 72 e em 468; a alternativa começa na origem e a linha que a
  continua tem recuo 24;
- a marca da questão é o número em negrito, sozinho, numa linha própria, e o enunciado
  começa 20 px abaixo dela; texto de 20 px de altura, uma linha a cada 19 px;
- o XML traz a coluna da DIREITA antes da esquerda (a ordem do arquivo não é a de leitura);
- mobília: "BANCO DO BRASIL" no alto de toda página, o número da página em negrito no
  rodapé (top 1176, centralizado), a marca d'água "RASCUNHO" em cinza claro e, na última
  página, o rascunho como uma imagem do tamanho da página.
"""
from __future__ import annotations

from xml.sax.saxutils import escape

W, H = 892, 1263
ORIGEM = (72, 468)
PASSO = 19
ALTURA = 20
LARGURA_COLUNA = 380
CONTINUACAO = 24            # recuo da linha que continua uma alternativa

FONTES = {
    # nome: (id, tamanho, família, cor)
    "corpo": ("14", 14, "PPFANE+ArialNarrow", "#231f20"),
    "marca": ("20", 18, "PPFANI+Arial", "#231f20"),
    "marca_grande": ("21", 22, "PPFANI+Arial", "#231f20"),
    "secao": ("5", 18, "PPFANI+Arial", "#231f20"),
    "codigo": ("30", 14, "PPFAXX+CourierNewPSMT", "#231f20"),
    "agua": ("40", 60, "PPFANI+Arial", "#d9d9d9"),
    "mobilia": ("1", 9, "PPFANE+ArialNarrow", "#231f20"),
}


def largura(texto: str, recuo: int = 0) -> int:
    return min(int(6.5 * len(texto)) + 1, LARGURA_COLUNA - recuo)


class Caderno:
    def __init__(self, mobilia: bool = True):
        self.mobilia = mobilia
        self.paginas: list[list[dict]] = []
        self.pagina()
        # capa: instruções e o agrupador, como no caderno real
        self.texto("Verifique se este material está em ordem e se o seu nome")
        self.texto("corresponde àquele que consta no cartão-resposta.")
        self.secao("CONHECIMENTOS BÁSICOS")

    # ------------------------------------------------------------------ cursor
    def pagina(self) -> "Caderno":
        self.paginas.append([])
        self.cursor = [110, 110]
        self.lado = 0
        return self

    def coluna(self, lado: int) -> "Caderno":
        self.lado = lado
        return self

    def salto(self, px: int) -> "Caderno":
        self.cursor[self.lado] += px
        return self

    def _x(self, recuo: int) -> int:
        return ORIGEM[self.lado] + recuo

    def _el(self, **el) -> dict:
        el.setdefault("b", False)
        el.setdefault("img", False)
        el["lado"] = self.lado
        self.paginas[-1].append(el)
        return el

    # ------------------------------------------------------------------ conteúdo
    def texto(self, t: str, recuo: int = 0, fonte: str = "corpo", negrito: bool = False,
              altura: int = ALTURA, passo: int = PASSO) -> "Caderno":
        self._el(top=self.cursor[self.lado], left=self._x(recuo), w=largura(t, recuo),
                 h=altura, font=fonte, t=t, b=negrito)
        self.cursor[self.lado] += passo
        return self

    def secao(self, nome: str) -> "Caderno":
        self.salto(8)
        return self.texto(nome, recuo=30, fonte="secao", negrito=True, altura=26, passo=40)

    def marca(self, n: int, altura: int = 24, fonte: str = "marca") -> dict:
        self.salto(16)
        el = self._el(top=self.cursor[self.lado], left=self._x(0), w=9 * len(str(n)),
                      h=altura, font=fonte, t=str(n), b=True)
        self.cursor[self.lado] += 20
        return el

    def questao(self, n: int, enunciado: str, alternativas=None, **marca) -> "Caderno":
        self.marca(n, **marca)
        self.texto(enunciado)
        for letra, alt in zip("ABCDE", alternativas or [f"opção {x} da {n}" for x in "abcde"]):
            self.alt(letra, alt)
        return self

    def alt(self, letra: str, t: str, *continuacao: str) -> "Caderno":
        self.texto(f"({letra}) {t}".rstrip())
        for c in continuacao:
            self.texto(c, recuo=CONTINUACAO)
        return self

    def paragrafo(self, n: int, t: str) -> "Caderno":
        """Parágrafo numerado do texto-base: o número em negrito na origem e o texto ao
        lado, na mesma altura."""
        top = self.cursor[self.lado]
        self._el(top=top, left=self._x(0), w=7, h=ALTURA, font="marca", t=str(n), b=True)
        self._el(top=top, left=self._x(20), w=largura(t, 20), h=ALTURA, font="corpo", t=t)
        self.cursor[self.lado] += PASSO
        return self

    def celulas(self, textos: list[str], vao: int = 70, recuo: int = 0,
                fonte: str = "corpo") -> "Caderno":
        """Fragmentos na mesma linha, separados por um vão maior que o de palavra: as
        células de uma tabela ou as alternativas lado a lado."""
        top, x = self.cursor[self.lado], self._x(recuo)
        for t in textos:
            w = int(6.5 * len(t)) + 1
            self._el(top=top, left=x, w=w, h=ALTURA, font=fonte, t=t)
            x += w + vao
        self.cursor[self.lado] += PASSO
        return self

    def imagem(self, w: int = 200, h: int = 120, recuo: int = 0,
               negativa: bool = False) -> "Caderno":
        self._el(top=self.cursor[self.lado], left=self._x(recuo), w=w, h=h, font=None, t="",
                 img=True, negativa=negativa)
        self.cursor[self.lado] += h + 6
        return self

    def sobrescrito(self, marca: dict, t: str, dx: int, dy: int, h: int = 10) -> "Caderno":
        """Um fragmento pequeno perto da marca (o "th" de "5th")."""
        self._el(top=marca["top"] + dy, left=marca["left"] + dx, w=int(5 * len(t)) + 1, h=h,
                 font="corpo", t=t)
        return self

    # ------------------------------------------------------------------ XML
    def xml(self) -> str:
        paginas = [list(p) for p in self.paginas]
        if self.mobilia:
            paginas.append([{"top": 0, "left": 0, "w": W, "h": H, "img": True, "lado": 0,
                             "font": None, "t": "", "b": False}])
        saida = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<!DOCTYPE pdf2xml SYSTEM "pdf2xml.dtd">', "",
                 '<pdf2xml producer="poppler" version="24.02.0">']
        for i, els in enumerate(paginas, 1):
            saida.append(f'<page number="{i}" position="absolute" top="0" left="0" '
                         f'height="{H}" width="{W}">')
            if i == 1:
                for fid, tam, fam, cor in FONTES.values():
                    saida.append(f'\t<fontspec id="{fid}" size="{tam}" family="{fam}" '
                                 f'color="{cor}"/>')
            if self.mobilia:
                els = els + [
                    {"top": 20, "left": 330, "w": 180, "h": 14, "font": "mobilia",
                     "t": "BANCO DO BRASIL", "b": False, "img": False, "lado": 0},
                    {"top": 1176, "left": 441, "w": 10, "h": 20, "font": "secao",
                     "t": str(i), "b": True, "img": False, "lado": 0},
                    {"top": 600, "left": 250, "w": 400, "h": 70, "font": "agua",
                     "t": "RASCUNHO", "b": False, "img": False, "lado": 0}]
            # o poppler escreve a coluna da direita antes da esquerda
            for e in sorted(els, key=lambda e: (-e["lado"], e["top"])):
                if e["img"] and e.get("negativa"):
                    # fios e algumas figuras vêm com altura negativa no XML real
                    saida.append(f'<image top="{e["top"] + e["h"]}" left="{e["left"]}" '
                                 f'width="{e["w"]}" height="{-e["h"]}" src="p-{i}.png"/>')
                    continue
                if e["img"]:
                    saida.append(f'<image top="{e["top"]}" left="{e["left"]}" '
                                 f'width="{e["w"]}" height="{e["h"]}" src="p-{i}.png"/>')
                    continue
                fid = FONTES[e["font"]][0]
                t = escape(e["t"])
                if e["b"]:
                    t = f"<b>{t}</b>"
                saida.append(f'<text top="{e["top"]}" left="{e["left"]}" width="{e["w"]}" '
                             f'height="{e["h"]}" font="{fid}">{t}</text>')
            saida.append("</page>")
        saida.append("</pdf2xml>")
        return "\n".join(saida) + "\n"

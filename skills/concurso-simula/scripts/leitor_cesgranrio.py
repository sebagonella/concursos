#!/usr/bin/env python3
"""leitor_cesgranrio.py — as questões de um caderno da Cesgranrio, com enunciado,
alternativas, texto-base, figura e tabela, e a página e a região de onde cada uma saiu.

Lê o XML posicional do `pdftohtml -xml` (poppler, o mesmo pacote do `pdftotext` que a
concurso-afere já exige). Cada regra abaixo foi medida nas cinco provas do BB que estão no
vault (350 questões):

1. **Duas colunas.** Recortar o texto corrido "até a próxima marca" errou 39 das 70
   questões da prova A de 2023: em duas colunas, o texto de uma questão não é contíguo. A
   página é lida por faixas: o que atravessa as duas colunas (tabela, enunciado largo) é uma
   faixa, lida de cima para baixo; entre duas faixas, a coluna da esquerda e depois a da
   direita. Cortar cada página ao meio, sem as faixas, ainda errava 13 de 70.
2. **Número de linha não é marca de questão.** O texto de Português e o de Inglês têm a
   linha numerada na margem, com o mesmo número solto da marca. A marca é o número em
   negrito, sozinho, no começo da coluna. O tamanho da fonte não entra na regra: no Agente
   de Tecnologia 2023, as marcas 60 e 62 vêm em outro tamanho. O número da página também é
   negrito, mas fica centralizado no rodapé.
3. **Alternativas na mesma linha:** "(A) 48 (B) 39 (C) 42 (D) 45 (E) 51" (três questões).
4. **O que vem depois da (E) quase sempre é a própria (E)**: a palavra partida que pula de
   coluna ("ofer-" / "tados.") ou o resto de um código. Só é bloco novo o cabeçalho da
   matéria seguinte (linha toda em maiúsculas), o que começa depois de um salto vertical na
   mesma coluna e, numa coluna nova, o que não tem o recuo da alternativa: o quadro "Dado …
   Considere que" do Agente de Tecnologia 2023 está no topo da coluna da direita com recuo
   16, e a continuação de uma alternativa tem recuo 24.
5. **Mobília:** cabeçalho, rodapé e número de página se repetem página a página; a marca
   d'água "RASCUNHO" é cinza; a página de rascunho é uma imagem do tamanho da página. Tudo
   isso sai antes da leitura.

O que o leitor não garante vira `conferencia: revisar`, com o motivo e a página da prova
original: figura, tabela, alternativas fora do padrão ou com o mesmo texto (a fórmula que o
PDF achatou), bloco depois da (E) e a vizinha de uma marca que não foi achada. O leitor não
finge que a questão saiu inteira.
"""
from __future__ import annotations

import re
import statistics
import subprocess
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

TIMEOUT = 180
MARCA_FIGURA = "[figura]"
LETRAS = "ABCDE"
RE_ALT = re.compile(r"\(([A-E])\)")
RE_FONTE_MONO = re.compile(r"courier|mono|consol|lettergothic|lucida ?console", re.I)
# um cabeçalho de seção: letras só maiúsculas, curto, sem parêntese de alternativa
RE_CABECALHO = re.compile(r"^[A-ZÀ-ÖØ-Þ0-9][A-ZÀ-ÖØ-Þ0-9 ,.\-–/]+$")
FRACAO_DA_MOBILIA = 0.3     # aparece em 30% das páginas, ou mais
FRACAO_DA_MARCA = 0.1       # uma origem de coluna tem ao menos 10% das marcas
TOLERANCIA_COLUNA = 8       # px do XML; o vão entre as colunas é bem maior
TOLERANCIA_ORIGEM = 6
TOLERANCIA_RECUO = 4


class ErroLeitura(Exception):
    pass


# --------------------------------------------------------------------------- #
# XML
# --------------------------------------------------------------------------- #
def xml_da_prova(pdf: Path) -> str:
    """O XML do `pdftohtml`, gerado numa pasta temporária: as imagens que ele extrai
    junto são descartadas (só a posição delas interessa)."""
    with tempfile.TemporaryDirectory(prefix="simula-xml-") as d:
        saida = Path(d) / "prova"
        try:
            r = subprocess.run(["pdftohtml", "-xml", "-q", str(pdf), str(saida)],
                               capture_output=True, text=True, timeout=TIMEOUT)
        except FileNotFoundError as e:
            raise ErroLeitura("pdftohtml não encontrado: instale o poppler-utils") from e
        except subprocess.TimeoutExpired as e:
            raise ErroLeitura(f"pdftohtml passou de {TIMEOUT}s em {pdf.name}") from e
        xml = saida.with_suffix(".xml")
        if r.returncode != 0 or not xml.exists():
            raise ErroLeitura(f"pdftohtml falhou em {pdf.name}: {r.stderr.strip()[:200]}")
        return xml.read_text(encoding="utf-8", errors="replace")


def ler_xml(xml: str) -> tuple[dict, list[dict]]:
    """(fontes, páginas). Cada página: {numero, w, h, els}; cada elemento de texto:
    {kind: "t", top, left, w, h, font, b, t}; cada imagem: {kind: "img", top, left, w, h}."""
    xml = re.sub(r"<!DOCTYPE[^>]*>", "", xml)
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ErroLeitura(f"XML do pdftohtml ilegível: {e}") from e
    fontes = {f.get("id"): {"size": int(f.get("size") or 0), "family": f.get("family") or "",
                            "color": (f.get("color") or "#000000").lower()}
              for f in raiz.iter("fontspec")}
    paginas = []
    for pg in raiz.iter("page"):
        p = {"numero": int(pg.get("number")), "w": int(float(pg.get("width"))),
             "h": int(float(pg.get("height"))), "els": []}
        for el in pg:
            caixa = {k: int(float(el.get(a) or 0)) for k, a in
                     (("top", "top"), ("left", "left"), ("w", "width"), ("h", "height"))}
            if caixa["h"] < 0:              # o pdftohtml dá altura negativa a fios e réguas
                caixa["top"], caixa["h"] = caixa["top"] + caixa["h"], -caixa["h"]
            if el.tag == "text":
                p["els"].append(caixa | {"kind": "t", "font": el.get("font"),
                                         "b": el.find(".//b") is not None,
                                         "t": "".join(el.itertext())})
            elif el.tag == "image":
                p["els"].append(caixa | {"kind": "img", "font": None, "b": False, "t": ""})
        paginas.append(p)
    return fontes, paginas


# --------------------------------------------------------------------------- #
# mobília e marcas
# --------------------------------------------------------------------------- #
def _luminancia(cor: str) -> float:
    try:
        r, g, b = (int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    except (ValueError, IndexError):
        return 0.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _chave_mobilia(e: dict) -> tuple:
    return (round(e["top"] / 6), round(e["left"] / 12), re.sub(r"\d+", "#", e["t"].strip()))


def candidatas_a_marca(paginas: list[dict], total: int) -> tuple[list[tuple], list[int]]:
    """(candidatas, origens das colunas). Candidata: número em negrito, sozinho, de 1 a
    `total`, fora do rodapé e do cabeçalho, no começo de uma coluna."""
    soltos = []
    for p in paginas:
        for e in p["els"]:
            s = e["t"].strip()
            if (e["kind"] == "t" and e["b"] and s.isdigit() and 1 <= int(s) <= total
                    and 0.04 * p["h"] < e["top"] < 0.9 * p["h"] and _sozinho(e, p)):
                soltos.append((p["numero"], e))
    lefts = Counter(round(e["left"] / 4) for _, e in soltos)
    minimo = max(2, int(total * FRACAO_DA_MARCA))
    origens = sorted(l * 4 for l, n in lefts.most_common(2) if n >= minimo)
    return ([(pg, e) for pg, e in soltos
             if any(abs(e["left"] - o) <= TOLERANCIA_ORIGEM for o in origens)], origens)


def _sozinho(e: dict, p: dict) -> bool:
    """Nada de texto à direita do número, na mesma altura e na mesma coluna. A marca da
    questão fica numa caixa, com o enunciado embaixo; o número de PARÁGRAFO do texto de
    Português (1 a 7, negrito, no começo da coluna) tem a linha do texto ao lado. Sem esta
    regra, "parágrafos 1–7 + questões 8–70" empatava com "questões 1–70"."""
    meio = p["w"] / 2
    lado = 0 if e["left"] < meio else 1
    limite = meio if lado == 0 else p["w"]
    a, b = e["top"], e["top"] + e["h"]
    for o in p["els"]:
        if o is e or o["kind"] != "t" or not o["t"].strip():
            continue
        if not (e["left"] + e["w"] <= o["left"] < limite):
            continue
        # metade da altura do NÚMERO: o "th" sobrescrito de "5th", logo abaixo da marca
        # 14 da prova A, encosta 5 px nela e não é texto ao lado
        sobrepoe = min(b, o["top"] + o["h"]) - max(a, o["top"])
        if sobrepoe > 0.5 * e["h"]:
            return False
    return True


def mobilia(fontes: dict, paginas: list[dict], marcas: set[int]) -> set[int]:
    """ids dos elementos que não são conteúdo: repetidos em muitas páginas, em cor clara
    (marca d'água) ou imagem do tamanho da página."""
    fora: set[int] = set()
    cont: Counter = Counter()
    for p in paginas:
        cont.update({_chave_mobilia(e) for e in p["els"] if e["kind"] == "t"})
    limite = max(3, int(FRACAO_DA_MOBILIA * len(paginas)))
    repetidas = {k for k, n in cont.items() if n >= limite}
    for p in paginas:
        for e in p["els"]:
            if id(e) in marcas:
                continue
            if e["kind"] == "img":
                if e["w"] * e["h"] >= 0.6 * p["w"] * p["h"]:
                    fora.add(id(e))
                continue
            if _luminancia(fontes.get(e["font"], {}).get("color", "#000000")) > 0.7:
                fora.add(id(e))
            elif _chave_mobilia(e) in repetidas:
                fora.add(id(e))
    return fora


# --------------------------------------------------------------------------- #
# ordem de leitura
# --------------------------------------------------------------------------- #
def _coluna(e: dict, meio: float) -> int:
    if e["left"] + e["w"] <= meio + TOLERANCIA_COLUNA:
        return 0
    if e["left"] >= meio - TOLERANCIA_COLUNA:
        return 1
    return -1                                   # atravessa as duas colunas


def linhas_da_pagina(p: dict, fora: set[int], fontes: dict, tolerancia: float = 3
                     ) -> list[dict]:
    """As linhas da página em ordem de leitura. Cada linha: {pg, regiao, col, top,
    bottom, left, right, kind, partes}. `tolerancia`: quanto o topo de dois fragmentos
    pode diferir para serem a mesma linha (o sobrescrito "th" de "5th" fica 2 px acima)."""
    meio = p["w"] / 2
    els = [e for e in p["els"] if id(e) not in fora]
    for e in els:
        e["col"] = _coluna(e, meio)
    faixas: list[list[int]] = []
    for e in sorted((e for e in els if e["col"] == -1), key=lambda e: e["top"]):
        a, b = e["top"], e["top"] + e["h"]
        if faixas and a <= faixas[-1][1] + 6:
            faixas[-1][1] = max(faixas[-1][1], b)
        else:
            faixas.append([a, b])

    baldes: dict[tuple, list] = defaultdict(list)
    for e in els:
        centro = e["top"] + e["h"] / 2
        f = next((i for i, (a, b) in enumerate(faixas) if a - 2 <= centro <= b + 2), None)
        if f is not None:
            baldes[(2 * f + 1, -1)].append(e)
        else:
            acima = sum(1 for _, b in faixas if centro > b)
            baldes[(2 * acima, max(e["col"], 0))].append(e)

    linhas = []
    for (regiao, col) in sorted(baldes):
        atual: list[dict] = []
        for e in sorted(baldes[(regiao, col)], key=lambda e: (e["top"], e["left"])):
            if e["kind"] == "img" or (atual and (atual[0]["kind"] == "img"
                                                 or e["top"] - atual[0]["top"] > tolerancia)):
                if atual:
                    linhas.append(_linha(atual, p, regiao, col, fontes))
                atual = [e]
            else:
                atual.append(e)
        if atual:
            linhas.append(_linha(atual, p, regiao, col, fontes))
    return linhas


def _linha(partes: list[dict], p: dict, regiao: int, col: int, fontes: dict) -> dict:
    partes = sorted(partes, key=lambda e: e["left"])
    mono = bool(partes) and all(
        RE_FONTE_MONO.search(fontes.get(e["font"], {}).get("family", "")) for e in partes
        if e["kind"] == "t") and partes[0]["kind"] == "t"
    return {"pg": p["numero"], "pw": p["w"], "ph": p["h"], "regiao": regiao, "col": col,
            "top": min(e["top"] for e in partes),
            "bottom": max(e["top"] + e["h"] for e in partes),
            "left": partes[0]["left"], "right": max(e["left"] + e["w"] for e in partes),
            "kind": partes[0]["kind"], "mono": mono, "partes": partes}


def _texto_da_linha(l: dict, vao_celula: float) -> tuple[str, int]:
    """(texto, número de células). Fragmentos separados por um vão grande são células de
    tabela (ou colunas de alternativas na mesma linha)."""
    if l["kind"] == "img":
        return MARCA_FIGURA, 0
    pedacos, celulas, fim = [], 1, None
    for e in l["partes"]:
        t = e["t"] if l["mono"] else e["t"].strip()
        if fim is not None:
            vao = e["left"] - fim
            if vao > vao_celula:
                celulas += 1
                pedacos.append("  ")
            elif not l["mono"]:
                pedacos.append(" ")
        pedacos.append(t)
        fim = e["left"] + e["w"]
    return "".join(pedacos).rstrip(), celulas


# --------------------------------------------------------------------------- #
# leitura
# --------------------------------------------------------------------------- #
def _sequencia(posicoes: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """A maior subsequência estritamente crescente de números, em ordem de leitura. Uma
    marca que falte não derruba as seguintes, e um número solto fora de ordem não entra."""
    if not posicoes:
        return []
    melhor = [1] * len(posicoes)
    antes = [-1] * len(posicoes)
    for i, (n, _) in enumerate(posicoes):
        for j in range(i):
            if posicoes[j][0] < n and melhor[j] + 1 > melhor[i]:
                melhor[i], antes[i] = melhor[j] + 1, j
    i = max(range(len(posicoes)), key=lambda k: melhor[k])
    saida = []
    while i != -1:
        saida.append(posicoes[i])
        i = antes[i]
    return saida[::-1]


AGRUPADORES = ("conhecimentos basicos", "conhecimentos especificos", "conhecimentos gerais",
               "prova objetiva", "redacao")


def vocabulario(secoes: list[str] | None) -> set[str] | None:
    """As palavras dos nomes de seção da capa e dos agrupadores. Sem a capa, None: vale só
    a regra das maiúsculas."""
    if not secoes:
        return None
    return {w for nome in (*secoes, *AGRUPADORES) for w in norm(nome).split()}


def e_cabecalho(texto: str, vocab: set[str] | None = None) -> bool:
    """Linha de cabeçalho de seção. Maiúsculas não bastam: `X1  TEXT NOT NULL,` (SQL do
    Agente de Tecnologia 2023) também é toda maiúscula, e passava por cabeçalho — a (E) da
    questão 69 perdia o resto do código. Com o vocabulário da capa, cada palavra da linha
    tem de estar num nome de seção ("ATUALIDADES" e "DO MERCADO FINANCEIRO" partidas em
    duas linhas continuam cabeçalho)."""
    s = texto.strip()
    letras = [c for c in s if c.isalpha()]
    if not (len(letras) >= 4 and len(s) <= 70 and not s.startswith("(")
            and all(c.isupper() for c in letras) and RE_CABECALHO.match(s)):
        return False
    if vocab is None:
        return True
    palavras = norm(s).split()
    return bool(palavras) and all(w in vocab for w in palavras)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


def ler(xml: str, total: int, secoes: list[str] | None = None) -> dict:
    """{questoes, textos, avisos, origens}. `questoes[n]` traz enunciado, alternativas,
    linhas (para a região) e motivos de conferência; `textos` são os blocos que vêm antes
    de uma questão e não pertencem à anterior (texto-base, quadro de dados)."""
    fontes, paginas = ler_xml(xml)
    vocab = vocabulario(secoes)
    candidatas, origens = candidatas_a_marca(paginas, total)
    ids_cand = {id(e) for _, e in candidatas}
    fora = mobilia(fontes, paginas, ids_cand)

    alturas = [e["h"] for p in paginas for e in p["els"]
               if e["kind"] == "t" and e["t"].strip() and id(e) not in fora]
    altura = statistics.median(alturas) if alturas else 16
    vao_celula = 1.5 * altura
    linhas: list[dict] = []
    for p in paginas:
        linhas.extend(linhas_da_pagina(p, fora, fontes, max(3, 0.25 * altura)))

    # cada marca vira o começo de uma questão; a marca sai da linha em que está
    posicoes = []
    for i, l in enumerate(linhas):
        for e in l["partes"]:
            if id(e) in ids_cand:
                posicoes.append((int(e["t"].strip()), i))
    escolhidas = _sequencia(posicoes)
    marca_da_linha = {i: n for n, i in escolhidas}
    avisos = []
    achados = [n for n, _ in escolhidas]
    faltam = [n for n in range(1, total + 1) if n not in set(achados)]
    if faltam:
        avisos.append(f"marca não encontrada para as questões {faltam}: elas ficam fora do banco")

    segmentos: list[tuple[int | None, list[dict]]] = [(None, [])]
    for i, l in enumerate(linhas):
        if i in marca_da_linha:
            resto = [e for e in l["partes"] if id(e) not in ids_cand]
            segmentos.append((marca_da_linha[i], []))
            if resto:
                segmentos[-1][1].append(l | {"partes": resto, "left": resto[0]["left"]})
        else:
            segmentos[-1][1].append(l)

    recuo = _recuo_das_alternativas(segmentos, origens, vao_celula)
    questoes, textos = {}, []
    pre = segmentos[0][1]
    for k, (n, ls) in enumerate(segmentos[1:], 1):
        q = _questao(n, ls, origens, recuo, altura, vao_celula, vocab)
        q["antes"] = pre
        questoes[n] = q
        pre = q.pop("trailer")
    if pre:
        avisos.append(f"{len(pre)} linha(s) depois da última questão não entraram no banco")
    # Sem a marca da 3, o conteúdo dela cai no fim da 2 ou vira o "texto-base" da 4 — e a 4
    # sairia confiável, com a questão 3 colada em cima. As duas vizinhas vão para conferência.
    for n in faltam:
        for vizinha in (n - 1, n + 1):
            if vizinha in questoes:
                questoes[vizinha]["motivos"] = sorted(
                    set(questoes[vizinha]["motivos"]) | {"marca-vizinha"})

    # o que veio antes de cada questão: cabeçalho de seção sai; o resto é texto-base
    for n in sorted(questoes):
        antes = questoes[n].pop("antes")
        if n == min(questoes):
            # antes da primeira questão vem a capa inteira: só conta o que segue o
            # último cabeçalho de seção
            ult = max((i for i, l in enumerate(antes) if l["kind"] == "t"
                       and e_cabecalho(_texto_da_linha(l, vao_celula)[0], vocab)), default=None)
            antes = antes[ult + 1:] if ult is not None else []
        corpo = [l for l in antes if not (l["kind"] == "t"
                                          and e_cabecalho(_texto_da_linha(l, vao_celula)[0], vocab))]
        if corpo and any(_texto_da_linha(l, vao_celula)[0].strip() for l in corpo):
            textos.append({"antes_da_questao": n, "linhas": corpo})
    return {"questoes": questoes, "textos": textos, "avisos": avisos, "origens": origens,
            "altura_da_linha": altura, "vao_celula": vao_celula}


def _rel(l: dict, origens: list[int]) -> int:
    """O recuo da linha em relação à origem da coluna dela."""
    candidatas = [o for o in origens if o <= l["left"] + TOLERANCIA_ORIGEM] or origens or [0]
    return l["left"] - max(candidatas)


def _recuo_das_alternativas(segmentos, origens, vao_celula) -> int | None:
    """O recuo mais comum das linhas que continuam uma alternativa (A a D): é o recuo
    que a continuação da (E) tem quando pula de coluna."""
    rec: Counter = Counter()
    for _, ls in segmentos[1:]:
        dentro = False
        for l in ls:
            if l["kind"] != "t":
                continue
            t = _texto_da_linha(l, vao_celula)[0]
            m = RE_ALT.match(t)
            if m:
                dentro = m.group(1) in "ABCD"
                continue
            if dentro:
                rec[_rel(l, origens)] += 1
    return rec.most_common(1)[0][0] if rec else None


def _questao(n, ls, origens, recuo, altura, vao_celula, vocab=None) -> dict:
    enunciado: list[dict] = []
    alts: dict[str, list] = {}
    atual = None
    trailer: list[dict] = []
    motivos: list[str] = []
    ultima = None
    for l in ls:
        texto, celulas = _texto_da_linha(l, vao_celula)
        if trailer:
            trailer.append(l)
            continue
        if l["kind"] == "t":
            m = RE_ALT.match(texto.strip())
            if m and m.group(1) == _seguinte(atual):
                # alternativas na mesma linha: "(A) 48 (B) 39 (C) 42 (D) 45 (E) 51"
                pedacos = RE_ALT.split(texto.strip())[1:]
                for letra, conteudo in zip(pedacos[0::2], pedacos[1::2]):
                    if letra != _seguinte(atual):
                        motivos.append("alternativas")
                        break
                    atual = letra
                    alts[atual] = [{"texto": conteudo.strip(), "linha": l, "celulas": 1}]
                if celulas > 1 and len(pedacos) == 2:
                    # uma alternativa só na linha, com vão grande: tabela ao lado
                    alts[atual][-1]["celulas"] = celulas
                ultima = l
                continue
        if atual is None:
            enunciado.append({"texto": texto, "linha": l, "celulas": celulas})
        elif atual == "E" and _bloco_novo(l, texto, ultima, origens, recuo, altura,
                                         alts["E"], vocab):
            trailer.append(l)
            continue
        else:
            alts[atual].append({"texto": texto, "linha": l, "celulas": celulas})
        ultima = l

    letras = "".join(alts)
    if letras != LETRAS:
        motivos.append("alternativas")
    if any(not "".join(x["texto"] for x in v).strip() for v in alts.values()):
        if "alternativas" not in motivos:
            motivos.append("alternativas")
    tudo = enunciado + [x for v in alts.values() for x in v]
    if any(x["linha"]["kind"] == "img" for x in tudo):
        motivos.append("figura")
    if sum(1 for x in tudo if x["celulas"] >= 3) >= 2 or any(
            x["celulas"] >= 2 for v in alts.values() for x in v):
        motivos.append("tabela")
    # o resto que começa por cabeçalho de seção é a matéria seguinte (e o texto dela):
    # não é problema desta questão. O que começa sem cabeçalho é um bloco que o leitor
    # separou da (E) por um salto ou por um recuo — e pode ser dela.
    if trailer and not (trailer[0]["kind"] == "t"
                        and e_cabecalho(_texto_da_linha(trailer[0], vao_celula)[0], vocab)):
        motivos.append("bloco-depois-da-e")
    if not enunciado:
        motivos.append("enunciado")
    return {"numero": n, "enunciado": enunciado, "alternativas": alts,
            "motivos": sorted(set(motivos)), "trailer": trailer}


def _seguinte(atual: str | None) -> str | None:
    if atual is None:
        return "A"
    i = LETRAS.index(atual)
    return LETRAS[i + 1] if i + 1 < len(LETRAS) else None


def _bloco_novo(l, texto, ultima, origens, recuo, altura, alt_e, vocab=None) -> bool:
    """A linha depois da (E) começa um bloco novo (não é continuação da (E))?"""
    if l["kind"] == "img":
        # alternativa que é figura: a (E) veio vazia e a imagem é ela
        return bool("".join(x["texto"] for x in alt_e).strip())
    if e_cabecalho(texto, vocab):
        return True
    if ultima is None:
        return False
    mesma_coluna = (l["pg"] == ultima["pg"] and l["regiao"] == ultima["regiao"]
                    and l["col"] == ultima["col"])
    if mesma_coluna:
        return l["top"] - ultima["bottom"] > 1.8 * altura
    if l["mono"]:
        return False
    return recuo is None or abs(_rel(l, origens) - recuo) > TOLERANCIA_RECUO


# --------------------------------------------------------------------------- #
# texto e região
# --------------------------------------------------------------------------- #
RE_ITEM = re.compile(r"^(•|—|–|-|\d{1,4}\)|[IVX]{1,4}\s*[–-]|[a-e]\))\s")


def texto_corrido(itens: list[dict], altura: float, vao_celula: float) -> str:
    """Enunciado ou alternativa como texto: as linhas de um parágrafo se juntam, a sílaba
    partida no fim da linha ("im-" / "possível") se cola, e código, item de lista, linha
    de tabela e figura ficam cada um na sua linha. Um salto vertical na mesma coluna abre
    parágrafo novo."""
    saida = ""
    anterior = None
    for x in itens:
        l = x["linha"]
        t = x["texto"] if l["mono"] else x["texto"].strip()
        if not t.strip():
            continue
        quebra_forte = anterior is not None and (
            l["pg"] == anterior["pg"] and l["regiao"] == anterior["regiao"]
            and l["col"] == anterior["col"] and l["top"] - anterior["bottom"] > 0.9 * altura)
        linha_propria = (l["mono"] or l["kind"] == "img" or x["celulas"] >= 2
                         or RE_ITEM.match(t) or (anterior is not None and (
                             anterior["mono"] or anterior["kind"] == "img"
                             or anterior.get("_celulas", 1) >= 2)))
        if not saida:
            saida = t
        elif quebra_forte:
            saida = saida.rstrip() + "\n\n" + t
        elif linha_propria:
            saida = saida.rstrip() + "\n" + t
        elif re.search(r"[A-Za-zÀ-ÿ]-$", saida) and re.match(r"[a-zà-ÿ]", t):
            saida = saida[:-1] + t                  # "im-" + "possível"
        elif saida.endswith("-") and t.startswith("-"):
            saida = saida + t[1:]                   # "bem-" + "-vindo" (hífen repetido)
        else:
            saida = saida + " " + t
        anterior = l | {"_celulas": x["celulas"]}
    return saida.strip()


def texto_em_linhas(linhas: list[dict], vao_celula: float) -> str:
    """Texto-base linha a linha, como na prova: as questões citam parágrafo e linha."""
    return "\n".join(_texto_da_linha(l, vao_celula)[0].rstrip() for l in linhas).strip()


def regioes(linhas: list[dict]) -> list[dict]:
    """De onde a questão saiu: um retângulo por página, faixa e coluna, em fração da página
    (0 a 1), na ordem de leitura — o caderno pode recortar a página original."""
    blocos: dict[tuple, dict] = {}
    for l in linhas:
        k = (l["pg"], l["regiao"], l["col"])
        b = blocos.setdefault(k, {"pagina": l["pg"], "x0": l["left"], "y0": l["top"],
                                  "x1": l["right"], "y1": l["bottom"],
                                  "pw": l["pw"], "ph": l["ph"]})
        b["x0"], b["y0"] = min(b["x0"], l["left"]), min(b["y0"], l["top"])
        b["x1"], b["y1"] = max(b["x1"], l["right"]), max(b["y1"], l["bottom"])
    saida = []
    for b in blocos.values():
        pw, ph = b.pop("pw") or 1, b.pop("ph") or 1
        saida.append({"pagina": b["pagina"],
                      "x0": round(b["x0"] / pw, 4), "y0": round(b["y0"] / ph, 4),
                      "x1": round(min(b["x1"], pw) / pw, 4), "y1": round(min(b["y1"], ph) / ph, 4)})
    return saida


def questoes_prontas(leitura: dict) -> tuple[list[dict], list[dict]]:
    """(questões, textos) já em texto, prontos para o JSON do banco. Cada texto-base vale
    para as questões seguintes até o próximo texto; quem limita à matéria é o banco."""
    altura, vao = leitura["altura_da_linha"], leitura["vao_celula"]
    textos = []
    for t in leitura["textos"]:
        textos.append({"antes_da_questao": t["antes_da_questao"],
                       "conteudo": texto_em_linhas(t["linhas"], vao),
                       "paginas": sorted({l["pg"] for l in t["linhas"]}),
                       "regioes": regioes(t["linhas"]),
                       "figura": any(l["kind"] == "img" for l in t["linhas"])})
    questoes = []
    for n in sorted(leitura["questoes"]):
        q = leitura["questoes"][n]
        linhas = [x["linha"] for x in q["enunciado"]] + [
            x["linha"] for v in q["alternativas"].values() for x in v]
        alts = {k: texto_corrido(v, altura, vao) for k, v in q["alternativas"].items()}
        motivos = list(q["motivos"])
        # Duas alternativas com o mesmo texto não existem numa prova: é a fórmula que o
        # texto do PDF achatou (BB 2023, prova B, questão 17: "G²/H" e "H²/G" viraram as
        # duas "G H 2"). O leitor não vê a fração; vê o sintoma.
        # Alternativa que é só figura já vai para conferência pelo motivo `figura`.
        vistos = [v for v in (re.sub(r"\s+", " ", t).strip().lower() for t in alts.values())
                  if v and v != MARCA_FIGURA]
        if len(set(vistos)) < len(vistos):
            motivos.append("alternativas-iguais")
        questoes.append({
            "numero": n,
            "enunciado": texto_corrido(q["enunciado"], altura, vao),
            "alternativas": alts,
            "paginas": sorted({l["pg"] for l in linhas}),
            "regioes": regioes(linhas),
            "motivos": sorted(set(motivos)),
        })
    return questoes, textos

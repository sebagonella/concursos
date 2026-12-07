#!/usr/bin/env python3
"""gabarito.py — respostas oficiais da faixa de questões, do caderno CERTO.

O PDF de gabarito da CESGRANRIO traz uma tabela por caderno (GABARITO 1, 2, …), cada
uma com as respostas embaralhadas de forma diferente. Quantos cadernos há não é fixo: os
cinco gabaritos do BB 2023 vão de 1 a 5. Ler a primeira tabela da
página é o erro mais fácil e o mais caro: no BB 2022/001, o caderno 1 e o caderno 4
divergem em 9 das 10 questões de Português.

    caderno 1: 1-B 2-B 3-E 4-C 5-A 6-D 7-B 8-E 9-D 10-C
    caderno 4: 1-D 2-D 3-A 4-C 5-E 6-B 7-A 8-D 9-B 10-E
                  ^   ^   ^       ^   ^   ^   ^   ^   ^
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prova_id import texto  # noqa: E402


class GabaritoErro(Exception):
    """Falha alto: gabarito ilegível é pior que gabarito ausente, porque o
    resultado parcial parece válido."""


def tabela_do_caderno(pdf: Path, caderno: str) -> str:
    """Recorta o bloco da tabela daquele caderno."""
    t = texto(pdf)
    marcas = [m.start() for m in re.finditer(rf"GABARITO\s+{re.escape(caderno)}\b", t)]
    if not marcas:
        disponiveis = sorted(set(re.findall(r"GABARITO\s+(\d{1,2})\b", t)), key=int)
        raise GabaritoErro(
            f"não achei a tabela do caderno GABARITO {caderno} em {pdf.name}"
            + (f" (o arquivo tem: {', '.join(disponiveis)})" if disponiveis else ""))
    ini = marcas[0]
    # O bloco termina no próximo "GABARITO n", seja qual for o n, ou no fim do arquivo.
    # Com `[1-4]` aqui, a tabela do caderno 4 ia até o fim e engolia a do caderno 5, que
    # vem depois e sobrescrevia as respostas: nas três provas do Agente Comercial do BB
    # 2023 (todas caderno 4), a leitura sem `secao` devolvia o caderno 5 em silêncio.
    prox = [m.start() for m in re.finditer(r"GABARITO\s+\d{1,2}\b", t) if m.start() > ini]
    return t[ini:prox[0]] if prox else t[ini:]


RE_RESPOSTA = re.compile(r"(\d{1,3})\s*-\s*([A-Ea-e])\b")
# "37 - Anulada": o gabarito do Agente de Tecnologia 2021 anula a 37 (ou a 36) em cada
# caderno. `RE_RESPOSTA` não a confunde com "A" (o `\b` exige fim de palavra depois da
# letra), mas também não a lê: sem `anuladas()`, a questão sumia em silêncio.
RE_ANULADA = re.compile(r"(\d{1,3})\s*-\s*Anulad[ao]\b", re.I)


def _bloco(pdf: Path, caderno: str, secao: str | None) -> str:
    """A tabela do caderno; com `secao`, só o trecho daquela matéria."""
    bloco = tabela_do_caderno(pdf, caderno)
    if secao:
        i = bloco.upper().find(secao.upper())
        if i < 0:
            raise GabaritoErro(f"seção '{secao}' não encontrada na tabela do caderno {caderno}")
        resto = bloco[i + len(secao):]
        # próximo cabeçalho de seção: linha em caixa alta com 8+ caracteres
        m = re.search(r"\n\s*[A-ZÁÂÃÉÊÍÓÔÕÚÇ][A-ZÁÂÃÉÊÍÓÔÕÚÇ \-]{7,}\s*\n", resto)
        bloco = resto[:m.start()] if m else resto
    return bloco


def respostas(pdf: Path, caderno: str, secao: str | None = None,
              questoes: range | None = None) -> dict[int, str]:
    """Respostas do caderno. `secao` recorta a matéria (ex.: "LÍNGUA PORTUGUESA").

    Quando `secao` é dada, o recorte vai do título dela até o título seguinte em
    CAIXA ALTA — é o que separa Português de Inglês na mesma tabela.
    """
    bloco = _bloco(pdf, caderno, secao)
    lidas = [(int(q), r.upper()) for q, r in RE_RESPOSTA.findall(bloco)]
    # Numa tabela de um caderno, cada questão aparece uma vez. Número repetido é o sinal
    # de duas tabelas coladas (o corte não reconheceu o cabeçalho da seguinte), e o dict
    # ficaria com a segunda — a resposta de outro caderno, plausível e errada.
    repetidas = sorted({q for q, _ in lidas if sum(1 for x, _ in lidas if x == q) > 1})
    if repetidas:
        raise GabaritoErro(
            f"a tabela do caderno {caderno} repete as questões {repetidas[:5]}"
            + ("…" if len(repetidas) > 5 else "")
            + " — duas tabelas coladas? o cabeçalho da seguinte mudou de forma")
    achado = dict(lidas)
    if not achado:
        raise GabaritoErro(f"nenhuma resposta legível no caderno {caderno}"
                           + (f", seção '{secao}'" if secao else ""))
    if questoes is not None:
        faltam = [q for q in questoes if q not in achado]
        if faltam:
            raise GabaritoErro(
                f"faltaram as questões {faltam} no caderno {caderno}"
                + (f", seção '{secao}'" if secao else "")
                + " — recorte de seção errado ou tabela em formato novo")
        return {q: achado[q] for q in questoes}
    return dict(sorted(achado.items()))


def anuladas(pdf: Path, caderno: str, secao: str | None = None) -> set[int]:
    """Questões que o gabarito do caderno marca como "Anulada"."""
    return {int(q) for q in RE_ANULADA.findall(_bloco(pdf, caderno, secao))}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("gabarito", type=Path)
    ap.add_argument("--caderno", required=True, help="o número do caderno (GABARITO n da capa)")
    ap.add_argument("--secao", help='ex.: "LÍNGUA PORTUGUESA"')
    ap.add_argument("--de", type=int, help="primeira questão")
    ap.add_argument("--ate", type=int, help="última questão")
    a = ap.parse_args()
    faixa = range(a.de, a.ate + 1) if a.de and a.ate else None
    try:
        r = respostas(a.gabarito, a.caderno, a.secao, faixa)
    except GabaritoErro as e:
        sys.stderr.write(f"ERRO: {e}\n")
        return 1
    print(" ".join(f"{q}-{v}" for q, v in r.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

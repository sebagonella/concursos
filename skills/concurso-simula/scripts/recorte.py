#!/usr/bin/env python3
"""recorte.py — a região de uma página do PDF da prova, como imagem. Não é executável.

A questão que o leitor não garante (figura, tabela, fórmula que o PDF achatou) entra no
caderno do simulado como o recorte da prova original, e não como o texto que saiu
incompleto: a pessoa vê o que o candidato viu. As regiões vêm do banco, em fração da
página (`regioes[]`: `pagina`, `x0`, `y0`, `x1`, `y1`), e viram pixels aqui, com o
tamanho da página que o `pdfinfo` dá.

Usa o poppler (`pdfinfo`, `pdftoppm`), o mesmo pacote do leitor — nada de PIL. Sem ele, o
caderno cai para o texto com o aviso e a página da prova original: a falta da ferramenta
nunca trava a montagem.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

DPI = 150
MARGEM = 0.012          # fração da página em volta da região: a borda de uma letra não some
TEMPO_MAXIMO = 60       # segundos por chamada ao poppler
RE_TAMANHO = re.compile(r"^Page\s+(\d+)\s+size:\s*([\d.]+)\s*x\s*([\d.]+)", re.M)


class ErroRecorte(Exception):
    pass


def disponivel() -> bool:
    return bool(shutil.which("pdftoppm") and shutil.which("pdfinfo"))


def tamanho_da_pagina(pdf: Path, pagina: int) -> tuple[float, float]:
    """(largura, altura) em pontos."""
    try:
        r = subprocess.run(["pdfinfo", "-f", str(pagina), "-l", str(pagina), str(pdf)],
                           capture_output=True, text=True, timeout=TEMPO_MAXIMO)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ErroRecorte(f"pdfinfo: {e}") from e
    for m in RE_TAMANHO.finditer(r.stdout):
        if int(m.group(1)) == pagina:
            return float(m.group(2)), float(m.group(3))
    raise ErroRecorte(f"pdfinfo não deu o tamanho da página {pagina} de {pdf.name}")


def caixa_em_pixels(regiao: dict, largura_pt: float, altura_pt: float,
                    dpi: int = DPI, margem: float = MARGEM) -> tuple[int, int, int, int]:
    """(x, y, largura, altura) em pixels, na resolução `dpi`, com a margem e sem sair da
    página."""
    escala = dpi / 72
    lw, lh = largura_pt * escala, altura_pt * escala
    x0 = max(0.0, float(regiao["x0"]) - margem)
    y0 = max(0.0, float(regiao["y0"]) - margem)
    x1 = min(1.0, float(regiao["x1"]) + margem)
    y1 = min(1.0, float(regiao["y1"]) + margem)
    if x1 <= x0 or y1 <= y0:
        raise ErroRecorte(f"região vazia: {regiao}")
    x, y = int(x0 * lw), int(y0 * lh)
    return x, y, max(1, int(round(x1 * lw)) - x), max(1, int(round(y1 * lh)) - y)


def recortar(pdf: Path, regiao: dict, destino: Path, dpi: int = DPI) -> Path:
    """Grava o PNG da região em `destino` (atômico: ou o arquivo inteiro, ou nada)."""
    pagina = int(regiao["pagina"])
    x, y, w, h = caixa_em_pixels(regiao, *tamanho_da_pagina(pdf, pagina), dpi=dpi)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destino.parent, prefix=".tmp-recorte-") as tmp:
        prefixo = Path(tmp) / "r"
        try:
            r = subprocess.run(["pdftoppm", "-f", str(pagina), "-l", str(pagina), "-r", str(dpi),
                                "-x", str(x), "-y", str(y), "-W", str(w), "-H", str(h),
                                "-png", "-singlefile", str(pdf), str(prefixo)],
                               capture_output=True, text=True, timeout=TEMPO_MAXIMO)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ErroRecorte(f"pdftoppm: {e}") from e
        png = prefixo.with_suffix(".png")
        if r.returncode != 0 or not png.exists() or png.stat().st_size == 0:
            raise ErroRecorte(f"pdftoppm falhou na página {pagina} de {pdf.name}: "
                              f"{(r.stderr or '').strip()[:200]}")
        png.replace(destino)
    return destino

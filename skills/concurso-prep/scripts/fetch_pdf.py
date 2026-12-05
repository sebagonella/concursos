#!/usr/bin/env python3
"""
fetch_pdf.py - Baixa um PDF e só grava o que É PDF.

Uso:
    python fetch_pdf.py <url> --out <destino.pdf> [--retries 3] [--timeout 30] [--forcar]

Dois defeitos moravam aqui, e os dois terminavam em material errado no vault sem
aviso nenhum:

  - **Página de erro virava `.pdf`.** A validação do cabeçalho `%PDF-` só rodava com
    `--require-pdf`. Sem a flag, o "arquivo não encontrado" em HTML que o site da
    banca devolve com status 200 era gravado como `edital-2019.pdf`, e a saída era
    0, "OK: salvo".
  - **Download ruim apagava o arquivo bom.** A resposta era escrita direto no
    destino; com `--require-pdf`, descobrindo depois que não era PDF, o script
    apagava o destino — que àquela altura já era o lixo por cima do PDF válido que
    estava lá antes.

Agora a resposta é validada ANTES de tocar no disco, sempre, e o destino só muda
quando há um PDF de verdade para pôr no lugar:

  - resposta que não é PDF: nada é gravado, e o que já existia fica como estava;
  - já existe o MESMO arquivo: nada a fazer (saída 0, `inalterado`);
  - já existe um PDF DIFERENTE: é preservado (saída 6) — `--forcar` substitui, com
    backup no primeiro nome livre (`X.pdf.bak`, `X.pdf.2.bak`…);
  - o que existe no destino NÃO é PDF (lixo de uma execução antiga): é substituído
    sem pedir `--forcar`, e o lixo vai para o backup mesmo assim.

O stdout é UMA linha JSON (`gravado`, `inalterado`, `preservado`, `backup`,
`substituiu_invalido`, `bytes`, `content_type`, `aviso`) — leia dali, não do stderr.

Exit codes:
    0 = ok (gravado, ou já existia idêntico)
    1 = erro de rede / URL
    2 = a resposta não é um PDF — NADA foi gravado
    3 = argumentos inválidos
    6 = já existe um PDF diferente no destino; preservado (use --forcar)
"""
import argparse
import json
import os
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

USER_AGENT = "Mozilla/5.0 (compatible; ConcursoPrepBot/1.0)"

# O cabeçalho pode vir precedido de BOM ou espaço; a especificação o aceita nos
# primeiros 1024 bytes. Abaixo de 100 bytes não há PDF que se abra.
JANELA_DO_CABECALHO = 1024
TAMANHO_MINIMO = 100

# Não adianta insistir: a resposta será a mesma.
HTTP_SEM_NOVA_TENTATIVA = {400, 401, 403, 404, 410}


def eh_pdf(dados: bytes) -> bool:
    return len(dados) >= TAMANHO_MINIMO and b"%PDF-" in dados[:JANELA_DO_CABECALHO]


def is_valid_pdf(path: Path) -> bool:
    """O arquivo em disco é um PDF? (Mantido pelo nome: há quem importe.)"""
    try:
        with open(path, "rb") as f:
            cabeca = f.read(JANELA_DO_CABECALHO)
        return path.stat().st_size >= TAMANHO_MINIMO and b"%PDF-" in cabeca
    except OSError:
        return False


def parece_truncado(dados: bytes) -> bool:
    """PDF íntegro termina em `%%EOF`. A falta dele é AVISO, não recusa: há PDF
    malformado que abre, e recusar seria trocar um falso positivo por outro."""
    return b"%%EOF" not in dados[-2048:]


def caminho_de_backup(path: Path) -> Path:
    """Primeiro nome livre: X.bak, X.2.bak… Backup nunca apaga backup."""
    cand = path.with_name(path.name + ".bak")
    n = 2
    while cand.exists():
        cand = path.with_name(f"{path.name}.{n}.bak")
        n += 1
    return cand


def baixar(url: str, timeout: int) -> tuple[bytes | None, str, bool]:
    """Uma tentativa. Devolve `(dados, content_type, vale_tentar_de_novo)`."""
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.headers.get("Content-Type", "") or "", False
    except HTTPError as e:
        sys.stderr.write(f"  Falha: HTTP {e.code} {e.reason}\n")
        return None, "", e.code not in HTTP_SEM_NOVA_TENTATIVA
    except (OSError, HTTPException, ValueError) as e:      # rede, timeout, URL torta
        sys.stderr.write(f"  Falha: {type(e).__name__}: {e}\n")
        return None, "", not isinstance(e, ValueError)


def gravar(dados: bytes, dest: Path, forcar: bool) -> dict:
    """Põe `dados` (já validados) em `dest` sem destruir o que estava lá."""
    r = {"gravado": None, "inalterado": False, "preservado": None, "backup": None,
         "substituiu_invalido": False}
    if dest.exists():
        if dest.read_bytes() == dados:
            r["inalterado"] = True
            return r
        valido = is_valid_pdf(dest)
        if valido and not forcar:
            r["preservado"] = str(dest)
            return r
        bak = caminho_de_backup(dest)
        bak.write_bytes(dest.read_bytes())
        r["backup"] = str(bak)
        r["substituiu_invalido"] = not valido
    dest.parent.mkdir(parents=True, exist_ok=True)
    parcial = dest.with_name(dest.name + ".parcial")
    parcial.write_bytes(dados)
    os.replace(parcial, dest)           # troca atômica: nunca fica meio arquivo
    r["gravado"] = str(dest)
    return r


def main():
    parser = argparse.ArgumentParser(description="Baixa um PDF e só grava o que é PDF")
    parser.add_argument("url", help="URL do PDF a baixar")
    parser.add_argument("--out", type=Path, required=True, help="Caminho de destino")
    parser.add_argument("--retries", type=int, default=3, help="Tentativas (default 3)")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout em segundos")
    parser.add_argument("--forcar", action="store_true",
                        help="substitui um PDF diferente que já exista (faz .bak)")
    parser.add_argument("--require-pdf", action="store_true",
                        help="sem efeito: a validação passou a ser feita sempre")
    args = parser.parse_args()
    if args.retries < 1:
        sys.stderr.write("ERRO: --retries tem de ser >= 1.\n")
        sys.exit(3)

    dados, content_type = None, ""
    for tentativa in range(1, args.retries + 1):
        sys.stderr.write(f"Tentativa {tentativa}/{args.retries}: {args.url}\n")
        dados, content_type, de_novo = baixar(args.url, args.timeout)
        if dados is not None or not de_novo:
            break
        if tentativa < args.retries:
            espera = 2 ** tentativa
            sys.stderr.write(f"  Aguardando {espera}s antes da proxima tentativa...\n")
            time.sleep(espera)

    base = {"url": args.url, "content_type": content_type}
    if dados is None:
        sys.stderr.write("ERRO: nao foi possivel baixar.\n")
        print(json.dumps({**base, "gravado": None, "erro": "rede"}, ensure_ascii=False))
        sys.exit(1)

    if not eh_pdf(dados):
        sys.stderr.write(
            f"ERRO: a resposta nao e um PDF ({len(dados)} bytes, Content-Type "
            f"'{content_type}'). Nada foi gravado"
            + (f" — {args.out} continua como estava.\n" if args.out.exists() else ".\n"))
        print(json.dumps({**base, "gravado": None, "erro": "nao_e_pdf",
                          "bytes": len(dados)}, ensure_ascii=False))
        sys.exit(2)

    r = {**base, **gravar(dados, args.out, args.forcar), "bytes": len(dados)}
    if parece_truncado(dados):
        r["aviso"] = "sem %%EOF no fim: o download pode estar truncado — abra para conferir"
        sys.stderr.write(f"AVISO: {r['aviso']}\n")
    print(json.dumps(r, ensure_ascii=False))

    if r["preservado"]:
        sys.stderr.write(
            f"PRESERVADO: ja existe um PDF diferente em {args.out}. Nada foi alterado. "
            f"Use --forcar para substituir (o atual vai para .bak).\n")
        sys.exit(6)
    if r["inalterado"]:
        sys.stderr.write(f"OK: {args.out} ja e este arquivo ({len(dados)} bytes).\n")
    else:
        sys.stderr.write(f"OK: salvo em {args.out} ({len(dados)} bytes)"
                         + (f"; anterior em {r['backup']}\n" if r["backup"] else "\n"))
    sys.exit(0)


if __name__ == "__main__":
    main()

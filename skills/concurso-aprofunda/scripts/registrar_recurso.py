#!/usr/bin/env python3
"""
registrar_recurso.py — grava no pacote o LINK de um recurso gerado no NotebookLM.

Nenhum recurso é baixado para o vault: áudio, vídeo, mapa mental, cartões, teste e
relatório ficam no notebook, e o pacote (`_fonte-notebooklm.md`) guarda o endereço
de cada um numa chave plana do frontmatter (`notebooklm_link_<recurso>`). É esse
endereço que a `concurso-publica` transforma no botão "Abrir".

Uso:
    python registrar_recurso.py --pasta <pasta do aprofundamento> \
        --recurso audio --link "https://notebooklm.google.com/notebook/..."

    python registrar_recurso.py --pasta <pasta> --recurso audio --limpar

O que ele garante, e que colar o link à mão não garante:

  - o endereço é conferido: só `https`, e o host tem de ser exatamente
    `notebook.google.com` ou `notebooklm.google.com`;
  - link DIFERENTE já registrado não é sobrescrito: o script pula, diz no JSON qual
    era e sai com código próprio. `--forcar` substitui, com backup do pacote no
    primeiro nome livre (`_fonte-notebooklm.md.bak`, `.md.2.bak`…);
  - `--limpar` tira o link, também com backup;
  - a escrita é atômica, e só as linhas das chaves tocadas mudam.

Estado do notebook (`notebooklm_status`), as duas únicas transições:

  - `nao-criado` -> `criado` ao registrar o primeiro link: se há recurso, o
    notebook existe;
  - `conferir` -> `criado` quando todo recurso listado em
    `notebooklm_midias_migradas` (lista separada por vírgula, gravada pela migração
    das mídias antigas) já tem link. Sem essa lista, ou com nome que não é recurso,
    o estado fica em `conferir`: não há como saber o que falta conferir.

Nenhum outro estado é derivado aqui, e `--limpar` não mexe no estado.

Saída: UMA linha JSON em stdout.
Exit codes: 0 gravado, limpo ou já estava assim · 1 pacote ausente ou ilegível ·
            2 endereço recusado · 3 pulado (há outro link registrado).
"""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup import guardar  # noqa: E402
from recursos_notebooklm import (  # noqa: E402
    CHAVES, POR_CHAVE, chave_link, ler_estado, link_invalido,
)

PACOTE = "_fonte-notebooklm.md"
SAIDA_OK, SAIDA_ERRO, SAIDA_RECUSADO, SAIDA_PULADO = 0, 1, 2, 3

_FRONTMATTER = re.compile(r"^(---[ \t]*\n)(.*?)(\n---[ \t]*\n)", re.DOTALL)
_LINHA_CHAVE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):[ \t]*(.*)$")


def _valor(bruto: str) -> str:
    """O valor de uma linha `chave: valor`, sem aspas. `null` e `~` são vazio."""
    v = bruto.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    else:
        # comentário inline do YAML só existe fora de aspas: dentro delas, o `#`
        # é o fragmento do endereço
        v = re.split(r"\s+#", v, maxsplit=1)[0]
    return "" if v.strip().lower() in ("null", "~") else v.strip()


class Pacote:
    """O frontmatter do pacote, linha a linha — para mudar só o que foi pedido.

    Não reescreve o arquivo a partir de um dicionário: comentário, ordem das chaves
    e o corpo inteiro (onde o usuário pode ter anotado) ficam byte a byte como
    estavam.
    """

    def __init__(self, caminho: Path):
        self.caminho = caminho
        self.texto = caminho.read_text(encoding="utf-8")
        m = _FRONTMATTER.match(self.texto)
        if not m:
            raise ValueError("pacote sem frontmatter")
        self._abre, self._fecha, self._resto = m.group(1), m.group(3), self.texto[m.end():]
        self.linhas = m.group(2).split("\n")

    def _indices(self, chave: str) -> list[int]:
        return [i for i, linha in enumerate(self.linhas)
                if (a := _LINHA_CHAVE.match(linha)) and a.group(1) == chave]

    def ler(self, chave: str) -> str:
        idx = self._indices(chave)
        if len(idx) > 1:
            # dois valores para a mesma chave: cada leitor escolheria um, e gravar
            # em qualquer dos dois seria adivinhar qual o usuário quis manter
            raise ValueError(f"a chave `{chave}` aparece {len(idx)} vezes no frontmatter; "
                             f"deixe uma só e rode de novo")
        return _valor(_LINHA_CHAVE.match(self.linhas[idx[0]]).group(2)) if idx else ""

    def gravar(self, chave: str, valor: str, *, aspas: bool = True) -> None:
        linha = f'{chave}: "{valor}"' if aspas else f"{chave}: {valor}"
        idx = self._indices(chave)
        if idx:
            self.linhas[idx[0]] = linha
            return
        # pacote de antes desta chave (ainda não regenerado): entra logo depois do
        # link do notebook, que é onde o template novo a põe; sem ele, no fim
        ancora = self._indices("notebooklm_url")
        self.linhas.insert(ancora[0] + 1 if ancora else len(self.linhas), linha)

    def salvar(self) -> None:
        """Escrita atômica: temporário na mesma pasta + `os.replace`.

        O pacote é documento do vault, sincronizado; uma escrita interrompida no
        meio deixaria o usuário sem o roteiro e sem os links.
        """
        novo = self._abre + "\n".join(self.linhas) + self._fecha + self._resto
        tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False,
                                          dir=str(self.caminho.parent),
                                          prefix=".tmp-", suffix=".md")
        try:
            tmp.write(novo)
            tmp.close()
            os.replace(tmp.name, self.caminho)
        except BaseException:
            Path(tmp.name).unlink(missing_ok=True)
            raise


def _lista(bruto: str) -> list[str]:
    """`"audio, video"` -> `["audio", "video"]`. Aceita com e sem espaço."""
    return [x.strip() for x in bruto.split(",") if x.strip()]


def novo_estado(pac: Pacote) -> tuple[str, dict]:
    """O estado do notebook depois deste registro, e o que dizer sobre ele.

    Só as duas transições do cabeçalho. Devolve `(estado, extras do relatório)`;
    o estado igual ao atual significa "não mexer".
    """
    atual = ler_estado(pac.ler("notebooklm_status"))
    if atual == "nao-criado":
        return "criado", {}
    if atual != "conferir":
        return atual, {}
    migradas = _lista(pac.ler("notebooklm_midias_migradas"))
    if not migradas:
        return atual, {"conferencia": "o pacote não declara `notebooklm_midias_migradas`; "
                                      "o estado continua `conferir`"}
    estranhas = [m for m in migradas if m not in CHAVES]
    if estranhas:
        return atual, {"conferencia": f"`notebooklm_midias_migradas` cita o que não é "
                                      f"recurso: {estranhas}; o estado continua `conferir`"}
    faltam = [m for m in migradas if not pac.ler(chave_link(m))]
    if faltam:
        return atual, {"falta_conferir": faltam}
    return "criado", {}


def registrar(pasta: Path, recurso: str, link: str | None, *,
              limpar: bool = False, forcar: bool = False) -> tuple[dict, int]:
    """Faz o registro e devolve `(relatório, exit code)`. Nunca levanta."""
    caminho = pasta if pasta.name == PACOTE else pasta / PACOTE
    chave = chave_link(recurso)
    rel = {"recurso": recurso, "chave": chave, "pacote": str(caminho)}

    if not caminho.is_file():
        return {**rel, "estado": "erro",
                "motivo": f"pacote não encontrado: {caminho}. Gere-o com "
                          f"notebooklm_pack.py antes de registrar um recurso."}, SAIDA_ERRO
    try:
        pac = Pacote(caminho)
        anterior = pac.ler(chave)
        estado_antes = ler_estado(pac.ler("notebooklm_status"))
    except (OSError, ValueError) as e:
        return {**rel, "estado": "erro", "motivo": str(e)}, SAIDA_ERRO

    if limpar:
        if not anterior:
            return {**rel, "estado": "inalterado", "motivo": "não havia link registrado"}, SAIDA_OK
        bak = guardar(caminho)
        pac.gravar(chave, "")
        pac.salvar()
        return {**rel, "estado": "limpo", "link_anterior": anterior,
                "backup": str(bak), "status": estado_antes}, SAIDA_OK

    link = (link or "").strip()
    motivo = link_invalido(link)
    if motivo:
        return {**rel, "estado": "recusado", "link": link, "motivo": motivo}, SAIDA_RECUSADO

    if anterior == link:
        return {**rel, "estado": "inalterado", "link": link, "status": estado_antes}, SAIDA_OK
    if anterior and not forcar:
        # preservar trabalho do usuário: o link que está lá pode ser o certo
        return {**rel, "estado": "pulado", "link_registrado": anterior, "link_recusado": link,
                "motivo": "já há outro link registrado para este recurso; use --forcar "
                          "para substituir (o pacote atual vai para backup)"}, SAIDA_PULADO

    pac.gravar(chave, link)
    try:
        estado, extras = novo_estado(pac)
    except ValueError as e:
        return {**rel, "estado": "erro", "motivo": str(e)}, SAIDA_ERRO
    if estado != estado_antes:
        # sem aspas, como o template a escreve
        pac.gravar("notebooklm_status", estado, aspas=False)
    # o backup é do arquivo como está no disco, e só depois de saber que a
    # escrita vai acontecer: erro acima não pode deixar backup de escrita nenhuma
    bak = guardar(caminho) if anterior else None
    pac.salvar()
    return {**rel, "estado": "registrado", "link": link,
            **({"link_anterior": anterior, "backup": str(bak)} if anterior else {}),
            "status": estado,
            **({"status_anterior": estado_antes} if estado != estado_antes else {}),
            **extras}, SAIDA_OK


def main():
    ap = argparse.ArgumentParser(
        description="Grava no pacote o link de um recurso gerado no NotebookLM.")
    ap.add_argument("--pasta", type=Path, required=True,
                    help="a pasta do aprofundamento (onde está o _fonte-notebooklm.md)")
    ap.add_argument("--recurso", required=True, choices=CHAVES,
                    help="; ".join(f"{c} = {POR_CHAVE[c].rotulo}" for c in CHAVES))
    alvo = ap.add_mutually_exclusive_group(required=True)
    alvo.add_argument("--link", help="endereço do recurso no NotebookLM (https)")
    alvo.add_argument("--limpar", action="store_true",
                      help="remove o link registrado (com backup do pacote)")
    ap.add_argument("--forcar", action="store_true",
                    help="substitui um link diferente já registrado, com backup do "
                         "pacote em _fonte-notebooklm.md.bak (primeiro nome livre)")
    args = ap.parse_args()

    rel, codigo = registrar(args.pasta, args.recurso, args.link,
                            limpar=args.limpar, forcar=args.forcar)
    print(json.dumps(rel, ensure_ascii=False))
    sys.exit(codigo)


if __name__ == "__main__":
    main()

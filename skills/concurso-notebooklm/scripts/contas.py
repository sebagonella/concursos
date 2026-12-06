#!/usr/bin/env python3
"""
contas.py — com quem os notebooks de um concurso são compartilhados.

A lista fica num arquivo do VAULT, na raiz da pasta do concurso, e nunca neste
repositório:

    <CONCURSO>/.notebooklm.json
    {"compartilhar_com": ["pessoa@example.com", "outra@example.com"]}

As contas ganham acesso de LEITURA ao notebook (`share add --permission viewer`).
Não há link público: quem não está na lista não abre.

**Nenhuma conta sai deste módulo em texto.** O objeto `Contas` leva a lista para a
porta e mais nada; o que vai para stdout, stderr, JSON de resultado, sidecar e
mensagem de erro é só a contagem (`resumo()`). É por isso que entrada recusada é
contada e não citada, e que o `repr` do objeto não mostra a lista.

Arquivo ausente não é erro: não se compartilha, e o comando diz isso.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ARQUIVO = ".notebooklm.json"
CHAVE = "compartilhar_com"

# `.meta.json` é o que a concurso-prep grava na raiz de todo concurso — é por ele
# que se reconhece a raiz subindo da pasta do pacote.
MARCA_DA_RAIZ = ".meta.json"

# Forma mínima de um e-mail, e nada que comece com `-`: a conta vira argumento de
# linha de comando, e `--permission` no lugar do e-mail seria lido como opção.
_CONTA = re.compile(r"^[^\s@,;<>\"'-][^\s@,;<>\"']*@[^\s@,;<>\"']+\.[^\s@,;<>\"']+$")

OK, SEM_ARQUIVO, SEM_RAIZ, INVALIDO, DESLIGADO = (
    "ok", "sem-arquivo", "sem-raiz", "invalido", "desligado")


@dataclass
class Contas:
    estado: str
    motivo: str = ""
    emails: list = field(default_factory=list, repr=False)   # nunca vai para saída
    recusadas: int = 0

    @property
    def compartilha(self) -> bool:
        return self.estado == OK and bool(self.emails)

    @property
    def problema(self) -> bool:
        """O usuário PEDIU compartilhamento (o arquivo existe) e ele não vai sair
        como pedido — isto muda o código de saída. Arquivo ausente não é problema."""
        return self.estado == INVALIDO or bool(self.recusadas)

    def para_a_porta(self) -> list | None:
        """A lista para o executor, ou `None` quando não é para compartilhar."""
        return list(self.emails) if self.compartilha else None

    def resumo(self) -> dict:
        """O que pode ser mostrado: estado, contagem e motivo. Nunca as contas."""
        d = {"estado": self.estado, "contas": len(self.emails)}
        if self.recusadas:
            d["recusadas"] = self.recusadas
        if self.motivo:
            d["motivo"] = self.motivo
        return d


def raiz_do_concurso(pasta: Path) -> Path | None:
    """A pasta do concurso acima de `pasta`: a primeira que tem `.meta.json`."""
    pasta = Path(pasta).resolve()
    for base in (pasta, *pasta.parents):
        if (base / MARCA_DA_RAIZ).is_file():
            return base
    return None


def carregar(pasta_do_pacote: Path, concurso_dir: Path | None = None,
             desligado: bool = False) -> Contas:
    """Lê a lista de contas do concurso a que o pacote pertence. Nunca levanta.

    `concurso_dir` diz a raiz quando ela não pode ser achada pelo `.meta.json`.
    """
    if desligado:
        return Contas(DESLIGADO, "compartilhamento pulado a pedido (--sem-compartilhar)")
    raiz = Path(concurso_dir) if concurso_dir else raiz_do_concurso(pasta_do_pacote)
    if raiz is None:
        return Contas(SEM_RAIZ, f"não achei a raiz do concurso (nenhuma pasta acima do "
                                f"pacote tem `{MARCA_DA_RAIZ}`): nenhum notebook foi "
                                f"compartilhado. Informe a raiz com --concurso-dir")
    arquivo = raiz / ARQUIVO
    if not arquivo.is_file():
        return Contas(SEM_ARQUIVO, f"`{ARQUIVO}` não existe em {raiz}: nenhum notebook "
                                   f"foi compartilhado")
    # daqui em diante o motivo NUNCA cita o conteúdo do arquivo: ele são as contas
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Contas(INVALIDO, f"`{ARQUIVO}` não é JSON legível: nenhum notebook foi "
                                f"compartilhado")
    lista = dados.get(CHAVE) if isinstance(dados, dict) else None
    if not isinstance(lista, list):
        return Contas(INVALIDO, f"`{ARQUIVO}` precisa de `{CHAVE}` com uma lista de "
                                f"e-mails: nenhum notebook foi compartilhado")
    emails, vistos, recusadas = [], set(), 0
    for item in lista:
        conta = item.strip() if isinstance(item, str) else ""
        if not _CONTA.match(conta):
            recusadas += 1
            continue
        if conta.lower() not in vistos:
            vistos.add(conta.lower())
            emails.append(conta)
    motivo = (f"{recusadas} entrada(s) de `{CHAVE}` não têm forma de e-mail e foram "
              f"ignoradas") if recusadas else ""
    return Contas(OK, motivo, emails, recusadas)

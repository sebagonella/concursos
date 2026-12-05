#!/usr/bin/env python3
"""
cli_falsa.py — um `notebooklm` de mentira, para exercitar a `PortaCLI` sem rede.

NÃO é suíte (o nome não começa com `test_`): é o executável que os testes passam em
`--executavel`. A `PortaFalsa` cobre o executor; ela não cobre a porta de verdade
nem a fiação dos dois comandos — e foi exatamente aí que moraram os defeitos de
quota: a mensagem que `_rodar` compõe e o plano que o `nlm_run` monta.

As formas de JSON abaixo NÃO foram inventadas: foram lidas no código-fonte da
`notebooklm-py` 0.7.3 (a faixa do `requirements.txt`). Fixture que inventa o que o
gerador não produz é teste que se autoconfirma.

    create <titulo> --json            {"notebook": {"id", "title", "created_at"}}
                                      cli/notebook_cmd.py
    source list -n NB --json          {"sources": [{"id", "title"}]}
    source add -n NB <arq> --json     {"source": {"id", "title"}}
                                      cli/source_cmd.py
    generate <audio|video|report> <prompt> -n NB --no-wait … --json
                                      {"task_id": "…", "status": "pending"}
                                      cli/generate_cmd.py
    artifact list -n NB --json        {"artifacts": [{"id", "status"}]}
                                      cli/artifact_cmd.py (`status_str`)
    download <tipo> <destino> -n NB [-a ID] --json
                                      grava o arquivo;
                                      {"operation": "download_single", "output_path"}
                                      cli/services/download.py
    share public --enable -n NB --json
                                      {"notebook_id", "is_public", "share_url"}
                                      cli/share_cmd.py
    --version                         "NotebookLM CLI, version X"
                                      notebooklm_cli.py (`click.version_option`)

    erro, em qualquer comando         {"error": true, "code": "…", "message": "…"}
                                      e exit 1 — cli/error_handler.py
    recusa por quota no generate      code "RATE_LIMITED", message
                                      "Audio generation rate limited by Google."
                                      cli/services/artifact_generation.py

O roteiro e o estado vivem na pasta de `NLM_FALSA_DIR`:

    roteiro.json    {"versao": "0.7.3",
                     "generate": ["ok", "quota", …],     n-ésima resposta
                     "status_artefato": "completed"}
    chamadas.jsonl  uma linha por invocação, com o argv — é dele que o teste afirma
    estado.json     notebooks, fontes e artefatos criados até aqui

Respostas possíveis do `generate` (além do fim da lista, vale "ok"):
    ok        nasce a tarefa
    quota     o envelope RATE_LIMITED real, exit 1
    falha     o envelope GENERATION_FAILED real, exit 1
    sem-task  {"task_id": null, "status": "pending"} — recusa sem erro explícito
    rc1       exit 1 sem JSON nenhum (a CLI caiu antes de responder)
    uso       exit 2 com erro de uso do Click no stderr — é o que uma versão de
              outra faixa devolve quando não conhece a flag
    lixo      stdout que não é JSON
    dorme     demora 3 s — para estourar o timeout da porta
"""
import json
import os
import sys
import time
from pathlib import Path

CABECALHO_M4A = b"\x00\x00\x00\x18ftypdash\x00\x00\x00\x00"


def _ler(p: Path, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return padrao


def _opcao(argv: list, *nomes: str) -> str:
    for nome in nomes:
        if nome in argv:
            i = argv.index(nome)
            if i + 1 < len(argv):
                return argv[i + 1]
    return ""


def _sair(dados: dict, rc: int = 0) -> int:
    print(json.dumps(dados, indent=2, ensure_ascii=False))
    return rc


def _erro(codigo: str, mensagem: str) -> int:
    return _sair({"error": True, "code": codigo, "message": mensagem}, 1)


def main(argv: list) -> int:
    pasta = Path(os.environ["NLM_FALSA_DIR"])
    roteiro = _ler(pasta / "roteiro.json", {})
    estado = _ler(pasta / "estado.json", {})
    estado.setdefault("seq", 0)
    estado.setdefault("n_generate", 0)
    estado.setdefault("fontes", {})
    estado.setdefault("artefatos", {})

    with (pasta / "chamadas.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": argv}, ensure_ascii=False) + "\n")

    def gravar():
        (pasta / "estado.json").write_text(json.dumps(estado, indent=2), encoding="utf-8")

    if argv[:1] == ["--version"]:
        print(f"NotebookLM CLI, version {roteiro.get('versao', '0.7.3')}")
        return 0

    nb = _opcao(argv, "-n", "--notebook")

    if argv[:1] == ["create"]:
        estado["seq"] += 1
        ident = f"nb-{estado['seq']}"
        gravar()
        return _sair({"notebook": {"id": ident, "title": argv[1], "created_at": None}})

    if argv[:2] == ["source", "list"]:
        return _sair({"sources": [{"id": f"src-{i}", "title": t}
                                  for i, t in enumerate(estado["fontes"].get(nb, []), 1)]})

    if argv[:2] == ["source", "add"]:
        caminho = next(a for a in argv[2:] if a != nb and not a.startswith("-"))
        estado["fontes"].setdefault(nb, []).append(Path(caminho).name)
        gravar()
        return _sair({"source": {"id": f"src-{len(estado['fontes'][nb])}",
                                 "title": Path(caminho).name}})

    if argv[:1] == ["generate"]:
        i = estado["n_generate"]
        estado["n_generate"] = i + 1
        fila = roteiro.get("generate", [])
        resposta = fila[i] if i < len(fila) else "ok"
        tipo = argv[1].title()
        if resposta == "quota":
            gravar()
            return _erro("RATE_LIMITED", f"{tipo} generation rate limited by Google.")
        if resposta == "falha":
            gravar()
            return _erro("GENERATION_FAILED", f"{tipo} generation failed")
        if resposta == "sem-task":
            gravar()
            return _sair({"task_id": None, "status": "pending"})
        if resposta == "rc1":
            gravar()
            sys.stderr.write("Traceback (most recent call last): …\n")
            return 1
        if resposta == "uso":
            gravar()
            sys.stderr.write("Usage: notebooklm generate audio [OPTIONS]\n"
                             "Error: No such option: --no-wait\n")
            return 2
        if resposta == "lixo":
            gravar()
            print("<html>Service Unavailable</html>")
            return 0
        if resposta == "dorme":
            gravar()
            time.sleep(3)
            return _sair({"task_id": None, "status": "pending"})
        ident = f"task-{argv[1]}-{i}"
        estado["artefatos"].setdefault(nb, []).append(ident)
        gravar()
        return _sair({"task_id": ident, "status": "pending"})

    if argv[:2] == ["artifact", "list"]:
        status = roteiro.get("status_artefato", "completed")
        return _sair({"artifacts": [{"id": a, "status": status}
                                    for a in estado["artefatos"].get(nb, [])]})

    if argv[:1] == ["download"]:
        Path(argv[2]).write_bytes(CABECALHO_M4A)
        return _sair({"operation": "download_single", "output_path": argv[2]})

    if argv[:2] == ["share", "public"]:
        return _sair({"notebook_id": nb, "is_public": True,
                      "share_url": f"https://notebooklm.google.com/notebook/{nb}"})

    sys.stderr.write(f"Error: No such command '{argv[0] if argv else ''}'.\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

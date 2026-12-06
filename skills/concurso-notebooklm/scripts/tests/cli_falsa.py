#!/usr/bin/env python3
"""
cli_falsa.py — um `notebooklm` de mentira, para exercitar a `PortaCLI` sem rede.

NÃO é suíte (o nome não começa com `test_`): é o executável que os testes passam em
`--executavel`. A `PortaFalsa` cobre o executor; ela não cobre a porta de verdade
nem a fiação dos comandos — e foi exatamente aí que moraram os defeitos de quota: a
mensagem que `_rodar` compõe e o plano que o `nlm_run` monta.

**Ele recusa o que a CLI real recusa.** Cada subcomando tem a lista das opções que
o `notebooklm <sub> --help` da 0.8.7 mostra (`COMANDOS`, abaixo), com os valores
aceitos das que são de escolha fechada. Opção fora da lista, valor fora da escolha
ou argumento posicional sobrando terminam em erro de uso — exit 2 e a mensagem do
Click no stderr —, como na CLI de verdade. Até a 0.6.0 este dublê aceitava qualquer
coisa, e por isso a skill anunciava `report:briefing` e `report:blog`, que a CLI
real não tem, com a suíte inteira verde. Há teste que compara `COMANDOS` com o
`--help` do executável real, quando ele está instalado na faixa verificada.

As formas de JSON abaixo NÃO foram inventadas: foram lidas no código-fonte da
`notebooklm-py` (lidas na 0.7.3 e reconferidas contra a conta com a 0.8.7, a
faixa do `requirements.txt`, em 2026-12-06). Fixture que inventa o que o
gerador não produz é teste que se autoconfirma.

    create <titulo> --json            {"notebook": {"id", "title", "created_at"}}
                                      cli/notebook_cmd.py
    source list -n NB --json          {"sources": [{"id", "title"}]}
    source add -n NB <arq> --json     {"source": {"id", "title"}}
                                      cli/source_cmd.py
    generate <audio|video|report|quiz|flashcards> [prompt] -n NB --no-wait … --json
                                      {"task_id": "…", "status": "pending"}
                                      cli/generate_cmd.py — e o `task_id` É o id do
                                      recurso (`GenerationStatus`, _types/artifacts.py)
    artifact list -n NB --json        {"notebook_id", "notebook_title", "count",
                                       "artifacts": [{"index", "id", "title", "type",
                                       "type_id", "status", "status_id", "created_at"}]}
                                      cli/artifact_cmd.py + cli/services/listing.py;
                                      `type_id` é `ArtifactType.value`: audio, video,
                                      report, quiz, flashcards, mind_map…
    share status -n NB --json         {"notebook_id", "is_public", "access",
                                       "view_level", "share_url",
                                       "shared_users": [{"email", "permission",
                                       "display_name"}]}
    share add <email> -n NB --permission viewer --no-notify --json
                                      {"notebook_id", "added_user", "permission",
                                       "notified"}
                                      cli/share_cmd.py
    --version                         "NotebookLM CLI, version X"
                                      notebooklm_cli.py (`click.version_option`)

    erro, em qualquer comando         {"error": true, "code": "…", "message": "…"}
                                      e exit 1 — cli/error_handler.py
    recusa por quota no generate      code "RATE_LIMITED", message
                                      "Audio generation rate limited by Google."
                                      cli/services/artifact_generation.py

O roteiro e o estado vivem na pasta de `NLM_FALSA_DIR`:

    roteiro.json    {"versao": "0.8.7",
                     "generate": ["ok", "quota", …],     n-ésima resposta
                     "status_artefato": "completed",
                     "artefatos": {"nb-1": [{"id", "type_id", "status", "title"}]},
                     "compartilhados": {"nb-1": ["a@example.com"]},
                     "share_add": ["ok", "erro", …],      n-ésima resposta
                     "share_status": "erro",              a leitura de acessos cai
                     "erro_em": {"artifact list": ["ok", "AUTH_REQUIRED"]}}
                                                          n-ésima resposta do subcomando
    chamadas.jsonl  uma linha por invocação, com o argv — é dele que o teste afirma
    estado.json     notebooks, fontes, artefatos e acessos criados até aqui

`artefatos` e `compartilhados` do roteiro são o que JÁ EXISTE no notebook antes de
a skill chegar (o recurso gerado à mão no Estúdio, a pessoa adicionada à mão).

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

`erro_em` derruba QUALQUER subcomando, na n-ésima chamada dele, com o envelope de
erro do código dado (além do fim da lista, vale "ok"). O de `AUTH_REQUIRED` é o que
a 0.8.7 devolveu em 2026-12-06 a `artifact list` e a `create` com o
`NOTEBOOKLM_HOME` vazio — exit 1, stderr vazio, e as chaves `checked_paths` e `help`
além das três de sempre (`ENVELOPES`, abaixo). Código fora da tabela sai com uma
mensagem genérica: serve para "a rede caiu", não para afirmar texto da CLI.

Respostas do `share add`: `ok`, ou `erro` — o envelope de erro com o e-mail DENTRO
da mensagem, que é o que não pode vazar para a saída dos comandos. O `share_status:
"erro"` faz o mesmo com o `share status`.
"""
import json
import os
import sys
import time
from pathlib import Path

# --------------------------------------------------------------------------- #
# o que cada subcomando aceita — transcrito do `--help` da notebooklm-py 0.8.7
# --------------------------------------------------------------------------- #
# opção → quantos valores consome (0 = flag)
_NB = {"-n": 1, "--notebook": 1}
_JSON = {"--json": 0}
_LISTA = {**_NB, **_JSON, "--limit": 1, "--no-truncate": 0}
_GERAR = {"--prompt-file": 1, **_NB, "-s": 1, "--source": 1, "--wait": 0, "--no-wait": 0,
          "--later": 0, "--timeout": 1, "--interval": 1, "--retry": 1, **_JSON}
# a 0.8 deu a cartões e teste o idioma e a escolha de imagens que áudio e vídeo já tinham
_SEM_IMAGEM = {"--language": 1, "--images": 0, "--text-only": 0}
_QUANTIDADE = {"--quantity": ("fewer", "standard", "more"),
               "--difficulty": ("easy", "medium", "hard")}

# subcomando → (mín. de posicionais, máx. de posicionais, opções, escolhas fechadas)
COMANDOS = {
    ("create",): (1, 1, {"-u": 0, "--use": 0, **_JSON}, {}),
    ("source", "list"): (0, 0, {**_LISTA, "--label": 1, "--status": 1},
                         {"--status": ("unknown", "processing", "ready", "error", "preparing")}),
    ("source", "add"): (1, 1, {**_NB, "--type": 1, "--title": 1, "--mime-type": 1,
                               "--request-timeout": 1, "--timeout": 1,
                               "--follow-symlinks": 0, "--allow-internal": 0,
                               "--fallback-fetch": 0, "--cleanup-on-failure": 0, **_JSON},
                        {"--type": ("url", "text", "file", "youtube")}),
    ("generate", "audio"): (0, 1, {**_GERAR, "--format": 1, "--length": 1, "--language": 1},
                            {"--format": ("deep-dive", "brief", "critique", "debate"),
                             "--length": ("short", "default", "long")}),
    ("generate", "video"): (0, 1, {**_GERAR, "--format": 1, "--style": 1,
                                   "--style-prompt": 1, "--language": 1},
                            {"--format": ("explainer", "brief", "cinematic", "short"),
                             "--style": ("auto", "custom", "classic", "whiteboard", "kawaii",
                                         "anime", "watercolor", "retro-print", "heritage",
                                         "paper-craft")}),
    ("generate", "report"): (0, 1, {**_GERAR, "--format": 1, "--language": 1, "--append": 1},
                             {"--format": ("briefing-doc", "study-guide", "blog-post",
                                           "custom")}),
    ("generate", "quiz"): (0, 1, {**_GERAR, "--quantity": 1, "--difficulty": 1,
                                  "--question-types": 1, **_SEM_IMAGEM}, _QUANTIDADE),
    ("generate", "flashcards"): (0, 1, {**_GERAR, "--quantity": 1, "--difficulty": 1,
                                        **_SEM_IMAGEM}, _QUANTIDADE),
    # sem posicional, sem `--no-wait`: é por isto que o mapa mental continua manual
    ("generate", "mind-map"): (0, 0, {**_NB, "-s": 1, "--source": 1, "--language": 1,
                                      "--instructions": 1, "--kind": 1, **_JSON},
                               {"--kind": ("interactive", "note-backed")}),
    ("artifact", "list"): (0, 0, {**_LISTA, "--type": 1},
                           {"--type": ("all", "audio", "video", "slide-deck", "quiz",
                                       "flashcard", "infographic", "data-table", "mind-map",
                                       "report", "fantasy-map", "file")}),
    ("share", "status"): (0, 0, {**_NB, **_JSON}, {}),
    ("share", "add"): (1, 1, {**_NB, "-p": 1, "--permission": 1, "--no-notify": 0,
                              "-m": 1, "--message": 1, **_JSON},
                       {"-p": ("editor", "viewer"), "--permission": ("editor", "viewer")}),
}

# o `type` (rótulo) que a listagem real dá a cada `type_id`
ROTULO_DO_TIPO = {"audio": "Audio", "video": "Video", "report": "Report", "quiz": "Quiz",
                  "flashcards": "Flashcards", "mind_map": "Mind Map"}
# `generate <sub>` → o `type_id` do recurso que nasce
TIPO_DO_SUBCOMANDO = {"audio": "audio", "video": "video", "report": "report",
                      "quiz": "quiz", "flashcards": "flashcards"}
# `ArtifactStatus` (_types/enums.py): PENDING 1, PROCESSING 2 ("in_progress"), COMPLETED 3,
# FAILED 4. Até a 0.7.0 da skill os dois primeiros estavam trocados aqui — ninguém lê
# `status_id`, mas o relatório real em geração veio `in_progress` com `status_id: 2`.
STATUS_ID = {"pending": 1, "in_progress": 2, "completed": 3, "failed": 4}
# código → o que vai no envelope além de `error` e `code` (transcrito da 0.8.7)
ENVELOPES = {
    "AUTH_REQUIRED": {
        "message": "Auth not found. Run 'notebooklm login' first.",
        "checked_paths": {"storage_file": "/home/alguem/.notebooklm/profiles/default/"
                                          "storage_state.json",
                          "storage_source": "NOTEBOOKLM_HOME", "env_var": None},
        "help": "Run 'notebooklm login' or set NOTEBOOKLM_AUTH_JSON"},
}


class ErroDeUso(Exception):
    """O que o Click diria — vira exit 2, sem JSON."""


def analisar(argv: list) -> tuple:
    """`(subcomando, posicionais, opcoes)` — ou `ErroDeUso`, como o Click.

    `opcoes` é `{nome: valor}` (`True` para flag). Só conhece o que está em
    `COMANDOS`: comando que a skill não usa não é simulado.
    """
    for n in (2, 1):
        sub = tuple(argv[:n])
        if sub in COMANDOS:
            break
    else:
        raise ErroDeUso(f"No such command '{' '.join(argv[:2])}'.")
    minimo, maximo, aceitas, escolhas = COMANDOS[sub]
    posicionais, opcoes, resto = [], {}, list(argv[len(sub):])
    while resto:
        arg = resto.pop(0)
        if arg == "--":
            posicionais.extend(resto)
            break
        if arg.startswith("-") and arg != "-":
            if arg not in aceitas:
                raise ErroDeUso(f"No such option: {arg}")
            if aceitas[arg] == 0:
                opcoes[arg] = True
                continue
            if not resto:
                raise ErroDeUso(f"Option '{arg}' requires an argument.")
            valor = resto.pop(0)
            if arg in escolhas and valor not in escolhas[arg]:
                raise ErroDeUso(f"Invalid value for '{arg}': '{valor}' is not one of "
                                + ", ".join(f"'{e}'" for e in escolhas[arg]) + ".")
            opcoes[arg] = valor
            continue
        posicionais.append(arg)
    if len(posicionais) > maximo:
        raise ErroDeUso(f"Got unexpected extra argument ({posicionais[maximo]})")
    if len(posicionais) < minimo:
        raise ErroDeUso("Missing argument.")
    return sub, posicionais, opcoes


def _ler(p: Path, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return padrao


def _sair(dados: dict, rc: int = 0) -> int:
    print(json.dumps(dados, indent=2, ensure_ascii=False))
    return rc


def _erro(codigo: str, mensagem: str) -> int:
    return _sair({"error": True, "code": codigo, "message": mensagem}, 1)


def _artefato(indice: int, a: dict) -> dict:
    tipo = a.get("type_id", "audio")
    status = a.get("status", "completed")
    return {"index": indice, "id": a.get("id", ""), "title": a.get("title", ""),
            "type": ROTULO_DO_TIPO.get(tipo, tipo), "type_id": tipo,
            "status": status, "status_id": STATUS_ID.get(status, 0),
            "created_at": a.get("created_at")}


def main(argv: list) -> int:
    pasta = Path(os.environ["NLM_FALSA_DIR"])
    roteiro = _ler(pasta / "roteiro.json", {})
    estado = _ler(pasta / "estado.json", {})
    estado.setdefault("seq", 0)
    estado.setdefault("n_generate", 0)
    estado.setdefault("n_share_add", 0)
    estado.setdefault("fontes", {})
    estado.setdefault("artefatos", {})
    estado.setdefault("compartilhados", {})

    with (pasta / "chamadas.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": argv}, ensure_ascii=False) + "\n")

    def gravar():
        (pasta / "estado.json").write_text(json.dumps(estado, indent=2), encoding="utf-8")

    if argv[:1] == ["--version"]:
        print(f"NotebookLM CLI, version {roteiro.get('versao', '0.8.7')}")
        return 0

    try:
        sub, posicionais, opcoes = analisar(argv)
    except ErroDeUso as e:
        sys.stderr.write(f"Usage: notebooklm {' '.join(argv[:2])} [OPTIONS]\n"
                         f"Try 'notebooklm {' '.join(argv[:2])} --help' for help.\n\n"
                         f"Error: {e}\n")
        return 2

    nb = opcoes.get("-n") or opcoes.get("--notebook") or ""

    fila = roteiro.get("erro_em", {}).get(" ".join(sub))
    if fila is not None:
        chave = "n_" + "_".join(sub)
        i = estado.get(chave, 0)
        estado[chave] = i + 1
        gravar()
        codigo = fila[i] if i < len(fila) else "ok"
        if codigo != "ok":
            return _sair({"error": True, "code": codigo,
                          **ENVELOPES.get(codigo, {"message": "Error: request failed"})}, 1)

    if sub == ("create",):
        estado["seq"] += 1
        ident = f"nb-{estado['seq']}"
        gravar()
        return _sair({"notebook": {"id": ident, "title": posicionais[0], "created_at": None}})

    if sub == ("source", "list"):
        return _sair({"sources": [{"id": f"src-{i}", "title": t}
                                  for i, t in enumerate(estado["fontes"].get(nb, []), 1)]})

    if sub == ("source", "add"):
        nome = Path(posicionais[0]).name
        estado["fontes"].setdefault(nb, []).append(nome)
        gravar()
        return _sair({"source": {"id": f"src-{len(estado['fontes'][nb])}", "title": nome}})

    if sub[0] == "generate":
        i = estado["n_generate"]
        estado["n_generate"] = i + 1
        fila = roteiro.get("generate", [])
        resposta = fila[i] if i < len(fila) else "ok"
        tipo = sub[1].title()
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
        if sub[1] not in TIPO_DO_SUBCOMANDO:
            # o mind-map real é síncrono e devolve outra forma; a skill não o chama
            return _erro("GENERATION_FAILED", f"{tipo} generation is not simulated")
        ident = f"art-{sub[1]}-{i}"
        estado["artefatos"].setdefault(nb, []).append(
            {"id": ident, "type_id": TIPO_DO_SUBCOMANDO[sub[1]], "title": f"{tipo} {i}"})
        gravar()
        return _sair({"task_id": ident, "status": "pending"})

    if sub == ("artifact", "list"):
        # o que já existia no notebook (roteiro) + o que a skill gerou (estado); o
        # `status_artefato` do roteiro vale para o que foi gerado
        status = roteiro.get("status_artefato", "completed")
        todos = list(roteiro.get("artefatos", {}).get(nb, [])) + [
            {**a, "status": status} for a in estado["artefatos"].get(nb, [])]
        lista = [_artefato(i, a) for i, a in enumerate(todos, 1)]
        return _sair({"notebook_id": nb, "notebook_title": None,
                      "artifacts": lista, "count": len(lista)})

    if sub == ("share", "status"):
        if roteiro.get("share_status") == "erro":
            citada = next(iter(roteiro.get("compartilhados", {}).get(nb, [])), "alguem@example.com")
            return _erro("NOTEBOOKLM_ERROR", f"Error: cannot read sharing ({citada})")
        contas = (list(roteiro.get("compartilhados", {}).get(nb, []))
                  + estado["compartilhados"].get(nb, []))
        return _sair({"notebook_id": nb, "is_public": False, "access": "restricted",
                      "view_level": "full_notebook", "share_url": None,
                      "shared_users": [{"email": c, "permission": "viewer",
                                        "display_name": None} for c in contas]})

    if sub == ("share", "add"):
        i = estado["n_share_add"]
        estado["n_share_add"] = i + 1
        fila = roteiro.get("share_add", [])
        resposta = fila[i] if i < len(fila) else "ok"
        email = posicionais[0]
        if resposta == "erro":
            gravar()
            return _erro("NOTEBOOKLM_ERROR", f"Error: could not share with {email}")
        estado["compartilhados"].setdefault(nb, []).append(email)
        gravar()
        permissao = opcoes.get("--permission") or opcoes.get("-p") or "viewer"
        return _sair({"notebook_id": nb, "added_user": email, "permission": permissao,
                      "notified": "--no-notify" not in opcoes})

    raise AssertionError(f"subcomando em COMANDOS sem simulação: {sub}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

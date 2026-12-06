#!/usr/bin/env python3
"""
nlm_coleta.py — registra no pacote o LINK de cada recurso que ficou pronto.

    nlm_coleta.py --aprofundamento <.../assuntos/crase/padrao--pestana>
    nlm_coleta.py --assuntos-dir <.../lingua-portuguesa/assuntos>
    nlm_coleta.py --assuntos-dir <...> --nivel padrao --assunto crase

Nada é baixado: o recurso fica no notebook, e o que se grava é o endereço dele, em
`notebooklm_link_<recurso>` — o mesmo campo que o `registrar_recurso.py` da
`concurso-aprofunda` grava à mão, e que o site transforma no botão "Abrir".

Roda quantas vezes quiser: o que já foi registrado sai do sidecar, e o que ainda
está gerando continua nele para a próxima passada.

Link DIFERENTE já registrado para o recurso não é trocado: vira pendência no JSON,
com os dois endereços. A exceção é a geração pedida com `--forcar` no `nlm_run`,
que substitui o link anterior e guarda o pacote como estava num `.bak`.

Tarefa que segue pendente além do teto (`executor.IDADE_MAXIMA_H` horas de relógio
depois do pedido) é dada por perdida e sai do sidecar — o `nlm_run` seguinte a pede
de novo. `--ignorar-idade` segura a tarefa, para a geração que só está demorando; e
o `nlm_conferir.py`, rodado antes de pedir de novo, registra o link se o recurso
acabou ficando pronto no notebook.

Códigos de saída: 0 tudo coletado · 1 rede/auth · 2 degradação parcial ou pendência ·
3 argumentos inválidos.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import executor as exe_mod      # noqa: E402
import pacote as pac_mod        # noqa: E402
import porta as porta_mod       # noqa: E402
from nlm_run import alvo_e_filtros, identificar, pacotes_alvo  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    alvo_e_filtros(ap)
    ap.add_argument("--ignorar-idade", action="store_true",
                    help="não desistir de tarefa antiga (padrão: desiste "
                         f"{exe_mod.IDADE_MAXIMA_H} h depois do pedido)")
    ap.add_argument("--executavel", default="notebooklm")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    alvos = pacotes_alvo(args)
    if not alvos:
        sys.stderr.write("Nenhum pacote encontrado. Confira o caminho.\n")
        return 3

    pendentes = []
    for caminho in alvos:
        try:
            pac = pac_mod.ler(caminho)
        except ValueError:
            continue
        estado = exe_mod._ler_sidecar(pac.pasta)
        if estado.get("tarefas"):
            pendentes.append((pac, estado["tarefas"]))

    if args.dry_run:
        print(json.dumps({
            "modo": "dry-run",
            "com_tarefas_em_voo": len(pendentes),
            "itens": [{**identificar(p),
                       "tarefas": [{"tipo": t["tipo"], "pedido_em": t.get("pedido_em")}
                                   for t in ts]}
                      for p, ts in pendentes],
        }, indent=2, ensure_ascii=False))
        return 0

    if not pendentes:
        print(json.dumps({"registrados": 0,
                          "nota": "nenhuma geração em voo — nada a coletar"},
                         indent=2, ensure_ascii=False))
        return 0

    args.executavel = porta_mod.PortaCLI.achar_executavel(args.executavel)
    if not porta_mod.PortaCLI.disponivel(args.executavel):
        sys.stderr.write(f"ERRO: `{args.executavel}` não encontrado.\n"
                         "  pip install -r skills/concurso-notebooklm/requirements.txt\n")
        return 2

    # Mesmo aviso do nlm_run, e pelo mesmo motivo: sai antes de tocar a rede.
    aviso = porta_mod.aviso_de_versao(porta_mod.PortaCLI.versao(args.executavel),
                                      args.executavel)
    if aviso:
        sys.stderr.write(f"AVISO: {aviso}\n\n")

    porta = porta_mod.PortaCLI(args.executavel)
    itens, registrados, pendencias, rels = [], 0, 0, []
    interrompido = None
    for pac, _ in pendentes:
        try:
            rel = exe_mod.coletar(pac, porta, forcar_idade=args.ignorar_idade)
        except porta_mod.ErroDaPorta as e:
            # Para o laço, mas NÃO a saída: os links já gravados nos pacotes
            # anteriores têm de aparecer no JSON (ver `porta.interrupcao`).
            interrompido = porta_mod.interrupcao(
                f"{pac.pasta.parent.name}/{pac.pasta.name}", e)
            sys.stderr.write(f"ERRO de rede/auth em {interrompido['em']}: "
                             f"{interrompido['mensagem']}\n")
            break
        rels.append(rel)
        registrados += len(rel.registrados)
        pendencias += len(rel.pendencias)
        itens.append({**identificar(pac), "registrados": rel.registrados,
                      "inalterados": rel.inalterados, "pendencias": rel.pendencias,
                      "falhas": rel.falhas,
                      # o que diz se ainda há o que esperar é o sidecar: o estado do
                      # pacote pode seguir `conferir` com uma geração em voo
                      "ainda_gerando": bool(exe_mod.em_voo(pac.pasta))})

    saida = {"registrados": registrados, "itens": itens}
    if aviso:
        saida["aviso_versao"] = aviso
    if interrompido:
        saida["interrompido"] = interrompido
    print(json.dumps(saida, indent=2, ensure_ascii=False))
    if any(i["ainda_gerando"] for i in itens):
        sys.stderr.write("\nAinda há geração em voo. Rode este mesmo comando de novo "
                         "em alguns minutos.\n")
    elif registrados:
        sys.stderr.write("\nPronto: os links estão no pacote. Republique o site para "
                         "os botões aparecerem:\n"
                         "  skills/concurso-publica — site_collector + site_builder\n")
    if pendencias:
        sys.stderr.write(f"\nATENÇÃO: {pendencias} recurso(s) ficaram SEM registro porque "
                         "o pacote já tem outro link — veja `pendencias` no JSON.\n")
    if interrompido:
        sys.stderr.write(f"\nINTERROMPIDO em {interrompido['em']}: as gerações em voo "
                         "continuam anotadas. Resolva a causa (sessão vencida: "
                         "`notebooklm login`) e repita o comando.\n")
        return 1
    # Mesmo motivo do nlm_run: o código de saída é do relatório, não recomputado.
    return max((r.codigo_saida for r in rels), default=0)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
nlm_conferir.py — o que JÁ EXISTE no notebook vira link no pacote.

    nlm_conferir.py --aprofundamento <.../assuntos/crase/padrao--pestana>
    nlm_conferir.py --assuntos-dir <.../lingua-portuguesa/assuntos>
    nlm_conferir.py --assuntos-dir <...> --nivel padrao --assunto crase
    # ver o que seria gravado, sem gravar nem compartilhar
    nlm_conferir.py --assuntos-dir <...> --dry-run

Para cada pacote que já tem notebook, lista os recursos do notebook e preenche os
`notebooklm_link_<recurso>` que faltam. É o caminho para:

- o vault que veio da versão que BAIXAVA a mídia (estado `conferir`, ou mídia antiga
  ainda na pasta): os recursos existem no notebook, só falta o endereço;
- o recurso gerado à mão no Estúdio — o mapa mental sempre, que a automação não gera;
- conferir, a qualquer momento, se o pacote e o notebook dizem a mesma coisa.

Não gera nada e não gasta cota. Na conta, só LÊ — a exceção é o compartilhamento: o
notebook conferido é compartilhado, como leitor, com as contas do `.notebooklm.json`
do concurso que ainda não têm acesso (`--sem-compartilhar` pula). Pacote sem
notebook não é tocado, e sai em `sem_notebook`.

Três coisas que este comando NÃO decide sozinho — viram `pendencias` no JSON, com
nome e identificadores, e o código de saída 2:

- **dois recursos do mesmo tipo** no notebook: lista os candidatos (id, título,
  data, link) e não escolhe — o mais novo pode ser o rascunho. Nem `--forcar` escolhe;
- **link diferente já registrado**: fica o que está; `--forcar` troca, com backup;
- recurso ainda em geração: fica para a próxima passada (em `pulados`).

`--dry-run` LÊ a conta (é a única forma de saber o que há no notebook) e não escreve
nada: nem no pacote, nem no compartilhamento.

Códigos de saída: 0 tudo conferido · 1 rede/auth · 2 há pendência, falha ou a
biblioteca não está instalada · 3 argumentos inválidos.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import contas as contas_mod     # noqa: E402
import executor as exe_mod      # noqa: E402
import pacote as pac_mod        # noqa: E402
import porta as porta_mod       # noqa: E402
from nlm_run import (alvo_e_filtros, avisar_compartilhamento, identificar,  # noqa: E402
                     pacotes_alvo)


def main() -> int:
    ap = argparse.ArgumentParser()
    alvo_e_filtros(ap)
    ap.add_argument("--forcar", action="store_true",
                    help="troca o link já registrado pelo do recurso que está no "
                         "notebook, com backup do pacote (não escolhe entre dois "
                         "recursos do mesmo tipo)")
    ap.add_argument("--sem-compartilhar", action="store_true",
                    help="só confere os links: não compartilha o notebook com as "
                         f"contas do `{contas_mod.ARQUIVO}` do concurso")
    ap.add_argument("--concurso-dir", type=Path, default=None,
                    help=f"a raiz do concurso, onde fica o `{contas_mod.ARQUIVO}` "
                         "(padrão: a pasta acima do pacote que tem `.meta.json`)")
    ap.add_argument("--dry-run", action="store_true",
                    help="lê o notebook e mostra o que seria gravado; não escreve no "
                         "pacote nem compartilha")
    ap.add_argument("--executavel", default="notebooklm")
    args = ap.parse_args()

    alvos = pacotes_alvo(args)
    if not alvos:
        sys.stderr.write("Nenhum pacote encontrado. Confira o caminho.\n")
        return 3

    com_notebook, sem_notebook, erros = [], [], []
    for caminho in alvos:
        try:
            pac = pac_mod.ler(caminho)
        except ValueError as e:
            erros.append((str(caminho), str(e)))
            continue
        (com_notebook if pac.notebook_id else sem_notebook).append(pac)
    sem = [identificar(p) for p in sem_notebook]
    contas = contas_mod.carregar(alvos[0].parent, args.concurso_dir,
                                 desligado=args.sem_compartilhar)

    if not com_notebook:
        print(json.dumps({"pacotes": 0, "registrados": 0, "pendencias": 0, "itens": [],
                          "sem_notebook": sem, "erros": erros}, indent=2, ensure_ascii=False))
        sys.stderr.write("\nNenhum pacote tem notebook: nada a conferir. Quem cria o "
                         "notebook é o nlm_run.py (`--recursos nada` só cria e sobe as "
                         "fontes).\n")
        return 2 if erros else 0

    args.executavel = porta_mod.PortaCLI.achar_executavel(args.executavel)
    if not porta_mod.PortaCLI.disponivel(args.executavel):
        sys.stderr.write(
            f"ERRO: `{args.executavel}` não encontrado.\n"
            "  pip install -r skills/concurso-notebooklm/requirements.txt\n"
            "Sem a biblioteca, registre cada link à mão: registrar_recurso.py "
            "(concurso-aprofunda).\n")
        return 2

    # Mesmo aviso dos outros dois comandos, e pelo mesmo motivo: antes da rede.
    aviso = porta_mod.aviso_de_versao(porta_mod.PortaCLI.versao(args.executavel),
                                      args.executavel)
    if aviso:
        sys.stderr.write(f"AVISO: {aviso}\n\n")

    porta = porta_mod.PortaCLI(args.executavel)
    itens, rels, interrompido = [], [], None
    for pac in com_notebook:
        try:
            rel = exe_mod.conferir(pac, porta, forcar=args.forcar, simular=args.dry_run,
                                   contas=contas.para_a_porta())
        except porta_mod.ErroDaPorta as e:
            # Para o laço, mas NÃO a saída: o que já foi conferido antes da queda
            # está gravado nos pacotes e tem de aparecer no JSON (ver `interrupcao`).
            interrompido = porta_mod.interrupcao(
                f"{pac.pasta.parent.name}/{pac.pasta.name}", e)
            sys.stderr.write(f"ERRO de rede/auth em {interrompido['em']}: "
                             f"{interrompido['mensagem']}\n")
            break
        rels.append(rel)
        itens.append({**identificar(pac), "notebook_id": rel.notebook_id,
                      "status": pac_mod.ler(pac.caminho).status,
                      "registrados": rel.registrados, "inalterados": rel.inalterados,
                      "pendencias": rel.pendencias, "pulados": rel.pulados,
                      "falhas": rel.falhas,
                      **({"compartilhamento": rel.compartilhamento}
                         if rel.compartilhamento else {})})

    registrados = sum(len(r.registrados) for r in rels)
    pendencias = sum(len(r.pendencias) for r in rels)
    saida = {**({"modo": "dry-run"} if args.dry_run else {}),
             "pacotes": len(rels), "registrados": registrados, "pendencias": pendencias,
             "itens": itens, "sem_notebook": sem, "erros": erros,
             "compartilhamento": contas.resumo()}
    if aviso:
        saida["aviso_versao"] = aviso
    if interrompido:
        saida["interrompido"] = interrompido
    print(json.dumps(saida, indent=2, ensure_ascii=False))

    if args.dry_run:
        sys.stderr.write(f"\nDry-run: {registrados} link(s) seriam gravados; nada foi "
                         "escrito e nenhum notebook foi compartilhado.\n")
    elif registrados:
        sys.stderr.write(f"\n{registrados} link(s) gravado(s) no pacote. Republique o "
                         "site para os botões aparecerem.\n")
    if pendencias:
        sys.stderr.write(f"\nATENÇÃO: {pendencias} pendência(s) que só você decide — "
                         "veja `pendencias` no JSON (dois recursos do mesmo tipo, ou "
                         "link diferente já registrado).\n")
    if sem:
        sys.stderr.write(f"\n{len(sem)} pacote(s) sem notebook não foram tocados — veja "
                         "`sem_notebook`.\n")
    if not args.dry_run:
        avisar_compartilhamento(contas, rels)
    elif contas.estado != contas_mod.OK:
        sys.stderr.write(f"\nCompartilhamento: {contas.motivo}.\n")
    if interrompido:
        sys.stderr.write(f"\nINTERROMPIDO em {interrompido['em']}: os pacotes seguintes "
                         "não foram conferidos. Resolva a causa (sessão vencida: "
                         "`notebooklm login`) e repita o comando.\n")
        return 1
    # O código de saída é do relatório, não recomputado — como nos outros comandos.
    pior = max((r.codigo_saida for r in rels), default=0)
    return max(pior, 2) if (erros or contas.problema) else pior


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
nlm_run.py — cria o notebook, sobe as fontes e dispara as gerações PEDIDAS.

    # ver como está cada recurso — não gera nada, não toca a rede
    nlm_run.py --aprofundamento <.../assuntos/crase/padrao--pestana>
    # pedir recursos: nada é gerado sem `--recursos`
    nlm_run.py --aprofundamento <...> --recursos audio
    nlm_run.py --assuntos-dir <.../lingua-portuguesa/assuntos> --leis-dir <...> \
        --recursos audio:debate,relatorio,cartoes,teste
    # só um nível, só alguns assuntos, no máximo 10 pacotes com trabalho
    nlm_run.py --assuntos-dir <...> --recursos tudo --nivel padrao --assunto crase --limite 10
    # conferir o plano sem tocar em nada
    nlm_run.py --assuntos-dir <...> --recursos video --dry-run

NÃO espera a geração terminar: são minutos por item, e 66 itens seriam horas com um
processo segurando a sessão. Ao final, o relatório diz o comando da coleta — que
grava no pacote o LINK de cada recurso pronto. Nada é baixado.

Retomar é repetir o comando. O recurso que já tem link (ou mídia antiga na pasta) é
pulado, e o que já foi PEDIDO e ainda não foi coletado também — o sidecar de cada
pacote guarda os pedidos em voo.

Códigos de saída, no padrão do `fetch_lei.py`:
    0  tudo que foi pedido foi disparado (ou nada foi pedido)
    1  rede/auth — instalar não resolve
    2  degradação parcial (biblioteca ausente, ou alguma falha isolada)
    3  argumentos inválidos
    4  quota atingida — retomável com o MESMO comando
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
import plano as plano_mod       # noqa: E402
import porta as porta_mod       # noqa: E402

PACOTE = "_fonte-notebooklm.md"


def pacotes_alvo(args) -> list:
    """Os `_fonte-notebooklm.md` a processar, em ordem estável."""
    if args.aprofundamento:
        p = Path(args.aprofundamento) / PACOTE
        return [p] if p.is_file() else []
    raiz = Path(args.assuntos_dir)
    achados = []
    for assunto in sorted(raiz.iterdir()):
        if not assunto.is_dir():
            continue
        if args.assunto and assunto.name not in args.assunto:
            continue
        for pacote in sorted(assunto.glob(f"*/{PACOTE}")):
            # o nível é o prefixo da pasta `{nivel}--{fonte}` (convenção da
            # concurso-aprofunda, que é quem cria a pasta)
            if args.nivel and pacote.parent.name.split("--", 1)[0] != args.nivel:
                continue
            achados.append(pacote)
    return achados


def alvo_e_filtros(ap: argparse.ArgumentParser) -> None:
    """Os argumentos que escolhem os pacotes — os mesmos nos três comandos."""
    alvo = ap.add_mutually_exclusive_group(required=True)
    alvo.add_argument("--assuntos-dir", type=Path, help="a matéria inteira")
    alvo.add_argument("--aprofundamento", type=Path, help="uma pasta {nivel}--{fonte}")
    ap.add_argument("--assunto", action="append", default=[],
                    help="restringe a estes slugs (repetível; com --assuntos-dir)")
    ap.add_argument("--nivel", choices=plano_mod.NIVEIS, default=None,
                    help="só os aprofundamentos deste nível (com --assuntos-dir)")


def identificar(pac) -> dict:
    """Assunto e pacote, para todo item de todo JSON: o nome da pasta
    (`padrao--pestana`) repete em todos os assuntos."""
    return {"assunto": pac.pasta.parent.name, "pacote": pac.pasta.name}


def montar_planos(alvos: list, recursos: list, forcar: bool) -> tuple[list, list, list]:
    """Planeja TUDO antes de tocar na rede: o dry-run tem de ser o mesmo cálculo.

    Devolve `(planos, ociosos, erros)`. `planos` são os pacotes a executar;
    `ociosos`, os que não têm recurso a pedir nem notebook a manter, e por isso não
    são tocados (ver `plano.situacao`). O plano consulta o sidecar de cada pacote:
    o que já foi pedido e ainda não foi coletado não é tarefa.
    """
    planos, ociosos, erros = [], [], []
    for caminho in alvos:
        try:
            pac = pac_mod.ler(caminho)
        except ValueError as e:
            erros.append((str(caminho), str(e)))
            continue
        tarefas, pulados = plano_mod.planejar(pac, recursos, forcar=forcar,
                                              em_voo=exe_mod.em_voo(pac.pasta))
        destino = (ociosos if plano_mod.situacao(pac, tarefas, recursos) == plano_mod.OCIOSO
                   else planos)
        destino.append((pac, tarefas, pulados))
    return planos, ociosos, erros


def mostrar_situacao(alvos: list) -> int:
    """Sem `--recursos`: o retrato de cada pacote, e mais nada.

    Não gera, não cria notebook, não toca a rede e não exige a biblioteca. Até a
    0.6.0 este mesmo comando, sem flag nenhuma, pedia um podcast por pacote — a cota
    do dia saía por um comando que parecia consulta.
    """
    itens, erros = [], []
    for caminho in alvos:
        try:
            pac = pac_mod.ler(caminho)
        except ValueError as e:
            erros.append((str(caminho), str(e)))
            continue
        itens.append({**identificar(pac), "notebook": pac.nome_notebook,
                      "ja_tem_id": bool(pac.notebook_id), "status": pac.status,
                      "recursos": plano_mod.retrato(pac, exe_mod.em_voo(pac.pasta))})
    print(json.dumps({"modo": "situacao", "pacotes": len(itens), "a_disparar": 0,
                      "itens": itens, "erros": erros}, indent=2, ensure_ascii=False))
    sys.stderr.write(
        "\nNada foi gerado: nenhum recurso foi pedido. Para gerar, diga quais:\n"
        f"  --recursos {','.join(plano_mod.GERAVEIS)}   (ou `tudo`; `nada` só cria o "
        "notebook e sobe as fontes)\n")
    return 2 if erros else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    alvo_e_filtros(ap)
    ap.add_argument("--leis-dir", type=Path, default=None)
    ap.add_argument("--recursos", default=None,
                    help=f"o que gerar: {', '.join(plano_mod.GERAVEIS)} (ex.: "
                         "audio:debate,relatorio) · `tudo` · `nada`. Sem esta flag "
                         "nada é gerado: o comando só mostra a situação")
    ap.add_argument("--limite", type=int, default=0,
                    help="teto de pacotes COM TRABALHO nesta execução (0 = sem teto); "
                         "pacote já concluído não gasta o teto")
    ap.add_argument("--forcar", action="store_true",
                    help="regera mesmo com o recurso já registrado; o link novo "
                         "substitui o anterior na coleta, com backup do pacote (o que "
                         "está em voo não é pedido de novo)")
    ap.add_argument("--sem-compartilhar", action="store_true",
                    help="não compartilha o notebook criado com as contas do "
                         f"`{contas_mod.ARQUIVO}` do concurso")
    ap.add_argument("--concurso-dir", type=Path, default=None,
                    help=f"a raiz do concurso, onde fica o `{contas_mod.ARQUIVO}` "
                         "(padrão: a pasta acima do pacote que tem `.meta.json`)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--executavel", default="notebooklm")
    args = ap.parse_args()

    try:
        recursos = plano_mod.parse_recursos(args.recursos)
    except plano_mod.RecursoInvalido as e:
        sys.stderr.write(f"ERRO: {e}\n")
        return 3

    if args.limite < 0:
        sys.stderr.write("ERRO: --limite não pode ser negativo (0 = sem teto).\n")
        return 3

    alvos = pacotes_alvo(args)
    if not alvos:
        sys.stderr.write("Nenhum pacote encontrado. Confira o caminho.\n")
        return 3

    if recursos is None:
        return mostrar_situacao(alvos)

    planos, ociosos, erros = montar_planos(alvos, recursos, args.forcar)
    planos = plano_mod.aplicar_limite(planos, args.limite, recursos)
    # Pulado não é silêncio: o pacote que não foi tocado vai no JSON, com o motivo.
    sem_nada = [{**identificar(p), "pulados": [{"tipo": k, "motivo": m} for k, m in pl]}
                for p, _, pl in ociosos]
    contas = contas_mod.carregar(alvos[0].parent, args.concurso_dir,
                                 desligado=args.sem_compartilhar)

    if args.dry_run:
        print(json.dumps({
            "modo": "dry-run",
            "pacotes": len(planos),
            "a_disparar": sum(len(t) for _, t, _ in planos),
            "itens": [{**identificar(p),
                       "notebook": p.nome_notebook,
                       "ja_tem_id": bool(p.notebook_id),
                       "situacao": plano_mod.situacao(p, ts, recursos),
                       "tarefas": [t.rotulo for t in ts],
                       "pulados": [{"tipo": k, "motivo": m} for k, m in pl]}
                      for p, ts, pl in planos],
            "sem_nada_a_fazer": sem_nada,
            "compartilhamento": contas.resumo(),
            "erros": erros,
        }, indent=2, ensure_ascii=False))
        return 0

    if not planos:
        # Nada a executar — e para dizer isso nem a biblioteca é exigida.
        print(json.dumps({"pacotes": 0, "disparadas": 0, "erros": erros, "itens": [],
                          "sem_nada_a_fazer": sem_nada}, indent=2, ensure_ascii=False))
        if sem_nada:
            sys.stderr.write(
                f"\nNada a fazer: {len(sem_nada)} pacote(s) sem recurso a pedir e sem "
                "notebook a manter — nenhum foi tocado.\nPara só criar o notebook e "
                "subir as fontes: --recursos nada.\n")
        if erros:
            sys.stderr.write(f"\n{len(erros)} pacote(s) ilegível(is) — veja `erros`.\n")
        return 2 if erros else 0

    args.executavel = porta_mod.PortaCLI.achar_executavel(args.executavel)
    if not porta_mod.PortaCLI.disponivel(args.executavel):
        sys.stderr.write(
            f"ERRO: `{args.executavel}` não encontrado.\n"
            "  pip install -r skills/concurso-notebooklm/requirements.txt\n"
            "O pacote manual continua completo — veja o `_fonte-notebooklm.md`.\n")
        return 2

    # ANTES de tocar a rede: se a versão for a errada, o erro que vem a seguir
    # (`Auth not found`, flag desconhecida) precisa já ter explicação na tela.
    aviso = porta_mod.aviso_de_versao(porta_mod.PortaCLI.versao(args.executavel),
                                      args.executavel)
    if aviso:
        sys.stderr.write(f"AVISO: {aviso}\n\n")

    ja_em_voo = sum(len(exe_mod.em_voo(p.pasta)) for p, _, _ in planos)
    porta = porta_mod.PortaCLI(args.executavel)
    relatorios, quota, falhou = [], False, bool(erros) or contas.problema
    interrompido = None
    for pac, tarefas, pulados in planos:
        try:
            rel = exe_mod.executar(pac, tarefas, porta, leis_dir=args.leis_dir,
                                   contas=contas.para_a_porta())
        except porta_mod.ErroDaPorta as e:
            # Para o laço, mas NÃO a saída: o que foi criado e pedido nos pacotes
            # anteriores existe na conta e tem de aparecer no JSON (ver `interrupcao`).
            interrompido = porta_mod.interrupcao(
                f"{pac.pasta.parent.name}/{pac.pasta.name}", e)
            sys.stderr.write(f"ERRO de rede/auth em {interrompido['em']}: "
                             f"{interrompido['mensagem']}\n")
            break
        rel.pulados.extend(pulados)
        relatorios.append((pac, rel))
        quota = quota or bool(rel.sem_quota)
        falhou = falhou or bool(rel.falhas)
        if quota:
            break            # não adianta insistir: a quota é da conta, não do item

    total = sum(len(r.disparadas) for _, r in relatorios)
    saida = {
        "pacotes": len(relatorios),
        "disparadas": total,
        "erros": erros,
        "itens": [{**identificar(p), "notebook_id": r.notebook_id,
                   "url": r.url, "criou_notebook": r.criou_notebook,
                   "fontes_subidas": r.fontes_subidas,
                   "fontes_faltando": r.fontes_faltando,
                   "disparadas": r.disparadas, "pulados": r.pulados,
                   "sem_quota": r.sem_quota, "falhas": r.falhas,
                   **({"compartilhamento": r.compartilhamento} if r.compartilhamento else {})}
                  for p, r in relatorios],
        "sem_nada_a_fazer": sem_nada,
        "compartilhamento": contas.resumo(),
    }
    if aviso:
        saida["aviso_versao"] = aviso
    if interrompido:
        saida["interrompido"] = interrompido
    print(json.dumps(saida, indent=2, ensure_ascii=False))

    # O exit code sai do RELATÓRIO, não de um cálculo paralelo. Antes,
    # `Relatorio.codigo_saida` era código morto: aqui se remontava
    # `2 if falhou else 0` à mão e a quota noutro ponto, então a regra vivia num
    # lugar que ninguém lia — e `fontes_faltando` nunca chegava ao chamador.
    pior = max((r.codigo_saida for _, r in relatorios), default=0) if relatorios else 0
    faltando = sorted({n for _, r in relatorios for n in r.fontes_faltando})

    # A instrução de coletar sai SEMPRE que há geração em voo — inclusive quando a
    # execução parou na quota. Era justamente aí que ela faltava: a mensagem da
    # quota dizia só "repita o comando", e repetir pedia de novo o que estava em voo.
    if total or ja_em_voo:
        partes = ([f"{total} geração(ões) pedida(s) agora"] if total else []) + \
                 ([f"{ja_em_voo} já em voo de antes"] if ja_em_voo else [])
        onde = args.aprofundamento or args.assuntos_dir
        sys.stderr.write(
            f"\n{' e '.join(partes)}. Elas levam minutos. Colete com:\n"
            f"  python3 {AQUI / 'nlm_coleta.py'} "
            f"{'--aprofundamento' if args.aprofundamento else '--assuntos-dir'} {onde}\n"
            "A coleta grava no pacote o link de cada recurso pronto — nada é baixado.\n")
    if quota:
        sys.stderr.write(
            "\nParou na quota diária. O teto não é informado pelo servidor — o que se\n"
            "sabe é que ele recusou. Retome amanhã com o MESMO comando: o que já existe\n"
            "é pulado, e o que já foi pedido não é pedido de novo.\n")
    if faltando:
        # Aviso junto do bloco final: mensagem no meio de saída longa não se lê.
        sys.stderr.write(
            f"\nATENÇÃO: {len(faltando)} fonte(s) declarada(s) NÃO encontrada(s) em disco —\n"
            f"o notebook foi montado sem ela(s): {', '.join(faltando)}\n")
    avisar_compartilhamento(contas, [r for _, r in relatorios])
    if aviso:
        # Lembrete curto no bloco final, pelo mesmo motivo do de cima: o texto
        # completo saiu antes do JSON, e é o fim da saída que se lê.
        sys.stderr.write("\nAVISO: a versão do `notebooklm` usado está fora da faixa "
                         "verificada — o detalhe está no início desta saída e em "
                         "`aviso_versao`.\n")
    if interrompido:
        sys.stderr.write(f"\nINTERROMPIDO em {interrompido['em']}: os pacotes seguintes "
                         "não foram processados. Resolva a causa (sessão vencida: "
                         "`notebooklm login`) e repita o MESMO comando — o que já existe "
                         "é pulado.\n")
        return 1
    if quota:
        return 4
    return max(pior, 2) if falhou else pior


def avisar_compartilhamento(contas, relatorios: list) -> None:
    """O que houve com o compartilhamento, no fim da saída — em contagens.

    Diz também quando NÃO houve: sem o arquivo de contas o notebook fica só com o
    dono, e quem esperava o contrário precisa ler isso em algum lugar.
    """
    feitos = [r.compartilhamento for r in relatorios if r.compartilhamento]
    if contas.estado != contas_mod.OK:
        sys.stderr.write(f"\nCompartilhamento: {contas.motivo}.\n")
        return
    if contas.recusadas:
        sys.stderr.write(f"\nCompartilhamento: {contas.motivo}.\n")
    if not contas.emails:
        sys.stderr.write("\nCompartilhamento: a lista de contas está vazia — nenhum "
                         "notebook foi compartilhado.\n")
    elif feitos:
        falhas = sum(c.get("falhas", 0) for c in feitos)
        sys.stderr.write(
            f"\nCompartilhamento: {len(feitos)} notebook(s) com {len(contas.emails)} "
            f"conta(s) como leitora(s)"
            + (f" — {falhas} adição(ões) falharam; rode nlm_conferir.py para tentar "
               f"de novo" if falhas else "") + ".\n")


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
compor_base.py - Monta a BASE COMPOSTA de um concurso previsto que não tem edital
anterior do próprio órgão (concurso inaugural).

O modo `previsto` clássico usa o edital anterior do mesmo concurso como proxy. Num
primeiro concurso esse edital não existe. O que existe é:

  - o que o próprio concurso já publicou (autorização, termo de referência, lei da
    carreira): é o que se sabe de CERTO;
  - editais de REFERÊNCIA — mesma banca, órgãos análogos —, que dizem o que é
    PROVÁVEL por frequência: disciplina presente em 5 de 6 é aposta razoável,
    presente em 1 de 6 não é.

Este script faz só a parte que é conta: agrupa matérias e tópicos entre as
referências, conta em quantas cada um aparece e classifica. Decidir que "Português"
e "Língua Portuguesa" são a mesma disciplina é JUÍZO — fica com o agente, que passa
o mapa em `--equivalencias`; o script lista os pares suspeitos em vez de fundi-los.

Níveis de confiança (por matéria e por tópico):
  certo        veio de `--certos` (documento oficial do próprio concurso / lei)
  provavel     aparece em >= `--limiar` das referências (padrão: metade) E em pelo
               menos 2 delas — o que só um edital traz é o conteúdo DAQUELE órgão
  especulativo o resto — inclusive a matéria que se repete entre as referências
               mas só como ESPECÍFICA de um cargo/especialidade: ela só vale se o
               concurso novo tiver aquela especialidade, e isso só o edital diz
               (`depende_de_especialidade: true`)

Uso:
    python compor_base.py --referencias ref-a.json ref-b.json ... \
        --orgao "Agência X" --sigla ANPD --ano 2027 --banca Cebraspe \
        --cargo "Especialista em Regulação" --cargo-sigla ESPECIALISTA \
        [--certos certos.json] [--equivalencias equivalencias.json] \
        [--limiar 0.5] [--out base-composta.json]

Entradas:
  --referencias    um JSON por edital de referência, no contrato da Etapa 2
                   (`assets/schema-edital.json`) — a saída do `edital-parser`.
  --certos         {"fonte": "...", "materias": [{"nome": "...", "topicos": [...],
                   "fonte": "..."}]} — só o que tem documento oficial por trás.
  --equivalencias  {"<materia_id canônico>": ["<materia_id>", ...]} — escrito pelo
                   agente depois de ler `candidatas_a_equivalencia`.

Saída: um JSON que CUMPRE o contrato da Etapa 2 (passa no `validate_parsed.py`), para
o resto do fluxo rodar sem saber que a base é composta, e que ainda carrega, por
matéria, `confianca`, `frequencia`, `de`, `referencias` e `topicos_detalhe`. Em
`materias[].topicos` entram só tópicos `certo` e `provavel`: é o que o motor de diff
vai comparar com o edital oficial quando ele sair. O especulativo fica em
`topicos_detalhe` e em `materias_especulativas`, à vista, fora do plano de estudo.

`--out` não sobrescreve arquivo diferente sem `--forcar` (que faz `.bak`).
Exit: 0 ok · 2 argumentos/entrada inválidos · 6 `--out` existente preservado.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_editais import normalizar, sao_o_mesmo_tema  # noqa: E402
from materia_id import propor_id, tokens_significativos  # noqa: E402

CERTO, PROVAVEL, ESPECULATIVO = "certo", "provavel", "especulativo"
LIMIAR_TEMA = 0.75          # o mesmo do diff: tópico "igual" entre dois editais
# Frequência só distingue alguma coisa a partir de duas referências. Com a fração
# sozinha, 2 editais e limiar 0,5 davam "provável" para TUDO o que um deles trazia:
# o primeiro ensaio real (ANVISA + ANA, para a ANPD) pôs 65 matérias no plano de
# estudo, entre elas Farmacologia e Hidrologia.
MINIMO_DE_REFERENCIAS = 2
# Candidata a equivalência: nome parecido (Jaccard dos tokens) ou conteúdo parecido
# (fração dos tokens dos tópicos da menor contida na maior).
LIMIAR_NOME, LIMIAR_CONTEUDO, MINIMO_DE_TOKENS = 0.5, 0.5, 4
SUBITEM = "(previsto — base composta)"


def _erro(msg: str) -> None:
    sys.stderr.write(f"ERRO: {msg}\n")
    sys.exit(2)


def carregar_referencia(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        _erro(f"{path}: {e}")
    if not isinstance(d, dict) or not d.get("materias"):
        _erro(f"{path}: sem `materias` — não é saída do edital-parser")
    rid = f"{propor_id(str(d.get('orgao_sigla') or d.get('orgao') or path.stem))}-{d.get('ano', '')}".strip("-")
    return {"id": rid, "orgao": d.get("orgao"), "sigla": d.get("orgao_sigla"),
            "ano": d.get("ano"), "banca": d.get("banca"), "arquivo": path.name,
            "cargos": sorted({c.get("sigla") for c in d.get("cargos_validados", [])
                              if c.get("sigla")}),
            "total_questoes": (d.get("estrutura_prova", {}).get("objetiva", {})
                               .get("total_questoes")),
            "discursiva": (d.get("estrutura_prova", {}).get("discursiva", {})
                           .get("presente")),
            "materias": d["materias"]}


def _canonico(mid: str, equivalencias: dict[str, list[str]]) -> str:
    for canon, outros in equivalencias.items():
        if mid == canon or mid in outros:
            return canon
    return mid


def _nivel(freq: int, total: int, limiar: float) -> str:
    provavel = total and freq >= MINIMO_DE_REFERENCIAS and freq / total >= limiar
    return PROVAVEL if provavel else ESPECULATIVO


def mesma_banca(a: str, b: str) -> bool:
    """`Cebraspe` e `Cebraspe (Centro Brasileiro de Pesquisa em …)` são a mesma banca:
    cada edital-parser escreve o nome de um jeito. Vale quando os tokens do nome mais
    curto estão todos no mais longo."""
    ta, tb = set(tokens_significativos(a or "")), set(tokens_significativos(b or ""))
    if not ta or not tb:
        return False
    menor, maior = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return menor <= maior


def comum_a_todos(materia: dict, referencia: dict) -> bool:
    """A matéria é cobrada de TODOS os cargos daquele edital?

    Frequência só prevê o que é comum. "Microeconomia" aparece em 3 de 4 editais de
    agência — sempre no cargo de especialidade Economia. Contá-la como provável para
    um concurso cujas especialidades ainda não foram divulgadas seria pôr no plano
    de todo mundo o conteúdo de um cargo que talvez nem exista.
    """
    cargos, ids = set(referencia.get("cargos") or []), set(materia.get("cargos_ids") or [])
    if cargos and ids:
        return ids >= cargos
    return materia.get("tipo") != "especificos_cargo"


def agrupar_topicos(por_ref: list[tuple[str, list[str]]]) -> list[dict]:
    """Agrupa tópicos que são o mesmo tema entre referências.

    `por_ref` vem da referência mais RECENTE para a mais antiga: o texto que
    representa o grupo é o da primeira em que ele aparece, ou seja, a redação mais
    nova. Cada grupo conta referências DISTINTAS — tópico repetido dentro do mesmo
    edital não vira frequência 2.
    """
    grupos: list[dict] = []
    for rid, topicos in por_ref:
        for t in topicos:
            n = normalizar(t)
            if not n:
                continue
            for g in grupos:
                if sao_o_mesmo_tema(n, g["_norm"], LIMIAR_TEMA)[0]:
                    if rid not in g["referencias"]:
                        g["referencias"].append(rid)
                    break
            else:
                grupos.append({"texto": t.strip(), "_norm": n, "referencias": [rid]})
    return grupos


def compor(referencias: list[dict], certos: dict, equivalencias: dict[str, list[str]],
           limiar: float, cargo_sigla: str) -> dict:
    total = len(referencias)
    # mais recente primeiro: é a redação que representa cada grupo
    referencias = sorted(referencias, key=lambda r: (r["ano"] or 0), reverse=True)

    grupos: dict[str, dict] = {}
    for r in referencias:
        for m in r["materias"]:
            proprio = m.get("materia_id") or propor_id(m.get("nome", ""))
            mid = _canonico(proprio, equivalencias)
            g = grupos.setdefault(mid, {"nomes": [], "nomes_do_id": [], "tipos": [],
                                        "referencias": [], "comuns": [], "topicos_por_ref": []})
            g["nomes"].append(m.get("nome", mid))
            if proprio == mid:      # o nome de quem dá o id ao grupo, não o mais frequente
                g["nomes_do_id"].append(m.get("nome", mid))
            g["tipos"].append(m.get("tipo", "gerais"))
            if r["id"] not in g["referencias"]:      # referências DISTINTAS
                g["referencias"].append(r["id"])
            if comum_a_todos(m, r) and r["id"] not in g["comuns"]:
                g["comuns"].append(r["id"])
            g["topicos_por_ref"].append((r["id"], m.get("topicos", [])))

    materias, especulativas = [], []
    for mid, g in grupos.items():
        freq, freq_comum = len(g["referencias"]), len(g["comuns"])
        nivel = _nivel(freq_comum, total, limiar)
        depende = nivel == ESPECULATIVO and _nivel(freq, total, limiar) == PROVAVEL
        detalhe = []
        for tg in agrupar_topicos(g["topicos_por_ref"]):
            f = len(tg["referencias"])
            detalhe.append({"texto": tg["texto"], "confianca": _nivel(f, total, limiar),
                            "frequencia": f, "de": total, "referencias": tg["referencias"]})
        detalhe.sort(key=lambda t: -t["frequencia"])
        item = {
            "nome": Counter(g["nomes_do_id"] or g["nomes"]).most_common(1)[0][0],
            "materia_id": mid,
            "tipo": Counter(g["tipos"]).most_common(1)[0][0],
            "subitem_edital": SUBITEM,
            "cargos_ids": [cargo_sigla],
            "confianca": nivel, "frequencia": freq, "de": total,
            "frequencia_comum": freq_comum, "depende_de_especialidade": depende,
            "referencias": g["referencias"],
            "nomes_nas_referencias": sorted(set(g["nomes"])),
            "topicos": [t["texto"] for t in detalhe if t["confianca"] == PROVAVEL],
            "topicos_detalhe": detalhe,
        }
        (materias if nivel == PROVAVEL else especulativas).append(item)

    # O que é certo entra por cima: cria a matéria ou promove a existente.
    avisos = []
    for c in certos.get("materias", []):
        mid = _canonico(c.get("materia_id") or propor_id(c.get("nome", "")), equivalencias)
        fonte = c.get("fonte") or certos.get("fonte") or ""
        if not fonte:
            avisos.append(f"matéria certa '{c.get('nome')}' sem `fonte` — certo sem "
                          f"documento por trás é palpite")
        alvo = next((m for m in materias + especulativas if m["materia_id"] == mid), None)
        if alvo is None:
            alvo = {"nome": c.get("nome", mid), "materia_id": mid,
                    "tipo": c.get("tipo", "especificos_comuns"), "subitem_edital": SUBITEM,
                    "cargos_ids": [cargo_sigla], "frequencia": 0, "de": total,
                    "frequencia_comum": 0, "depende_de_especialidade": False,
                    "referencias": [], "nomes_nas_referencias": [],
                    "topicos": [], "topicos_detalhe": []}
            materias.append(alvo)
        elif alvo in especulativas:
            especulativas.remove(alvo)
            materias.append(alvo)
        # quem tem documento oficial por trás dá o nome — e a redação do tópico, abaixo
        alvo["nome"] = c.get("nome") or alvo["nome"]
        alvo["confianca"] = CERTO
        alvo["depende_de_especialidade"] = False
        alvo["fonte_certa"] = fonte
        for t in c.get("topicos", []):
            n = normalizar(t)
            igual = next((d for d in alvo["topicos_detalhe"]
                          if sao_o_mesmo_tema(n, normalizar(d["texto"]), LIMIAR_TEMA)[0]), None)
            if igual:
                igual.setdefault("texto_nas_referencias", igual["texto"])
                igual["texto"] = t.strip()
                igual["confianca"] = CERTO
                igual["fonte_certa"] = fonte
            else:
                alvo["topicos_detalhe"].insert(0, {
                    "texto": t.strip(), "confianca": CERTO, "frequencia": 0, "de": total,
                    "referencias": [], "fonte_certa": fonte})
        alvo["topicos"] = [d["texto"] for d in alvo["topicos_detalhe"]
                           if d["confianca"] in (CERTO, PROVAVEL)]

    # matéria sem nenhum tópico certo/provável não cumpre o contrato (minItems 1) e
    # não tem o que estudar: desce para o especulativo, com aviso
    for m in list(materias):
        if not m["topicos"]:
            materias.remove(m)
            especulativas.append(m)
            avisos.append(f"'{m['nome']}' é {m['confianca']} como matéria, mas nenhum "
                          f"tópico dela se repete entre as referências — ficou fora "
                          f"do plano (está em materias_especulativas)")
    ordem = {CERTO: 0, PROVAVEL: 1, ESPECULATIVO: 2}
    materias.sort(key=lambda m: (ordem[m["confianca"]], -m["frequencia"], m["nome"]))
    especulativas.sort(key=lambda m: (not m["depende_de_especialidade"],
                                      -m["frequencia"], m["nome"]))
    return {"materias": materias, "especulativas": especulativas, "avisos": avisos}


def _tokens_do_conteudo(m: dict) -> set:
    """Tokens dos tópicos, sem os números de item ("1", "2.3") que todo edital tem."""
    toks = set()
    for t in m["topicos_detalhe"]:
        toks.update(x for x in tokens_significativos(t["texto"]) if not x.isdigit())
    return toks


def candidatas_a_equivalencia(todas: list[dict]) -> list[dict]:
    """Pares de matérias que PODEM ser a mesma disciplina e não foram fundidos.

    O script não funde por conta própria — decidir é juízo do agente, que responde
    em `--equivalencias`. Dois filtros, ambos saídos do primeiro ensaio real, em que
    a comparação de nomes letra a letra propôs "Hidrologia ~ Toxicologia" e
    "Língua Portuguesa ~ Língua Inglesa":

      - **só entre editais diferentes.** Duas matérias que o MESMO edital lista
        separadas são distintas por desenho do próprio edital;
      - **por palavra inteira**, no nome (`motivo: nome`) ou no conteúdo
        (`motivo: conteudo` — "Informática" num edital e "Noções de TI" no outro não
        têm palavra em comum no nome, e têm nos tópicos).
    """
    nomes = [set(tokens_significativos(m["nome"])) for m in todas]
    conteudos = [_tokens_do_conteudo(m) for m in todas]
    pares = []
    for i, a in enumerate(todas):
        for j in range(i + 1, len(todas)):
            b = todas[j]
            if set(a["referencias"]) & set(b["referencias"]):
                continue
            uniao = nomes[i] | nomes[j]
            nome = len(nomes[i] & nomes[j]) / len(uniao) if uniao else 0.0
            menor = min(len(conteudos[i]), len(conteudos[j]))
            conteudo = (len(conteudos[i] & conteudos[j]) / menor
                        if menor >= MINIMO_DE_TOKENS else 0.0)
            if nome >= LIMIAR_NOME or conteudo >= LIMIAR_CONTEUDO:
                pares.append({"a": a["materia_id"], "b": b["materia_id"],
                              "nomes": [a["nome"], b["nome"]],
                              "motivo": "nome" if nome >= LIMIAR_NOME else "conteudo",
                              "nome": round(nome, 2), "conteudo": round(conteudo, 2)})
    return sorted(pares, key=lambda p: -max(p["nome"], p["conteudo"]))


def estimar_estrutura(referencias: list[dict]) -> dict:
    """Estrutura da prova é ESTIMATIVA das referências, e sai marcada como tal."""
    totais = [r["total_questoes"] for r in referencias if isinstance(r["total_questoes"], int)]
    disc = [r["discursiva"] for r in referencias if isinstance(r["discursiva"], bool)]
    moda, n = Counter(totais).most_common(1)[0] if totais else (0, 0)
    est = {"objetiva": {"total_questoes": moda, "duracao_horas": None},
           "estimada": True,
           "base_da_estimativa": (f"{n} de {len(referencias)} referências com {moda} questões"
                                  if totais else "nenhuma referência informa o total")}
    if disc:
        est["discursiva"] = {"presente": Counter(disc).most_common(1)[0][0]}
    return est


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--referencias", type=Path, nargs="+", required=True)
    ap.add_argument("--certos", type=Path)
    ap.add_argument("--equivalencias", type=Path)
    ap.add_argument("--limiar", type=float, default=0.5,
                    help="fração mínima das referências para 'provavel' (padrão 0.5)")
    ap.add_argument("--orgao", required=True)
    ap.add_argument("--sigla", required=True)
    ap.add_argument("--ano", type=int, required=True, help="ano esperado do concurso")
    ap.add_argument("--banca", required=True)
    ap.add_argument("--cargo", required=True)
    ap.add_argument("--cargo-sigla", required=True, help="UPPERCASE, nomeia a pasta do cargo")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--forcar", action="store_true")
    args = ap.parse_args()

    if not 0 < args.limiar <= 1:
        _erro("--limiar tem de estar em (0, 1]")
    if len(args.referencias) < 2:
        _erro("base composta precisa de pelo menos 2 referências: com uma só, "
              "frequência não distingue nada — use o modo previsto clássico (--edital)")
    referencias = [carregar_referencia(p) for p in args.referencias]
    ids = [r["id"] for r in referencias]
    if len(set(ids)) != len(ids):
        _erro(f"referências repetidas (mesmo órgão e ano): {ids}")

    def _json(p, padrao):
        if not p:
            return padrao
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            _erro(f"{p}: {e}")
    certos = _json(args.certos, {})
    equivalencias = _json(args.equivalencias, {})

    r = compor(referencias, certos, equivalencias, args.limiar, args.cargo_sigla)
    avisos = r["avisos"]
    outras_bancas = sorted({str(x["banca"]) for x in referencias
                            if not mesma_banca(str(x["banca"] or ""), args.banca)})
    if outras_bancas:
        avisos.append(f"referências de outra banca ({', '.join(outras_bancas)}): servem "
                      f"para o CONTEÚDO, não para o estilo de prova da {args.banca}")
    if not r["materias"]:
        avisos.append("nenhuma matéria certa ou provável: as referências não têm "
                      "disciplina em comum — confira --equivalencias")

    contagem = Counter(m["confianca"] for m in r["materias"])
    saida = {
        "orgao": args.orgao, "orgao_sigla": args.sigla, "ano": args.ano, "banca": args.banca,
        "modo": "previsto", "base_previsao": "composta",
        "data_geracao": date.today().isoformat(),
        "datas_chave": None,
        "cargos_validados": [{"nome_completo": args.cargo, "sigla": args.cargo_sigla}],
        "estrutura_prova": estimar_estrutura(referencias),
        "limiar_provavel": args.limiar,
        "referencias": [{k: v for k, v in x.items() if k != "materias"} for x in referencias],
        "fonte_dos_certos": certos.get("fonte"),
        "materias": r["materias"],
        "materias_especulativas": r["especulativas"],
        "candidatas_a_equivalencia": candidatas_a_equivalencia(r["materias"] + r["especulativas"]),
        "resumo": {"referencias": len(referencias),
                   "materias_certas": contagem[CERTO], "materias_provaveis": contagem[PROVAVEL],
                   "materias_especulativas": len(r["especulativas"]),
                   "das_quais_dependem_de_especialidade": sum(
                       m["depende_de_especialidade"] for m in r["especulativas"]),
                   "topicos_no_plano": sum(len(m["topicos"]) for m in r["materias"])},
        "warnings": avisos, "errors": [],
    }
    texto = json.dumps(saida, indent=2, ensure_ascii=False) + "\n"

    if args.out:
        if args.out.exists():
            atual = args.out.read_text(encoding="utf-8", errors="replace")
            if atual != texto and not args.forcar:
                sys.stderr.write(
                    f"PRESERVADO: {args.out} existe e difere do que seria gravado "
                    f"(pode ter ajuste seu). Use --forcar para substituir (faz .bak).\n")
                print(json.dumps({"gravado": None, "preservado": str(args.out),
                                  "resumo": saida["resumo"]}, ensure_ascii=False))
                sys.exit(6)
            if atual != texto:
                bak = args.out.with_name(args.out.name + ".bak")
                n = 2
                while bak.exists():
                    bak = args.out.with_name(f"{args.out.name}.{n}.bak")
                    n += 1
                bak.write_text(atual, encoding="utf-8")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(texto, encoding="utf-8")
        sys.stderr.write(f"OK: base composta em {args.out}\n")
        print(json.dumps({"gravado": str(args.out), "resumo": saida["resumo"],
                          "warnings": avisos}, ensure_ascii=False))
    else:
        print(texto, end="")
    sys.exit(0)


if __name__ == "__main__":
    main()

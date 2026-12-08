#!/usr/bin/env python3
"""corrigir_simulado.py — a correção do simulado de UMA pessoa, pela regra da banca.

Dois comandos, os dois em simulação por padrão (`--aplicar` grava):

    transcrever   as respostas que a pessoa mandou por mensagem → as linhas `NN::` da folha
    corrigir      a folha → `resultado.md` e `resultado.json`, na pasta do simulado

A transcrição aceita "1A 2B 3C", "1-a, 2) b", uma resposta por linha ("01. C") ou a
sequência das letras na ordem ("ABDCE…", com `-` para a que ficou em branco). O que não é
uma das letras do simulado nem um branco declarado (`-`, "branco", "em branco") não é
transcrito: a transcrição inteira é recusada, com o trecho, e a pergunta volta para a
pessoa — nunca um palpite. Resposta já escrita na folha e diferente é CONFLITO (`--forcar`
troca, com backup fora do vault).

A correção lê a resposta de cada questão na folha, a resposta certa no banco (pelo id que o
`simulado.json` guarda: o gabarito nunca esteve na pasta da pessoa) e a regra de correção do
cargo no `.meta.json` (`estrutura_prova_por_cargo[CARGO].correcao`, gravada pela
concurso-prep com o `correcao_prova.py`). Sem a regra, recusa: a penalidade por erro e os
mínimos são da banca, nunca presumidos. Linha da folha que não é letra nem branco é
pendência, e com pendência nada é gravado.

O resultado traz a nota por bloco, por matéria e no total; cada mínimo do edital, com o
exigido e o obtido; se a pessoa passaria (indicativo no simulado parcial ou incompleto, que
não cobre a prova inteira); o acerto por tópico do mapa; e, para cada erro ou branco, a
resposta certa, o link para o tópico e uma linha `causa-NN::` (conteudo, interpretacao,
distracao ou tempo) que a pessoa preenche. Resultado já gravado não é refeito: `--forcar`
refaz, com backup, e leva as causas já escritas das questões que continuam erradas.

A questão anulada no banco depois da montagem, ou sem resposta no banco, sai da conta
(nem no que a pessoa fez, nem no máximo) e o resultado avisa.

Saída: JSON no stdout. Código 0 = feito (ou simulado); 1 = o gravado não é o previsto;
2 = recusado, nada gravado.

Uso:
    python corrigir_simulado.py transcrever --concurso-dir <C> --cargo <CARGO> --pessoa <P>
        --simulado SIM-NN (--respostas "<texto>" | --respostas-de <arquivo|->)
        [--feito-em AAAA-MM-DD] [--tempo MINUTOS] [--aplicar] [--forcar] [--backup-dir D]
    python corrigir_simulado.py corrigir --concurso-dir <C> --cargo <CARGO> --pessoa <P>
        --simulado SIM-NN [--data AAAA-MM-DD] [--aplicar] [--forcar] [--backup-dir D]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from montar_simulado import (                                   # noqa: E402
    ARQ_FOLHA, ARQ_SIMULADO, PASTA_SIMULADOS, RE_SIM, TAG_AREA, TAG_ESTUDO, _faixa, _fmt_tempo,
)
from simula_comum import (                                      # noqa: E402
    SAIDA_DIVERGIU, SAIDA_OK, SAIDA_RECUSADO, ErroPlaneja, ErroSimula, backup_dir_padrao,
    bancos, caminho_legivel, conteudo, gravar_atomico, guardar_backup, ler_meta, partes,
    recusa_do_backup_dir, rel, tags_da_vizinhanca,
)
from planeja_comum import (                                     # noqa: E402  (planeja)
    RE_SLUG, nome_do_cargo, pasta_da_inscricao, sem_acento, substituido_por, tags_do_frontmatter,
)

ARQ_RESULTADO_MD, ARQ_RESULTADO_JSON = "resultado.md", "resultado.json"
TIPO_RESULTADO = "simulado-resultado"
CAUSAS = ("conteudo", "interpretacao", "distracao", "tempo")
RE_RESPOSTA = re.compile(r"^(\d{1,3})::[ \t]*(.*?)[ \t]*$")
RE_CAMPO = re.compile(r"^(data|tempo_gasto_minutos)::[ \t]*(.*?)[ \t]*$")
RE_CAUSA = re.compile(r"^causa-(\d{1,3})::[ \t]*(.*?)[ \t]*$", re.M)
BRANCOS = {"-", "–", "—", "BRANCO", "EM BRANCO"}
SINAL_BRANCO = "-"
RE_PAR = re.compile(
    r"(?<!\d)(\d{1,3})\s*(?:[.):=–—-]\s*)?"
    r"(em\s+branco|branco|[A-Za-z](?![A-Za-z])|[-–—](?=[\s,;]|$))", re.I)
RE_SEQUENCIA = re.compile(r"^[A-Za-z\-–—._]+$")


# --------------------------------------------------------------------------- #
# valores
# --------------------------------------------------------------------------- #
def _limpo(bruto: str) -> str:
    v = unicodedata.normalize("NFKC", bruto or "").strip().strip("*`_[]").strip()
    v = re.sub(r"^\((.*)\)$", r"\1", v).strip()
    return re.sub(r"\s+", " ", v.rstrip(".)")).upper()


def ler_resposta(bruto: str, letras: list[str]) -> tuple[str | None, str]:
    """(letra, ou None para branco; problema). Nunca adivinha: o que não é letra do
    simulado nem branco é problema."""
    v = _limpo(bruto)
    if v == "" or v in BRANCOS:
        return None, ""
    if v in letras:
        return v, ""
    return None, (f"{bruto.strip()!r} não é uma das letras ({', '.join(letras)}) nem branco "
                  f"({SINAL_BRANCO})")


def minutos_de(bruto: str) -> int | None:
    s = re.sub(r"\s+", "", (bruto or "").lower())
    if not s:
        return None
    m = re.fullmatch(r"(\d+)(?:min|m)?", s)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"(\d+)h(?:(\d{1,2})(?:min|m)?)?", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    raise ValueError(f"tempo {bruto!r}: escreva em minutos (250) ou horas (4h10)")


def data_de(bruto: str, ano: int) -> str | None:
    s = (bruto or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        pass
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", s)
    if m:
        try:
            return date(int(m.group(3) or ano), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            pass
    raise ValueError(f"data {bruto!r}: escreva AAAA-MM-DD ou DD/MM/AAAA")


def _num(x: float | None) -> str:
    if x is None:
        return "—"
    return (f"{x:.2f}".rstrip("0").rstrip(".") if x != int(x) else str(int(x))).replace(".", ",")


def letras_do_simulado(dados: dict, por_id: dict) -> list[str]:
    letras = sorted({k for q in dados.get("questoes") or []
                     for k in ((por_id.get(q.get("id")) or {}).get("q") or {}).get("alternativas") or {}})
    return letras or list("ABCDE")


# --------------------------------------------------------------------------- #
# onde estão as coisas
# --------------------------------------------------------------------------- #
def localizar(concurso_dir: Path, cargo: str, pessoa: str, sim_id: str) -> dict:
    meta = ler_meta(concurso_dir)
    if not meta:
        raise ErroSimula("meta_ilegivel", f"{concurso_dir.name}/.meta.json ausente ou ilegível")
    viva = substituido_por(concurso_dir)
    if viva:
        raise ErroSimula("versao_substituida", f"{concurso_dir.name} foi substituído por {viva}: a "
                                               "versão anterior não muda depois da reconciliação")
    for rotulo, valor in (("--cargo", cargo), ("--pessoa", pessoa)):
        if not RE_SLUG.match(valor or ""):
            raise ErroSimula("nome_invalido", f"{rotulo} {valor!r}: nome de pasta em UPPERCASE")
    if not RE_SIM.match(sim_id or ""):
        raise ErroSimula("simulado_invalido", f"--simulado {sim_id!r}: use SIM-NN")
    pessoa_dir = pasta_da_inscricao(concurso_dir, cargo, pessoa)
    sim_dir = pessoa_dir / PASTA_SIMULADOS / sim_id
    if not (sim_dir / ARQ_SIMULADO).is_file():
        pasta = pessoa_dir / PASTA_SIMULADOS
        existem = sorted(d.name for d in pasta.iterdir() if RE_SIM.match(d.name)) if pasta.is_dir() else []
        raise ErroSimula("simulado_desconhecido", f"{rel(sim_dir, concurso_dir)} não existe "
                                                  f"(simulados: {', '.join(existem) or 'nenhum'})")
    try:
        dados = json.loads((sim_dir / ARQ_SIMULADO).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErroSimula("simulado_ilegivel", f"{ARQ_SIMULADO}: {e}") from e
    if not isinstance(dados, dict) or not dados.get("questoes"):
        raise ErroSimula("simulado_ilegivel", f"{ARQ_SIMULADO} sem questões")
    if not (sim_dir / ARQ_FOLHA).is_file():
        raise ErroSimula("folha_ausente", f"{rel(sim_dir / ARQ_FOLHA, concurso_dir)} não existe")
    por_id = {}
    for arq, b in bancos(concurso_dir):
        for q in b.get("questoes") or []:
            por_id[q.get("id")] = {"q": q, "banco": arq.stem, "prova": b.get("prova") or {}}
    return {"concurso_dir": concurso_dir, "meta": meta, "cargo": cargo, "pessoa": pessoa,
            "pessoa_dir": pessoa_dir, "sim_dir": sim_dir, "id": sim_id, "dados": dados,
            "folha": sim_dir / ARQ_FOLHA, "por_id": por_id,
            "letras": letras_do_simulado(dados, por_id)}


# --------------------------------------------------------------------------- #
# a folha
# --------------------------------------------------------------------------- #
def ler_folha(texto: str, n_total: int, letras: list[str], ano: int) -> dict:
    """Respostas (`n` → letra ou None), data e tempo, e o que não dá para corrigir."""
    _, corpo = partes(texto)
    vistas: dict[int, str] = {}
    pendencias, avisos = [], []
    feito_em = tempo = None
    for linha in corpo.splitlines():
        m = RE_CAMPO.match(linha)
        if m:
            try:
                if m.group(1) == "data":
                    feito_em = data_de(m.group(2), ano)
                else:
                    tempo = minutos_de(m.group(2))
            except ValueError as e:
                avisos.append(str(e))
            continue
        m = RE_RESPOSTA.match(linha)
        if not m:
            continue
        n, bruto = int(m.group(1)), m.group(2)
        if not 1 <= n <= n_total:
            pendencias.append({"questao": n, "problema": f"a folha tem a questão {n}, e o simulado vai "
                                                          f"de 1 a {n_total}"})
            continue
        if n in vistas and _limpo(vistas[n]) != _limpo(bruto):
            pendencias.append({"questao": n, "problema": f"duas linhas para a questão {n}: "
                                                          f"{vistas[n]!r} e {bruto!r}"})
        vistas.setdefault(n, bruto)
    respostas: dict[int, str | None] = {}
    for n in range(1, n_total + 1):
        if n not in vistas:
            pendencias.append({"questao": n, "problema": f"a linha {n}:: não está na folha"})
            continue
        letra, problema = ler_resposta(vistas[n], letras)
        if problema:
            pendencias.append({"questao": n, "problema": problema})
        respostas[n] = letra
    return {"respostas": respostas, "feito_em": feito_em, "tempo_gasto_minutos": tempo,
            "pendencias": sorted(pendencias, key=lambda p: p["questao"]), "avisos": avisos}


def interpretar_mensagem(texto: str, n_total: int, letras: list[str]) -> dict:
    """As respostas de uma mensagem: `n` → letra ou None (branco declarado). Recusa
    (ErroSimula) o que não entende, com o trecho."""
    pares = list(RE_PAR.finditer(texto or ""))
    respostas: dict[int, str | None] = {}
    problemas: list[str] = []
    if pares:
        resto = RE_PAR.sub(" ", texto)
        sobra = [t for t in re.split(r"[\s,;/|]+", resto) if re.search(r"\w", t)]
        if sobra:
            problemas.append("trechos que não são resposta: " + ", ".join(repr(t) for t in sobra[:8]))
        for m in pares:
            n, bruto = int(m.group(1)), m.group(2)
            letra, problema = ler_resposta(bruto, letras)
            if problema:
                problemas.append(f"questão {n}: {problema}")
                continue
            if not 1 <= n <= n_total:
                problemas.append(f"questão {n}: o simulado vai de 1 a {n_total}")
                continue
            if n in respostas and respostas[n] != letra:
                problemas.append(f"questão {n} aparece duas vezes, com respostas diferentes")
            respostas[n] = letra
    else:
        seq = re.sub(r"[\s,;/|]+", "", texto or "")
        if not seq or not RE_SEQUENCIA.match(seq):
            raise ErroSimula("respostas_ilegiveis", "nem pares número-letra (\"1A 2B\") nem a sequência "
                                                    "das letras na ordem (\"ABDC-E\")")
        if len(seq) != n_total:
            raise ErroSimula("respostas_ilegiveis", f"a sequência tem {len(seq)} respostas e o simulado "
                                                    f"tem {n_total} questões")
        for n, ch in enumerate(seq, 1):
            letra, problema = ler_resposta("-" if ch in "._" else ch, letras)
            if problema:
                problemas.append(f"posição {n}: {problema}")
            respostas[n] = letra
    if problemas:
        raise ErroSimula("respostas_ilegiveis", "; ".join(problemas))
    return {"respostas": respostas,
            "nao_informadas": [n for n in range(1, n_total + 1) if n not in respostas]}


def planejar_transcricao(texto: str, respostas: dict[int, str | None], letras: list[str],
                         forcar: bool, feito_em: str | None = None,
                         tempo: int | None = None) -> tuple[str, list[dict]]:
    """(texto novo da folha, operações). Não grava."""
    frente, corpo = partes(texto)
    linhas = corpo.split("\n")
    pos: dict[int, int] = {}
    campos: dict[str, int] = {}
    for i, linha in enumerate(linhas):
        m = RE_RESPOSTA.match(linha)
        if m:
            pos.setdefault(int(m.group(1)), i)
        m = RE_CAMPO.match(linha)
        if m:
            campos.setdefault(m.group(1), i)
    faltam = sorted(n for n in respostas if n not in pos)
    if faltam:
        raise ErroSimula("folha_alterada", f"a folha não tem a linha das questões {faltam}")
    ops: list[dict] = []

    def decidir(alvo: str, atual: str, novo: str, igual: bool) -> str:
        if not atual.strip():
            status = "A-FAZER"
        elif igual:
            status = "IGUAL"
        else:
            status = "A-FAZER" if forcar else "CONFLITO"
        ops.append({"alvo": alvo, "status": status, "atual": atual, "novo": novo,
                    "troca_resposta": bool(atual.strip()) and status == "A-FAZER" and not igual})
        return status

    for n in sorted(respostas):
        i = pos[n]
        m = RE_RESPOSTA.match(linhas[i])
        atual, novo = m.group(2), respostas[n] or SINAL_BRANCO
        atual_letra, problema = ler_resposta(atual, letras)
        igual = not problema and atual_letra == respostas[n] and bool(atual.strip())
        if decidir(str(n), atual, novo, igual) == "A-FAZER":
            linhas[i] = f"{linhas[i].split('::', 1)[0]}:: {novo}"
    for chave, valor in (("data", feito_em), ("tempo_gasto_minutos", tempo)):
        if valor is None:
            continue
        if chave not in campos:
            raise ErroSimula("folha_alterada", f"a folha não tem a linha {chave}::")
        i = campos[chave]
        atual = RE_CAMPO.match(linhas[i]).group(2)
        if decidir(chave, atual, str(valor), atual.strip() == str(valor)) == "A-FAZER":
            linhas[i] = f"{chave}:: {valor}"
    novo_texto = frente + "\n".join(linhas)
    if frente and any(op["status"] == "A-FAZER" and op["atual"] != op["novo"] for op in ops):
        agora = datetime.now().strftime("%Y-%m-%d %H:%M")
        novo_texto = re.sub(r"^data_atualizacao:.*$", f"data_atualizacao: {agora}", novo_texto,
                            count=1, flags=re.M)
    return novo_texto, ops


# --------------------------------------------------------------------------- #
# a correção (sem escrever nada)
# --------------------------------------------------------------------------- #
def regra_do_cargo(meta: dict, cargo: str) -> tuple[dict, dict]:
    matriz = conteudo.matriz_do_cargo(meta, cargo)
    if matriz is None:
        raise ErroSimula("sem_matriz", f"o cargo {cargo} não tem matriz da prova no .meta.json "
                                       "(concurso-prep: matriz_prova.py)")
    regra = ((meta.get("estrutura_prova_por_cargo") or {}).get(cargo) or {}).get("correcao")
    if not isinstance(regra, dict) or not regra.get("tipo"):
        raise ErroSimula("sem_regra", f"o cargo {cargo} não tem regra de correção no .meta.json: a "
                                      "penalidade por erro e os mínimos são da banca, nunca "
                                      "presumidos (concurso-prep: correcao_prova.py)")
    return matriz, regra


def _somar(linhas: list[dict]) -> dict:
    conta = [l for l in linhas if l["conta"]]
    pontos = sum(l["pontos"] for l in conta)
    maximo = sum(l["valor"] for l in conta)
    return {"questoes": len(linhas),
            "acertos": sum(1 for l in conta if l["situacao"] == "acerto"),
            "erros": sum(1 for l in conta if l["situacao"] == "erro"),
            "brancos": sum(1 for l in conta if l["situacao"] == "branco"),
            "fora_da_conta": len(linhas) - len(conta),
            "pontos": round(pontos, 2), "maximo": round(maximo, 2),
            "percentual": round(100 * pontos / maximo, 1) if maximo else None}


def _texto_minimo(m: dict, nome: str) -> str:
    """`nome` é None no total."""
    if "percentual" in m:
        return (f"pelo menos {_num(m['percentual'])}% "
                + (f"dos pontos de {nome}" if nome else "do total de pontos"))
    return f"mais de {_num(m['maior_que_pontos'])} ponto(s) " + (f"em {nome}" if nome else "no total")


def avaliar_minimos(regra: dict, total: dict, blocos: dict[str, dict], materias: dict[str, dict],
                    nomes: dict[str, str]) -> list[dict]:
    out = []
    for m in regra.get("minimos") or []:
        esc = m.get("escopo")
        if esc == "total":
            alvos = [("total", None, total)]
        elif esc == "cada_bloco":
            alvos = [(b, b, s) for b, s in blocos.items()]
        elif esc == "cada_materia":
            alvos = [(mid, nomes.get(mid, mid), s) for mid, s in materias.items()]
        elif esc == "bloco":
            alvos = [(m.get("alvo"), m.get("alvo"), blocos.get(m.get("alvo")))]
        else:
            alvos = [(m.get("alvo"), nomes.get(m.get("alvo"), m.get("alvo")), materias.get(m.get("alvo")))]
        for alvo, nome, soma in alvos:
            item = {"escopo": esc, "alvo": alvo, "regra": _texto_minimo(m, nome)}
            if soma is None:
                out.append(dict(item, exigido=None, obtido=None, passou=None,
                                motivo="fora deste simulado"))
                continue
            if "percentual" in m:
                exigido = round(soma["maximo"] * float(m["percentual"]) / 100, 2)
                passou = soma["pontos"] >= exigido - 1e-9
            else:
                exigido = float(m["maior_que_pontos"])
                passou = soma["pontos"] > exigido + 1e-9
            out.append(dict(item, exigido=exigido, obtido=soma["pontos"], passou=passou))
    return out


def _cabecalhos(concurso_dir: Path, mapa_rel: str, cache: dict) -> dict[str, str]:
    if mapa_rel not in cache:
        md = concurso_dir / mapa_rel
        try:
            cache[mapa_rel] = {t["id"]: t["cabecalho"] for t in conteudo.topicos_do_mapa(md)} \
                if md.is_file() else {}
        except (OSError, ValueError, KeyError):
            cache[mapa_rel] = {}
    return cache[mapa_rel]


def corrigir(loc: dict) -> dict:
    """O resultado inteiro, ainda sem gravar. Recusa (ErroSimula) folha com pendência."""
    c, meta, dados = loc["concurso_dir"], loc["meta"], loc["dados"]
    matriz, regra = regra_do_cargo(meta, loc["cargo"])
    questoes = dados["questoes"]
    ano = int(str(dados.get("criado_em") or date.today().isoformat())[:4])
    folha = ler_folha(loc["folha"].read_text(encoding="utf-8"), len(questoes), loc["letras"], ano)
    pendencias = list(folha["pendencias"])
    por_mid = {x["materia_id"]: x for x in matriz["materias"] if x.get("materia_id")}
    for q in questoes:
        if q.get("id") not in loc["por_id"]:
            pendencias.append({"questao": q.get("n"), "problema": f"{q.get('id')} não está mais no banco"})
        elif q.get("materia_id") not in por_mid:
            pendencias.append({"questao": q.get("n"), "problema": f"a matéria {q.get('materia_id')} não "
                                                                  "está na matriz do cargo"})
    if pendencias:
        raise ErroSimula("folha_pendente", f"{len(pendencias)} pendência(s): corrija a folha (ou o "
                                           "banco) e rode de novo", pendencias=pendencias)
    if all(r is None for r in folha["respostas"].values()):
        raise ErroSimula("folha_vazia", "nenhuma resposta na folha: o simulado ainda não foi feito, "
                                        "ou as respostas não foram transcritas")

    pen = float(regra.get("penalidade_por_erro") or 0)
    avisos = list(folha["avisos"])
    cache_mapas: dict = {}
    linhas = []
    for q in questoes:
        ent = loc["por_id"][q["id"]]
        b, x = ent["q"], por_mid[q["materia_id"]]
        valor = float(x.get("valor_questao") or 0)
        resp = folha["respostas"][q["n"]]
        gab = b.get("gabarito")
        if q.get("sha256") and b.get("sha256") and q["sha256"] != b["sha256"]:
            avisos.append(f"questão {q['n']}: o texto de {q['id']} mudou no banco desde a montagem "
                          "(reextração); a resposta certa é a do gabarito para o mesmo número")
        if b.get("anulada"):
            situacao, pontos, conta = "anulada", 0.0, False
            avisos.append(f"questão {q['n']}: {q['id']} foi anulada pela banca — fora da conta")
        elif not gab:
            situacao, pontos, conta = "sem_gabarito", 0.0, False
            avisos.append(f"questão {q['n']}: {q['id']} não tem resposta no banco — fora da conta")
        elif resp is None:
            situacao, pontos, conta = "branco", 0.0, True
        elif resp == gab:
            situacao, pontos, conta = "acerto", valor, True
        else:
            situacao, pontos, conta = "erro", -pen * valor, True
        top = b.get("topico") or {}
        cab = _cabecalhos(c, top["mapa"], cache_mapas).get(top.get("topico_id")) \
            if top.get("mapa") and top.get("topico_id") else None
        linhas.append({"n": q["n"], "id": q["id"], "materia_id": q["materia_id"],
                       "bloco": x.get("bloco"), "valor": valor, "resposta": resp, "gabarito": gab,
                       "situacao": situacao, "pontos": round(pontos, 4), "conta": conta,
                       "numero": b.get("numero"), "banco": ent["banco"],
                       "prova_arquivo": ent["prova"].get("arquivo"),
                       "topico_id": top.get("topico_id"), "topico_titulo": top.get("titulo"),
                       "topico_numero": top.get("numero"), "mapa": top.get("mapa"), "cabecalho": cab})

    nomes = {mid: x.get("nome") or mid for mid, x in por_mid.items()}
    ordem = [x["materia_id"] for x in matriz["materias"] if x.get("materia_id")]
    presentes = [mid for mid in ordem if any(l["materia_id"] == mid for l in linhas)]
    materias = {mid: _somar([l for l in linhas if l["materia_id"] == mid]) for mid in presentes}
    blocos: dict[str, dict] = {}
    for mid in presentes:
        b = por_mid[mid].get("bloco")
        if b and b not in blocos:
            blocos[b] = _somar([l for l in linhas if l["bloco"] == b])
    total = _somar(linhas)
    minimos = avaliar_minimos(regra, total, blocos, materias, nomes)
    avaliados = [m for m in minimos if m["passou"] is not None]
    indicativo = dados.get("escopo") != "completo" or bool(dados.get("incompleto"))

    topicos: dict[tuple, dict] = {}
    for l in linhas:
        if not l["conta"]:
            continue
        chave = (l["materia_id"], l["topico_id"])
        t = topicos.setdefault(chave, {"materia_id": l["materia_id"], "materia": nomes[l["materia_id"]],
                                       "topico_id": l["topico_id"], "titulo": l["topico_titulo"],
                                       "numero": l["topico_numero"], "mapa": l["mapa"],
                                       "cabecalho": l["cabecalho"], "questoes": 0, "acertos": 0,
                                       "erros": 0, "brancos": 0})
        t["questoes"] += 1
        t[{"acerto": "acertos", "erro": "erros", "branco": "brancos"}[l["situacao"]]] += 1
    lista_topicos = sorted(topicos.values(), key=lambda t: (
        ordem.index(t["materia_id"]), -(t["erros"] + t["brancos"]), t["numero"] or 999))

    return {"loc": loc, "regra": regra, "linhas": linhas, "total": total, "blocos": blocos,
            "materias": materias, "nomes": nomes, "minimos": minimos,
            "passaria": all(m["passou"] for m in avaliados) if avaliados else None,
            "indicativo": indicativo, "topicos": lista_topicos,
            "feito_em": folha["feito_em"], "tempo_gasto_minutos": folha["tempo_gasto_minutos"],
            "avisos": avisos}


# --------------------------------------------------------------------------- #
# causas
# --------------------------------------------------------------------------- #
def ler_causas(texto: str) -> dict:
    """As causas que a pessoa escreveu no resultado: `causas` (`n` → causa canônica), o
    texto como ela escreveu (`escritas`, inclusive o que não é uma das quatro) e as
    `pendencias` (o que não é uma das quatro: nunca chute)."""
    causas, escritas, pendencias = {}, {}, []
    for m in RE_CAUSA.finditer(texto or ""):
        bruto = m.group(2).strip()
        if not bruto:
            continue
        n = int(m.group(1))
        escritas[n] = bruto
        v = sem_acento(bruto).lower()
        if v in CAUSAS:
            causas[n] = v
        else:
            pendencias.append({"questao": n, "problema": f"{bruto!r} não é uma das causas "
                                                         f"({', '.join(CAUSAS)})"})
    return {"causas": causas, "escritas": escritas, "pendencias": pendencias}


# --------------------------------------------------------------------------- #
# o que vai para o vault
# --------------------------------------------------------------------------- #
def _link_topico(r: dict, l: dict, rotulo: str) -> str:
    c = r["loc"]["concurso_dir"]
    if not l.get("mapa") or not (c / l["mapa"]).is_file():
        return rotulo
    return conteudo.wikilink(c / l["mapa"], c, rotulo, l.get("cabecalho") or "")


def _tags(loc: dict) -> list[str]:
    frente, _ = partes(loc["folha"].read_text(encoding="utf-8"))
    tags = tags_do_frontmatter(frente)
    return tags or [TAG_AREA] + tags_da_vizinhanca(loc["concurso_dir"] / loc["cargo"]) + [TAG_ESTUDO]


def _sim_nao(v: bool | None) -> str:
    return "—" if v is None else ("sim" if v else "não")


def resultado_md(r: dict, hoje: date, causas_antes: dict[int, str]) -> str:
    loc, t = r["loc"], r["total"]
    c, dados = loc["concurso_dir"], loc["dados"]
    frente = ["---", f"tipo: {TIPO_RESULTADO}", "status: concluido", f"simulado: {loc['id']}",
              f"pessoa: {loc['pessoa']}", f"concurso: {c.name}", f"cargo: {loc['cargo']}",
              f"escopo: {dados.get('escopo')}", f"feito_em: {r['feito_em'] or 'null'}",
              f"corrigido_em: {hoje.isoformat()}", f"pontos: {t['pontos']}", f"maximo: {t['maximo']}",
              f"percentual: {t['percentual'] if t['percentual'] is not None else 'null'}",
              f"passaria: {'null' if r['passaria'] is None else str(r['passaria']).lower()}",
              f"indicativo: {str(r['indicativo']).lower()}",
              f"data: {hoje.isoformat()}", f"data_atualizacao: {hoje.isoformat()} 00:00", "tags:"]
    frente += [f"  - {tag}" for tag in _tags(loc)] + ["---", ""]
    out = ["\n".join(frente)]
    sim = conteudo.wikilink(loc["sim_dir"] / "caderno.md", c, loc["id"])
    out.append(f"# Resultado — {loc['id']} — {nome_do_cargo(loc['meta'], loc['cargo'])}\n")
    tempo = (f" · {_fmt_tempo(r['tempo_gasto_minutos'])} de {_fmt_tempo(dados.get('tempo_minutos'))}"
             if r["tempo_gasto_minutos"] else "")
    out.append(f"> {_num(t['pontos'])} de {_num(t['maximo'])} pontos ({_num(t['percentual'])}%) · "
               f"{t['acertos']} acertos, {t['erros']} erros, {t['brancos']} em branco{tempo}\n")
    pen = float(r["regra"].get("penalidade_por_erro") or 0)
    out.append(f"Corrigido pela regra da banca: erro {'não desconta' if not pen else f'desconta {_num(pen)} do valor da questão'}"
               f"; o {sim} foi feito em {r['feito_em'] or 'data não anotada'}.\n")
    reprov = [m for m in r["minimos"] if m["passou"] is False]
    ressalva = (" — no que este simulado cobre (parcial ou incompleto), não na prova inteira"
                if r["indicativo"] else "")
    if r["passaria"] is True:
        out.append(f"> [!success] Passaria nos mínimos do edital{ressalva}\n")
    elif r["passaria"] is False:
        out.append(f"> [!failure] Não passaria nos mínimos do edital{ressalva}\n> "
                   + "\n> ".join(f"{m['regra']}: {_num(m['obtido'])} de {_num(m['exigido'])} exigidos"
                                 for m in reprov) + "\n")
    if r["avisos"]:
        out.append("> [!warning] Avisos\n> " + "\n> ".join(r["avisos"]) + "\n")

    if len(r["blocos"]) > 1 or (r["blocos"] and len(r["materias"]) > 1):
        out += ["## Por bloco\n", "| Bloco | Questões | Acertos | Pontos | % |", "|---|---|---|---|---|"]
        for b, s in r["blocos"].items():
            out.append(f"| {b} | {s['questoes']} | {s['acertos']} | {_num(s['pontos'])} de "
                       f"{_num(s['maximo'])} | {_num(s['percentual'])} |")
        out.append("")
    out += ["## Por matéria\n", "| Matéria | Questões | Acertos | Erros | Em branco | Pontos | % |",
            "|---|---|---|---|---|---|---|"]
    for mid, s in r["materias"].items():
        out.append(f"| {r['nomes'][mid]} | {s['questoes']} | {s['acertos']} | {s['erros']} | "
                   f"{s['brancos']} | {_num(s['pontos'])} de {_num(s['maximo'])} | {_num(s['percentual'])} |")
    out.append("")
    if r["minimos"]:
        out += ["## Mínimos do edital\n", "| Regra | Exigido | Obtido | Passou |", "|---|---|---|---|"]
        for m in r["minimos"]:
            out.append(f"| {m['regra']} | {_num(m['exigido'])} | {_num(m['obtido'])} | "
                       f"{m.get('motivo') or _sim_nao(m['passou'])} |")
        out.append("")
    com_erro = [tp for tp in r["topicos"] if tp["erros"] or tp["brancos"]]
    out.append("## Tópicos a rever\n")
    if not com_erro:
        out.append(f"Nenhum: as questões dos {len(r['topicos'])} tópicos cobrados foram todas certas.\n")
    else:
        certos = len(r["topicos"]) - len(com_erro)
        out += [f"Os tópicos do mapa com erro ou branco, por matéria e o que mais errou primeiro. Nos "
                f"outros {certos} tópicos cobrados, tudo certo.\n",
                "| Matéria | Tópico | Questões | Acertos | Erros | Em branco |", "|---|---|---|---|---|---|"]
        for tp in com_erro:
            # na tabela, a barra do rótulo do wikilink vai escapada: crua, o Obsidian a toma por
            # divisória de coluna
            nome = (_link_topico(r, tp, f"{tp['numero']}. {tp['titulo']}").replace("|", "\\|")
                    if tp["topico_id"] else "sem tópico vinculado")
            out.append(f"| {tp['materia']} | {nome} | {tp['questoes']} | {tp['acertos']} | {tp['erros']} | "
                       f"{tp['brancos']} |")
        out.append("")
    revisar = [l for l in r["linhas"] if l["situacao"] in ("erro", "branco")]
    out.append("## Erros e brancos — anote a causa\n")
    if not revisar:
        out.append("Nenhum erro nem branco.\n")
    else:
        out.append("Depois de `causa-NN::`, escreva o que levou ao erro: **conteudo** (não sabia), "
                   "**interpretacao** (sabia, mas leu errado), **distracao** (sabia e marcou errado) "
                   "ou **tempo** (não deu tempo de pensar). É o que diz se o remédio é estudar, "
                   "treinar leitura ou treinar prova.\n")
        largura = len(str(len(r["linhas"])))
        for l in revisar:
            marcou = f"marcou {l['resposta']}" if l["resposta"] else "deixou em branco"
            top = (_link_topico(r, l, f"tópico {l['topico_numero']}. {l['topico_titulo']}")
                   if l["topico_id"] else "sem tópico vinculado")
            pdf = c / (l["prova_arquivo"] or "")
            prova = conteudo.wikilink(pdf, c, l["banco"]) if l["prova_arquivo"] and pdf.is_file() else l["banco"]
            out.append(f"**{l['n']}.** {r['nomes'][l['materia_id']]} · {top} — {marcou}; a resposta "
                       f"é **{l['gabarito']}** (questão {l['numero']} de {prova})")
            out.append(f"causa-{l['n']:0{largura}d}:: {causas_antes.get(l['n'], '')}".rstrip() + "\n")
    return "\n".join(out)


def resultado_json(r: dict, hoje: date) -> dict:
    loc = r["loc"]
    return {
        "tipo": TIPO_RESULTADO, "versao": 1, "simulado": loc["id"], "concurso": loc["concurso_dir"].name,
        "cargo": loc["cargo"], "pessoa": loc["pessoa"], "escopo": loc["dados"].get("escopo"),
        "indicativo": r["indicativo"], "feito_em": r["feito_em"], "corrigido_em": hoje.isoformat(),
        "tempo_gasto_minutos": r["tempo_gasto_minutos"], "tempo_minutos": loc["dados"].get("tempo_minutos"),
        "regra": {k: v for k, v in r["regra"].items() if k not in ("origem", "gravado_em")},
        "total": r["total"], "blocos": r["blocos"],
        "materias": [dict(s, materia_id=mid, nome=r["nomes"][mid]) for mid, s in r["materias"].items()],
        "minimos": r["minimos"], "passaria": r["passaria"],
        "topicos": [{k: v for k, v in t.items() if k != "cabecalho"} for t in r["topicos"]],
        "questoes": [{k: l[k] for k in ("n", "id", "materia_id", "resposta", "gabarito", "situacao",
                                        "pontos", "topico_id")} for l in r["linhas"]],
        "avisos": r["avisos"],
    }


def resumo(r: dict) -> dict:
    t = r["total"]
    return {"status": "CORRIGIR", "simulado": r["loc"]["id"], "pontos": t["pontos"], "maximo": t["maximo"],
            "percentual": t["percentual"], "acertos": t["acertos"], "erros": t["erros"],
            "brancos": t["brancos"], "fora_da_conta": t["fora_da_conta"], "passaria": r["passaria"],
            "indicativo": r["indicativo"],
            "materias": [{"materia_id": mid, "nome": r["nomes"][mid], "acertos": s["acertos"],
                          "questoes": s["questoes"], "pontos": s["pontos"], "maximo": s["maximo"]}
                         for mid, s in r["materias"].items()],
            "minimos": [{k: m.get(k) for k in ("regra", "exigido", "obtido", "passou")} for m in r["minimos"]],
            "topicos_com_erro": [{"materia": tp["materia"], "topico": tp["titulo"], "erros": tp["erros"],
                                  "brancos": tp["brancos"], "questoes": tp["questoes"]}
                                 for tp in r["topicos"] if tp["erros"] or tp["brancos"]][:10],
            "feito_em": r["feito_em"], "tempo_gasto_minutos": r["tempo_gasto_minutos"],
            "avisos": r["avisos"]}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _backup_dir(a, concurso_dir: Path, motivo: str) -> Path:
    bd = Path(a.backup_dir).expanduser() if a.backup_dir else backup_dir_padrao(motivo)
    problema = recusa_do_backup_dir(concurso_dir, bd)
    if problema:
        raise ErroSimula("backup_dir_recusado", f"--backup-dir {problema}")
    return bd.resolve()


def _cmd_transcrever(a, saida: dict) -> int:
    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    loc = localizar(concurso_dir, a.cargo, a.pessoa, a.simulado)
    if a.respostas_de:
        try:
            texto = sys.stdin.read() if a.respostas_de == "-" else \
                Path(a.respostas_de).expanduser().read_text(encoding="utf-8")
        except OSError as e:
            raise ErroSimula("entrada_ilegivel", str(e)) from e
    else:
        texto = a.respostas or ""
    n_total = len(loc["dados"]["questoes"])
    lido = interpretar_mensagem(texto, n_total, loc["letras"])
    try:
        ano = int(str(loc["dados"].get("criado_em") or date.today().isoformat())[:4])
        feito_em = data_de(a.feito_em, ano) if a.feito_em else None
        tempo = minutos_de(a.tempo) if a.tempo else None
    except ValueError as e:
        raise ErroSimula("entrada_invalida", str(e)) from e
    antes = loc["folha"].read_text(encoding="utf-8")
    novo, ops = planejar_transcricao(antes, lido["respostas"], loc["letras"], a.forcar, feito_em, tempo)
    saida.update({"simulado": loc["id"], "folha": rel(loc["folha"], concurso_dir),
                  "transcritas": len(lido["respostas"]), "nao_informadas": lido["nao_informadas"],
                  "operacoes": [op for op in ops if op["status"] != "IGUAL"],
                  "iguais": sum(1 for op in ops if op["status"] == "IGUAL"),
                  "conflitos": [op for op in ops if op["status"] == "CONFLITO"]})
    if a.aplicar and novo != antes:
        if any(op["troca_resposta"] for op in ops):
            bk = guardar_backup(loc["folha"], concurso_dir.parent, _backup_dir(a, concurso_dir, "folha-de-respostas"))
            saida["backup"] = dict(bk, backup=caminho_legivel(Path(bk["backup"])))
        gravar_atomico(loc["folha"], novo)
        saida["aplicado"] = True
        if loc["folha"].read_text(encoding="utf-8") != novo:
            saida["divergiu"] = ["a folha gravada não é a que a simulação previu"]
    depois = ler_folha(novo, n_total, loc["letras"], int(str(loc["dados"].get("criado_em"))[:4]))
    saida["pendencias_depois"] = depois["pendencias"]
    saida["em_branco_depois"] = sum(1 for v in depois["respostas"].values() if v is None)
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


def _cmd_corrigir(a, saida: dict) -> int:
    concurso_dir = Path(a.concurso_dir).expanduser().resolve()
    hoje = date.fromisoformat(a.data) if a.data else date.today()
    loc = localizar(concurso_dir, a.cargo, a.pessoa, a.simulado)
    md, js = loc["sim_dir"] / ARQ_RESULTADO_MD, loc["sim_dir"] / ARQ_RESULTADO_JSON
    existentes = [p for p in (md, js) if p.exists()]
    if existentes and not a.forcar:
        saida.update({"status": "JA-CORRIGIDO", "simulado": loc["id"],
                      "resultado": rel(md, concurso_dir),
                      "mensagem": "já corrigido; --forcar refaz (com backup fora do vault), levando as "
                                  "causas já escritas"})
        return SAIDA_OK
    r = corrigir(loc)
    causas_antes = ler_causas(md.read_text(encoding="utf-8"))["escritas"] if md.is_file() else {}
    revisar = {l["n"] for l in r["linhas"] if l["situacao"] in ("erro", "branco")}
    saida.update(resumo(r))
    saida["resultado"] = rel(md, concurso_dir)
    if causas_antes:
        saida["causas_levadas"] = sorted(n for n in causas_antes if n in revisar)
        saida["causas_descartadas"] = [{"questao": n, "causa": v} for n, v in sorted(causas_antes.items())
                                       if n not in revisar]     # a questão agora está certa; o backup guarda
    if existentes:
        saida["status"] = "REFAZER"
    if not a.aplicar:
        return SAIDA_OK
    if existentes:
        bd = _backup_dir(a, concurso_dir, "resultado-simulado")
        saida["backup"] = [dict(b, backup=caminho_legivel(Path(b["backup"])))
                           for b in (guardar_backup(p, concurso_dir.parent, bd) for p in existentes)]
    dados = resultado_json(r, hoje)
    gravar_atomico(js, json.dumps(dados, ensure_ascii=False, indent=2) + "\n")
    gravar_atomico(md, resultado_md(r, hoje, {n: v for n, v in causas_antes.items() if n in revisar}))
    saida["aplicado"] = True
    if json.loads(js.read_text(encoding="utf-8")) != dados:
        saida["divergiu"] = ["o resultado relido não é o calculado"]
    return SAIDA_DIVERGIU if saida.get("divergiu") else SAIDA_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="comando", required=True)
    for nome in ("transcrever", "corrigir"):
        p = sub.add_parser(nome)
        p.add_argument("--concurso-dir", required=True)
        p.add_argument("--cargo", required=True)
        p.add_argument("--pessoa", required=True)
        p.add_argument("--simulado", required=True, help="SIM-NN")
        p.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
        p.add_argument("--forcar", action="store_true", help="troca o que já foi escrito, com backup")
        p.add_argument("--backup-dir", help="padrão: ~/.local/share/concursos/backup/<data>-<motivo>")
        if nome == "transcrever":
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--respostas", help="o texto da mensagem")
            g.add_argument("--respostas-de", help="arquivo com o texto da mensagem (- = stdin)")
            p.add_argument("--feito-em", help="a data em que a pessoa fez o simulado")
            p.add_argument("--tempo", help="quanto tempo levou (250, 4h10)")
        else:
            p.add_argument("--data", help="AAAA-MM-DD da correção (padrão: hoje)")
    a = ap.parse_args(argv)
    saida: dict = {"comando": a.comando, "concurso": Path(a.concurso_dir).name, "cargo": a.cargo,
                   "pessoa": a.pessoa, "aplicado": False}
    try:
        rc = (_cmd_transcrever if a.comando == "transcrever" else _cmd_corrigir)(a, saida)
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO
    except ValueError as e:
        saida.update({"erro": "data_invalida", "mensagem": str(e)})
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        return SAIDA_RECUSADO
    print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
    for aviso in saida.get("avisos") or []:
        print(f"AVISO: {aviso}", file=sys.stderr)
    for op in saida.get("conflitos") or []:
        print(f"AVISO: questão {op['alvo']}: a folha tem {op['atual']!r} e a mensagem {op['novo']!r} — "
              "ficou como estava (--forcar troca, com backup)", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())

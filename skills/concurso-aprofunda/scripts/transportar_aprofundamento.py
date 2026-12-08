#!/usr/bin/env python3
"""
transportar_aprofundamento.py — leva o aprofundamento da versão anterior do
concurso para a versão nova (a oficial, quando o edital sai).

A reconciliação (`reconciliar.py`, concurso-prep) cria a versão nova AO LADO da
anterior e não renomeia nada; o `03-APROFUNDAMENTO/` fica na anterior. Sem este
passo, na oficial todo tópico volta a ser "tópico inteiro": o plano replaneja do
zero e o site perde o material. A decisão de COPIAR (e não ler pela cadeia) está no
ADR "Aprofundamento é copiado para a versão oficial na reconciliação".

O que a cópia muda:
  - o nome do concurso nos nomes de arquivo (`{assunto}--{id}--{CONCURSO}`), no
    `concurso:` do frontmatter, na tag do baralho (`flashcards/<concurso>/…`) e nos
    wikilinks para o que também foi copiado. O link por caminho para algo que a
    versão nova também tem no mesmo lugar (a lei baixada) passa a apontar para o da
    nova; o resto (as aferições, o que só a anterior tem) continua na anterior;
  - o `topico_id` (e o `topico:`) de cada assunto, pela tabela de equivalência que o
    `continuidade.py` da concurso-planeja grava em
    `{CARGO}/10-ESTUDO/equivalencias.json` da versão nova. Só par `certo` (a mesma
    chave, o mesmo literal, ou uma decisão gravada) é usado.

O que fica igual:
  - o pacote do NotebookLM (`_fonte-notebooklm.md`), salvo o `concurso:`: ele
    descreve o notebook que JÁ existe — `nome_notebook`, os links de cada recurso, a
    lista de fontes e os prompts, que ancoram na nota pelo nome que ela tem lá.
    Renomear faria a concurso-notebooklm criar notebooks em dobro;
  - `cards.json`, o `.csv` do Anki e o `_notebooklm-estado.json` (o notebook_id).

O que não vai:
  - as aferições (`00-AFERICAO-*`): mediram o material da versão anterior contra
    uma prova e ficam lá como registro.

O que vira pendência, sem cópia (e sai no JSON, com o motivo):
  - assunto cujo tópico tem par só provável, não tem par ou não está na tabela;
  - assunto cuja matéria mudou de id na versão nova;
  - assunto sem `topico_id` (não vinculado ao mapa);
  - assunto que já existe na versão nova (pulado, nunca sobrescrito).

A versão anterior não é tocada: com `--aplicar`, o script confere por hash, antes e
depois, que ela ficou byte a byte igual. Sem `--aplicar`, só simula.

Uso:
    python transportar_aprofundamento.py --concurso-dir <versão nova> [--aplicar]

Saída: JSON no stdout. Código 0 = ok; 2 = recusado (o motivo está no JSON).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from aprofundamento_id import arquivo_principal, eh_pasta_aprofundamento, slug  # noqa: E402
from assuntos_do_topico import achar_mapa, limpar_titulo, topicos_do_mapa  # noqa: E402
from flashcards_gen import tag_do_baralho  # noqa: E402
from renomear_aprof import (  # noqa: E402
    PREFIXO_PACOTE, planejar_movimentos, reescrever_wikilinks_entre_concursos,
)

SAIDA_OK, SAIDA_RECUSADO = 0, 2
PASTA_APROF = "03-APROFUNDAMENTO"
PASTA_ESTUDO = "10-ESTUDO"
ARQ_EQUIVALENCIAS = "equivalencias.json"
PACOTE = "_fonte-notebooklm.md"
# Arquivos da pasta da matéria que NÃO viajam: medem o material da versão anterior.
NAO_VIAJAM = ("00-AFERICAO",)
COMANDO_CONTINUIDADE = ("python3 <concurso-planeja>/scripts/continuidade.py "
                        "--concurso-dir {nova} --cargo <CARGO> --aplicar")


# --------------------------------------------------------------------------- #
# leitura
# --------------------------------------------------------------------------- #
def ler_meta(concurso_dir: Path) -> dict:
    try:
        dados = json.loads((concurso_dir / ".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def substituida_por(concurso_dir: Path) -> str:
    """A irmã que declara esta versão em `reconciliado_de`, se houver."""
    for irma in sorted(concurso_dir.parent.iterdir()):
        if irma.is_dir() and irma != concurso_dir \
                and ler_meta(irma).get("reconciliado_de") == concurso_dir.name:
            return irma.name
    return ""


def tabela_de_equivalencia(nova: Path, anterior: str) -> tuple[dict, list[str]]:
    """{"materia/topico": entrada} juntando as tabelas de todos os cargos da versão
    nova, para a versão `anterior`. Matéria do `_COMUM` aparece na tabela de cada
    cargo que a tem; se duas tabelas discordam do par, a entrada vira conflito."""
    junta: dict[str, dict] = {}
    cargos = []
    for arq in sorted(nova.glob(f"*/{PASTA_ESTUDO}/{ARQ_EQUIVALENCIAS}")):
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        topicos = (((dados.get("de") or {}).get(anterior) or {}).get("topicos") or {})
        if not isinstance(topicos, dict):
            continue
        cargos.append(arq.parents[1].name)
        for k, e in topicos.items():
            if not isinstance(e, dict):
                continue
            atual = junta.get(k)
            if atual is None:
                junta[k] = dict(e)
            elif (atual.get("para"), atual.get("confianca")) != (e.get("para"), e.get("confianca")):
                junta[k] = {"para": None, "confianca": "conflito",
                            "candidatos": sorted({str(atual.get("para")), str(e.get("para"))})}
    return junta, cargos


def _lista_do_fm(valor: str) -> list[str]:
    """Lista em linha do frontmatter. O `topico:` sai em JSON (`["3. Título"]`) e o
    título pode ter vírgula ("Lei nº 8.078, de 1990"): tenta JSON antes de partir."""
    valor = (valor or "").strip()
    try:
        lido = json.loads(valor)
        if isinstance(lido, list):
            return [str(x) for x in lido]
    except ValueError:
        pass
    if valor.startswith("["):
        valor = valor.strip("[]")
        return [x.strip().strip('"').strip("'") for x in valor.split(",") if x.strip()]
    return [valor.strip('"').strip("'")] if valor else []


def frontmatter(texto: str) -> dict:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", texto, re.DOTALL)
    fm = {}
    for linha in (m.group(1).split("\n") if m else []):
        if ":" in linha and not linha.startswith((" ", "-", "#")):
            k, _, v = linha.partition(":")
            fm[k.strip()] = v.strip()
    return fm


def hash_da_arvore(pasta: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(pasta.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(pasta)).encode("utf-8") + b"\0")
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# o que muda no texto
# --------------------------------------------------------------------------- #
def _trocar_no_frontmatter(texto: str, chave: str, novo_valor) -> str:
    m = re.match(r"^(---\s*\n)(.*?)(\n---\s*\n)", texto, re.DOTALL)
    if not m:
        return texto
    fm = re.sub(rf"^{re.escape(chave)}:.*$", lambda _: f"{chave}: {novo_valor}",
                m.group(2), count=1, flags=re.M)
    return m.group(1) + fm + m.group(3) + texto[m.end():]


def trocar_concurso(texto: str, anterior: str, nova: str) -> str:
    """`concurso:` do frontmatter, só quando é o da versão anterior; aspas mantidas."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", texto, re.DOTALL)
    if not m:
        return texto
    achado = re.search(r'^concurso:\s*(["\']?)(.*?)\1\s*$', m.group(1), re.M)
    if not achado or achado.group(2) != anterior:
        return texto
    aspas = achado.group(1)
    return _trocar_no_frontmatter(texto, "concurso", f"{aspas}{nova}{aspas}")


def trocar_baralho(texto: str, anterior: str, nova: str) -> str:
    """`flashcards/<anterior>` -> `flashcards/<nova>` (tag do frontmatter e do corpo)."""
    velho, novo = tag_do_baralho(anterior), tag_do_baralho(nova)
    return re.sub(re.escape(velho) + r"(?![a-z0-9_])", novo, texto)


def trocar_topicos(texto: str, pares: dict[str, str], titulos: dict[str, str]) -> str:
    """`topico_id` pelo par da tabela; no `topico:`, o título de cada tópico que mudou
    vem do mapa da versão nova ("N. Título"). Item que não casa fica como está."""
    fm = frontmatter(texto)
    if "topico_id" in fm:
        ids = [pares.get(t, t) for t in _lista_do_fm(fm["topico_id"])]
        texto = _trocar_no_frontmatter(texto, "topico_id", "[" + ", ".join(ids) + "]")
    if "topico" in fm:
        itens = _lista_do_fm(fm["topico"])
        novos = []
        for item in itens:
            mm = re.match(r"^\d+\.\s*(.+)$", item)
            antigo = slug(limpar_titulo(mm.group(1) if mm else item))
            novos.append(titulos.get(pares[antigo], item) if antigo in pares else item)
        if novos != itens:
            texto = _trocar_no_frontmatter(
                texto, "topico", "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in novos) + "]")
    return texto


# --------------------------------------------------------------------------- #
# o plano
# --------------------------------------------------------------------------- #
def _pendencia(aprof: Path, base: Path, motivo: str, detalhe: str = "") -> dict:
    p = {"aprofundamento": str(aprof.relative_to(base)), "motivo": motivo}
    if detalhe:
        p["detalhe"] = detalhe
    return p


def _titulos_da_nova(nova: Path, materia_id: str, cache: dict) -> dict[str, str]:
    if materia_id not in cache:
        mapa = achar_mapa(nova, materia_id)
        cache[materia_id] = ({t["id"]: f'{t["numero"]}. {t["titulo"]}' for t in topicos_do_mapa(mapa)}
                             if mapa else {})
    return cache[materia_id]


def planejar(nova: Path) -> dict:
    meta = ler_meta(nova)
    nome_ant = meta.get("reconciliado_de")
    if not isinstance(nome_ant, str) or not nome_ant:
        return {"ok": False, "recusado": "sem_versao_anterior",
                "motivo": f"{nova.name} não declara `reconciliado_de` no .meta.json: "
                          "não é uma versão nascida de reconciliação."}
    anterior = nova.parent / nome_ant
    if not anterior.is_dir():
        return {"ok": False, "recusado": "anterior_inexistente",
                "motivo": f"a versão anterior {nome_ant} não existe ao lado de {nova.name}."}
    sucessora = substituida_por(nova)
    if sucessora:
        return {"ok": False, "recusado": "versao_substituida",
                "motivo": f"{nova.name} já foi substituída por {sucessora}: "
                          "transporte para a versão viva."}
    tabela, cargos = tabela_de_equivalencia(nova, nome_ant)
    if not cargos:
        return {"ok": False, "recusado": "sem_equivalencias",
                "motivo": f"nenhum cargo de {nova.name} tem a tabela de equivalência dos "
                          f"tópicos de {nome_ant}. Grave-a antes, um cargo por vez: "
                          + COMANDO_CONTINUIDADE.format(nova=nova)}

    copias, pendencias, materias = [], [], {}
    titulos_cache: dict[str, dict] = {}
    for pasta_aprof in sorted(anterior.glob(f"*/{PASTA_APROF}")):
        escopo = pasta_aprof.parent.name
        for materia_dir in sorted(p for p in pasta_aprof.iterdir() if p.is_dir()):
            assuntos = materia_dir / "assuntos"
            for assunto in sorted(p for p in assuntos.iterdir() if p.is_dir()) if assuntos.is_dir() else []:
                aprofs = [p for p in sorted(assunto.iterdir())
                          if p.is_dir() and eh_pasta_aprofundamento(p.name)]
                if not aprofs:
                    if any(assunto.glob("*.md")):
                        pendencias.append(_pendencia(
                            assunto, anterior, "layout_antigo",
                            "pasta do assunto sem pasta de aprofundamento: rode "
                            "migrar_aprofundamentos.py na versão anterior antes"))
                    continue
                for aprof in aprofs:
                    item = _planejar_um(aprof, anterior, nova, escopo, tabela, titulos_cache)
                    if "motivo" in item:
                        pendencias.append(item)
                    else:
                        copias.append(item)
                        materias.setdefault(materia_dir, True)

    stems = {}
    for c in copias:
        stems.update(c["_stems"])
    extras, pulados_materia, nao_viajam = [], [], []
    for materia_dir in materias:
        for arq in sorted(p for p in materia_dir.iterdir() if p.is_file()):
            rel = arq.relative_to(anterior)
            if arq.name.startswith(NAO_VIAJAM):
                nao_viajam.append(str(rel))
            elif (nova / rel).exists():
                pulados_materia.append(str(rel))
            else:
                extras.append({"de": arq, "para": nova / rel})
                stems.setdefault(arq.stem, arq.stem)

    return {"ok": True, "anterior": anterior, "nova": nova, "cargos_com_tabela": cargos,
            "copias": copias, "extras": extras, "stems": stems, "pendencias": pendencias,
            "pulados_materia": pulados_materia, "nao_viajam": nao_viajam}


def _planejar_um(aprof: Path, anterior: Path, nova: Path, escopo: str,
                 tabela: dict, titulos_cache: dict) -> dict:
    principal = arquivo_principal(aprof)
    if principal is None:
        return _pendencia(aprof, anterior, "sem_nota_do_assunto")
    sufixo = f"--{anterior.name}"
    if not principal.stem.endswith(sufixo):
        return _pendencia(aprof, anterior, "nome_fora_da_convencao",
                          f"{principal.name} não termina em {sufixo}")
    destino = nova / aprof.relative_to(anterior)
    if destino.exists():
        return _pendencia(aprof, anterior, "ja_existe_na_nova",
                          "a versão nova já tem este aprofundamento; nada é sobrescrito")
    if not (nova / escopo).is_dir():
        return _pendencia(aprof, anterior, "escopo_inexistente",
                          f"{escopo} não existe em {nova.name}")
    fm = frontmatter(principal.read_text(encoding="utf-8"))
    mid = (fm.get("materia_id") or "").strip().strip('"')
    tids = _lista_do_fm(fm.get("topico_id", ""))
    if not mid or not tids:
        return _pendencia(aprof, anterior, "sem_topico",
                          "o assunto não declara `materia_id`/`topico_id`: vincule-o ao mapa "
                          "(aplicar_vinculos.py) e rode de novo")
    pares: dict[str, str] = {}
    for tid in tids:
        e = tabela.get(f"{mid}/{tid}")
        if e is None:
            return _pendencia(aprof, anterior, "fora_da_tabela",
                              f"{mid}/{tid} não está na tabela de nenhum cargo: rode "
                              + COMANDO_CONTINUIDADE.format(nova=nova))
        if e.get("confianca") != "certo" or not e.get("para"):
            motivo = {"provavel": "par_provavel", "sem_par": "sem_par",
                      "conflito": "tabelas_discordam"}.get(e.get("confianca"), "sem_par")
            det = f"{mid}/{tid}"
            if e.get("candidatos"):
                det += " (candidatos: " + ", ".join(map(str, e["candidatos"])) + ")"
            return _pendencia(aprof, anterior, motivo, det)
        mid_novo, _, tid_novo = str(e["para"]).partition("/")
        if mid_novo != mid:
            return _pendencia(aprof, anterior, "materia_mudou",
                              f"{mid}/{tid} -> {e['para']}")
        pares[tid] = tid_novo
    titulos = _titulos_da_nova(nova, mid, titulos_cache)
    faltam = [t for t in pares.values() if t not in titulos]
    if faltam:
        return _pendencia(aprof, anterior, "topico_fora_do_mapa",
                          f"{', '.join(faltam)} não está no mapa de {mid} em {nova.name}")

    base_novo = principal.stem[: -len(sufixo)] + f"--{nova.name}"
    movimentos = planejar_movimentos(aprof, principal, base_novo)
    return {"de": aprof, "para": destino, "movimentos": movimentos,
            "pares": pares, "titulos": titulos, "principal": principal.name,
            "_stems": {p.stem: Path(n).stem for p, n in movimentos}}


# --------------------------------------------------------------------------- #
# aplicar
# --------------------------------------------------------------------------- #
def texto_copiado(texto: str, nome: str, plano: dict, pares: dict | None,
                  titulos: dict | None, locais: dict | None = None) -> str:
    ant, nova = plano["anterior"].name, plano["nova"].name
    if nome.startswith(PREFIXO_PACOTE):
        # o pacote descreve o notebook que já existe: só o concurso muda, e só no
        # pacote vivo — as gerações de backup viajam como estão
        return trocar_concurso(texto, ant, nova) if nome == PACOTE else texto
    texto = trocar_concurso(texto, ant, nova)
    texto = trocar_baralho(texto, ant, nova)
    if pares:
        texto = trocar_topicos(texto, pares, titulos or {})
    nova_dir = plano["nova"]
    texto, _ = reescrever_wikilinks_entre_concursos(
        texto, plano["stems"], ant, nova,
        existe_no_novo=lambda rel: (nova_dir / rel).is_file() or (nova_dir / f"{rel}.md").is_file(),
        locais=locais)
    return texto


def _locais(origem: Path, plano: dict) -> dict:
    """Os arquivos da pasta da matéria copiados (índice, cobertura…), pelo stem: é a
    eles que o nome solto de uma nota daquela matéria se refere."""
    ant = plano["anterior"]
    rel = origem.relative_to(ant).parts
    if PASTA_APROF not in rel:
        return {}
    materia = ant.joinpath(*rel[: rel.index(PASTA_APROF) + 2])
    return {e["de"].stem: str(e["para"].relative_to(plano["nova"]).with_suffix(""))
            for e in plano["extras"] if e["de"].parent == materia}


def _copiar(origem: Path, destino: Path, nome: str, plano: dict, pares=None, titulos=None):
    destino.parent.mkdir(parents=True, exist_ok=True)
    if origem.suffix == ".md":
        texto = origem.read_text(encoding="utf-8")
        destino.write_text(texto_copiado(texto, nome, plano, pares, titulos, _locais(origem, plano)),
                           encoding="utf-8")
    else:
        shutil.copyfile(origem, destino)


def aplicar(plano: dict) -> None:
    for c in plano["copias"]:
        for origem, nome in c["movimentos"]:
            _copiar(origem, c["para"] / nome, origem.name, plano, c["pares"], c["titulos"])
    for e in plano["extras"]:
        _copiar(e["de"], e["para"], e["de"].name, plano)


def relatorio(plano: dict, aplicado: bool, intacta) -> dict:
    ant, nova = plano["anterior"], plano["nova"]
    copias = [{"de": str(c["de"].relative_to(ant)), "para": str(c["para"].relative_to(nova)),
               "arquivos": len(c["movimentos"]),
               "topicos_mudados": {k: v for k, v in c["pares"].items() if k != v}}
              for c in plano["copias"]]
    pend = plano["pendencias"]
    por_motivo: dict[str, int] = {}
    for p in pend:
        por_motivo[p["motivo"]] = por_motivo.get(p["motivo"], 0) + 1
    return {
        "ok": True, "aplicado": aplicado,
        "anterior": ant.name, "nova": nova.name,
        "cargos_com_tabela": plano["cargos_com_tabela"],
        "resumo": {"copiados": len(copias), "pendencias": len(pend),
                   "pendencias_por_motivo": por_motivo,
                   "arquivos": sum(c["arquivos"] for c in copias) + len(plano["extras"])},
        "copiados": copias,
        "arquivos_da_materia": [str(e["para"].relative_to(nova)) for e in plano["extras"]],
        "pulados_ja_existem": plano["pulados_materia"],
        "nao_copiados_afericoes": plano["nao_viajam"],
        "pendencias": pend,
        "anterior_intacta": intacta,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--concurso-dir", type=Path, required=True,
                    help="a versão NOVA do concurso (a que declara `reconciliado_de`)")
    ap.add_argument("--aplicar", action="store_true",
                    help="grava a cópia; sem ele, só simula")
    args = ap.parse_args(argv)

    nova = args.concurso_dir.resolve()
    plano = planejar(nova)
    if not plano.get("ok"):
        print(json.dumps(plano, ensure_ascii=False, indent=2))
        return SAIDA_RECUSADO
    intacta = None
    if args.aplicar:
        antes = hash_da_arvore(plano["anterior"])
        aplicar(plano)
        intacta = hash_da_arvore(plano["anterior"]) == antes
    print(json.dumps(relatorio(plano, args.aplicar, intacta), ensure_ascii=False, indent=2))
    return SAIDA_OK if intacta is not False else 1


if __name__ == "__main__":
    sys.exit(main())

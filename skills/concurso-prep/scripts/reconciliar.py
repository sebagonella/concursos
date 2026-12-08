#!/usr/bin/env python3
"""
reconciliar.py - Amarra a versao oficial de um concurso 'a prevista que ela substitui.

A pasta anterior NUNCA e' renomeada nem alterada (este script nao escreve um byte
sob `--anterior`, e prova isso por hash da arvore). A oficial nasce ao lado, com o
nome `{ORGAO}_{ANO}`, e declara no `.meta.json` de quem veio (`reconciliado_de`).
Ver `versoes.py`.

Duas fases de uso:

  1. ANTES de gerar a pasta oficial, com o edital ja' parseado:
        reconciliar.py --anterior <pasta prevista> --edital-parsed <edital.parsed.json>
     Diagnostico puro: o que da previsao se confirmou, materia a materia; que
     cargos viraram quais; que `materia_id` se reaproveitam; o nome proposto para a
     pasta nova; o que do estudo ja' feito depende de outra skill.

  2. DEPOIS que a skill gerou a pasta oficial (as 10 etapas, modo oficial):
        reconciliar.py --anterior <pasta prevista> --nova <pasta oficial> [--aplicar]
     Completa e amarra: copia o que e' do concurso e continua valendo (documentos
     oficiais, normas baixadas, provas, lista de contas), grava `versao` /
     `reconciliado_de` no `.meta.json` da nova e rende o `00-DIFF-PREVISTO-VS-OFICIAL.md`.

SIMULACAO POR PADRAO: sem `--aplicar` nada e' gravado. A saida e' um JSON unico, o
mesmo nos dois modos, com `"aplicado": false|true`.

Regra de copia (preservar trabalho do usuario): copia se ausente; igual = JA-OK;
diferente = CONFLITO, fica o que esta' na pasta nova. `--forcar` troca, depois de
guardar o da pasta nova no backup — que fica FORA do vault
(`~/.local/share/concursos/backup/<data>-reconciliacao/<PASTA NOVA>/`).

Saida: 0 = feito (ou simulado); 1 = o resultado nao e' o que a simulacao previu;
2 = recusado (nada foi gravado). Retificacao (oficial -> retificado) ainda nao e'
feita por este script: siga o CASO B do SKILL.md.

Uso:
    reconciliar.py --anterior <pasta> (--edital-parsed <json> | --nova <pasta>)
                   [--nome-novo NOME] [--mapa-cargos V1=V2[,V2b] ...]
                   [--equivalencias arq.json] [--so diagnostico|documentos|meta|diff]
                   [--aplicar] [--forcar] [--backup-dir DIR] [--relatorio ARQ]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diff_editais as de  # noqa: E402
import materia_id as mid  # noqa: E402
import versoes  # noqa: E402

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
RAIZ_PADRAO_DO_BACKUP = Path.home() / ".local/share/concursos/backup"
TEMPLATE = Path(__file__).resolve().parents[1] / "assets/templates/diff-reconciliacao.md.tpl"
ARQ_DIFF = "00-DIFF-PREVISTO-VS-OFICIAL.md"
MARCA_INI = ("<!-- reconciliar:inicio — o que esta entre as marcas e refeito por "
             "reconciliar.py; escreva fora delas -->")
MARCA_FIM = "<!-- reconciliar:fim -->"
REGIAO_RE = re.compile(r"<!-- reconciliar:inicio.*?-->.*?<!-- reconciliar:fim -->", re.S)
CONTAS = ".notebooklm.json"
FASES = ("diagnostico", "documentos", "meta", "diff")
NAO_COPIAR = ("00-INDICE.md",)             # indice e' da skill: ela regera na pasta nova
SUFIXOS_DE_SOBRA = (".bak", ".bak.md", ".parcial")

# O que e' DO CONCURSO e continua valendo na versao oficial: copia como esta'.
COPIAR = [
    (CONTAS, "lista de contas com quem os notebooks são compartilhados"),
    ("_COMUM/01-EDITAL/documentos-oficiais", "documentos oficiais do próprio concurso"),
    ("_COMUM/04-MATERIAIS/leis-baixadas", "normas já baixadas"),
    ("_COMUM/05-HISTORICO-CONCURSO/provas-anteriores", "provas anteriores já baixadas"),
]
# O que e' DA PREVISAO: fica so' na anterior, e o 00-DIFF aponta para la'.
APONTAR = [
    ("_COMUM/01-EDITAL/dossie-evidencias.md", "dossiê de evidências da previsão"),
    ("_COMUM/01-EDITAL/base-composta.json", "base composta (o que foi previsto, com a confiança)"),
    ("_COMUM/01-EDITAL/certos.json", "matérias dadas como certas e a fonte de cada uma"),
    ("_COMUM/01-EDITAL/equivalencias.json", "equivalências de nome de matéria usadas no diff"),
    ("_COMUM/01-EDITAL/edital-proxy.pdf", "edital anterior usado como proxy"),
    ("_COMUM/05-HISTORICO-CONCURSO/editais-de-referencia", "editais de referência da previsão"),
    ("_COMUM/05-HISTORICO-CONCURSO/editais-anteriores", "editais anteriores do órgão"),
]


class Recusa(Exception):
    pass


# --------------------------------------------------------------------------- #
# Arquivos
# --------------------------------------------------------------------------- #
def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def hash_da_arvore(raiz: Path) -> str:
    """Um hash que muda se QUALQUER arquivo da arvore mudar, sumir, aparecer ou
    trocar de permissao. E' a prova de que a pasta anterior ficou como estava."""
    h = hashlib.sha256()
    for p in sorted(raiz.rglob("*")):
        rel = str(p.relative_to(raiz))
        if p.is_symlink():
            h.update(f"L\0{rel}\0{os.readlink(p)}\n".encode())
        elif p.is_file():
            h.update(f"F\0{rel}\0{sha(p)}\0{p.stat().st_mode & 0o777:o}\n".encode())
        elif p.is_dir():
            h.update(f"D\0{rel}\n".encode())
    return h.hexdigest()


def recusa_do_backup_dir(nova: Path, anterior: Path, backup_dir: Path) -> str:
    """Por que este `--backup-dir` nao serve — ou "" quando serve."""
    b = backup_dir.resolve()
    for c in (nova.resolve(), anterior.resolve()):
        if b == c or c in b.parents:
            return f"fica dentro da pasta do concurso ({c.name})"
        if b in c.parents:
            return f"é um ancestral da pasta do concurso ({c.name})"
    vault = next((a for a in (anterior, *anterior.parents) if (a / ".obsidian").is_dir()), None)
    if vault is not None and vault in b.parents:
        return "fica dentro do vault"
    if b.exists() and not b.is_dir():
        return "existe e não é uma pasta"
    return ""


class Escritor:
    """Toda escrita passa por aqui: recusa qualquer destino sob a pasta anterior e
    guarda no backup, fora do vault, a versao que vai ser trocada."""

    def __init__(self, anterior: Path, nova: Path, backup_dir: Path):
        self.anterior, self.nova, self.backup_dir = anterior, nova, backup_dir
        self.manifesto: list[dict] = []

    def _checar(self, destino: Path) -> None:
        d = destino.resolve()
        if d == self.anterior or self.anterior in d.parents:
            raise Recusa(f"tentativa de escrever na pasta anterior: {destino}")
        if d != self.nova and self.nova not in d.parents:
            raise Recusa(f"tentativa de escrever fora da pasta nova: {destino}")

    def _guardar(self, destino: Path) -> None:
        rel = destino.relative_to(self.nova)
        alvo, n = self.backup_dir / rel, 1
        while alvo.exists():                       # nunca por cima de um backup
            alvo, n = self.backup_dir / f"{rel}.{n}", n + 1
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(destino, alvo)
        if sha(alvo) != sha(destino):
            raise Recusa(f"o backup de {rel} não confere")
        entrada = {"arquivo": str(rel), "backup": str(alvo.relative_to(self.backup_dir)),
                   "bytes_antes": destino.stat().st_size}
        if destino.name != CONTAS:
            entrada["sha256_antes"] = sha(destino)
        self.manifesto.append(entrada)

    def gravar(self, destino: Path, dados: bytes, modo: int | None = None) -> None:
        self._checar(destino)
        existia = destino.exists()
        if existia:
            self._guardar(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(destino.parent), prefix=".tmp-", suffix=destino.suffix)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(dados)
                f.flush()
                os.fsync(f.fileno())
            if modo is not None:
                os.chmod(tmp, modo)
            elif existia:
                shutil.copymode(destino, tmp)
            else:
                os.chmod(tmp, 0o644)
            os.replace(tmp, destino)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def fechar(self) -> str | None:
        if not self.manifesto:
            return None
        arq = self.backup_dir / "manifesto.json"
        anteriores = json.loads(arq.read_text(encoding="utf-8")) if arq.is_file() else []
        arq.write_text(json.dumps(anteriores + self.manifesto, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8")
        return str(arq)


# --------------------------------------------------------------------------- #
# Diagnostico
# --------------------------------------------------------------------------- #
def _provas_do_banco(anterior: Path) -> list[dict]:
    """O banco de questoes (concurso-simula): uma prova por JSON, com o caminho do caderno
    e o uso. JSON ilegivel entra sem caminho, para nao sumir do relatorio."""
    saida = []
    for j in sorted(anterior.glob("_COMUM/11-BANCO-QUESTOES/*.json")):
        try:
            dados = json.loads(j.read_text(encoding="utf-8"))
            prova, uso = (dados.get("prova") or {}).get("arquivo"), dados.get("uso")
        except (OSError, ValueError, AttributeError):
            prova = uso = None
        saida.append({"json": j.name, "arquivo": prova, "uso": uso})
    return saida


def camada_de_estudo(anterior: Path) -> dict:
    """O que ja' foi estudado/gerado na anterior e NAO e' da concurso-prep."""
    por_materia: Counter = Counter()
    for d in anterior.glob("*/03-APROFUNDAMENTO/*/assuntos/*/*"):
        if d.is_dir():
            por_materia[d.parts[-4]] += 1
    pacotes = list(anterior.glob("*/03-APROFUNDAMENTO/**/_fonte-notebooklm.md"))
    com_notebook = 0
    for p in pacotes:
        frente = p.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]
        if re.search(r'^notebooklm_id:\s*"?[A-Za-z0-9-]{8,}', frente, re.M):
            com_notebook += 1
    marcadas = total = 0
    for md in [*anterior.glob("*/03-MAPAS-*/*.md"), *anterior.glob("**/99-Status.md")]:
        t = md.read_text(encoding="utf-8", errors="replace")
        feitas = len(re.findall(r"^\s*- \[[xX]\]", t, re.M))
        marcadas += feitas
        total += feitas + len(re.findall(r"^\s*- \[ \]", t, re.M))
    pastas_aprof = sorted(str(d.relative_to(anterior))
                          for d in anterior.glob("*/03-APROFUNDAMENTO/*/assuntos/*/*") if d.is_dir())
    return {"aprofundamentos": sum(por_materia.values()),
            "aprofundamentos_pastas": pastas_aprof,
            "aprofundamentos_por_materia": dict(sorted(por_materia.items())),
            "pacotes_notebooklm": len(pacotes), "pacotes_com_notebook": com_notebook,
            "baralhos": len(list(anterior.glob("*/03-APROFUNDAMENTO/**/flashcards-*.md"))),
            "radar": sorted(str(p.parent.relative_to(anterior))
                            for p in anterior.glob("*/09-RADAR/radar.json")),
            # estudo por pessoa (concurso-planeja): a inscrição de cada uma, por cargo — o
            # perfil do cargo (desde a planeja 0.10.0) ou o perfil inteiro, do formato antigo
            "pessoas": [{"cargo": d.parts[-3], "pessoa": d.parts[-1], "perfil": str(perfil)}
                        for d in sorted(anterior.glob("*/10-ESTUDO/*/"))
                        for perfil in [next((d / a for a in ("perfil-do-cargo.md", "perfil.md")
                                             if (d / a).is_file()), None)]
                        if perfil is not None],
            "banco": _provas_do_banco(anterior),
            "caixas_marcadas": marcadas, "caixas": total}


def pendencias_de_outras_skills(estudo: dict, nova_nome: str, anterior: Path | None = None,
                                alvo: Path | None = None) -> list[dict]:
    """O que esta' fora do alcance deste script, com quem resolve. Honesto sobre o
    que ainda nao tem ferramenta: comando `null` = nao existe script para isso.
    `alvo` e' a pasta nova (pode ainda nao existir, no diagnostico)."""
    p = []
    faltam_aprof = [r for r in estudo.get("aprofundamentos_pastas") or []
                    if alvo is None or not (alvo / r).is_dir()]
    if faltam_aprof:
        skills = Path(__file__).resolve().parents[2]
        cont = skills / "concurso-planeja" / "scripts" / "continuidade.py"
        transp = skills / "concurso-aprofunda" / "scripts" / "transportar_aprofundamento.py"
        destino = alvo if alvo is not None else "<pasta nova>"
        cargos = (sorted(x.name for x in alvo.iterdir()
                         if x.is_dir() and not x.name.startswith(("_", ".")))
                  if alvo is not None and alvo.is_dir() else []) or ["<CARGO>"]
        cmds = [f"python3 {cont if cont.is_file() else '<skill concurso-planeja>/scripts/continuidade.py'}"
                f" --concurso-dir {destino} --cargo {c}" for c in cargos]
        cmds.append(f"python3 {transp if transp.is_file() else '<skill concurso-aprofunda>/scripts/transportar_aprofundamento.py'}"
                    f" --concurso-dir {destino}")
        p.append({"skill": "concurso-aprofunda",
                  "o_que": f"levar {len(faltam_aprof)} aprofundamento(s) e os baralhos para "
                           f"{nova_nome}, por cópia com troca do identificador do concurso e "
                           "do tópico de cada assunto (`transportar_aprofundamento.py`); antes, "
                           "a tabela de equivalência dos tópicos de cada cargo (`continuidade.py`, "
                           "da concurso-planeja). As aferições ficam na anterior",
                  "comando": "\n".join(cmds),
                  "motivo": "um comando por cargo e depois o transporte, todos simulando por "
                            "padrão (--aplicar grava); tópico com par só provável ou sem par "
                            "vira pendência no JSON do transporte, e o assunto fica na anterior"})
    if estudo["pacotes_com_notebook"]:
        p.append({"skill": "concurso-notebooklm",
                  "o_que": f"{estudo['pacotes_com_notebook']} pacote(s) apontam para notebook "
                           "já criado: o pacote levado para a pasta nova herda o notebook, mas o "
                           "nome da fonte dentro dele continua o antigo",
                  "comando": None, "motivo": "acerto manual no NotebookLM"})
    radar_ja_levado = alvo is not None and any(alvo.glob("*/09-RADAR/radar.json"))
    if estudo["radar"] and not radar_ja_levado:
        script = Path(__file__).resolve().parents[2] / "concurso-radar" / "scripts" / "radar_transportar.py"
        p.append({"skill": "concurso-radar",
                  "o_que": f"o radar continua rodando na pasta anterior ({', '.join(estudo['radar'])})"
                           f" e segue avisando; levá-lo para {nova_nome} é da concurso-radar "
                           "(`radar_transportar.py`: copia a linha do tempo, as notas e o estado "
                           "trocando o identificador; daí em diante a anterior é pulada)",
                  "comando": (f"python3 {script if script.is_file() else '<skill concurso-radar>/scripts/radar_transportar.py'}"
                              f" --anterior {anterior if anterior is not None else '<pasta anterior>'}"
                              f" --nova {alvo if alvo is not None else '<pasta nova>'}"),
                  "motivo": "simula por padrão (--aplicar grava); rodar na máquina do job "
                            "diário, que é onde mora o estado do radar"})
    faltam = [x for x in estudo.get("pessoas") or []
              if alvo is None or not (alvo / x["cargo"] / "10-ESTUDO" / x["pessoa"]
                                      / "perfil-do-cargo.md").is_file()]
    if faltam:
        script = Path(__file__).resolve().parents[2] / "concurso-planeja" / "scripts" / "iniciar_pessoa.py"
        cmds = []
        for x in faltam:
            cargo = x["cargo"] if alvo is not None and (alvo / x["cargo"]).is_dir() else "<CARGO da nova>"
            origem = x.get("perfil") or "<perfil do cargo da anterior>"
            cmds.append(f"python3 {script if script.is_file() else '<skill concurso-planeja>/scripts/iniciar_pessoa.py'}"
                        f" --concurso-dir {alvo if alvo is not None else '<pasta nova>'}"
                        f" --cargo {cargo} --pessoa {x['pessoa']} --copiar-respostas-de {origem}")
        p.append({"skill": "concurso-planeja",
                  "o_que": f"{len(faltam)} pessoa(s) com perfil de estudo na anterior "
                           f"({', '.join(x['cargo'] + '/' + x['pessoa'] for x in faltam)}): o "
                           f"perfil do cargo nasce em {nova_nome} trazendo as respostas, e as "
                           "matérias novas do edital ficam para a pessoa responder (os planos e o "
                           "perfil da pessoa moram em _PESSOAS/ e não mudam)",
                  "comando": "\n".join(cmds),
                  "motivo": "um comando por pessoa, simulação por padrão (--aplicar grava); "
                            "se o cargo mudou de nome no edital, troque o --cargo"})
    banco = [x for x in estudo.get("banco") or []
             if alvo is None or not (alvo / "_COMUM" / "11-BANCO-QUESTOES" / x["json"]).is_file()]
    if banco:
        script = Path(__file__).resolve().parents[2] / "concurso-simula" / "scripts" / "extrair_banco.py"
        destino = alvo if alvo is not None else Path("<pasta nova>")
        cmds = [f"python3 {script if script.is_file() else '<skill concurso-simula>/scripts/extrair_banco.py'}"
                f" --concurso-dir {destino} --prova {destino / x['arquivo'] if x['arquivo'] else '<caderno>'}"
                f" --uso {x['uso'] or '<uso>'}" for x in banco]
        p.append({"skill": "concurso-simula",
                  "o_que": f"{len(banco)} prova(s) no banco de questões da anterior "
                           f"({', '.join(Path(x['json']).stem for x in banco)}): o banco nasce em "
                           f"{nova_nome} reextraído das provas copiadas, e o vínculo de cada "
                           "questão a um tópico é refeito sobre os mapas oficiais — o id de "
                           "tópico muda quando o título do tópico muda",
                  "comando": "\n".join(cmds),
                  "motivo": "um comando por prova, com o uso que ela tinha; simula por padrão "
                            "(--aplicar grava); depois, vincular.py preparar/aplicar"})
    if estudo["caixas_marcadas"]:
        p.append({"skill": "concurso-prep",
                  "o_que": f"{estudo['caixas_marcadas']} de {estudo['caixas']} caixa(s) marcadas "
                           "nos mapas/status da anterior: migração assistida de progresso "
                           "(regra do SKILL.md, por arquivo de matéria)",
                  "comando": None, "motivo": "juízo do agente, com o 00-DIFF em mãos"})
    p.append({"skill": "concurso-publica",
              "o_que": f"reconstruir e publicar o site para {nova_nome} aparecer (a prevista "
                       "continua publicada, como prevista)",
              "comando": None, "motivo": "deploy é sincronização: reconstrói todos os concursos"})
    return p


def ids_de_materia(meta_ant: dict, v2: Path) -> dict:
    """Que `materia_id` da anterior a versao nova reaproveita, e quantos sao novos.

    Id reaproveitado e' o que mantem mapa, aprofundamento e site apontando para a
    mesma materia. Id novo num edital parseado e' PROPOSTA: confirmar antes de gerar.
    """
    meta2 = de.carregar_meta_completo(v2)
    brutas = [m for m in meta2.get("materias") or [] if isinstance(m, dict)]
    for lista in (meta2.get("materias_por_cargo") or {}).values():
        brutas.extend(m for m in lista or [] if isinstance(m, dict))
    declarados_ant = set(mid.carregar_declarados(meta_ant).values())
    reusados, novos, propostos = set(), set(), []
    for m in brutas:
        nome = (m.get("nome") or "").strip()
        if not nome:
            continue
        if m.get("materia_id"):
            (reusados if m["materia_id"] in declarados_ant else novos).add(m["materia_id"])
            continue
        r = mid.analisar([nome], meta_ant)[0]
        if r["origem"] == "novo":
            if r["materia_id"] not in novos:
                novos.add(r["materia_id"])
                propostos.append({"nome": nome, "materia_id": r["materia_id"]})
        else:
            reusados.add(r["materia_id"])
    return {"reusados": sorted(reusados), "n_novos": len(novos),
            "novos_a_confirmar": propostos}


def resumo_do_diff(d: dict) -> dict:
    """O diff sem as listas de topico: cabe na saida. O detalhe vai para o 00-DIFF."""
    pv = d.get("previsto") or {}
    return {
        "resumo": d.get("resumo"), "mapa_cargos": d.get("mapa_cargos"),
        "cargos_removidos": d.get("cargos_removidos"), "cargos_novos": d.get("cargos_novos"),
        "por_cargo": {c: dict(v["resumo"], comparado_com=v.get("comparado_com"))
                      for c, v in (d.get("por_cargo") or {}).items()},
        "estrutural": d.get("estrutural"),
        "previsto": None if not pv else {
            "resumo": pv["resumo"], "estimativas": pv["estimativas"],
            "equivalencias": pv["equivalencias"],
            "materias": [{"materia": m["materia"], "materia_id": m["materia_id"],
                          "confianca": m["confianca"], "confirmada": m["confirmada"],
                          "casou_com": [c["nome"] for c in m["casou_com"]], **m["resumo"]}
                         for m in pv["materias"]],
            "materias_novas": [{"nome": m["nome"], "n_topicos": m["n_topicos"]}
                               for m in pv["materias_novas"]],
            "candidatas_a_equivalencia": pv["candidatas_a_equivalencia"]},
    }


def contagem_para_o_meta(d: dict) -> dict:
    pv = d.get("previsto")
    if pv:
        r = pv["resumo"]
        return {k: r[k] for k in ("materias", "confirmadas", "n_topicos", "n_mantidos",
                                  "n_alterados", "n_movidos", "n_nao_confirmados",
                                  "n_materias_novas")}
    return dict(d.get("resumo") or {})


# --------------------------------------------------------------------------- #
# 00-DIFF
# --------------------------------------------------------------------------- #
def _cel(texto) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ").strip()


def _valor(v) -> str:
    if v is None:
        return "—"
    if v is True:
        return "sim"
    if v is False:
        return "não"
    return _cel(v)


def _cargos(lista: list[str], todos: bool) -> str:
    return "todos" if todos else ", ".join(lista) or "—"


def render_relatorio(anterior: Path, nova: Path, d: dict, estudo: dict,
                     pendencias: list[dict]) -> str:
    """O miolo do 00-DIFF (entre as marcas). Deterministico: mesmo diff, mesmo texto
    — sem data, para a segunda passada nao achar o que mudar."""
    L: list[str] = []
    a = L.append
    pv = d.get("previsto")
    mc = d.get("mapa_cargos") or {}

    a(f"- **Versão anterior** ({versoes.rotulo(anterior)}, intacta): "
      f"[[{anterior.name}/00-INDICE|{anterior.name}]]")
    a(f"- **Versão atual** ({versoes.proximo_rotulo(anterior)}): "
      f"[[{nova.name}/00-INDICE|{nova.name}]]")
    a("")

    if pv:
        r = pv["resumo"]
        a("## O que foi previsto se confirmou?")
        a("")
        a("| Confiança | Matérias confirmadas | Tópicos | 🟢 mantidos | 🔀 alterados "
          "| ↪ em outra matéria | ❔ não confirmados |")
        a("|---|---|---|---|---|---|---|")
        for conf, c in r["por_confianca"].items():
            a(f"| {de.ROTULO_CONFIANCA.get(conf, conf)} | {c['confirmadas']} de {c['materias']} "
              f"| {c['n_topicos']} | {c['n_mantidos']} | {c['n_alterados']} | {c['n_movidos']} "
              f"| {c['n_nao_confirmados']} |")
        a(f"| **Total** | **{r['confirmadas']} de {r['materias']}** | {r['n_topicos']} "
          f"| {r['n_mantidos']} | {r['n_alterados']} | {r['n_movidos']} | {r['n_nao_confirmados']} |")
        a("")
        a(f"Matérias do edital que **não estavam previstas**: {r['n_materias_novas']}.")
        a("")
        a("**Como ler.** 🟢 continua valendo como está. 🔀 é o mesmo tema com outra redação: "
          "revisar. ↪ está no edital, mas em OUTRA matéria: não é para parar de estudar. "
          "❔ não apareceu no edital: parar, salvo se for o caso de um par listado em "
          "\"Pode ser a mesma matéria\".")
        a("")
        a("## Matéria a matéria")
        a("")
        a("| Matéria prevista | Confiança | Confirmada | No edital como | Cargos "
          "| 🟢 | 🔀 | ↪ | ❔ | 🆕 |")
        a("|---|---|---|---|---|---|---|---|---|---|")
        for m in pv["materias"]:
            s = m["resumo"]
            como = "; ".join(sorted({c["nome"] for c in m["casou_com"]})) or "—"
            a(f"| {_cel(m['materia'])} | {de.ROTULO_CONFIANCA.get(m['confianca'], m['confianca'] or '—')} "
              f"| {'✅' if m['confirmada'] else '❌'} | {_cel(como)} "
              f"| {_cargos(m['cargos'], m['em_todos_os_cargos'])} | {s['n_mantidos']} "
              f"| {s['n_alterados']} | {s['n_movidos']} | {s['n_nao_confirmados']} | {s['n_novos']} |")
        a("")
        for m in pv["materias"]:
            if not (m["alterados"] or m["movidos"] or m["nao_confirmados"] or m["novos"]):
                continue
            a(f"### {m['materia']}")
            a("")
            for t in m["alterados"]:
                a(f"- 🔀 {t['de']} → **{t['para']}**")
            for t in m["movidos"]:
                a(f"- ↪ {t['topico']} — agora em *{t['para_materia']}*")
            for t in m["nao_confirmados"]:
                a(f"- ❔ {t}")
            for t in m["novos"]:
                a(f"- 🆕 {t['topico']}")
            a("")
        if pv["materias_novas"]:
            a("## Matérias do edital que não estavam previstas")
            a("")
            a("| Matéria | Tipo | Cargos | Tópicos |")
            a("|---|---|---|---|")
            n_cargos = len(d.get("por_cargo") or {})
            for m in pv["materias_novas"]:
                a(f"| {_cel(m['nome'])} | {_valor(m.get('tipo'))} "
                  f"| {_cargos(m['cargos'], len(m['cargos']) == n_cargos)} | {m['n_topicos']} |")
            a("")
        if pv["candidatas_a_equivalencia"]:
            a("## Pode ser a mesma matéria (decidir)")
            a("")
            a("Pares que o diff NÃO casou, mas que se parecem. Se forem a mesma matéria, "
              "declare em `equivalencias.json` e rode de novo: o que hoje está em ❔ muda.")
            a("")
            for c in pv["candidatas_a_equivalencia"]:
                a(f"- {' ⇄ '.join(c['nomes'])} — parecidas por {c['motivo']} "
                  f"(nome {c['nome']}, conteúdo {c['conteudo']})")
            a("")
        if pv["estimativas"]:
            a("## Estimativas conferidas")
            a("")
            a("| O que | Previsto | Edital | |")
            a("|---|---|---|---|")
            sem_par = []
            for e in pv["estimativas"]:
                if e["confirmada"] is None:
                    sem_par.append(e["campo"])
                    continue
                dif = f" ({e['diferenca_dias']:+d} dias)" if e.get("diferenca_dias") else ""
                a(f"| {_cel(e['campo'])} | {_valor(e['previsto'])} | {_valor(e['oficial'])} "
                  f"| {'✅ confirmada' if e['confirmada'] else '❌ diferente' + dif} |")
            if sem_par:
                a("")
                a("Sem par no edital parseado (nada se afirma): " + ", ".join(sem_par) + ".")
            a("")

    if mc.get("mapa"):
        a("## Cargos")
        a("")
        for c1, c2s in mc["mapa"].items():
            a(f"- `{c1}` → {', '.join(f'`{c}`' for c in c2s)}")
        if mc.get("origem") == "automatico":
            a("")
            a("O cargo previsto era provisório e foi comparado com **todos** os do edital: os "
              "números por cargo abaixo são alternativos (um por escolha de cargo) e não se somam.")
        a("")
    if d.get("por_cargo"):
        if not mc.get("mapa"):
            a("## Cargos")
            a("")
        a("| Cargo | 🟢 mantidos | 🔴 fora | 🆕 novos | 🔀 alterados |")
        a("|---|---|---|---|---|")
        for c, v in d["por_cargo"].items():
            s = v["resumo"]
            a(f"| {c} | {s['n_mantidos']} | {s['n_removidos']} | {s['n_novos']} | {s['n_alterados']} |")
        a("")
    for rot, lista in (("saíram", d.get("cargos_removidos")), ("entraram", d.get("cargos_novos"))):
        if lista:
            a(f"Cargos que {rot}: {', '.join(lista)}.")
            a("")

    estimados = {e["campo"] for e in (pv or {}).get("estimativas", [])}
    estrut = [e for e in d.get("estrutural") or [] if not e.get("estimativa")
              and e["campo"] not in estimados]
    if estrut:
        a("## Estrutura do concurso: o que o edital trouxe")
        a("")
        a("| Campo | Antes | Agora |")
        a("|---|---|---|")
        for e in estrut:
            a(f"| {_cel(e['campo'])} | {_valor(e.get('de'))} | {_valor(e.get('para'))} |")
        a("")

    ficou = [(rel, rot) for rel, rot in APONTAR if (anterior / rel).exists()]
    if ficou:
        a("## O que ficou só na versão anterior")
        a("")
        a("É a base da previsão; não é copiada.")
        a("")
        for rel, rot in ficou:
            alvo = anterior / rel
            if alvo.is_dir():
                a(f"- {rot}: `{anterior.name}/{rel}/` ({sum(1 for x in alvo.rglob('*') if x.is_file())} arquivo(s))")
            else:
                link = f"{anterior.name}/{rel[:-3] if rel.endswith('.md') else rel}"
                a(f"- [[{link}|{rot}]]")
        a("")

    a("## O estudo já feito")
    a("")
    if estudo["aprofundamentos"]:
        por = ", ".join(f"{k} {v}" for k, v in estudo["aprofundamentos_por_materia"].items())
        a(f"- {estudo['aprofundamentos']} aprofundamento(s) e {estudo['baralhos']} baralho(s) "
          f"continuam na versão anterior ({por}); levá-los para a nova é da "
          "concurso-aprofunda (`transportar_aprofundamento.py`, depois da tabela de "
          "equivalência dos tópicos).")
    else:
        a("- Não há aprofundamento na versão anterior.")
    a(f"- Caixas marcadas nos mapas e no status da anterior: {estudo['caixas_marcadas']} "
      f"de {estudo['caixas']}.")
    if estudo["radar"]:
        a("- O radar de notícias continua rodando na versão anterior.")
    a("")
    a("## Pendências de outras skills")
    a("")
    for p in pendencias:
        a(f"- **{p['skill']}** — {p['o_que']}. *{p['motivo']}.*")
    return "\n".join(L).rstrip("\n")


def montar_arquivo_do_diff(anterior: Path, nova: Path, regiao: str) -> str:
    """Arquivo novo: moldura do template + a regiao. So' na criacao."""
    campos = {
        "{ANTERIOR}": anterior.name, "{NOVA}": nova.name,
        "{VERSAO_ANTERIOR}": versoes.rotulo(anterior),
        "{VERSAO_ATUAL}": versoes.proximo_rotulo(anterior),
        "{DATA_RECONCILIACAO}": date.today().isoformat(),
        "{RELATORIO}": f"{MARCA_INI}\n{regiao}\n{MARCA_FIM}",
    }
    texto = TEMPLATE.read_text(encoding="utf-8")
    for k, v in campos.items():
        texto = texto.replace(k, v)
    return texto


# --------------------------------------------------------------------------- #
# Plano
# --------------------------------------------------------------------------- #
def planejar_copias(anterior: Path, nova: Path, forcar: bool) -> list[dict]:
    ops = []
    for rel, porque in COPIAR:
        origem = anterior / rel
        if origem.is_file():
            arquivos = [origem]
        elif origem.is_dir():
            arquivos = sorted(p for p in origem.rglob("*") if p.is_file()
                              and p.name not in NAO_COPIAR
                              and not p.name.endswith(SUFIXOS_DE_SOBRA))
        else:
            continue
        for arq in arquivos:
            r = arq.relative_to(anterior)
            destino = nova / r
            op = {"tipo": "copiar", "arquivo": str(r), "porque": porque, "motivo": ""}
            if not destino.exists():
                op["status"] = "A-FAZER"
            elif sha(destino) == sha(arq):
                op["status"] = "JA-OK"
            elif forcar:
                op["status"] = "A-FAZER"
                op["motivo"] = "diferente na pasta nova; --forcar troca (o da nova vai para o backup)"
            else:
                op["status"] = "CONFLITO"
                op["motivo"] = ("já existe na pasta nova com outro conteúdo: fica o da nova "
                                "(--forcar troca, com backup)")
            if arq.name != CONTAS:                 # das contas, nem o hash
                op["sha256"] = sha(arq)
            ops.append(op)
    return ops


def planejar_meta(anterior: Path, nova: Path, d: dict) -> tuple[dict, dict]:
    meta = versoes.ler_meta(nova)
    quer = {"pasta": nova.name, "versao": versoes.proximo_rotulo(anterior),
            "reconciliado_de": anterior.name, "reconciliacao": contagem_para_o_meta(d)}
    falta = {k: v for k, v in quer.items() if meta.get(k) != v}
    if not meta.get("data_reconciliacao"):
        falta["data_reconciliacao"] = date.today().isoformat()
    op = {"tipo": "meta", "arquivo": ".meta.json", "porque": "amarrar a versão nova à anterior",
          "status": "A-FAZER" if falta else "JA-OK", "motivo": "",
          "campos": sorted(falta)}
    return op, falta


def planejar_diff(nova: Path, regiao: str, forcar: bool) -> dict:
    arq = nova / ARQ_DIFF
    op = {"tipo": "diff", "arquivo": ARQ_DIFF, "porque": "relatório do que mudou", "motivo": ""}
    if not arq.exists():
        op["status"] = "A-FAZER"
        return op
    texto = arq.read_text(encoding="utf-8")
    m = REGIAO_RE.search(texto)
    if m is None:
        op["status"] = "A-FAZER" if forcar else "CONFLITO"
        op["motivo"] = ("já existe sem as marcas do script: não toco "
                        "(--forcar substitui o arquivo, com backup)")
    elif m.group(0) == f"{MARCA_INI}\n{regiao}\n{MARCA_FIM}":
        op["status"] = "JA-OK"
    else:
        op["status"] = "A-FAZER"
        op["motivo"] = "o miolo entre as marcas mudou; o que está fora delas fica como está"
    return op


def planejar(anterior: Path, nova: Path, d: dict, regiao: str, fases: set[str],
             forcar: bool) -> tuple[list[dict], dict]:
    ops, falta = [], {}
    if "documentos" in fases:
        ops += planejar_copias(anterior, nova, forcar)
    if "meta" in fases:
        op, falta = planejar_meta(anterior, nova, d)
        ops.append(op)
    if "diff" in fases:
        ops.append(planejar_diff(nova, regiao, forcar))
    return ops, falta


def executar(ops: list[dict], falta_no_meta: dict, anterior: Path, nova: Path,
             regiao: str, esc: Escritor) -> None:
    for op in ops:
        if op["status"] != "A-FAZER":
            continue
        destino = nova / op["arquivo"]
        if op["tipo"] == "copiar":
            origem = anterior / op["arquivo"]
            esc.gravar(destino, origem.read_bytes(), modo=origem.stat().st_mode & 0o777)
        elif op["tipo"] == "meta":
            meta = versoes.ler_meta(nova)
            meta.update(falta_no_meta)
            esc.gravar(destino, (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        elif op["tipo"] == "diff":
            bloco = f"{MARCA_INI}\n{regiao}\n{MARCA_FIM}"
            if destino.exists() and REGIAO_RE.search(destino.read_text(encoding="utf-8")):
                texto = REGIAO_RE.sub(lambda _: bloco, destino.read_text(encoding="utf-8"), count=1)
            else:
                texto = montar_arquivo_do_diff(anterior, nova, regiao)
            esc.gravar(destino, texto.encode("utf-8"))


# --------------------------------------------------------------------------- #
# Entrada
# --------------------------------------------------------------------------- #
def recusas_de_entrada(a, anterior: Path, nova: Path | None, meta_ant: dict) -> list[str]:
    r = []
    if not meta_ant:
        return [f"a pasta anterior não tem .meta.json legível: {anterior}"]
    if not versoes.eh_prevista(anterior, meta_ant):
        r.append("a pasta anterior não é uma versão prevista: retificação (oficial → "
                 "retificado) ainda não é feita por este script — siga o CASO B do SKILL.md")
    if nova is None:
        if a.aplicar:
            r.append("--aplicar exige --nova: com --edital-parsed só há diagnóstico")
        if a.so and a.so != "diagnostico":
            r.append(f"--so {a.so} exige --nova")
        if not a.edital_parsed.is_file():
            r.append(f"edital parseado não encontrado: {a.edital_parsed}")
    else:
        if nova == anterior:
            r.append("--nova é a própria pasta anterior")
        elif anterior in nova.parents or nova in anterior.parents:
            r.append("uma pasta está dentro da outra")
        elif nova.parent != anterior.parent:
            r.append("a pasta nova tem de ficar AO LADO da anterior (mesma pasta-mãe): é "
                     "assim que a cadeia de versões se acha")
        meta_nova = versoes.ler_meta(nova)
        if not meta_nova:
            r.append("a pasta nova não tem .meta.json legível: gere a versão oficial antes "
                     "(as 10 etapas, no modo oficial)")
        else:
            if versoes.eh_prevista(nova, meta_nova):
                r.append("a pasta nova também é uma versão prevista")
            dona = meta_nova.get("reconciliado_de")
            if dona and dona != anterior.name:
                r.append(f"a pasta nova já declara outra antecessora ({dona})")
        if a.nome_novo and a.nome_novo != nova.name:
            r.append(f"--nome-novo ({a.nome_novo}) não é o nome de --nova ({nova.name})")
    outras = [p.name for p in versoes.sucessoras(anterior) if nova is None or p != nova]
    if outras:
        r.append(f"a pasta anterior já foi substituída por {', '.join(outras)}: a versão viva é "
                 "essa, e é a partir dela que se reconcilia")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reconcilia a versão oficial com a prevista "
                                             "(simulação por padrão)")
    ap.add_argument("--anterior", required=True, type=Path, help="a pasta da versão prevista")
    alvo = ap.add_mutually_exclusive_group(required=True)
    alvo.add_argument("--edital-parsed", type=Path,
                      help="edital oficial já parseado: só diagnóstico, antes de gerar a pasta")
    alvo.add_argument("--nova", type=Path, help="a pasta oficial já gerada, ao lado da anterior")
    ap.add_argument("--nome-novo", help="nome da pasta oficial (o padrão é proposto)")
    ap.add_argument("--mapa-cargos", action="append", default=[], metavar="V1=V2[,V2b]",
                    help="quem virou quem, quando o cargo mudou de nome (repetível)")
    ap.add_argument("--equivalencias", type=Path, help="equivalências de nome de matéria")
    ap.add_argument("--so", choices=FASES, help="só esta fase (padrão: todas)")
    ap.add_argument("--aplicar", action="store_true", help="grava de fato")
    ap.add_argument("--forcar", action="store_true",
                    help="troca o que já existe diferente na pasta nova (com backup)")
    ap.add_argument("--backup-dir", type=Path, help="fora do vault; padrão em ~/.local/share")
    ap.add_argument("--relatorio", type=Path, help="grava este JSON também num arquivo")
    a = ap.parse_args(argv)

    anterior = a.anterior.resolve()
    nova = a.nova.resolve() if a.nova else None
    meta_ant = versoes.ler_meta(anterior)
    saida: dict = {"aplicado": False, "recusado": [], "avisos": []}

    def fim(codigo: int) -> int:
        texto = json.dumps(saida, ensure_ascii=False, indent=1)
        if a.relatorio and not saida["recusado"]:
            a.relatorio.parent.mkdir(parents=True, exist_ok=True)
            a.relatorio.write_text(texto + "\n", encoding="utf-8")
        print(texto)
        return codigo

    saida["recusado"] = recusas_de_entrada(a, anterior, nova, meta_ant)
    backup_dir = (a.backup_dir or RAIZ_PADRAO_DO_BACKUP
                  / f"{date.today().isoformat()}-reconciliacao"
                  / (nova.name if nova else "sem-pasta-nova")).resolve()
    if nova is not None:
        motivo = recusa_do_backup_dir(nova, anterior, backup_dir)
        if motivo:
            saida["recusado"].append(f"--backup-dir {motivo}: o backup fica fora do vault")
    if a.relatorio:
        rel = a.relatorio.resolve()
        if any(c == rel.parent or c in rel.parents for c in (anterior, nova) if c):
            saida["recusado"].append("--relatorio fica fora das pastas dos concursos")
    if saida["recusado"]:
        return fim(SAIDA_RECUSADO)

    v2 = nova if nova is not None else a.edital_parsed.resolve()
    meta_v2 = de.carregar_meta_completo(v2)
    d = de.comparar(anterior, v2, mapa_cargos=a.mapa_cargos or None,
                    equivalencias=a.equivalencias)
    if d.get("erros"):
        saida["recusado"] = [f"mapa de cargos: {e}" for e in d["erros"]]
        return fim(SAIDA_RECUSADO)

    proposta = versoes.propor_nome(anterior, meta_v2)
    nome_novo = nova.name if nova else (a.nome_novo or proposta["nome"])
    if proposta["aviso"] and not a.nome_novo:
        saida["avisos"].append(proposta["aviso"])
    if nova is not None and proposta["nome"] and nova.name != proposta["nome"] and not a.nome_novo:
        saida["avisos"].append(f"a pasta nova se chama {nova.name}; o nome proposto era "
                               f"{proposta['nome']} ({proposta['motivo']})")
    if nova is None and nome_novo and (anterior.parent / nome_novo).exists():
        saida["avisos"].append(f"já existe uma pasta {nome_novo} ao lado da anterior")

    h1, h2 = meta_ant.get("edital_hash"), meta_v2.get("edital_hash")
    if h1 and h2:
        edital = {"veredito": "IDENTICO" if h1 == h2 else "DIFERENTE"}
    else:
        edital = {"veredito": "NAO-VERIFICADO",
                  "motivo": "sem `edital_hash` " + ("na anterior" if not h1 else "na versão nova")
                            + (" (previsão por base composta não tem edital próprio)"
                               if not h1 and meta_ant.get("base_previsao") else "")}

    estudo = camada_de_estudo(anterior)
    pendencias = pendencias_de_outras_skills(
        estudo, nome_novo or "a pasta nova", anterior,
        nova if nova is not None else (anterior.parent / nome_novo if nome_novo else None))
    ids = ids_de_materia(meta_ant, v2)
    if ids["novos_a_confirmar"]:
        saida["avisos"].append(f"{len(ids['novos_a_confirmar'])} `materia_id` são PROPOSTA: "
                               "confirme com o dono antes de gerar a pasta oficial")
    mc = d.get("mapa_cargos") or {}
    if mc.get("origem") == "automatico":
        saida["avisos"].append("cargo previsto comparado com todos os do edital "
                               "(mapa automático): os números por cargo são alternativos")

    sha_antes = hash_da_arvore(anterior)
    saida.update({
        "caso": "A (previsto → oficial)",
        "anterior": {"pasta": anterior.name, "versao": versoes.rotulo(anterior, meta_ant),
                     "sha_da_arvore": sha_antes, "intacta": True},
        "nova": {"pasta": nome_novo, "existe": nova is not None,
                 "versao": versoes.proximo_rotulo(anterior, meta_ant),
                 "nome_proposto": proposta["nome"], "motivo_do_nome": proposta["motivo"]},
        "edital": edital, "materia_ids": ids, "diff": resumo_do_diff(d),
        "estudo_na_anterior": estudo, "pendencias_de_outras_skills": pendencias,
        "operacoes": [], "contagem": {}, "backup_dir": None, "manifesto": None,
    })

    fases = set(FASES) if not a.so else {a.so}
    if nova is None or fases == {"diagnostico"}:
        return fim(SAIDA_OK)
    if edital["veredito"] == "IDENTICO":
        saida["avisos"].append("o edital da versão nova é idêntico ao da anterior: "
                               "nada a reconciliar")
        return fim(SAIDA_OK)

    regiao = render_relatorio(anterior, nova, d, estudo, pendencias)
    ops, falta = planejar(anterior, nova, d, regiao, fases, a.forcar)
    saida["operacoes"] = ops
    saida["contagem"]["antes"] = dict(Counter(o["status"] for o in ops))
    if not a.aplicar:
        return fim(SAIDA_OK)

    esc = Escritor(anterior, nova, backup_dir)
    try:
        executar(ops, falta, anterior, nova, regiao, esc)
    except Recusa as e:
        saida["recusado"] = [str(e)]
        saida["manifesto"] = esc.fechar()
        return fim(SAIDA_RECUSADO)
    saida["aplicado"] = True
    saida["manifesto"] = esc.fechar()
    saida["backup_dir"] = str(backup_dir) if esc.manifesto else None

    # Medir: o que era A-FAZER tem de ter virado JA-OK, e a anterior tem de estar igual.
    d2 = de.comparar(anterior, nova, mapa_cargos=a.mapa_cargos or None,
                     equivalencias=a.equivalencias)
    depois, _ = planejar(anterior, nova, d2, render_relatorio(anterior, nova, d2, estudo, pendencias),
                         fases, forcar=False)
    saida["contagem"]["depois"] = dict(Counter(o["status"] for o in depois))
    feitas = {o["arquivo"] for o in ops if o["status"] == "A-FAZER"}
    nao_fechou = [o["arquivo"] for o in depois if o["arquivo"] in feitas and o["status"] != "JA-OK"]
    saida["anterior"]["intacta"] = hash_da_arvore(anterior) == sha_antes
    if nao_fechou or not saida["anterior"]["intacta"]:
        saida["divergiu"] = {"nao_fechou": nao_fechou,
                             "anterior_mudou": not saida["anterior"]["intacta"]}
        return fim(SAIDA_DIVERGIU)
    return fim(SAIDA_OK)


if __name__ == "__main__":
    sys.exit(main())

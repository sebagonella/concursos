#!/usr/bin/env python3
"""Suíte da concurso-planeja. Roda standalone (`python3 scripts/tests/test_smoke.py`) e
também com pytest.

As fixtures espelham a saída real da concurso-prep, não uma invenção: o `.meta.json` do
BB_2027_PREVISTO (dois cargos que dividem as matérias básicas, `cargos_ids` por matéria,
`cargos_gerados` com o nome completo, a discursiva como objeto e a duração escrita como o
edital a escreve) e o da versão leve da ANPD (`gerado_sem` com "pasta do cargo"). Os
nomes de pessoa são sempre `PESSOA-A`, `PESSOA-B`: nome real só no vault.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True      # o repositório não aceita __pycache__

AQUI = Path(__file__).resolve().parent
SCRIPTS = AQUI.parent
sys.path.insert(0, str(SCRIPTS))

import iniciar_pessoa                                       # noqa: E402
import perfil                                               # noqa: E402
import planeja_comum                                        # noqa: E402

CONCURSO = "BB_2027_PREVISTO"
CARGO = "AGENTE-COMERCIAL"


def checar(cond, msg, extra=""):
    if not cond:
        raise AssertionError(f"{msg}\n{extra}" if extra else msg)


def meta_bb(discursiva: bool = True) -> dict:
    """Recorte fiel do .meta.json do BB_2027_PREVISTO (chaves e formas reais)."""
    def mat(mid, nome, cargos, tipo="gerais"):
        return {"materia_id": mid, "nome": nome, "cargos_ids": cargos, "tipo": tipo,
                "questoes": None, "subitem_edital": "Anexo III", "topicos": ["1 - tópico"]}
    ambos = ["AGENTE-COMERCIAL", "AGENTE-DE-TECNOLOGIA"]
    return {
        "orgao": "Banco do Brasil S.A.", "orgao_sigla": "BB", "banca": "Fundação Cesgranrio",
        "modo": "previsto", "versao": "V1-PREVISTO", "cargo": "Escriturário - Agente de Tecnologia",
        "cargo_slug": "AGENTE-DE-TECNOLOGIA",
        "cargos_gerados": [
            {"nome_completo": "Escriturário - Nome de Relacionamento: Agente de Tecnologia",
             "slug": "AGENTE-DE-TECNOLOGIA"},
            {"nome_completo": "Escriturário - Nome de Relacionamento: Agente Comercial",
             "slug": "AGENTE-COMERCIAL", "horas_dia": 4, "dias_semana": 6},
        ],
        "estrutura_prova": {
            "duracao_total": "5 horas (provas objetivas e de Redação no mesmo período)",
            "objetiva": {"presente": True, "total_questoes": 70},
            "discursiva": {"presente": discursiva, "nome": "Prova de Redação (2ª Etapa)"},
        },
        "materias": [
            mat("lingua-portuguesa", "Língua Portuguesa", ambos),
            mat("matematica", "Matemática", ambos),
            mat("probabilidade-estatistica", "Probabilidade e Estatística",
                ["AGENTE-DE-TECNOLOGIA"], "especificos_cargo"),
            mat("conhecimentos-bancarios", "Conhecimentos Bancários", ambos, "especificos_comuns"),
            mat("tecnologia-da-informacao", "Tecnologia da Informação",
                ["AGENTE-DE-TECNOLOGIA"], "especificos_cargo"),
            mat("vendas-e-negociacao", "Vendas e Negociação", ["AGENTE-COMERCIAL"],
                "especificos_cargo"),
        ],
    }


def meta_anpd_leve() -> dict:
    return {"orgao": "Agência Nacional de Proteção de Dados", "orgao_sigla": "ANPD",
            "banca": "Cebraspe", "modo": "previsto", "versao": "V1-PREVISTO",
            "cargo_slug": "ESPECIALISTA", "cargos_gerados": [],
            "gerado_sem": ["mapas de matéria", "cronograma", "análise de banca",
                           "pasta do cargo", "sinergia"],
            "estrutura_prova": {"objetiva": {"total_questoes": 120, "duracao_horas": None},
                                "estimada": True, "discursiva": {"presente": True}},
            "materias": [{"materia_id": "protecao-dados-pessoais",
                          "nome": "Proteção de Dados Pessoais", "cargos_ids": ["ESPECIALISTA"],
                          "tipo": "especificos_comuns", "topicos": ["LGPD"]}]}


@contextlib.contextmanager
def vault():
    """Um vault de mentira (com `.obsidian/`) e o concurso BB dentro, com uma nota do
    cargo que carrega as tags reais (é de lá que o perfil as tira)."""
    raiz = Path(tempfile.mkdtemp(prefix="planeja-"))
    try:
        v = raiz / "vault"
        (v / ".obsidian").mkdir(parents=True)
        c = v / "30_AREAS" / "CARREIRA" / "CONCURSOS" / CONCURSO
        (c / CARGO / "03-MAPAS-MATERIAS").mkdir(parents=True)
        (c / ".meta.json").write_text(json.dumps(meta_bb(), ensure_ascii=False), encoding="utf-8")
        (c / CARGO / "99-Status.md").write_text(
            "---\ntags:\n  - concurso/bb/previsto\n  - status\n  - cargo/agente-comercial\n"
            "  - area/carreira\nstatus: PREVISTO\n---\n\n# Status\n", encoding="utf-8")
        (c / CARGO / "03-MAPAS-MATERIAS" / "08-vendas-e-negociacao.md").write_text(
            "---\nmateria_id: vendas-e-negociacao\ntags:\n  - concurso/bb/previsto\n"
            "  - cargo/agente-comercial\n  - area/carreira\n---\n\n# Mapa\n", encoding="utf-8")
        yield raiz, c
    finally:
        shutil.rmtree(raiz, ignore_errors=True)


def rodar(modulo, *args) -> tuple[int, dict | str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = modulo.main([str(a) for a in args])
    texto = out.getvalue()
    try:
        return rc, json.loads(texto)
    except ValueError:
        return rc, texto


def iniciar(c: Path, pessoa="PESSOA-A", *extra) -> tuple[int, dict]:
    return rodar(iniciar_pessoa, "--concurso-dir", c, "--cargo", CARGO, "--pessoa", pessoa,
                 "--data", "2026-12-06", *extra)


def pessoa_de(c: Path, pessoa="PESSOA-A") -> Path:
    """A pasta da pessoa: fora de qualquer concurso."""
    return c.parent / "_PESSOAS" / pessoa


def perfil_de(c: Path, pessoa="PESSOA-A") -> Path:
    """O perfil da pessoa (rotina, tempo, como estuda)."""
    return pessoa_de(c, pessoa) / "perfil.md"


def perfil_cargo_de(c: Path, pessoa="PESSOA-A") -> Path:
    """O perfil do cargo (nível nas matérias, banca, meta), na inscrição."""
    return c / CARGO / "10-ESTUDO" / pessoa / "perfil-do-cargo.md"


def respostas_completas() -> dict:
    return {"campos": {
        "nome_no_plano": "Pessoa A", "compromissos_fixos": "trabalho seg a sex 8h-17h",
        "horas_semana": "de 5 a 10 horas", "melhor_horario": "noite e manhã",
        "foco_minutos": "50 minutos", "datas_sem_estudo": "24/12 a 01/01; 15/02",
        "concursos_anteriores": "nunca", "conhece_banca": "não",
        "formacao_experiencia": "vendas no varejo", "como_aprende": "videoaula, questões",
        "onde_estuda": "celular", "tem_impressora": "sim", "anki": "aceito usar",
        "simulado_a_cada_semanas": "a cada 3 semanas", "simulado_curto": "sim",
        "discursiva_ja_treinou": "não", "discursiva_por_semana": "sim",
        "meta": "passar nesta edição"},
        "materias": {"lingua-portuguesa": {"nivel": 2, "gosta": "sim"},
                     "matematica": {"nivel": "1 - vi há tempo", "gosta": "não"},
                     "conhecimentos-bancarios": {"nivel": 0},
                     "vendas-e-negociacao": {"nivel": 3, "gosta": "sim"}}}


def preencher(p: Path, respostas: dict, *extra) -> tuple[int, dict]:
    arq = p.parent / ".respostas-teste.json"
    arq.write_text(json.dumps(respostas, ensure_ascii=False), encoding="utf-8")
    try:
        return rodar(perfil, "preencher", p, "--respostas", arq, *extra)
    finally:
        arq.unlink()


# --------------------------------------------------------------------------- #
# iniciar_pessoa
# --------------------------------------------------------------------------- #
def test_perfil_nasce_com_as_materias_do_cargo_e_so_elas():
    with vault() as (_, c):
        rc, out = iniciar(c, "PESSOA-A", "--aplicar")
        checar(rc == 0 and out["status"] == "FEITO", "cria o perfil", out)
        checar(perfil_de(c).is_file() and perfil_cargo_de(c).is_file(),
               "nascem as duas notas: a da pessoa e a do cargo", out)
        checar("| Matemática" not in perfil_de(c).read_text(encoding="utf-8"),
               "a tabela de matérias é do cargo, não da pessoa")
        lido = perfil.ler(perfil_cargo_de(c).read_text(encoding="utf-8"))
        checar(list(lido["materias"]) == ["lingua-portuguesa", "matematica",
                                          "conhecimentos-bancarios", "vendas-e-negociacao"],
               "a tabela tem as matérias do Agente Comercial, na ordem do .meta.json — nem "
               "Tecnologia da Informação nem Probabilidade, que são do outro cargo",
               lido["materias"])
        checar(out["materias"] == list(lido["materias"]), "o JSON lista as mesmas matérias")


def test_simulacao_nao_grava_nada():
    with vault() as (_, c):
        rc, out = iniciar(c)
        checar(rc == 0 and out["status"] == "A-FAZER" and not out["aplicado"], "simula", out)
        checar(not (c / CARGO / "10-ESTUDO").exists() and not pessoa_de(c).exists(),
               "nem a pasta 10-ESTUDO nem a da pessoa nascem na simulação")


def test_perfil_existente_nunca_e_tocado():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        for p in (perfil_de(c), perfil_cargo_de(c)):
            p.write_text(p.read_text(encoding="utf-8") + "\nAnotação minha.\n", encoding="utf-8")
        antes = {p: p.read_bytes() for p in (perfil_de(c), perfil_cargo_de(c))}
        rc, out = iniciar(c, "PESSOA-A", "--aplicar")
        checar(rc == 0 and out["status"] == "PULADO" and "preencher" in out["motivo"],
               "o perfil que existe é PULADO, e o JSON diz o caminho para mudar respostas", out)
        checar(all(p.read_bytes() == b for p, b in antes.items()), "byte a byte igual")
        # só o perfil do cargo some (a pessoa saiu e voltou): ele renasce, o dela fica
        perfil_cargo_de(c).unlink()
        rc, out = iniciar(c, "PESSOA-A", "--aplicar")
        checar(rc == 0 and out["notas"] == {"pessoa": {"status": "PULADO", "motivo": out["notas"]["pessoa"]["motivo"]},
                                            "cargo": {"status": "FEITO"}}
               and perfil_de(c).read_bytes() == antes[perfil_de(c)],
               "a nota que existe é pulada e a que falta nasce", out)


def test_duas_pessoas_no_mesmo_cargo_tem_pastas_proprias():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        rc, out = iniciar(c, "PESSOA-B", "--aplicar")
        checar(rc == 0 and out["status"] == "FEITO", "a segunda pessoa também nasce", out)
        checar(out["pessoas_no_cargo"] == ["PESSOA-A"], "e o JSON mostra quem já estuda o cargo", out)
        checar(all(f(c, x).is_file() for f in (perfil_de, perfil_cargo_de)
                   for x in ("PESSOA-A", "PESSOA-B")), "um perfil (e um do cargo) por pessoa")


def test_apelido_vira_pasta_e_e_sempre_ecoado():
    with vault() as (_, c):
        rc, out = iniciar(c, "Pessoa Á  b")
        checar(rc == 0 and out["pessoa"] == "PESSOA-A-B" and out["pessoa_informada"] == "Pessoa Á  b",
               "UPPERCASE, sem acento, hífen no lugar do espaço — e os dois no JSON", out)
        checar(any("PESSOA-A-B" in a for a in out["avisos"]), "nome diferente do informado vira aviso", out)
        rc, out = iniciar(c, "PESSOA-A")
        checar(out["pessoa"] == "PESSOA-A" and not out["avisos"], "igual ao informado: ecoa sem aviso", out)
        rc, out = iniciar(c, "!!!")
        checar(rc == 2 and out["erro"] == "pessoa_invalida", "apelido sem letra é recusado", out)


def test_tags_vem_das_notas_do_cargo_nao_do_nome_da_pasta():
    with vault() as (_, c):
        rc, out = iniciar(c, "PESSOA-A", "--aplicar")
        checar(out["tags"] == ["area/carreira", "concurso/bb/previsto", "cargo/agente-comercial",
                               "concurso/estudo"],
               "a tag do concurso é a que as notas vizinhas usam (o nome da pasta daria "
               "concurso/bb-2027-previsto, que nenhuma nota tem)", out)
        frente, _ = planeja_comum.partes(perfil_cargo_de(c).read_text(encoding="utf-8"))
        checar("  - concurso/bb/previsto" in frente and "status: pendente" in frente
               and "tipo: perfil-do-cargo" in frente and "data: 2026-12-06" in frente
               and f"cargo: {CARGO}" in frente,
               "frontmatter do vault: tipo, status, data e tags", frente)
        frente, _ = planeja_comum.partes(perfil_de(c).read_text(encoding="utf-8"))
        checar("tipo: perfil-de-estudo" in frente and "concurso/" not in frente.replace("concurso/estudo", "")
               and "cargo:" not in frente and "  - area/carreira" in frente,
               "o perfil da pessoa não é de concurso nenhum: sem tag nem campo de concurso", frente)


def test_recusa_concurso_substituido_sem_gravar():
    with vault() as (_, c):
        oficial = c.parent / "BB_2027"
        oficial.mkdir()
        m = meta_bb()
        m.update({"versao": "V2-OFICIAL", "modo": "oficial", "reconciliado_de": CONCURSO})
        (oficial / ".meta.json").write_text(json.dumps(m), encoding="utf-8")
        rc, out = iniciar(c, "PESSOA-A", "--aplicar")
        checar(rc == 2 and out["erro"] == "concurso_substituido" and "BB_2027" in out["mensagem"],
               "a versão substituída é recusada, com o nome da que vale", out)
        checar(not (c / CARGO / "10-ESTUDO").exists() and not pessoa_de(c).exists(), "nada gravado")


def test_recusa_versao_leve_sem_pasta_do_cargo():
    with vault() as (_, c):
        anpd = c.parent / "ANPD_2027_PREVISTO"
        anpd.mkdir()
        (anpd / ".meta.json").write_text(json.dumps(meta_anpd_leve(), ensure_ascii=False),
                                         encoding="utf-8")
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", anpd, "--cargo", "ESPECIALISTA",
                        "--pessoa", "PESSOA-A", "--aplicar")
        checar(rc == 2 and out["erro"] == "cargo_sem_pasta" and "versão leve" in out["mensagem"],
               "sem pasta de cargo, a recusa explica que o perfil nasce depois do edital", out)
        checar(not any(anpd.rglob("perfil*.md")) and not pessoa_de(c).exists(), "nada gravado")


def test_recusa_cargo_que_o_edital_nao_tem():
    with vault() as (_, c):
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", c, "--cargo", "AGENTE-X",
                        "--pessoa", "PESSOA-A")
        checar(rc == 2 and out["erro"] == "cargo_sem_materias"
               and "AGENTE-COMERCIAL" in out["mensagem"], "e lista os cargos que existem", out)
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", c, "--cargo", "agente-comercial",
                        "--pessoa", "PESSOA-A")
        checar(rc == 2 and out["erro"] == "cargo_invalido", "cargo é pasta UPPERCASE", out)


def test_discursiva_so_entra_quando_o_cargo_tem():
    with vault() as (_, c):
        (c / ".meta.json").write_text(json.dumps(meta_bb(discursiva=False)), encoding="utf-8")
        iniciar(c, "PESSOA-A", "--aplicar")
        texto = perfil_de(c).read_text(encoding="utf-8")
        checar("discursiva_ja_treinou::" not in texto and "discursiva_por_semana::" not in texto,
               "sem discursiva no edital, as perguntas dela não aparecem")
        m = meta_bb(discursiva=False)
        m["estrutura_prova_por_cargo"] = {CARGO: {"discursiva": {"presente": True}}}
        checar(planeja_comum.discursiva_presente(m, CARGO), "o recorte por cargo manda")
        m["estrutura_prova_por_cargo"] = {CARGO: {"discursiva": {"presente": False}}}
        m["estrutura_prova"]["discursiva"]["presente"] = True
        checar(not planeja_comum.discursiva_presente(m, CARGO),
               "{'presente': False} é truthy: avaliar o dict em vez do campo erraria")


def test_copiar_respostas_de_outra_versao_leva_so_o_que_existe_nas_duas():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        oficial = c.parent / "BB_2027"
        (oficial / CARGO).mkdir(parents=True)
        m = meta_bb()
        m["materias"] = [x for x in m["materias"] if x["materia_id"] != "matematica"]
        m["materias"].append({"materia_id": "matematica-financeira", "nome": "Matemática Financeira",
                              "cargos_ids": [CARGO], "tipo": "especificos_cargo", "topicos": ["x"]})
        m.update({"versao": "V2-OFICIAL", "reconciliado_de": CONCURSO})
        (oficial / ".meta.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", oficial, "--cargo", CARGO,
                        "--pessoa", "PESSOA-A", "--copiar-respostas-de", perfil_cargo_de(c),
                        "--aplicar")
        checar(rc == 0 and out["status"] == "FEITO" and out["notas"]["pessoa"]["status"] == "PULADO",
               "o perfil do cargo nasce na versão nova; o da pessoa é o mesmo", out)
        novo = perfil.ler_da_pessoa(pessoa_de(c))
        checar(novo["concurso"] == "BB_2027", "e a inscrição que vale é a da oficial", novo)
        checar(novo["respostas"]["horas_semana"] == "5-10" and novo["respostas"]["meta"] == "passar-nesta",
               "as respostas gerais vieram", novo["respostas"])
        checar(novo["materias"]["vendas-e-negociacao"]["nivel"] == 3
               and novo["materias"]["matematica-financeira"]["nivel"] is None,
               "da tabela, só a matéria que existe nas duas; a nova fica por responder", novo["materias"])
        checar(any("matematica" in a and "ficaram de fora" in a for a in out["avisos"]),
               "a matéria que o cargo novo não tem é avisada", out)
        checar({"materia": "matematica-financeira", "problema": "nível sem resposta",
                "nota": "perfil-do-cargo.md"} in novo["pendencias"],
               "e vira pendência", novo["pendencias"])
        checar(perfil_cargo_de(c).read_text(encoding="utf-8").count("vendas-e-negociacao") == 1,
               "o perfil da versão anterior não é tocado")


# --------------------------------------------------------------------------- #
# perfil: perguntas, leitura, preenchimento
# --------------------------------------------------------------------------- #
def test_perguntas_tem_uma_fonte_so():
    m = meta_bb()
    md = perfil.corpo_md(m, CARGO)
    txt = perfil.texto_para_mensagem(m, CARGO)
    for c in perfil.campos(com_discursiva=True):
        checar(md.count(f"\n{c.id}:: ") == 1, f"o campo {c.id} tem exatamente uma linha na nota")
    import re
    no_md = re.findall(r"^\*\*(\d+)\. (.+?)\*\*$", md, re.M)
    no_txt = re.findall(r"^(\d+)\. (.+)$", txt, re.M)
    checar(no_md == no_txt, "a nota e a mensagem têm as mesmas perguntas, com a mesma numeração",
           f"{no_md}\n{no_txt}")
    checar("(5 horas)" in txt and "Fundação Cesgranrio" in txt,
           "duração e banca vêm do .meta.json, sem o detalhe entre parênteses do edital", txt)
    checar("Vendas e Negociação" in txt and "Tecnologia da Informação" not in txt,
           "a mensagem lista as matérias do cargo")
    r = perfil.roteiro(m, CARGO)
    checar([(str(x["n"]), x["pergunta"]) for x in r["perguntas"]] == no_txt,
           "o roteiro em JSON tem a numeração da mensagem", r["perguntas"])
    da_pessoa, do_cargo = perfil.corpo_md(m, CARGO, "pessoa"), perfil.corpo_md(m, CARGO, "cargo")
    for c in perfil.campos(com_discursiva=True):
        checar((da_pessoa.count(f"\n{c.id}:: "), do_cargo.count(f"\n{c.id}:: "))
               == ((1, 0) if c.dono == "pessoa" else (0, 1)),
               f"o campo {c.id} mora numa nota só, a do dono dele")
    checar("<!-- materia:" in do_cargo and "<!-- materia:" not in da_pessoa,
           "a tabela de matérias é do cargo")
    so_cargo = perfil.roteiro(m, CARGO, "cargo")
    checar([x["campo"] for x in so_cargo["perguntas"]] == ["concursos_anteriores", "conhece_banca", "meta"]
           and so_cargo["materias"],
           "quem já tem o perfil (de outro concurso) responde só o do cargo", so_cargo["perguntas"])
    checar("Rotina".upper() not in perfil.texto_para_mensagem(m, CARGO, "cargo"),
           "e a mensagem dela não pergunta a rotina de novo")
    sem = perfil.roteiro(meta_bb(discursiva=False), CARGO)
    checar(len(sem["perguntas"]) == len(r["perguntas"]) - 2
           and r["perguntas"][-1]["campo"] == sem["perguntas"][-1]["campo"] == "publicar_no_site",
           "sem discursiva, duas perguntas a menos — a numeração muda com o cargo")


def test_ler_normaliza_e_nao_adivinha():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        p = perfil_de(c)
        rc, out = preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        checar(rc == 0 and out["aplicado"] and out["completo_depois"], "preenche as duas notas", out)
        lido = perfil.ler_da_pessoa(pessoa_de(c))
        r = lido["respostas"]
        checar(r["horas_semana"] == "5-10" and r["melhor_horario"] == ["noite", "manha"]
               and r["foco_minutos"] == "50" and r["como_aprende"] == ["videoaula", "questoes"]
               and r["simulado_a_cada_semanas"] == 3 and r["conhece_banca"] == "nao"
               and r["anki"] == "aceita", "as variações viram o valor canônico", r)
        checar("horas_semana:: de 5 a 10 horas" in p.read_text(encoding="utf-8"),
               "na nota fica o que a pessoa escreveu; normalizar é da leitura")
        checar(lido["materias"]["matematica"] == {"nome": "Matemática", "nivel": 1, "gosta": "nao"},
               "o nível aceita '1 - vi há tempo'", lido["materias"])
        texto = p.read_text(encoding="utf-8").replace("horas_semana:: de 5 a 10 horas",
                                                      "horas_semana:: muitas")
        texto = texto.replace("datas_sem_estudo:: 24/12 a 01/01; 15/02",
                              "datas_sem_estudo:: 24/12 e semana que vem")
        lido = perfil.ler(texto)
        problemas = {x.get("campo"): x["problema"] for x in lido["pendencias"]}
        checar(lido["respostas"]["horas_semana"] is None and "fora das opções" in problemas["horas_semana"],
               "valor fora das opções é pendência, não chute", problemas)
        checar("semana que vem" in problemas["datas_sem_estudo"],
               "pedaço que não é data é pendência, e a data boa não é aproveitada pela metade",
               problemas)


def test_datas_sem_ano_sao_a_proxima_ocorrencia():
    from datetime import date
    faixas, ruins = perfil._datas("24/12 a 01/01; 15/02, 10/03/2027", date(2026, 12, 6))
    checar(not ruins and faixas == [["2026-12-24", "2027-01-01"], ["2027-02-15", "2027-02-15"],
                                    ["2027-03-10", "2027-03-10"]],
           "o fim do intervalo vira o ano; data já passada é a do ano seguinte", faixas)
    checar(perfil._datas("nenhuma", date(2026, 12, 6)) == ([], []), "'nenhuma' é resposta, não vazio")
    _, ruins = perfil._datas("01/01 a 24/12/2026", date(2026, 12, 6))
    checar(ruins, "fim antes do início é pendência")


def test_status_vira_ativo_so_quando_completo():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        p = perfil_de(c)
        parcial = {"campos": {"nome_no_plano": "Pessoa A"}, "materias": {}}
        rc, out = preencher(pessoa_de(c), parcial, "--aplicar")
        checar(rc == 0 and not out["completo_depois"] and "status: pendente" in p.read_text(encoding="utf-8"),
               "parcial continua pendente", out)
        rc, out = preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        checar(rc == 0 and out["completo_depois"], "completo", out)
        frente, _ = planeja_comum.partes(p.read_text(encoding="utf-8"))
        checar("status: ativo" in frente and "data_atualizacao: 2026-12-06 00:00" not in frente,
               "status vira ativo e a data de atualização anda", frente)
        checar("status: ativo" in perfil_cargo_de(c).read_text(encoding="utf-8"),
               "nas duas notas")


def test_preencher_nao_troca_resposta_dada_sem_forcar():
    with vault() as (raiz, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        p = perfil_de(c)
        preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        antes = p.read_bytes()
        outra = {"campos": {"horas_semana": "15 a 20", "meta": "passar nesta edição"}, "materias": {}}
        rc, out = preencher(pessoa_de(c), outra, "--aplicar")
        st = {o["alvo"]: o["status"] for o in out["operacoes"]}
        checar(rc == 0 and st == {"horas_semana": "CONFLITO", "meta": "IGUAL"},
               "resposta diferente é CONFLITO; a mesma resposta é IGUAL", out)
        checar(p.read_bytes() == antes and not out["aplicado"], "e nada muda no arquivo")

        dentro = c.parent / "backup-aqui"
        rc, out = preencher(pessoa_de(c), outra, "--aplicar", "--forcar", "--backup-dir", dentro)
        checar(rc == 2 and out["erro"] == "backup_dir_recusado"
               and ("vault" in out["mensagem"] or "concurso" in out["mensagem"]),
               "backup dentro do vault é recusado", out)
        checar(p.read_bytes() == antes, "e nada é gravado")

        fora = raiz / "backup"
        rc, out = preencher(pessoa_de(c), outra, "--aplicar", "--forcar", "--backup-dir", fora)
        checar(rc == 0 and out["aplicado"] and "horas_semana:: 15-20" not in p.read_text(encoding="utf-8")
               and "horas_semana:: 15 a 20" in p.read_text(encoding="utf-8"),
               "--forcar troca", out)
        copias = list(fora.rglob("perfil.md"))
        checar(len(copias) == 1 and copias[0].read_bytes() == antes
               and "_PESSOAS" in copias[0].parts, "a versão anterior foi para o backup, fora do vault, "
               "com o caminho a partir de CONCURSOS", copias)
        checar(not list(fora.rglob("perfil-do-cargo.md")), "a nota que não mudou não tem backup")


def test_preencher_recusa_resposta_invalida_sem_gravar():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        antes = {p: p.read_bytes() for p in (perfil_de(c), perfil_cargo_de(c))}
        ruim = {"campos": {"nome_no_plano": "Pessoa A", "horas_semana": "muitas",
                           "campo_que_nao_existe": "x"},
                "materias": {"vendas-e-negociacao": {"nivel": 7}, "materia-fantasma": {"nivel": 1}}}
        rc, out = preencher(pessoa_de(c), ruim, "--aplicar")
        checar(rc == 2 and out["erro"] == "respostas_invalidas", "recusa", out)
        for trecho in ("horas_semana", "campo_que_nao_existe", "nível fora de 0 a 3", "materia-fantasma"):
            checar(trecho in out["mensagem"], f"a recusa cita {trecho!r}", out["mensagem"])
        checar(all(p.read_bytes() == b for p, b in antes.items()),
               "nem a resposta boa é gravada, em nota nenhuma: tudo ou nada")
        rc, out = preencher(perfil_de(c), {"campos": {"meta": "passar"}, "materias": {}})
        checar(rc == 2 and "do perfil do cargo" in out["mensagem"],
               "resposta do cargo na nota da pessoa é recusada, dizendo onde ela mora", out)


def test_o_que_a_pessoa_escreveu_fora_dos_campos_sobrevive():
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        p = perfil_de(c)
        texto = p.read_text(encoding="utf-8").replace(
            "## Meta", "> Lembrete meu: perguntar sobre a apostila.\n\n## Meta")
        p.write_text(texto, encoding="utf-8")
        preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        novo = p.read_text(encoding="utf-8")
        checar("> Lembrete meu: perguntar sobre a apostila." in novo,
               "o preenchimento só reescreve as linhas `campo::` e as da tabela")


def test_o_exemplo_de_respostas_do_readme_e_aceito():
    """O exemplo é documentação que o agente copia: se ele não passar no preencher, o
    primeiro uso real começa com uma recusa."""
    exemplo = json.loads((SCRIPTS.parent / "examples" / "respostas-exemplo.json").read_text(encoding="utf-8"))
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        rc, out = preencher(pessoa_de(c), exemplo, "--aplicar")
        checar(rc == 0 and out["aplicado"], "o exemplo grava sem recusa", out)
        r = perfil.ler_da_pessoa(pessoa_de(c))["respostas"]
        checar(all(r[k] is not None for k in exemplo["campos"]), "e todo campo do exemplo é lido", r)


def test_mapa_mental_e_flash_card_sao_opcoes_de_como_aprende():
    """A primeira resposta real trouxe "mapa mental" e "flash card": o primeiro não tinha
    opção (a resposta inteira era recusada) e o segundo não era lido em duas palavras."""
    from datetime import date
    c = next(c for c in perfil.campos() if c.id == "como_aprende")
    valor, erro = perfil.normalizar(c, "Video aula, questões, resumo, mapa mental , flash card",
                                    date(2026, 12, 7))
    assert not erro, erro
    assert valor == ["videoaula", "questoes", "resumo", "mapa_mental", "flashcards"], valor


def test_publicar_no_site_e_opcional_e_o_padrao_e_nao():
    """O site da casa abre sem senha: o plano e os simulados só vão para lá com um "sim"
    escrito. A pergunta é opcional (o perfil fica completo sem ela) e o que não for sim
    nem não é pendência, nunca um sim presumido."""
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        p = perfil_de(c)
        checar("publicar_no_site:: \n" in p.read_text(encoding="utf-8"),
               "o perfil novo já traz a pergunta, em branco")
        rc, out = preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        lido = perfil.ler_da_pessoa(pessoa_de(c))
        checar(rc == 0 and lido["completo"] and lido["respostas"]["publicar_no_site"] is None,
               "sem resposta, o perfil está completo e o valor é vazio (= não)", lido)
        texto = p.read_text(encoding="utf-8").replace("publicar_no_site:: ", "publicar_no_site:: talvez")
        lido = perfil.ler(texto)
        checar({"campo": "publicar_no_site", "problema": "fora das opções: 'talvez'"} in lido["pendencias"],
               "resposta fora das opções é pendência", lido["pendencias"])
        txt = perfil.texto_para_mensagem(meta_bb(), CARGO)
        checar("SITE DE ESTUDO" in txt and "sem senha" in txt,
               "a pergunta vai também no texto da mensagem, dizendo que o site não tem senha")
        # o site compara com a palavra: o "claro" da mensagem é gravado como "sim"
        rc, out = preencher(pessoa_de(c), {"campos": {"publicar_no_site": "claro"}, "materias": {}},
                            "--aplicar")
        checar(rc == 0 and "publicar_no_site:: sim\n" in p.read_text(encoding="utf-8"),
               "a resposta é gravada na forma canônica", out)


def test_perfil_da_versao_anterior_ganha_a_linha_que_falta():
    """Os perfis criados com o questionário 1 não têm a linha `publicar_no_site::`, e o
    `preencher` recusava campo ausente da nota: a resposta que chegasse por mensagem não
    teria onde ser gravada. A linha é acrescentada no fim da seção (numa seção nova, se
    a nota não a tem), e nenhuma resposta dada muda."""
    with vault() as (_, c):
        iniciar(c, "PESSOA-A", "--aplicar")
        p = perfil_de(c)
        preencher(pessoa_de(c), respostas_completas(), "--aplicar")
        texto = p.read_text(encoding="utf-8")
        v1 = texto[:texto.index("\n## Site de estudo")] + "\n"
        p.write_text(v1, encoding="utf-8")

        rc, out = preencher(p, {"campos": {"publicar_no_site": "sim"}, "materias": {}})
        checar(rc == 0 and not out["aplicado"] and p.read_text(encoding="utf-8") == v1,
               "sem --aplicar, só simula", out)
        op = out["operacoes"][0]
        checar(op["alvo"] == "publicar_no_site" and op["status"] == "A-FAZER" and op["linha_nova"],
               "a simulação diz que a linha é nova", out)

        rc, out = preencher(p, {"campos": {"publicar_no_site": "sim"}, "materias": {}}, "--aplicar")
        novo = p.read_text(encoding="utf-8")
        checar(rc == 0 and out["aplicado"], "grava", out)
        _, corpo_v1 = planeja_comum.partes(v1)
        _, corpo_novo = planeja_comum.partes(novo)
        checar(corpo_novo.startswith(corpo_v1.rstrip("\n")),
               "tudo o que a nota tinha fica igual; a pergunta entra no fim", corpo_novo[-400:])
        checar(corpo_novo.endswith("\n## Site de estudo\n\n**17. Quer ver o seu plano, o painel e os "
                                   "simulados no site de estudo da casa? Ele abre em qualquer aparelho "
                                   "ligado à rede de casa, sem senha.**\nOpções: `sim` · `não` — "
                                   "opcional; sem resposta, nada seu vai para o site\n"
                                   "publicar_no_site:: sim\n"),
               "numa seção nova, com o número seguinte", corpo_novo[-400:])
        lido = perfil.ler(novo)
        checar(lido["respostas"]["publicar_no_site"] == "sim" and lido["completo"],
               "e é lida como sim", lido)

        # a seção existe, mas sem a pergunta: entra no fim dela, antes da seção seguinte
        sem_linha = novo.replace("publicar_no_site:: sim\n", "").replace(
            "## Site de estudo\n", "## Site de estudo\n\nTexto meu.\n\n## Outra coisa minha\n")
        sem_linha = sem_linha[:sem_linha.index("**17.")]
        p.write_text(sem_linha, encoding="utf-8")
        rc, out = preencher(p, {"campos": {"publicar_no_site": "não"}, "materias": {}}, "--aplicar")
        corpo = p.read_text(encoding="utf-8")
        checar(rc == 0 and "## Site de estudo\n\nTexto meu.\n\n**17." in corpo
               and "publicar_no_site:: não\n\n## Outra coisa minha" in corpo,
               "no fim da seção que já existe", corpo[-500:])

        # a pergunta da discursiva não é acrescentada: a ausência dela pode ser o cargo
        p.write_text(v1.replace("discursiva_por_semana:: sim\n", ""), encoding="utf-8")
        antes = p.read_bytes()
        rc, out = preencher(p, {"campos": {"discursiva_por_semana": "sim"}, "materias": {}}, "--aplicar")
        checar(rc == 2 and "discursiva_por_semana" in out["mensagem"] and p.read_bytes() == antes,
               "campo da discursiva ausente continua recusado", out)


def test_backup_nunca_dentro_do_vault_nem_do_concurso():
    with vault() as (raiz, c):
        checar(planeja_comum.recusa_do_backup_dir(c, c / "x") == "fica dentro da pasta do concurso", "concurso")
        checar(planeja_comum.recusa_do_backup_dir(c, raiz / "vault" / "x") == "fica dentro do vault", "vault")
        checar(planeja_comum.recusa_do_backup_dir(c, raiz / "fora") == "", "fora do vault serve")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    testes = [(k, v) for k, v in sorted(globals().items())
              if k.startswith("test_") and callable(v)]
    falhas = 0
    for nome_teste, teste in testes:
        try:
            teste()
            print(f"  PASS  {nome_teste}")
        except Exception as exc:        # noqa: BLE001 - a suíte segue e conta
            falhas += 1
            print(f"  FAIL  {nome_teste}: {type(exc).__name__}: {exc}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)

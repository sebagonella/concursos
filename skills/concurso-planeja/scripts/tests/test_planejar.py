#!/usr/bin/env python3
"""Suíte do planejador (`planejar.py`), do check-in (`checkin.py`) e da leitura de
progresso. Roda standalone e com pytest.

A fixture é montada pelos GERADORES REAIS, não à mão: o perfil sai do
`iniciar_pessoa.py` e do `perfil.py preencher`, o check-in do `checkin.py`, e a matriz
da prova do próprio `matriz_prova.py` da concurso-prep. Os mapas têm a forma que o
`materia-mapper` escreve (`## N. Título` com emoji de prioridade e "(BLOCO …)") e os
ids de tópico são conferidos contra o leitor da concurso-aprofunda. Pessoa: `PESSOA-A`.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True

AQUI = Path(__file__).resolve().parent
SCRIPTS = AQUI.parent
SKILLS = AQUI.parents[2]
sys.path.insert(0, str(SCRIPTS))

import checkin                                              # noqa: E402
import conteudo                                             # noqa: E402
import iniciar_pessoa                                       # noqa: E402
import perfil                                               # noqa: E402
import painel                                               # noqa: E402
import planejar                                             # noqa: E402
import progresso                                            # noqa: E402

CONCURSO, CARGO = "BB_2027_PREVISTO", "AGENTE-COMERCIAL"
TI = "AGENTE-DE-TECNOLOGIA"


def _importar_de(skill: str, modulo: str):
    caminho = SKILLS / skill / "scripts"
    sys.path.insert(0, str(caminho))
    try:
        return __import__(modulo)
    finally:
        sys.path.remove(str(caminho))


# --------------------------------------------------------------------------- #
# fixture
# --------------------------------------------------------------------------- #
def meta_bruto(discursiva: bool = True) -> dict:
    def m(mid, nome, cargos, tipo):
        return {"materia_id": mid, "nome": nome, "cargos_ids": cargos, "tipo": tipo,
                "questoes": None, "topicos": ["1 - x"]}
    return {
        "orgao": "Banco do Brasil S.A.", "orgao_sigla": "BB", "banca": "Fundação Cesgranrio",
        "modo": "previsto",
        "cargos_gerados": [{"slug": CARGO, "nome_completo": "Escriturário - Agente Comercial",
                            "especificos": [{"nome": "Vendas e Negociação", "questoes": 15,
                                             "pontos": 22.5}]},
                           {"slug": TI, "nome_completo": "Escriturário - Agente de Tecnologia",
                            "especificos": [{"nome": "TI", "questoes": 15, "pontos": 22.5}]}],
        "estrutura_prova": {
            "duracao_total": "5 horas (provas objetivas e de Redação no mesmo período)",
            "objetiva": {"total_questoes": 30, "blocos": [
                {"bloco": "Conhecimentos Básicos", "disciplinas": [
                    {"nome": "Língua Portuguesa", "questoes": 10, "valor_questao": 1.5},
                    {"nome": "Matemática", "questoes": 5, "valor_questao": 1.5}]}]},
            "discursiva": {"presente": discursiva}},
        "materias": [m("lingua-portuguesa", "Língua Portuguesa", [CARGO, TI], "gerais"),
                     m("matematica", "Matemática", [CARGO, TI], "gerais"),
                     m("vendas-e-negociacao", "Vendas e Negociação", [CARGO], "especificos_cargo"),
                     m("ti", "TI", [TI], "especificos_cargo")],
    }


def meta_com_matriz(discursiva: bool = True) -> dict:
    """O `.meta.json` depois do `matriz_prova.py --aplicar` — a saída real, não uma cópia."""
    mp = _importar_de("concurso-prep", "matriz_prova")
    bruto = meta_bruto(discursiva)
    return mp.aplicar(bruto, mp.planejar(bruto, [CARGO], False), "2026-12-06")


MAPA_LP = """---
materia_id: lingua-portuguesa
---

# 📚 Mapa de Estudo — Língua Portuguesa

## 🎯 Padrão da banca

Texto corrido.

## 1. Ortografia oficial 🔴

### Tópicos do edital (literais)
- Ortografia oficial.

### Subtópicos derivados
- [ ] Emprego das letras
- [ ] Acentuação gráfica

## 2. Emprego do sinal indicativo de crase (BLOCO I)

### Subtópicos derivados
- [ ] Casos obrigatórios

## 3. Pontuação 🟡

### Subtópicos derivados
- [ ] Vírgula
"""

MAPA_MAT = """---
tags: [concurso/bb/previsto]
---

# 📚 Mapa de Estudo — Matemática

## 1. Porcentagens

### Subtópicos derivados
- [ ] Aumentos sucessivos

## 2. Razão e proporção

### Subtópicos derivados
- [ ] Regra de três
"""

MAPA_VENDAS = """---
materia_id: vendas-e-negociacao
---

# 📚 Mapa de Estudo — Vendas e Negociação

## 1. Segmentação de mercado

### Subtópicos derivados
- [ ] Bases de segmentação

## 2. Técnicas de vendas

### Subtópicos derivados
- [ ] Pré-abordagem

## 3. Marketing digital 🔴

### Subtópicos derivados
- [ ] Inbound
- [ ] Copywriting
"""


def _assunto(base: Path, materia: str, assunto: str, aprof: str, topico_ids: list[str],
             titulo: str, loc: str = "") -> Path:
    d = base / "03-APROFUNDAMENTO" / materia / "assuntos" / assunto / aprof
    d.mkdir(parents=True, exist_ok=True)
    stem = f"{assunto}--{aprof}--{CONCURSO}"
    nivel = aprof.split("--")[0]
    (d / f"{stem}.md").write_text(
        f"---\ntitle: \"{titulo}\"\nmateria_id: {materia}\ntopico_id: [{', '.join(topico_ids)}]\n"
        f"concurso: \"{CONCURSO}\"\ntipo: assunto-aprofundado\nlocalizacao_livro: \"{loc}\"\n"
        f"nivel: {nivel}\naprofundamento: \"{aprof}\"\n---\n\n# {titulo}\n", encoding="utf-8")
    (d / f"flashcards-{stem}.md").write_text("cartões\n", encoding="utf-8")
    (d / f"flashcards-{stem}.csv").write_text("frente;verso\n", encoding="utf-8")
    (d / "_fonte-notebooklm.md").write_text("pacote\n", encoding="utf-8")
    return d / f"{stem}.md"


def respostas_perfil(discursiva: bool = True, **campos) -> dict:
    base = {"nome_no_plano": "Pessoa A", "compromissos_fixos": "trabalho seg a sex",
            "horas_semana": "de 5 a 10 h", "melhor_horario": "noite", "foco_minutos": "50 min",
            "datas_sem_estudo": "24/12 a 26/12", "concursos_anteriores": "nunca",
            "conhece_banca": "não", "formacao_experiencia": "varejo", "como_aprende": "questões",
            "onde_estuda": "celular", "tem_impressora": "não", "anki": "aceito usar",
            "simulado_a_cada_semanas": "2", "simulado_curto": "não",
            "discursiva_ja_treinou": "não", "discursiva_por_semana": "sim",
            "meta": "passar nesta edição"}
    base.update(campos)
    if not discursiva:
        base = {k: v for k, v in base.items() if not k.startswith("discursiva_")}
    return {"campos": base,
            "materias": {"lingua-portuguesa": {"nivel": 2, "gosta": "sim"},
                         "matematica": {"nivel": 3, "gosta": "sim"},
                         "vendas-e-negociacao": {"nivel": 0, "gosta": "não"}}}


def rodar(modulo, *args) -> tuple[int, dict | str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = modulo.main([str(a) for a in args])
    try:
        return rc, json.loads(out.getvalue())
    except ValueError:
        return rc, out.getvalue()


@contextlib.contextmanager
def cenario(discursiva: bool = True, com_matriz: bool = True, **campos):
    raiz = Path(tempfile.mkdtemp(prefix="planejar-"))
    try:
        v = raiz / "vault"
        (v / ".obsidian").mkdir(parents=True)
        c = v / "30_AREAS" / "CARREIRA" / "CONCURSOS" / CONCURSO
        cargo, comum = c / CARGO, c / "_COMUM"
        for p in (cargo / "03-MAPAS-MATERIAS", comum / "03-MAPAS-COMUNS", cargo / "07-DISCURSIVA",
                  comum / "05-HISTORICO-CONCURSO" / "provas-anteriores"):
            p.mkdir(parents=True)
        meta = meta_com_matriz(discursiva) if com_matriz else meta_bruto(discursiva)
        (c / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        (cargo / "99-Status.md").write_text(
            "---\ntags:\n  - concurso/bb/previsto\n  - cargo/agente-comercial\n---\n", encoding="utf-8")
        (comum / "03-MAPAS-COMUNS" / "01-lingua-portuguesa.md").write_text(MAPA_LP, encoding="utf-8")
        (comum / "03-MAPAS-COMUNS" / "03-matematica.md").write_text(MAPA_MAT, encoding="utf-8")
        (comum / "03-MAPAS-COMUNS" / "00-INDICE.md").write_text("# Índice\n## 1. Não é mapa\n",
                                                                 encoding="utf-8")
        (cargo / "03-MAPAS-MATERIAS" / "08-vendas-e-negociacao.md").write_text(MAPA_VENDAS,
                                                                            encoding="utf-8")
        _assunto(comum, "lingua-portuguesa", "ortografia-oficial", "padrao--pestana",
                 ["ortografia-oficial"], "Ortografia oficial", "Pestana — págs. 10–30")
        _assunto(comum, "lingua-portuguesa", "ortografia-oficial", "detalhado--pestana",
                 ["ortografia-oficial"], "Ortografia oficial", "Pestana — págs. 10–30")
        _assunto(comum, "lingua-portuguesa", "pontuacao-avulsa", "padrao--pestana", [],
                 "Pontuação avulsa")
        # o nome do assunto diz "segmentação", mas o vínculo declarado é o tópico 2
        _assunto(cargo, "vendas-e-negociacao", "segmentacao-de-mercado", "padrao--kotler",
                 ["tecnicas-de-vendas"], "Segmentação aplicada à venda")
        for a in ("inbound-marketing", "copywriting"):
            _assunto(cargo, "vendas-e-negociacao", a, "padrao--kotler", ["marketing-digital"],
                     a.replace("-", " ").title())
        provas = comum / "05-HISTORICO-CONCURSO" / "provas-anteriores"
        for nome in ("prova-bb-2023-agente-comercial-a", "prova-bb-2023-agente-comercial-a-gabarito",
                     "prova-bb-2023-agente-comercial-b", "prova-bb-2023-agente-de-tecnologia"):
            (provas / f"{nome}.pdf").write_bytes(b"%PDF")
        (cargo / "07-DISCURSIVA" / "discursiva.md").write_text("# Discursiva\n", encoding="utf-8")

        rc, _ = rodar(iniciar_pessoa, "--concurso-dir", c, "--cargo", CARGO, "--pessoa",
                      "PESSOA-A", "--data", "2026-12-06", "--aplicar")
        assert rc == 0
        pessoa = c.parent / "_PESSOAS" / "PESSOA-A"
        r = raiz / "respostas.json"
        r.write_text(json.dumps(respostas_perfil(discursiva, **campos), ensure_ascii=False),
                     encoding="utf-8")
        rc, out = rodar(perfil, "preencher", pessoa, "--respostas", r, "--aplicar")
        assert rc == 0 and out["completo_depois"], out
        yield raiz, c, pessoa
    finally:
        shutil.rmtree(raiz, ignore_errors=True)


def inscricao(c: Path, pessoa: str = "PESSOA-A") -> Path:
    """A pasta da pessoa no cargo: o perfil do cargo e os simulados."""
    return c / CARGO / "10-ESTUDO" / pessoa


def novo_checkin(raiz: Path, pessoa: Path, inicio: str, fim: str, tempos: dict[str, str],
                 **campos) -> Path:
    rc, out = rodar(checkin, "novo", "--pessoa-dir", pessoa, "--inicio", inicio, "--fim", fim,
                    "--hoje", inicio, "--aplicar")
    assert rc == 0, out
    ck = pessoa / "checkins" / f"{inicio}--{fim}.md"
    r = raiz / "resp-ck.json"
    r.write_text(json.dumps({"dias": {d: {"tempo": t} for d, t in tempos.items()},
                             "campos": campos}, ensure_ascii=False), encoding="utf-8")
    rc, out = rodar(checkin, "preencher", ck, "--respostas", r, "--aplicar")
    assert rc == 0, out
    return ck


SEMANA_1 = {"2026-12-07": "1h40", "2026-12-08": "0", "2026-12-09": "1h40", "2026-12-10": "0",
            "2026-12-11": "0", "2026-12-12": "2h", "2026-12-13": "0"}


def planejar_(ck: Path, *extra) -> tuple[int, dict]:
    return rodar(planejar, ck, "--hoje", "2026-12-06", *extra)


def itens(pessoa: Path, periodo: str) -> list[dict]:
    return json.loads((pessoa / "planos" / f"{periodo}.json").read_text(encoding="utf-8"))["itens"]


def marcar(pessoa: Path, periodo: str, ids: dict[str, str]) -> None:
    """Marca como o Obsidian marca: `[x]` (e o `✅ data` do Tasks, quando dado); `-` é o
    cancelado do Tasks."""
    md = pessoa / "planos" / f"{periodo}.md"
    s = md.read_text(encoding="utf-8")
    for i, como in ids.items():
        x, data = (como.split(" ", 1) + [""])[:2]
        s = re.sub(rf"^- \[ \](.*<!-- plano:{re.escape(i)} -->)$",
                   lambda m: f"- [{x}]{m.group(1)}" + (f" ✅ {data}" if data else ""), s, flags=re.M)
    md.write_text(s, encoding="utf-8")


# --------------------------------------------------------------------------- #
# testes
# --------------------------------------------------------------------------- #
def test_a_fixture_e_a_saida_real_da_prep_e_da_aprofunda():
    """Os ids de tópico do planejador são os que a concurso-aprofunda grava em
    `topico_id`; a matriz é a do `matriz_prova.py`. Se um dos dois mudar, isto quebra."""
    adt = _importar_de("concurso-aprofunda", "assuntos_do_topico")
    with cenario() as (_, c, _p):
        for md in (c / "_COMUM" / "03-MAPAS-COMUNS" / "01-lingua-portuguesa.md",
                   c / CARGO / "03-MAPAS-MATERIAS" / "08-vendas-e-negociacao.md"):
            deles = [(t["numero"], t["id"]) for t in adt.topicos_do_mapa(md)]
            nossos = [(t["numero"], t["id"]) for t in conteudo.topicos_do_mapa(md)]
            assert deles == nossos, (deles, nossos)
        ids = [t["id"] for t in conteudo.topicos_do_mapa(
            c / "_COMUM" / "03-MAPAS-COMUNS" / "01-lingua-portuguesa.md")]
        assert ids == ["ortografia-oficial", "emprego-do-sinal-indicativo-de-crase", "pontuacao"]
        matriz = json.loads((c / ".meta.json").read_text())["estrutura_prova_por_cargo"][CARGO]
        assert matriz["objetiva"]["total_pontos"] == 45.0, matriz


def test_sem_matriz_recusa_e_diz_como_gravar():
    with cenario(com_matriz=False) as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        rc, out = planejar_(ck, "--aplicar")
        assert rc == 2 and out["erro"] == "sem_matriz" and "matriz_prova.py" in out["mensagem"], out
        assert not (pessoa / "planos").exists()


def test_checkin_incompleto_recusa():
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13",
                          {"2026-12-07": "1h"})          # os outros 6 dias sem resposta
        rc, out = planejar_(ck)
        assert rc == 2 and out["erro"] == "checkin_incompleto" and "2026-12-08" in out["mensagem"]


def test_perfil_incompleto_recusa():
    with cenario() as (raiz, c, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        pf = pessoa / "perfil.md"
        pf.write_text(re.sub(r"^foco_minutos::.*$", "foco_minutos:: ", pf.read_text(), flags=re.M))
        rc, out = planejar_(ck)
        assert rc == 2 and out["erro"] == "perfil_incompleto" and "foco_minutos" in out["mensagem"]


def test_simula_sem_gravar_e_e_deterministico():
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        rc1, a = planejar_(ck)
        rc2, b = planejar_(ck)
        assert rc1 == rc2 == 0 and a == b and not a["aplicado"], a
        assert not (pessoa / "planos").exists(), "simulação não grava"
        rc, out = planejar_(ck, "--aplicar")
        md = (pessoa / "planos" / "2026-12-07--2026-12-13.md").read_text(encoding="utf-8")
        assert rc == 0 and out["aplicado"] and "Escriturário - Agente Comercial" in md
        ids = re.findall(r"<!-- plano:([0-9.-]+) -->", md)
        assert ids == [i["id"] for i in itens(pessoa, "2026-12-07--2026-12-13")], \
            "o .json diz o que é cada item do .md, um para um"
        assert "PESSOA-A" in md and "Pessoa A" not in md, "a pasta usa o apelido"


def test_o_peso_vem_da_matriz_e_do_nivel():
    """Vendas: 22,5 pts e nível 0; Português: 15 pts e nível 2; Matemática: 7,5 pts e
    nível 3 (domínio 0,8). As sessões seguem essa ordem."""
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        _, out = planejar_(ck)
        s = {c["materia_id"]: c["sessoes_neste_plano"] for c in out["ciclo"]}
        assert s["vendas-e-negociacao"] > s["lingua-portuguesa"] > s["matematica"], s
        primeira = out["agenda"]["2026-12-07"][0]
        assert "Vendas e Negociação" in primeira, out["agenda"]


def test_unidade_vem_do_topico_id_declarado_nunca_do_nome():
    with cenario() as (raiz, c, pessoa):
        uns, avisos = conteudo.unidades(c, CARGO, json.loads((c / ".meta.json").read_text())
                                        ["estrutura_prova_por_cargo"][CARGO]["objetiva"]["materias"])
        v = {u["chave"]: u for u in uns["vendas-e-negociacao"]["unidades"]}
        assert "vendas-e-negociacao/segmentacao-de-mercado" in v, "tópico 1 sem assunto: o mapa"
        assert v["vendas-e-negociacao/segmentacao-de-mercado"]["assunto"] is None
        assert "vendas-e-negociacao/tecnicas-de-vendas/segmentacao-de-mercado" in v, \
            "o assunto vai para o tópico que ele DECLARA"
        assert [k for k in v if k.startswith("vendas-e-negociacao/marketing-digital/")] == [
            "vendas-e-negociacao/marketing-digital/copywriting",
            "vendas-e-negociacao/marketing-digital/inbound-marketing"], "um assunto por sessão"
        assert any("pontuacao-avulsa" in a for a in avisos), avisos
        assert uns["matematica"]["regra"] == "nome do arquivo" \
            and uns["lingua-portuguesa"]["regra"] == "materia_id"


def test_estudo_le_o_detalhado_e_a_revisao_o_padrao():
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13",
                          dict(SEMANA_1, **{"2026-12-08": "2h"}))
        planejar_(ck, "--aplicar")
        md = (pessoa / "planos" / "2026-12-07--2026-12-13.md").read_text(encoding="utf-8")
        est = next(l for l in md.splitlines() if "**Estudo**" in l and "Ortografia" in l)
        rev = next(l for l in md.splitlines() if "**Revisão +1**" in l and "Ortografia" in l)
        assert "detalhado--pestana" in est and "(detalhado)" in est and "págs. 10–30" in est, est
        assert "padrao--pestana" in rev and ".csv|cartões para o Anki" in rev, \
            "Anki aceito: o link é o .csv para importar"
        mapa = next(l for l in md.splitlines() if "**Estudo**" in l and "Segmentação de mercado" in l)
        assert "03-MAPAS-MATERIAS/08-vendas-e-negociacao#1. Segmentação de mercado|o tópico no mapa" \
            in mapa, mapa
        assert "[[30_AREAS/CARREIRA/CONCURSOS/BB_2027_PREVISTO/" in mapa, \
            "link pelo caminho no vault: o nome do mapa se repete entre concursos"


def test_progresso_pelas_caixas_e_pelo_checkin():
    with cenario() as (raiz, _, pessoa):
        p1 = "2026-12-07--2026-12-13"
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        its = itens(pessoa, p1)
        estudos = [i for i in its if i["tipo"] == "estudo"]
        a, b, c_, d = estudos[:4]
        marcar(pessoa, p1, {a["id"]: "x 2026-12-08", c_["id"]: "-"})
        numero_b = its.index(b) + 1
        ck2 = novo_checkin(raiz, pessoa, "2026-12-14", "2026-12-20",
                           {f"2026-12-{x}": "1h40" for x in range(14, 21)},
                           feitos=str(numero_b))
        lista = ck2.read_text(encoding="utf-8")
        assert f"{numero_b}. " in lista and f"<!-- item:{b['id']} -->" in lista
        hist, _ = progresso.historico(pessoa)
        feito = {i["id"]: (i["feito"], i["feito_em"]) for i in hist}
        assert feito[a["id"]] == (True, date(2026, 12, 8)), "a data do ✅ manda"
        assert feito[b["id"]] == (True, date.fromisoformat(b["data"])), "feito por mensagem"
        assert feito[c_["id"]][0] is False, "[-] é cancelado, não feito"
        assert feito[d["id"]][0] is False

        _, out = planejar_(ck2, "--aplicar")
        novos = itens(pessoa, "2026-12-14--2026-12-20")
        unid = [i["unidade"] for i in novos if i["tipo"] == "estudo"]
        assert a["unidade"] not in unid and b["unidade"] not in unid, "feito não volta"
        assert c_["unidade"] in unid and d["unidade"] in unid, "não feito volta, de onde parou"
        rev_a = [i for i in novos if i["tipo"] == "revisao" and i["unidade"] == a["unidade"]]
        assert rev_a and rev_a[0]["etapa"] == 7 and rev_a[0]["data"] == "2026-12-15", \
            "a +1 esquecida é absorvida pela +7, contada do ✅ de 08/12"


def test_revisao_some_depois_do_horizonte():
    with cenario() as (raiz, _, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        its = itens(pessoa, "2026-12-07--2026-12-13")
        primeiro = next(i for i in its if i["tipo"] == "estudo")
        marcar(pessoa, "2026-12-07--2026-12-13", {primeiro["id"]: "x"})
        ck2 = novo_checkin(raiz, pessoa, "2027-02-15", "2027-02-21",
                           {f"2027-02-{x}": "1h" for x in range(15, 22)})
        rc, out = planejar_(ck2, "--aplicar")
        assert any("saíram das revisões" in a for a in out["avisos"]), out["avisos"]
        novos = itens(pessoa, "2027-02-15--2027-02-21")
        assert not any(i["tipo"] == "revisao" and i["unidade"] == primeiro["unidade"]
                       for i in novos), "a unidade de dezembro não volta às revisões"
        assert any(i["tipo"] == "revisao" for i in novos), "as do estudo novo, sim"


def test_simulado_vence_ocupa_o_dia_mais_longo_e_usa_prova_do_cargo():
    with cenario() as (raiz, _, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        assert not any(i["tipo"] == "simulado" for i in itens(pessoa, "2026-12-07--2026-12-13")), \
            "a cada 2 semanas: não vence na primeira"
        tempos = {"2026-12-21": "1h", "2026-12-22": "6h", "2026-12-23": "5h30", "2026-12-24": "1h"}
        ck2 = novo_checkin(raiz, pessoa, "2026-12-21", "2026-12-24", tempos)
        _, out = planejar_(ck2, "--aplicar")
        its = itens(pessoa, "2026-12-21--2026-12-24")
        sim = [i for i in its if i["tipo"] == "simulado"]
        assert len(sim) == 1 and sim[0]["data"] == "2026-12-22" and sim[0]["minutos"] == 300, sim
        assert sim[0]["prova"] == "prova-bb-2023-agente-comercial-a.pdf"
        assert [i["tipo"] for i in its if i["data"] == "2026-12-22"] == ["simulado"], "o dia é dele"
        assert any(i["tipo"] == "correcao" and i["data"] == "2026-12-23" for i in its)
        md = (pessoa / "planos" / "2026-12-21--2026-12-24.md").read_text(encoding="utf-8")
        assert "prova-bb-2023-agente-comercial-a-gabarito.pdf|gabarito" in md
        assert "agente-de-tecnologia" not in md, "prova de outro cargo não é simulado deste"

        marcar(pessoa, "2026-12-21--2026-12-24", {sim[0]["id"]: "x"})
        ck3 = novo_checkin(raiz, pessoa, "2027-01-04", "2027-01-10",
                           {f"2027-01-{x:02d}": "6h" for x in range(4, 11)})
        _, out = planejar_(ck3)
        prox = [x for v in out["agenda"].values() for x in v if "Simulado" in x]
        assert prox and "agente-comercial-b" in prox[0], "prova feita não se repete"


def test_simulado_sem_dia_que_caiba_vira_pendencia():
    with cenario(simulado_a_cada_semanas="1") as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-20",
                          {f"2026-12-{x:02d}": "1h" for x in range(7, 21)})
        _, out = planejar_(ck)
        assert any("simulado vencido" in p and "5 h" in p for p in out["pendencias"]), out
        assert not any("Simulado" in x for v in out["agenda"].values() for x in v)


def test_discursiva_so_quando_o_cargo_tem_e_a_pessoa_topa():
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        _, out = planejar_(ck)
        assert sum("Discursiva" in x for v in out["agenda"].values() for x in v) == 1
        assert any("Discursiva" in x for x in out["agenda"]["2026-12-12"]), "no dia com mais tempo"
    with cenario(discursiva=False) as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        _, out = planejar_(ck)
        assert not any("Discursiva" in x for v in out["agenda"].values() for x in v)
    with cenario(discursiva_por_semana="não") as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        _, out = planejar_(ck)
        assert not any("Discursiva" in x for v in out["agenda"].values() for x in v)


def test_plano_existente_e_pulado_e_forcar_nao_apaga_progresso():
    with cenario() as (raiz, c, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck, "--aplicar")
        md = pessoa / "planos" / "2026-12-07--2026-12-13.md"
        antes = md.read_bytes()
        rc, out = planejar_(ck, "--aplicar")
        assert rc == 0 and out["status"] == "PULADO" and md.read_bytes() == antes
        bk = raiz / "backup"
        rc, out = planejar_(ck, "--aplicar", "--forcar", "--backup-dir", bk)
        assert rc == 0 and out["aplicado"] and len(out["backup"]) == 2, out
        primeiro = itens(pessoa, "2026-12-07--2026-12-13")[0]["id"]
        marcar(pessoa, "2026-12-07--2026-12-13", {primeiro: "x"})
        marcado = md.read_bytes()
        rc, out = planejar_(ck, "--aplicar", "--forcar", "--backup-dir", bk)
        assert rc == 2 and out["erro"] == "plano_com_progresso" and md.read_bytes() == marcado
        rc, out = planejar_(ck, "--aplicar", "--forcar", "--backup-dir", c / "bk")
        assert rc == 2, "backup dentro do vault nunca"


def test_periodo_que_cruza_outro_e_recusado():
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck, "--aplicar")
        rc, out = rodar(checkin, "novo", "--pessoa-dir", pessoa, "--inicio", "2026-12-10",
                        "--fim", "2026-12-16")
        assert rc == 2 and out["erro"] == "periodo_sobreposto", out
        rc, out = rodar(checkin, "novo", "--pessoa-dir", pessoa, "--inicio", "2026-12-01",
                        "--fim", "2027-01-30")
        assert rc == 2 and out["erro"] == "periodo_invalido", out


def test_checkin_mensagem_e_nota_tem_as_mesmas_perguntas():
    with cenario() as (raiz, _, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        rodar(checkin, "novo", "--pessoa-dir", pessoa, "--inicio", "2026-12-14", "--fim",
              "2026-12-20", "--aplicar")
        ck2 = pessoa / "checkins" / "2026-12-14--2026-12-20.md"
        nota = ck2.read_text(encoding="utf-8")
        _, msg = rodar(checkin, "mensagem", ck2)
        n_itens = len(itens(pessoa, "2026-12-07--2026-12-13"))
        perg_nota = re.findall(r"^## (\d+)\. (.+)$", nota, re.M)
        perg_msg = re.findall(r"^(\d+)\. (.+?) \(", msg, re.M)[:len(perg_nota)]
        assert [p for _, p in perg_nota] == [p for _, p in perg_msg], (perg_nota, perg_msg)
        assert len(re.findall(r"<!-- item:", nota)) == n_itens
        r = raiz / "r.json"
        r.write_text(json.dumps({"campos": {"feitos": str(n_itens + 1)}}), encoding="utf-8")
        rc, out = rodar(checkin, "preencher", ck2, "--respostas", r, "--aplicar")
        assert rc == 2 and "fora da lista" in out["mensagem"] and ck2.read_text() == nota
        r.write_text(json.dumps({"dias": {"2026-12-14": {"tempo": "uma tarde"}}}), encoding="utf-8")
        rc, out = rodar(checkin, "preencher", ck2, "--respostas", r)
        assert rc == 2 and "não entendi o tempo" in out["mensagem"], "nunca adivinha"


def test_datas_sem_estudo_do_perfil_avisam_e_o_checkin_vale():
    with cenario() as (raiz, _, pessoa):
        ck = novo_checkin(raiz, pessoa, "2026-12-21", "2026-12-27",
                          {f"2026-12-{x}": "1h" for x in range(21, 28)})
        _, out = planejar_(ck)
        assert any("25/12" in a and "vale o check-in" in a for a in out["avisos"]), out["avisos"]
        assert out["agenda"]["2026-12-25"], "o tempo que a pessoa deu é usado"


def reconciliar_de_verdade(raiz: Path, c: Path, nome: str = "BB_2027") -> Path:
    """A oficial gerada ao lado (como a concurso-prep faria: a mesma estrutura, sem o
    estudo, que é de cada pessoa) e amarrada pelo `reconciliar.py` da prep, de verdade."""
    import subprocess
    oficial = c.parent / nome
    shutil.copytree(c, oficial, ignore=shutil.ignore_patterns("10-ESTUDO"))
    meta = json.loads((oficial / ".meta.json").read_text(encoding="utf-8"))
    meta["modo"] = "oficial"
    meta.pop("versao", None)
    (oficial / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SKILLS / "concurso-prep" / "scripts" / "reconciliar.py"),
                        "--anterior", str(c), "--nova", str(oficial), "--aplicar",
                        "--backup-dir", str(raiz / "bk")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    assert json.loads((oficial / ".meta.json").read_text(encoding="utf-8"))["reconciliado_de"] == c.name
    return oficial


def test_topico_estudado_que_ganha_assuntos_passa_o_estudo_a_eles():
    """O tópico foi estudado pelo mapa; depois ganhou dois assuntos aprofundados. Os
    assuntos herdam o estudo (data e revisões): nada de estudar do zero, e as revisões
    seguem, já apontando para a nota do assunto. A sessão continua contando uma vez."""
    with cenario() as (raiz, c, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        its = itens(pessoa, "2026-12-07--2026-12-13")
        feito = next(i for i in its if i["tipo"] == "estudo" and i["unidade"].count("/") == 1)
        marcar(pessoa, "2026-12-07--2026-12-13", {feito["id"]: "x 2026-12-07"})
        mid, tid = feito["unidade"].split("/")
        base = c / CARGO if mid == "vendas-e-negociacao" else c / "_COMUM"
        for a in ("parte-um", "parte-dois"):
            _assunto(base, mid, a, "padrao--fonte", [tid], a.replace("-", " ").title())
        filhas = {f"{mid}/{tid}/parte-dois", f"{mid}/{tid}/parte-um"}
        ck2 = novo_checkin(raiz, pessoa, "2026-12-14", "2026-12-20",
                           {f"2026-12-{x}": "1h40" for x in range(14, 21)})
        rc, out = planejar_(ck2, "--aplicar")
        assert rc == 0, out
        novos = itens(pessoa, "2026-12-14--2026-12-20")
        assert not [i for i in novos if i["tipo"] == "estudo" and i["unidade"] in filhas], \
            "os assuntos do tópico estudado não voltam como estudo"
        revs = {i["unidade"] for i in novos if i["tipo"] == "revisao"}
        assert filhas <= revs, f"a revisão de +7 segue em cada assunto: {revs}"
        assert not any("não existe" in a for a in out["avisos"]), out["avisos"]
        dados = painel.dados(painel.montar(pessoa, date(2026, 12, 14)))
        m = next(x for x in dados["por_materia"] if x["materia_id"] == mid)
        assert m["sessoes_feitas"] == 1, "foi uma sessão só, não uma por assunto"
        assert m["unidades_estudadas"] >= 2, m


def test_unidade_estudada_que_sumiu_do_conteudo_vira_aviso():
    """O mapa mudou e o tópico estudado não existe mais com aquele id: o plano e o painel
    dizem quantas unidades estudadas ficaram de fora e quais. Antes, a revisão sumia calada."""
    with cenario() as (raiz, c, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        feito = next(i for i in itens(pessoa, "2026-12-07--2026-12-13")
                     if i["tipo"] == "estudo" and i["unidade"].count("/") == 1)
        marcar(pessoa, "2026-12-07--2026-12-13", {feito["id"]: "x 2026-12-07"})
        mapa = next(m for m in c.rglob("*.md") if "03-MAPAS" in str(m)
                    and conteudo.topicos_do_mapa(m)
                    and any(t["id"] == feito["topico_id"] for t in conteudo.topicos_do_mapa(m)))
        t = next(t for t in conteudo.topicos_do_mapa(mapa) if t["id"] == feito["topico_id"])
        mapa.write_text(mapa.read_text(encoding="utf-8").replace(
            f"## {t['cabecalho']}", f"## {t['numero']}. Título reescrito pelo edital"), encoding="utf-8")
        ck2 = novo_checkin(raiz, pessoa, "2026-12-14", "2026-12-20",
                           {f"2026-12-{x}": "1h40" for x in range(14, 21)})
        rc, out = planejar_(ck2, "--aplicar")
        assert rc == 0, out
        aviso = [a for a in out["avisos"] if "não existe(m) mais no conteúdo atual" in a]
        assert aviso and feito["unidade"] in aviso[0], out["avisos"]
        assert feito["unidade"] in (pessoa / "planos" / "2026-12-14--2026-12-20.md").read_text(
            encoding="utf-8"), "o aviso chega à nota do plano"
        p = painel.montar(pessoa, date(2026, 12, 14))
        assert any(feito["unidade"] in a for a in p["avisos"]), p["avisos"]


def test_primeiro_checkin_da_oficial_pergunta_pelo_ultimo_plano_da_prevista():
    """Edital saiu no meio do período. O primeiro check-in da oficial pergunta o que a
    pessoa fez do último plano da PREVISTA, e o que ela diz por mensagem conta: a
    unidade feita não volta como estudo e ganha a revisão. Antes, o check-in não tinha
    plano anterior e o feito se perdia. Os dois planos moram na pasta da pessoa."""
    with cenario() as (raiz, c, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        its = itens(pessoa, "2026-12-07--2026-12-13")
        n, feito = next((n, i) for n, i in enumerate(its, 1) if i["tipo"] == "estudo")
        oficial = reconciliar_de_verdade(raiz, c)
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", oficial, "--cargo", CARGO, "--pessoa",
                        "PESSOA-A", "--copiar-respostas-de",
                        inscricao(c) / "perfil-do-cargo.md", "--aplicar")
        assert rc == 0, out
        ck2 = novo_checkin(raiz, pessoa, "2026-12-14", "2026-12-20",
                           {f"2026-12-{x}": "1h40" for x in range(14, 21)}, feitos=str(n))
        texto = ck2.read_text(encoding="utf-8")
        assert "plano_anterior: 2026-12-07--2026-12-13" in texto, texto[:600]
        assert f"plano_anterior_versao: {c.name}" in texto
        assert f"<!-- item:{feito['id']} -->" in texto
        rc, out = rodar(checkin, "mensagem", ck2)
        assert rc == 0 and "Do plano anterior" in out, out
        rc, out = planejar_(ck2, "--aplicar")
        assert rc == 0, out
        assert json.loads((pessoa / "planos" / "2026-12-14--2026-12-20.json")
                          .read_text(encoding="utf-8"))["concurso"] == oficial.name
        novos = itens(pessoa, "2026-12-14--2026-12-20")
        assert not any(i["tipo"] == "estudo" and i["unidade"] == feito["unidade"] for i in novos)
        assert any(i["tipo"] == "revisao" and i["unidade"] == feito["unidade"] for i in novos), \
            "o feito por mensagem na oficial vale para o plano da prevista"


def test_o_historico_segue_a_cadeia_de_versoes():
    """Edital saiu: a inscrição da prevista fica onde está e o perfil do cargo nasce na
    oficial. O que foi estudado na prevista não volta ao plano da oficial."""
    with cenario() as (raiz, c, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        feito = next(i for i in itens(pessoa, "2026-12-07--2026-12-13") if i["tipo"] == "estudo")
        marcar(pessoa, "2026-12-07--2026-12-13", {feito["id"]: "x"})
        oficial = c.parent / "BB_2027"
        shutil.copytree(c, oficial, ignore=shutil.ignore_patterns("10-ESTUDO"))
        meta = json.loads((oficial / ".meta.json").read_text(encoding="utf-8"))
        meta.update({"versao": "V2-OFICIAL", "reconciliado_de": CONCURSO})
        (oficial / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", oficial, "--cargo", CARGO, "--pessoa",
                        "PESSOA-A", "--copiar-respostas-de",
                        inscricao(c) / "perfil-do-cargo.md", "--aplicar")
        assert rc == 0, out
        assert out["notas"]["pessoa"]["status"] == "PULADO", "o perfil da pessoa é um só"
        assert out["notas"]["cargo"]["status"] == "FEITO" and out["respostas_copiadas"], out
        ck2 = novo_checkin(raiz, pessoa, "2026-12-14", "2026-12-20",
                           {f"2026-12-{x}": "1h40" for x in range(14, 21)})
        rc, out = planejar_(ck2, "--aplicar")
        assert rc == 0, out
        novos = itens(pessoa, "2026-12-14--2026-12-20")
        assert not any(i["tipo"] == "estudo" and i["unidade"] == feito["unidade"] for i in novos)
        assert any(i["tipo"] == "revisao" and i["unidade"] == feito["unidade"] for i in novos), \
            "e as revisões dele continuam"
        insc = progresso.inscricao_unica(pessoa)
        assert insc["concurso_dir"] == oficial, "a inscrição da prevista não conta mais"
        assert inscricao(c).is_dir(), "e fica onde está, como registro"


if __name__ == "__main__":
    testes = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    falhas = 0
    for nome, t in testes:
        try:
            t()
            print(f"  PASS  {nome}")
        except Exception as exc:        # noqa: BLE001
            falhas += 1
            print(f"  FAIL  {nome}: {type(exc).__name__}: {exc}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)

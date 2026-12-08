#!/usr/bin/env python3
"""Suíte do plano de quem estuda mais de um cargo (fase 5b do ADR de 08/12/2026).

A pessoa tem um check-in e um plano só, porque o tempo do dia é um só. Aqui se prova:

- dois cargos do MESMO concurso: a matéria do `_COMUM` é estudada uma vez e conta nos
  dois, e cada cargo recebe o que é só dele;
- dois concursos: a mesma chave (`lingua-portuguesa/…`) não se confunde entre eles, o
  tempo se reparte pela divisão automática ou pela declarada no check-in, e a divisão que
  não fecha é recusada, nunca completada por palpite;
- um simulado por vez, para a pessoa, e a discursiva alternando entre os cargos;
- o painel junta o tempo e separa o resto por inscrição.

Até a 0.10.0 tudo isto era recusado com `varios_cargos`: estes testes falham lá. A
fixture é a mesma do `test_planejar.py`, montada pelos geradores reais. Pessoa: `PESSOA-A`.
"""
from __future__ import annotations

import contextlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import test_planejar as tp                                  # noqa: E402

CARGO, TI = tp.CARGO, tp.TI

MAPA_TI = """---
materia_id: ti
---

# 📚 Mapa de Estudo — TI

## 1. Banco de dados

### Subtópicos derivados
- [ ] SQL

## 2. Redes

### Subtópicos derivados
- [ ] TCP/IP
"""

RESPOSTAS_DO_CARGO = {"campos": {"concursos_anteriores": "nunca", "conhece_banca": "não",
                                 "meta": "passar nesta edição"}}


def _dias(inicio: str, n: int, tempo: str) -> dict[str, str]:
    from datetime import date, timedelta
    d0 = date.fromisoformat(inicio)
    return {(d0 + timedelta(days=k)).isoformat(): tempo for k in range(n)}


def _fim(inicio: str, n: int) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(inicio) + timedelta(days=n - 1)).isoformat()


def _inscrever(raiz: Path, c: Path, cargo: str, pessoa: Path, niveis: dict[str, int]) -> None:
    rc, out = tp.rodar(tp.iniciar_pessoa, "--concurso-dir", c, "--cargo", cargo, "--pessoa",
                       "PESSOA-A", "--data", "2026-12-06", "--aplicar")
    assert rc == 0, out
    r = raiz / f"resp-{c.name}-{cargo}.json"
    r.write_text(json.dumps(dict(RESPOSTAS_DO_CARGO, materias={
        k: {"nivel": v, "gosta": "sim"} for k, v in niveis.items()}), ensure_ascii=False),
        encoding="utf-8")
    rc, out = tp.rodar(tp.perfil, "preencher", pessoa, "--respostas", r, "--inscricao",
                       f"{c.name}/{cargo}", "--aplicar")
    assert rc == 0, out


@contextlib.contextmanager
def dois_cargos():
    """PESSOA-A no Agente Comercial e no Agente de Tecnologia do mesmo concurso."""
    with tp.cenario() as (raiz, c, pessoa):
        mp = tp._importar_de("concurso-prep", "matriz_prova")
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        meta = mp.aplicar(meta, mp.planejar(meta, [TI], False), "2026-12-06")
        (c / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        (c / TI / "03-MAPAS-MATERIAS").mkdir(parents=True)
        (c / TI / "03-MAPAS-MATERIAS" / "09-ti.md").write_text(MAPA_TI, encoding="utf-8")
        _inscrever(raiz, c, TI, pessoa, {"lingua-portuguesa": 2, "matematica": 3, "ti": 0})
        yield raiz, c, pessoa


@contextlib.contextmanager
def dois_concursos(**campos):
    """PESSOA-A no Agente Comercial do BB e no de um segundo concurso, de sigla OUT, com
    o mesmo conteúdo: as mesmas chaves nos dois. `campos` vão para o perfil da pessoa."""
    with tp.cenario(**campos) as (raiz, c, pessoa):
        outro = c.parent / "OUTRO_2027"
        shutil.copytree(c, outro, ignore=shutil.ignore_patterns("10-ESTUDO"))
        meta = json.loads((outro / ".meta.json").read_text(encoding="utf-8"))
        meta["orgao_sigla"] = "OUT"
        (outro / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        _inscrever(raiz, outro, CARGO, pessoa,
                   {"lingua-portuguesa": 2, "matematica": 3, "vendas-e-negociacao": 0})
        yield raiz, c, outro, pessoa


def plano(pessoa: Path, inicio: str, fim: str) -> dict:
    return json.loads((pessoa / "planos" / f"{inicio}--{fim}.json").read_text(encoding="utf-8"))


def estudos(js: dict) -> list[tuple[str, str]]:
    return [(it["concurso"], it["unidade"]) for it in js["itens"] if it["tipo"] == "estudo"]


# --------------------------------------------------------------------------- #
# dois cargos do mesmo concurso
# --------------------------------------------------------------------------- #
def test_dois_cargos_um_plano_e_o_comum_estudado_uma_vez():
    with dois_cargos() as (raiz, c, pessoa):
        i, f = "2026-12-07", "2026-12-13"
        ck = tp.novo_checkin(raiz, pessoa, i, f, tp.SEMANA_1)
        texto_ck = ck.read_text(encoding="utf-8")
        # um concurso só: não há divisão a perguntar
        assert "divisao::" not in texto_ck and f"inscricoes: [{c.name}/{CARGO}, {c.name}/{TI}]" \
            in texto_ck, texto_ck[:400]
        rc, out = tp.planejar_(ck, "--aplicar")
        assert rc == 0, out
        js = plano(pessoa, i, f)
        assert js["concurso"] is None and js["cargo"] is None
        assert [(x["concurso"], x["cargo"]) for x in js["inscricoes"]] == [(c.name, CARGO), (c.name, TI)]
        assert all(it.get("cargo") in (CARGO, TI) for it in js["itens"] if it["tipo"] != "revisao_pedida")
        es = estudos(js)
        assert len(es) == len(set(es)), es                       # nada estudado duas vezes
        # o ciclo tem as matérias dos dois cargos; a do _COMUM, nas duas
        ciclo = {(x["cargo"], x["materia_id"]) for x in js["ciclo"]}
        assert {(CARGO, "lingua-portuguesa"), (TI, "lingua-portuguesa"), (CARGO, "vendas-e-negociacao"),
                (TI, "ti")} <= ciclo, ciclo
        # cada sessão do _COMUM conta para os dois cargos
        lp = {x["cargo"]: x["sessoes_neste_plano"] for x in js["ciclo"]
              if x["materia_id"] == "lingua-portuguesa"}
        assert lp[CARGO] == lp[TI], lp
        md = (pessoa / "planos" / f"{i}--{f}.md").read_text(encoding="utf-8")
        assert "| Concurso | Matéria |" in md and "2 cargos" in md, md[:800]
        assert not re.search(r"^\|.*\[\[[^\]]*[^\\]\|[^\]]*\]\]", md, re.M), "barra crua em tabela"

        # o estudo do _COMUM feito no plano 1 não volta no plano 2, em nenhum dos cargos
        tp.marcar(pessoa, f"{i}--{f}", {it["id"]: "x" for it in js["itens"]})
        i2, f2 = "2026-12-14", "2026-12-20"
        ck2 = tp.novo_checkin(raiz, pessoa, i2, f2, _dias(i2, 7, "1h40"))
        rc, out = tp.planejar_(ck2, "--aplicar")
        assert rc == 0, out
        repetidos = set(estudos(plano(pessoa, i2, f2))) & set(es)
        assert not repetidos, repetidos


# --------------------------------------------------------------------------- #
# dois concursos
# --------------------------------------------------------------------------- #
def test_dois_concursos_a_mesma_chave_nao_se_confunde_e_um_simulado_so():
    with dois_concursos() as (raiz, c, outro, pessoa):
        i = "2026-12-07"
        f = _fim(i, 28)
        dias = _dias(i, 28, "2h")
        dias.update({"2026-12-20": "6h", "2026-12-27": "6h"})    # o bloco da prova (5 h)
        ck = tp.novo_checkin(raiz, pessoa, i, f, dias)
        assert "divisao_entre: [BB, OUT]" in ck.read_text(encoding="utf-8")
        rc, out = tp.planejar_(ck, "--aplicar")
        assert rc == 0, out
        js = plano(pessoa, i, f)
        es = estudos(js)
        assert len(es) == len(set(es)), es
        # a mesma unidade, estudada nos dois concursos: são duas, não uma
        por_unidade: dict[str, set] = {}
        for conc, u in es:
            por_unidade.setdefault(u, set()).add(conc)
        assert any(v == {c.name, outro.name} for v in por_unidade.values()), por_unidade
        # a frequência do simulado é da pessoa: um no período, não um por concurso
        sims = [it for it in js["itens"] if it["tipo"] == "simulado"]
        assert len(sims) == 1, sims
        # a discursiva alterna entre os concursos que a têm
        disc = {it["concurso"] for it in js["itens"] if it["tipo"] == "discursiva"}
        assert disc == {c.name, outro.name}, disc
        # automática, com o mesmo nível nas duas e sem data de prova: metade para cada
        assert js["divisao"] == "automatica"
        assert [x["fatia"] for x in js["inscricoes"]] == [0.5, 0.5], js["inscricoes"]


def test_divisao_declarada_no_checkin_e_a_que_nao_fecha_e_recusada():
    with dois_concursos() as (raiz, c, outro, pessoa):
        i, f = "2026-12-07", "2026-12-13"
        dias = _dias(i, 7, "2h")
        for errada, trecho in (("BB 70%, XYZ 30%", "XYZ"), ("BB 70%", "OUT"),
                               ("BB 60%, OUT 30%", "90")):
            ck = tp.novo_checkin(raiz, pessoa, i, f, dias, divisao=errada)
            rc, out = tp.planejar_(ck)
            assert rc == 2 and out["erro"] == "divisao_invalida" and trecho in out["mensagem"], out
            ck.unlink()
        ck = tp.novo_checkin(raiz, pessoa, i, f, dias, divisao="BB 80%, OUT 20%")
        rc, out = tp.planejar_(ck, "--aplicar")
        assert rc == 0 and out["divisao"]["origem"] == "declarada", out
        js = plano(pessoa, i, f)
        assert [x["fatia"] for x in js["inscricoes"]] == [0.8, 0.2], js["inscricoes"]
        minutos = {x["concurso"]: x["minutos_neste_plano"] for x in js["inscricoes"]}
        assert minutos[c.name] > 2 * minutos[outro.name], minutos


def test_urgencia_puxa_o_tempo_para_a_prova_mais_proxima():
    with dois_concursos() as (raiz, c, outro, pessoa):
        meta = json.loads((outro / ".meta.json").read_text(encoding="utf-8"))
        meta["datas_chave"] = {"prova_data": "2027-01-06"}          # 30 dias do início
        (outro / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        i, f = "2026-12-07", "2026-12-13"
        ck = tp.novo_checkin(raiz, pessoa, i, f, _dias(i, 7, "2h"))
        rc, out = tp.planejar_(ck)
        assert rc == 0, out
        fatias = {x["rotulo"]: x["fatia"] for x in out["divisao"]["inscricoes"]}
        # 30 dias: urgência 1 + 2 × 150/180 = 2,67 contra 1 → 72,7% e 27,3%
        assert fatias == {"OUT": 0.7273, "BB": 0.2727}, fatias


# --------------------------------------------------------------------------- #
# painel
# --------------------------------------------------------------------------- #
def test_painel_junta_o_tempo_e_separa_o_resto_por_inscricao():
    with dois_concursos() as (raiz, c, outro, pessoa):
        i, f = "2026-12-07", "2026-12-13"
        ck = tp.novo_checkin(raiz, pessoa, i, f, _dias(i, 7, "2h"))
        assert tp.planejar_(ck, "--aplicar")[0] == 0
        js = plano(pessoa, i, f)
        tp.marcar(pessoa, f"{i}--{f}", {js["itens"][0]["id"]: "x"})
        rc, out = tp.rodar(tp.painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert rc == 0, out
        dados = json.loads((pessoa / "00-PAINEL.json").read_text(encoding="utf-8"))
        assert dados["concurso"] is None and len(dados["inscricoes"]) == 2, dados.keys()
        assert [x["rotulo"] for x in dados["inscricoes"]] == ["BB", "OUT"]
        # o tempo é um período só, com todos os itens do plano
        assert len(dados["periodos"]) == 1 and dados["periodos"][0]["itens"] == len(js["itens"])
        assert dados["periodos"][0]["itens_feitos"] == 1
        md = (pessoa / "00-PAINEL.md").read_text(encoding="utf-8")
        assert "## BB · " in md and "## OUT · " in md and md.count("## Tempo") == 1, md[:900]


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

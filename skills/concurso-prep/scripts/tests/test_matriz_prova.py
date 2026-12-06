#!/usr/bin/env python3
"""Suíte do `matriz_prova.py`. Roda standalone e com pytest.

As fixtures têm a FORMA real dos três `.meta.json` do vault — não uma invenção:
- BB_2027_PREVISTO: `materias[].questoes` com os números do Agente de Tecnologia,
  `cargos_gerados[].especificos` com questões e pontos de cada cargo, e os blocos da
  objetiva com `valor_questao` (básicos comuns, específicos do Tecnologia);
- SEDES_2026: só `materias[].questoes_est` e o peso por grupo, com cargos cujas
  matérias específicas não estão no `.meta.json`;
- ANPD_2027_PREVISTO (versão leve): nenhuma matéria com número de questões.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))

import diff_editais                                         # noqa: E402
import matriz_prova                                         # noqa: E402

AC, AT = "AGENTE-COMERCIAL", "AGENTE-DE-TECNOLOGIA"


def meta_bb() -> dict:
    def m(mid, nome, cargos, tipo, q):
        return {"materia_id": mid, "nome": nome, "cargos_ids": cargos, "tipo": tipo,
                "questoes": q, "topicos": ["1 - x"]}
    ambos = [AC, AT]
    return {
        "orgao_sigla": "BB", "banca": "Fundação Cesgranrio", "modo": "previsto",
        "materias": [
            m("lingua-portuguesa", "Língua Portuguesa", ambos, "gerais", 10),
            m("lingua-inglesa", "Língua Inglesa", ambos, "gerais", 5),
            m("matematica", "Matemática", ambos, "gerais", 5),
            m("atualidades-mercado-financeiro", "Atualidades do Mercado Financeiro", ambos, "gerais", 5),
            m("probabilidade-estatistica", "Probabilidade e Estatística", [AT], "especificos_cargo", 5),
            m("conhecimentos-bancarios", "Conhecimentos Bancários", ambos, "especificos_comuns", 5),
            m("tecnologia-da-informacao", "Tecnologia da Informação", [AT], "especificos_cargo", 35),
            m("conhecimentos-de-informatica", "Conhecimentos de Informática", [AC], "especificos_cargo", None),
            m("matematica-financeira", "Matemática Financeira", [AC], "especificos_cargo", None),
            m("vendas-e-negociacao", "Vendas e Negociação", [AC], "especificos_cargo", None),
        ],
        "cargos_gerados": [
            {"slug": AT, "especificos": [
                {"nome": "Probabilidade e Estatística", "questoes": 5, "pontos": 7.5},
                {"nome": "Conhecimentos Bancários", "questoes": 5, "pontos": 7.5},
                {"nome": "Tecnologia da Informação", "questoes": 35, "pontos": 52.5}]},
            {"slug": AC, "horas_dia": 4, "especificos": [
                {"nome": "Matemática Financeira", "questoes": 5, "pontos": 7.5},
                {"nome": "Conhecimentos Bancários", "questoes": 10, "pontos": 15.0},
                {"nome": "Conhecimentos de Informática", "questoes": 15, "pontos": 22.5},
                {"nome": "Vendas e Negociação", "questoes": 15, "pontos": 22.5}]},
        ],
        "estrutura_prova": {"objetiva": {
            "total_questoes": 70, "total_pontos": 100.0,
            "blocos": [
                {"bloco": "Conhecimentos Básicos", "disciplinas": [
                    {"nome": "Língua Portuguesa", "questoes": 10, "valor_questao": 1.5},
                    {"nome": "Língua Inglesa", "questoes": 5, "valor_questao": 1.0},
                    {"nome": "Matemática", "questoes": 5, "valor_questao": 1.5},
                    {"nome": "Atualidades do Mercado Financeiro", "questoes": 5, "valor_questao": 1.0}]},
                {"bloco": "Conhecimentos Específicos", "disciplinas": [
                    {"nome": "Probabilidade e Estatística", "questoes": 5, "valor_questao": 1.5},
                    {"nome": "Conhecimentos Bancários", "questoes": 5, "valor_questao": 1.5},
                    {"nome": "Tecnologia da Informação", "questoes": 35, "valor_questao": 1.5}]}]},
            "discursiva": {"presente": True}},
        "estrutura_prova_por_cargo": {AC: {"discursiva": {"presente": True, "tipo": "redação"},
                                           "titulos": {"presente": False}}},
    }


def meta_sedes() -> dict:
    todos = ["AGENTE-SOCIAL", "ASSISTENTE-SOCIAL", "CUIDADOR-SOCIAL"]
    def m(mid, cargos, tipo, q):
        return {"materia_id": mid, "nome": mid, "cargos_ids": cargos, "tipo": tipo, "questoes_est": q}
    return {"estrutura_prova": {"objetiva": {
                "total_questoes": 60,
                "conhecimentos_gerais": {"qtd": 20, "peso": 1, "pontos": 20},
                "conhecimentos_especificos": {"qtd": 40, "peso": 2, "pontos": 80}}},
            "materias": [m("lingua-portuguesa", todos, "gerais", 11),
                         m("conhecimentos-df", todos, "gerais", 9),
                         m("fundamentos-suas", ["AGENTE-SOCIAL", "CUIDADOR-SOCIAL"], "especificos_comuns", 13),
                         m("programas-beneficios-df", todos, "especificos_comuns", 13),
                         m("especificos-agente-social", ["AGENTE-SOCIAL"], "especificos_cargo", 14)]}


def meta_anpd_leve() -> dict:
    return {"gerado_sem": ["mapas de matéria", "pasta do cargo"],
            "estrutura_prova": {"objetiva": {"total_questoes": 120}, "estimada": True},
            "materias": [{"materia_id": "protecao-dados-pessoais", "nome": "Proteção de Dados Pessoais",
                          "cargos_ids": ["ESPECIALISTA"], "tipo": "especificos_comuns"}]}


@contextlib.contextmanager
def concurso(meta: dict):
    raiz = Path(tempfile.mkdtemp(prefix="matriz-"))
    try:
        (raiz / "vault" / ".obsidian").mkdir(parents=True)
        c = raiz / "vault" / "CONCURSOS" / "BB_2027_PREVISTO"
        c.mkdir(parents=True)
        (c / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        yield raiz, c
    finally:
        shutil.rmtree(raiz, ignore_errors=True)


def rodar(*args) -> tuple[int, dict]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = matriz_prova.main([str(a) for a in args])
    return rc, json.loads(out.getvalue())


def por_cargo(saida: dict) -> dict:
    return {op["cargo"]: op for op in saida["cargos"]}


def test_bb_agente_comercial_sai_com_os_numeros_do_proprio_cargo():
    p = matriz_prova.propor(meta_bb(), AC)
    linhas = {x["materia_id"]: (x["questoes"], x["valor_questao"], x["fonte"]) for x in p["materias"]}
    assert linhas["conhecimentos-bancarios"] == (10, 1.5, "cargos_gerados"), \
        "Conhecimentos Bancários vale 10 no Comercial; o 5 de `materias[]` é do Tecnologia"
    assert linhas["lingua-portuguesa"] == (10, 1.5, "blocos") and linhas["lingua-inglesa"] == (5, 1.0, "blocos")
    assert "tecnologia-da-informacao" not in linhas and "probabilidade-estatistica" not in linhas
    assert [x["materia_id"] for x in p["materias"]] == [
        "lingua-portuguesa", "lingua-inglesa", "matematica", "atualidades-mercado-financeiro",
        "conhecimentos-bancarios", "conhecimentos-de-informatica", "matematica-financeira",
        "vendas-e-negociacao"], "na ordem do .meta.json"
    assert (p["total_questoes"], p["total_pontos"]) == (70, 100.0) and not p["pendencias"], p
    blocos = {x["materia_id"]: x["bloco"] for x in p["materias"]}
    assert blocos["vendas-e-negociacao"] == "Conhecimentos Específicos" \
        and blocos["matematica"] == "Conhecimentos Básicos", blocos


def test_bb_agente_de_tecnologia_tambem_fecha():
    p = matriz_prova.propor(meta_bb(), AT)
    assert (p["total_questoes"], p["total_pontos"]) == (70, 100.0) and not p["pendencias"], p
    assert {x["materia_id"]: x["questoes"] for x in p["materias"]}["conhecimentos-bancarios"] == 5


def test_soma_que_nao_fecha_e_pendencia_e_nao_e_gravada():
    with concurso(meta_sedes()) as (_, c):
        antes = (c / ".meta.json").read_bytes()
        rc, out = rodar(c, "--aplicar", "--backup-dir", c.parent.parent.parent / "bk")
        st = {k: v["status"] for k, v in por_cargo(out).items()}
        assert st == {"AGENTE-SOCIAL": "A-FAZER", "ASSISTENTE-SOCIAL": "INCOMPLETO",
                      "CUIDADOR-SOCIAL": "INCOMPLETO"}, st
        cuidador = por_cargo(out)["CUIDADOR-SOCIAL"]
        assert any("46 questões" in p and "60" in p for p in cuidador["pendencias"]), cuidador
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        epc = meta["estrutura_prova_por_cargo"]
        assert list(epc) == ["AGENTE-SOCIAL"], "só o cargo completo é gravado"
        assert epc["AGENTE-SOCIAL"]["objetiva"]["total_pontos"] == 100.0, "peso do grupo: 20×1 + 40×2"
        assert antes != (c / ".meta.json").read_bytes()


def test_numero_de_materia_dividida_entre_cargos_vem_com_aviso():
    p = matriz_prova.propor(meta_sedes(), "AGENTE-SOCIAL")
    assert all(x["fonte"] == "materias" for x in p["materias"])
    assert any("lingua-portuguesa" in a and "3 cargos" in a for a in p["avisos"]), p["avisos"]
    assert not any("especificos-agente-social" in a for a in p["avisos"]), "a do próprio cargo não avisa"


def test_versao_leve_sem_numeros_fica_incompleta():
    p = matriz_prova.propor(meta_anpd_leve(), "ESPECIALISTA")
    assert p["materias"] == [] and len(p["pendencias"]) == 1 and "nenhuma fonte" in p["pendencias"][0], p


def test_aplicar_preserva_o_que_o_cargo_ja_tinha_e_faz_backup_fora_do_vault():
    with concurso(meta_bb()) as (raiz, c):
        antes = (c / ".meta.json").read_bytes()
        rc, out = rodar(c, "--cargo", AC)
        assert rc == 0 and not out["aplicado"] and (c / ".meta.json").read_bytes() == antes, "simula"
        bk = raiz / "backup"
        rc, out = rodar(c, "--cargo", AC, "--aplicar", "--backup-dir", bk)
        assert rc == 0 and out["aplicado"] and "divergiu" not in out, out
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        e = meta["estrutura_prova_por_cargo"][AC]
        assert e["discursiva"] == {"presente": True, "tipo": "redação"} and e["titulos"] == {"presente": False}, \
            "discursiva e títulos do cargo continuam lá"
        assert e["objetiva"]["total_questoes"] == 70 and e["objetiva"]["origem"] == "matriz_prova.py"
        assert (bk / ".meta.json").read_bytes() == antes, "o backup é o .meta.json de antes"
        assert AT not in meta["estrutura_prova_por_cargo"], "--cargo limita a escrita"

        rc, out = rodar(c, "--cargo", AC, "--aplicar", "--backup-dir", bk)
        assert por_cargo(out)[AC]["status"] == "IGUAL" and not out["aplicado"], "segunda passada sem mudança"


def test_matriz_gravada_diferente_e_conflito_e_forcar_troca():
    with concurso(meta_bb()) as (raiz, c):
        bk = raiz / "backup"
        rodar(c, "--cargo", AC, "--aplicar", "--backup-dir", bk)
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        meta["estrutura_prova_por_cargo"][AC]["objetiva"]["materias"][0]["questoes"] = 12
        (c / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        mexido = (c / ".meta.json").read_bytes()
        rc, out = rodar(c, "--cargo", AC, "--aplicar", "--backup-dir", bk)
        assert por_cargo(out)[AC]["status"] == "CONFLITO" and (c / ".meta.json").read_bytes() == mexido
        assert por_cargo(out)[AC]["ja_gravada"]["materias"][0]["questoes"] == 12, "o JSON mostra a gravada"
        rc, out = rodar(c, "--cargo", AC, "--aplicar", "--forcar", "--backup-dir", bk)
        assert out["aplicado"] and (bk / ".meta.json.2").read_bytes() == mexido, "backup nunca apaga backup"


def test_backup_dentro_do_vault_e_recusado_sem_gravar():
    with concurso(meta_bb()) as (raiz, c):
        antes = (c / ".meta.json").read_bytes()
        rc, out = rodar(c, "--aplicar", "--backup-dir", raiz / "vault" / "bk")
        assert rc == 2 and out["erro"] == "backup_dir_recusado" and "vault" in out["mensagem"], out
        assert (c / ".meta.json").read_bytes() == antes


def test_cargo_desconhecido_e_recusado():
    with concurso(meta_bb()) as (_, c):
        rc, out = rodar(c, "--cargo", "AGENTE-X")
        assert rc == 2 and out["erro"] == "cargo_desconhecido" and AC in out["mensagem"], out


def test_o_diff_por_cargo_nao_muda_com_a_matriz():
    """O diff estrutural lê `estrutura_prova_por_cargo` (discursiva e títulos): a chave
    nova não pode aparecer nele como mudança."""
    antes = diff_editais._por_cargo_prova(meta_bb())
    novo = matriz_prova.aplicar(meta_bb(), matriz_prova.planejar(meta_bb(), [AC], False), "2026-12-06")
    assert diff_editais._por_cargo_prova(novo) == antes, diff_editais._por_cargo_prova(novo)
    assert novo["estrutura_prova_por_cargo"][AC]["objetiva"]["total_pontos"] == 100.0


if __name__ == "__main__":
    testes = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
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

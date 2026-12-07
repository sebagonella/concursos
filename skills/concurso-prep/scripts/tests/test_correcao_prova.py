#!/usr/bin/env python3
"""Suíte do `correcao_prova.py`. Roda standalone e com pytest.

O `.meta.json` da fixture é o do BB (`test_matriz_prova.meta_bb`, com a forma real do
vault) com a matriz gravada PELO `matriz_prova.py` — a regra se confere contra a matriz
que o gerador escreve, não contra uma inventada aqui.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import correcao_prova                                       # noqa: E402
import diff_editais                                         # noqa: E402
import matriz_prova                                         # noqa: E402
from test_matriz_prova import AC, AT, concurso, meta_bb     # noqa: E402

CRITERIOS_BB = [
    "Aproveitamento inferior a 50% do total da pontuação do conjunto das provas objetivas",
    "Aproveitamento inferior a 50% do total da pontuação da prova objetiva de Conhecimentos Básicos",
    "Aproveitamento inferior a 50% do total da pontuação da prova objetiva de Conhecimentos Específicos",
    "Nota 0 (zero) em qualquer uma das disciplinas",
]
REGRA_BB = {"tipo": "multipla_escolha", "alternativas": 5, "penalidade_por_erro": 0,
            "minimos": [{"escopo": "total", "percentual": 50},
                        {"escopo": "cada_bloco", "percentual": 50},
                        {"escopo": "cada_materia", "maior_que_pontos": 0}],
            "fonte": "item 7.4 do edital (critérios de eliminação)"}


def meta_com_matriz(cargos=(AC, AT)) -> dict:
    m = meta_bb()
    m["estrutura_prova"]["objetiva"]["criterios_eliminacao"] = CRITERIOS_BB
    m["estrutura_prova"]["objetiva"]["alternativas_por_questao"] = 5
    return matriz_prova.aplicar(m, matriz_prova.planejar(m, list(cargos), False), "2026-12-07")


def rodar(*args) -> tuple[int, dict]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = correcao_prova.main([str(a) for a in args])
    return rc, json.loads(out.getvalue())


def por_cargo(saida: dict) -> dict:
    return {op["cargo"]: op for op in saida["cargos"]}


def regra_em(raiz: Path, regra, nome="regra.json") -> Path:
    p = raiz / nome
    p.write_text(json.dumps(regra, ensure_ascii=False), encoding="utf-8")
    return p


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_sem_regra_mostra_a_matriz_e_os_criterios_do_edital():
    with concurso(meta_com_matriz()) as (_, c):
        rc, out = rodar(c)
        assert rc == 0, out
        ac = por_cargo(out)[AC]
        assert ac["blocos"] == ["Conhecimentos Básicos", "Conhecimentos Específicos"], ac
        assert "vendas-e-negociacao" in ac["materias"] and ac["gravada"] is None
        assert ac["criterios_eliminacao"] == CRITERIOS_BB and ac["alternativas_por_questao"] == 5


def test_regra_do_bb_grava_ao_lado_da_matriz_com_backup_e_depois_e_igual():
    with concurso(meta_com_matriz()) as (raiz, c):
        r = regra_em(raiz, REGRA_BB)
        rc, out = rodar(c, "--de", r)
        assert rc == 0 and {op["status"] for op in out["cargos"]} == {"A-FAZER"}, out
        assert not out["aplicado"]
        antes = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        bk = raiz / "bk"
        rc, out = rodar(c, "--de", r, "--aplicar", "--backup-dir", bk)
        assert rc == 0 and out["aplicado"] and "divergiu" not in out, out
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        corr = meta["estrutura_prova_por_cargo"][AC]["correcao"]
        assert corr["minimos"] == REGRA_BB["minimos"] and corr["origem"] == "correcao_prova.py"
        assert meta["estrutura_prova_por_cargo"][AC]["objetiva"] == \
            antes["estrutura_prova_por_cargo"][AC]["objetiva"], "a matriz não pode mudar"
        assert json.loads((bk / ".meta.json").read_text(encoding="utf-8")) == antes
        rc, out = rodar(c, "--de", r)
        assert {op["status"] for op in out["cargos"]} == {"IGUAL"}, out


def test_regravar_a_matriz_nao_apaga_a_regra():
    """Por isso a regra mora AO LADO de `objetiva`: o `matriz_prova.py` reescreve o bloco
    `objetiva` inteiro, e uma regra guardada dentro dele sumiria na primeira regravação."""
    with concurso(meta_com_matriz()) as (raiz, c):
        rodar(c, "--de", regra_em(raiz, REGRA_BB), "--aplicar", "--backup-dir", raiz / "bk")
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        meta["estrutura_prova_por_cargo"][AC]["objetiva"]["total_pontos"] = 99.0   # força CONFLITO
        novo = matriz_prova.aplicar(meta, matriz_prova.planejar(meta, [AC], True), "2026-12-08")
        assert novo["estrutura_prova_por_cargo"][AC]["objetiva"]["total_pontos"] == 100.0
        assert novo["estrutura_prova_por_cargo"][AC]["correcao"]["tipo"] == "multipla_escolha"


def test_bloco_ou_materia_fora_da_matriz_recusa_o_lote_inteiro_sem_gravar():
    with concurso(meta_com_matriz()) as (raiz, c):
        antes = sha(c / ".meta.json")
        r = regra_em(raiz, dict(REGRA_BB, minimos=[{"escopo": "bloco", "alvo": "Conhecimentos Gerais",
                                                    "percentual": 50}]))
        rc, out = rodar(c, "--de", r, "--aplicar", "--backup-dir", raiz / "bk")
        assert rc == 2 and out["erro"] == "regra_invalida" and "Conhecimentos Gerais" in out["mensagem"], out
        # a matéria só do Tecnologia vale para ele e não para o Comercial: nenhum dos dois grava
        r = regra_em(raiz, dict(REGRA_BB, minimos=[{"escopo": "materia", "alvo": "tecnologia-da-informacao",
                                                    "percentual": 30}]))
        rc, out = rodar(c, "--de", r, "--aplicar", "--backup-dir", raiz / "bk")
        assert rc == 2 and por_cargo(out)[AT]["status"] == "A-FAZER", out
        assert por_cargo(out)[AC]["status"] == "INVALIDA" and not out["aplicado"]
        assert sha(c / ".meta.json") == antes and not (raiz / "bk").exists()


def test_regra_malformada_e_recusada_com_o_motivo():
    casos = {
        "tipo": dict(REGRA_BB, tipo="discursiva"),
        "alternativas": dict(REGRA_BB, alternativas=9),
        "certo_errado não tem": {"tipo": "certo_errado", "alternativas": 2, "penalidade_por_erro": 1},
        "penalidade_por_erro": dict(REGRA_BB, penalidade_por_erro=2),
        "um, e só um": dict(REGRA_BB, minimos=[{"escopo": "total", "percentual": 50, "maior_que_pontos": 0}]),
        "não tem `alvo`": dict(REGRA_BB, minimos=[{"escopo": "total", "alvo": "x", "percentual": 50}]),
        "escopo": dict(REGRA_BB, minimos=[{"escopo": "disciplina", "percentual": 50}]),
        "chave(s) que a regra não tem": dict(REGRA_BB, nota_minima=50),
    }
    with concurso(meta_com_matriz()) as (raiz, c):
        for trecho, regra in casos.items():
            rc, out = rodar(c, "--de", regra_em(raiz, regra))
            assert rc == 2 and out["erro"] == "regra_invalida" and trecho in out["mensagem"], (trecho, out)


def test_cebraspe_certo_errado_com_penalidade_e_aceito():
    with concurso(meta_com_matriz()) as (raiz, c):
        regra = {"tipo": "certo_errado", "penalidade_por_erro": 1,
                 "minimos": [{"escopo": "materia", "alvo": "lingua-portuguesa", "percentual": 20}]}
        rc, out = rodar(c, "--de", regra_em(raiz, regra), "--cargo", AC)
        assert rc == 0 and por_cargo(out)[AC]["status"] == "A-FAZER", out


def test_regra_diferente_e_conflito_e_forcar_troca_com_backup():
    with concurso(meta_com_matriz()) as (raiz, c):
        rodar(c, "--de", regra_em(raiz, REGRA_BB), "--aplicar", "--backup-dir", raiz / "bk")
        outra = regra_em(raiz, dict(REGRA_BB, minimos=[{"escopo": "total", "percentual": 60}]), "outra.json")
        antes = sha(c / ".meta.json")
        rc, out = rodar(c, "--de", outra, "--aplicar", "--backup-dir", raiz / "bk")
        assert rc == 0 and {op["status"] for op in out["cargos"]} == {"CONFLITO"} and not out["aplicado"]
        assert sha(c / ".meta.json") == antes
        rc, out = rodar(c, "--de", outra, "--aplicar", "--forcar", "--backup-dir", raiz / "bk")
        assert rc == 0 and out["aplicado"], out
        assert (raiz / "bk" / ".meta.json.2").exists(), "o segundo backup não sobrescreve o primeiro"
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        assert meta["estrutura_prova_por_cargo"][AT]["correcao"]["minimos"] == [{"escopo": "total", "percentual": 60}]


def test_cargo_sem_matriz_e_recusado():
    with concurso(meta_com_matriz(cargos=(AC,))) as (raiz, c):
        rc, out = rodar(c, "--de", regra_em(raiz, REGRA_BB), "--cargo", AT)
        assert rc == 2 and out["erro"] == "cargo_desconhecido", out
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        meta["estrutura_prova_por_cargo"][AT] = {"discursiva": {"presente": True}}
        (c / ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
        rc, out = rodar(c, "--de", regra_em(raiz, REGRA_BB), "--cargo", AT)
        assert rc == 2 and out["erro"] == "regra_invalida" and "matriz" in out["mensagem"], out


def test_backup_dentro_do_vault_e_recusado():
    with concurso(meta_com_matriz()) as (raiz, c):
        rc, out = rodar(c, "--de", regra_em(raiz, REGRA_BB), "--aplicar",
                        "--backup-dir", raiz / "vault" / "bk")
        assert rc == 2 and out["erro"] == "backup_dir_recusado", out


def test_o_diff_de_editais_nao_ve_a_regra():
    m = meta_com_matriz()
    antes = diff_editais._por_cargo_prova(m)
    novo = correcao_prova.aplicar(m, correcao_prova.planejar(m, [AC, AT], REGRA_BB, False), "2026-12-07")
    assert novo["estrutura_prova_por_cargo"][AC]["correcao"]["tipo"] == "multipla_escolha"
    assert diff_editais._por_cargo_prova(novo) == antes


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

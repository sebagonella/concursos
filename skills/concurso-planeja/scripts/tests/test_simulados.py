#!/usr/bin/env python3
"""Suíte do que a planeja lê dos simulados da pessoa (`simulados.py`): o plano aponta para o
simulado montado, o simulado corrigido conta como feito, e o painel mostra a nota, os
tópicos a rever e as causas. Roda standalone e com pytest.

A pasta `simulados/SIM-NN/` não é escrita aqui: ela é MONTADA e CORRIGIDA pela
concurso-simula de verdade (`montar_simulado.py`, `corrigir_simulado.py`, no cenário da
suíte dela) e copiada para a pessoa do cenário da planeja — a fixture é a saída real da
skill que grava, não um JSON inventado com o formato que se espera dela.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import painel                                               # noqa: E402
import progresso                                            # noqa: E402
import simulados as sm                                      # noqa: E402
from test_planejar import (                                 # noqa: E402
    SEMANA_1, SKILLS, cenario, itens, novo_checkin, planejar_, rodar,
)

_TESTES_SIMULA = SKILLS / "concurso-simula" / "scripts" / "tests"
sys.path.insert(0, str(_TESTES_SIMULA.parent))
sys.path.insert(0, str(_TESTES_SIMULA))
import test_banco as tb                                     # noqa: E402
import test_correcao as tc                                  # noqa: E402

# dentro de tabela, a barra do rótulo do wikilink vai escapada (`\\|`): crua, o Obsidian a
# toma por divisória de coluna e a linha sai com uma coluna a mais
RE_BARRA_CRUA = re.compile(r"\[\[[^\]]*?(?<!\\)\|[^\]]*\]\]")


def tabela_com_barra_crua(md: str) -> list[str]:
    return [l for l in md.splitlines() if l.lstrip().startswith("|") and RE_BARRA_CRUA.search(l)]


DIA_LONGO = {"2026-12-21": "1h", "2026-12-22": "6h", "2026-12-23": "5h30", "2026-12-24": "1h"}


def sim_real(pessoa: Path, corrigir: bool, feito_em: str = "2026-12-22",
             causas: dict[int, str] | None = None, banco_para: Path | None = None) -> dict:
    """Um SIM-01 montado (e, se pedido, corrigido) pela concurso-simula, copiado para os
    `simulados/` da inscrição da pessoa (o simulado é da prova do cargo, não da pasta
    dela). Devolve o resultado.json (ou {})."""
    with tb.cenario() as s:
        sim, qs = tc.simulado(s)
        lote = s.raiz / "lote.json"
        lote.write_text(json.dumps({"vinculos": [
            # a crase existe, com o mesmo cabeçalho, no mapa da simula e no da planeja
            {"id": qs[0]["id"], "topico_id": "emprego-do-sinal-indicativo-de-crase",
             "confianca": "alta"}]}),
            encoding="utf-8")
        rc, out = rodar(tb.vincular, "aplicar", "--concurso-dir", s.c, "--de", lote, "--aplicar",
                        "--backup-dir", s.backup)
        assert rc == 0, out
        res = {}
        if corrigir:
            resp = [tc.outra(q["gabarito"]) if q["n"] in (1, 2) else q["gabarito"] for q in qs]
            resp[2] = "-"
            rc, out = tc.transcrever(s, "".join(resp), "--feito-em", feito_em, "--aplicar")
            assert rc == 0 and out["aplicado"], out
            rc, out = tc.cmd(s, "corrigir", "--data", feito_em, "--aplicar")
            assert rc == 0 and out["aplicado"], out
            md = sim / "resultado.md"
            texto = md.read_text(encoding="utf-8")
            for n, c in (causas or {}).items():
                texto = texto.replace(f"causa-{n:02d}::", f"causa-{n:02d}:: {c}")
            md.write_text(texto, encoding="utf-8")
            res = json.loads((sim / "resultado.json").read_text(encoding="utf-8"))
        base = progresso.inscricao_unica(pessoa)["dir"] if pessoa.parent.name == "_PESSOAS" else pessoa
        destino = base / "simulados" / "SIM-01"
        if destino.exists():
            shutil.rmtree(destino)
        shutil.copytree(sim, destino)
        if banco_para is not None:
            shutil.copytree(s.c / "_COMUM" / "11-BANCO-QUESTOES", banco_para / "_COMUM" / "11-BANCO-QUESTOES")
    return res


# --------------------------------------------------------------------------- #
# leitura
# --------------------------------------------------------------------------- #
def test_le_o_simulado_e_as_causas_como_a_simula_grava():
    with cenario() as (_, _c, pessoa):
        sim_real(pessoa, corrigir=True, causas={1: "conteúdo", 2: "preguiça"})
        [x] = sm.da_pasta(progresso.inscricao_unica(pessoa)["dir"])
        assert x["id"] == "SIM-01" and x["escopo"] == "completo" and x["questoes"] == 12, x
        assert str(x["feito_em"]) == "2026-12-22" and x["resultado"]["total"]["erros"] == 2
        assert x["causas"] == {1: "conteudo"} and x["sem_causa"] == [2, 3], x
        assert x["causas_invalidas"] == [{"questao": 2, "texto": "preguiça"}]


# --------------------------------------------------------------------------- #
# plano
# --------------------------------------------------------------------------- #
def _ate_o_simulado(raiz, pessoa):
    ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
    planejar_(ck1, "--aplicar")
    return novo_checkin(raiz, pessoa, "2026-12-21", "2026-12-24", DIA_LONGO)


def test_plano_aponta_para_o_simulado_montado_e_nao_corrigido():
    with cenario() as (raiz, _c, pessoa):
        ck2 = _ate_o_simulado(raiz, pessoa)
        sim_real(pessoa, corrigir=False)
        rc, out = planejar_(ck2, "--aplicar")
        assert rc == 0 and "montar_simulado" not in out, out
        its = itens(pessoa, "2026-12-21--2026-12-24")
        sim = [i for i in its if i["tipo"] == "simulado"]
        cor = [i for i in its if i["tipo"] == "correcao"]
        assert len(sim) == 1 and sim[0]["simulado"] == "SIM-01" and sim[0]["prova"] is None, sim
        assert cor and cor[0]["simulado"] == "SIM-01" and cor[0]["resumo"] == "Correção do SIM-01", cor
        md = (pessoa / "planos" / "2026-12-21--2026-12-24.md").read_text(encoding="utf-8")
        assert "SIM-01/caderno|SIM-01]]" in md and "SIM-01/folha-de-respostas|folha de respostas]]" in md
        assert "prova-bb-2023-agente-comercial-a" not in md, "o simulado montado vem antes da prova em PDF"
        # link para o resultado que ainda não existe criaria, no clique, a nota vazia que o
        # corretor toma por correção feita
        assert "SIM-01/resultado" not in md, "nenhum link para arquivo que ainda não existe"


def test_com_banco_e_sem_simulado_montado_pede_para_montar():
    with cenario() as (raiz, c, pessoa):
        ck2 = _ate_o_simulado(raiz, pessoa)
        outra = raiz / "outra"
        outra.mkdir()
        sim_real(outra, corrigir=False, banco_para=c)
        rc, out = planejar_(ck2)
        assert rc == 0 and "montar_simulado" in out and "montar_simulado.py" in out["montar_simulado"], out
        assert any("Simulado completo · a montar" in x for v in out["agenda"].values() for x in v), out["agenda"]


def test_simulado_corrigido_conta_como_feito_sem_a_caixa():
    with cenario() as (raiz, _c, pessoa):
        ck2 = _ate_o_simulado(raiz, pessoa)
        sim_real(pessoa, corrigir=False)
        planejar_(ck2, "--aplicar")
        sim_real(pessoa, corrigir=True, feito_em="2026-12-23")
        hist, _ = progresso.historico(pessoa)
        s_item = next(i for i in hist if i.get("tipo") == "simulado")
        c_item = next(i for i in hist if i.get("tipo") == "correcao")
        assert s_item["feito"] and str(s_item["feito_em"]) == "2026-12-23", s_item
        assert c_item["feito"], "a correção também: o resultado existe"
        # a cada 2 semanas, contando do feito em 23/12: não vence até 06/01
        ck3 = novo_checkin(raiz, pessoa, "2027-01-04", "2027-01-05",
                           {"2027-01-04": "6h", "2027-01-05": "6h"})
        _, out = planejar_(ck3)
        assert not any("Simulado" in x for v in out["agenda"].values() for x in v), out["agenda"]


def test_simulado_corrigido_fora_do_plano_tambem_conta_para_o_vencimento():
    """Montado e corrigido sem item no plano (a pessoa pediu um a mais): o próximo vence
    contado dele, não do primeiro plano."""
    with cenario() as (raiz, _c, pessoa):
        ck1 = novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", SEMANA_1)
        planejar_(ck1, "--aplicar")
        sim_real(pessoa, corrigir=True, feito_em="2026-12-20")
        ck2 = novo_checkin(raiz, pessoa, "2026-12-21", "2026-12-24", DIA_LONGO)
        _, out = planejar_(ck2)
        assert not any("Simulado" in x for v in out["agenda"].values() for x in v), out["agenda"]


# --------------------------------------------------------------------------- #
# painel
# --------------------------------------------------------------------------- #
def test_painel_mostra_a_nota_os_topicos_e_as_causas():
    with cenario() as (raiz, _c, pessoa):
        ck2 = _ate_o_simulado(raiz, pessoa)
        planejar_(ck2, "--aplicar")
        res = sim_real(pessoa, corrigir=True, causas={1: "conteúdo", 2: "preguiça"})
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-24", "--aplicar")
        assert rc == 0 and out["aplicado"], out
        md = (pessoa / "00-PAINEL.md").read_text(encoding="utf-8")
        t = res["total"]
        assert f"| SIM-01 | 22/12 | 12 | {painel.fmt_num(t['pontos'])} de {painel.fmt_num(t['maximo'])}" in md, md
        assert "| sim (indicativo) | 3 | 2 |" in md, "erros e brancos 3; sem causa: o branco e a inválida"
        assert "### Por matéria, nos simulados" in md and "| Língua Portuguesa | 6 | 3 (50%) | 50% |" in md, md
        assert ("### Tópicos a rever" in md and "01-lingua-portuguesa#2. Emprego do sinal indicativo de "
                "crase (BLOCO I)\\|2. Emprego do sinal indicativo de crase]] | 1 | 1 | SIM-01 |" in md), md
        assert not tabela_com_barra_crua(md), tabela_com_barra_crua(md)
        assert "conteudo: 1 · interpretacao: 0 · distracao: 0 · tempo: 0 · sem causa: 2" in md, md
        assert any("2 erro(s) ou branco(s) sem a causa" in l for l in out["lacunas"]), out["lacunas"]
        assert any('"preguiça" não é uma das causas' in l for l in out["lacunas"]), out["lacunas"]


def test_painel_aponta_o_simulado_montado_e_nao_corrigido():
    with cenario() as (_r, _c, pessoa):
        sim_real(pessoa, corrigir=False)
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-24")
        assert rc == 0 and any("SIM-01 montado em" in l and "não corrigido" in l for l in out["lacunas"]), out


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

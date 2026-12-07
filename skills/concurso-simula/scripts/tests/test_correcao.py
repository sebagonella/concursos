#!/usr/bin/env python3
"""Suíte do corretor de simulado (`corrigir_simulado.py`). Roda standalone e com pytest.

O simulado é o que o `montar_simulado.py` grava a partir do banco do `extrair_banco.py`
(o cenário de `test_banco.py`), e a regra de correção entra no `.meta.json` pelo
`correcao_prova.py` da concurso-prep — a saída real dos dois, não uma cópia inventada.

No cenário, as provas A e B usam a tabela do caderno 4: 1-D 2-B 3-A 4-C 5-anulada 6-E 7-B.
O simulado completo tem 12 questões (Português 6, Matemática 2, Vendas 4 — o banco não
tem as 30 da matriz, e por isso ele é `incompleto`).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import corrigir_simulado                                    # noqa: E402
import montar_simulado                                      # noqa: E402
from test_banco import CARGO, PROVA_A, _importar_de, cenario, rodar, vincular  # noqa: E402
from test_simulado import PESSOA, montar, preparar         # noqa: E402

correcao_prova = _importar_de("concurso-prep", "correcao_prova")
REGRA = {"tipo": "multipla_escolha", "alternativas": 5, "penalidade_por_erro": 0,
         "minimos": [{"escopo": "total", "percentual": 50},
                     {"escopo": "cada_materia", "maior_que_pontos": 0}],
         "fonte": "teste"}


def com_regra(s, regra=REGRA) -> None:
    arq = s.c / ".meta.json"
    meta = json.loads(arq.read_text(encoding="utf-8"))
    meta = correcao_prova.aplicar(meta, correcao_prova.planejar(meta, [CARGO], regra, False), "2026-12-07")
    arq.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def simulado(s, regra=REGRA) -> tuple[Path, list[dict]]:
    """SIM-01 montado e a resposta certa de cada número (lida do banco, como o corretor)."""
    pd = preparar(s)
    if regra:
        com_regra(s, regra)
    rc, out = montar(s, "--aplicar")
    assert rc == 0, out
    sim = pd / "simulados" / "SIM-01"
    dados = json.loads((sim / "simulado.json").read_text(encoding="utf-8"))
    por_id = {}
    for arq in (s.c / "_COMUM" / "11-BANCO-QUESTOES").glob("*.json"):
        for q in json.loads(arq.read_text(encoding="utf-8"))["questoes"]:
            por_id[q["id"]] = q
    return sim, [dict(q, gabarito=por_id[q["id"]]["gabarito"]) for q in dados["questoes"]]


def outra(letra: str) -> str:
    return "A" if letra != "A" else "B"


def cmd(s, comando: str, *extra) -> tuple[int, dict]:
    return rodar(corrigir_simulado, comando, "--concurso-dir", s.c, "--cargo", CARGO,
                 "--pessoa", PESSOA, "--simulado", "SIM-01", *extra)


def transcrever(s, texto: str, *extra) -> tuple[int, dict]:
    return cmd(s, "transcrever", "--respostas", texto, *extra)


def resultado(sim: Path) -> dict:
    return json.loads((sim / "resultado.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# correção
# --------------------------------------------------------------------------- #
# dentro de tabela, a barra do rótulo do wikilink vai escapada (`\\|`): crua, o Obsidian a
# toma por divisória de coluna e a linha sai com uma coluna a mais
RE_BARRA_CRUA = re.compile(r"\[\[[^\]]*?(?<!\\)\|[^\]]*\]\]")


def tabela_com_barra_crua(md: str) -> list[str]:
    return [l for l in md.splitlines() if l.lstrip().startswith("|") and RE_BARRA_CRUA.search(l)]


def test_corrige_pela_regra_e_aponta_o_topico_do_erro():
    with cenario() as s:
        sim, qs = simulado(s)
        q1 = next(q for q in qs if q["n"] == 1)
        rodar(vincular, "aplicar", "--concurso-dir", s.c, "--de", _lote(s, q1["id"]), "--aplicar",
              "--backup-dir", s.backup)
        resp = {q["n"]: q["gabarito"] for q in qs}
        resp[1] = outra(resp[1])
        resp[9] = None
        texto = " ".join(f"{n}{v}" if v else f"{n} -" for n, v in resp.items())
        rc, out = transcrever(s, texto, "--feito-em", "2026-12-06", "--tempo", "1h30", "--aplicar")
        assert rc == 0 and out["aplicado"] and not out["pendencias_depois"], out
        rc, out = cmd(s, "corrigir", "--data", "2026-12-07")
        assert rc == 0 and out["status"] == "CORRIGIR" and not out["aplicado"], out
        assert not (sim / "resultado.md").exists(), "simulação não grava"
        assert (out["acertos"], out["erros"], out["brancos"]) == (10, 1, 1), out
        assert out["pontos"] == 15.0 and out["maximo"] == 18.0, (out["pontos"], out["maximo"])
        rc, out = cmd(s, "corrigir", "--data", "2026-12-07", "--aplicar")
        assert rc == 0 and out["aplicado"] and "divergiu" not in out, out
        r = resultado(sim)
        assert r["feito_em"] == "2026-12-06" and r["tempo_gasto_minutos"] == 90
        assert r["passaria"] is True and r["indicativo"] is True, "simulado incompleto: indicativo"
        lp = next(m for m in r["materias"] if m["materia_id"] == "lingua-portuguesa")
        assert (lp["acertos"], lp["erros"], lp["pontos"], lp["maximo"]) == (5, 1, 7.5, 9.0), lp
        md = (sim / "resultado.md").read_text(encoding="utf-8")
        linhas_causa = [l for l in md.splitlines() if l.startswith("causa-")]
        assert linhas_causa == ["causa-01::", "causa-09::"], linhas_causa
        assert "01-lingua-portuguesa#1. Compreensão de textos 🔴|tópico 1. Compreensão de textos]]" in md, md
        assert "Compreensão de textos 🔴\\|1. Compreensão de textos]] | 1 |" in md, "na tabela, escapada"
        assert not tabela_com_barra_crua(md), tabela_com_barra_crua(md)
        assert "no que este simulado cobre" in md and "erro não desconta" in md
        assert f"a resposta é **{q1['gabarito']}**" in md


def _lote(s, qid: str) -> Path:
    arq = s.raiz / "lote.json"
    arq.write_text(json.dumps({"vinculos": [{"id": qid, "topico_id": "compreensao-de-textos",
                                             "confianca": "alta"}]}), encoding="utf-8")
    return arq


def test_penalidade_desconta_o_erro_e_minimo_por_materia_reprova():
    with cenario() as s:
        regra = dict(REGRA, penalidade_por_erro=0.5)
        sim, qs = simulado(s, regra)
        resp = {q["n"]: q["gabarito"] for q in qs}
        for q in qs:
            if q["materia_id"] == "matematica":
                resp[q["n"]] = outra(q["gabarito"])
        transcrever(s, "".join(resp[n] for n in sorted(resp)), "--aplicar")
        rc, out = cmd(s, "corrigir", "--aplicar")
        assert rc == 0, out
        r = resultado(sim)
        mat = next(m for m in r["materias"] if m["materia_id"] == "matematica")
        assert mat["pontos"] == -1.5 and mat["erros"] == 2, mat
        assert r["total"]["pontos"] == 15.0 - 1.5, r["total"]
        reprovou = [m for m in r["minimos"] if m["passou"] is False]
        assert r["passaria"] is False and [m["alvo"] for m in reprovou] == ["matematica"], r["minimos"]
        md = (sim / "resultado.md").read_text(encoding="utf-8")
        assert "[!failure] Não passaria" in md and "mais de 0 ponto(s) em Matemática" in md


def test_folha_com_pendencia_nao_grava_nada():
    with cenario() as s:
        sim, qs = simulado(s)
        transcrever(s, "".join(q["gabarito"] for q in qs), "--aplicar")
        folha = sim / "folha-de-respostas.md"
        texto = folha.read_text(encoding="utf-8")
        texto = texto.replace("\n03:: ", "\n03:: AB  # ").replace("\n07:: ", "\nsete:: ")
        folha.write_text(texto, encoding="utf-8")
        rc, out = cmd(s, "corrigir", "--aplicar")
        assert rc == 2 and out["erro"] == "folha_pendente", out
        assert {p["questao"] for p in out["pendencias"]} == {3, 7}, out["pendencias"]
        assert not (sim / "resultado.md").exists() and not (sim / "resultado.json").exists()


def test_folha_vazia_e_regra_ausente_sao_recusadas():
    with cenario() as s:
        simulado(s, regra=None)
        rc, out = cmd(s, "corrigir")
        assert rc == 2 and out["erro"] == "sem_regra" and "correcao_prova.py" in out["mensagem"], out
        com_regra(s)
        rc, out = cmd(s, "corrigir")
        assert rc == 2 and out["erro"] == "folha_vazia", out


def test_anulada_depois_da_montagem_sai_da_conta():
    with cenario() as s:
        sim, qs = simulado(s)
        alvo = qs[0]
        arq = s.c / "_COMUM" / "11-BANCO-QUESTOES" / f"{alvo['id'].split('#')[0]}.json"
        b = json.loads(arq.read_text(encoding="utf-8"))
        for q in b["questoes"]:
            if q["id"] == alvo["id"]:
                q["anulada"], q["gabarito"] = True, None
        arq.write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
        transcrever(s, "".join(q["gabarito"] for q in qs), "--aplicar")
        rc, out = cmd(s, "corrigir")
        assert rc == 0 and out["fora_da_conta"] == 1 and out["maximo"] == 16.5, out
        assert out["pontos"] == 16.5 and any("anulada" in a for a in out["avisos"]), out


def test_refazer_leva_as_causas_como_escritas_e_diz_o_que_descartou():
    with cenario() as s:
        sim, qs = simulado(s)
        resp = [outra(q["gabarito"]) if q["n"] in (1, 2, 3) else q["gabarito"] for q in qs]
        transcrever(s, "".join(resp), "--aplicar")
        cmd(s, "corrigir", "--aplicar")
        md = sim / "resultado.md"
        texto = md.read_text(encoding="utf-8")
        texto = (texto.replace("causa-01::", "causa-01:: conteúdo")
                 .replace("causa-02::", "causa-02:: preguiça").replace("causa-03::", "causa-03:: tempo"))
        md.write_text(texto, encoding="utf-8")
        assert corrigir_simulado.ler_causas(texto)["causas"] == {1: "conteudo", 3: "tempo"}
        assert corrigir_simulado.ler_causas(texto)["pendencias"][0]["questao"] == 2
        rc, out = cmd(s, "corrigir", "--aplicar")
        assert rc == 0 and out["status"] == "JA-CORRIGIDO" and md.read_text(encoding="utf-8") == texto
        rc, out = transcrever(s, f"3{qs[2]['gabarito']}", "--forcar", "--backup-dir", s.backup, "--aplicar")
        assert rc == 0 and out["backup"], out
        rc, out = cmd(s, "corrigir", "--forcar", "--backup-dir", s.backup, "--aplicar")
        assert rc == 0 and out["status"] == "REFAZER" and len(out["backup"]) == 2, out
        assert out["causas_levadas"] == [1, 2], out
        assert out["causas_descartadas"] == [{"questao": 3, "causa": "tempo"}], out
        novo = md.read_text(encoding="utf-8")
        assert "causa-01:: conteúdo" in novo and "causa-02:: preguiça" in novo and "causa-03" not in novo


def test_backup_dentro_do_vault_e_recusado():
    with cenario() as s:
        sim, qs = simulado(s)
        transcrever(s, "".join(q["gabarito"] for q in qs), "--aplicar")
        cmd(s, "corrigir", "--aplicar")
        antes = (sim / "resultado.md").read_text(encoding="utf-8")
        rc, out = cmd(s, "corrigir", "--forcar", "--backup-dir", s.c.parent / "bk", "--aplicar")
        assert rc == 2 and out["erro"] == "backup_dir_recusado", out
        assert (sim / "resultado.md").read_text(encoding="utf-8") == antes


# --------------------------------------------------------------------------- #
# transcrição
# --------------------------------------------------------------------------- #
def test_transcricao_entende_os_formatos_e_avisa_o_que_nao_veio():
    letras = list("ABCDE")
    ler = corrigir_simulado.interpretar_mensagem
    assert ler("1A 2b, 3) c\n04. D; 5-e 6 - 7 em branco", 12, letras)["respostas"] == \
        {1: "A", 2: "B", 3: "C", 4: "D", 5: "E", 6: None, 7: None}
    assert ler("1A 2B", 12, letras)["nao_informadas"] == list(range(3, 13))
    seq = ler("ab cd-. eabcd e", 12, letras)["respostas"]
    assert seq[5] is None and seq[6] is None and seq[12] == "E", seq
    assert ler("1-A,2-B", 12, letras)["respostas"] == {1: "A", 2: "B"}
    recusas = {"ABCDE": "a sequência tem 5", "1A 2F": "'F' não é", "1A 2B talvez 3C": "'talvez'",
               "1A 1B": "duas vezes", "13A": "vai de 1 a 12", "": "nem pares"}
    for texto, trecho in recusas.items():
        try:
            ler(texto, 12, letras)
        except corrigir_simulado.ErroSimula as e:
            assert e.codigo == "respostas_ilegiveis" and trecho in str(e), (texto, str(e))
        else:
            raise AssertionError(f"{texto!r} tinha de ser recusado")


def test_transcricao_nao_atropela_a_folha_e_forcar_faz_backup():
    with cenario() as s:
        sim, qs = simulado(s)
        folha = sim / "folha-de-respostas.md"
        rc, out = transcrever(s, "1A 2B")
        assert rc == 0 and not out["aplicado"] and "01:: A" not in folha.read_text(encoding="utf-8")
        transcrever(s, "1A 2B", "--feito-em", "06/12", "--aplicar")
        texto = folha.read_text(encoding="utf-8")
        assert "01:: A" in texto and "02:: B" in texto and "data:: 2026-12-06" in texto
        rc, out = transcrever(s, "1A 2C 3D", "--aplicar")
        assert [op["alvo"] for op in out["conflitos"]] == ["2"] and "02:: B" in folha.read_text(encoding="utf-8")
        assert "03:: D" in folha.read_text(encoding="utf-8"), "a que estava em branco é transcrita"
        rc, out = transcrever(s, "2C", "--forcar", "--backup-dir", s.backup, "--aplicar")
        assert rc == 0 and out["backup"] and "02:: C" in folha.read_text(encoding="utf-8"), out


# --------------------------------------------------------------------------- #
# recusas e o montador
# --------------------------------------------------------------------------- #
def test_recusas_dizem_o_motivo():
    with cenario() as s:
        simulado(s)
        rc, out = rodar(corrigir_simulado, "corrigir", "--concurso-dir", s.c, "--cargo", CARGO,
                        "--pessoa", "../../x", "--simulado", "SIM-01")
        assert rc == 2 and out["erro"] == "nome_invalido", out
        rc, out = rodar(corrigir_simulado, "corrigir", "--concurso-dir", s.c, "--cargo", CARGO,
                        "--pessoa", PESSOA, "--simulado", "SIM-07")
        assert rc == 2 and out["erro"] == "simulado_desconhecido" and "SIM-01" in out["mensagem"], out
        viva = s.c.parent / "BB_2027"
        viva.mkdir()
        (viva / ".meta.json").write_text(json.dumps({"reconciliado_de": s.c.name}), encoding="utf-8")
        rc, out = cmd(s, "corrigir")
        assert rc == 2 and out["erro"] == "versao_substituida", out


def test_montador_deixa_de_fora_a_questao_sem_resposta_no_banco():
    with cenario() as s:
        preparar(s, ((PROVA_A, "A", "treino"),))
        arq = s.c / "_COMUM" / "11-BANCO-QUESTOES" / f"{PROVA_A}.json"
        b = json.loads(arq.read_text(encoding="utf-8"))
        b["questoes"][0]["gabarito"] = None
        arq.write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
        plano = montar_simulado.montar(s.c, CARGO, PESSOA)
        ids = [q["id"] for q in plano["questoes"]]
        assert f"{PROVA_A}#1" not in ids and f"{PROVA_A}#2" in ids, ids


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

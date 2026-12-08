#!/usr/bin/env python3
"""Suíte do montador de simulado (`montar_simulado.py`) e do recorte (`recorte.py`). Roda
standalone e com pytest.

O banco é o que o `extrair_banco.py` grava a partir do caderno sintético (o cenário de
`test_banco.py`), a pessoa é criada pelo `iniciar_pessoa.py` da concurso-planeja, e o PDF
da prova é um PDF de verdade (mínimo, feito aqui), para o recorte rodar o poppler de fato.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import montar_simulado                                      # noqa: E402
import recorte                                              # noqa: E402
from test_banco import (                                    # noqa: E402
    CARGO, PROVA_A, PROVA_B, _importar_de, caderno, cenario, extrair_banco, rodar,
)

PESSOA = "PESSOA-A"
PROVA_C = "prova-bb-2023-agente-comercial-c"
iniciar_pessoa = _importar_de("concurso-planeja", "iniciar_pessoa")


def pdf_minimo(paginas: int = 4, w: int = 595, h: int = 842) -> bytes:
    """Um PDF válido de `paginas` páginas A4, com um retângulo preto em cada uma."""
    conteudo_id = 3 + paginas
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(f'{3 + i} 0 R' for i in range(paginas))}] "
            f"/Count {paginas} >>"]
    objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Contents {conteudo_id} 0 R >>"
             for _ in range(paginas)]
    stream = "0 0 0 rg 100 100 300 500 re f"
    objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def tamanho_png(p: Path) -> tuple[int, int]:
    dados = p.read_bytes()
    assert dados[:8] == b"\x89PNG\r\n\x1a\n", "não é PNG"
    return struct.unpack(">II", dados[16:24])


def preparar(s, provas=((PROVA_A, "A", "treino"), (PROVA_B, "B", "treino")), pessoa=True,
             mesmo_texto=False) -> Path:
    """Extrai as provas (cada uma com texto próprio: a mesma questão em duas provas é
    duplicada, e o montador a usaria uma vez só) e cadastra a pessoa."""
    for nome, versao, uso in provas:
        p = s.prova(nome, versao)
        p.write_bytes(pdf_minimo())
        s.xmls[f"{nome}.pdf"] = caderno("" if mesmo_texto else f"{versao}: ")
        rc, out = rodar(extrair_banco, "--concurso-dir", s.c, "--prova", p, "--uso", uso,
                        "--backup-dir", s.backup, "--aplicar")
        assert rc == 0 and out["aplicado"], out
    if pessoa:
        rc, out = rodar(iniciar_pessoa, "--concurso-dir", s.c, "--cargo", CARGO, "--pessoa", PESSOA,
                        "--data", "2026-12-07", "--aplicar")
        assert rc == 0, out
    return s.c / CARGO / "10-ESTUDO" / PESSOA


def montar(s, *extra) -> tuple[int, dict]:
    return rodar(montar_simulado, "--concurso-dir", s.c, "--cargo", CARGO, "--pessoa", PESSOA,
                 "--data", "2026-12-07", *extra)


def ids_do_sim(pessoa_dir: Path, sim: str) -> list[str]:
    d = json.loads((pessoa_dir / "simulados" / sim / "simulado.json").read_text(encoding="utf-8"))
    return [q["id"] for q in d["questoes"]]


# --------------------------------------------------------------------------- #
# montagem
# --------------------------------------------------------------------------- #
def test_completo_segue_a_matriz_so_com_treino_sem_anulada_e_avisa_a_falta():
    with cenario() as s:
        preparar(s, ((PROVA_A, "A", "treino"), (PROVA_B, "B", "treino"), (PROVA_C, "C", "medicao")))
        rc, out = montar(s)
        assert rc == 0 and out["status"] == "CRIAR" and not out["aplicado"], out
        por = {m["materia_id"]: (m["pedidas"], m["montadas"]) for m in out["materias"]}
        # matriz: LP 10, Mat 5, Vendas 15; o banco de treino (A e B) tem 6, 2 e 4
        assert por == {"lingua-portuguesa": (10, 6), "matematica": (5, 2),
                       "vendas-e-negociacao": (15, 4)}, por
        assert out["incompleto"] and out["escopo"] == "completo" and out["questoes"] == 12
        assert any("Matemática: 2 de 5" in a for a in out["avisos"]), out["avisos"]
        assert out["restam_completos"] == 0
        rc, out = montar(s, "--aplicar")
        ids = ids_do_sim(s.c / CARGO / "10-ESTUDO" / PESSOA, "SIM-01")
        assert not any(i.endswith("#5") for i in ids), "a anulada não entra"
        assert not any(PROVA_C in i for i in ids), "prova de medição não entra no treino"
        cad = (s.c / CARGO / "10-ESTUDO" / PESSOA / "simulados" / "SIM-01" / "caderno.md").read_text()
        assert "Simulado incompleto" in cad and "Matemática: 2 de 5" in cad


def test_nao_repete_o_que_a_pessoa_ja_viu_e_recusa_quando_acaba():
    with cenario() as s:
        pd = preparar(s)
        vistos = []
        for sim in ("SIM-01", "SIM-02"):
            rc, out = montar(s, "--materia", "lingua-portuguesa", "--questoes", "3", "--aplicar")
            assert rc == 0 and out["simulado"] == sim and out["escopo"] == "parcial", out
            vistos.append(set(ids_do_sim(pd, sim)))
        assert len(vistos[0]) == len(vistos[1]) == 3 and not vistos[0] & vistos[1]
        rc, out = montar(s, "--materia", "lingua-portuguesa", "--questoes", "3")
        assert rc == 2 and out["erro"] == "sem_questoes", out


def test_a_mesma_questao_em_duas_provas_entra_uma_vez_so():
    """O banco marca a repetida (`duplicada_de`) e guarda a impressão digital do texto; o
    montador a usa uma vez, e a que a pessoa já viu numa prova não volta pela outra."""
    with cenario() as s:
        pd = preparar(s, mesmo_texto=True)
        rc, out = montar(s, "--materia", "lingua-portuguesa", "--questoes", "6")
        lp = out["materias"][0]
        assert (lp["disponiveis"], lp["montadas"]) == (3, 3), lp
        montar(s, "--materia", "lingua-portuguesa", "--questoes", "1", "--aplicar")
        rc, out = montar(s, "--materia", "lingua-portuguesa", "--questoes", "6")
        assert out["materias"][0]["disponiveis"] == 2, out["materias"]


def test_texto_base_entra_inteiro_ate_onde_a_conta_deixa():
    with cenario() as s:
        pd = preparar(s)
        # a semente sorteia a ordem dos grupos: em nenhuma das 20 as duas saem de textos diferentes
        for semente in range(20):
            plano = montar_simulado.montar(s.c, CARGO, PESSOA, ["lingua-portuguesa"], 2, semente)
            assert len({(q["_banco"], q["texto"]) for q in plano["questoes"]}) == 1, \
                f"semente {semente}: duas questões do mesmo texto, não uma de cada texto"
        rc, out = montar(s, "--materia", "lingua-portuguesa", "--questoes", "2", "--aplicar")
        assert rc == 0, out
        cad = (pd / "simulados" / "SIM-01" / "caderno.md").read_text(encoding="utf-8")
        assert cad.count("**Texto** — para as questões 1 a 2") == 1 and "> Ler no escuro" in cad


def test_prova_feita_inteira_pelo_plano_nao_volta():
    """O plano de estudo marca `prova: <arquivo>.pdf` no item de simulado (planejar.py): a
    prova que a pessoa fez inteira, em PDF, já foi vista."""
    with cenario() as s:
        preparar(s)
        original = montar_simulado.progresso.historico
        montar_simulado.progresso.historico = lambda d, antes_de=None, planos=None: (
            [{"tipo": "simulado", "feito": True, "prova": f"{PROVA_A}.pdf", "data": "2026-12-01"}], [])
        try:
            rc, out = montar(s, "--materia", "lingua-portuguesa", "--aplicar")
        finally:
            montar_simulado.progresso.historico = original
        ids = ids_do_sim(s.c / CARGO / "10-ESTUDO" / PESSOA, "SIM-01")
        assert ids and all(PROVA_B in i for i in ids), ids


def test_simulado_da_versao_anterior_tambem_conta():
    with cenario() as s:
        preparar(s)
        antiga = s.c.parent / "BB_2027_PREVISTO_ANTIGA"
        sim = antiga / CARGO / "10-ESTUDO" / PESSOA / "simulados" / "SIM-01"
        sim.mkdir(parents=True)
        (antiga / ".meta.json").write_text("{}", encoding="utf-8")
        (sim / "simulado.json").write_text(json.dumps({"questoes": [
            {"id": f"{PROVA_A}#{n}"} for n in (1, 2, 3)]}), encoding="utf-8")
        meta = json.loads((s.c / ".meta.json").read_text(encoding="utf-8"))
        meta["reconciliado_de"] = antiga.name
        (s.c / ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
        rc, out = montar(s, "--materia", "lingua-portuguesa", "--aplicar")
        assert rc == 0 and out["questoes"] == 3, out
        assert all(PROVA_B in i for i in ids_do_sim(s.c / CARGO / "10-ESTUDO" / PESSOA, "SIM-01"))


def test_a_mesma_entrada_da_o_mesmo_simulado_e_o_aplicar_grava_o_simulado():
    with cenario() as s:
        pd = preparar(s)
        _, a = montar(s)
        _, b = montar(s)
        assert a["semente"] == b["semente"] and a["materias"] == b["materias"]
        rc, out = montar(s, "--aplicar")
        assert rc == 0 and out["aplicado"] and "divergiu" not in out, out
        d = json.loads((pd / "simulados" / "SIM-01" / "simulado.json").read_text(encoding="utf-8"))
        assert d["semente"] == a["semente"] and [q["n"] for q in d["questoes"]] == list(range(1, 13))


def test_o_gabarito_nao_fica_na_pasta_da_pessoa_e_a_folha_tem_uma_linha_por_questao():
    with cenario() as s:
        pd = preparar(s)
        montar(s, "--aplicar")
        pasta = pd / "simulados" / "SIM-01"
        d = json.loads((pasta / "simulado.json").read_text(encoding="utf-8"))
        assert all("gabarito" not in q and "anulada" not in q for q in d["questoes"])
        cad = (pasta / "caderno.md").read_text(encoding="utf-8")
        assert "gabarito:" not in cad.lower()
        folha = (pasta / "folha-de-respostas.md").read_text(encoding="utf-8")
        linhas = [l for l in folha.splitlines() if l[:2].isdigit() and "::" in l]
        assert [int(l.split("::")[0]) for l in linhas] == list(range(1, 13)), linhas
        assert all(l.split("::")[1].strip() == "" for l in linhas), "a folha nasce em branco"
        def tags(t: str) -> list[str]:
            return [l for l in t.split("---")[1].splitlines() if l.startswith("  - ")]
        perfil = (pd / "perfil-do-cargo.md").read_text(encoding="utf-8")
        assert tags(folha) == tags(cad) == tags(perfil), "as tags das notas da pessoa seguem o perfil do cargo"


# --------------------------------------------------------------------------- #
# recorte
# --------------------------------------------------------------------------- #
def _q_da_figura(pd: Path) -> dict:
    d = json.loads((pd / "simulados" / "SIM-01" / "simulado.json").read_text(encoding="utf-8"))
    return next(q for q in d["questoes"] if q["id"].endswith("#7"))


def test_questao_que_o_leitor_nao_garante_entra_como_recorte_da_prova():
    if not recorte.disponivel():
        print("  (sem poppler: recorte real não testado)")
        return
    with cenario() as s:
        pd = preparar(s, ((PROVA_A, "A", "treino"),))
        rc, out = montar(s, "--materia", "vendas-e-negociacao", "--aplicar")
        assert rc == 0 and out["recortados"] >= 1 and not out["falhas_de_recorte"], out
        q = _q_da_figura(pd)
        png = s.c / q["recorte"][0]
        w, h = tamanho_png(png)
        assert 50 < w < 1300 and 20 < h < 1800, (w, h)
        cad = (pd / "simulados" / "SIM-01" / "caderno.md").read_text(encoding="utf-8")
        assert f"![[" in cad and png.name in cad and "onde é a questão 7" in cad
        assert "Observe o gráfico de vendas" not in cad, "o texto que saiu incompleto não entra"


def test_sem_poppler_a_questao_entra_em_texto_com_a_pagina_da_prova():
    with cenario() as s:
        pd = preparar(s, ((PROVA_A, "A", "treino"),))
        original = recorte.disponivel
        recorte.disponivel = lambda: False
        try:
            rc, out = montar(s, "--materia", "vendas-e-negociacao", "--aplicar")
        finally:
            recorte.disponivel = original
        assert rc == 0 and out["recortes"]["impedidos"], out
        assert any("pdftoppm" in f for f in out["falhas_de_recorte"]), out
        cad = (pd / "simulados" / "SIM-01" / "caderno.md").read_text(encoding="utf-8")
        assert "Observe o gráfico de vendas" in cad and "confira na página 3" in cad, cad[-600:]
        assert _q_da_figura(pd)["recorte"] == []


def test_pdf_trocado_desde_a_extracao_nao_e_recortado():
    with cenario() as s:
        preparar(s, ((PROVA_A, "A", "treino"),))
        (s.provas / f"{PROVA_A}.pdf").write_bytes(pdf_minimo(paginas=5))
        rc, out = montar(s, "--materia", "vendas-e-negociacao")
        assert any("mudou desde a extração" in m for m in out["recortes"]["impedidos"].values()), out


def test_caixa_em_pixels_poe_margem_e_nao_sai_da_pagina():
    x, y, w, h = recorte.caixa_em_pixels({"x0": 0.0, "y0": 0.5, "x1": 1.0, "y1": 1.0}, 595.276, 841.89,
                                         dpi=72, margem=0.01)
    assert (x, y) == (0, int((0.5 - 0.01) * 841.89)) and x + w <= 596 and y + h <= 842, (x, y, w, h)
    try:
        recorte.caixa_em_pixels({"x0": 0.6, "y0": 0.1, "x1": 0.6, "y1": 0.1}, 595, 842, margem=0)
    except recorte.ErroRecorte:
        pass
    else:
        raise AssertionError("região vazia tem de falhar alto")


# --------------------------------------------------------------------------- #
# recusas e escrita
# --------------------------------------------------------------------------- #
def test_recusas_dizem_o_motivo():
    with cenario() as s:
        rc, out = montar(s)
        assert rc == 2 and out["erro"] == "pessoa_desconhecida", out
        preparar(s, ())
        rc, out = montar(s)
        assert rc == 2 and out["erro"] == "sem_banco", out
        preparar(s, ((PROVA_A, "A", "treino"),), pessoa=False)
        rc, out = montar(s, "--materia", "tecnologia-da-informacao")
        assert rc == 2 and out["erro"] == "materia_fora_da_matriz", out
        rc, out = rodar(montar_simulado, "--concurso-dir", s.c, "--cargo", "OUTRO-CARGO", "--pessoa", PESSOA)
        assert rc == 2 and out["erro"] == "sem_matriz", out
        viva = s.c.parent / "BB_2027"
        viva.mkdir()
        (viva / ".meta.json").write_text(json.dumps({"reconciliado_de": s.c.name}), encoding="utf-8")
        rc, out = montar(s)
        assert rc == 2 and out["erro"] == "versao_substituida" and "BB_2027" in out["mensagem"], out


def test_falha_no_meio_nao_deixa_simulado_pela_metade():
    with cenario() as s:
        pd = preparar(s)
        original = montar_simulado.caderno_md
        montar_simulado.caderno_md = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disco cheio"))
        try:
            montar(s, "--aplicar")
        except RuntimeError:
            pass
        finally:
            montar_simulado.caderno_md = original
        assert list((pd / "simulados").iterdir()) == [], list((pd / "simulados").iterdir())
        rc, out = montar(s, "--aplicar")
        assert rc == 0 and out["simulado"] == "SIM-01", out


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

#!/usr/bin/env python3
"""Testes do continuidade.py: o par de cada tópico entre versões do concurso.

O cenário é o do test_planejar (a saída real da prep e da aprofunda), e a oficial é
amarrada pelo `reconciliar.py` da concurso-prep, de verdade."""
from __future__ import annotations

import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent))

import continuidade                                         # noqa: E402
import test_planejar as tp                                  # noqa: E402

LITERAL = "Literal exclusivo do teste sobre o tópico estudado."


def _mapa_do_topico(concurso: Path, topico_id: str) -> tuple[Path, dict]:
    for m in sorted(concurso.rglob("*.md")):
        if "03-MAPAS" not in str(m):
            continue
        for t in tp.conteudo.topicos_do_mapa(m):
            if t["id"] == topico_id:
                return m, t
    raise AssertionError(f"tópico {topico_id} sem mapa")


def _por_literal(mapa: Path, cabecalho: str, literal: str) -> None:
    """Põe o literal do edital debaixo do tópico, como a concurso-prep grava."""
    texto = mapa.read_text(encoding="utf-8")
    alvo = f"## {cabecalho}\n"
    assert texto.count(alvo) == 1
    mapa.write_text(texto.replace(alvo, f"{alvo}\n### Tópicos do edital (literais)\n- {literal}\n", 1),
                    encoding="utf-8")


def _reescrever_titulo(mapa: Path, t: dict, titulo: str) -> None:
    texto = mapa.read_text(encoding="utf-8")
    mapa.write_text(texto.replace(f"## {t['cabecalho']}\n", f"## {t['numero']}. {titulo}\n", 1),
                    encoding="utf-8")


def _edital_reescreve_o_topico(raiz: Path, c: Path, pessoa: Path, literal_novo: str):
    """A pessoa estuda um tópico na prevista; o edital sai e a oficial reescreve o título
    dele (e, se `literal_novo` difere, o literal). Devolve o que o teste precisa."""
    ck1 = tp.novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", tp.SEMANA_1)
    tp.planejar_(ck1, "--aplicar")
    feito = next(i for i in tp.itens(pessoa, "2026-12-07--2026-12-13")
                 if i["tipo"] == "estudo" and i["unidade"].count("/") == 1)
    tp.marcar(pessoa, "2026-12-07--2026-12-13", {feito["id"]: "x 2026-12-07"})
    mapa, t = _mapa_do_topico(c, feito["topico_id"])
    _por_literal(mapa, t["cabecalho"], LITERAL)
    oficial = tp.reconciliar_de_verdade(raiz, c)
    mapa_of = oficial / mapa.relative_to(c)
    _, t_of = _mapa_do_topico(oficial, feito["topico_id"])
    _reescrever_titulo(mapa_of, t_of, "Título reescrito pelo edital")
    if literal_novo != LITERAL:
        texto = mapa_of.read_text(encoding="utf-8")
        mapa_of.write_text(texto.replace(f"- {LITERAL}\n", f"- {literal_novo}\n", 1), encoding="utf-8")
    rc, out = tp.rodar(tp.iniciar_pessoa, "--concurso-dir", oficial, "--cargo", tp.CARGO,
                       "--pessoa", "PESSOA-A", "--copiar-respostas-de",
                       tp.inscricao(c) / "perfil-do-cargo.md", "--aplicar")
    assert rc == 0, out
    nova = pessoa           # os planos da prevista e os da oficial moram na pasta da pessoa
    ck2 = tp.novo_checkin(raiz, nova, "2026-12-14", "2026-12-20",
                          {f"2026-12-{x}": "1h40" for x in range(14, 21)})
    nova_chave = f"{feito['materia_id']}/titulo-reescrito-pelo-edital"
    return feito, oficial, nova, ck2, nova_chave


def _estudo_e_revisao(pessoa: Path, unidade: str) -> tuple[bool, bool]:
    its = tp.itens(pessoa, "2026-12-14--2026-12-20")
    return (any(i["tipo"] == "estudo" and i["unidade"] == unidade for i in its),
            any(i["tipo"] == "revisao" and i["unidade"] == unidade for i in its))


def test_titulo_reescrito_casa_pelo_literal_e_o_estudo_segue():
    """O edital oficial reescreveu o título do tópico estudado e manteve o literal. Sem a
    tabela, o plano avisa e manda rodar o continuidade.py; com ela, o tópico não volta
    como estudo do zero e a revisão segue, já com a chave nova."""
    with tp.cenario() as (raiz, c, pessoa):
        feito, oficial, nova, ck2, nova_chave = _edital_reescreve_o_topico(raiz, c, pessoa, LITERAL)
        rc, out = tp.planejar_(ck2)
        assert rc == 0, out
        assert any("continuidade.py" in a for a in out["avisos"]), out["avisos"]

        rc, out = tp.rodar(continuidade, "--concurso-dir", oficial, "--cargo", tp.CARGO,
                           "--hoje", "2026-12-14")
        assert rc == 0 and out["status"] == "CRIAR" and not out["aplicado"], out
        assert not continuidade.caminho(oficial, tp.CARGO).exists(), "sem --aplicar, só simula"
        ren = out["por_versao"][c.name]["renomeados"]
        assert [(r["de"]["chave"], r["para"]["chave"], r["criterio"]) for r in ren] == \
            [(feito["unidade"], nova_chave, "mesmo literal do edital")], ren
        rc, out = tp.rodar(continuidade, "--concurso-dir", oficial, "--cargo", tp.CARGO,
                           "--hoje", "2026-12-14", "--aplicar",
                           "--backup-dir", raiz / "bk-eq")
        assert rc == 0 and out["aplicado"], out

        rc, out = tp.planejar_(ck2, "--aplicar")
        assert rc == 0, out
        assert not any("continuidade.py" in a or "não existe(m) mais" in a for a in out["avisos"]), \
            out["avisos"]
        estudo, revisao = _estudo_e_revisao(nova, nova_chave)
        assert not estudo, "o tópico estudado na prevista não volta como estudo do zero"
        assert revisao, "e a revisão segue com a chave da oficial"

        rc, out = tp.rodar(continuidade, "--concurso-dir", oficial, "--cargo", tp.CARGO,
                           "--hoje", "2026-12-15", "--aplicar")
        assert rc == 0 and out["status"] == "IGUAL" and not out["aplicado"], out


def test_par_provavel_espera_decisao_e_a_decisao_se_preserva():
    """O literal também mudou um pouco: o par é provável e o plano NÃO o usa (nunca
    chute), mas avisa. A decisão vem num JSON, vale como certa e sobrevive à execução
    seguinte sem o JSON."""
    with tp.cenario() as (raiz, c, pessoa):
        feito, oficial, nova, ck2, nova_chave = _edital_reescreve_o_topico(
            raiz, c, pessoa, LITERAL.replace("estudado.", "estudado, na redação nova."))
        args = ["--concurso-dir", oficial, "--cargo", tp.CARGO, "--hoje", "2026-12-14",
                "--backup-dir", raiz / "bk-eq"]
        rc, out = tp.rodar(continuidade, *args, "--aplicar")
        assert rc == 0, out
        pend = out["por_versao"][c.name]["pendentes"]
        assert [(p["de"]["chave"], p["sugestao"]) for p in pend] == [(feito["unidade"], nova_chave)], pend

        rc, out = tp.planejar_(ck2, "--aplicar")
        assert rc == 0, out
        assert any("esperando decisão" in a and feito["unidade"] in a for a in out["avisos"]), \
            out["avisos"]
        estudo, _ = _estudo_e_revisao(nova, nova_chave)
        assert estudo, "par provável não decidido não é usado"

        decisoes = raiz / "decisoes.json"
        decisoes.write_text(json.dumps({feito["unidade"]: nova_chave}), encoding="utf-8")
        rc, out = tp.rodar(continuidade, *args, "--decisoes", decisoes, "--aplicar")
        assert rc == 0 and out["status"] == "REESCREVER" and out.get("backup"), out
        assert "bk-eq" in out["backup"], "o arquivo anterior vai para o backup fora do vault"
        rc, out = tp.rodar(continuidade, *args, "--aplicar")
        assert rc == 0 and out["status"] == "IGUAL", "a decisão gravada se preserva sem o JSON"

        rc, out = tp.planejar_(ck2, "--aplicar", "--forcar", "--backup-dir", raiz / "bk-plano")
        assert rc == 0, out
        estudo, revisao = _estudo_e_revisao(nova, nova_chave)
        assert not estudo and revisao, "decidido, o par vale como certo"


def test_decisao_para_topico_que_nao_existe_e_recusada():
    with tp.cenario() as (raiz, c, pessoa):
        feito, oficial, *_ = _edital_reescreve_o_topico(raiz, c, pessoa, LITERAL)
        decisoes = raiz / "decisoes.json"
        decisoes.write_text(json.dumps({feito["unidade"]: "lingua-portuguesa/nao-existe"}),
                            encoding="utf-8")
        rc, out = tp.rodar(continuidade, "--concurso-dir", oficial, "--cargo", tp.CARGO,
                           "--decisoes", decisoes, "--aplicar")
        assert rc == 2 and out["erro"] == "decisoes_invalidas", out
        assert not continuidade.caminho(oficial, tp.CARGO).exists()


def test_recusa_versao_sem_anterior_e_versao_substituida():
    with tp.cenario() as (raiz, c, pessoa):
        rc, out = tp.rodar(continuidade, "--concurso-dir", c, "--cargo", tp.CARGO)
        assert rc == 2 and out["erro"] == "sem_versao_anterior", out
        tp.reconciliar_de_verdade(raiz, c)
        rc, out = tp.rodar(continuidade, "--concurso-dir", c, "--cargo", tp.CARGO)
        assert rc == 2 and out["erro"] == "versao_substituida", out


def test_traduz_assunto_pelo_par_do_topico():
    tabela = {"m/t": {"para": "m/t2", "confianca": "certo"},
              "m/p": {"para": "m/p2", "confianca": "provavel"},
              "m/s": {"para": None, "confianca": "sem_par"}}
    assert continuidade.traduzir("m/t/assunto-x", tabela) == ("m/t2/assunto-x", "traduzida")
    assert continuidade.traduzir("m/t", tabela) == ("m/t2", "traduzida")
    assert continuidade.traduzir("m/p", tabela) == ("m/p", "pendente")
    assert continuidade.traduzir("m/s", tabela) == ("m/s", "sem_par")
    assert continuidade.traduzir("m/z", tabela) == ("m/z", "fora")


def test_a_regra_de_mesmo_tema_e_a_da_prep():
    """Copiada, não importada (cada skill é instalada sozinha): as duas têm de concordar."""
    de = tp._importar_de("concurso-prep", "diff_editais")
    assert continuidade.LIMIAR_SIMILAR == de.LIMIAR_SIMILAR
    pares = [("Ortografia oficial.", "Ortografia oficial e acentuação."),
             ("SWOT e BSC", "SWOT, BSC e mapa estratégico"),
             ("Porcentagem.", "Juros simples e compostos."),
             ("Lei nº 8.112/1990", "Lei 8112 de 1990, regime jurídico"),
             ("Compreensão de textos.", "Compreensão e interpretação de textos.")]
    for a, b in pares:
        na, nb = continuidade.normalizar(a), continuidade.normalizar(b)
        assert na == de.normalizar(a) and nb == de.normalizar(b)
        assert continuidade.sao_o_mesmo_tema(na, nb) == de.sao_o_mesmo_tema(na, nb, de.LIMIAR_SIMILAR), (a, b)


def test_o_mapa_entrega_o_literal_de_cada_topico():
    with tp.cenario() as (raiz, c, pessoa):
        mapa = c / "_COMUM" / "03-MAPAS-COMUNS" / "01-lingua-portuguesa.md"
        ts = {t["id"]: t["literais"] for t in tp.conteudo.topicos_do_mapa(mapa)}
        assert ts["ortografia-oficial"] == ["Ortografia oficial."]
        assert ts["pontuacao"] == [], "sem a seção, a lista é vazia"


if __name__ == "__main__":
    testes = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    falhas = 0
    for nome, t in testes:
        try:
            t()
            print(f"  ok    {nome}")
        except Exception as e:                              # noqa: BLE001
            falhas += 1
            print(f"  FAIL  {nome}: {type(e).__name__}: {e}")
    print(f"{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)

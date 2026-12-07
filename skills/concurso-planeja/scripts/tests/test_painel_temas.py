#!/usr/bin/env python3
"""Suíte dos temas de discursiva (`temas.py`), da fase do estudo (`fase.py`), das
orientações do plano e do painel da pessoa (`painel.py`). Roda standalone e com pytest.

A fixture é a mesma do `test_planejar.py` — montada pelos geradores reais — e a fase é
calculada com o `config.yml` da concurso-prep, lido de lá. Pessoa: `PESSOA-A`.
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.dont_write_bytecode = True

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent))

import fase                                                 # noqa: E402
import painel                                               # noqa: E402
import temas                                                # noqa: E402
from test_planejar import (                                 # noqa: E402
    CARGO, cenario, itens, marcar, novo_checkin, planejar_, rodar,
)

PROVA_A = "_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/prova-bb-2023-agente-comercial-a.pdf"
MAPA_VENDAS = f"{CARGO}/03-MAPAS-MATERIAS/08-vendas-e-negociacao.md"


def tema(tid: str, titulo: str, *bases: tuple[str, str]) -> dict:
    return {"id": tid, "titulo": titulo, "recorte": f"Recorte de {titulo}.",
            "bases": [{"tipo": t, "texto": f"base {t} de {tid}", "fonte": f} for t, f in bases]}


TRES_TEMAS = {"temas": [
    tema("golpes-digitais", "Golpes digitais", ("banca", PROVA_A), ("edital", MAPA_VENDAS)),
    tema("educacao-financeira", "Educação financeira", ("edital", MAPA_VENDAS)),
    tema("dados-e-confianca", "Proteção de dados: confiança?", ("banca", PROVA_A)),
]}


def gravar_temas(raiz: Path, c: Path, dados: dict, *extra) -> tuple[int, dict]:
    j = raiz / "temas.json"
    j.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return rodar(temas, "gravar", "--concurso-dir", c, "--cargo", CARGO, "--de", j, *extra)


def semana(inicio: str) -> dict[str, str]:
    """Uma semana com um dia de 2 h (onde cai a discursiva) e dois de 1 h 40."""
    d0 = date.fromisoformat(inicio)
    tempos = ["1h40", "0", "1h40", "0", "0", "2h", "0"]
    return {(d0 + timedelta(days=i)).isoformat(): tempos[i] for i in range(7)}


def periodo(inicio: str) -> tuple[str, str]:
    fim = (date.fromisoformat(inicio) + timedelta(days=6)).isoformat()
    return inicio, fim


def discursivas(pessoa: Path, nome: str) -> list[dict]:
    return [i for i in itens(pessoa, nome) if i["tipo"] == "discursiva"]


# --------------------------------------------------------------------------- #
# temas
# --------------------------------------------------------------------------- #
def test_tema_sem_base_ou_com_fonte_que_nao_existe_e_recusado():
    """"Provável" sem o porquê é palpite: nada é gravado, nem os temas bons do mesmo JSON."""
    with cenario() as (raiz, c, _):
        nota = c / CARGO / "07-DISCURSIVA" / "temas-provaveis.md"
        casos = {
            "sem base": tema("a", "A"),
            "fonte inexistente": tema("b", "B", ("banca", "_COMUM/nao-existe.pdf")),
            "endereço fora de atualidade": tema("c", "C", ("banca", "https://exemplo.org/p")),
            "radar fora do 09-RADAR": tema("d", "D", ("radar", MAPA_VENDAS)),
            "tipo desconhecido": tema("e", "E", ("palpite", MAPA_VENDAS)),
            "fora do concurso": tema("f", "F", ("edital", "../../../.obsidian")),
        }
        for caso, ruim in casos.items():
            rc, out = gravar_temas(raiz, c, {"temas": [TRES_TEMAS["temas"][0], ruim]}, "--aplicar")
            assert rc == 2 and out["erro"] == "temas_invalidos", (caso, out)
            assert not nota.exists(), caso
        ok = tema("g", "G", ("atualidade", "https://exemplo.org/noticia"))
        rc, out = gravar_temas(raiz, c, {"temas": [ok]})
        assert rc == 0 and out["status"] == "CRIAR" and not out["aplicado"], out
        assert not nota.exists(), "sem --aplicar, só simula"


def test_temas_gravam_e_a_nota_existente_e_preservada():
    with cenario() as (raiz, c, _):
        nota = c / CARGO / "07-DISCURSIVA" / "temas-provaveis.md"
        rc, out = gravar_temas(raiz, c, {"temas": TRES_TEMAS["temas"][:2]}, "--aplicar")
        assert rc == 0 and out["status"] == "CRIAR" and out["aplicado"], out
        lido = temas.ler_nota(nota)
        assert [t["id"] for t in lido["temas"]] == ["golpes-digitais", "educacao-financeira"]
        assert [b["tipo"] for b in lido["temas"][0]["bases"]] == ["banca", "edital"]
        assert not lido["problemas"]
        texto = nota.read_text(encoding="utf-8")
        assert "[[30_AREAS/CARREIRA/CONCURSOS/" in texto, "link pelo caminho no vault"
        # a pessoa reescreve um título e acrescenta um tema à mão, sem id
        texto = texto.replace("## Golpes digitais", "## Golpes digitais e o cliente idoso")
        nota.write_text(texto + "\n## Tema sem id\n\nTexto.\n", encoding="utf-8")
        rc, out = gravar_temas(raiz, c, TRES_TEMAS, "--aplicar")
        assert rc == 0 and out["status"] == "ACRESCENTAR", out
        assert {t["id"]: t["status"] for t in out["temas"]} == {
            "golpes-digitais": "PULADO", "educacao-financeira": "PULADO",
            "dados-e-confianca": "A-FAZER"}
        lido = temas.ler_nota(nota)
        assert [t["titulo"] for t in lido["temas"]][0] == "Golpes digitais e o cliente idoso"
        assert [t["id"] for t in lido["temas"]][-1] == "dados-e-confianca"
        assert any("Tema sem id" in p for p in lido["problemas"]), lido["problemas"]
        rc, out = gravar_temas(raiz, c, TRES_TEMAS, "--aplicar")
        assert rc == 0 and out["status"] == "PULADO" and not out["aplicado"]
        rc, out = gravar_temas(raiz, c, TRES_TEMAS, "--aplicar", "--forcar",
                               "--backup-dir", c / "bk")
        assert rc == 2 and out["erro"] == "backup_dir_recusado", "backup dentro do vault nunca"
        rc, out = gravar_temas(raiz, c, TRES_TEMAS, "--aplicar", "--forcar",
                               "--backup-dir", raiz / "bk")
        assert rc == 0 and out["status"] == "REESCREVER" and out["backup"], out
        assert "Golpes digitais e o cliente idoso" not in nota.read_text(encoding="utf-8")
        assert "cliente idoso" in Path(out["backup"].replace("~", str(Path.home()), 1)
                                       ).read_text(encoding="utf-8")


def test_discursiva_roda_os_temas_e_o_nao_feito_volta():
    with cenario() as (raiz, c, pessoa):
        gravar_temas(raiz, c, TRES_TEMAS, "--aplicar")
        vistos = []
        for n, (ini, marca) in enumerate([("2026-12-07", True), ("2026-12-14", False),
                                          ("2026-12-21", True), ("2026-12-28", True),
                                          ("2027-01-04", False)]):
            i, f = periodo(ini)
            ck = novo_checkin(raiz, pessoa, i, f, semana(i))
            rc, out = planejar_(ck, "--aplicar")
            assert rc == 0, out
            ds = discursivas(pessoa, f"{i}--{f}")
            assert len(ds) == 1, (n, ds)
            vistos.append(ds[0]["tema_id"])
            if marca:
                marcar(pessoa, f"{i}--{f}", {ds[0]["id"]: "x"})
            if n == 4:
                assert any("já foram treinados" in a for a in out["avisos"]), out["avisos"]
        # o da 2ª semana não foi feito: volta na 3ª. Esgotada a lista, recomeça pelo mais antigo
        assert vistos == ["golpes-digitais", "educacao-financeira", "educacao-financeira",
                          "dados-e-confianca", "golpes-digitais"], vistos
        md = (pessoa / "planos" / "2026-12-07--2026-12-13.md").read_text(encoding="utf-8")
        assert "«Golpes digitais»" in md and "07-DISCURSIVA/temas-provaveis|recorte e base" in md
        assert "07-DISCURSIVA/discursiva|critérios da banca" in md, "critérios na nota da prep"


def test_sem_nota_de_temas_a_discursiva_avisa_e_nao_inventa_tema():
    with cenario() as (raiz, _, pessoa):
        i, f = periodo("2026-12-07")
        ck = novo_checkin(raiz, pessoa, i, f, semana(i))
        rc, out = planejar_(ck, "--aplicar")
        assert rc == 0 and any("temas-provaveis.md" in a for a in out["avisos"]), out["avisos"]
        ds = discursivas(pessoa, f"{i}--{f}")
        assert len(ds) == 1 and "tema_id" not in ds[0], ds


# --------------------------------------------------------------------------- #
# fase
# --------------------------------------------------------------------------- #
def test_fase_sai_da_data_da_prova_com_as_faixas_da_prep():
    faixas, aviso = fase.carregar_faixas()
    assert not aviso and fase.CONFIG.parent.parent.name == "concurso-prep", aviso
    import yaml
    cfg = yaml.safe_load(fase.CONFIG.read_text(encoding="utf-8"))["cronograma"]["fases"]
    assert {f["nome"]: f["fases"] for f in faixas} == {k: v["fases"] for k, v in cfg.items()}, \
        "as fases são as do config.yml, lidas de lá"
    longo = cfg["longo"]
    comeco, prova = date(2027, 1, 4), date(2027, 9, 1)          # 240 dias: faixa longa
    f = fase.fase_em(comeco, comeco, prova, faixas)
    assert (f["nome"], f["numero"], f["de"], f["faixa"]) == (longo["fases"][0], 1, 4, "longo"), f
    fim_1 = comeco + timedelta(days=round(240 * longo["distribuicao"][0]))
    assert fase.fase_em(fim_1, comeco, prova, faixas)["nome"] == longo["fases"][1]
    assert fase.fase_em(fim_1 - timedelta(days=1), comeco, prova, faixas)["numero"] == 1
    assert fase.fase_em(prova - timedelta(days=1), comeco, prova, faixas)["numero"] == 4
    assert fase.fase_em(prova, comeco, prova, faixas) is None, "prova já passou: sem fase"
    # com 60 dias de horizonte, a faixa é outra — e o começo é o do primeiro plano, não hoje
    assert fase.fase_em(date(2027, 7, 3), date(2027, 7, 3), prova, faixas)["faixa"] == "curto"
    assert fase.fase_em(date(2027, 7, 3), comeco, prova, faixas)["faixa"] == "longo"


def test_plano_mostra_a_fase_e_sem_data_nao_inventa():
    with cenario() as (raiz, c, pessoa):
        i, f = periodo("2026-12-07")
        ck = novo_checkin(raiz, pessoa, i, f, semana(i))
        rc, out = planejar_(ck)
        assert rc == 0 and out["fase"] is None, out["fase"]
        meta = json.loads((c / ".meta.json").read_text(encoding="utf-8"))
        meta["datas_chave"] = {"prova_data": "2027-01-20"}          # 44 dias: faixa curta
        (c / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        rc, out = planejar_(ck, "--aplicar")
        assert rc == 0 and out["fase"]["faixa"] == "curto" and out["fase"]["numero"] == 1, out
        md = (pessoa / "planos" / f"{i}--{f}.md").read_text(encoding="utf-8")
        assert f"fase 1 de 2: {out['fase']['nome']}" in md, md[:600]
        js = json.loads((pessoa / "planos" / f"{i}--{f}.json").read_text(encoding="utf-8"))
        assert js["fase"] == out["fase"] and js["planejador_versao"] == 3
        # a fase do período seguinte é contada do PRIMEIRO plano: a 2ª começa no meio dele
        i2, f2 = "2026-12-14", "2027-01-10"
        ck2 = novo_checkin(raiz, pessoa, i2, f2, {(date(2026, 12, 14) + timedelta(days=k))
                                                  .isoformat(): "1h" for k in range(28)})
        rc, out = planejar_(ck2)
        assert rc == 0 and out["fase"]["muda_em"]["nome"] != out["fase"]["nome"], out["fase"]


# --------------------------------------------------------------------------- #
# orientações
# --------------------------------------------------------------------------- #
def test_orientacoes_entram_no_plano_e_so_as_curtas_e_sem_caixa():
    with cenario() as (raiz, _, pessoa):
        i, f = periodo("2026-12-07")
        ck = novo_checkin(raiz, pessoa, i, f, semana(i))
        o = raiz / "o.md"
        for ruim in ("- [ ] estudar mais", "## Título", "texto <!-- plano:2026-12-07.9 -->",
                     "\n".join(f"- linha {n}" for n in range(13)), "   "):
            o.write_text(ruim, encoding="utf-8")
            rc, out = planejar_(ck, "--orientacoes", o, "--aplicar")
            assert rc == 2 and out["erro"] == "orientacoes_invalidas", (ruim, out)
            assert not (pessoa / "planos").exists() or not any((pessoa / "planos").iterdir())
        o.write_text("- Vendas vale 22,5 pontos: é a maior fatia.\n", encoding="utf-8")
        rc, out = planejar_(ck, "--orientacoes", o, "--aplicar")
        assert rc == 0 and out["aplicado"], out
        md = (pessoa / "planos" / f"{i}--{f}.md").read_text(encoding="utf-8")
        assert "## Orientações do período\n\n- Vendas vale 22,5 pontos" in md
        assert md.index("## Orientações") < md.index("## Seg 07/12"), "antes dos dias"
        js = json.loads((pessoa / "planos" / f"{i}--{f}.json").read_text(encoding="utf-8"))
        assert js["entradas"]["orientacoes_sha256"]


# --------------------------------------------------------------------------- #
# painel
# --------------------------------------------------------------------------- #
def test_painel_vem_do_progresso_e_nao_atropela_edicao_a_mao():
    with cenario() as (raiz, c, pessoa):
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-06", "--aplicar")
        assert rc == 0 and out["status"] == "CRIAR", out
        p = pessoa / "00-PAINEL.md"
        assert "Ainda não há plano" in p.read_text(encoding="utf-8")
        i, f = periodo("2026-12-07")
        ck = novo_checkin(raiz, pessoa, i, f, semana(i))
        planejar_(ck, "--aplicar")
        its = itens(pessoa, f"{i}--{f}")
        feitos = [it for it in its if it["tipo"] == "estudo"][:2]
        marcar(pessoa, f"{i}--{f}", {it["id"]: "x 2026-12-08" for it in feitos})
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert rc == 0 and out["status"] == "ATUALIZAR" and out["aplicado"], out
        texto = p.read_text(encoding="utf-8")
        planejado = sum(it["minutos"] for it in its)
        feito = sum(it["minutos"] for it in feitos)
        linha = next(l for l in texto.splitlines() if l.startswith("| 07/12 a 13/12"))
        assert f"| {painel.fmt_min(planejado)} | {painel.fmt_min(feito)} |" in linha, linha
        assert f"{round(100 * feito / planejado)}%" in linha
        mats = {it["materia_id"] for it in feitos}
        assert any(l.startswith("| ") and "08/12" in l for l in texto.splitlines()), \
            "último estudo pela data do ✅"
        assert "plano mais recente (07/12 a 13/12)" in texto and \
            f"{len(feitos)} de {len(its)} itens feitos" in texto
        assert mats, feitos
        # de novo, sem mudança: IGUAL e nada é regravado
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert rc == 0 and out["status"] == "IGUAL" and not out["aplicado"], out
        # editado à mão: CONFLITO, intocado; --forcar refaz com backup fora do vault
        p.write_text(texto + "\nminha anotação\n", encoding="utf-8")
        editado = p.read_bytes()
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert rc == 0 and out["status"] == "CONFLITO" and p.read_bytes() == editado, out
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar", "--forcar",
                        "--backup-dir", c / "bk")
        assert rc == 2 and out["erro"] == "backup_dir_recusado" and p.read_bytes() == editado
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar", "--forcar",
                        "--backup-dir", raiz / "bk")
        assert rc == 0 and out["aplicado"] and out["backup"], out
        assert "minha anotação" not in p.read_text(encoding="utf-8")


def test_painel_grava_os_numeros_em_json_para_o_site():
    """A página de estudo do site não recalcula o progresso: o "feito" é a união da caixa,
    do `feitos::` do check-in e do simulado corrigido, e só a planeja sabe fazê-la. Pelas
    caixas, quem responde por mensagem teria zero para sempre. O JSON traz os números da
    nota e os ids feitos, e acompanha a nota: com ela em CONFLITO, não é gravado."""
    import json as _json
    with cenario() as (raiz, c, pessoa):
        i, f = periodo("2026-12-07")
        ck = novo_checkin(raiz, pessoa, i, f, semana(i))
        planejar_(ck, "--aplicar")
        its = itens(pessoa, f"{i}--{f}")
        feitos = [it for it in its if it["tipo"] == "estudo"][:2]
        marcar(pessoa, f"{i}--{f}", {it["id"]: "x 2026-12-08" for it in feitos})
        # o segundo check-in dá como feito pela mensagem um item cuja caixa ninguém marcou
        pela_mensagem = next(it for it in its if it["tipo"] == "estudo" and it not in feitos)
        numero = its.index(pela_mensagem) + 1
        i2, f2 = periodo("2026-12-14")
        novo_checkin(raiz, pessoa, i2, f2, semana(i2), feitos=str(numero))
        js = pessoa / "00-PAINEL.json"
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14")
        assert rc == 0 and out["status_json"] == "CRIAR" and not js.exists(), "sem --aplicar, simula"
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert rc == 0 and out["aplicado_json"], out
        d = _json.loads(js.read_text(encoding="utf-8"))
        assert d["tipo"] == "painel-de-estudo-dados" and d["pessoa"] == "PESSOA-A", d
        [per] = d["periodos"]
        assert per["plano"] == f"{i}--{f}" and per["itens"] == len(its), per
        esperados = {it["id"] for it in feitos} | {pela_mensagem["id"]}
        assert set(per["feitos"]) == esperados and per["itens_feitos"] == 3, \
            f"os ids feitos são a união da caixa e do check-in: {per['feitos']} != {esperados}"
        assert per["planejado_min"] == sum(it["minutos"] for it in its)
        # v2: o tempo de cada dia (os gráficos do site) e os simulados corrigidos
        assert d["versao"] == 2, d["versao"]
        dias = {x["data"]: x for x in per["por_dia"]}
        assert sorted(dias) == sorted(semana(i)), "todo dia do check-in, inclusive o de 0"
        assert {k: v["declarado_min"] for k, v in dias.items()} == \
            {k: {"1h40": 100, "2h": 120, "0": 0}[v] for k, v in semana(i).items()}
        assert sum(x["planejado_min"] for x in per["por_dia"]) == per["planejado_min"]
        assert sum(x["feito_min"] for x in per["por_dia"]) == per["feito_min"] > 0
        for it in its:
            assert it["minutos"] <= dias[it["data"]]["planejado_min"], "o item conta no seu dia"
        assert d["simulados"] == [], "sem simulado corrigido, a lista é vazia (não ausente)"
        texto = (pessoa / "00-PAINEL.md").read_text(encoding="utf-8")
        for m in d["por_materia"]:
            assert f"| {m['unidades_estudadas']} de {m['unidades']} |" in texto, m
        # nota igual e JSON apagado: só o JSON é gravado de novo
        js.unlink()
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert out["status"] == "IGUAL" and out["status_json"] == "CRIAR" and js.exists(), out
        # nota editada à mão: nenhum dos dois é tocado
        p = pessoa / "00-PAINEL.md"
        p.write_text(texto + "\nminha anotação\n", encoding="utf-8")
        js.write_text("{}", encoding="utf-8")
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        assert out["status"] == "CONFLITO" and out["status_json"] == "PULADO", out
        assert js.read_text(encoding="utf-8") == "{}", "o JSON acompanha a nota em CONFLITO"


def test_painel_mostra_a_discursiva_com_o_tema():
    with cenario() as (raiz, c, pessoa):
        gravar_temas(raiz, c, TRES_TEMAS, "--aplicar")
        i, f = periodo("2026-12-07")
        ck = novo_checkin(raiz, pessoa, i, f, semana(i))
        planejar_(ck, "--aplicar")
        d = discursivas(pessoa, f"{i}--{f}")[0]
        marcar(pessoa, f"{i}--{f}", {d["id"]: "x 2026-12-12"})
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14")
        assert rc == 0 and out["status"] == "CRIAR" and not out["aplicado"], out
        assert not (pessoa / "00-PAINEL.md").exists(), "sem --aplicar, só simula"
        rc, out = rodar(painel, pessoa, "--hoje", "2026-12-14", "--aplicar")
        texto = (pessoa / "00-PAINEL.md").read_text(encoding="utf-8")
        assert "| 12/12 | Golpes digitais | feita em 12/12 |" in texto, texto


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

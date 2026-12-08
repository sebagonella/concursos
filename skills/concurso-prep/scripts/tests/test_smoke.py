#!/usr/bin/env python3
"""
test_smoke.py - Testes de fumaça (smoke tests) dos scripts da skill concurso-prep.

Roda com pytest OU standalone (sem pytest instalado):
    pytest scripts/tests/            # se pytest disponível
    python scripts/tests/test_smoke.py   # fallback standalone

Cobre os pontos que já quebraram no passado (item 18 da revisão):
- slugify: acentos, separadores, modo órgão
- diff_editais: mantido/removido/novo/alterado + contenção de tokens + estrutural
- validate_output: estrutura UPPERCASE, .meta.json, soma de questões, wikilink irmão
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # .../scripts
sys.path.insert(0, str(ROOT))

import slugify  # noqa: E402
import diff_editais as de  # noqa: E402
import materia_id as mid  # noqa: E402
import edital_hash as eh  # noqa: E402
import migrar_meta as mm  # noqa: E402


# --------------------------------------------------------------------------- #
# slugify
# --------------------------------------------------------------------------- #
def test_slugify_cargo_acentos():
    assert slugify.slugify_cargo("EDAS Administração") == "EDAS-ADMINISTRACAO"


def test_slugify_cargo_separadores():
    assert slugify.slugify_cargo("Técnico Judiciário - Área") == "TECNICO-JUDICIARIO-AREA"


def test_slugify_orgao():
    assert slugify.slugify_orgao("Sedes/DF", 2026) == "SEDES_2026"


# --------------------------------------------------------------------------- #
# diff_editais
# --------------------------------------------------------------------------- #
def test_diff_mantido_novo_removido():
    v1 = {"M": ["alpha topico", "beta topico"]}
    v2 = {"M": ["alpha topico", "gamma topico"]}
    r = de.diff(v1, v2)
    assert r["resumo"]["n_mantidos"] == 1
    assert r["resumo"]["n_removidos"] == 1
    assert r["resumo"]["n_novos"] == 1


def test_diff_contencao_tokens_vira_alterado():
    # tema expandido deve ser 'alterado', não removido+novo
    v1 = {"M": ["analise swot e bsc"]}
    v2 = {"M": ["analise swot bsc e mapa estrategico"]}
    r = de.diff(v1, v2)
    assert r["resumo"]["n_alterados"] == 1
    assert r["resumo"]["n_removidos"] == 0


def test_diff_estrutural():
    m1 = {"vagas_ac": 3, "salario": "R$ 3.599,70",
          "estrutura_prova": {"objetiva": {"total_questoes": 100}, "discursiva": None}}
    m2 = {"vagas_ac": 23, "salario": "R$ 6.071,09",
          "estrutura_prova": {"objetiva": {"total_questoes": 120}, "discursiva": {"tipo": "x"}}}
    mud = de.diff_estrutural(m1, m2)
    campos = {m["campo"] for m in mud}
    assert "Vagas (AC imediatas)" in campos
    assert "Tem discursiva?" in campos
    assert "Total de questões" in campos


def test_diff_estrutural_le_a_forma_do_schema_da_discursiva():
    """Regressão: `bool(_get(m, "estrutura_prova", "discursiva"))` avaliava o DICT.

    O schema exige `{"presente": bool}` (`schema-edital.json`, required), e
    `bool({"presente": False})` é **True** — então ligar ou desligar a discursiva
    devolvia zero mudanças, no campo que o B.4 aponta como o que retificação mexe.
    O teste anterior passava contra o código quebrado porque usava a forma dos
    exemplos (`None -> {"tipo": "x"}`), não a que o schema permite: fixture que não
    espelha o contrato é teste que se autoconfirma.
    """
    liga = de.diff_estrutural(
        {"estrutura_prova": {"discursiva": {"presente": False}}},
        {"estrutura_prova": {"discursiva": {"presente": True}}})
    assert [m["campo"] for m in liga] == ["Tem discursiva?"], liga
    assert (liga[0]["de"], liga[0]["para"]) == (False, True)

    desliga = de.diff_estrutural(
        {"estrutura_prova": {"discursiva": {"presente": True}}},
        {"estrutura_prova": {"discursiva": {"presente": False}}})
    assert [m["campo"] for m in desliga] == ["Tem discursiva?"], desliga

    igual = de.diff_estrutural(
        {"estrutura_prova": {"discursiva": {"presente": True, "tipo": "redação"}}},
        {"estrutura_prova": {"discursiva": {"presente": True, "tipo": "redação"}}})
    assert igual == [], igual


def test_diff_estrutural_pega_titulos():
    """A Etapa 9b virou central na 1.8.0 e `titulos` não entrava no diff:
    retificação que TIRASSE a prova de títulos passava em silêncio."""
    mud = de.diff_estrutural(
        {"estrutura_prova": {"titulos": {"presente": True}}},
        {"estrutura_prova": {"titulos": {"presente": False}}})
    assert [m["campo"] for m in mud] == ["Tem prova de títulos?"], mud


def test_diff_estrutural_por_cargo_da_prova():
    """`estrutura_prova_por_cargo` é o campo que o próprio schema diz alimentar o
    diff — e o diff nunca o leu. No SEDES é o único lugar onde se sabe que títulos
    valem só para o ASSISTENTE-SOCIAL e que a discursiva dele é estudo de caso."""
    v1 = {"estrutura_prova_por_cargo": {
        "AGENTE-SOCIAL": {"titulos": {"presente": False},
                          "discursiva": {"presente": True, "tipo": "redação"}},
        "ASSISTENTE-SOCIAL": {"titulos": {"presente": True},
                              "discursiva": {"presente": True, "tipo": "estudo de caso"}}}}
    v2 = {"estrutura_prova_por_cargo": {
        "AGENTE-SOCIAL": {"titulos": {"presente": False},
                          "discursiva": {"presente": True, "tipo": "redação"}},
        "ASSISTENTE-SOCIAL": {"titulos": {"presente": False},          # retificação tirou
                              "discursiva": {"presente": True, "tipo": "redação"}}}}
    campos = {m["campo"] for m in de.diff_estrutural(v1, v2)}
    assert "Tem prova de títulos? [ASSISTENTE-SOCIAL]" in campos, campos
    assert "Tipo da discursiva [ASSISTENTE-SOCIAL]" in campos, campos
    # o cargo que não mudou não pode aparecer
    assert not any("AGENTE-SOCIAL]" in c for c in campos), campos


# --------------------------------------------------------------------------- #
# validate_output (via subprocess, testa o CLI de ponta a ponta)
# --------------------------------------------------------------------------- #
def _montar_vault(base: Path, total_q=100, est1=40, est2=60):
    b = base / "SEDES_2026"
    for sub in ["_COMUM/01-EDITAL", "_COMUM/04-MATERIAIS", "EDAS/04-MATERIAIS",
                "_COMUM/05-HISTORICO-CONCURSO", "_COMUM/06-SINERGIA",
                "EDAS/02-CRONOGRAMA", "EDAS/03-MAPAS-MATERIAS"]:
        (b / sub).mkdir(parents=True, exist_ok=True)
    (b / ".meta.json").write_text(json.dumps({
        "orgao": "SEDES", "ano": 2026, "modo": "oficial",
        "datas_chave": {"prova_data": "2099-09-06"},
        "estrutura_prova": {"objetiva": {"total_questoes": total_q}},
    }), encoding="utf-8")
    (b / "00-INDICE.md").write_text("# Indice\n[[00-INDICE]]\n", encoding="utf-8")
    # Indice por pasta: a Etapa 10.1 gera, e o fixture tem de espelhar a saida
    # real da skill — sem eles o fixture testava um vault que a skill nao produz.
    (b / "EDAS/03-MAPAS-MATERIAS/00-INDICE.md").write_text("# Mapas\n", encoding="utf-8")
    (b / "_COMUM/04-MATERIAIS/00-INDICE.md").write_text("# Materiais\n", encoding="utf-8")
    (b / "EDAS/04-MATERIAIS/00-INDICE.md").write_text("# Materiais\n", encoding="utf-8")
    # Catálogo no formato novo, com block id. O escopo que tem mapa próprio tem
    # de ter catálogo próprio — o fixture espelha o que a skill passou a gerar na
    # Etapa 5, senão o teste afirma um mundo que o gerador não produz.
    _catalogo = ("---\ntipo: material\n---\n# Catálogo\n\n## A\n\n"
                 "### A Gramática para Concursos\n\n"
                 "- **Autor:** Fernando Pestana\n"
                 "- **Editora:** Método\n"
                 "- **Cobre:** Língua Portuguesa\n\n"
                 "^mat-pestana-gramatica\n\n"
                 "## Matemática\n\n"
                 "### Matemática para Concursos\n\n"
                 "- **Autor:** Fulano de Tal\n"
                 "- **Cobre:** Matemática\n\n"
                 "^mat-tal-matematica\n")
    for escopo in ("_COMUM", "EDAS"):
        (b / escopo / "04-MATERIAIS/livros-recomendados.md").write_text(
            _catalogo, encoding="utf-8")
    # Nome de mapa como a skill gera (`{NN}-{materia-slug}.md`), não `01.md`:
    # nome que o gerador nunca produz faz o teste afirmar um mundo que não existe,
    # e foi o que escondeu a checagem de cobertura de material.
    (b / "EDAS/03-MAPAS-MATERIAS/01-lingua-portuguesa.md").write_text(
        f'---\nmateria: "Língua Portuguesa"\n---\n# A\n**Estimativa**: {est1} questoes\n',
        encoding="utf-8")
    (b / "EDAS/03-MAPAS-MATERIAS/02-matematica.md").write_text(
        f'---\nmateria: "Matemática"\n---\n# B\nEstimativa: {est2} questoes\n',
        encoding="utf-8")
    (b / "EDAS/02-CRONOGRAMA/cronograma-oficial.md").write_text("# crono\n", encoding="utf-8")
    return b


def _run_validate(path: Path):
    return subprocess.run(
        [sys.executable, str(ROOT / "validate_output.py"), str(path), "--json"],
        capture_output=True, text=True)


def test_arquivo_nao_utf8_e_acusado_em_vez_de_aprovado_em_branco():
    """Regressão: `_read` fazia `except Exception: return ""`.

    O arquivo virava string vazia e TRÊS checks passavam por vacuidade —
    `check_placeholders` não acha placeholder em nada, `check_wikilinks` não acha
    wikilink, `faixa_estimada` cai em "sem estimativa". Um `.md` gravado em latin-1
    (acontece com texto colado de PDF) era aprovado em silêncio pelo validador que
    existe para reprovar. Agora lê com `errors="replace"` — melhor um caractere
    trocado, que os checks ainda analisam — e o encoding vira issue nomeada.
    """
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        ruim = b / "EDAS" / "03-MAPAS-MATERIAS" / "09-latin1.md"
        # `{MATERIA_NOME}` no CORPO de um arquivo latin-1: o placeholder existe e
        # tem de continuar sendo visto mesmo com o encoding quebrado. (No título
        # não serve: `check_placeholders` pula linhas iniciadas por `#`.)
        ruim.write_bytes("---\ntipo: mapa-materia\n---\n# Mapa\n\n"
                         "Estudar {MATERIA_NOME} com aten\u00e7\u00e3o.\n".encode("latin-1"))

        out = json.loads(_run_validate(b).stdout)
        enc = out["resultados"]["encoding"]
        assert len(enc) == 1, enc
        assert "09-latin1.md" in enc[0] and "UTF-8" in enc[0], enc[0]
        # e o conteúdo continua sendo analisado: o placeholder não some junto
        assert any("09-latin1.md" in x for x in out["resultados"]["placeholders"]), \
            out["resultados"]["placeholders"]
        assert out["total_problemas"] > 0


def test_vault_limpo_nao_tem_issue_de_encoding():
    """Ausente e vazio são coisas diferentes: sem defeito, sem alarme."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        out = json.loads(_run_validate(b).stdout)
        assert out["resultados"]["encoding"] == [], out["resultados"]["encoding"]


def test_validate_estrutura_ok():
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        r = _run_validate(b)
        out = json.loads(r.stdout)
        assert out["total_problemas"] == 0, out


def _montar_vault_com_materias(base: Path, com_mapa=True, materia_id=True):
    """Vault mínimo em que o `.meta.json` DECLARA as matérias — é o cruzamento
    que faltava: o validador nunca lia `materias[]`."""
    b = _montar_vault(base)
    meta = json.loads((b / ".meta.json").read_text(encoding="utf-8"))
    meta["materias"] = [{"nome": "Língua Portuguesa", "topicos": ["a"]}]
    meta["materias_por_cargo"] = {
        "EDAS": [{"nome": "Serviço Social", "topicos": ["b"]}]}
    (b / ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
    # Os mapas genericos do fixture base nao correspondem a materia nenhuma — a
    # skill nunca produz isso, e mante-los aqui fazia o teste de cobertura
    # conviver com dois mapas orfaos sem reclamar.
    for generico in ("01-lingua-portuguesa.md", "02-matematica.md"):
        (b / "EDAS/03-MAPAS-MATERIAS" / generico).unlink(missing_ok=True)
    fm_id = "materia_id: lingua-portuguesa\n" if materia_id else ""
    (b / "EDAS/03-MAPAS-MATERIAS/01-lingua-portuguesa.md").write_text(
        f"---\n{fm_id}---\n# Mapa\n**Estimativa**: 40 questoes\n", encoding="utf-8")
    if com_mapa:
        fm2 = "materia_id: servico-social\n" if materia_id else ""
        (b / "EDAS/03-MAPAS-MATERIAS/06-servico-social.md").write_text(
            f"---\n{fm2}---\n# Mapa\n**Estimativa**: 60 questoes\n", encoding="utf-8")
    return b


def test_validate_acusa_materia_sem_mapa():
    """O check que não existia. `check_soma_questoes` era estruturalmente cego a
    isto: soma os mapas que EXISTEM e aborta com INFO quando não acha nenhum, de
    modo que zero mapas gerados passava como OK."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault_com_materias(Path(d), com_mapa=False)
        out = json.loads(_run_validate(b).stdout)
        cob = out["resultados"]["cobertura_mapas"]
        assert any(i.startswith("FALTA") and "Serviço Social" in i for i in cob), cob
        assert out["total_problemas"] > 0


def test_validate_ok_quando_toda_materia_tem_mapa():
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault_com_materias(Path(d))
        cob = json.loads(_run_validate(b).stdout)["resultados"]["cobertura_mapas"]
        assert not [i for i in cob if not i.startswith("INFO")], cob


def test_validate_le_materias_por_cargo_tambem():
    """Nenhum dos dois lugares é completo sozinho: no SEDES `materias[]` só traz
    as de um cargo; no BB não há `materias_por_cargo` e faltam 3 matérias."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault_com_materias(Path(d))
        meta = json.loads((b / ".meta.json").read_text(encoding="utf-8"))
        assert len(vo.materias_do_meta(meta)) == 2   # 1 de cada lugar


def test_validate_sugere_candidato_por_palavra_nao_por_prefixo():
    """`fundamentos-suas` é o mapa certo de "Fundamentos, Organização, Gestão e
    Marcos Operacionais do SUAS" — compartilham só "suas". E prefixo casava
    lixo: sugeria `conhecimentos-df-…` para "Conhecimentos Específicos"."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault_com_materias(Path(d), materia_id=False)
        meta = json.loads((b / ".meta.json").read_text(encoding="utf-8"))
        meta["materias"] = [
            {"nome": "Fundamentos, Organização, Gestão e Marcos Operacionais do SUAS"},
            {"nome": "Conhecimentos Específicos — Agente Social"},
        ]
        meta.pop("materias_por_cargo")
        (b / ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
        (b / "EDAS/03-MAPAS-MATERIAS/04-fundamentos-suas.md").write_text(
            "---\n---\n# M\n", encoding="utf-8")
        cob = vo.check_cobertura_mapas(b, meta)
        suas = [i for i in cob if "SUAS" in i]
        assert suas and suas[0].startswith("AVISO"), suas
        assert "fundamentos-suas" in suas[0]
        agente = [i for i in cob if "Agente Social" in i]
        assert agente and agente[0].startswith("FALTA"), agente


def _montar_concurso_com_duplicatas(base: Path, iguais=True):
    """Dois cargos com o MESMO mapa — o defeito que a 1.4.0 corrige na origem."""
    b = base / "BB_2027"
    corpo = "---\nmateria: \"Português\"\n---\n# Mapa\n\n## 1. Crase\n\n- [ ] regra\n"
    for cargo in ("AGENTE-COMERCIAL", "AGENTE-DE-TECNOLOGIA"):
        d = b / cargo / "03-MAPAS-MATERIAS"
        d.mkdir(parents=True)
        txt = corpo if iguais else corpo + f"\n<!-- {cargo} -->\n" * 40
        (d / "01-lingua-portuguesa.md").write_text(txt, encoding="utf-8")
    # só um cargo cobra esta: não pode ser tocada
    (b / "AGENTE-COMERCIAL/03-MAPAS-MATERIAS/08-vendas.md").write_text(
        corpo, encoding="utf-8")
    (b / "_COMUM").mkdir(parents=True, exist_ok=True)
    (b / "00-INDICE.md").write_text(
        "- [[AGENTE-COMERCIAL/03-MAPAS-MATERIAS/01-lingua-portuguesa|Português]]\n",
        encoding="utf-8")
    return b


def _rodar_consolidar(b, *extra):
    return subprocess.run(
        [sys.executable, str(ROOT / "consolidar_mapas_comuns.py"),
         "--concurso-dir", str(b)] + list(extra), capture_output=True, text=True)


def test_consolidar_dry_run_nao_move():
    with tempfile.TemporaryDirectory() as d:
        b = _montar_concurso_com_duplicatas(Path(d))
        out = _rodar_consolidar(b)
        assert out.returncode == 0, out.stderr
        assert (b / "AGENTE-COMERCIAL/03-MAPAS-MATERIAS/01-lingua-portuguesa.md").exists()
        assert not (b / "_COMUM/03-MAPAS-COMUNS").exists()


def test_consolidar_junta_duplicata_e_conserta_o_wikilink():
    """Mover sem reescrever o wikilink deixa o vault cheio de link quebrado —
    os índices apontam para o mapa pelo caminho completo."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_concurso_com_duplicatas(Path(d))
        out = _rodar_consolidar(b, "--aplicar")
        assert out.returncode == 0, out.stderr
        assert (b / "_COMUM/03-MAPAS-COMUNS/01-lingua-portuguesa.md").exists()
        for cargo in ("AGENTE-COMERCIAL", "AGENTE-DE-TECNOLOGIA"):
            assert not (b / cargo / "03-MAPAS-MATERIAS/01-lingua-portuguesa.md").exists()
        # matéria de um cargo só fica onde está
        assert (b / "AGENTE-COMERCIAL/03-MAPAS-MATERIAS/08-vendas.md").exists()
        idx = (b / "00-INDICE.md").read_text(encoding="utf-8")
        assert "_COMUM/03-MAPAS-COMUNS/01-lingua-portuguesa" in idx
        assert "AGENTE-COMERCIAL/03-MAPAS-MATERIAS/01-lingua" not in idx


def test_consolidar_recusa_quando_os_gemeos_divergem():
    """Conteúdos diferentes podem ser matérias diferentes com o mesmo nome de
    arquivo. Escolher um no palpite apagaria trabalho — vira pendência."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_concurso_com_duplicatas(Path(d), iguais=False)
        out = _rodar_consolidar(b, "--aplicar")
        assert out.returncode == 2
        assert "divergem" in out.stderr
        assert (b / "AGENTE-COMERCIAL/03-MAPAS-MATERIAS/01-lingua-portuguesa.md").exists()
        assert (b / "AGENTE-DE-TECNOLOGIA/03-MAPAS-MATERIAS/01-lingua-portuguesa.md").exists()


def test_consolidar_guarda_o_gemeo_divergente_em_bak():
    """Regressão: o perdedor era `s.unlink()` — a única exclusão sem backup do repo.

    Os testes vizinhos cobrem os dois extremos: gêmeos idênticos (nada se perde) e
    gêmeos abaixo do limiar (viram pendência). Falta o meio, que é onde mora o
    dano: com `--limiar 0.90`, divergência de até 10% é consolidada SEM pendência,
    o primeiro em ordem alfabética de cargo vence, e o que só existia no perdedor
    ia embora. Esses 10% podem ser exatamente o "Meu resumo" escrito à mão.
    """
    with tempfile.TemporaryDirectory() as d:
        b = _montar_concurso_com_duplicatas(Path(d))
        # Mapa longo nos dois cargos: aí a anotação extra do perdedor fica ABAIXO
        # dos 10% e o script consolida sem pendência — que é o caso perigoso.
        longo = ('---\nmateria: "Português"\n---\n# Mapa\n\n'
                 + "".join(f"## {i}. Tópico {i}\n\n- [ ] estudar o item {i}\n\n"
                           for i in range(40)))
        for cargo in ("AGENTE-COMERCIAL", "AGENTE-DE-TECNOLOGIA"):
            (b / cargo / "03-MAPAS-MATERIAS" / "01-lingua-portuguesa.md").write_text(
                longo, encoding="utf-8")
        perdedor = b / "AGENTE-DE-TECNOLOGIA/03-MAPAS-MATERIAS/01-lingua-portuguesa.md"
        perdedor.write_text(longo + "\n## Meu resumo\n\nAnotação que só existe aqui.\n",
                            encoding="utf-8")

        out = _rodar_consolidar(b, "--aplicar")
        assert out.returncode == 0, out.stderr
        assert (b / "_COMUM/03-MAPAS-COMUNS/01-lingua-portuguesa.md").exists()
        assert not perdedor.exists(), "o perdedor devia ter saído do lugar"

        bak = perdedor.with_suffix(".md.bak")
        assert bak.exists(), "o gêmeo divergente foi APAGADO em vez de guardado"
        assert "só existe aqui" in bak.read_text(encoding="utf-8")
        assert "DIVERGENTE" in out.stdout, out.stdout


def test_validate_soma_divergente():
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d), total_q=100, est1=40, est2=30)  # soma 70 != 100
        r = _run_validate(b)
        out = json.loads(r.stdout)
        assert any("DIVERGENTE" in i for i in out["resultados"]["soma_questoes"])


# --------------------------------------------------------------------------- #
# runner standalone (sem pytest)
# --------------------------------------------------------------------------- #
# ---------------- validate_output: regressões ---------------- #
import validate_output as vo  # noqa: E402


def test_wikilink_regex_aceita_pipe_escapado_em_tabela():
    """Em tabela markdown o pipe do wikilink vem escapado (\\|); sem tratar isso,
    todo link em tabela virava LINK QUEBRADO — 74 falsos positivos num concurso real."""
    assert vo.WIKILINK_RE.search(r"[[pasta/arquivo\|rotulo]]").group(1) == "pasta/arquivo"
    assert vo.WIKILINK_RE.search("[[arquivo|rotulo]]").group(1) == "arquivo"
    assert vo.WIKILINK_RE.search("[[arquivo#secao]]").group(1) == "arquivo"
    assert vo.WIKILINK_RE.search("[[arquivo]]").group(1) == "arquivo"


def test_estimativa_nao_captura_meta_de_estudo():
    """O regex antigo casava as metas do checklist ('- [ ] 20 questoes de treino')
    e somava milhares, acusando divergencia em todo concurso."""
    assert vo.ESTIMATIVA_RE.search("**Estimativa**: 5 questoes")
    assert vo.ESTIMATIVA_RE.search("Estimativa: ~8 questoes")
    assert not vo.ESTIMATIVA_RE.search("## Meta\n- [ ] 20 questoes de treino")
    assert not vo.ESTIMATIVA_RE.search("- [ ] resolver 15 questoes")


def test_prova_data_aceita_date_do_yaml():
    """O .meta.yml legado e lido pelo YAML, que devolve datetime.date; o strptime
    so aceita str e quebrava o validador inteiro com TypeError."""
    from datetime import date, timedelta
    futuro = date.today() + timedelta(days=30)
    assert vo.check_cronograma_oficial(Path("."), {"datas_chave": {"prova_data": futuro}}) == []
    assert vo.check_cronograma_oficial(
        Path("."), {"datas_chave": {"prova_data": futuro.isoformat()}}) == []


def test_soma_questoes_por_cargo_em_concurso_multicargo():
    """Materias comuns valem para todos os cargos; somar todos juntos acusava
    divergencia em qualquer concurso multi-cargo."""
    with tempfile.TemporaryDirectory() as d:
        raiz = Path(d)
        for cargo, n in (("_COMUM", 40), ("CARGO-A", 30), ("CARGO-B", 30)):
            sub = raiz / cargo / "03-MAPAS-MATERIAS"
            sub.mkdir(parents=True)
            (sub / "m.md").write_text(f"**Estimativa**: {n} questoes\n", encoding="utf-8")
        # cada cargo soma 40 (comum) + 30 (proprio) = 70
        assert vo.check_soma_questoes(raiz, {"estrutura_prova": {"objetiva": {"total_questoes": 70}}}, 5.0) == []
        assert len(vo.check_soma_questoes(raiz, {"estrutura_prova": {"objetiva": {"total_questoes": 100}}}, 5.0)) == 2



def test_diff_aceita_pasta_do_concurso():
    """Passar a PASTA do concurso é o uso natural (é o que a skill tem em mãos);
    antes estourava IsADirectoryError e só aceitava o arquivo de metadata."""
    with tempfile.TemporaryDirectory() as d:
        for v, tops in (("v1", ["1 A", "2 B"]), ("v2", ["1 A", "2 B", "3 C"])):
            pasta = Path(d) / v
            pasta.mkdir()
            (pasta / ".meta.json").write_text(json.dumps(
                {"materias": [{"nome": "M", "topicos": tops}]}), encoding="utf-8")
        v1 = de.carregar_topicos(Path(d) / "v1")
        v2 = de.carregar_topicos(Path(d) / "v2")
        assert v1 == {"M": ["1 A", "2 B"]}
        assert len(v2["M"]) == 3



# --------------------------------------------------------------------------- #
# materia_id — identidade declarada e persistida (ADR de 2026-08-01)
# --------------------------------------------------------------------------- #
# Meta como o do SEDES: ids declarados em `materias[]` E em `materias_por_cargo`
# (nenhum dos dois é completo sozinho).
META_DECLARADO = {
    "materias": [
        {"nome": "Língua Portuguesa", "materia_id": "lingua-portuguesa"},
        {"nome": "Conhecimentos do DF, Política para Mulheres, Legislação e Primeiros Socorros",
         "materia_id": "conhecimentos-df-legislacao-primeiros-socorros"},
        {"nome": "Programas, Benefícios e Instrumentos Socioassistenciais do DF",
         "materia_id": "programas-beneficios-df"},
    ],
    "materias_por_cargo": {
        "ASSISTENTE-SOCIAL": [
            {"nome": "Direitos, Violações de Direitos e Vulnerabilidades Sociais",
             "materia_id": "direitos-violacoes-vulnerabilidades"},
        ]
    },
}


def test_materia_id_reusa_o_declarado_mesmo_com_titulo_reescrito():
    """O defeito que motivou o ADR: re-derivar o id a cada execução.

    O parser de 01/08 escreveu 'Conhecimentos do Distrito Federal...' onde o de
    15/07 tinha 'Conhecimentos do DF...'. Derivando, o id muda e os 58 assuntos
    aprofundados sob ele ficam órfãos. Resolvendo contra o declarado, não muda.
    """
    decl = mid.carregar_declarados(META_DECLARADO)
    got, origem, _ = mid.resolver(
        "Conhecimentos do Distrito Federal, Política para Mulheres, "
        "Legislação e Primeiros Socorros", decl)
    assert got == "conhecimentos-df-legislacao-primeiros-socorros", got
    assert origem == "similar", origem


def test_materia_id_le_tambem_o_formato_por_cargo():
    decl = mid.carregar_declarados(META_DECLARADO)
    got, origem, _ = mid.resolver(
        "Direitos, Violações de Direitos e Vulnerabilidades Sociais", decl)
    assert got == "direitos-violacoes-vulnerabilidades", got
    assert origem == "declarado", origem


def test_materia_id_e_estavel_entre_execucoes():
    decl = mid.carregar_declarados(META_DECLARADO)
    nomes = [m["nome"] for m in META_DECLARADO["materias"]]
    a = [mid.resolver(n, decl)[0] for n in nomes]
    b = [mid.resolver(n, decl)[0] for n in nomes]
    assert a == b == ["lingua-portuguesa",
                      "conhecimentos-df-legislacao-primeiros-socorros",
                      "programas-beneficios-df"], a


def test_materia_id_derivacao_nao_substitui_declaracao():
    """Trava a tese do ADR: derivar erra, e é por isso que se declara.

    Se um dia alguém 'melhorar' o propor_id a ponto de acertar sempre, este
    teste avisa — e a conversa volta a ser sobre persistir, não sobre derivar.
    """
    divergem = [m["nome"] for m in META_DECLARADO["materias"]
                if mid.propor_id(m["nome"]) != m["materia_id"]]
    assert len(divergem) >= 2, divergem


def test_materia_id_candidato_a_divisao_exige_virgula():
    """Sem exigir vírgula, a heurística marcava 3 das 20 matérias reais do
    SEDES — duas delas falso positivo."""
    heterogenea = ("Conhecimentos do Distrito Federal, Política para Mulheres, "
                   "Legislação e Primeiros Socorros")
    assert mid.candidato_a_divisao(heterogenea)[0] is True

    # coordenação só com "e": uma área com complemento composto, não uma lista
    for coesa in ("Noções de Saúde Mental e Uso de Álcool e Outras Drogas",
                  "População em Situação de Rua e Noções de Abordagem e Acolhimento"):
        assert mid.candidato_a_divisao(coesa)[0] is False, coesa

    # vírgulas, mas com complemento compartilhado no fim: aspectos de UMA área
    coesa_com_virgula = "Fundamentos, Organização, Gestão e Marcos Operacionais do SUAS"
    assert mid.candidato_a_divisao(coesa_com_virgula)[0] is False


# --------------------------------------------------------------------------- #
# validate_parsed — o contrato da Etapa 2
# --------------------------------------------------------------------------- #
def _parsed_valido():
    return {
        "orgao": "Secretaria X", "orgao_sigla": "SEDES", "ano": 2026,
        "banca": "Instituto Quadrix",
        "datas_chave": {"prova_data": "2026-09-06"},
        "cargos_validados": [{"nome_completo": "Agente Social", "sigla": "AGENTE-SOCIAL"}],
        "estrutura_prova": {"objetiva": {"total_questoes": 60}},
        "materias": [{
            "nome": "Língua Portuguesa", "materia_id": "lingua-portuguesa",
            "tipo": "gerais", "subitem_edital": "20.2.2.1",
            "topicos": ["1 Compreensão de textos."],
            "cargos_ids": ["AGENTE-SOCIAL"],
        }],
    }


def _validar_parsed(dado):
    import validate_parsed as vp
    schema = json.loads((ROOT.parent / "assets" / "schema-edital.json")
                        .read_text(encoding="utf-8"))
    erros = []
    vp._validar(dado, schema, "$", erros)
    return erros + vp.checagens_de_coerencia(dado)


def test_validate_parsed_aceita_saida_conforme():
    assert _validar_parsed(_parsed_valido()) == []


def test_validate_parsed_pega_cargo_sem_nenhuma_materia():
    """O defeito do BB: AGENTE-COMERCIAL validado e sem conteúdo programático
    em lugar nenhum do meta. Uma reconciliação perderia o cargo inteiro."""
    d = _parsed_valido()
    d["cargos_validados"].append({"nome_completo": "Cuidador", "sigla": "CUIDADOR-SOCIAL"})
    erros = _validar_parsed(d)
    assert any("CUIDADOR-SOCIAL" in e and "NENHUMA matéria" in e for e in erros), erros


def test_validate_parsed_pega_cargo_id_desconhecido():
    d = _parsed_valido()
    d["materias"][0]["cargos_ids"] = ["CARGO-FANTASMA"]
    erros = _validar_parsed(d)
    assert any("CARGO-FANTASMA" in e for e in erros), erros


def test_validate_parsed_pega_materia_id_repetido():
    d = _parsed_valido()
    d["materias"].append(dict(d["materias"][0]))
    erros = _validar_parsed(d)
    assert any("repetido" in e for e in erros), erros


def test_validate_parsed_exige_sigla_uppercase():
    d = _parsed_valido()
    d["cargos_validados"][0]["sigla"] = "Agente Social"
    erros = _validar_parsed(d)
    assert any("sigla" in e for e in erros), erros


def test_validate_parsed_exige_topicos_nao_vazios():
    """`topicos` vazio é matéria sem conteúdo programático — e o mapper não tem
    como ir buscar o literal em lugar nenhum (ele não lê arquivo)."""
    d = _parsed_valido()
    d["materias"][0]["topicos"] = []
    erros = _validar_parsed(d)
    assert any("topicos" in e for e in erros), erros


def test_validate_parsed_nunca_valida_menos_que_o_schema():
    """Anti-vacuidade: se o schema usar palavra-chave que o checador não
    implementa, isso é ERRO — não silêncio. É a lição do check_soma_questoes,
    que 'passava' no SEDES porque não casava nada."""
    import validate_parsed as vp
    schema = json.loads((ROOT.parent / "assets" / "schema-edital.json")
                        .read_text(encoding="utf-8"))
    assert vp.conferir_cobertura(schema) == []


# --------------------------------------------------------------------------- #
# validate_output — os checks que passavam sem verificar nada
# --------------------------------------------------------------------------- #
def test_estimativa_aceita_faixa():
    """Os 9 mapas do SEDES escrevem faixa ('~14 a 16 questões'). O regex antigo
    só casava inteiro, então não casava NENHUM — o check abortava com INFO e
    reportava OK. O concurso onde a soma 'passava' era o único onde ela nunca
    tinha sido calculada."""
    casos = {
        "**Estimativa**: ~14 a 16 questões (das 40)": (14, 16),
        "**Estimativa**: ~12–14 questões": (12, 14),
        "**Estimativa**: 8-10 questões": (8, 10),
        "Estimativa desta matéria**: ~10 a 12 questões": (10, 12),
        "**Estimativa**: 15 questões": (15, 15),
        "**Estimativa**: ~4 questões (faixa 3–5)": (4, 4),
    }
    for texto, esperado in casos.items():
        assert vo.faixa_estimada(texto) == esperado, (texto, vo.faixa_estimada(texto))


def test_estimativa_ainda_ignora_meta_de_treino():
    """A correção não pode reabrir o defeito de 1.3.1: o checklist de estudo
    ('- [ ] 20 questões de treino') somava 3769 numa prova de 70."""
    assert vo.faixa_estimada("- [ ] 20 questões de treino\n- [ ] 50 questões") is None


def test_soma_sem_estimativa_nao_e_info():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        mapas = root / "CARGO-X" / "03-MAPAS-MATERIAS"
        mapas.mkdir(parents=True)
        (mapas / "01-lingua.md").write_text("# Mapa\nsem estimativa aqui\n",
                                            encoding="utf-8")
        meta = {"estrutura_prova": {"objetiva": {"total_questoes": 60}}}
        issues = vo.check_soma_questoes(root, meta, 5.0)
        reais = [i for i in issues if not i.startswith("INFO:")]
        assert reais, issues
        assert any("SEM ESTIMATIVA" in i for i in reais), reais


def test_soma_com_faixa_aceita_total_dentro_do_intervalo():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        mapas = root / "CARGO-X" / "03-MAPAS-MATERIAS"
        mapas.mkdir(parents=True)
        (mapas / "01-a.md").write_text("**Estimativa**: 25 a 35 questões\n",
                                       encoding="utf-8")
        (mapas / "02-b.md").write_text("**Estimativa**: 25 a 35 questões\n",
                                       encoding="utf-8")
        meta = {"estrutura_prova": {"objetiva": {"total_questoes": 60}}}
        reais = [i for i in vo.check_soma_questoes(root, meta, 5.0)
                 if not i.startswith("INFO:")]
        assert reais == [], reais


def test_wikilink_para_fora_do_concurso_nao_e_falso_positivo():
    """Os 19 'links quebrados' do SEDES apontavam para PDFs que existem em
    40_RECURSOS/LIVROS/ — fora da pasta do concurso, dentro do vault."""
    with tempfile.TemporaryDirectory() as d:
        vault = Path(d)
        (vault / ".obsidian").mkdir()
        livro = vault / "40_RECURSOS" / "LIVROS"
        livro.mkdir(parents=True)
        (livro / "manual.pdf").write_bytes(b"%PDF-1.4 x")
        root = vault / "30_AREAS" / "CARREIRA" / "CONCURSOS" / "X_2026"
        root.mkdir(parents=True)
        (root / "nota.md").write_text(
            "ver [[40_RECURSOS/LIVROS/manual.pdf]]\n", encoding="utf-8")

        assert len(vo.check_wikilinks(root)) == 1          # sem vault: acusa
        assert vo.check_wikilinks(root, vault) == []       # com vault: resolve
        assert vo.achar_vault_root(root) == vault


def test_mapa_orfao_e_problema_nao_info():
    """Mapa sem matéria no meta é conteúdo programático perdido — foi assim que
    o BB ficou com as 3 matérias do AGENTE-COMERCIAL fora do .meta.json."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        mapas = root / "CARGO-X" / "03-MAPAS-MATERIAS"
        mapas.mkdir(parents=True)
        (mapas / "01-vendas.md").write_text(
            "---\nmateria_id: vendas-e-negociacao\n---\n", encoding="utf-8")
        meta = {"materias": [{"nome": "Língua Portuguesa",
                              "materia_id": "lingua-portuguesa"}]}
        issues = vo.check_cobertura_mapas(root, meta)
        orfao = [i for i in issues if "vendas" in i]
        assert orfao and not orfao[0].startswith("INFO:"), issues


def test_estrutura_exige_mapas_comuns_em_multicargo():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "00-INDICE.md").write_text("x", encoding="utf-8")
        (root / ".meta.json").write_text("{}", encoding="utf-8")
        for p in ("01-EDITAL", "04-MATERIAIS", "05-HISTORICO-CONCURSO", "06-SINERGIA"):
            (root / "_COMUM" / p).mkdir(parents=True)
        (root / "_COMUM" / "04-MATERIAIS" / "00-INDICE.md").write_text("x", encoding="utf-8")
        for c in ("CARGO-A", "CARGO-B"):
            (root / c).mkdir()
        issues = vo.check_structure(root)
        assert any("03-MAPAS-COMUNS" in i for i in issues), issues


# --------------------------------------------------------------------------- #
# diff_editais — reconciliação POR CARGO (item 8)
# --------------------------------------------------------------------------- #
def _meta_multicargo(topicos_servico_social):
    """Espelha o .meta.json real do SEDES: `materias[]` só traz as de um cargo e o
    resto vive em `materias_por_cargo`."""
    return {
        "modo": "oficial",
        "materias": [{"nome": "Língua Portuguesa", "topicos": ["1 Crase.", "2 Regência."]}],
        "materias_por_cargo": {
            "AGENTE-SOCIAL": [
                {"nome": "Língua Portuguesa", "topicos": ["1 Crase.", "2 Regência."]},
                {"nome": "Específicos — Agente", "topicos": ["1 Rede.", "2 PSB."]},
            ],
            "ASSISTENTE-SOCIAL": [
                {"nome": "Língua Portuguesa", "topicos": ["1 Crase.", "2 Regência."]},
                {"nome": "Específicos — Serviço Social", "topicos": topicos_servico_social},
            ],
        },
    }


def test_diff_enxerga_mudanca_em_cargo_que_nao_esta_em_materias():
    """O defeito: removi 3 tópicos da matéria do ASSISTENTE-SOCIAL no SEDES real e o
    diff reportou 0 removidos. Ele lia só `materias[]` — num concurso de 3 cargos,
    mudança em 2 deles passava em silêncio."""
    with tempfile.TemporaryDirectory() as d:
        v1, v2 = Path(d) / "v1.json", Path(d) / "v2.json"
        v1.write_text(json.dumps(_meta_multicargo(["1 Ética.", "2 Pesquisa.", "3 Estado."])),
                      encoding="utf-8")
        v2.write_text(json.dumps(_meta_multicargo(["1 Ética."])), encoding="utf-8")
        r = de.diff_por_cargo(de.carregar_por_cargo(v1), de.carregar_por_cargo(v2))
        assert r["resumo"]["n_removidos"] == 2, r["resumo"]
        assert r["por_cargo"]["ASSISTENTE-SOCIAL"]["resumo"]["n_removidos"] == 2
        assert r["por_cargo"]["AGENTE-SOCIAL"]["resumo"]["n_removidos"] == 0


def test_diff_avisa_cargo_criado_ou_extinto():
    with tempfile.TemporaryDirectory() as d:
        v1, v2 = Path(d) / "v1.json", Path(d) / "v2.json"
        m1 = _meta_multicargo(["1 Ética."])
        m2 = json.loads(json.dumps(m1))
        del m2["materias_por_cargo"]["AGENTE-SOCIAL"]
        m2["materias_por_cargo"]["CUIDADOR-SOCIAL"] = [
            {"nome": "Específicos — Cuidador", "topicos": ["1 Acolhimento."]}]
        v1.write_text(json.dumps(m1), encoding="utf-8")
        v2.write_text(json.dumps(m2), encoding="utf-8")
        r = de.diff_por_cargo(de.carregar_por_cargo(v1), de.carregar_por_cargo(v2))
        assert r["cargos_removidos"] == ["AGENTE-SOCIAL"], r["cargos_removidos"]
        assert r["cargos_novos"] == ["CUIDADOR-SOCIAL"], r["cargos_novos"]


def test_diff_le_cargos_ids_do_schema_novo():
    with tempfile.TemporaryDirectory() as d:
        v = Path(d) / "v.json"
        v.write_text(json.dumps({"materias": [
            {"nome": "LP", "topicos": ["a"], "cargos_ids": ["A", "B"]},
            {"nome": "Esp", "topicos": ["b"], "cargos_ids": ["B"]}]}), encoding="utf-8")
        pc = de.carregar_por_cargo(v)
        assert set(pc) == {"A", "B"}
        assert set(pc["B"]) == {"LP", "Esp"} and set(pc["A"]) == {"LP"}


def test_diff_estrutural_acha_vagas_fora_da_raiz():
    """Descoberto rodando a reconciliação ponta a ponta: mudar
    `cargo.vagas_imediatas` de 133 para 150 no SEDES não produzia mudança nenhuma.
    O diff olhava só a raiz, e o `.meta.json` do SEDES guarda vagas e salário em
    `cargo.*` — justamente o que retificação mexe (B.4)."""
    m1 = {"cargo": {"vagas_imediatas": 133, "remuneracao": 4762.97}}
    m2 = {"cargo": {"vagas_imediatas": 150, "remuneracao": 4762.97}}
    campos = {m["campo"] for m in de.diff_estrutural(m1, m2)}
    assert "Vagas (AC imediatas)" in campos, campos
    assert "Salário" not in campos, campos


def test_diff_estrutural_por_cargo():
    """Retificação pode mexer nas vagas de UM cargo; o número agregado esconde."""
    m1 = {"cargos_multi": [{"sigla": "A", "vagas_total": 10},
                           {"sigla": "B", "vagas_total": 20}]}
    m2 = {"cargos_multi": [{"sigla": "A", "vagas_total": 10},
                           {"sigla": "B", "vagas_total": 35}]}
    campos = {m["campo"] for m in de.diff_estrutural(m1, m2)}
    assert "Vagas totais [B]" in campos, campos
    assert "Vagas totais [A]" not in campos, campos


def test_diff_cabecalho_muda_entre_caso_A_e_B():
    """O B.5 manda ajustar o cabeçalho na retificação; ele era fixo em
    'Previsto (V1) vs Oficial (V2)' em qualquer caso."""
    assert "Previsto" in de.titulo_do_caso({"modo": "previsto"}, {"modo": "oficial"})
    assert "Retificado" in de.titulo_do_caso({"modo": "oficial"}, {"modo": "oficial"})


# --------------------------------------------------------------------------- #
# edital_hash — a regra que não tinha executor
# --------------------------------------------------------------------------- #
def test_edital_hash_e_do_texto_e_reproduzivel():
    assert eh.hash_texto("Art. 1º\nTexto.") == eh.hash_texto("Art. 1º\nTexto.")


def test_edital_hash_ignora_ruido_irrelevante():
    """Hash que muda com CRLF ou espaço no fim de linha acusa retificação onde não
    houve — e o R.0.2 decide reconciliação com base nele."""
    base = "Art. 1º\nTexto da lei."
    assert eh.hash_texto(base) == eh.hash_texto("Art. 1º\r\nTexto da lei.  ")
    assert eh.hash_texto(base) == eh.hash_texto(base + "\n\n\n")


def test_edital_hash_distingue_texto_de_bytes():
    """O SEDES gravou o hash dos BYTES do PDF onde o SKILL manda gravar o do TEXTO.
    São valores diferentes, e confundi-los faz o R.0.2 nunca reconhecer 'idêntico'."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "e.txt"
        # CRLF e linhas em branco no fim: e onde a canonicalizacao faz efeito e o
        # hash do texto deixa de ser o dos bytes. Num PDF a diferenca e sempre
        # grande; aqui basta que exista.
        p.write_bytes("Art. 1º\r\nTexto.  \r\n\r\n".encode("utf-8"))
        r = eh.hashes_do_edital(p)
        assert r["edital_hash"] == eh.hash_texto("Art. 1º\nTexto."), r["edital_hash"]
        assert r["edital_hash"] != eh.hash_bytes(p)


# --------------------------------------------------------------------------- #
# Etapa 9b — títulos por cargo
# --------------------------------------------------------------------------- #
def _vault_titulos(base: Path, meta_extra: dict, com_arquivo: list[str]):
    root = base / "X_2026"
    for c in ("EDAS-SERVICO-SOCIAL", "TDAS-AGENTE-SOCIAL"):
        (root / c).mkdir(parents=True)
        if c in com_arquivo:
            (root / c / "08-TITULOS.md").write_text("# Títulos\n", encoding="utf-8")
    meta = {"estrutura_prova": {"objetiva": {"total_questoes": 60}}}
    meta.update(meta_extra)
    return root, meta


def test_titulos_acusa_cargo_elegivel_sem_arquivo():
    with tempfile.TemporaryDirectory() as d:
        root, meta = _vault_titulos(
            Path(d),
            {"estrutura_prova_por_cargo": {
                "EDAS-SERVICO-SOCIAL": {"titulos": {"presente": True}},
                "TDAS-AGENTE-SOCIAL": {"titulos": {"presente": False}}}},
            com_arquivo=[])
        issues = vo.check_titulos(root, meta)
        assert any("EDAS-SERVICO-SOCIAL" in i and i.startswith("FALTA") for i in issues), issues
        assert not any("TDAS" in i for i in issues), issues


def test_titulos_acusa_meta_incoerente():
    """O caso real do SEDES: o ASSISTENTE-SOCIAL (que é EDAS) tem 08-TITULOS.md e o
    meta grava um único `titulos.presente: false` com a ressalva em prosa."""
    with tempfile.TemporaryDirectory() as d:
        root, meta = _vault_titulos(
            Path(d),
            {"estrutura_prova": {"objetiva": {"total_questoes": 60},
                                 "titulos": {"presente": False,
                                             "obs": "exclusiva para EDAS"}}},
            com_arquivo=["EDAS-SERVICO-SOCIAL"])
        issues = vo.check_titulos(root, meta)
        assert any("META INCOERENTE" in i and "EDAS-SERVICO-SOCIAL" in i
                   for i in issues), issues


def test_titulos_ok_quando_por_cargo_esta_correto():
    with tempfile.TemporaryDirectory() as d:
        root, meta = _vault_titulos(
            Path(d),
            {"estrutura_prova_por_cargo": {
                "EDAS-SERVICO-SOCIAL": {"titulos": {"presente": True}},
                "TDAS-AGENTE-SOCIAL": {"titulos": {"presente": False}}}},
            com_arquivo=["EDAS-SERVICO-SOCIAL"])
        assert vo.check_titulos(root, meta) == []


def test_template_titulos_existe_e_tem_o_que_a_etapa_promete():
    tpl = (ROOT.parent / "assets" / "templates" / "titulos.md.tpl").read_text(
        encoding="utf-8")
    for campo in ("{{QUADRO_ALINEAS}}", "{{MAX_PONTOS}}", "{{REGRAS_ENTREGA}}",
                  "{{CHECKLIST_EXPERIENCIA}}", "tipo: documentacao"):
        assert campo in tpl, campo


def test_log_de_validacao_vai_para_a_subpasta_do_concurso():
    """Item 15: log por concurso. Gravando na raiz de `.logs/`, o vault real acumulou
    43 `validacao-*.json` soltos, sem como saber de qual concurso era cada um."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        (Path(d) / ".logs").mkdir()
        _run_validate(b)
        assert list((Path(d) / ".logs" / "SEDES_2026").glob("validacao-*.json"))
        assert not list((Path(d) / ".logs").glob("validacao-*.json"))


# --------------------------------------------------------------------------- #
# migrar_meta — a correção cirúrgica do .meta.json já gerado
# --------------------------------------------------------------------------- #
def test_limpar_texto_pdf_tira_rodape_do_meio_do_topico():
    """O número da página vem numa linha própria antes do form feed e, ao juntar,
    entra NO MEIO do tópico: 'ambiente Linux (SUSE 34 SLES 15 SP2)'."""
    bruto = "ambiente Linux (SUSE\n\n                    34\n\fSLES 15 SP2) 2 - Edição"
    assert "34" not in mm.limpar_texto_pdf(bruto)
    assert "SUSE" in mm.limpar_texto_pdf(bruto) and "SLES" in mm.limpar_texto_pdf(bruto)


def test_topicos_do_edital_para_no_anexo_seguinte():
    """O último tópico de 'Vendas e Negociação' engolia 'ANEXO IV - CRONOGRAMA',
    porque o cabeçalho do anexo usa travessão e não dois-pontos."""
    texto = ("VENDAS E NEGOCIAÇÃO: 1 - Primeiro topico. 2 - Segundo topico.\n"
             "ANEXO IV - CRONOGRAMA\n outra coisa qualquer\n")
    t = mm.topicos_do_edital(texto, "Vendas e Negociação")
    assert len(t) == 2, t
    assert "ANEXO" not in t[-1], t[-1]


def test_estrutura_por_cargo_sai_de_cargos_multi():
    meta = {"cargos_multi": [
        {"sigla": "TDAS-A", "titulos": False, "discursiva": "redação"},
        {"sigla": "EDAS-B", "titulos": True, "discursiva": "estudo de caso"}]}
    saida, _ = mm.corr_estrutura_por_cargo(meta)
    assert saida["EDAS-B"]["titulos"]["presente"] is True
    assert saida["TDAS-A"]["titulos"]["presente"] is False


def test_estrutura_por_cargo_nao_grava_quando_nao_diverge():
    """Se todos os cargos têm a mesma estrutura, o campo agregado basta."""
    meta = {"cargos_multi": [{"sigla": "A", "titulos": False, "discursiva": "redação"},
                             {"sigla": "B", "titulos": False, "discursiva": "redação"}]}
    assert mm.corr_estrutura_por_cargo(meta)[0] is None


def test_cargos_ids_do_formato_do_sedes_e_do_bb():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "A").mkdir()
        (p / "B").mkdir()
        # SEDES: escopo vem de materias_por_cargo
        meta = {"cargos_multi": [{"sigla": "A"}, {"sigla": "B"}],
                "materias": [{"nome": "Português", "topicos": ["x"]}],
                "materias_por_cargo": {"A": [{"nome": "Português"}],
                                       "B": [{"nome": "Português"}]}}
        saida, _ = mm.corr_cargos_ids(meta, p)
        assert saida[0]["cargos_ids"] == ["A", "B"], saida

        # BB: específica vem de cargos_gerados[].especificos; o resto é de todos
        meta2 = {"cargos_gerados": [{"slug": "A", "especificos": [{"nome": "Vendas"}]},
                                    {"slug": "B", "especificos": [{"nome": "TI"}]}],
                 "materias": [{"nome": "Vendas", "topicos": ["x"]},
                              {"nome": "Português", "topicos": ["y"]}]}
        saida2, pend2 = mm.corr_cargos_ids(meta2, p)
        assert saida2[0]["cargos_ids"] == ["A"], saida2[0]
        assert saida2[1]["cargos_ids"] == ["A", "B"], saida2[1]
        # "Português" só virou básica por NÃO constar como específica de ninguém —
        # inferência por omissão, e o vault não tem mapa que a confirme
        assert any("Português" in x and "omissao" in x for x in pend2), pend2


def test_inferencia_por_omissao_vira_pendencia_quando_o_vault_nao_confirma():
    """Regressão: `elif especificas: cargos = sorted(todos)` gravava a matéria como
    comum a TODOS os cargos só porque ela não aparecia na lista de nenhum.

    É a única atribuição do laço que não vem de campo declarado, e o docstring do
    arquivo promete "nunca escolhe no palpite". O cross-check com o vault existia,
    mas só roda quando há mapa: sem mapa, o palpite atravessava calado.
    """
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        for c in ("A", "B"):
            (p / c).mkdir()
        meta = {"cargos_gerados": [{"slug": "A", "especificos": [{"nome": "Vendas"}]},
                                   {"slug": "B", "especificos": [{"nome": "TI"}]}],
                "materias": [{"nome": "Matemática", "topicos": ["x"]}]}
        saida, pend = mm.corr_cargos_ids(meta, p)
        # a inferência CONTINUA: sem ela a migração não completa
        assert saida[0]["cargos_ids"] == ["A", "B"], saida
        # mas agora é nomeada
        assert len(pend) == 1, pend
        assert "Matemática" in pend[0] and "omissao" in pend[0], pend[0]


def test_inferencia_por_omissao_confirmada_pelo_vault_nao_gera_pendencia():
    """Corroborada pelo mapa em `_COMUM`, a inferência deixa de ser palpite —
    ausente, vazio e desconhecido são coisas diferentes."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        for c in ("A", "B"):
            (p / c).mkdir()
        (p / "_COMUM" / "03-MAPAS-COMUNS").mkdir(parents=True)
        (p / "_COMUM" / "03-MAPAS-COMUNS" / "01-matematica.md").write_text(
            "---\nmateria_id: matematica\n---\n", encoding="utf-8")
        meta = {"cargos_gerados": [{"slug": "A", "especificos": [{"nome": "Vendas"}]},
                                   {"slug": "B", "especificos": [{"nome": "TI"}]}],
                "materias": [{"nome": "Matemática", "materia_id": "matematica",
                              "topicos": ["x"]}]}
        saida, pend = mm.corr_cargos_ids(meta, p)
        assert saida[0]["cargos_ids"] == ["A", "B"], saida
        assert pend == [], pend


def test_comum_significa_mais_de_um_nao_todos():
    """`fundamentos-suas` vale para 2 dos 3 cargos do SEDES e mora em _COMUM — a
    etapa dos mapas manda gravar ali mesmo. Tratar _COMUM como 'todos' dava falso alarme."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        for c in ("A", "B", "C"):
            (p / c).mkdir()
        (p / "_COMUM" / "03-MAPAS-COMUNS").mkdir(parents=True)
        (p / "_COMUM" / "03-MAPAS-COMUNS" / "01-suas.md").write_text(
            "---\nmateria_id: suas\n---\n", encoding="utf-8")
        meta = {"cargos_multi": [{"sigla": "A"}, {"sigla": "B"}, {"sigla": "C"}],
                "materias": [{"nome": "SUAS", "materia_id": "suas", "topicos": ["x"]}],
                "materias_por_cargo": {"A": [{"nome": "SUAS"}], "B": [{"nome": "SUAS"}]}}
        saida, pend = mm.corr_cargos_ids(meta, p)
        assert saida[0]["cargos_ids"] == ["A", "B"], saida
        assert pend == [], pend


def test_materia_nova_recebe_materia_id_do_mapa():
    """Matéria nova sem `materia_id` não se liga ao aprofundamento nem ao site — o
    campo É o vínculo. E derivá-lo do nome seria re-derivar identidade, que é o que
    o ADR proíbe: o mapa já declara a dela."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "AGENTE-COMERCIAL" / "03-MAPAS-MATERIAS").mkdir(parents=True)
        (p / "AGENTE-COMERCIAL" / "03-MAPAS-MATERIAS" / "08-vendas-e-negociacao.md"
         ).write_text("---\nmateria_id: vendas-e-negociacao\n---\n", encoding="utf-8")
        assert mm.materia_id_do_mapa(p, "Vendas e Negociação") == "vendas-e-negociacao"
        assert mm.materia_id_do_mapa(p, "Materia Que Nao Existe") is None


def test_tipo_legado_e_normalizado_para_o_vocabulario_do_schema():
    """`especificos` é vocabulário legado e o schema só conhece três valores; o
    escopo decide entre comum e de cargo."""
    assert mm.normalizar_tipo("especificos", 1) == "especificos_cargo"
    assert mm.normalizar_tipo("especificos", 3) == "especificos_comuns"
    assert mm.normalizar_tipo("gerais", 1) == "gerais"


def test_materia_extraida_sem_mapa_para_conferir_vira_pendencia():
    """Segunda fonte ausente não pode virar silêncio — é a mesma armadilha do check
    que 'passava' porque não encontrava nada."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "_COMUM" / "01-EDITAL").mkdir(parents=True)
        assert mm.topicos_do_mapa(p, "Inexistente") == []



# --------------------------------------------------------------------------- #
# fetch_lei — a lei baixada tem de ser a lei VIGENTE
# --------------------------------------------------------------------------- #
import fetch_lei as fl  # noqa: E402

# Recortes do HTML real do Planalto (Lei 13.709 e Lei 9.613, dez/2026): o
# revogado vem ora em <strike>, ora em <span style="…line-through">, a quebra de
# linha do fonte cai no meio da frase, e a 9.613 abre com <meta> FORA do <head>.
_LEI_HTML = """<html>
<meta name="GENERATOR" content="Microsoft FrontPage 6.0">
<head><title>L9613</title><link rel="stylesheet" href="x.css">
<style>p { margin: 0 }</style></head>
<body>
<p ALIGN="center"><small><font face="Arial"><a name="capitulovi"></a>CAPÍTULO VI</font></small></p>
<p ALIGN="justify" style="text-indent:1cm"><small><font face="Arial">
<a name="art10"></a>Art. 10. As pessoas referidas no art. 9º manterão cadastro
atualizado, nos termos de instruções emanadas das autoridades competentes.</font></small></p>
<p ALIGN="justify" style="text-indent:1cm"><strike><small><font face="Arial">
<a name="art10ii"></a>II - manterão registro de toda transação em moeda nacional
que ultrapassar limite fixado;</font></small></strike></p>
<p ALIGN="justify"><font face="Arial">II - manterão registro de toda transação em
moeda nacional ou estrangeira; <a href="x#art2">(Redação dada pela Lei nº 12.683, de 2012)</a></font></p>
<p align="justify" class="Artigo"><a name="art55a"></a>
 <span style="color: black; text-decoration:line-through">
  Art. 55-A. Fica criada, sem aumento de despesa, a Autoridade Nacional de Proteção
  de Dados - ANPD, órgão da administração pública federal.
  <a href="../Mpv/mpv869.htm#art1">(Incluído pela Medida Provisória nº 869, de 2018)</a>
 </span></p>
<p align="justify" class="Artigo"><span style="color: black">
  Art. 55-A. Fica criada a Agência Nacional de Proteção de Dados (ANPD), autarquia
  de natureza especial. <a href="x">(Redação dada pela Lei nº 15.352, de 2026)</a></span></p>
<p><strike>Art. 13. O procedimento será regulado por decreto.</strike>
 <a href="x">(Revogado pela Lei nº 13.974, de 2020)</a></p>
<p>Art. 16. <strike>O Coaf será composto por servidores públicos.</strike></p>
<p>Art. 16. <a href="x">(Revogado pela Lei nº 13.974, de 2020)</a></p>
<p><strike>Art. 17. Texto antigo um.</p>
<p>Parágrafo único. Texto antigo dois.</strike></p>
<p>Art. 18. Esta Lei entra em vigor na data de sua publicação.</p>
</body></html>"""


def test_fetch_lei_meta_e_link_nao_zeram_a_pagina():
    """`meta` e `link` são elementos vazios; em _SKIP, o contador nunca voltava a
    zero e a Lei 9.613 saía com 0 caracteres (e exit 5, 'a página não é a lei')."""
    txt = fl.html_para_texto(_LEI_HTML)
    assert "Art. 18. Esta Lei entra em vigor" in txt, txt[:200]
    assert "L9613" not in txt and "margin" not in txt     # <title> e <style> seguem fora


def test_fetch_lei_omite_redacao_riscada():
    """A LGPD do vault trazia o Art. 55-A seis vezes — cinco revogadas, sem marca."""
    txt, n = fl.extrair(_LEI_HTML)
    assert txt.count("Art. 55-A") == 1, txt
    assert "Agência Nacional de Proteção de Dados" in txt
    assert "Autoridade Nacional" not in txt and "Medida Provisória nº 869" not in txt
    assert txt.count("II - manterão registro") == 1 and "ou estrangeira" in txt
    assert n == 6, n       # inciso II, 55-A, 13, 16, 17 e o parágrafo único


def test_fetch_lei_riscado_mal_aninhado_continua_riscado():
    """<p><strike>…</p><p>…</strike></p>: o navegador risca os dois parágrafos."""
    txt = fl.html_para_texto(_LEI_HTML)
    assert "Texto antigo um" not in txt and "Texto antigo dois" not in txt
    assert "Art. 18." in txt                # e o risco TERMINA onde a tag fecha


def test_fetch_lei_revogado_guarda_o_rotulo_e_a_nota():
    """Riscado + nota '(Revogado pela…)' fora do risco: sem o rótulo a nota fica
    órfã. E rótulo sem texto ('Art. 16.' sozinho) não é artigo."""
    linhas = fl.html_para_texto(_LEI_HTML).split("\n")
    assert "Art. 13. (Revogado pela Lei nº 13.974, de 2020)" in linhas, linhas
    assert "Art. 16. (Revogado pela Lei nº 13.974, de 2020)" in linhas
    assert "Art. 16." not in linhas


def test_fetch_lei_quebra_do_fonte_nao_parte_o_artigo():
    """Quebra de linha dentro do texto HTML é espaço; virava parágrafo novo e o
    artigo era cortado no meio da frase (e deixava de casar com ART_RE)."""
    linhas = fl.html_para_texto(_LEI_HTML).split("\n")
    art10 = [l for l in linhas if l.startswith("Art. 10.")]
    assert art10 and art10[0].endswith("autoridades competentes."), art10


def test_fetch_lei_manter_revogado_vira_riscado_de_markdown():
    txt, n = fl.extrair(_LEI_HTML, manter_revogado=True)
    assert n == 6
    assert "~~Art. 13. O procedimento será regulado por decreto.~~ (Revogado" in txt, txt
    assert txt.count("Art. 55-A") == 2 and "~~Art. 55-A. Fica criada, sem aumento" in txt
    assert "\x02" not in txt and "\x03" not in txt and "~~~~" not in txt


def test_fetch_lei_markdown_declara_quantos_trechos_sairam():
    """Omitir sem contar seria trocar um silêncio por outro."""
    txt, n = fl.extrair(_LEI_HTML)
    md = fl.texto_para_markdown(txt, "Lei X", "https://exemplo/lei", n)
    assert "trechos_revogados_omitidos: 6" in md
    assert "6 parágrafo(s) com redação revogada foram omitidos" in md
    assert "**Art. 55-A**. Fica criada a Agência" in md


def _rodar_fetch_lei(html_path, out, *extra):
    r = subprocess.run(
        [sys.executable, str(ROOT / "fetch_lei.py"), html_path.as_uri(),
         "--slug", "lei-teste", "--out-dir", str(out), "--formatos", "md", *extra],
        capture_output=True, text=True)
    rel = json.loads(r.stdout) if r.stdout.strip().startswith("{") else None
    return r.returncode, rel, r.stderr


def _html_de_lei_grande(tmp, extra=""):
    corpo = "".join(f"<p>Art. {i}. Dispositivo vigente número {i} desta lei de teste.</p>"
                    for i in range(1, 40))
    f = tmp / "lei.htm"
    f.write_text(f"<html><head><meta charset='utf-8'></head><body>{corpo}{extra}</body></html>",
                 encoding="utf-8")
    return f


def test_fetch_lei_nao_sobrescreve_md_anotado():
    """Rebaixar a lei apagava as anotações feitas no .md, sem backup e com exit 0."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        html = _html_de_lei_grande(tmp)
        out = tmp / "leis"
        rc, rel, _ = _rodar_fetch_lei(html, out)
        assert rc == 0 and "md" in rel["gravados"], rel
        md = out / "lei-teste.md"

        rc, rel, _ = _rodar_fetch_lei(html, out)          # igual à fonte: no-op
        assert rc == 0 and "md" in rel["inalterados"] and not rel["gravados"], rel

        anotado = md.read_text(encoding="utf-8") + "\n> minha anotação\n"
        md.write_text(anotado, encoding="utf-8")
        rc, rel, err = _rodar_fetch_lei(html, out)
        assert rc == 6, (rc, err)
        assert "md" in rel["preservados"] and not rel["gravados"], rel
        assert md.read_text(encoding="utf-8") == anotado


def test_fetch_lei_forcar_faz_backup_e_backup_nao_apaga_backup():
    """O segundo --forcar destruía a única cópia do original."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        html = _html_de_lei_grande(tmp)
        out = tmp / "leis"
        _rodar_fetch_lei(html, out)
        md = out / "lei-teste.md"
        md.write_text(md.read_text(encoding="utf-8") + "\n> anotação 1\n", encoding="utf-8")
        rc, rel, _ = _rodar_fetch_lei(html, out, "--forcar")
        assert rc == 0 and rel["backups"]["md"].endswith("lei-teste.md.bak"), rel
        assert "anotação 1" in (out / "lei-teste.md.bak").read_text(encoding="utf-8")
        assert "anotação" not in md.read_text(encoding="utf-8")

        md.write_text(md.read_text(encoding="utf-8") + "\n> anotação 2\n", encoding="utf-8")
        rc, rel, _ = _rodar_fetch_lei(html, out, "--forcar")
        assert rc == 0 and rel["backups"]["md"].endswith("lei-teste.md.2.bak"), rel
        assert "anotação 1" in (out / "lei-teste.md.bak").read_text(encoding="utf-8")
        assert "anotação 2" in (out / "lei-teste.md.2.bak").read_text(encoding="utf-8")


def test_fetch_lei_norma_toda_riscada_falha_alto():
    """Norma revogada inteira (ou <strike> nunca fechado) não vira .md vazio."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        f = tmp / "lei.htm"
        corpo = "".join(f"<p>Art. {i}. Dispositivo revogado número {i} desta lei.</p>"
                        for i in range(1, 40))
        f.write_text(f"<html><body><strike>{corpo}</strike></body></html>", encoding="utf-8")
        rc, rel, err = _rodar_fetch_lei(f, tmp / "leis")
        assert rc == 5 and "riscados" in err, (rc, err)
        assert not (tmp / "leis" / "lei-teste.md").exists()



def test_fetch_lei_recusa_fonte_em_pdf():
    """As circulares do Bacen são servidas em PDF: os bytes eram decodificados como
    texto e viravam um .md de 230 mil caracteres de lixo, com exit 0."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        f = tmp / "norma.pdf"
        f.write_bytes(b"%PDF-1.7\n" + b"1 0 obj << /Length 9000 >> stream " + b"x" * 9000)
        rc, rel, err = _rodar_fetch_lei(f, tmp / "leis")
        assert rc == 7 and "fetch_pdf.py" in err, (rc, err)
        assert not (tmp / "leis" / "lei-teste.md").exists()



# --------------------------------------------------------------------------- #
# compor_base — concurso inaugural: sem edital anterior, a base é composta
# --------------------------------------------------------------------------- #
import compor_base as cb  # noqa: E402


def _referencia(sigla, ano, materias, banca="Cebraspe", total=120,
                cargos=("ESPECIALISTA",)):
    """Um edital de referência no contrato da Etapa 2 — o que o edital-parser devolve.
    Matéria com 5º elemento é de só aqueles cargos; sem ele, de todos."""
    return {
        "orgao": f"Agência {sigla}", "orgao_sigla": sigla, "ano": ano, "banca": banca,
        "datas_chave": {"prova_data": f"{ano}-04-21"},
        "cargos_validados": [{"nome_completo": f"Especialista {c}", "sigla": c} for c in cargos],
        "estrutura_prova": {"objetiva": {"total_questoes": total},
                            "discursiva": {"presente": True}},
        "materias": [{"nome": m[0], "materia_id": m[1], "tipo": m[2], "subitem_edital": "14.2",
                      "topicos": m[3], "cargos_ids": list(m[4] if len(m) > 4 else cargos)}
                     for m in materias],
    }


_PT = ["1 Compreensão e interpretação de textos de gêneros variados.",
       "2 Domínio da ortografia oficial."]
_REFS = [
    _referencia("ANVISA", 2024, [
        ("Língua Portuguesa", "lingua-portuguesa", "gerais", _PT),
        ("Transparência e Confidencialidade", "transparencia-confidencialidade", "gerais",
         ["1 Lei nº 13.709/2018 (Lei Geral de Proteção de Dados Pessoais)."]),
        ("Gestão de Projetos", "gestao-projetos", "gerais", ["1 Conceitos básicos de projetos."]),
    ]),
    _referencia("ANA", 2024, [
        ("Língua Portuguesa", "lingua-portuguesa", "gerais",
         ["1 Compreensão e interpretação de textos de gêneros variados.",
          "2 Reescrita de frases e parágrafos do texto."]),
        ("Raciocínio Lógico", "raciocinio-logico", "gerais", ["1 Estruturas lógicas."]),
    ]),
    _referencia("ANATEL", 2024, [
        ("Português", "portugues", "gerais", _PT),
        ("Proteção de Dados", "protecao-dados", "especificos_comuns",
         ["1 Lei nº 13.709/2018 (Lei Geral de Proteção de Dados Pessoais) e alterações."]),
    ], total=100),
]


def _compor(tmp, refs=_REFS, *extra, certos=None, equivalencias=None):
    arquivos = []
    for i, r in enumerate(refs):
        f = tmp / f"ref-{i}.json"
        f.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        arquivos.append(str(f))
    cmd = [sys.executable, str(ROOT / "compor_base.py"), "--referencias", *arquivos,
           "--orgao", "Agência Nacional de Proteção de Dados", "--sigla", "ANPD",
           "--ano", "2027", "--banca", "Cebraspe", "--cargo", "Especialista em Regulação",
           "--cargo-sigla", "ESPECIALISTA", *extra]
    for nome, dado in (("--certos", certos), ("--equivalencias", equivalencias)):
        if dado is not None:
            f = tmp / f"{nome.strip('-')}.json"
            f.write_text(json.dumps(dado, ensure_ascii=False), encoding="utf-8")
            cmd += [nome, str(f)]
    return subprocess.run(cmd, capture_output=True, text=True)


def test_fixture_de_referencia_cumpre_o_contrato_da_etapa_2():
    """Fixture que o gerador não produz é teste que se autoconfirma."""
    for r in _REFS:
        assert _validar_parsed(r) == [], _validar_parsed(r)


def test_base_composta_classifica_por_frequencia():
    with tempfile.TemporaryDirectory() as d:
        r = _compor(Path(d))
        assert r.returncode == 0, r.stderr
        b = json.loads(r.stdout)
        por_id = {m["materia_id"]: m for m in b["materias"]}
        # 2 de 3 referências >= limiar 0.5 -> provável
        assert por_id["lingua-portuguesa"]["confianca"] == "provavel"
        assert por_id["lingua-portuguesa"]["frequencia"] == 2 and por_id["lingua-portuguesa"]["de"] == 3
        # 1 de 3 -> especulativo, FORA do plano
        esp = {m["materia_id"] for m in b["materias_especulativas"]}
        assert {"gestao-projetos", "raciocinio-logico", "portugues"} <= esp, esp
        assert "gestao-projetos" not in por_id
        assert b["modo"] == "previsto" and b["base_previsao"] == "composta"
        assert b["datas_chave"] is None


def test_base_composta_topico_so_entra_no_plano_se_repete():
    """Tópico de um edital só não vira conteúdo previsto — é o que o diff vai
    comparar com o edital oficial quando ele sair."""
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d)).stdout)
        lp = next(m for m in b["materias"] if m["materia_id"] == "lingua-portuguesa")
        assert lp["topicos"] == ["1 Compreensão e interpretação de textos de gêneros variados."], lp["topicos"]
        fora = {t["texto"]: t for t in lp["topicos_detalhe"] if t["confianca"] == "especulativo"}
        assert "2 Domínio da ortografia oficial." in fora
        assert fora["2 Domínio da ortografia oficial."]["frequencia"] == 1


def test_base_composta_nao_funde_materia_por_conta_propria():
    """'Português' e 'Língua Portuguesa' são a mesma disciplina — mas decidir isso
    é juízo. O script aponta o par; quem funde é o agente, em --equivalencias."""
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d)).stdout)
        pares = {frozenset((p["a"], p["b"])) for p in b["candidatas_a_equivalencia"]}
        assert frozenset(("lingua-portuguesa", "portugues")) in pares, b["candidatas_a_equivalencia"]

        b = json.loads(_compor(Path(d), equivalencias={
            "lingua-portuguesa": ["portugues"],
            "protecao-dados": ["transparencia-confidencialidade"]}).stdout)
        por_id = {m["materia_id"]: m for m in b["materias"]}
        assert por_id["lingua-portuguesa"]["frequencia"] == 3
        assert "2 Domínio da ortografia oficial." in por_id["lingua-portuguesa"]["topicos"]
        # LGPD citada em 2 de 3, com redações diferentes: um tópico só, provável
        lgpd = por_id["protecao-dados"]
        assert lgpd["frequencia"] == 2 and len(lgpd["topicos"]) == 1, lgpd


def test_base_composta_certo_vem_de_documento_e_passa_por_cima():
    with tempfile.TemporaryDirectory() as d:
        r = _compor(Path(d), certos={
            "fonte": "Lei nº 15.352/2026 e Termo de Referência (13/11/2026)",
            "materias": [
                {"nome": "Proteção de Dados", "materia_id": "protecao-dados",
                 "topicos": ["Lei nº 13.709/2018 (Lei Geral de Proteção de Dados Pessoais)."]},
                {"nome": "Regulação", "topicos": ["Lei nº 13.848/2019 (agências reguladoras)."]}]})
        b = json.loads(r.stdout)
        por_id = {m["materia_id"]: m for m in b["materias"]}
        assert por_id["protecao-dados"]["confianca"] == "certo"     # era especulativa (1 de 3)
        assert por_id["protecao-dados"]["fonte_certa"].startswith("Lei nº 15.352")
        assert por_id["regulacao"]["confianca"] == "certo" and por_id["regulacao"]["frequencia"] == 0
        assert b["materias"][0]["confianca"] == "certo"             # certas primeiro
        assert b["resumo"]["materias_certas"] == 2


def test_base_composta_cumpre_o_contrato_da_etapa_2():
    """A saída tem de passar no validate_parsed: é o que deixa o resto do fluxo
    rodar sem saber que a base é composta."""
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d)).stdout)
        assert _validar_parsed(b) == [], _validar_parsed(b)
        assert all(m["topicos"] for m in b["materias"])


def test_base_composta_estrutura_da_prova_sai_marcada_como_estimativa():
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d)).stdout)
        ep = b["estrutura_prova"]
        assert ep["estimada"] is True and ep["objetiva"]["total_questoes"] == 120
        assert "2 de 3" in ep["base_da_estimativa"]


def test_base_composta_recusa_uma_referencia_so():
    with tempfile.TemporaryDirectory() as d:
        r = _compor(Path(d), _REFS[:1])
        assert r.returncode == 2 and "pelo menos 2" in r.stderr, r.stderr


def test_base_composta_avisa_referencia_de_outra_banca():
    with tempfile.TemporaryDirectory() as d:
        refs = _REFS[:2] + [_referencia("ANS", 2023, [("Língua Portuguesa", "lingua-portuguesa",
                                                       "gerais", _PT)], banca="FGV")]
        b = json.loads(_compor(Path(d), refs).stdout)
        assert any("outra banca" in w and "FGV" in w for w in b["warnings"]), b["warnings"]


def test_base_composta_nao_sobrescreve_base_ajustada():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        out = d / "base.json"
        assert _compor(d, _REFS, "--out", str(out)).returncode == 0
        assert _compor(d, _REFS, "--out", str(out)).returncode == 0      # igual: no-op
        assert not (d / "base.json.bak").exists()
        ajustada = out.read_text(encoding="utf-8").replace("Agência Nacional", "AGÊNCIA NACIONAL")
        out.write_text(ajustada, encoding="utf-8")
        r = _compor(d, _REFS, "--out", str(out))
        assert r.returncode == 6 and out.read_text(encoding="utf-8") == ajustada
        assert json.loads(r.stdout)["preservado"] == str(out)
        assert _compor(d, _REFS, "--out", str(out), "--forcar").returncode == 0
        assert (d / "base.json.bak").read_text(encoding="utf-8") == ajustada



def test_base_composta_uma_referencia_so_nunca_e_provavel():
    """Com 2 editais e limiar 0,5, a fração sozinha dava 'provável' para tudo o que
    UM deles trazia. No primeiro ensaio real (ANVISA + ANA, para a ANPD) foram 65
    matérias no plano de estudo, entre elas Farmacologia e Hidrologia."""
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d), _REFS[:2]).stdout)
        no_plano = {m["materia_id"] for m in b["materias"]}
        assert no_plano == {"lingua-portuguesa"}, no_plano
        fora = {m["materia_id"] for m in b["materias_especulativas"]}
        assert {"gestao-projetos", "raciocinio-logico", "transparencia-confidencialidade"} <= fora
        # e o tópico que só um dos dois traz também fica fora
        lp = b["materias"][0]
        assert lp["topicos"] == ["1 Compreensão e interpretação de textos de gêneros variados."]


def test_base_composta_mesma_banca_escrita_de_dois_jeitos_nao_e_outra_banca():
    with tempfile.TemporaryDirectory() as d:
        longa = "Cebraspe (Centro Brasileiro de Pesquisa em Avaliação e Seleção e de Promoção de Eventos)"
        refs = [_REFS[0], dict(_REFS[1], banca=longa), _REFS[2]]
        b = json.loads(_compor(Path(d), refs).stdout)
        assert not any("outra banca" in w for w in b["warnings"]), b["warnings"]
    assert cb.mesma_banca("Instituto Quadrix", "Quadrix")
    assert not cb.mesma_banca("Cebraspe", "FGV")


def test_base_composta_candidata_a_equivalencia_e_so_entre_editais_diferentes():
    """A comparação de nomes letra a letra propunha 'Hidrologia ~ Toxicologia' e
    'Língua Portuguesa ~ Língua Inglesa'. Duas matérias do MESMO edital são distintas
    por desenho dele; e parecença é por palavra inteira, no nome ou no conteúdo."""
    seg = ["1 Segurança da informação: confidencialidade, integridade e disponibilidade.",
           "2 Banco de dados relacionais e linguagem SQL."]
    refs = [
        _referencia("ANVISA", 2024, [
            ("Língua Portuguesa", "lingua-portuguesa", "gerais", _PT),
            ("Língua Inglesa", "lingua-inglesa", "gerais", ["1 Compreensão de textos em língua inglesa."]),
            ("Toxicologia", "toxicologia", "especificos_cargo", ["1 Toxicocinética e toxicodinâmica."]),
            ("Informática", "informatica", "gerais", seg)]),
        _referencia("ANA", 2024, [
            ("Língua Portuguesa", "lingua-portuguesa", "gerais", _PT),
            ("Hidrologia", "hidrologia", "especificos_cargo", ["1 Ciclo hidrológico e balanço hídrico."]),
            ("Noções de Tecnologia da Informação", "nocoes-tecnologia-informacao", "gerais",
             ["1 Segurança da informação: confidencialidade, integridade e disponibilidade.",
              "2 Noções de banco de dados relacionais e de linguagem SQL."])]),
    ]
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d), refs).stdout)
        pares = {frozenset((p["a"], p["b"])): p for p in b["candidatas_a_equivalencia"]}
        assert frozenset(("lingua-portuguesa", "lingua-inglesa")) not in pares    # mesmo edital
        assert frozenset(("hidrologia", "toxicologia")) not in pares              # nada em comum
        ti = pares.get(frozenset(("informatica", "nocoes-tecnologia-informacao")))
        assert ti and ti["motivo"] == "conteudo", b["candidatas_a_equivalencia"]



def test_base_composta_materia_so_de_uma_especialidade_nao_e_provavel():
    """'Microeconomia' aparece em 3 de 4 editais de agência — sempre no cargo de
    Economia. Num concurso cujas especialidades ainda não saíram, ela não vai para o
    plano de todo mundo: fica fora, marcada como dependente de especialidade."""
    micro = ["1 Teoria do consumidor.", "2 Estruturas de mercado."]
    dois = ("ESPECIALISTA-GERAL", "ESPECIALISTA-ECONOMIA")
    refs = [
        _referencia("ANA", 2024, [
            ("Língua Portuguesa", "lingua-portuguesa", "gerais", _PT),
            ("Microeconomia", "microeconomia", "especificos_cargo", micro, ["ESPECIALISTA-ECONOMIA"]),
        ], cargos=dois),
        _referencia("ANTT", 2023, [
            ("Língua Portuguesa", "lingua-portuguesa", "gerais", _PT),
            ("Microeconomia", "microeconomia", "especificos_cargo", micro, ["ESPECIALISTA-ECONOMIA"]),
        ], cargos=dois),
    ]
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d), refs).stdout)
        assert {m["materia_id"] for m in b["materias"]} == {"lingua-portuguesa"}
        mi = next(m for m in b["materias_especulativas"] if m["materia_id"] == "microeconomia")
        assert mi["depende_de_especialidade"] is True
        assert mi["frequencia"] == 2 and mi["frequencia_comum"] == 0, mi
        assert b["resumo"]["das_quais_dependem_de_especialidade"] == 1
        assert _validar_parsed(b) == []

        # a MESMA matéria, cobrada de todos os cargos nos dois editais, é provável
        for r in refs:
            r["materias"][1]["cargos_ids"] = list(dois)
        b = json.loads(_compor(Path(d), refs).stdout)
        assert "microeconomia" in {m["materia_id"] for m in b["materias"]}


def test_base_composta_materia_certa_fica_com_o_nome_do_documento_oficial():
    """Na composição real da ANPD, a matéria certa "Proteção de dados pessoais" saiu
    chamada "Transparência e Confidencialidade": ao fundi-la (por equivalência) com a
    disciplina da ANVISA onde a LGPD é cobrada, valia o nome da referência. O nome e a
    redação do tópico de quem tem documento oficial por trás passam por cima."""
    with tempfile.TemporaryDirectory() as d:
        topico = "Lei nº 13.709/2018 (Lei Geral de Proteção de Dados Pessoais – LGPD)."
        r = _compor(Path(d), certos={
            "fonte": "Lei nº 15.352/2026",
            "materias": [{"nome": "Proteção de dados pessoais",
                          "materia_id": "protecao-dados-pessoais", "topicos": [topico]}]},
            equivalencias={"protecao-dados-pessoais": ["transparencia-confidencialidade",
                                                       "protecao-dados"]})
        m = next(x for x in json.loads(r.stdout)["materias"]
                 if x["materia_id"] == "protecao-dados-pessoais")
        assert m["nome"] == "Proteção de dados pessoais", m["nome"]
        assert "Transparência e Confidencialidade" in m["nomes_nas_referencias"]  # não some
        certos = [t for t in m["topicos_detalhe"] if t["confianca"] == "certo"]
        assert [t["texto"] for t in certos] == [topico], certos
        assert certos[0]["frequencia"] == 2          # fundiu com o das duas referências
        assert certos[0]["texto_nas_referencias"].startswith("1 Lei nº 13.709")


def test_base_composta_equivalencia_usa_o_nome_de_quem_da_o_id():
    """Quem escreve `{"direito-administrativo": ["nocoes-..."]}` escolheu o nome junto
    com o id. Valia o nome mais frequente — "Noções de…", na composição da ANPD."""
    adm = ["1 Ato administrativo.", "2 Agentes públicos."]
    nocoes = ("Noções de Direito Administrativo", "nocoes-direito-administrativo", "gerais", adm)
    refs = [_referencia("ANAC", 2024, [nocoes]), _referencia("ANA", 2024, [nocoes]),
            _referencia("ANTT", 2023, [("Direito Administrativo", "direito-administrativo",
                                        "gerais", adm)])]
    with tempfile.TemporaryDirectory() as d:
        b = json.loads(_compor(Path(d), refs, equivalencias={
            "direito-administrativo": ["nocoes-direito-administrativo"]}).stdout)
        m = next(x for x in b["materias"] if x["materia_id"] == "direito-administrativo")
        assert m["nome"] == "Direito Administrativo", m["nome"]
        assert m["frequencia"] == 3


def test_template_do_dossie_tem_os_tres_niveis_e_o_gatilho():
    tpl = (ROOT.parent / "assets" / "templates" / "dossie-base-composta.md.tpl").read_text(
        encoding="utf-8")
    for campo in ("{{TABELA_FATOS_OFICIAIS}}", "{{TABELA_CERTO}}", "{{TABELA_PROVAVEL}}",
                  "{{TABELA_ESPECULATIVO}}", "{{TABELA_POR_ESPECIALIDADE}}",
                  "{{TABELA_REFERENCIAS}}", "{{O_QUE_NAO_SE_SABE}}",
                  "--reconciliar"):
        assert campo in tpl, campo



# --------------------------------------------------------------------------- #
# fetch_pdf — só grava o que é PDF, e nunca destrói o que já estava no destino
# --------------------------------------------------------------------------- #
def _pdf(marca: bytes = b"A") -> bytes:
    return b"%PDF-1.4\n" + marca * 300 + b"\n%%EOF\n"


_PAGINA_DE_ERRO = ("<!DOCTYPE html><html><head><title>Arquivo não encontrado</title></head>"
                   "<body><h1>404</h1><p>O arquivo solicitado não existe.</p>"
                   + "<p>volte à página inicial</p>" * 10 + "</body></html>").encode("utf-8")


def _fetch_pdf(d: Path, conteudo: bytes, out: Path, *extra):
    """Roda o CLI contra um arquivo local (file://) — sem rede."""
    fonte = d / "fonte.bin"
    fonte.write_bytes(conteudo)
    r = subprocess.run([sys.executable, str(ROOT / "fetch_pdf.py"), fonte.as_uri(),
                        "--out", str(out), "--retries", "1", *extra],
                       capture_output=True, text=True)
    try:
        saida = json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        saida = {}
    return r.returncode, saida, r.stderr


def test_fetch_pdf_pagina_de_erro_nao_vira_pdf():
    """O 'arquivo não encontrado' em HTML, devolvido com status 200, era gravado
    como .pdf com saída 0: a validação só rodava com --require-pdf."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        out = d / "edital-2019.pdf"
        rc, saida, err = _fetch_pdf(d, _PAGINA_DE_ERRO, out)
        assert rc == 2, (rc, err)
        assert not out.exists(), "a página de erro foi gravada como .pdf"
        assert saida.get("erro") == "nao_e_pdf" and saida.get("gravado") is None, saida
        assert not list(d.glob("*.parcial"))


def test_fetch_pdf_resposta_invalida_nao_apaga_o_pdf_que_ja_existia():
    """A resposta era escrita direto no destino e, não sendo PDF, o destino era
    apagado — junto com o PDF válido que estava lá antes."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        out = d / "prova.pdf"
        out.write_bytes(_pdf(b"A"))
        rc, _, err = _fetch_pdf(d, _PAGINA_DE_ERRO, out, "--require-pdf")
        assert rc == 2, (rc, err)
        assert out.exists() and out.read_bytes() == _pdf(b"A"), \
            "o PDF válido que já existia foi destruído por um download ruim"


def test_fetch_pdf_nao_sobrescreve_pdf_diferente_sem_forcar():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        out = d / "prova.pdf"
        out.write_bytes(_pdf(b"A"))
        rc, saida, _ = _fetch_pdf(d, _pdf(b"B"), out)
        assert rc == 6 and out.read_bytes() == _pdf(b"A"), rc
        assert saida["preservado"] == str(out) and saida["gravado"] is None, saida

        rc, saida, _ = _fetch_pdf(d, _pdf(b"B"), out, "--forcar")
        assert rc == 0 and out.read_bytes() == _pdf(b"B")
        assert Path(saida["backup"]).read_bytes() == _pdf(b"A")
        # backup nunca apaga backup: o segundo --forcar não destrói o original
        rc, saida, _ = _fetch_pdf(d, _pdf(b"C"), out, "--forcar")
        assert rc == 0 and saida["backup"].endswith(".2.bak"), saida
        assert (d / "prova.pdf.bak").read_bytes() == _pdf(b"A")
        assert (d / "prova.pdf.2.bak").read_bytes() == _pdf(b"B")


def test_fetch_pdf_mesmo_arquivo_e_noop():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        out = d / "prova.pdf"
        assert _fetch_pdf(d, _pdf(), out)[0] == 0 and out.read_bytes() == _pdf()
        rc, saida, _ = _fetch_pdf(d, _pdf(), out)
        assert rc == 0 and saida["inalterado"] is True and saida["backup"] is None, saida
        assert not list(d.glob("*.bak"))


def test_fetch_pdf_substitui_lixo_antigo_guardando_backup():
    """O .pdf que a versão antiga gravou com HTML dentro não é trabalho do usuário:
    é substituído sem --forcar — e mesmo assim vai para o backup."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        out = d / "edital.pdf"
        out.write_bytes(_PAGINA_DE_ERRO)
        rc, saida, err = _fetch_pdf(d, _pdf(), out)
        assert rc == 0, (rc, err)
        assert out.read_bytes() == _pdf() and saida["substituiu_invalido"] is True
        assert Path(saida["backup"]).read_bytes() == _PAGINA_DE_ERRO


def test_fetch_pdf_avisa_download_truncado():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        rc, saida, _ = _fetch_pdf(d, b"%PDF-1.4\n" + b"A" * 300, d / "x.pdf")
        assert rc == 0 and "truncado" in saida.get("aviso", ""), saida
        rc, saida, _ = _fetch_pdf(d, _pdf(), d / "y.pdf")
        assert rc == 0 and "aviso" not in saida, saida


def test_fetch_pdf_url_inexistente_sai_1_sem_gravar():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        r = subprocess.run([sys.executable, str(ROOT / "fetch_pdf.py"),
                            (d / "nao-existe.pdf").as_uri(), "--out", str(d / "x.pdf"),
                            "--retries", "1"], capture_output=True, text=True)
        assert r.returncode == 1, (r.returncode, r.stderr)
        assert not (d / "x.pdf").exists()


# --------------------------------------------------------------------------- #
# diff_editais — PREVISTO x OFICIAL: cargo provisório e visão por matéria
# --------------------------------------------------------------------------- #
_TI = ["1 Segurança da informação e criptografia de dados.",
       "2 Bancos de dados relacionais e linguagem SQL."]
_DA = ["1 Ato administrativo: conceito, requisitos e atributos.",
       "2 Controle da administração pública pelos tribunais de contas."]
_REFS_DIFF = [
    _referencia(sigla, ano, [
        ("Língua Portuguesa", "lingua-portuguesa", "gerais", _PT),
        ("Tecnologia da Informação", "tecnologia-informacao", "gerais", _TI),
        ("Direito Administrativo", "direito-administrativo", "gerais", _DA),
    ]) for sigla, ano in (("ANVISA", 2024), ("ANA", 2024))
]
_CERTOS_DIFF = {"fonte": "Termo de Referência da contratação da banca", "materias": [
    {"nome": "Proteção de Dados Pessoais", "fonte": "Lei nº 15.352/2026",
     "topicos": ["Lei nº 13.709/2018 (Lei Geral de Proteção de Dados Pessoais) e alterações.",
                 "Lei nº 15.352/2026 (Agência Nacional de Proteção de Dados)."]}]}
_AREAS = ("ESPECIALISTA-AREA-1", "ESPECIALISTA-AREA-2")
# O edital "oficial": o cargo provisório ESPECIALISTA virou duas áreas; TI chama-se
# Informática; um tópico de Direito Administrativo foi parar em Controle Externo; a
# LGPD só cai na área 1; a prova tem 150 questões e mudou de data.
_OFICIAL = _referencia("ANPD", 2027, [
    ("Língua Portuguesa", "lingua-portuguesa", "gerais",
     ["1 Compreensão e interpretação de textos de gêneros variados.",
      "2 Domínio da ortografia oficial e acentuação gráfica.",
      "3 Reescrita de frases e parágrafos do texto."]),
    ("Informática", "informatica", "gerais",
     ["1 Segurança da informação e criptografia de dados.",
      "2 Bancos de dados relacionais e linguagem SQL.", "3 Computação em nuvem."]),
    ("Proteção de Dados Pessoais (LGPD)", "protecao-dados-pessoais", "especificos_cargo",
     ["1 Lei nº 13.709/2018 (Lei Geral de Proteção de Dados Pessoais) e alterações."],
     ("ESPECIALISTA-AREA-1",)),
    ("Controle Externo", "controle-externo", "especificos_cargo",
     ["1 Controle da administração pública pelos tribunais de contas.",
      "2 Lei Orgânica do Tribunal de Contas da União."], ("ESPECIALISTA-AREA-2",)),
], total=150, cargos=_AREAS)
_OFICIAL["datas_chave"] = {"publicacao_edital": "2026-12-18", "prova_data": "2027-05-02"}
_EQUIV = {"tecnologia-informacao": ["informatica"]}


def _previsto_e_oficial(tmp: Path, oficial=_OFICIAL):
    """V1 = o que o `compor_base.py` REALMENTE escreve (fixture inventado é teste que
    se autoconfirma), mais `datas_previstas` — campo que só o `.meta.json` real da
    ANPD_2027_PREVISTO tem e cujo gerador ainda não está no repositório; a forma
    (chaves `edital`, `prova_objetiva_e_discursivas`, …) foi copiada de lá."""
    r = _compor(tmp, _REFS_DIFF, certos=_CERTOS_DIFF)
    assert r.returncode == 0, r.stderr
    base = json.loads(r.stdout)
    base["datas_previstas"] = {"preliminar": True, "fonte": "Termo de Referência",
                               "edital": "2026-12-18",
                               "prova_objetiva_e_discursivas": "2027-04-18",
                               "homologacao": "2027-11-14"}
    v1, v2 = tmp / "v1.json", tmp / "v2.json"
    v1.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    v2.write_text(json.dumps(oficial, ensure_ascii=False), encoding="utf-8")
    return v1, v2, base


def _diff_cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "diff_editais.py"), *map(str, args)],
                          capture_output=True, text=True)


def _materia(pv, materia_id):
    return next(m for m in pv["materias"] if m["materia_id"] == materia_id)


def test_fixture_do_diff_previsto_espelha_o_gerador():
    assert _validar_parsed(_OFICIAL) == [], _validar_parsed(_OFICIAL)
    with tempfile.TemporaryDirectory() as d:
        _, _, base = _previsto_e_oficial(Path(d))
        assert base["modo"] == "previsto" and base["estrutura_prova"]["estimada"] is True
        conf = {m["materia_id"]: m["confianca"] for m in base["materias"]}
        assert conf == {"protecao-dados-pessoais": "certo", "lingua-portuguesa": "provavel",
                        "tecnologia-informacao": "provavel",
                        "direito-administrativo": "provavel"}, conf
        assert {c for m in base["materias"] for c in m["cargos_ids"]} == {"ESPECIALISTA"}


def test_diff_cargo_provisorio_nao_vira_tudo_removido():
    """O defeito, medido no vault: o previsto da ANPD (cargo provisório ESPECIALISTA,
    74 tópicos) contra o edital da ANVISA 2024 (ESPECIALISTA-AREA-1..4) dava
    0 mantidos / 74 removidos / 973 novos e "CARGO REMOVIDO: ESPECIALISTA". O diff só
    casava cargo de mesmo nome; no dia do edital, mandaria descartar todo o previsto."""
    with tempfile.TemporaryDirectory() as d:
        v1, v2, _ = _previsto_e_oficial(Path(d))
        r = _diff_cli("--v1", v1, "--v2", v2, "--json")
        assert r.returncode == 0, r.stderr
        j = json.loads(r.stdout)
        assert j["cargos_removidos"] == [] and j["cargos_novos"] == [], (
            j["cargos_removidos"], j["cargos_novos"])
        assert j["mapa_cargos"] == {"mapa": {"ESPECIALISTA": list(_AREAS)},
                                    "origem": "automatico"}, j["mapa_cargos"]
        for area in _AREAS:
            pc = j["por_cargo"][area]
            assert pc["comparado_com"] == "ESPECIALISTA"
            assert pc["resumo"]["n_mantidos"] >= 3, (area, pc["resumo"])
        assert "ESPECIALISTA" not in j["por_cargo"]


def test_diff_soma_de_cargos_alternativos_e_avisada():
    """Um cargo previsto contra N do edital: somar os N diffs conta cada tópico
    previsto N vezes. O JSON avisa e o texto não imprime a soma."""
    with tempfile.TemporaryDirectory() as d:
        v1, v2, _ = _previsto_e_oficial(Path(d))
        j = json.loads(_diff_cli("--v1", v1, "--v2", v2, "--json").stdout)
        assert j["resumo"]["cargos_alternativos"] == 2, j["resumo"]
        txt = _diff_cli("--v1", v1, "--v2", v2).stdout
        assert "nao se somam" in txt and "🟢 Mantidos:" not in txt, txt[:600]
        assert "comparado com: ESPECIALISTA-AREA-1, ESPECIALISTA-AREA-2" in txt, txt[:400]


def test_diff_mapa_de_cargos_automatico_so_com_um_cargo_previsto():
    """Com dois cargos previstos sem par, quem virou quem é juízo: nada de adivinhar."""
    pc2 = {"X": {"M": ["a"]}, "Y": {"M": ["a"]}}
    um = de.resolver_mapa_cargos({"PROV": {"M": ["a"]}}, pc2, True)
    assert um == {"mapa": {"PROV": ["X", "Y"]}, "origem": "automatico", "erros": []}, um
    dois = de.resolver_mapa_cargos({"P1": {"M": ["a"]}, "P2": {"M": ["a"]}}, pc2, True)
    assert dois["mapa"] == {} and dois["origem"] is None, dois
    # retificação (V1 oficial) nunca mapeia sozinha: cargo que some é cargo extinto
    oficial = de.resolver_mapa_cargos({"PROV": {"M": ["a"]}}, pc2, False)
    assert oficial["mapa"] == {}, oficial
    r = de.diff_por_cargo({"P1": {"M": ["a"]}, "P2": {"M": ["a"]}}, pc2)
    assert r["cargos_removidos"] == ["P1", "P2"] and r["cargos_novos"] == ["X", "Y"], r


def test_diff_mapa_de_cargos_informado():
    """Cargo renomeado entre o previsto e o edital (ESCRITURARIO -> AGENTE-COMERCIAL):
    só o usuário sabe. O que ele não mapeou continua sendo cargo novo."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        v1, v2 = d / "v1.json", d / "v2.json"
        v1.write_text(json.dumps({"modo": "previsto", "materias": [
            {"nome": "LP", "topicos": ["1 Crase."], "cargos_ids": ["ESCRITURARIO", "OUTRO"]}]}),
            encoding="utf-8")
        v2.write_text(json.dumps({"modo": "oficial", "materias": [
            {"nome": "LP", "topicos": ["1 Crase."],
             "cargos_ids": ["AGENTE-COMERCIAL", "AGENTE-TECNOLOGIA", "OUTRO"]}]}),
            encoding="utf-8")
        r = _diff_cli("--v1", v1, "--v2", v2, "--json",
                      "--mapa-cargos", "ESCRITURARIO=AGENTE-COMERCIAL")
        assert r.returncode == 0, r.stderr
        j = json.loads(r.stdout)
        assert j["mapa_cargos"]["origem"] == "informado"
        assert j["cargos_removidos"] == [] and j["cargos_novos"] == ["AGENTE-TECNOLOGIA"], j
        assert j["por_cargo"]["AGENTE-COMERCIAL"]["resumo"]["n_mantidos"] == 1
        assert "cargos_alternativos" not in j["resumo"]
        # mapa que não fecha com os metas é erro, não comparação silenciosa com nada
        for ruim in ("NAO-EXISTE=AGENTE-COMERCIAL", "ESCRITURARIO=NAO-EXISTE", "ESCRITURARIO"):
            r = _diff_cli("--v1", v1, "--v2", v2, "--json", "--mapa-cargos", ruim)
            assert r.returncode == 2 and "ERRO" in r.stderr and not r.stdout.strip(), (ruim, r)
        r = _diff_cli("--v1", v1, "--v2", v2, "--json", "--mapa-cargos",
                      "ESCRITURARIO=AGENTE-COMERCIAL", "--mapa-cargos", "OUTRO=AGENTE-COMERCIAL")
        assert r.returncode == 2 and "dois cargos" in r.stderr, r.stderr


def test_diff_previsto_materia_a_materia():
    """A pergunta do dia do edital — "o que eu previ se confirmou?" — respondida por
    matéria e por nível de confiança, com cada tópico previsto contado uma vez."""
    with tempfile.TemporaryDirectory() as d:
        v1, v2, _ = _previsto_e_oficial(Path(d))
        j = de.comparar(v1, v2, equivalencias=None)
        pv = j["previsto"]
        # sem equivalência declarada, TI x Informática NÃO é fundida: vira par suspeito
        assert _materia(pv, "tecnologia-informacao")["confirmada"] is False
        pares = {(c["a"], c["b"]) for c in pv["candidatas_a_equivalencia"]}
        assert ("tecnologia-informacao", "informatica") in pares, pares

        eq = Path(d) / "eq.json"
        eq.write_text(json.dumps(_EQUIV), encoding="utf-8")
        pv = de.comparar(v1, v2, equivalencias=eq)["previsto"]
        r = pv["resumo"]
        assert r["por_confianca"]["certo"]["confirmadas"] == 1
        assert (r["por_confianca"]["provavel"]["materias"],
                r["por_confianca"]["provavel"]["confirmadas"]) == (3, 2), r
        assert r["n_topicos"] == 8 == (r["n_mantidos"] + r["n_alterados"] + r["n_movidos"]
                                      + r["n_nao_confirmados"]), r

        lp = _materia(pv, "lingua-portuguesa")
        assert lp["em_todos_os_cargos"] and lp["resumo"]["n_mantidos"] == 1
        assert lp["resumo"]["n_alterados"] == 1 and lp["resumo"]["n_novos"] == 1, lp["resumo"]

        ti = _materia(pv, "tecnologia-informacao")
        assert ti["confirmada"] and ti["casou_com"][0]["via"] == "equivalencia"
        assert ti["resumo"]["n_mantidos"] == 2 and ti["resumo"]["n_novos"] == 1, ti["resumo"]

        # a LGPD só cai na área 1: confirmada, mas não em todos os cargos
        pd = _materia(pv, "protecao-dados-pessoais")
        assert pd["confirmada"] and pd["cargos"] == ["ESPECIALISTA-AREA-1"]
        assert pd["em_todos_os_cargos"] is False
        assert pd["nao_confirmados"] == ["Lei nº 15.352/2026 (Agência Nacional de Proteção de Dados)."]

        # Direito Administrativo saiu, mas um tópico dele foi para OUTRA matéria:
        # não é para parar de estudar
        da = _materia(pv, "direito-administrativo")
        assert da["confirmada"] is False
        assert [x["para_materia"] for x in da["movidos"]] == ["Controle Externo"], da["movidos"]
        assert da["movidos"][0]["cargos"] == ["ESPECIALISTA-AREA-2"]
        assert da["nao_confirmados"] == [_DA[0]], da["nao_confirmados"]

        novas = {m["materia_id"] for m in pv["materias_novas"]}
        assert novas == {"controle-externo"}, novas


def test_diff_previsto_topico_generico_nao_e_dado_como_movido():
    """No ensaio com o edital da ANVISA, "3.2.1 Conceito." (Direito Administrativo,
    previsto) "reapareceu" em "3.1 Conceito." de Boas Práticas de Fabricação. Fora da
    matéria não há contexto: título de uma palavra não prova nada."""
    m1 = [{"nome": "Direito Administrativo", "materia_id": "direito-administrativo",
           "topicos": ["3.2.1 Conceito.", "4 Poderes administrativos e abuso de poder."],
           "cargos": ["A"], "confianca": "provavel", "tipo": None}]
    m2 = [{"nome": "Boas Práticas de Fabricação", "materia_id": "bpf", "cargos": ["A"],
           "topicos": ["3.1 Conceito.", "7 Poderes administrativos e abuso de poder."],
           "confianca": None, "tipo": None}]
    m = de.diff_previsto(m1, m2)["materias"][0]
    assert m["nao_confirmados"] == ["3.2.1 Conceito."], m
    assert [x["topico"] for x in m["movidos"]] == ["4 Poderes administrativos e abuso de poder."]


def test_diff_previsto_filtro_de_cargo():
    with tempfile.TemporaryDirectory() as d:
        v1, v2, _ = _previsto_e_oficial(Path(d))
        pv = de.comparar(v1, v2, cargo="ESPECIALISTA-AREA-2")["previsto"]
        assert _materia(pv, "protecao-dados-pessoais")["confirmada"] is False
        assert _materia(pv, "lingua-portuguesa")["cargos"] == ["ESPECIALISTA-AREA-2"]
        pv = de.comparar(v1, v2, cargo="ESPECIALISTA-AREA-1")["previsto"]
        assert _materia(pv, "protecao-dados-pessoais")["em_todos_os_cargos"] is True
        assert _materia(pv, "direito-administrativo")["movidos"] == []


def test_diff_equivalencias_da_pasta_da_v1_sao_usadas_e_ditas():
    """O juízo já feito ao compor a base ("Informática" = TI) vale ao conferir o
    previsto — e o resultado diz qual arquivo usou. Com dois, não escolhe."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        v1, v2, base = _previsto_e_oficial(d)
        pasta = d / "ANPD_2027_PREVISTO"
        (pasta / "_COMUM" / "01-EDITAL").mkdir(parents=True)
        (pasta / ".meta.json").write_text(json.dumps(base), encoding="utf-8")
        (pasta / "_COMUM" / "01-EDITAL" / "equivalencias.json").write_text(
            json.dumps(_EQUIV), encoding="utf-8")
        pv = de.comparar(pasta, v2)["previsto"]
        assert pv["equivalencias"]["origem"] == "automatico"
        assert pv["equivalencias"]["arquivo"].endswith("_COMUM/01-EDITAL/equivalencias.json")
        assert _materia(pv, "tecnologia-informacao")["confirmada"] is True

        (pasta / "OUTRO-CARGO" / "01-EDITAL").mkdir(parents=True)
        (pasta / "OUTRO-CARGO" / "01-EDITAL" / "equivalencias.json").write_text("{}", encoding="utf-8")
        pv = de.comparar(pasta, v2)["previsto"]
        assert pv["equivalencias"]["arquivo"] is None and "mais de um" in pv["equivalencias"]["aviso"]
        assert _materia(pv, "tecnologia-informacao")["confirmada"] is False


def test_diff_estimativas_do_previsto():
    """Total de questões e datas do previsto são ESTIMATIVA. Divergir do edital não é
    "mudança estrutural", e acertar também é informação — antes não aparecia."""
    with tempfile.TemporaryDirectory() as d:
        v1, v2, _ = _previsto_e_oficial(Path(d))
        j = de.comparar(v1, v2)
        est = {e["campo"]: e for e in j["previsto"]["estimativas"]}
        assert est["Total de questões"]["confirmada"] is False
        assert (est["Total de questões"]["previsto"], est["Total de questões"]["oficial"]) == (120, 150)
        assert est["Tem discursiva?"]["confirmada"] is True
        assert est["Data: publicação do edital"]["confirmada"] is True
        assert est["Data: prova"]["confirmada"] is False
        assert est["Data: prova"]["diferenca_dias"] == 14
        # data que o edital parseado não traz: nada se afirma
        assert est["Data: homologacao"]["confirmada"] is None
        tq = next(e for e in j["estrutural"] if e["campo"] == "Total de questões")
        assert tq.get("estimativa") is True, tq
        txt = _diff_cli("--v1", v1, "--v2", v2).stdout
        assert "era estimativa do previsto" in txt and "(+14 dias)" in txt, txt[-900:]
        assert "Certas: 1 de 1 confirmadas" in txt, txt[:900]


def test_diff_retificacao_nao_ganha_secao_de_previsto():
    """CASO B (oficial -> retificado) segue como era: sem mapa automático de cargos e
    sem a visão por matéria do previsto."""
    with tempfile.TemporaryDirectory() as d:
        v1, v2 = Path(d) / "v1.json", Path(d) / "v2.json"
        v1.write_text(json.dumps(_meta_multicargo(["1 Ética.", "2 Pesquisa."])), encoding="utf-8")
        v2.write_text(json.dumps(_meta_multicargo(["1 Ética."])), encoding="utf-8")
        j = json.loads(_diff_cli("--v1", v1, "--v2", v2, "--json").stdout)
        assert j["previsto"] is None and j["mapa_cargos"] == {"mapa": {}, "origem": None}
        assert j["resumo"] == {"n_mantidos": 7, "n_removidos": 1, "n_novos": 0, "n_alterados": 0}, j["resumo"]
        assert "🟢 Mantidos:  7" in _diff_cli("--v1", v1, "--v2", v2).stdout


def test_diff_carregar_materias_le_os_tres_formatos():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "m.json"
        f.write_text(json.dumps(_meta_multicargo(["1 Ética."])), encoding="utf-8")
        por_nome = {m["nome"]: m for m in de.carregar_materias(f)}
        assert sorted(por_nome["Língua Portuguesa"]["cargos"]) == ["AGENTE-SOCIAL", "ASSISTENTE-SOCIAL"]
        assert por_nome["Específicos — Agente"]["cargos"] == ["AGENTE-SOCIAL"]
        f.write_text(json.dumps({"materias": [
            {"nome": "LP", "materia_id": "lp", "confianca": "certo", "topicos": ["a"],
             "cargos_ids": ["A", "B"]},
            {"nome": "LP", "materia_id": "lp-b", "topicos": ["outro"], "cargos_ids": ["C"]}]}),
            encoding="utf-8")
        ms = de.carregar_materias(f)
        assert [(m["materia_id"], m["cargos"], m["confianca"]) for m in ms] == [
            ("lp", ["A", "B"], "certo"), ("lp-b", ["C"], None)], ms
        f.write_text(json.dumps({"materias": [{"nome": "Língua Portuguesa", "topicos": ["a"]}]}),
                     encoding="utf-8")
        (m,) = de.carregar_materias(f)
        assert m["cargos"] == [de.CARGO_UNICO] and m["materia_id"] == "lingua-portuguesa", m


# --------------------------------------------------------------------------- #
# validate_output — versão leve, identidade, caminho morto, --sem-log, --base
# --------------------------------------------------------------------------- #
import hashlib  # noqa: E402
import shutil  # noqa: E402

# Os quatro rótulos do `.meta.json` real da ANPD_2027_PREVISTO, texto por texto.
_GERADO_SEM_REAL = ["mapas de matéria", "cronograma", "análise de banca", "pasta do cargo"]


def _montar_versao_leve(base: Path, gerado_sem=tuple(_GERADO_SEM_REAL)):
    """A árvore LEVE do concurso inaugural, como a ANPD_2027_PREVISTO real: sem pasta
    de cargo, sem mapas, sem cronograma e sem `06-SINERGIA`. A base composta é a saída
    real do `compor_base.py`; `pasta`, `versao`, `gerado_sem` e `base_composta_sha256`
    são os campos que o `.meta.json` de lá tem a mais (o gerador da árvore ainda não
    está no repositório) — nomes e forma copiados de lá."""
    b = base / "ANPD_2027_PREVISTO"
    for sub in ("_COMUM/01-EDITAL", "_COMUM/04-MATERIAIS", "_COMUM/05-HISTORICO-CONCURSO"):
        (b / sub).mkdir(parents=True)
    r = _compor(base, _REFS_DIFF, certos=_CERTOS_DIFF)
    assert r.returncode == 0, r.stderr
    (b / "_COMUM/01-EDITAL/base-composta.json").write_text(r.stdout, encoding="utf-8")
    meta = json.loads(r.stdout)
    meta.update({"pasta": b.name, "versao": "V1-PREVISTO", "gerado_sem": list(gerado_sem),
                 "base_composta_sha256": hashlib.sha256(r.stdout.encode("utf-8")).hexdigest()})
    (b / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (b / "00-INDICE.md").write_text("# Índice\n", encoding="utf-8")
    (b / "_COMUM/04-MATERIAIS/00-INDICE.md").write_text("# Materiais\n", encoding="utf-8")
    return b


def _validar(path: Path, *extra):
    r = subprocess.run([sys.executable, str(ROOT / "validate_output.py"), str(path),
                        "--json", *map(str, extra)], capture_output=True, text=True)
    return r, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else None)


def _reais(j, check):
    return [i for i in j["resultados"].get(check, []) if not i.startswith("INFO:")]


def _mexer_no_meta(b: Path, fn):
    meta = json.loads((b / ".meta.json").read_text(encoding="utf-8"))
    fn(meta)
    (b / ".meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def test_validador_versao_leve_nao_cobra_o_que_gerado_sem_declara():
    """Medido na ANPD_2027_PREVISTO: 10 problemas, 9 deles "falta mapa" — numa árvore
    que nasceu sem mapas por decisão. Problema que é decisão ensina a ignorar o
    validador. Sobra o que NÃO foi declarado: lá, o `06-SINERGIA`."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_versao_leve(Path(d))
        r, j = _validar(b)
        assert j["modo"] == "previsto"
        assert j["total_problemas"] == 1, j["resultados"]
        assert _reais(j, "estrutura") == ["FALTA: _COMUM/06-SINERGIA"]
        assert _reais(j, "cobertura_mapas") == [] and _reais(j, "soma_questoes") == []
        assert any("4 matéria(s) sem mapa" in i for i in j["resultados"]["cobertura_mapas"])
        assert j["resultados"]["versao_leve"] == []

        _mexer_no_meta(b, lambda m: m["gerado_sem"].append("sinergia"))
        r, j = _validar(b)
        assert r.returncode == 0 and j["total_problemas"] == 0, j["resultados"]


def test_validador_declaracao_vencida_volta_a_cobrar():
    """`gerado_sem` é conferido: declarou "sem mapas" e há mapa = declaração vencida,
    e a cobertura volta a valer (senão a matéria sem mapa passaria em branco para
    sempre). Rótulo que o validador não conhece não dispensa nada — e é dito."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_versao_leve(Path(d))
        (b / "_COMUM/03-MAPAS-COMUNS").mkdir()
        (b / "_COMUM/03-MAPAS-COMUNS/00-INDICE.md").write_text("# Mapas\n", encoding="utf-8")
        (b / "_COMUM/03-MAPAS-COMUNS/01-lingua-portuguesa.md").write_text(
            '---\nmateria: "Língua Portuguesa"\nmateria_id: lingua-portuguesa\n---\n'
            '> ⚠️ PROVISÓRIO\n\n# LP\n', encoding="utf-8")
        _, j = _validar(b)
        assert any("declaração vencida" in i and "'mapas'" in i
                   for i in j["resultados"]["versao_leve"]), j["resultados"]["versao_leve"]
        assert len([i for i in _reais(j, "cobertura_mapas") if i.startswith("FALTA")]) == 3

    with tempfile.TemporaryDirectory() as d:
        b = _montar_versao_leve(Path(d), gerado_sem=["mapas de materias", "cronograma"])
        _, j = _validar(b)
        assert any("rótulo desconhecido 'mapas de materias'" in i
                   for i in j["resultados"]["versao_leve"]), j["resultados"]["versao_leve"]
        assert len([i for i in _reais(j, "cobertura_mapas") if i.startswith("FALTA")]) == 4


def test_validador_confere_a_base_composta():
    with tempfile.TemporaryDirectory() as d:
        b = _montar_versao_leve(Path(d))
        base = b / "_COMUM/01-EDITAL/base-composta.json"
        base.write_text(base.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        _, j = _validar(b)
        assert any("base_composta_sha256" in i for i in j["resultados"]["versao_leve"])

    with tempfile.TemporaryDirectory() as d:
        b = _montar_versao_leve(Path(d))

        def estraga(m):
            por_id = {x["materia_id"]: x for x in m["materias"]}
            del por_id["lingua-portuguesa"]["confianca"]
            por_id["tecnologia-informacao"]["referencias"] = []
            del por_id["protecao-dados-pessoais"]["fonte_certa"]
        _mexer_no_meta(b, estraga)
        _, j = _validar(b)
        vl = "\n".join(j["resultados"]["versao_leve"])
        assert "'Língua Portuguesa' com `confianca: None`" in vl, vl
        assert "provável 'Tecnologia da Informação' sem `referencias`" in vl, vl
        assert "certa 'Proteção de Dados Pessoais' sem `fonte_certa`" in vl, vl


def _aprofundamento(b: Path, concurso: str):
    """Um aprofundamento com os seis lugares em que o nome do concurso aparece — a
    forma (nomes de arquivo, frontmatter, tag) é a dos arquivos reais do BB no vault."""
    p = b / "_COMUM/03-APROFUNDAMENTO/lingua-portuguesa/assuntos/crase/padrao--pestana"
    p.mkdir(parents=True)
    (p / f"crase--padrao--pestana--{concurso}.md").write_text(
        f'---\nmateria: "Língua Portuguesa"\nconcurso: "{concurso}"\n'
        'tipo: assunto-aprofundado\n---\n# Crase\n', encoding="utf-8")
    (p / "_fonte-notebooklm.md").write_text(
        f'---\ntipo: fonte-notebooklm\nconcurso: "{concurso}"\n'
        f'nome_notebook: "{concurso} — Crase — padrao--pestana"\n---\n# Pacote\n',
        encoding="utf-8")
    (p / f"flashcards-crase--padrao--pestana--{concurso}.md").write_text(
        f'---\ntipo: flashcards\ntags: [flashcards/{concurso.lower()}/lingua-portuguesa]\n---\n'
        f'#flashcards/{concurso.lower()}/lingua-portuguesa\n\nFrente\n?\nVerso\n', encoding="utf-8")
    (p / f"flashcards-crase--padrao--pestana--{concurso}.csv").write_text("a;b;\r\n", encoding="utf-8")
    r = b / "_COMUM/09-RADAR"
    r.mkdir(parents=True)
    (r / "radar.json").write_text(json.dumps({"concurso": concurso, "fontes": []}), encoding="utf-8")
    (r / ".radar-estado.json").write_text(json.dumps({"versao": 1, "concurso": concurso}),
                                          encoding="utf-8")


def test_validador_identidade_acusa_material_com_nome_de_outro_concurso():
    """A versão oficial herda o estudo da prevista por CÓPIA com troca do
    identificador. O que sobra com o nome antigo vira arquivo no concurso errado,
    baralho no deck do outro e radar que não roda — e nada conferia."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))                       # SEDES_2026
        _aprofundamento(b, "SEDES_2026")
        _, j = _validar(b)
        assert j["resultados"]["identidade"] == [], j["resultados"]["identidade"]

    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        _aprofundamento(b, "BB_2027_PREVISTO")           # copiado sem trocar nada
        _mexer_no_meta(b, lambda m: m.update(pasta="SEDES_2026_PREVISTO"))
        _, j = _validar(b)
        ident = "\n".join(j["resultados"]["identidade"])
        assert "`pasta: SEDES_2026_PREVISTO`" in ident, ident
        assert "3 arquivo(s) com nome de arquivo de outro concurso (BB_2027_PREVISTO)" in ident, ident
        assert "2 arquivo(s) com `concurso:` de outro concurso (BB_2027_PREVISTO)" in ident, ident
        assert "1 arquivo(s) com `nome_notebook` de outro concurso" in ident, ident
        assert "tag `flashcards/` de outro concurso (bb_2027_previsto)" in ident, ident
        assert ident.count("é do concurso BB_2027_PREVISTO") == 2, ident
        assert j["total_problemas"] >= 7


def test_validador_link_por_caminho_morto():
    """`[[SEDES_2026_V1-PREVISTO/00-INDICE]]` passava porque existe ALGUM `00-INDICE`:
    o link era resolvido pelo nome do arquivo e a pasta do caminho nem era olhada.
    Renomear a pasta de um concurso quebrava todo link por caminho, em silêncio."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        (b / "00-INDICE.md").write_text(
            "# Indice\n[[SEDES_2026/00-INDICE|esta]] [[SEDES_2026_V1-PREVISTO/00-INDICE|anterior]]\n"
            "[[30_AREAS/CONCURSOS/SEDES_2026_V1-PREVISTO/00-INDICE|por caminho inteiro]]\n",
            encoding="utf-8")
        _, j = _validar(b)
        quebrados = j["resultados"]["wikilinks"]
        assert len(quebrados) == 2 and all("caminho morto" in q for q in quebrados), quebrados
        assert all("SEDES_2026_V1-PREVISTO/" in q for q in quebrados), quebrados
        # a pasta-irmã existindo, o link resolve
        (Path(d) / "SEDES_2026_V1-PREVISTO").mkdir()
        (Path(d) / "SEDES_2026_V1-PREVISTO/00-INDICE.md").write_text("# x\n", encoding="utf-8")
        _, j = _validar(b)
        assert j["resultados"]["wikilinks"] == [], j["resultados"]["wikilinks"]


def test_validador_sem_log_nao_escreve_e_o_json_diz_onde_gravou():
    """Rodar o validador no vault ESCREVE no vault (`.logs/<concurso>/`), e a saída
    não dizia. Numa conferência de antes/depois isso deixou um log que ninguém pediu."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        logs = Path(d) / ".logs"
        logs.mkdir()
        r, j = _validar(b, "--sem-log")
        assert r.returncode == 0, r.stderr
        assert j["log"] is None and list(logs.rglob("*.json")) == []
        _, j = _validar(b)
        gravados = list(logs.rglob("*.json"))
        assert len(gravados) == 1 and j["log"] == str(gravados[0]), (j["log"], gravados)


def test_validador_base_separa_o_problema_novo():
    """Concurso vivo tem pendência conhecida (o BB tem 7). Depois de uma mudança, a
    pergunta é o que ELA quebrou — e a saída é 0 quando não quebrou nada."""
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))
        (b / "_COMUM/06-SINERGIA").rmdir()
        r, j = _validar(b)
        assert r.returncode == 1 and j["total_problemas"] == 1
        base = Path(d) / "base.json"
        base.write_text(r.stdout, encoding="utf-8")

        r, j = _validar(b, "--base", base)
        assert r.returncode == 0 and j["total_problemas"] == 1, j
        assert j["base"]["total_novos"] == 0 and j["base"]["resolvidos"] == []

        (b / "_COMUM/01-EDITAL/resumo.md").write_text("Órgão: {ORGAO_SLUG}\n", encoding="utf-8")
        (b / "_COMUM/06-SINERGIA").mkdir()
        r, j = _validar(b, "--base", base)
        assert r.returncode == 1 and j["base"]["total_novos"] == 1, j["base"]
        assert list(j["base"]["novos"]) == ["placeholders"], j["base"]["novos"]
        assert j["base"]["resolvidos"] == ["[estrutura] FALTA: _COMUM/06-SINERGIA"]

        ruim = Path(d) / "ruim.json"
        ruim.write_text("[]", encoding="utf-8")
        r, _ = _validar(b, "--base", ruim)
        assert r.returncode == 2 and "ERRO" in r.stderr


# --------------------------------------------------------------------------- #
# versoes.py + reconciliar.py — a pasta nunca é renomeada; versão é metadado
# --------------------------------------------------------------------------- #
def _hash_da_arvore(raiz: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(raiz.rglob("*")):
        if p.is_file():
            h.update(f"{p.relative_to(raiz)}\0{hashlib.sha256(p.read_bytes()).hexdigest()}"
                     f"\0{p.stat().st_mode & 0o777:o}\n".encode())
        else:
            h.update(f"D\0{p.relative_to(raiz)}\n".encode())
    return h.hexdigest()


def _par_para_reconciliar(base: Path):
    """A prevista LEVE (espelho da ANPD real: documentos oficiais, normas baixadas,
    lista de contas com modo 600, radar, dossiê) e, ao lado, a oficial como a skill a
    deixa depois das 10 etapas: `.meta.json` no modo oficial, índice e pastas."""
    ant = _montar_versao_leve(base)
    (ant / "_COMUM/01-EDITAL/dossie-evidencias.md").write_text("# Dossiê\n", encoding="utf-8")
    docs = ant / "_COMUM/01-EDITAL/documentos-oficiais"
    docs.mkdir()
    (docs / "portaria-autorizacao.pdf").write_bytes(b"%PDF-1.4 portaria\n")
    leis = ant / "_COMUM/04-MATERIAIS/leis-baixadas"
    leis.mkdir()
    (leis / "00-INDICE.md").write_text("# Leis da prevista\n", encoding="utf-8")
    (leis / "lei-13709-2018-lgpd.md").write_text("# LGPD\n\nArt. 1º\n", encoding="utf-8")
    (leis / "lei-13709-2018-lgpd.pdf").write_bytes(b"%PDF-1.4 lgpd\n")
    contas = ant / ".notebooklm.json"
    contas.write_text(json.dumps({"compartilhar_com": ["fulana@example.com"]}), encoding="utf-8")
    contas.chmod(0o600)
    radar = ant / "_COMUM/09-RADAR"
    radar.mkdir()
    (radar / "radar.json").write_text(json.dumps({"concurso": ant.name, "fontes": []}), encoding="utf-8")

    nova = base / "ANPD_2027"
    for sub in ("_COMUM/01-EDITAL", "_COMUM/04-MATERIAIS", "_COMUM/05-HISTORICO-CONCURSO",
                "_COMUM/06-SINERGIA"):
        (nova / sub).mkdir(parents=True)
    oficial = dict(_OFICIAL, modo="oficial", edital_hash="a" * 64)
    (nova / ".meta.json").write_text(json.dumps(oficial, ensure_ascii=False), encoding="utf-8")
    (nova / "00-INDICE.md").write_text("# ANPD 2027\n", encoding="utf-8")
    (nova / "_COMUM/04-MATERIAIS/00-INDICE.md").write_text("# Materiais\n", encoding="utf-8")
    return ant, nova


def _reconciliar(*args):
    r = subprocess.run([sys.executable, str(ROOT / "reconciliar.py"), *map(str, args)],
                       capture_output=True, text=True)
    return r, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else None)


def _versoes_mod():
    import importlib
    return importlib.import_module("versoes")


def test_versoes_a_cadeia_se_le_no_meta_e_nao_no_nome():
    v = _versoes_mod()
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d))
        assert v.rotulo(ant) == "V1-PREVISTO" and v.rotulo(nova) == "OFICIAL"
        assert v.viva(ant) == ant and v.viva(nova) == nova           # ainda não amarradas
        assert v.proximo_rotulo(ant) == "V2-OFICIAL"
        p = v.propor_nome(ant, {"orgao_sigla": "ANPD", "ano": 2026})
        assert p["nome"] == "ANPD_2027" and "ANPD_2026" in p["aviso"], p
        assert v.propor_nome(nova)["nome"] is None                    # oficial não deduz nome

        _mexer_no_meta(nova, lambda m: m.update(reconciliado_de=ant.name, versao="V2-OFICIAL"))
        assert v.viva(ant) == nova and v.antecessora(nova) == ant
        assert [p.name for p in v.cadeia(nova)] == [ant.name, nova.name]
        assert v.descrever(ant)["e_a_viva"] is False
        assert v.proximo_rotulo(nova) == "V3-RETIFICADO"

        outra = Path(d) / "ANPD_2027_B"                               # bifurcação
        outra.mkdir()
        (outra / ".meta.json").write_text(json.dumps({"modo": "oficial", "reconciliado_de": ant.name}),
                                          encoding="utf-8")
        try:
            v.viva(ant)
            raise AssertionError("bifurcação não foi acusada")
        except v.ErroDeCadeia as e:
            assert "bifurca" in str(e)


def test_reconciliar_diagnostico_com_edital_parseado_nao_grava_nada():
    with tempfile.TemporaryDirectory() as d:
        ant = _montar_versao_leve(Path(d) / "c")
        parsed = Path(d) / "edital.parsed.json"
        parsed.write_text(json.dumps(_OFICIAL, ensure_ascii=False), encoding="utf-8")
        antes = _hash_da_arvore(Path(d) / "c")
        r, j = _reconciliar("--anterior", ant, "--edital-parsed", parsed)
        assert r.returncode == 0, r.stdout + r.stderr
        assert j["aplicado"] is False and j["operacoes"] == []
        assert j["nova"] == dict(j["nova"], pasta="ANPD_2027", existe=False, versao="V2-OFICIAL")
        assert j["edital"]["veredito"] == "NAO-VERIFICADO"            # nunca fingir precisão
        pc = j["diff"]["previsto"]["resumo"]["por_confianca"]
        assert pc["certo"]["confirmadas"] == 1 and pc["certo"]["materias"] == 1, pc
        assert j["diff"]["mapa_cargos"]["origem"] == "automatico"
        assert "lingua-portuguesa" in j["materia_ids"]["reusados"]
        assert _hash_da_arvore(Path(d) / "c") == antes

        r, j = _reconciliar("--anterior", ant, "--edital-parsed", parsed, "--aplicar")
        assert r.returncode == 2 and "--aplicar exige --nova" in j["recusado"][0]


def test_reconciliar_simula_aplica_e_a_anterior_fica_intacta():
    """O desenho inteiro num teste: simulação não grava; aplicar copia o que é do
    concurso, amarra o meta e rende o 00-DIFF; a pasta anterior não muda um byte; a
    segunda passada não acha o que fazer; e o validador aceita a pasta nova."""
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / "c"
        ant, nova = _par_para_reconciliar(c)
        bk = Path(d) / "backup"
        tudo, so_ant = _hash_da_arvore(c), _hash_da_arvore(ant)

        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk)
        assert r.returncode == 0 and j["aplicado"] is False, r.stdout + r.stderr
        assert j["contagem"]["antes"] == {"A-FAZER": 6}, j["contagem"]
        assert _hash_da_arvore(c) == tudo and not bk.exists()
        assert "example.com" not in r.stdout                          # contas: nem na saída

        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk, "--aplicar")
        assert r.returncode == 0 and j["aplicado"] is True, r.stdout + r.stderr
        assert j["contagem"]["depois"] == {"JA-OK": 6} and j["anterior"]["intacta"] is True
        assert _hash_da_arvore(ant) == so_ant
        assert "example.com" not in r.stdout

        meta = json.loads((nova / ".meta.json").read_text(encoding="utf-8"))
        assert (meta["versao"], meta["reconciliado_de"], meta["pasta"]) == \
               ("V2-OFICIAL", ant.name, "ANPD_2027")
        assert meta["data_reconciliacao"] and meta["reconciliacao"]["materias"] == 4
        assert (nova / ".notebooklm.json").read_bytes() == (ant / ".notebooklm.json").read_bytes()
        assert (nova / ".notebooklm.json").stat().st_mode & 0o777 == 0o600
        assert (nova / "_COMUM/01-EDITAL/documentos-oficiais/portaria-autorizacao.pdf").is_file()
        assert (nova / "_COMUM/04-MATERIAIS/leis-baixadas/lei-13709-2018-lgpd.md").is_file()
        # índice é da skill (ela regera); a base da previsão fica só na anterior
        assert not (nova / "_COMUM/04-MATERIAIS/leis-baixadas/00-INDICE.md").exists()
        assert not (nova / "_COMUM/01-EDITAL/base-composta.json").exists()
        assert not (nova / "_COMUM/09-RADAR").exists()
        rel = (nova / "00-DIFF-PREVISTO-VS-OFICIAL.md").read_text(encoding="utf-8")
        assert "[[ANPD_2027_PREVISTO/_COMUM/01-EDITAL/dossie-evidencias|" in rel
        assert "concurso-radar" in rel and "{" not in rel
        # o backup guarda só o que foi ALTERADO na pasta nova: o meta
        assert sorted(p.name for p in bk.iterdir()) == [".meta.json", "manifesto.json"]

        guardado = _hash_da_arvore(c), _hash_da_arvore(bk)
        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk, "--aplicar")
        assert r.returncode == 0 and j["contagem"]["antes"] == {"JA-OK": 6}, j["contagem"]
        assert (_hash_da_arvore(c), _hash_da_arvore(bk)) == guardado

        _, v = _validar(nova)
        for check in ("versoes", "identidade", "wikilinks", "placeholders"):
            assert _reais(v, check) == [], (check, v["resultados"][check])
        _, v = _validar(ant)
        assert any("substituída por ANPD_2027" in i for i in v["resultados"]["versoes"])
        assert _reais(v, "versoes") == []


def test_reconciliar_aponta_o_transporte_do_radar_e_para_de_apontar_quando_feito():
    """`comando: null` quer dizer "não existe script". Para o radar passou a existir
    (`radar_transportar.py`, da concurso-radar), e o relatório tem de dizer qual é —
    e deixar de listar a pendência quando a pasta nova já tem radar."""
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d) / "c")
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        assert r.returncode == 0, r.stdout + r.stderr
        radar = [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-radar"]
        assert len(radar) == 1, j["pendencias_de_outras_skills"]
        cmd = radar[0]["comando"]
        assert cmd and "radar_transportar.py" in cmd, radar
        assert f"--anterior {ant.resolve()}" in cmd and f"--nova {nova.resolve()}" in cmd, cmd

        (nova / "_COMUM/09-RADAR").mkdir(parents=True)
        (nova / "_COMUM/09-RADAR/radar.json").write_text("{}", encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        assert [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-radar"] == [], \
            "radar já levado não é pendência"


def test_reconciliar_aponta_o_transporte_do_aprofundamento_e_para_quando_feito():
    """O transporte do aprofundamento passou a existir (`transportar_aprofundamento.py`,
    da concurso-aprofunda, depois do `continuidade.py` da concurso-planeja): o relatório
    diz os comandos, em vez de `comando: null`, e deixa de listar o que já foi levado."""
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d) / "c")
        aprof = Path("_COMUM/03-APROFUNDAMENTO/portugues/assuntos/crase/padrao--alfa")
        (ant / aprof).mkdir(parents=True)
        (ant / aprof / f"crase--padrao--alfa--{ant.name}.md").write_text("---\n---\n", encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        assert r.returncode == 0, r.stdout + r.stderr
        ap = [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-aprofunda"]
        assert len(ap) == 1, j["pendencias_de_outras_skills"]
        cmd = ap[0]["comando"]
        assert cmd and "transportar_aprofundamento.py" in cmd and "continuidade.py" in cmd, ap
        assert f"--concurso-dir {nova.resolve()}" in cmd, cmd

        (nova / aprof).mkdir(parents=True)
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        assert [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-aprofunda"] == [], \
            "aprofundamento já levado não é pendência"


def test_reconciliar_aponta_o_perfil_de_cada_pessoa_e_para_quando_levado():
    """O estudo por pessoa (`{CARGO}/10-ESTUDO/{PESSOA}/`, da concurso-planeja) fica na
    anterior; até a 1.19.1 o relatório nem o mencionava, e o perfil de quem estudava a
    prevista sumia de vista no dia do edital. Um comando por pessoa, e a pendência sai
    quando o perfil já existe na nova."""
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d) / "c")
        # PESSOA-A no formato da planeja 0.10.0 (perfil do cargo); PESSOA-B no antigo
        for pessoa, arq in (("PESSOA-A", "perfil-do-cargo.md"), ("PESSOA-B", "perfil.md")):
            pp = ant / "CARGO-X" / "10-ESTUDO" / pessoa / arq
            pp.parent.mkdir(parents=True)
            pp.write_text("---\ntipo: perfil-do-cargo\n---\n\nmeta:: passar\n", encoding="utf-8")
        (nova / "CARGO-X").mkdir(parents=True, exist_ok=True)
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        assert r.returncode == 0, r.stdout + r.stderr
        pl = [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-planeja"]
        assert len(pl) == 1 and "CARGO-X/PESSOA-A, CARGO-X/PESSOA-B" in pl[0]["o_que"], pl
        cmds = pl[0]["comando"].split("\n")
        assert len(cmds) == 2 and all("iniciar_pessoa.py" in c and "--cargo CARGO-X" in c
                                      and f"--concurso-dir {nova.resolve()}" in c for c in cmds), cmds
        assert f"--copiar-respostas-de {ant.resolve()}/CARGO-X/10-ESTUDO/PESSOA-A/perfil-do-cargo.md" in cmds[0], cmds
        assert f"--copiar-respostas-de {ant.resolve()}/CARGO-X/10-ESTUDO/PESSOA-B/perfil.md" in cmds[1], cmds

        levado = nova / "CARGO-X" / "10-ESTUDO" / "PESSOA-A" / "perfil-do-cargo.md"
        levado.parent.mkdir(parents=True)
        levado.write_text("x", encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        pl = [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-planeja"]
        assert len(pl) == 1 and "PESSOA-A" not in pl[0]["o_que"] and "PESSOA-B" in pl[0]["o_que"], pl


def test_reconciliar_aponta_o_banco_de_questoes_e_para_quando_levado():
    """O banco de questões (`_COMUM/11-BANCO-QUESTOES/`, da concurso-simula) fica na
    anterior. As provas são copiadas; o banco tem de ser reextraído na nova, com o uso que
    tinha, e os vínculos refeitos sobre os mapas oficiais. Um comando por prova, e a
    pendência sai quando o banco daquela prova já existe na nova."""
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d) / "c")
        banco = ant / "_COMUM" / "11-BANCO-QUESTOES"
        banco.mkdir(parents=True)
        for nome, uso in (("prova-x-2023-a", "treino"), ("prova-x-2021", "medicao")):
            (banco / f"{nome}.json").write_text(json.dumps({
                "tipo": "banco-de-questoes", "uso": uso, "prova": {
                    "arquivo": f"_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/{nome}.pdf"}}),
                encoding="utf-8")
        (banco / "00-BANCO.md").write_text("# Banco\n", encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        assert r.returncode == 0, r.stdout + r.stderr
        sim = [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-simula"]
        assert len(sim) == 1 and "2 prova(s)" in sim[0]["o_que"], sim
        cmds = sim[0]["comando"].split("\n")
        assert len(cmds) == 2 and all("extrair_banco.py" in c and
                                      f"--concurso-dir {nova.resolve()}" in c for c in cmds), cmds
        assert cmds[0].endswith("provas-anteriores/prova-x-2021.pdf --uso medicao"), cmds[0]
        assert cmds[1].endswith("provas-anteriores/prova-x-2023-a.pdf --uso treino"), cmds[1]

        levado = nova / "_COMUM" / "11-BANCO-QUESTOES" / "prova-x-2021.json"
        levado.parent.mkdir(parents=True)
        levado.write_text("{}", encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova)
        sim = [p for p in j["pendencias_de_outras_skills"] if p["skill"] == "concurso-simula"]
        assert len(sim) == 1 and "1 prova(s)" in sim[0]["o_que"] \
            and "prova-x-2023-a" in sim[0]["o_que"], sim


def test_reconciliar_conflito_fica_o_da_nova_e_forcar_guarda_no_backup():
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d) / "c")
        bk = Path(d) / "backup"
        lei = "_COMUM/04-MATERIAIS/leis-baixadas/lei-13709-2018-lgpd.md"
        (nova / lei).parent.mkdir(parents=True)
        (nova / lei).write_text("# a que a pasta nova baixou\n", encoding="utf-8")

        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk, "--aplicar")
        assert r.returncode == 0, r.stdout
        op = next(o for o in j["operacoes"] if o["arquivo"] == lei)
        assert op["status"] == "CONFLITO" and "fica o da nova" in op["motivo"]
        assert (nova / lei).read_text(encoding="utf-8") == "# a que a pasta nova baixou\n"

        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk,
                            "--aplicar", "--forcar")
        assert r.returncode == 0, r.stdout
        assert (nova / lei).read_bytes() == (ant / lei).read_bytes()
        assert (bk / lei).read_text(encoding="utf-8") == "# a que a pasta nova baixou\n"


def test_reconciliar_refaz_o_miolo_do_diff_e_preserva_o_que_foi_escrito_fora():
    with tempfile.TemporaryDirectory() as d:
        ant, nova = _par_para_reconciliar(Path(d) / "c")
        bk = Path(d) / "backup"
        _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk, "--aplicar")
        arq = nova / "00-DIFF-PREVISTO-VS-OFICIAL.md"
        texto = arq.read_text(encoding="utf-8")
        meu = "Minha leitura: parar Direito Administrativo, começar Controle Externo."
        arq.write_text(texto.replace("O script não a refaz.", "O script não a refaz.\n\n" + meu),
                       encoding="utf-8")
        # a equivalência declarada muda o miolo (Tecnologia da Informação = Informática)
        eq = Path(d) / "equivalencias.json"
        eq.write_text(json.dumps(_EQUIV), encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk,
                            "--equivalencias", eq, "--aplicar")
        assert r.returncode == 0, r.stdout
        op = next(o for o in j["operacoes"] if o["tipo"] == "diff")
        assert op["status"] == "A-FAZER" and "fora delas fica" in op["motivo"], op
        depois = arq.read_text(encoding="utf-8")
        assert meu in depois and depois != texto
        assert "| Tecnologia da Informação | Prováveis | ✅ | Informática |" in depois
        assert (bk / arq.name).is_file()                              # a versão trocada

        arq.write_text("# relatório escrito à mão, sem marcas\n", encoding="utf-8")
        r, j = _reconciliar("--anterior", ant, "--nova", nova, "--backup-dir", bk,
                            "--equivalencias", eq, "--aplicar")
        op = next(o for o in j["operacoes"] if o["tipo"] == "diff")
        assert op["status"] == "CONFLITO"
        assert arq.read_text(encoding="utf-8") == "# relatório escrito à mão, sem marcas\n"


def test_reconciliar_recusa_sem_gravar():
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / "c"
        ant, nova = _par_para_reconciliar(c)
        antes = _hash_da_arvore(c)

        def recusa(*args):
            r, j = _reconciliar(*args, "--aplicar")
            assert r.returncode == 2 and j["aplicado"] is False, (args, r.stdout)
            assert _hash_da_arvore(c) == antes, args
            return " | ".join(j["recusado"])

        assert "própria pasta anterior" in recusa("--anterior", ant, "--nova", ant)
        assert "dentro da pasta do concurso" in recusa(
            "--anterior", ant, "--nova", nova, "--backup-dir", nova / "backup")
        assert "não é uma versão prevista" in recusa("--anterior", nova, "--nova", ant)
        assert "--relatorio fica fora" in recusa(
            "--anterior", ant, "--nova", nova, "--relatorio", ant / "relatorio.json")
        assert "mapa de cargos" in recusa(
            "--anterior", ant, "--nova", nova, "--mapa-cargos", "ESPECIALISTA=NAO-EXISTE")
        longe = Path(d) / "outro" / "ANPD_2027"
        shutil.copytree(nova, longe)
        assert "AO LADO" in recusa("--anterior", ant, "--nova", longe)
        sem_meta = c / "ANPD_2027_VAZIA"
        sem_meta.mkdir()
        antes = _hash_da_arvore(c)
        assert "não tem .meta.json" in recusa("--anterior", ant, "--nova", sem_meta)
        # a anterior já substituída por OUTRA pasta: reconcilia-se a partir da viva
        _mexer_no_meta(nova, lambda m: m.update(reconciliado_de=ant.name, versao="V2-OFICIAL"))
        terceira = c / "ANPD_2027_B"
        shutil.copytree(nova, terceira)
        _mexer_no_meta(terceira, lambda m: m.pop("reconciliado_de"))
        antes = _hash_da_arvore(c)
        assert "já foi substituída por ANPD_2027" in recusa("--anterior", ant, "--nova", terceira)


def test_validador_acusa_cadeia_de_versoes_quebrada():
    with tempfile.TemporaryDirectory() as d:
        b = _montar_vault(Path(d))                                    # SEDES_2026, oficial
        _, j = _validar(b)
        assert j["resultados"]["versoes"] == []
        _mexer_no_meta(b, lambda m: m.update(reconciliado_de="SEDES_2026_PREVISTO"))
        _, j = _validar(b)
        v = "\n".join(j["resultados"]["versoes"])
        assert "aponta para uma pasta que não existe" in v, v
        assert "sem `versao`" in v and "nenhum `00-DIFF-*.md`" in v, v


def _run_standalone():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    falhas = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except AssertionError as e:
            falhas += 1
            print(f"  FAIL  {fn.__name__}: {e}")
        except Exception as e:
            falhas += 1
            print(f"  ERROR {fn.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(fns) - falhas}/{len(fns)} testes passaram.")
    return falhas


if __name__ == "__main__":
    sys.exit(1 if _run_standalone() else 0)

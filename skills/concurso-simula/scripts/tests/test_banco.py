#!/usr/bin/env python3
"""Suíte do banco de questões: `extrair_banco.py`, `vincular.py` e `resumo_banco.py`. Roda
standalone e com pytest.

A fixture espelha a saída real das skills anteriores: o `.meta.json` passa pelo
`matriz_prova.py` da concurso-prep (é dele a matriz da prova por cargo, de onde sai o
`materia_id`), os mapas têm a forma que o `materia-mapper` escreve, a capa e o gabarito são
o texto que o `pdftotext` dá para as provas do BB, e o caderno é o XML sintético de
`caderno.py`. Só a leitura do PDF é substituída — o texto dos PDF da afere e o XML do
leitor —, como na suíte da concurso-afere.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

sys.dont_write_bytecode = True

AQUI = Path(__file__).resolve().parent
SCRIPTS = AQUI.parent
SKILLS = AQUI.parents[2]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(AQUI))

import extrair_banco                                        # noqa: E402
import leitor_cesgranrio as leitor                          # noqa: E402
import resumo_banco                                         # noqa: E402
import simula_comum                                         # noqa: E402
import vincular                                             # noqa: E402
from caderno import Caderno                                 # noqa: E402

import extrair_questoes                                     # noqa: E402  (afere)
import gabarito as gab_mod                                  # noqa: E402  (afere)
import prova_id                                             # noqa: E402  (afere)
import quadrix                                              # noqa: E402  (afere)

CONCURSO, CARGO = "BB_2027_PREVISTO", "AGENTE-COMERCIAL"
PROVA_A = "prova-bb-2023-agente-comercial-a"
PROVA_B = "prova-bb-2023-agente-comercial-b"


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
def meta() -> dict:
    """O `.meta.json` depois do `matriz_prova.py --aplicar` — a saída real, não uma cópia."""
    def m(mid, nome, tipo):
        return {"materia_id": mid, "nome": nome, "cargos_ids": [CARGO], "tipo": tipo,
                "questoes": None, "topicos": ["1 - x"]}
    bruto = {
        "orgao": "Banco do Brasil S.A.", "orgao_sigla": "BB", "banca": "Fundação Cesgranrio",
        "modo": "previsto",
        "cargos_gerados": [{"slug": CARGO, "nome_completo": "Escriturário - Agente Comercial",
                            "especificos": [{"nome": "Vendas e Negociação", "questoes": 15,
                                             "pontos": 22.5}]}],
        "estrutura_prova": {
            "objetiva": {"total_questoes": 30, "blocos": [
                {"bloco": "Conhecimentos Básicos", "disciplinas": [
                    {"nome": "Língua Portuguesa", "questoes": 10, "valor_questao": 1.5},
                    {"nome": "Matemática", "questoes": 5, "valor_questao": 1.5}]}]},
            "discursiva": {"presente": True}},
        "materias": [m("lingua-portuguesa", "Língua Portuguesa", "gerais"),
                     m("matematica", "Matemática", "gerais"),
                     m("vendas-e-negociacao", "Vendas e Negociação", "especificos_cargo")],
    }
    mp = _importar_de("concurso-prep", "matriz_prova")
    return mp.aplicar(bruto, mp.planejar(bruto, [CARGO], False), "2026-12-06")


MAPA_LP = """---
materia_id: lingua-portuguesa
---

# 📚 Mapa de Estudo — Língua Portuguesa

## 1. Compreensão de textos 🔴

### Subtópicos derivados
- [ ] Ideia central

## 2. Emprego do sinal indicativo de crase (BLOCO I)

### Subtópicos derivados
- [ ] Casos obrigatórios
"""

MAPA_MAT = """---
tags: [concurso/bb/previsto]
---

# 📚 Mapa de Estudo — Matemática

## 1. Porcentagens

### Subtópicos derivados
- [ ] Aumentos sucessivos

## 2. Razão e proporção
"""

MAPA_VENDAS = """---
materia_id: vendas-e-negociacao
---

# 📚 Mapa de Estudo — Vendas e Negociação

## 1. Segmentação de mercado

## 2. Técnicas de vendas
"""

# a capa e o gabarito, como o `pdftotext -layout` dá para as provas do BB 2023
NOMES = ("Língua Portuguesa", "Matemática", "Vendas e Negociação")


def capa(versao: str = "A", nomes=NOMES, cargo: str = "ESCRITURÁRIO - AGENTE COMERCIAL",
         caderno: str = "GABARITO 4", banca: str = "") -> str:
    return (f"BANCO DO BRASIL - PROVA {versao}\n{caderno}\n{cargo}\n{banca}\n"
            "                                       CONHECIMENTOS BÁSICOS\n"
            f"     {nomes[0]}            {nomes[1]}            {nomes[2]}\n"
            "   Questões       Pontuação     Questões    Pontuação        Questões        Pontuação\n"
            "    1 a 3      1,5 ponto cada    4 a 5     1,5 ponto cada     6 a 7      1,5 ponto cada\n")


def gabarito(versao: str = "A", cargo: str = "Escriturário – Agente Comercial") -> str:
    cab = f"   BANCO DO BRASIL - Prova {versao} - {cargo}\n"
    return (cab + "                            GABARITO 4\n"
            "                        LÍNGUA PORTUGUESA\n"
            "      1- D      2- B      3- A\n"
            "                          MATEMÁTICA\n"
            "      4- C      5 - Anulada\n"
            "                     VENDAS E NEGOCIAÇÃO\n"
            "      6- E      7- B\n"
            + cab + "                            GABARITO 5\n"
            "                        LÍNGUA PORTUGUESA\n"
            "      1- A      2- C      3- E\n"
            "                          MATEMÁTICA\n"
            "      4- B      5- D\n"
            "                     VENDAS E NEGOCIAÇÃO\n"
            "      6- A      7- C\n")


def caderno(prefixo: str = "") -> str:
    c = Caderno()
    c.pagina().coluna(0).secao("LÍNGUA PORTUGUESA")
    c.texto("O método braile", recuo=40)
    c.texto("Ler no escuro. Quem já tentou sabe que é").texto("impossível, mas Louis Braille insistiu.")
    c.questao(1, f"{prefixo}De acordo com o texto, Braille")
    c.questao(2, f"{prefixo}No texto, a palavra destacada indica")
    c.coluna(1).questao(3, f"{prefixo}A crase está correta em")
    c.secao("MATEMÁTICA")
    c.questao(4, f"{prefixo}Um aumento de 10% seguido de outro de 10% equivale a")
    c.questao(5, f"{prefixo}Questão que a banca anulou.")
    c.pagina().coluna(0).secao("VENDAS E NEGOCIAÇÃO")
    c.texto("Leia o caso a seguir.").texto("Um cliente pede um produto que a agência")
    c.texto("não oferece.")
    c.questao(6, f"{prefixo}Diante do caso, o vendedor deve")
    c.marca(7)
    c.texto(f"{prefixo}Observe o gráfico de vendas.").imagem()
    for letra in "ABCDE":
        c.alt(letra, f"leitura {letra.lower()} do gráfico")
    return c.xml()


def rodar(modulo, *args) -> tuple[int, dict | str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = modulo.main([str(a) for a in args])
    try:
        return rc, json.loads(out.getvalue())
    except ValueError:
        return rc, out.getvalue() + err.getvalue()


class Cenario:
    def __init__(self, raiz: Path, c: Path, provas: Path, textos: dict, xmls: dict):
        self.raiz, self.c, self.provas = raiz, c, provas
        self.textos, self.xmls = textos, xmls
        self.backup = raiz / "backup"

    def prova(self, nome: str = PROVA_A, versao: str = "A", **kw) -> Path:
        p = self.provas / f"{nome}.pdf"
        p.write_bytes(f"%PDF caderno {nome}".encode())
        (self.provas / f"{nome}-gabarito.pdf").write_bytes(f"%PDF gabarito {nome}".encode())
        self.textos[f"{nome}.pdf"] = capa(versao, **kw)
        self.textos[f"{nome}-gabarito.pdf"] = gabarito(versao)
        self.xmls[f"{nome}.pdf"] = caderno()
        return p

    def extrair(self, prova: Path, *extra) -> tuple[int, dict]:
        return rodar(extrair_banco, "--concurso-dir", self.c, "--prova", prova,
                     "--uso", "treino", "--backup-dir", self.backup, *extra)

    def banco(self, nome: str = PROVA_A) -> dict:
        return json.loads((self.c / "_COMUM" / "11-BANCO-QUESTOES" / f"{nome}.json")
                          .read_text(encoding="utf-8"))

    def vinculos(self, vinculos: list[dict], *extra) -> tuple[int, dict]:
        arq = self.raiz / "vinculos.json"
        arq.write_text(json.dumps({"vinculos": vinculos}, ensure_ascii=False), encoding="utf-8")
        return rodar(vincular, "aplicar", "--concurso-dir", self.c, "--de", arq,
                     "--backup-dir", self.backup, *extra)


@contextlib.contextmanager
def cenario():
    raiz = Path(tempfile.mkdtemp(prefix="simula-"))
    originais = (prova_id.texto, extrair_questoes.texto, gab_mod.texto, quadrix.texto,
                 leitor.xml_da_prova)
    textos: dict[str, str] = {}
    xmls: dict[str, str] = {}

    def texto_falso(pdf, layout=True, ini=None, fim=None):
        return textos[Path(pdf).name]
    prova_id.texto = extrair_questoes.texto = gab_mod.texto = quadrix.texto = texto_falso
    leitor.xml_da_prova = lambda pdf: xmls[Path(pdf).name]
    try:
        v = raiz / "vault"
        (v / ".obsidian").mkdir(parents=True)
        c = v / "30_AREAS" / "CARREIRA" / "CONCURSOS" / CONCURSO
        comum, cargo = c / "_COMUM", c / CARGO
        provas = comum / "05-HISTORICO-CONCURSO" / "provas-anteriores"
        for p in (comum / "03-MAPAS-COMUNS", cargo / "03-MAPAS-MATERIAS", provas):
            p.mkdir(parents=True)
        (c / ".meta.json").write_text(json.dumps(meta(), ensure_ascii=False), encoding="utf-8")
        (comum / "99-Status.md").write_text("---\ntags:\n  - concurso/bb/previsto\n---\n",
                                            encoding="utf-8")
        (comum / "03-MAPAS-COMUNS" / "01-lingua-portuguesa.md").write_text(MAPA_LP, encoding="utf-8")
        (comum / "03-MAPAS-COMUNS" / "03-matematica.md").write_text(MAPA_MAT, encoding="utf-8")
        (cargo / "03-MAPAS-MATERIAS" / "08-vendas-e-negociacao.md").write_text(MAPA_VENDAS,
                                                                            encoding="utf-8")
        yield Cenario(raiz, c, provas, textos, xmls)
    finally:
        (prova_id.texto, extrair_questoes.texto, gab_mod.texto, quadrix.texto,
         leitor.xml_da_prova) = originais
        shutil.rmtree(raiz, ignore_errors=True)


def sha_arquivo(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
# extração
# --------------------------------------------------------------------------- #
def test_simulacao_nao_grava_e_aplicar_grava():
    with cenario() as s:
        prova = s.prova()
        rc, out = s.extrair(prova)
        assert rc == 0 and out["status"] == "CRIAR" and out["aplicado"] is False, out
        assert not (s.c / "_COMUM" / "11-BANCO-QUESTOES").exists(), "simulação não grava"
        assert out["questoes"] == 7 and out["anuladas"] == [5], out
        rc, out = s.extrair(prova, "--aplicar")
        assert rc == 0 and out["aplicado"] is True, out
        b = s.banco()
        assert b["tipo"] == "banco-de-questoes" and b["uso"] == "treino", b
        assert b["prova"]["arquivo"] == f"_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/{PROVA_A}.pdf"
        assert b["prova"]["caderno"] == "4" and b["prova"]["versao"] == "A", b["prova"]
        assert [q["id"] for q in b["questoes"]] == [f"{PROVA_A}#{n}" for n in range(1, 8)]
        assert out["resumo"]["status"] == "CRIAR", out["resumo"]
        assert "vincular.py preparar" in out["proximo_passo"], out["proximo_passo"]


def test_resposta_vem_da_tabela_do_caderno_e_anulada_nao_tem_resposta():
    """O caderno é o 4, e a tabela 5 vem depois dela no mesmo PDF: o banco do BB nasceria
    com o gabarito do caderno 5 se a leitura não parasse no fim da tabela 4."""
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        gab = {q["numero"]: q["gabarito"] for q in s.banco()["questoes"]}
        assert gab == {1: "D", 2: "B", 3: "A", 4: "C", 5: None, 6: "E", 7: "B"}, gab
        q5 = s.banco()["questoes"][4]
        assert q5["anulada"] is True and q5["conferencia"] == "ok", q5


def test_materia_pela_faixa_e_texto_so_da_mesma_materia():
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        b = s.banco()
        mat = {q["numero"]: q["materia_id"] for q in b["questoes"]}
        assert mat == {1: "lingua-portuguesa", 2: "lingua-portuguesa", 3: "lingua-portuguesa",
                       4: "matematica", 5: "matematica",
                       6: "vendas-e-negociacao", 7: "vendas-e-negociacao"}, mat
        txt = {q["numero"]: q["texto"] for q in b["questoes"]}
        # o texto de Português não vale para Matemática, que não tem texto
        assert txt == {1: "t1", 2: "t1", 3: "t1", 4: None, 5: None, 6: "t6", 7: "t6"}, txt
        t1 = next(t for t in b["textos"] if t["id"] == "t1")
        assert "Louis Braille" in t1["conteudo"] and "PORTUGUESA" not in t1["conteudo"], t1


# dentro de tabela, a barra do rótulo do wikilink vai escapada (`\\|`): crua, o Obsidian a
# toma por divisória de coluna e a linha sai com uma coluna a mais
RE_BARRA_CRUA = re.compile(r"\[\[[^\]]*?(?<!\\)\|[^\]]*\]\]")


def tabela_com_barra_crua(md: str) -> list[str]:
    return [l for l in md.splitlines() if l.lstrip().startswith("|") and RE_BARRA_CRUA.search(l)]


def test_figura_vai_para_conferencia_e_o_resumo_diz_a_pagina():
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        q7 = s.banco()["questoes"][6]
        assert q7["conferencia"] == "revisar" and q7["motivos"] == ["figura"], q7
        assert q7["paginas"] == [3], q7["paginas"]
        resumo = (s.c / "_COMUM" / "11-BANCO-QUESTOES" / "00-BANCO.md").read_text(encoding="utf-8")
        assert f"[[{PROVA_A}.pdf|{PROVA_A}]], questão 7 (p. 3): figura" in resumo, resumo
        assert f"| [[{PROVA_A}.pdf\\|{PROVA_A}]] | treino |" in resumo, "na tabela, escapada"
        assert not tabela_com_barra_crua(resumo), tabela_com_barra_crua(resumo)
        assert "tipo: banco-de-questoes" in resumo and "concurso/bb/previsto" in resumo


def test_banco_existente_e_pulado():
    with cenario() as s:
        prova = s.prova()
        s.extrair(prova, "--aplicar")
        arq = s.c / "_COMUM" / "11-BANCO-QUESTOES" / f"{PROVA_A}.json"
        antes = sha_arquivo(arq)
        rc, out = s.extrair(prova, "--aplicar")
        assert rc == 0 and out["status"] == "PULADO" and "--forcar" in out["motivo"], out
        assert sha_arquivo(arq) == antes, "o banco não foi tocado"


def test_forcar_reextrai_com_backup_fora_do_vault_e_leva_o_vinculo():
    with cenario() as s:
        prova = s.prova()
        s.extrair(prova, "--aplicar")
        rc, out = s.vinculos([{"id": f"{PROVA_A}#4", "topico_id": "porcentagens",
                               "confianca": "alta"}], "--aplicar")
        assert rc == 0, out
        rc, out = s.extrair(prova, "--aplicar", "--forcar")
        assert rc == 0 and out["status"] == "REEXTRAIR", out
        assert out["vinculos_levados"] == 1 and out["vinculos_perdidos"] == [], out
        backup = Path(out["backup"].replace("~", str(Path.home()), 1))
        assert s.backup in backup.parents and backup.exists(), out["backup"]
        q4 = s.banco()["questoes"][3]
        assert q4["topico"]["topico_id"] == "porcentagens", q4


def test_backup_dentro_do_vault_e_recusado():
    with cenario() as s:
        prova = s.prova()
        s.extrair(prova, "--aplicar")
        rc, out = rodar(extrair_banco, "--concurso-dir", s.c, "--prova", prova, "--uso",
                        "treino", "--aplicar", "--forcar", "--backup-dir", s.c.parent / "bkp")
        assert rc == 2 and out["erro"] == "backup_dir_recusado", out


def _recusa(s: Cenario, prova: Path, uso: str = "treino") -> str:
    try:
        extrair_banco.extrair(s.c, prova, extrair_banco.gabarito_padrao(prova), uso,
                              datetime(2026, 12, 7))
    except simula_comum.ErroSimula as e:
        return e.codigo
    raise AssertionError("devia recusar")


def test_recusas_dizem_o_motivo():
    with cenario() as s:
        prova = s.prova()
        assert _recusa(s, prova, uso="simulado") == "uso_invalido"
        fora = s.raiz / f"{PROVA_A}.pdf"
        shutil.copy(prova, fora)
        shutil.copy(extrair_banco.gabarito_padrao(prova), extrair_banco.gabarito_padrao(fora))
        assert _recusa(s, fora) == "prova_fora_do_concurso"
        # gabarito do Agente de Tecnologia para a prova do Agente Comercial
        s.textos[f"{PROVA_A}-gabarito.pdf"] = gabarito(cargo="Escriturário – Agente de Tecnologia")
        assert _recusa(s, prova) == "par_divergente"
        s.textos[f"{PROVA_A}-gabarito.pdf"] = gabarito()
        # caderno sem "GABARITO n" na capa: a resposta sairia da tabela de outro caderno
        s.textos[f"{PROVA_A}.pdf"] = capa(caderno="")
        assert _recusa(s, prova) == "par_divergente"
        s.textos[f"{PROVA_A}.pdf"] = capa(banca="Quadrix | 2026")
        assert _recusa(s, prova) == "banca_nao_suportada"


def test_materia_que_nao_casa_fica_sem_materia():
    """"Atualidades do Mercado Financeiro" não está na matriz desta fixture: a questão fica
    sem matéria e vai para conferência — casar pelo parecido seria chutar."""
    with cenario() as s:
        prova = s.prova(nomes=("Língua Portuguesa", "Matemática",
                               "Atualidades do Mercado Financeiro"))
        rc, out = s.extrair(prova)
        assert rc == 0, out
        assert any("Atualidades do Mercado Financeiro" in a for a in out["avisos"]), out["avisos"]
        b = extrair_banco.extrair(s.c, prova, extrair_banco.gabarito_padrao(prova), "treino",
                                  datetime(2026, 12, 7))
        q6 = b["questoes"][5]
        assert q6["materia_id"] is None and "materia" in q6["motivos"], q6
        # a faixa é da capa, não da matriz: o texto-base da faixa continua sendo dela
        assert q6["texto"] == "t6", q6["texto"]


def test_mesma_questao_em_outra_prova_fica_marcada():
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        rc, out = s.extrair(s.prova(PROVA_B, versao="B"), "--aplicar")
        assert rc == 0 and len(out["duplicadas"]) == 7, out.get("duplicadas")
        q1 = s.banco(PROVA_B)["questoes"][0]
        assert q1["duplicada_de"] == f"{PROVA_A}#1", q1


# --------------------------------------------------------------------------- #
# vínculo
# --------------------------------------------------------------------------- #
def test_preparar_lista_os_topicos_do_mapa_e_deixa_a_anulada_de_fora():
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        rc, out = rodar(vincular, "preparar", "--concurso-dir", s.c)
        assert rc == 0, out
        ids = [q["id"] for q in out["questoes"]]
        assert f"{PROVA_A}#5" not in ids and len(ids) == 6, ids
        topicos = {m: [t["id"] for t in v["topicos"]] for m, v in out["materias"].items()}
        assert topicos["matematica"] == ["porcentagens", "razao-e-proporcao"], topicos
        assert topicos["vendas-e-negociacao"] == ["segmentacao-de-mercado",
                                                  "tecnicas-de-vendas"], topicos
        assert out["materias"]["vendas-e-negociacao"]["mapa"] == \
            f"{CARGO}/03-MAPAS-MATERIAS/08-vendas-e-negociacao.md", out["materias"]
        assert out["sem_mapa"] == [] and out["sem_materia"] == [], out


def test_topico_inventado_recusa_o_lote_inteiro():
    """Vínculo a tópico que não existe seria pior que nenhum: o lote inteiro volta, e o
    vínculo bom que veio junto também não é gravado."""
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        arq = s.c / "_COMUM" / "11-BANCO-QUESTOES" / f"{PROVA_A}.json"
        antes = sha_arquivo(arq)
        rc, out = s.vinculos([
            {"id": f"{PROVA_A}#4", "topico_id": "porcentagens", "confianca": "alta"},
            {"id": f"{PROVA_A}#6", "topico_id": "porcentagens", "confianca": "alta"},
            {"id": f"{PROVA_A}#99", "topico_id": "porcentagens", "confianca": "alta"},
            {"id": f"{PROVA_A}#1", "topico_id": "compreensao-de-textos"},
            {"id": f"{PROVA_A}#2", "topico_id": None}], "--aplicar")
        assert rc == 2 and out["erro"] == "vinculos_invalidos", out
        msg = out["mensagem"]
        assert "#6: o tópico 'porcentagens' não está no mapa de vendas-e-negociacao" in msg, msg
        assert "#99: questão não está no banco" in msg and "confiança" in msg, msg
        assert "#2: sem tópico e sem motivo" in msg, msg
        assert sha_arquivo(arq) == antes, "nada gravado"


def test_vinculo_grava_e_nao_revincula_sem_forcar():
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        lote = [{"id": f"{PROVA_A}#4", "topico_id": "porcentagens", "confianca": "alta"},
                {"id": f"{PROVA_A}#2", "topico_id": None, "motivo": "cobra vocabulário, "
                 "fora dos tópicos do mapa"}]
        rc, out = s.vinculos(lote)
        assert rc == 0 and out["aplicado"] is False and out["vinculos"] == 2, out
        assert s.banco()["questoes"][3]["topico"] is None, "sem --aplicar não grava"
        rc, out = s.vinculos(lote, "--aplicar")
        assert rc == 0 and out["aplicado"] is True, out
        q4, q2 = s.banco()["questoes"][3], s.banco()["questoes"][1]
        assert q4["topico"]["topico_id"] == "porcentagens" and q4["topico"]["por"] == "agente"
        assert q4["topico"]["mapa"] == "_COMUM/03-MAPAS-COMUNS/03-matematica.md", q4["topico"]
        assert q2["topico"]["topico_id"] is None and "vocabulário" in q2["topico"]["motivo"]
        outro = [{"id": f"{PROVA_A}#4", "topico_id": "razao-e-proporcao", "confianca": "media"}]
        rc, out = s.vinculos(outro, "--aplicar")
        assert rc == 0 and out["status"] == "PULADO" and out["pulados"] == [f"{PROVA_A}#4"], out
        assert s.banco()["questoes"][3]["topico"]["topico_id"] == "porcentagens"
        rc, out = s.vinculos(outro, "--aplicar", "--forcar")
        assert rc == 0 and out["backups"], out
        assert s.banco()["questoes"][3]["topico"]["topico_id"] == "razao-e-proporcao"


def test_resumo_editado_a_mao_nao_e_atropelado():
    with cenario() as s:
        s.extrair(s.prova(), "--aplicar")
        resumo = s.c / "_COMUM" / "11-BANCO-QUESTOES" / "00-BANCO.md"
        resumo.write_text(resumo.read_text(encoding="utf-8") + "\nAnotação minha.\n",
                          encoding="utf-8")
        rc, out = s.vinculos([{"id": f"{PROVA_A}#4", "topico_id": "porcentagens",
                               "confianca": "alta"}], "--aplicar")
        assert rc == 0 and out["resumo"]["status"] == "CONFLITO", out["resumo"]
        assert "Anotação minha." in resumo.read_text(encoding="utf-8")
        rc, out = rodar(resumo_banco, "--concurso-dir", s.c, "--aplicar", "--forcar",
                        "--backup-dir", s.backup)
        assert rc == 0 and out["aplicado"] and out.get("backup"), out
        assert "Anotação minha." not in resumo.read_text(encoding="utf-8")
        assert "| matematica | 2 | 0 | 0 | 0 | 1 |" in resumo.read_text(encoding="utf-8")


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

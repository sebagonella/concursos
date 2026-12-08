#!/usr/bin/env python3
"""Suíte do caderno em PDF (`caderno_pdf.py`). Roda standalone e com pytest.

O simulado é o que o `montar_simulado.py` grava a partir do banco do cenário de
`test_banco.py` (com o recorte real da questão de figura, quando há poppler). O PDF precisa
do `reportlab`, dependência opcional: sem ele, só a recusa é testada (o CI o instala).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))

import caderno_pdf                                          # noqa: E402
import recorte                                              # noqa: E402
from test_banco import CARGO, cenario, rodar                # noqa: E402
from test_simulado import PESSOA, montar, preparar          # noqa: E402


def gerar(s, *extra) -> tuple[int, dict]:
    return rodar(caderno_pdf, "--concurso-dir", s.c, "--cargo", CARGO, "--pessoa", PESSOA,
                 "--simulado", "SIM-01", "--backup-dir", s.backup, *extra)


def texto_do_pdf(pdf: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True,
                          text=True, check=True).stdout


def _pode() -> bool:
    if not caderno_pdf._reportlab():
        print("  (sem reportlab: o PDF não é testado aqui; o CI o instala)")
        return False
    if not shutil.which("pdftotext"):
        print("  (sem poppler: o texto do PDF não é conferido)")
        return False
    return True


def test_o_pdf_tem_todas_as_questoes_as_alternativas_os_recortes_e_a_folha():
    if not _pode():
        return
    with cenario() as s:
        pd = preparar(s)
        assert montar(s, "--aplicar")[0] == 0
        sim = pd / "simulados" / "SIM-01"
        n = len(json.loads((sim / "simulado.json").read_text(encoding="utf-8"))["questoes"])
        rc, out = gerar(s)
        assert rc == 0 and out["estado"] == "NOVO" and not out["aplicado"], out
        assert not (sim / "caderno.pdf").exists(), "sem --aplicar nada é gravado"
        rc, out = gerar(s, "--aplicar")
        assert rc == 0 and out["aplicado"] and out["questoes"] == n, out
        texto = texto_do_pdf(sim / "caderno.pdf")
        # cada questão do caderno, com o número, e cada alternativa que ele escreve
        cad = (sim / "caderno.md").read_text(encoding="utf-8")
        for k in range(1, n + 1):
            assert re.search(rf"(?m)^\s*{k}\.\s", texto), f"questão {k} fora do PDF"
        alternativas = re.findall(r"(?m)^- \(([A-E])\) (.{1,30})", cad)
        assert alternativas
        for letra, inicio in alternativas:
            assert f"({letra})" in texto and inicio.split()[0] in texto, (letra, inicio)
        # a folha, na última página, com as n questões e o jeito de mandar por mensagem
        ultima = texto.split("\f")[-2] if texto.endswith("\f") else texto.split("\f")[-1]
        assert "Folha de respostas — SIM-01" in ultima and "1A 2C 3-" in ultima, ultima[:400]
        assert all(re.search(rf"\b{k:02d}\b", ultima) for k in range(1, n + 1))
        # os recortes vão como imagem: um por embed do caderno
        if recorte.disponivel() and shutil.which("pdfimages"):
            embeds = cad.count("![[")
            lista = subprocess.run(["pdfimages", "-list", str(sim / "caderno.pdf")],
                                   capture_output=True, text=True).stdout.splitlines()[2:]
            assert embeds >= 1 and len([l for l in lista if " image " in l]) == embeds, (embeds, lista)
        assert "[[" not in texto, "wikilink cru no PDF"


def test_o_pdf_nao_le_o_banco_onde_esta_o_gabarito():
    """O PDF sai igual sem a pasta do banco: ele lê só o caderno e os recortes da pessoa,
    e por isso não tem como levar a resposta certa."""
    if not _pode():
        return
    with cenario() as s:
        preparar(s)
        assert montar(s, "--aplicar")[0] == 0
        _, com_banco = gerar(s)
        banco = s.c / "_COMUM" / "11-BANCO-QUESTOES"
        shutil.move(str(banco), str(s.backup / "banco-fora"))
        rc, sem_banco = gerar(s, "--aplicar")
        assert rc == 0 and sem_banco["aplicado"], sem_banco
        assert sem_banco["caderno_sha256"] == com_banco["caderno_sha256"]
        assert sem_banco["bytes"] == com_banco["bytes"], "o banco mudou o PDF"


def test_pdf_existente_igual_fica_e_o_desatualizado_so_muda_com_forcar():
    if not _pode():
        return
    with cenario() as s:
        pd = preparar(s)
        assert montar(s, "--aplicar")[0] == 0
        sim = pd / "simulados" / "SIM-01"
        assert gerar(s, "--aplicar")[0] == 0
        antes = (sim / "caderno.pdf").read_bytes()
        rc, out = gerar(s, "--aplicar")
        assert rc == 0 and out["estado"] == "IGUAL" and not out["aplicado"], out
        with (sim / "caderno.md").open("a", encoding="utf-8") as f:
            f.write("\nUma linha a mais.\n")
        rc, out = gerar(s, "--aplicar")
        assert rc == 1 and out["estado"] == "DESATUALIZADO" and not out["aplicado"], out
        assert (sim / "caderno.pdf").read_bytes() == antes, "o PDF existente foi tocado"
        rc, out = gerar(s, "--aplicar", "--forcar")
        assert rc == 0 and out["estado"] == "SUBSTITUIR" and out["aplicado"], out
        copia = Path(out["backup"]["backup"])
        assert copia.read_bytes() == antes and s.backup in copia.parents, out["backup"]
        assert "Uma linha a mais." in texto_do_pdf(sim / "caderno.pdf")


def test_sem_reportlab_recusa_e_nao_grava():
    with cenario() as s:
        pd = preparar(s)
        assert montar(s, "--aplicar")[0] == 0
        original = caderno_pdf._reportlab
        caderno_pdf._reportlab = lambda: False
        try:
            rc, out = gerar(s, "--aplicar")
        finally:
            caderno_pdf._reportlab = original
        assert rc == 2 and out["erro"] == "sem_reportlab" and not out["aplicado"], out
        assert not (pd / "simulados" / "SIM-01" / "caderno.pdf").exists()


def test_recusas_dizem_o_motivo():
    with cenario() as s:
        preparar(s)
        rc, out = gerar(s)
        assert rc == 2 and out["erro"] == "simulado_desconhecido", out
        rc, out = rodar(caderno_pdf, "--concurso-dir", s.c, "--cargo", CARGO, "--pessoa", PESSOA,
                        "--simulado", "SIM-1")
        assert rc == 2 and out["erro"] == "simulado_invalido", out


def test_helvetica_lista_o_que_nao_desenha():
    cad = {"blocos": [{"tipo": "paragrafo", "texto": "Seja x ≤ √2 — “ok”"},
                      {"tipo": "texto_base", "linhas": ["a → b"]}]}
    assert caderno_pdf.sem_fonte(cad) == ["→", "√", "≤"]


# um texto-base como o leitor da Cesgranrio o entrega: a coluna da prova, linha a linha
LINHAS_DO_TEXTO = [
    "A história do método braile",
    "1  Ler no escuro. Quem já tentou sabe que é im-",
    "possível. Uma sovela escapou-",
    "lhe da mão (1808-",
    "1873).",
    "1821, aos 12 anos, conheceu o dia-",
    "a-dia da escola; o dia-a-dia era duro.",
    "2  Kids  need  to  have  money  of  their  own.",
    "ATANES, Silvio. Super Interessante. Disponível em: https://",
    "super.abril.com.br/historia/. Acesso em: 23 out. 2022.",
]


def test_texto_base_vai_por_paragrafo_numerado_com_titulo_e_credito():
    est = caderno_pdf.estruturar_texto(LINHAS_DO_TEXTO, True)
    assert est["titulo"] == "A história do método braile"
    assert est["paragrafos"] == [
        (1, "Ler no escuro. Quem já tentou sabe que é impossível. Uma sovela escapou-lhe da mão "
            "(1808-1873). 1821, aos 12 anos, conheceu o dia-a-dia da escola; o dia-a-dia era duro."),
        (2, "Kids need to have money of their own."),
    ], est["paragrafos"]
    assert est["credito"] == ("ATANES, Silvio. Super Interessante. Disponível em: "
                              "https://super.abril.com.br/historia/. Acesso em: 23 out. 2022.")


def test_texto_base_fica_por_linha_quando_a_questao_cita_a_linha_ou_nao_ha_paragrafos():
    assert caderno_pdf.estruturar_texto(LINHAS_DO_TEXTO, False) is None
    sem_numero = [l for l in LINHAS_DO_TEXTO if not l[:2].strip().isdigit() or "," in l[:5]]
    assert caderno_pdf.estruturar_texto(sem_numero, True) is None
    # "1821, aos 12 anos" começa com número, mas não é a marca do parágrafo 2
    assert len(caderno_pdf.estruturar_texto(LINHAS_DO_TEXTO, True)["paragrafos"]) == 2
    assert caderno_pdf.RE_CITA_LINHA.search("Na linha 5 do texto") and \
        not caderno_pdf.RE_CITA_LINHA.search("No parágrafo 3 do texto")


def test_link_vira_rotulo_e_markdown_vira_estilo():
    t = caderno_pdf._inline("Marque na [[a/b/folha-de-respostas|folha]] *(da prova)* **já** & <x>")
    assert t == "Marque na folha <i>(da prova)</i> <b>já</b> &amp; &lt;x&gt;", t
    assert caderno_pdf._inline("veja [[a/b/caderno]]") == "veja caderno"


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

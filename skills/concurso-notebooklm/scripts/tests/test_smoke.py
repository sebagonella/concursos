#!/usr/bin/env python3
"""
test_smoke.py - Smoke tests da skill concurso-notebooklm (camada de contrato).

Roda com pytest ou standalone:
    python scripts/tests/test_smoke.py

A suíte inteira passa SEM a `notebooklm-py` instalada — o `install.sh` roda os
testes logo depois de copiar a skill, então depender da biblioteca aqui quebraria a
instalação de quem só quer o modo manual. Nada neste arquivo importa `notebooklm`.

Os pacotes usados como fixture são gerados pelo `notebooklm_pack.py` DE VERDADE,
nunca escritos à mão: fixture que inventa o que o gerador não produz é teste que se
autoconfirma — já aconteceu duas vezes neste repo.

Os módulos que nasceram na 0.7.0 (`recursos_notebooklm`, `contas`) são importados
DENTRO dos testes, não no topo: assim a suíte carrega contra a árvore de uma versão
anterior e cada teste falha por conta própria — que é como se confere que um teste
novo reprova o código antigo.
"""
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import executor as exe_mod        # noqa: E402
import pacote as pac_mod          # noqa: E402
import plano as plano_mod         # noqa: E402
import porta as porta_mod         # noqa: E402

CLI_FALSA = Path(__file__).resolve().with_name("cli_falsa.py")
SEIS = ("audio", "video", "mapa_mental", "cartoes", "teste", "relatorio")


# --------------------------------------------------------------------------- #
# fixture: pacote gerado pela concurso-aprofunda real
# --------------------------------------------------------------------------- #
def _da_irma(skill: str, *partes: str) -> Path | None:
    """Um arquivo de outra skill do repositório, ou None quando esta foi instalada
    sem ela.

    parents: [0]=tests [1]=scripts [2]=concurso-notebooklm [3]=skills [4]=repo.
    Mesmo precedente de `test_copia_do_aprofundamento_id_nao_divergiu`.
    """
    aqui = Path(__file__).resolve()
    rel = Path(skill).joinpath(*partes)
    return next((c for c in (aqui.parents[3] / rel, aqui.parents[4] / "skills" / rel)
                 if c.exists()), None)


def _gerador() -> Path | None:
    """O `notebooklm_pack.py` da skill irmã, quando as duas convivem."""
    return _da_irma("concurso-aprofunda", "scripts", "notebooklm_pack.py")


def _montar_pacote(d: Path, com_leis: bool = False) -> Path | None:
    """Gera um pacote de verdade e devolve o caminho. None se a irmã não existe."""
    ger = _gerador()
    if ger is None:
        return None
    pasta = d / "assuntos" / "populacao-situacao-rua" / "padrao--dec-7053"
    pasta.mkdir(parents=True, exist_ok=True)
    corpo = "O art. 1º do Decreto 7053 institui a política.\n"
    (pasta / "populacao-situacao-rua--padrao--dec-7053--X_2026.md").write_text(
        '---\ntitle: "População em Situação de Rua"\n'
        'aprofundamento: "padrao--dec-7053"\nnivel: padrao\n'
        'fontes: "Decreto 7.053/2009"\nstatus: concluido\n---\n' + corpo,
        encoding="utf-8")
    cmd = [sys.executable, str(ger), "--assuntos-dir", str(d / "assuntos"),
           "--concurso", "X_2026", "--materia", "Específicos"]
    if com_leis:
        leis = d / "leis"
        leis.mkdir(exist_ok=True)
        (leis / "decreto-7053-2009-populacao-rua.pdf").write_bytes(b"%PDF-1.4\n")
        cmd += ["--leis-dir", str(leis)]
    subprocess.run(cmd, capture_output=True, text=True)
    return pasta / "_fonte-notebooklm.md"


def _montar_materia(d: Path, aprofundamentos: list) -> Path | None:
    """Vários pacotes de verdade numa matéria — `[(assunto, "nivel--fonte"), …]`.

    Devolve a pasta `assuntos`, ou None se a skill irmã não existe. Os pacotes saem
    do `notebooklm_pack.py`, como em `_montar_pacote`: nada escrito à mão.
    """
    ger = _gerador()
    if ger is None:
        return None
    raiz = d / "assuntos"
    for assunto, aprof in aprofundamentos:
        pasta = raiz / assunto / aprof
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{assunto}--{aprof}--X_2026.md").write_text(
            f'---\ntitle: "{assunto.title()}"\naprofundamento: "{aprof}"\n'
            f'nivel: {aprof.split("--")[0]}\nfontes: "Pestana"\nstatus: concluido\n---\n'
            f"Resumo de {assunto}.\n", encoding="utf-8")
    subprocess.run([sys.executable, str(ger), "--assuntos-dir", str(raiz),
                    "--concurso", "X_2026", "--materia", "Português"],
                   capture_output=True, text=True)
    return raiz


def _tirar_arquivos(caminho: Path) -> None:
    """Garante o pacote SEM as chaves `arquivo_*`, que é como ele sai do gerador
    desde a concurso-aprofunda 0.21.0. O resto fica byte a byte."""
    linhas = caminho.read_text(encoding="utf-8").split("\n")
    caminho.write_text("\n".join(x for x in linhas if not x.startswith("arquivo_")),
                       encoding="utf-8")


def _declarar_arquivo(caminho: Path, chave: str, nome: str) -> None:
    """Põe no frontmatter uma chave `arquivo_*`, como o pacote de ANTES da 0.21.0 a
    trazia — é o que ainda existe num vault que não foi regenerado."""
    txt = caminho.read_text(encoding="utf-8")
    cabeca, resto = txt.split("\n---\n", 1)
    caminho.write_text(f'{cabeca}\n{chave}: "{nome}"\n---\n{resto}', encoding="utf-8")


def _midia_antiga(pac, prefixo: str, ext: str) -> str:
    """O nome que a mídia baixada tinha, pela convenção: `{prefixo}-{nota do assunto}`."""
    nota = next(f for f in pac.fontes if f.lower().endswith(".md"))
    return f"{prefixo}-{nota[:-3]}{ext}"


def _link(nb: str, artefato: str = "") -> str:
    """O endereço como a skill o monta — sem repetir host nos testes."""
    return plano_mod.url_do_recurso(nb, artefato)[0]


def _cli_falsa(d: Path, roteiro: dict | None = None):
    """Um `notebooklm` de mentira no disco: `(executavel, pasta_de_estado)`.

    Devolve `(None, None)` onde não dá para executar arquivo do diretório temporário
    (tmp montado `noexec`) — o teste então se abstém, como faz sem a skill irmã.
    """
    estado = d / "cli-falsa"
    estado.mkdir(exist_ok=True)
    (estado / "roteiro.json").write_text(json.dumps(roteiro or {}), encoding="utf-8")
    exe = d / "notebooklm-falso"
    exe.write_text(
        "#!/bin/sh\n"
        f"NLM_FALSA_DIR={shlex.quote(str(estado))} exec {shlex.quote(sys.executable)} "
        f'{shlex.quote(str(CLI_FALSA))} "$@"\n', encoding="utf-8")
    exe.chmod(0o755)
    try:
        subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30)
    except OSError:
        return None, None
    (estado / "chamadas.jsonl").unlink(missing_ok=True)     # a sondagem não conta
    return str(exe), estado


def _chamadas(estado: Path, *prefixo: str) -> list:
    """Os argv que o executável falso recebeu e que começam por `prefixo`."""
    log = estado / "chamadas.jsonl"
    if not log.is_file():
        return []
    todos = [json.loads(linha)["argv"] for linha in log.read_text(encoding="utf-8").splitlines()]
    return [a for a in todos if tuple(a[:len(prefixo)]) == prefixo]


def _cli(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / script), *args],
                          capture_output=True, text=True)


def _sidecar(pasta: Path) -> dict:
    return json.loads((pasta / exe_mod.SIDECAR).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# a tabela dos recursos é a da concurso-aprofunda
# --------------------------------------------------------------------------- #
def test_copia_dos_recursos_notebooklm_nao_divergiu():
    """A tabela dos seis recursos, a regra do endereço e os estados são compartilhados
    por CÓPIA: as skills se instalam separadas. Se a cópia divergir, a automação
    passa a gravar chave que o site não lê, ou endereço que o `registrar_recurso.py`
    recusaria. A comparação começa no fim do docstring (imports incluídos), porque a
    cópia tem cabeçalho próprio dizendo que é cópia — o mesmo corte que as suítes da
    `concurso-aprofunda` e da `concurso-publica` usam."""
    copia = ROOT / "recursos_notebooklm.py"
    assert "CÓPIA SINCRONIZADA" in copia.read_text(encoding="utf-8")
    fonte = _da_irma("concurso-aprofunda", "scripts", "recursos_notebooklm.py")
    if fonte is None:
        return                      # skill instalada sem a irmã: nada a comparar

    def corpo(p):
        txt = p.read_text(encoding="utf-8")
        return txt[txt.index('"""\nimport re\n'):]

    assert "RECURSOS = (" in corpo(copia) and "def link_invalido" in corpo(copia)
    assert corpo(copia) == corpo(fonte), (
        "recursos_notebooklm.py divergiu entre concurso-aprofunda e concurso-notebooklm; "
        "edite o original e copie por cima")


def test_todo_recurso_da_tabela_e_automatizado_ou_manual_com_razao():
    """Recurso novo na tabela não pode ficar num limbo: ou a automação o gera, ou
    ela o recusa dizendo por quê. E a razão do manual aponta o caminho que sobra."""
    import recursos_notebooklm as rnb
    assert set(plano_mod.GERAVEIS) | set(plano_mod.MANUAIS) == set(rnb.CHAVES)
    assert not set(plano_mod.GERAVEIS) & set(plano_mod.MANUAIS)
    assert set(plano_mod.GERAVEIS) == set(porta_mod.SUBCOMANDO), \
        "recurso automatizado sem subcomando na porta (ou o contrário)"
    assert set(porta_mod.TIPO_DA_CLI.values()) == set(rnb.CHAVES), \
        "a listagem do notebook tem de reconhecer os seis recursos, o manual incluído"


# --------------------------------------------------------------------------- #
# pacote.py — leitura
# --------------------------------------------------------------------------- #
def test_le_o_nome_do_notebook_e_os_links_do_frontmatter():
    """São contrato, não prosa: extrair identificador de texto corrido foi o que
    fez o roteiro do mapa mental e o do relatório chegarem vazios ao site."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        assert p.nome_notebook == "X_2026 — População em Situação de Rua — padrao--dec-7053", \
            p.nome_notebook
        assert [p.link_de(c) for c in SEIS] == [""] * 6, "pacote novo nasce sem link"
        assert p.status == "nao-criado" and p.url == "" and p.notebook_id == ""
        assert p.nivel == "padrao"


def test_extrai_um_prompt_por_recurso():
    """Os seis, pelas chaves da tabela — as mesmas do `notebooklm_link_*`."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        assert set(p.prompts) == set(SEIS), p.prompts.keys()
        for chave, texto in p.prompts.items():
            assert texto.strip(), f"{chave} com prompt vazio"
        assert len(set(p.prompts.values())) == 6, "duas seções deram o mesmo prompt"


def test_pacote_do_formato_anterior_continua_legivel():
    """O vault tem pacotes de antes dos seis recursos: quatro seções, com outros
    títulos ("Podcast (Audio Overview)", "Report (Relatório / Guia de estudos)") e
    sem chave de link. O que eles têm é lido; o que não têm vira motivo no plano,
    nunca prompt de outro recurso."""
    fixture = _da_irma("concurso-aprofunda", "scripts", "tests", "fixture-pacote-0.18.0.md")
    if fixture is None:
        return
    with tempfile.TemporaryDirectory() as d:
        caminho = Path(d) / "_fonte-notebooklm.md"
        caminho.write_bytes(fixture.read_bytes())
        p = pac_mod.ler(caminho)
        assert set(p.prompts) == {"audio", "video", "mapa_mental", "relatorio"}, p.prompts.keys()
        tarefas, pulados = plano_mod.planejar(p, plano_mod.parse_recursos("tudo"))
        assert {t.tipo for t in tarefas} == {"audio", "video", "relatorio"}
        assert {k for k, _ in pulados} == {"cartoes", "teste"}
        assert all("prompt" in m for _, m in pulados), pulados


def test_o_prompt_usado_e_o_do_pacote_byte_a_byte():
    """Reescrever o prompt aqui criaria duas versões do mesmo texto: a que o usuário
    copia no site e a que a automação envia — e elas divergiriam em silêncio."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        bruto = caminho.read_text(encoding="utf-8")
        assert p.prompts["audio"] in bruto
        # e ancora na nota do vault, como a concurso-aprofunda garante
        assert "populacao-situacao-rua--padrao--dec-7053--X_2026.md" in p.prompts["audio"]


def test_comentario_do_template_nao_vira_campo():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        assert not any(k.startswith("#") for k in p.campos), p.campos


def test_pacote_sem_frontmatter_falha_alto():
    """Seguir em frente criaria um notebook sem saber para qual assunto."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "_fonte-notebooklm.md"
        f.write_text("# só um título\n", encoding="utf-8")
        try:
            pac_mod.ler(f)
        except ValueError:
            return
        raise AssertionError("deveria ter recusado o pacote sem frontmatter")


# --------------------------------------------------------------------------- #
# pacote.py — fontes
# --------------------------------------------------------------------------- #
def test_fonte_ausente_vira_pendencia_nomeada():
    """Nunca subir de menos em silêncio: o notebook ficaria sem a lei e ninguém veria."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d), com_leis=True)
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        existentes, faltando = pac_mod.resolver_fontes(p, leis_dir=None)
        assert len(existentes) == 1, "a nota do assunto está ao lado do pacote"
        assert faltando == ["decreto-7053-2009-populacao-rua.pdf"], faltando


def test_fontes_resolvem_com_a_pasta_de_leis():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _montar_pacote(d, com_leis=True)
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        existentes, faltando = pac_mod.resolver_fontes(p, leis_dir=d / "leis")
        assert not faltando, faltando
        assert len(existentes) == 2 and all(x.is_file() for x in existentes)


# --------------------------------------------------------------------------- #
# pacote.py — escrita
# --------------------------------------------------------------------------- #
def test_gravar_campos_preserva_o_resto_byte_a_byte():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        antes = caminho.read_text(encoding="utf-8")
        pac_mod.gravar_campos(caminho, {"notebooklm_status": "criado"})
        depois = caminho.read_text(encoding="utf-8")
        assert depois != antes
        # sem aspas, como o template a escreve e como o registrar_recurso.py a grava
        assert "\nnotebooklm_status: criado\n" in depois
        # o corpo (tudo depois do frontmatter) não pode ter mudado
        assert antes.split("\n---\n", 1)[1] == depois.split("\n---\n", 1)[1]


def test_gravar_campos_acrescenta_chave_que_ainda_nao_existe():
    """`notebooklm_id` nasce na primeira execução da automação."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "abc-123"})
        assert pac_mod.ler(caminho).notebook_id == "abc-123"


def test_gravar_campos_nao_deixa_arquivo_temporario():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {"notebooklm_status": "criado"})
        assert not list(caminho.parent.glob(".tmp-*")), "sobrou temporário"


def test_o_que_a_automacao_grava_sobrevive_a_regeracao_do_pacote():
    """O laço completo: a automação escreve, a concurso-aprofunda regera, e o dado
    continua lá. É o contrato que a 0.7.1 da skill irmã passou a garantir — e que
    desde a 0.19.0 dela vale para o link de cada recurso."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _montar_pacote(d)
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {
            "notebooklm_id": "abc-123",
            "notebooklm_url": plano_mod.url_do_notebook("abc-123"),
            "notebooklm_status": "gerando"})
        r = pac_mod.registrar_link(caminho, "video", _link("abc-123", "art-9"))
        assert r["estado"] == "registrado", r
        _montar_pacote(d)                      # regera por cima
        p = pac_mod.ler(caminho)
        assert p.notebook_id == "abc-123", "o id do notebook"
        assert p.url.endswith("/abc-123"), "a URL"
        assert p.status == "gerando", "o status"
        assert p.link_de("video") == _link("abc-123", "art-9"), "o link do recurso"


def test_registrar_link_muda_uma_linha_so():
    """Escrita atômica, e só a linha da chave tocada: comentário, ordem das chaves e
    o corpo inteiro (onde o usuário pode ter anotado) ficam como estavam."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        antes = caminho.read_text(encoding="utf-8")
        link = _link("nb-1", "art-1")
        r = pac_mod.registrar_link(caminho, "video", link)
        assert r["estado"] == "registrado" and r["link"] == link, r
        depois = caminho.read_text(encoding="utf-8")
        mudou = [(a, b) for a, b in zip(antes.split("\n"), depois.split("\n")) if a != b]
        assert mudou == [('notebooklm_link_video: ""', f'notebooklm_link_video: "{link}"')], mudou
        assert len(antes.split("\n")) == len(depois.split("\n"))
        assert not list(caminho.parent.glob(".tmp-*")), "sobrou temporário"
        assert not list(caminho.parent.glob("*.bak")), "backup sem ter sobrescrito nada"


def test_link_diferente_nao_e_trocado_sem_forcar():
    """Preservar trabalho do usuário: o link que está lá pode ser o certo. Pula,
    devolve os dois endereços, e só `forcar` troca — com backup que nunca apaga
    backup."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        a, b, c = (_link("nb-1", x) for x in ("art-a", "art-b", "art-c"))
        pac_mod.registrar_link(caminho, "audio", a)

        r = pac_mod.registrar_link(caminho, "audio", b)
        assert r["estado"] == "pulado", r
        assert (r["link_registrado"], r["link_recusado"]) == (a, b), r
        assert pac_mod.ler(caminho).link_de("audio") == a, "o link foi trocado sem --forcar"
        assert not list(caminho.parent.glob("*.bak"))

        r = pac_mod.registrar_link(caminho, "audio", b, forcar=True)
        assert r["estado"] == "substituido" and r["link_anterior"] == a, r
        bak = caminho.with_name(caminho.name + ".bak")
        assert r["backup"] == bak.name and bak.is_file()
        assert f'notebooklm_link_audio: "{a}"' in bak.read_text(encoding="utf-8")
        assert pac_mod.ler(caminho).link_de("audio") == b

        r = pac_mod.registrar_link(caminho, "audio", c, forcar=True)
        assert r["backup"] == caminho.name + ".2.bak", r
        assert f'notebooklm_link_audio: "{a}"' in bak.read_text(encoding="utf-8"), \
            "o segundo --forcar apagou o backup do original"


def test_os_dois_hosts_da_tabela_sao_o_mesmo_endereco():
    """O antigo redireciona para o novo: o link que o usuário copiou do navegador e
    o que a automação monta não são "outro link" só por causa do host. Tratá-los
    como diferentes faria toda conferência de pacote registrado à mão virar conflito."""
    import recursos_notebooklm as rnb
    novo, antigo = (f"https://{h}/notebook/nb-1?artifactId=art-1" for h in rnb.HOSTS_NOTEBOOKLM)
    assert pac_mod.mesmo_endereco(novo, antigo)
    assert not pac_mod.mesmo_endereco(novo, novo.replace("art-1", "art-2"))
    assert not pac_mod.mesmo_endereco(novo, "https://evil.example/notebook/nb-1?artifactId=art-1")
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.registrar_link(caminho, "audio", antigo)
        r = pac_mod.registrar_link(caminho, "audio", novo)
        assert r["estado"] == "inalterado", r
        assert pac_mod.ler(caminho).link_de("audio") == antigo, "reescreveu o que já servia"


def test_endereco_fora_da_regra_nao_e_gravado():
    """A regra é a MESMA de quem grava à mão e de quem publica (`link_invalido`)."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        antes = caminho.read_bytes()
        for ruim in ("", "http://notebooklm.google.com/notebook/x",
                     "https://evil.example/notebook/x",
                     "https://notebooklm.google.com.evil.example/notebook/x",
                     'https://notebooklm.google.com/notebook/x" injetado: "1'):
            r = pac_mod.registrar_link(caminho, "audio", ruim)
            assert r["estado"] == "recusado" and r["motivo"], (ruim, r)
        assert caminho.read_bytes() == antes


def test_chave_de_link_repetida_e_erro_nao_palpite():
    """Dois valores para a mesma chave: cada leitor escolheria um, e gravar em
    qualquer dos dois seria adivinhar qual o usuário quis manter."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        txt = caminho.read_text(encoding="utf-8")
        caminho.write_text(txt.replace(
            'notebooklm_link_audio: ""',
            f'notebooklm_link_audio: ""\nnotebooklm_link_audio: "{_link("nb-9", "x")}"'),
            encoding="utf-8")
        antes = caminho.read_bytes()
        r = pac_mod.registrar_link(caminho, "audio", _link("nb-1", "art-1"))
        assert r["estado"] == "erro" and "2 vezes" in r["motivo"], r
        assert caminho.read_bytes() == antes


def test_pacote_antigo_ganha_a_chave_de_link_junto_do_endereco():
    """O pacote de antes dos seis recursos não tem `notebooklm_link_*`. A chave nova
    entra logo depois do endereço do notebook — onde o template de hoje a põe —, e
    não no fim do frontmatter, misturada aos `arquivo_*`."""
    fixture = _da_irma("concurso-aprofunda", "scripts", "tests", "fixture-pacote-0.18.0.md")
    if fixture is None:
        return
    with tempfile.TemporaryDirectory() as d:
        caminho = Path(d) / "_fonte-notebooklm.md"
        caminho.write_bytes(fixture.read_bytes())
        pac_mod.registrar_link(caminho, "audio", _link("nb-1", "a"))
        pac_mod.registrar_link(caminho, "video", _link("nb-1", "v"))
        linhas = caminho.read_text(encoding="utf-8").split("\n")
        i = linhas.index('notebooklm_url: ""')
        assert linhas[i + 1].startswith("notebooklm_link_audio:"), linhas[i:i + 3]
        assert linhas[i + 2].startswith("notebooklm_link_video:"), linhas[i:i + 3]
        p = pac_mod.ler(caminho)
        assert p.link_de("audio") and p.link_de("video")


# --------------------------------------------------------------------------- #
# plano.py — o que gerar
# --------------------------------------------------------------------------- #
def test_sem_pedido_nao_ha_recurso_padrao():
    """`None`, e não uma lista com o áudio dentro: até a 0.6.0 o padrão era um
    podcast por pacote, e consultar a matéria gastava a cota do dia."""
    assert plano_mod.parse_recursos(None) is None
    assert plano_mod.parse_recursos("") is None
    assert plano_mod.parse_recursos("  ") is None


def test_nada_e_pedido_de_notebook_sem_recurso():
    assert plano_mod.parse_recursos("nada") == []


def test_tudo_cobre_os_recursos_automatizados():
    tipos = [t for t, _ in plano_mod.parse_recursos("tudo")]
    assert set(tipos) == {"audio", "video", "relatorio", "cartoes", "teste"}
    assert "mapa_mental" not in tipos, "mapa mental continua manual"


def test_variante_explicita_vence_o_padrao():
    assert plano_mod.parse_recursos("audio:debate,relatorio, cartoes") == [
        ("audio", "debate"), ("relatorio", "custom"), ("cartoes", "")]


def test_mapa_mental_e_recusado_com_a_razao():
    """Recusar explicando é diferente de ignorar: o usuário pediu e merece saber
    por que não vai acontecer — e por onde ir."""
    for pedido in ("mapa-mental", "mapa_mental", "audio,mapa_mental"):
        try:
            plano_mod.parse_recursos(pedido)
        except plano_mod.RecursoInvalido as e:
            assert "--instructions" in str(e) and "--no-wait" in str(e), \
                "a razão técnica precisa aparecer"
            assert "à mão" in str(e) and "Mapa mental (Mind Map)" in str(e), \
                "e o prompt do pacote também"
            assert "registrar_recurso.py" in str(e) and "--recurso mapa_mental" in str(e), \
                "e como registrar o link"
            continue
        raise AssertionError(f"{pedido!r} deveria ser recusado")


def test_recurso_desconhecido_lista_os_validos():
    try:
        plano_mod.parse_recursos("infografico")
    except plano_mod.RecursoInvalido as e:
        assert all(c in str(e) for c in plano_mod.GERAVEIS), str(e)
        return
    raise AssertionError("deveria recusar recurso desconhecido")


def test_nome_antigo_do_recurso_diz_o_nome_de_hoje():
    """`podcast` e `report` eram os nomes do `--midias`. Não viram apelido — duas
    palavras para a mesma chave é como a tabela deixa de ser uma só —, mas o erro
    não deixa o usuário adivinhando."""
    for antigo, novo in (("podcast", "audio"), ("report:custom", "relatorio")):
        try:
            plano_mod.parse_recursos(antigo)
        except plano_mod.RecursoInvalido as e:
            assert f"`{novo}`" in str(e), str(e)
            continue
        raise AssertionError(f"{antigo!r} deveria ser recusado")


def test_variante_desconhecida_lista_as_validas():
    try:
        plano_mod.parse_recursos("audio:epico")
    except plano_mod.RecursoInvalido as e:
        assert "deep-dive" in str(e), str(e)
    else:
        raise AssertionError("deveria recusar variante desconhecida")
    try:
        plano_mod.parse_recursos("teste:hard")
    except plano_mod.RecursoInvalido as e:
        assert "não tem variante" in str(e), str(e)
    else:
        raise AssertionError("teste não tem variante")


def test_recurso_repetido_e_erro():
    try:
        plano_mod.parse_recursos("audio:brief,audio:debate")
    except plano_mod.RecursoInvalido:
        return
    raise AssertionError("pedir o mesmo recurso duas vezes deveria falhar")


def test_tarefa_carrega_o_prompt_e_nao_tem_nome_de_arquivo():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(p, [("audio", "deep-dive"), ("teste", "")])
        assert [t.rotulo for t in tarefas] == ["audio:deep-dive", "teste"]
        assert tarefas[0].prompt == p.prompts["audio"]
        assert not hasattr(tarefas[0], "arquivo"), "não há mais arquivo a nomear"


# --------------------------------------------------------------------------- #
# plano.py — "já feito" não pode queimar cota
# --------------------------------------------------------------------------- #
def test_link_registrado_conta_como_feito():
    """O recurso gerado À MÃO no Estúdio e registrado com o `registrar_recurso.py`
    não tem arquivo nenhum na pasta. Até a 0.6.0 só arquivo contava: a automação
    gerava de novo um recurso que o site já exibia."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.registrar_link(caminho, "audio", _link("nb-manual", "feito-a-mao"))
        p = pac_mod.ler(caminho)
        tarefas, pulados = plano_mod.planejar(p, [("audio", "deep-dive"), ("video", "explainer")])
        assert [t.tipo for t in tarefas] == ["video"], "o áudio com link foi pedido de novo"
        assert pulados == [("audio", "link já registrado no pacote")], pulados
        # --forcar regera, e a tarefa sai marcada: o link novo vai substituir o antigo
        tarefas, _ = plano_mod.planejar(p, [("audio", "deep-dive")], forcar=True)
        assert [(t.tipo, t.forcado) for t in tarefas] == [("audio", True)]


def test_midia_antiga_na_pasta_conta_como_feito():
    """Vault ainda não migrado: a mídia baixada pela automação anterior está na
    pasta e o pacote não tem link. Ela prova que o recurso existe no notebook."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        nome = _midia_antiga(p, "podcast", ".m4a")
        (p.pasta / nome).write_bytes(b"x")
        tarefas, pulados = plano_mod.planejar(p, [("audio", "deep-dive")])
        assert not tarefas
        assert pulados[0][0] == "audio" and nome in pulados[0][1]
        assert "nlm_conferir.py" in pulados[0][1], "o motivo tem de dizer o que fazer"
        tarefas, _ = plano_mod.planejar(p, [("audio", "deep-dive")], forcar=True)
        assert len(tarefas) == 1


def test_extensao_diferente_da_declarada_ainda_conta_como_feito():
    """O container real do download podia não ser o declarado. Regerar por causa
    disso queimaria quota do dia à toa. O nome declarado só existe em pacote de
    antes da concurso-aprofunda 0.21.0 — e é ele, não o da convenção, que vale aqui."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        _declarar_arquivo(caminho, "arquivo_podcast", "podcast-nome-de-antes.m4a")
        p = pac_mod.ler(caminho)
        assert p.campos["arquivo_podcast"] == "podcast-nome-de-antes.m4a"
        (p.pasta / "podcast-nome-de-antes.MP3").write_bytes(b"x")
        tarefas, pulados = plano_mod.planejar(p, [("audio", "deep-dive")])
        assert not tarefas and pulados


def test_midia_antiga_e_achada_sem_arquivo_no_frontmatter():
    """O template perdeu os `arquivo_*`; o arquivo no disco não some por isso.
    Sem a chave, o nome sai da convenção: `{prefixo}-{nota do assunto}`."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        _tirar_arquivos(caminho)
        p = pac_mod.ler(caminho)
        assert not any(k.startswith("arquivo_") for k in p.campos), p.campos
        nota = "populacao-situacao-rua--padrao--dec-7053--X_2026"
        assert plano_mod.ja_feito(p, "audio") == ""
        (p.pasta / f"podcast-{nota}.m4a").write_bytes(b"x")
        (p.pasta / f"report-{nota}.pdf").write_bytes(b"x")
        assert f"podcast-{nota}.m4a" in plano_mod.ja_feito(p, "audio")
        assert f"report-{nota}.pdf" in plano_mod.ja_feito(p, "relatorio")
        assert plano_mod.ja_feito(p, "video") == ""


def test_assunto_com_nome_de_prefixo_nao_conta_como_midia():
    """Casar só o prefixo pegaria a PRÓPRIA nota de um assunto chamado
    `mapa-de-riscos` ou `relatorio-de-gestao`: o recurso constaria como feito para
    sempre, sem nunca ter existido. (Assunto `teste-…` não entra aqui porque a
    concurso-aprofunda nem gera pacote para ele: `teste-` está nos prefixos que ela
    não trata como nota principal.)"""
    with tempfile.TemporaryDirectory() as d:
        assuntos = _montar_materia(Path(d), [("mapa-de-riscos", "padrao--x"),
                                             ("relatorio-de-gestao", "padrao--x")])
        if assuntos is None:
            return
        for assunto, chave in (("mapa-de-riscos", "mapa_mental"),
                               ("relatorio-de-gestao", "relatorio")):
            caminho = assuntos / assunto / "padrao--x" / "_fonte-notebooklm.md"
            assert plano_mod.ja_feito(pac_mod.ler(caminho), chave) == "", assunto
            _tirar_arquivos(caminho)
            assert plano_mod.ja_feito(pac_mod.ler(caminho), chave) == "", assunto
            # e a mídia de verdade desse assunto continua sendo achada
            nota = f"{assunto}--padrao--x--X_2026"
            ext = plano_mod.MIDIA_ANTIGA[chave][2][0]
            (caminho.parent / f"{plano_mod.MIDIA_ANTIGA[chave][1][0]}-{nota}{ext}").write_bytes(b"x")
            assert plano_mod.ja_feito(pac_mod.ler(caminho), chave), assunto


def test_midias_migradas_contam_como_feito():
    """A migração do vault tira o arquivo e deixa o nome do recurso em
    `notebooklm_midias_migradas`. O recurso existe no notebook; falta conferir e
    registrar o link — não gerar de novo."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {"notebooklm_midias_migradas": "audio, video",
                                        "notebooklm_status": "conferir"})
        p = pac_mod.ler(caminho)
        assert p.midias_migradas == ["audio", "video"]
        tarefas, pulados = plano_mod.planejar(p, plano_mod.parse_recursos("audio,video,relatorio"))
        assert [t.tipo for t in tarefas] == ["relatorio"], [t.tipo for t in tarefas]
        assert {k for k, _ in pulados} == {"audio", "video"}
        assert all("notebooklm_midias_migradas" in m for _, m in pulados), pulados


def test_resto_de_download_nao_conta_como_feito():
    """Regressão: o glob `prefixo.*` casava `podcast-x.m4a.parcial` (processo morto no
    meio do download), `.desconhecido` (container que o site não lia), `.m4a.bak` (de
    quem renomeou a mídia justamente para gerar de novo) e `.crdownload`. Nos quatro
    a resposta era "já existe", o recurso nunca era gerado e nada avisava. É lista de
    ACEITE: o nome exato, numa extensão do tipo."""
    with tempfile.TemporaryDirectory() as d:
        pasta = Path(d)
        pac = pac_mod.Pacote(caminho=pasta / "_fonte-notebooklm.md",
                             campos={"arquivo_podcast": "podcast-crase.m4a",
                                     "arquivo_report": "report-crase.md"})
        for nome in ("podcast-crase.m4a.parcial", "podcast-crase.mp4.m4a.desconhecido",
                     "podcast-crase.m4a.bak", "report-crase.bak.md", "report-crase.md.bak",
                     "report-crase.md.crdownload"):
            (pasta / nome).write_bytes(b"x")
        assert plano_mod.ja_feito(pac, "audio") == "", "resto de download contou como feito"
        assert plano_mod.ja_feito(pac, "relatorio") == "", "backup do relatório contou como feito"

        # o arquivo bom conta — inclusive em outra extensão da mesma família
        (pasta / "podcast-crase.mp3").write_bytes(b"ID3")
        (pasta / "report-crase.pdf").write_bytes(b"%PDF")
        assert plano_mod.ja_feito(pac, "audio") and plano_mod.ja_feito(pac, "relatorio")


def test_midia_antiga_e_a_que_o_site_conta():
    """Guarda cruzada: prefixos e extensões da mídia baixada são os do
    `CATALOGO_MIDIAS` da concurso-publica, que é quem conta essa mídia no build
    (`midia_local_ignorada`). Se divergirem, o site diz que há mídia e a automação
    não a vê — ou o contrário."""
    fonte = _da_irma("concurso-publica", "scripts", "site_collector.py")
    if fonte is None:
        return
    catalogo = {}
    for chave, prefixos, extensoes in re.findall(
            r'^\s+"(\w+)":\s*\(\(([^)]*)\),\s*\(([^)]*)\)', fonte.read_text(encoding="utf-8"),
            re.MULTILINE):
        catalogo[chave] = (tuple(re.findall(r'"([^"]+)"', prefixos)),
                           tuple(re.findall(r'"([^"]+)"', extensoes)))
    assert "podcast" in catalogo, "não achei o catálogo de mídias da concurso-publica"
    la = {"audio": "podcast", "video": "video", "mapa_mental": "mapa_mental",
          "relatorio": "report", "teste": "teste"}
    assert set(plano_mod.MIDIA_ANTIGA) == set(la)
    for chave, (_, prefixos, extensoes) in plano_mod.MIDIA_ANTIGA.items():
        assert (prefixos, extensoes) == catalogo[la[chave]], chave


# --------------------------------------------------------------------------- #
# plano.py — endereços e estado
# --------------------------------------------------------------------------- #
def test_endereco_do_recurso_e_montado_como_a_biblioteca():
    """`…/notebook/<id>?artifactId=<id>`, com os dois ids percent-encodados — é o
    `build_share_url` da notebooklm-py. E o que se monta passa na MESMA regra com
    que o `registrar_recurso.py` e o site conferem endereço."""
    import recursos_notebooklm as rnb
    assert plano_mod.HOST in rnb.HOSTS_NOTEBOOKLM
    assert plano_mod.url_do_notebook("abc") == f"https://{plano_mod.HOST}/notebook/abc"
    assert plano_mod.url_do_notebook("") == ""
    url, especifico = plano_mod.url_do_recurso("abc", "art-1")
    assert url == f"https://{plano_mod.HOST}/notebook/abc?artifactId=art-1" and especifico
    assert rnb.link_invalido(url) == ""
    # `/`, `?`, `#` e espaço não podem sair da posição e reescrever o endereço
    url, _ = plano_mod.url_do_recurso("a/b", "x?y#z w")
    assert url.endswith("/notebook/a%2Fb?artifactId=x%3Fy%23z%20w"), url
    assert rnb.link_invalido(url) == ""
    assert pac_mod.id_do_endereco(plano_mod.url_do_notebook("a/b")) == "a/b", "ida e volta"


def test_sem_identificador_o_endereco_e_o_do_notebook_e_isso_e_dito():
    """Nunca fingir precisão: sem o id do recurso não se inventa `artifactId`."""
    url, especifico = plano_mod.url_do_recurso("abc", "")
    assert url == plano_mod.url_do_notebook("abc") and especifico is False
    assert plano_mod.url_do_recurso("", "art-1") == ("", False)


def test_nao_ha_host_escrito_fora_da_tabela():
    """O host do NotebookLM morava fixo no `plano.py` (e no dublê da porta). Agora
    sai da tabela: trocar de host é editar um lugar só, e o que se monta é sempre o
    que a regra de endereço aceita."""
    for nome in ("plano.py", "pacote.py", "porta.py", "executor.py", "contas.py",
                 "nlm_run.py", "nlm_coleta.py", "nlm_conferir.py"):
        arq = ROOT / nome
        if arq.is_file():
            assert "google.com" not in arq.read_text(encoding="utf-8"), \
                f"{nome} tem host escrito no código"


def test_estado_segue_a_tabela_e_nao_traduz_o_antigo():
    """Grava-se `nao-criado`, `criado`, `gerando`, `conferir`. `completo` e `parcial`
    são lidos sem quebrar e NÃO são traduzidos por uma execução de manutenção."""
    import recursos_notebooklm as rnb

    def pac(status, nb="nb-1", **campos):
        return pac_mod.Pacote(caminho=Path("/x/_fonte-notebooklm.md"),
                              campos={"notebooklm_status": status, "notebooklm_id": nb, **campos})

    casos = [(pac("nao-criado"), False, "criado"),
             (pac("nao-criado", nb=""), False, "nao-criado"),
             (pac("criado"), True, "gerando"),
             (pac("gerando"), True, "gerando"),
             (pac("gerando"), False, "criado"),
             (pac('"completo"'), False, "completo"),      # antigo, com aspas: fica
             (pac("parcial"), False, "parcial"),
             (pac("completo"), True, "gerando")]          # geração nova é estado novo
    for p, voando, esperado in casos:
        assert plano_mod.proximo_estado(p, voando) == esperado, (p.campos, voando)
        assert esperado in rnb.ESTADOS + rnb.ESTADOS_LEGADOS


def test_conferir_so_sai_quando_todo_recurso_migrado_tem_link():
    """Coerência com o `registrar_recurso.py`: `conferir` vira `criado` quando todos
    os recursos de `notebooklm_midias_migradas` têm link — e por nenhum outro
    caminho. Geração em voo não o cobre com `gerando`."""
    link = _link("nb-1", "a")

    def pac(**campos):
        return pac_mod.Pacote(caminho=Path("/x/_fonte-notebooklm.md"),
                              campos={"notebooklm_status": "conferir",
                                      "notebooklm_id": "nb-1", **campos})

    assert plano_mod.proximo_estado(pac(), False) == "conferir", "sem lista não há como saber"
    migrado = {"notebooklm_midias_migradas": "audio,video"}
    assert plano_mod.proximo_estado(pac(**migrado), False) == "conferir"
    assert plano_mod.proximo_estado(pac(**migrado), True) == "conferir", "virou `gerando`"
    meio = pac(**migrado, notebooklm_link_audio=link)
    assert plano_mod.proximo_estado(meio, False) == "conferir"
    tudo = pac(**migrado, notebooklm_link_audio=link, notebooklm_link_video=link)
    assert plano_mod.proximo_estado(tudo, False) == "criado"
    assert plano_mod.proximo_estado(tudo, True) == "criado"
    estranho = pac(notebooklm_midias_migradas="audio,slides", notebooklm_link_audio=link)
    assert plano_mod.proximo_estado(estranho, False) == "conferir", "nome que não é recurso"


def test_conferir_sai_pela_mesma_regra_do_registrar_recurso():
    """A mesma transição, feita pelas duas skills sobre o mesmo pacote, tem de dar o
    mesmo estado. O `registrar_recurso.py` roda de verdade — é ele o contrato."""
    registrar = _da_irma("concurso-aprofunda", "scripts", "registrar_recurso.py")
    if registrar is None:
        return
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        la, ca = d / "la", d / "ca"
        for base in (la, ca):
            caminho = _montar_pacote(base)
            pac_mod.gravar_campos(caminho, {"notebooklm_id": "nb-1",
                                            "notebooklm_status": "conferir",
                                            "notebooklm_midias_migradas": "audio,video"})
        p_la, p_ca = (b / "assuntos" / "populacao-situacao-rua" / "padrao--dec-7053"
                      for b in (la, ca))
        for recurso, esperado in (("audio", "conferir"), ("video", "criado")):
            link = _link("nb-1", f"art-{recurso}")
            r = subprocess.run([sys.executable, str(registrar), "--pasta", str(p_la),
                                "--recurso", recurso, "--link", link],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            pac_mod.registrar_link(p_ca / "_fonte-notebooklm.md", recurso, link)
            exe_mod._assentar_estado(p_ca / "_fonte-notebooklm.md", False)
            dela = pac_mod.ler(p_la / "_fonte-notebooklm.md").status
            nosso = pac_mod.ler(p_ca / "_fonte-notebooklm.md").status
            assert dela == nosso == esperado, (recurso, dela, nosso)
        # e as duas deixam o arquivo IGUAL: mesma linha, mesmas aspas, mesmo lugar
        assert ((p_la / "_fonte-notebooklm.md").read_text(encoding="utf-8")
                == (p_ca / "_fonte-notebooklm.md").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# porta.py — a fronteira, e o dublê que a espelha
# --------------------------------------------------------------------------- #
def test_dublê_tem_a_mesma_assinatura_do_protocolo():
    """Dublê e interface não podem divergir sem alguém ver — é o mesmo princípio do
    fixture que espelha o gerador real."""
    for nome, metodo in inspect.getmembers(porta_mod.PortaNotebookLM, inspect.isfunction):
        if nome.startswith("_"):
            continue
        for classe in (porta_mod.PortaFalsa, porta_mod.PortaCLI):
            real = getattr(classe, nome, None)
            assert real is not None, f"{classe.__name__} não implementa {nome}"
            esperado = list(inspect.signature(metodo).parameters)
            obtido = list(inspect.signature(real).parameters)
            assert esperado == obtido, f"{classe.__name__}.{nome}: {esperado} != {obtido}"


def test_o_codigo_de_download_saiu_da_skill():
    """Nada é baixado: não sobra caminho morto que alguém possa religar. A porta não
    baixa nem publica, o plano não adivinha container, e o dublê da CLI não simula
    `download` nem `share public`."""
    sys.path.insert(0, str(CLI_FALSA.parent))
    import cli_falsa
    for nome in ("baixar", "publicar", "estados"):
        assert not hasattr(porta_mod.PortaNotebookLM, nome), nome
        assert not hasattr(porta_mod.PortaCLI, nome), nome
        assert not hasattr(porta_mod.PortaFalsa, nome), nome
    for nome in ("container_dos_bytes", "EXTENSOES_ACEITAS", "extensao_de", "ja_existe"):
        assert not hasattr(plano_mod, nome), nome
    assert not hasattr(exe_mod, "_baixar_e_nomear") and not hasattr(exe_mod, "MAX_TENTATIVAS_DOWNLOAD")
    assert not any(sub[0] == "download" for sub in cli_falsa.COMANDOS)
    assert ("share", "public") not in cli_falsa.COMANDOS
    for script in ("nlm_run.py", "nlm_coleta.py"):
        fonte = (ROOT / script).read_text(encoding="utf-8")
        assert "--publicar" not in fonte and "--midias" not in fonte, script


def test_fonte_faltando_muda_o_codigo_de_saida():
    """Notebook criado sem a lei declarada não pode sair 0.

    A "pendência nomeada" ia só para o stdout: não mudava o exit code, não era
    gravada no vault e não bloqueava a geração. Quem automatiza olha o código de
    saída — e ele dizia que estava tudo bem.
    """
    rel = exe_mod.Relatorio(fontes_faltando=["lei-8742-1993-loas.pdf"])
    assert rel.codigo_saida == 2, rel.codigo_saida
    # quota tem precedência: é o único caso em que "rode amanhã" é a instrução
    rel2 = exe_mod.Relatorio(fontes_faltando=["x.pdf"], sem_quota=[("audio", "teto")])
    assert rel2.codigo_saida == 4, rel2.codigo_saida
    # pendência é o que só uma pessoa decide: também não sai 0
    assert exe_mod.Relatorio(pendencias=[{"recurso": "audio"}]).codigo_saida == 2


def test_nlm_run_usa_o_codigo_de_saida_do_relatorio():
    """`codigo_saida` era CÓDIGO MORTO: os dois comandos remontavam o exit à mão.

    `nlm_run.py` fazia `return 2 if falhou else 0` e `nlm_coleta.py` idem, com a
    quota remontada em outro ponto. Corrigir só a propriedade não mudaria nada —
    é preciso que os `main()` a consultem, senão a regra vive num lugar que
    ninguém lê.
    """
    for script in ("nlm_run.py", "nlm_coleta.py", "nlm_conferir.py"):
        arq = ROOT / script
        if arq.is_file():
            assert "codigo_saida" in arq.read_text(encoding="utf-8"), \
                f"{script} não consulta o codigo_saida"


def test_fontes_subidas_e_faltando_sao_gravadas_no_pacote():
    """Sem isto, não há como saber com que fontes um recurso foi feito.

    O relatório morria no stdout. Os campos vão com o prefixo `notebooklm_` de
    propósito: `herdar_campos` herda por prefixo, então sobrevivem a toda
    regeração futura do pacote sem código novo.
    """
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d), com_leis=True)
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        exe_mod.executar(pac, [], porta, leis_dir=None)
        txt = caminho.read_text(encoding="utf-8")
        assert "notebooklm_fontes_subidas:" in txt, txt[:400]
        assert "notebooklm_fontes_faltando:" in txt, txt[:400]
        assert "decreto-7053-2009-populacao-rua.pdf" in txt, "a pendência não foi gravada"


def test_notebook_existente_nao_e_recriado():
    """Reexecutar sobre 66 assuntos criaria 66 duplicados e queimaria a quota."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "ja-existe"})
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        rel = exe_mod.executar(pac, [], porta)
        assert rel.notebook_id == "ja-existe"
        assert not any(m == "criar_notebook" for m, _ in porta.chamadas)


def test_notebook_criado_a_mao_nao_ganha_um_segundo():
    """Notebook feito no Estúdio só tem `notebooklm_url` no pacote — quem grava
    `notebooklm_id` é a automação. Sem ler o id do endereço, pedir um recurso criava
    OUTRO notebook e trocava o endereço que o usuário colou."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        colado = "https://notebooklm.google.com/notebook/feito-a-mao"
        pac_mod.gravar_campos(caminho, {"notebooklm_url": colado})
        pac = pac_mod.ler(caminho)
        assert pac.notebook_id == "feito-a-mao"
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("teste", "")])
        rel = exe_mod.executar(pac, tarefas, porta)
        assert not any(m == "criar_notebook" for m, _ in porta.chamadas), "criou um segundo"
        assert [kw["nb"] for m, kw in porta.chamadas if m == "gerar"] == ["feito-a-mao"]
        depois = pac_mod.ler(caminho)
        assert depois.url == colado, "trocou o endereço que o usuário colou"
        assert depois.campos["notebooklm_id"] == "feito-a-mao" and not rel.criou_notebook
        # endereço que não é do NotebookLM não vira id de notebook
        assert pac_mod.id_do_endereco("https://evil.example/notebook/x") == ""
        assert pac_mod.id_do_endereco("https://notebooklm.google.com/") == ""


def test_fonte_ja_no_notebook_nao_e_ressubida():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _montar_pacote(d, com_leis=True)
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        exe_mod.executar(pac, [], porta, leis_dir=d / "leis")
        primeira = [k for k, _ in porta.chamadas].count("subir_fonte")
        assert primeira == 2, primeira
        exe_mod.executar(pac_mod.ler(caminho), [], porta, leis_dir=d / "leis")
        assert [k for k, _ in porta.chamadas].count("subir_fonte") == primeira


def test_o_prompt_que_chega_na_porta_e_o_do_pacote():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, plano_mod.parse_recursos("tudo"))
        exe_mod.executar(pac, tarefas, porta)
        gerar = [kw for m, kw in porta.chamadas if m == "gerar"]
        assert [g["tipo"] for g in gerar] == list(plano_mod.GERAVEIS)
        for g in gerar:
            assert g["prompt"] == pac.prompts[g["tipo"]], g["tipo"]
            assert g["opcoes"]["idioma"] == "pt_BR", "o default da lib é 'en'"
            assert g["opcoes"]["nivel"] == "padrao"


def test_quota_de_um_tipo_nao_impede_os_outros():
    """As quotas são separadas por recurso: abortar tudo no primeiro estouro de
    áudio desperdiçaria os tetos muito mais folgados de relatório."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa(roteiro={"audio": ["sem-quota"]})
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive"), ("relatorio", "custom")])
        rel = exe_mod.executar(pac, tarefas, porta)
        assert [t for t, _ in rel.sem_quota] == ["audio"]
        assert [t for t, _ in rel.disparadas] == ["relatorio"]
        assert rel.codigo_saida == 4, "quota é retomável, e o código diz isso"


def test_task_id_vazio_conta_como_quota():
    """É assim que o servidor recusa sem erro explícito — e o sinal sobrevive a
    mudança de mensagem, ao contrário de casar string."""
    class SemTask(porta_mod.PortaFalsa):
        def gerar(self, nb, tipo, prompt, opcoes):
            self._reg("gerar", nb=nb, tipo=tipo, prompt=prompt, opcoes=dict(opcoes))
            return porta_mod.Resultado(porta_mod.SEM_QUOTA, "", "sem task_id")

    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        rel = exe_mod.executar(pac, tarefas, SemTask())
        assert rel.sem_quota and not rel.disparadas


def test_task_id_vai_para_o_sidecar_nao_para_o_frontmatter():
    """Id opaco é ruído num documento curado, muda a cada execução (e cada mudança
    dispara backup no gerador), e não é escalar — pode haver vários em voo."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())
        assert "task_id" not in caminho.read_text(encoding="utf-8")
        side = _sidecar(pac.pasta)
        assert set(side["tarefas"][0]) == {"tipo", "task_id", "pedido_em"}, \
            "o sidecar não guarda mais nome de arquivo nem tentativa de download"
        assert side["tarefas"][0]["tipo"] == "audio" and side["tarefas"][0]["task_id"]
        assert pac_mod.ler(caminho).status == "gerando"


def test_sidecar_e_invisivel_para_o_site():
    """Começa com `_`, como o próprio pacote — o coletor do site ignora os dois."""
    assert exe_mod.SIDECAR.startswith("_")


def test_sidecar_da_versao_anterior_e_lido_com_a_chave_de_hoje():
    """Quem atualiza a skill com uma geração em voo tem no sidecar `tipo: podcast`.
    Lido ao pé da letra, o plano não reconheceria o áudio em voo e o pediria de
    novo — e a coleta gravaria em `notebooklm_link_podcast`, chave que ninguém lê."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "nb-1"})
        pac = pac_mod.ler(caminho)
        (pac.pasta / exe_mod.SIDECAR).write_text(json.dumps({
            "notebook_id": "nb-1",
            "tarefas": [{"tipo": "podcast", "task_id": "art-velho",
                         "pedido_em": datetime.now().isoformat(timespec="seconds"),
                         "arquivo": "podcast-x.m4a", "tentativas": 1},
                        {"tipo": "report", "task_id": "art-rel",
                         "pedido_em": datetime.now().isoformat(timespec="seconds"),
                         "arquivo": "report-x.md"}]}), encoding="utf-8")
        assert set(exe_mod.em_voo(pac.pasta)) == {"audio", "relatorio"}
        tarefas, pulados = plano_mod.planejar(pac, plano_mod.parse_recursos("audio,relatorio"),
                                              em_voo=exe_mod.em_voo(pac.pasta))
        assert not tarefas and len(pulados) == 2

        porta = porta_mod.PortaFalsa(artefatos={"nb-1": [
            porta_mod.Artefato("art-velho", "audio", porta_mod.PRONTO),
            porta_mod.Artefato("art-rel", "relatorio", porta_mod.PRONTO)]})
        rel = exe_mod.coletar(pac, porta)
        assert {r["recurso"] for r in rel.registrados} == {"audio", "relatorio"}, rel.como_dict()
        depois = pac_mod.ler(caminho)
        assert depois.link_de("audio") == _link("nb-1", "art-velho")
        assert "notebooklm_link_podcast" not in depois.campos


# --------------------------------------------------------------------------- #
# executor.py — a coleta registra o link, e não baixa nada
# --------------------------------------------------------------------------- #
def test_coleta_registra_o_link_e_nao_baixa_nada():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        antes = {p.name for p in pac.pasta.iterdir()}
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)

        esperado = _link("nb-1", "art-audio-0")
        assert rel.registrados == [{"recurso": "audio", "link": esperado, "especifico": True}], \
            rel.registrados
        depois = pac_mod.ler(caminho)
        assert depois.link_de("audio") == esperado
        assert depois.status == "criado", depois.status
        assert _sidecar(pac.pasta)["tarefas"] == []
        assert {p.name for p in pac.pasta.iterdir()} - antes == {exe_mod.SIDECAR}, \
            "a coleta deixou arquivo na pasta: nada é baixado"
        # e o recurso passa a contar como feito: o run seguinte não pede de novo
        tarefas, pulados = plano_mod.planejar(depois, [("audio", "deep-dive")])
        assert not tarefas and "link já registrado" in pulados[0][1]


def test_coleta_nao_troca_link_registrado_a_mao():
    """Entre o pedido e a coleta o usuário registrou o link de outro áudio. O link
    dele fica; o da geração vira pendência NOMEADA, com os dois endereços — nem troca
    calada, nem endereço novo jogado fora."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        a_mao = _link("nb-1", "escolhido-pelo-usuario")
        pac_mod.registrar_link(caminho, "audio", a_mao)

        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert not rel.registrados, rel.registrados
        assert len(rel.pendencias) == 1, rel.pendencias
        p = rel.pendencias[0]
        assert (p["recurso"], p["link_registrado"], p["link_no_notebook"]) == \
            ("audio", a_mao, _link("nb-1", "art-audio-0")), p
        assert rel.codigo_saida == 2, "pendência não pode sair 0"
        assert pac_mod.ler(caminho).link_de("audio") == a_mao
        assert not list(pac.pasta.glob("*.bak"))
        assert _sidecar(pac.pasta)["tarefas"] == [], "a tarefa foi resolvida: não fica em voo"


def test_regeracao_forcada_substitui_o_link_com_backup():
    """`--forcar` regera o que já tem link. Quando chega, o link novo substitui o
    antigo — senão o pedido de forçar teria sido só gasto de cota — e o pacote como
    estava vai para o `.bak`."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        antigo = _link("nb-1", "audio-da-semana-passada")
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "nb-1"})
        pac_mod.registrar_link(caminho, "audio", antigo)
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")], forcar=True)
        exe_mod.executar(pac, tarefas, porta)
        assert pac_mod.ler(caminho).link_de("audio") == antigo, "o link saiu antes de o novo existir"
        assert _sidecar(pac.pasta)["tarefas"][0]["forcado"] is True

        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        novo = _link("nb-1", "art-audio-0")
        assert [(r["recurso"], r["link"], r["link_anterior"]) for r in rel.registrados] == \
            [("audio", novo, antigo)], rel.registrados
        bak = pac.pasta / rel.registrados[0]["backup"]
        assert bak.name.endswith(".bak") and antigo in bak.read_text(encoding="utf-8")
        assert pac_mod.ler(caminho).link_de("audio") == novo


class _PortaSemRede(porta_mod.PortaFalsa):
    """A listagem cai — queda de rede no meio da coleta."""

    def recursos(self, nb):
        raise porta_mod.ErroDaPorta("`artifact list` falhou (rc=1)")


def test_queda_de_rede_na_coleta_nao_apaga_o_task_id():
    """O recurso EXISTE no notebook — só a consulta caiu. Se a tarefa saísse do
    sidecar, a única saída seria regerar do zero, queimando quota."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())
        antes = _sidecar(pac.pasta)
        try:
            exe_mod.coletar(pac_mod.ler(caminho), _PortaSemRede())
        except porta_mod.ErroDaPorta:
            pass
        else:
            raise AssertionError("a queda de rede tem de subir: vira exit 1 no comando")
        assert _sidecar(pac.pasta) == antes, "o task_id foi descartado"
        assert pac_mod.ler(caminho).status == "gerando"


def test_geracao_que_falhou_no_notebook_nao_vira_link():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("video", "explainer")])
        exe_mod.executar(pac, tarefas, porta)
        porta.artefatos["nb-1"] = [porta_mod.Artefato("art-video-0", "video", porta_mod.FALHOU)]
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert not rel.registrados and rel.falhas[0][0] == "video", rel.como_dict()
        assert pac_mod.ler(caminho).link_de("video") == ""
        assert _sidecar(pac.pasta)["tarefas"] == [], "falha terminal: o run seguinte pede de novo"


def test_recurso_de_outro_tipo_nao_e_gravado_na_chave_errada():
    """Se o que ficou pronto com aquele id não é do tipo pedido, não se grava: um
    relatório no botão "Resumo em áudio" é pior que botão nenhum."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        porta.artefatos["nb-1"] = [porta_mod.Artefato("art-audio-0", "relatorio", porta_mod.PRONTO)]
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert not rel.registrados and rel.pendencias[0]["id"] == "art-audio-0", rel.como_dict()
        depois = pac_mod.ler(caminho)
        assert depois.link_de("audio") == "" and depois.link_de("relatorio") == ""


def test_a_listagem_e_uma_chamada_por_notebook():
    """A consulta relista todos os artefatos; perguntar por tarefa multiplicaria
    chamadas sem ganhar nada."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, plano_mod.parse_recursos("tudo"))
        exe_mod.executar(pac, tarefas, porta)
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert len(rel.registrados) == 5
        assert [k for k, _ in porta.chamadas].count("recursos") == 1


def test_estados_do_ciclo_sao_os_da_tabela():
    """Do começo ao fim: `nao-criado` → `criado` → `gerando` → `criado`. Nenhum
    `completo` nem `parcial` é gravado."""
    import recursos_notebooklm as rnb
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        porta = porta_mod.PortaFalsa()
        vistos = [pac_mod.ler(caminho).status]
        exe_mod.executar(pac_mod.ler(caminho), [], porta)
        vistos.append(pac_mod.ler(caminho).status)
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("teste", "")])
        exe_mod.executar(pac, tarefas, porta)
        vistos.append(pac_mod.ler(caminho).status)
        exe_mod.coletar(pac_mod.ler(caminho), porta)
        vistos.append(pac_mod.ler(caminho).status)
        assert vistos == ["nao-criado", "criado", "gerando", "criado"], vistos
        assert set(vistos) <= set(rnb.ESTADOS)
        assert "\nnotebooklm_status: criado\n" in caminho.read_text(encoding="utf-8")


def test_estado_antigo_e_lido_e_a_manutencao_nao_o_traduz():
    """O vault tem `completo` e `parcial`, gravados quando a mídia era baixada. A
    skill os lê sem quebrar, e uma passada de manutenção (conferir fontes) não os
    troca: o que eles viram é decisão da migração."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        txt = caminho.read_text(encoding="utf-8")
        caminho.write_text(txt.replace("notebooklm_status: nao-criado",
                                       'notebooklm_status: "completo"'), encoding="utf-8")
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "nb-velho"})
        pac = pac_mod.ler(caminho)
        assert pac.status == "completo"
        exe_mod.executar(pac, [], porta_mod.PortaFalsa())
        assert 'notebooklm_status: "completo"' in caminho.read_text(encoding="utf-8")


def test_relatorio_nunca_carrega_cookie():
    """Segredo em log é vazamento silencioso: o relatório vai para o terminal, para
    o `--json` e para onde o usuário colar."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        rel = exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())
        texto = json.dumps(rel.como_dict(), ensure_ascii=False)
        for proibido in ("__Secure", "SID=", "SAPISID", "storage_state"):
            assert proibido not in texto, proibido


# --------------------------------------------------------------------------- #
# os comandos — sem rede
# --------------------------------------------------------------------------- #
def test_sem_recursos_nada_e_gerado():
    """Nada é gerado sem pedido explícito. O comando sem `--recursos` era o que mais
    se digitava para "ver como está" — e pedia um podcast por pacote. Agora mostra a
    situação dos seis recursos e não toca a CLI: nem notebook, nem fonte, nem geração."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe)
        tocou = _chamadas(estado)
        assert not tocou, (f"sem --recursos o comando chamou a CLI {len(tocou)}×: "
                           f"{[' '.join(a[:2]) for a in tocou]}")
        assert r.returncode == 0, (r.returncode, r.stderr)
        saida = json.loads(r.stdout)
        assert saida["modo"] == "situacao" and saida["a_disparar"] == 0, saida
        assert [i["assunto"] for i in saida["itens"]] == ["crase", "regencia"]
        quadro = saida["itens"][0]["recursos"]
        assert list(quadro) == list(SEIS)
        assert {v["estado"] for v in quadro.values()} == {"falta"}
        assert quadro["mapa_mental"]["automatizado"] is False
        assert "--recursos" in r.stderr, "não disse como pedir"
        for assunto in ("crase", "regencia"):
            pasta = assuntos / assunto / "padrao--pestana"
            assert not (pasta / exe_mod.SIDECAR).exists()
            assert pac_mod.ler(pasta / "_fonte-notebooklm.md").status == "nao-criado"


def test_a_situacao_mostra_o_que_ha_de_cada_recurso():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "nb-1",
                                        "notebooklm_midias_migradas": "video"})
        pac_mod.registrar_link(caminho, "audio", _link("nb-1", "a"))
        pac = pac_mod.ler(caminho)
        (pac.pasta / _midia_antiga(pac, "report", ".md")).write_text("x", encoding="utf-8")
        tarefas, _ = plano_mod.planejar(pac, [("teste", "")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())

        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent))
        assert r.returncode == 0, r.stderr
        quadro = json.loads(r.stdout)["itens"][0]["recursos"]
        assert {k: v["estado"] for k, v in quadro.items()} == {
            "audio": "link", "video": "migrado", "mapa_mental": "falta",
            "cartoes": "falta", "teste": "em-voo", "relatorio": "midia-antiga"}, quadro


def test_cli_roda_dry_run_sem_a_biblioteca():
    """O dry-run é o relatório honesto do backlog, e não pode exigir dependência."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent),
                 "--recursos", "audio,cartoes", "--dry-run",
                 "--executavel", "notebooklm-que-nao-existe")
        assert r.returncode == 0, r.stderr
        saida = json.loads(r.stdout)
        assert saida["a_disparar"] == 2
        assert saida["itens"][0]["tarefas"] == ["audio:deep-dive", "cartoes"]


def test_cli_sem_executavel_degrada_com_exit_2():
    """Sem a biblioteca o pacote manual continua completo — é degradação, não erro
    de rede (que seria 1, e onde instalar não resolveria)."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent),
                 "--recursos", "audio", "--executavel", "notebooklm-que-nao-existe")
        assert r.returncode == 2, (r.returncode, r.stderr)
        assert "manual" in r.stderr


def test_cli_recusa_recurso_invalido_com_exit_3():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent),
                 "--recursos", "mapa-mental")
        assert r.returncode == 3
        assert "registrar_recurso.py" in r.stderr and "à mão" in r.stderr


def test_prefere_o_notebooklm_da_venv_do_projeto():
    """Regressão de campo: com duas instalações (uma no ~/.local, outra na venv), o
    PATH escolhe a errada — e as versões guardam a credencial em caminhos DIFERENTES.
    O sintoma é "Auth not found" logo depois de um login bem-sucedido."""
    achado = porta_mod.PortaCLI.achar_executavel()
    if (ROOT.parents[2] / ".venv" / "bin" / "notebooklm").is_file():
        assert achado.endswith(".venv/bin/notebooklm"), achado
    # caminho explícito é sempre respeitado
    assert porta_mod.PortaCLI.achar_executavel("/usr/bin/x") == "/usr/bin/x"


def test_disponivel_aceita_caminho_absoluto():
    """`shutil.which` não acha executável fora do PATH — e o da venv está fora."""
    assert not porta_mod.PortaCLI.disponivel("/caminho/que/nao/existe")
    assert porta_mod.PortaCLI.disponivel(sys.executable), "caminho absoluto vale"


def test_recurso_com_link_nao_e_gerado_de_novo_pelo_comando():
    """O defeito inteiro, pelo comando: áudio gerado à mão, link registrado, nenhum
    arquivo na pasta. Pedir `--recursos audio` não pode gerar outro — nem criar um
    notebook só para descobrir que não havia o que fazer."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        pacote = assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md"
        pac_mod.registrar_link(pacote, "audio", _link("feito-a-mao", "audio-1"))
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "audio")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert not _chamadas(estado, "generate"), "o áudio com link foi gerado de novo"
        assert not _chamadas(estado, "create"), "criou notebook para pacote sem tarefa"
        ocioso = json.loads(r.stdout)["sem_nada_a_fazer"]
        assert ocioso[0]["pulados"] == [{"tipo": "audio",
                                         "motivo": "link já registrado no pacote"}], ocioso


def test_pacote_sem_arquivo_no_frontmatter_faz_o_ciclo_inteiro():
    """O template vai perder os `arquivo_*`. Até a 0.6.0 o plano PULAVA o tipo que
    não os declarava ("o pacote não declara `arquivo_podcast`"): o pacote novo não
    geraria nada, em silêncio de exit 0. Aqui o ciclo roda nos dois — com e sem —
    e dá o mesmo resultado."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        sem = assuntos / "regencia" / "padrao--pestana" / "_fonte-notebooklm.md"
        _tirar_arquivos(sem)
        assert "arquivo_" not in sem.read_text(encoding="utf-8")
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)

        r = _cli("nlm_run.py", *alvo, "--recursos", "audio,relatorio")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert json.loads(r.stdout)["disparadas"] == 4, r.stdout
        c = _cli("nlm_coleta.py", *alvo)
        assert c.returncode == 0, (c.returncode, c.stderr, c.stdout)
        assert json.loads(c.stdout)["registrados"] == 4
        for assunto in ("crase", "regencia"):
            pac = pac_mod.ler(assuntos / assunto / "padrao--pestana" / "_fonte-notebooklm.md")
            assert pac.link_de("audio") and pac.link_de("relatorio"), assunto
            assert pac.status == "criado"
        assert "arquivo_" not in sem.read_text(encoding="utf-8"), "a skill reescreveu a chave"


# --------------------------------------------------------------------------- #
# 0.6.0 — retomada, quota, teto de idade, pacote ocioso, versão da CLI
#
# Os defeitos desta leva moravam na `PortaCLI` e na fiação dos dois comandos, que a
# `PortaFalsa` não alcança. Por isso boa parte dos testes abaixo roda o comando de
# verdade contra um executável falso (`cli_falsa.py`) — a porta real, sem rede.
# --------------------------------------------------------------------------- #

# -- N1: retomar depois da quota --------------------------------------------- #
def test_retomar_depois_da_quota_nao_pede_de_novo_o_que_esta_em_voo():
    """A saída 4 manda repetir o MESMO comando — e repetir gastava a quota em dobro.

    O plano só olhava o que tinha chegado. Recurso pedido e ainda não coletado não
    tem registro, então voltava a ser tarefa; o executor o pedia de novo e trocava o
    `task_id` do sidecar pelo novo, deixando a geração anterior órfã no notebook.
    Medido aqui: 3 pacotes, a quota estoura no terceiro — a retomada pedia 3 gerações
    quando só 1 faltava. As 2 que já estavam em voo saíam em duplicata, da quota do
    dia seguinte.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana"),
                                       ("sintaxe", "padrao--pestana")])
        exe, estado = _cli_falsa(d, {"generate": ["ok", "ok", "quota"]})
        if assuntos is None or exe is None:
            return
        comando = ("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                   "--recursos", "audio")
        em_voo = [assuntos / a / "padrao--pestana" for a in ("crase", "regencia")]

        dia1 = _cli(*comando)
        assert dia1.returncode == 4, (dia1.returncode, dia1.stderr)
        assert len(_chamadas(estado, "generate")) == 3
        antes = [_sidecar(p)["tarefas"] for p in em_voo]
        assert all(len(t) == 1 for t in antes), antes

        dia2 = _cli(*comando)              # o MESMO comando, como a mensagem manda
        pedidas = len(_chamadas(estado, "generate")) - 3
        assert pedidas == 1, (
            f"a retomada pediu {pedidas} geração(ões) e só 1 faltava: "
            f"{pedidas - 1} já estava(m) em voo e saiu(íram) em duplicata")
        assert [_sidecar(p)["tarefas"] for p in em_voo] == antes, \
            "o task_id em voo foi trocado: a geração anterior ficou órfã no notebook"
        assert dia2.returncode == 0, (dia2.returncode, dia2.stderr)
        saida = json.loads(dia2.stdout)
        assert saida["disparadas"] == 1, saida
        motivos = [m for item in saida["itens"] for _, m in item["pulados"]]
        assert sum("já pedido" in m for m in motivos) == 2, motivos
        # e a mensagem da quota tem de mandar coletar: havia 2 gerações em voo, e
        # "retome amanhã com o mesmo comando" era a instrução inteira
        assert "nlm_coleta.py" in dia1.stderr, \
            "parou na quota sem dizer que há o que coletar"


def test_executar_de_novo_nao_troca_o_task_id_em_voo():
    """A mesma regra na última linha de defesa: quem escreve o sidecar.

    O plano pode errar — é o executor que troca o `task_id`, então é ele que tem de
    se recusar. Tarefa em voo que chega de novo é pulada e relatada, nunca pedida.
    """
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        primeiro = _sidecar(pac.pasta)["tarefas"]

        rel = exe_mod.executar(pac_mod.ler(caminho), tarefas, porta)
        pedidos = [k for k, _ in porta.chamadas].count("gerar")
        assert pedidos == 1, f"`gerar` chamado {pedidos}×: o recurso em voo foi pedido de novo"
        assert _sidecar(pac.pasta)["tarefas"] == primeiro, "o task_id em voo foi trocado"
        assert not rel.disparadas, rel.disparadas
        assert [t for t, _ in rel.pulados] == ["audio"], rel.pulados


def test_dry_run_nao_conta_o_que_esta_em_voo_como_backlog():
    """O dry-run é o relatório honesto do backlog — e recurso já pedido não é backlog."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())

        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent),
                 "--recursos", "audio", "--dry-run")
        assert r.returncode == 0, r.stderr
        saida = json.loads(r.stdout)
        assert saida["a_disparar"] == 0, f"recurso em voo listado como a disparar: {saida}"
        pulados = saida["itens"][0]["pulados"]
        assert pulados and "já pedido" in pulados[0]["motivo"], pulados


def test_forcar_nao_duplica_o_que_ja_esta_em_voo():
    """`--forcar` regera o que JÁ EXISTE. O que está em voo já está sendo gerado:
    pedir de novo não força nada, só duplica — e é o `--forcar` repetido depois de
    uma quota que faria isso com a matéria inteira."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        comando = ("nlm_run.py", "--assuntos-dir", str(assuntos),
                   "--executavel", exe, "--recursos", "audio", "--forcar")
        _cli(*comando)
        _cli(*comando)
        pedidas = len(_chamadas(estado, "generate"))
        assert pedidas == 1, f"{pedidas} gerações para um recurso só"


def test_ciclo_inteiro_pela_porta_de_verdade():
    """Run → coleta → run, com a `PortaCLI` real falando com o executável falso.

    É o ciclo que sustenta a retomada: depois de coletado, o recurso tem link no
    pacote e o run seguinte não pede nada. E em nenhum momento um arquivo de mídia
    aparece na pasta.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)
        pasta = assuntos / "crase" / "padrao--pestana"
        antes = {p.name for p in pasta.iterdir()}

        r1 = _cli("nlm_run.py", *alvo, "--recursos", "audio")
        assert r1.returncode == 0, (r1.returncode, r1.stderr)
        assert "nlm_coleta.py" in r1.stderr
        c = _cli("nlm_coleta.py", *alvo)
        assert c.returncode == 0, (c.returncode, c.stderr, c.stdout)
        item = json.loads(c.stdout)["itens"][0]
        assert item["registrados"] == [{"recurso": "audio", "especifico": True,
                                        "link": _link("nb-1", "art-audio-0")}], item
        pac = pac_mod.ler(pasta / "_fonte-notebooklm.md")
        assert pac.link_de("audio") == _link("nb-1", "art-audio-0")
        assert pac.status == "criado", pac.status
        assert _sidecar(pasta)["tarefas"] == []
        assert {p.name for p in pasta.iterdir()} - antes == {exe_mod.SIDECAR}, \
            "apareceu arquivo de mídia na pasta"

        r2 = _cli("nlm_run.py", *alvo, "--recursos", "audio")
        assert r2.returncode == 0, (r2.returncode, r2.stderr)
        assert len(_chamadas(estado, "generate")) == 1
        assert len(_chamadas(estado, "create")) == 1
        assert not _chamadas(estado, "download") and not _chamadas(estado, "share", "public")


# -- N2: o que é quota, e o que só parece ------------------------------------ #
def test_falha_de_generate_nao_e_lida_como_quota():
    """`"rate" in msg` casava com a palavra `generate`.

    `_rodar` compõe a mensagem com o nome do comando — "`generate audio` falhou
    (rc=1)" — e gene-RATE contém `rate`. Das 5 mensagens que `_rodar` levanta, 3
    carregam o nome do comando (timeout, saída não-JSON e rc≠0), e para o generate
    as 3 saíam como quota: exit 4, "retome amanhã", e o laço parava ali. Erro de
    uso de uma versão de outra faixa (rc=2) entrava na mesma conta.
    """
    with tempfile.TemporaryDirectory() as d:
        falhas = ["rc1", "uso", "lixo", "dorme"]
        exe, _ = _cli_falsa(Path(d), {"generate": falhas})
        if exe is None:
            return
        porta = porta_mod.PortaCLI(exe, timeout=1)
        lidas = {f: porta.gerar("nb-1", "audio", "um prompt", {"variante": "deep-dive"})
                 for f in falhas}
        como_quota = [f for f, r in lidas.items() if r.estado == porta_mod.SEM_QUOTA]
        assert not como_quota, (
            f"{len(como_quota)} de {len(falhas)} falhas de transporte do generate "
            f"lidas como quota: {como_quota}")
        assert all(r.estado == porta_mod.FALHOU for r in lidas.values()), lidas


def test_rate_limit_de_verdade_continua_sendo_quota():
    """O outro lado do conserto: não perder o caso real.

    O envelope é o que a 0.7.3 devolve de fato (`code: RATE_LIMITED`), e a task
    vazia segue valendo — é como o servidor recusa sem erro explícito, e o sinal
    sobrevive a mudança de mensagem.
    """
    with tempfile.TemporaryDirectory() as d:
        exe, _ = _cli_falsa(Path(d), {"generate": ["quota", "sem-task", "falha"]})
        if exe is None:
            return
        porta = porta_mod.PortaCLI(exe)
        pedir = lambda: porta.gerar("nb-1", "audio", "um prompt", {})   # noqa: E731
        assert pedir().estado == porta_mod.SEM_QUOTA, "o RATE_LIMITED real deixou de ser quota"
        assert pedir().estado == porta_mod.SEM_QUOTA, "task vazia deixou de ser quota"
        assert pedir().estado == porta_mod.FALHOU, "GENERATION_FAILED não é quota"


def test_quota_se_reconhece_por_termo_inteiro():
    """Só o que a CLI disse conta, e por termo inteiro — nunca por pedaço de palavra."""
    sim = [("RATE_LIMITED", "Audio generation rate limited by Google."),
           ("RATE_LIMITED", "Error: Rate limited. Retry after 30s."),
           ("NOTEBOOKLM_ERROR", "Error: Daily quota exceeded"),
           ("", "429 Too Many Requests"),
           ("", "You have reached your daily limit")]
    nao = [("", ""),
           ("GENERATION_FAILED", "Audio generation failed"),
           ("AUTH_ERROR", "Authentication error: session expired"),
           ("NOTEBOOKLM_ERROR", "Error: could not generate audio"),
           ("VALIDATION_ERROR", "Validation error: separate the sources; unlimited length"),
           ("NETWORK_ERROR", "Network error: connection reset; moderate load")]
    for codigo, mensagem in sim:
        assert porta_mod.eh_quota(codigo, mensagem), (codigo, mensagem)
    for codigo, mensagem in nao:
        assert not porta_mod.eh_quota(codigo, mensagem), (codigo, mensagem)


def test_falha_de_generate_sai_2_e_o_laco_continua():
    """A consequência do N2 no comando: falha isolada é 2, e é do ITEM.

    Lida como quota, ela saía 4 com "retome amanhã" e interrompia a matéria no
    primeiro tropeço — porque quota é da conta, e o laço para nela de propósito.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana")])
        exe, estado = _cli_falsa(d, {"generate": ["rc1", "ok"]})
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "audio")
        assert r.returncode == 2, (r.returncode, r.stderr)
        assert "quota" not in r.stderr.lower(), r.stderr
        assert len(_chamadas(estado, "generate")) == 2, "o laço parou na primeira falha"
        assert json.loads(r.stdout)["disparadas"] == 1


# -- N3: o teto de idade ------------------------------------------------------ #
class _PortaQueAindaGera(porta_mod.PortaFalsa):
    """Nada fica pronto: a listagem não traz a tarefa. É o que se vê para tarefa em
    geração — e também para tarefa morta, daí o teto de idade."""

    def recursos(self, nb):
        self._reg("recursos", nb=nb)
        return []


def test_pedido_em_guarda_a_hora():
    """Sem a hora no sidecar não há como medir horas: `pedido_em` era só a data, e
    o "teto de 6 h" multiplicava dias inteiros por 24."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())
        quando = _sidecar(pac.pasta)["tarefas"][0]["pedido_em"]
        assert len(quando) > 10 and datetime.fromisoformat(quando), \
            f"`pedido_em` guarda só a data ({quando!r}): não dá para medir horas"


def test_teto_de_idade_e_em_horas_de_relogio():
    """ "Desiste após 6 h" era, na prática, a virada do dia.

    `_dias(pedido, hoje) * 24 > 6` só é verdade com um dia inteiro de diferença.
    Pedida às 23:50 e coletada à 00:10 — 20 minutos — a tarefa era dada por morta e
    saía do sidecar (e o run seguinte a pedia de novo). Pedida às 08:00 e coletada
    às 23:59 — 16 h — seguia viva. O que o código faz tem de ser o que ele diz.
    """
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        porta = _PortaQueAindaGera()
        teto = exe_mod.IDADE_MAXIMA_H
        assert teto == 6, "os horários abaixo supõem o teto de 6 h"

        # 20 minutos, do outro lado da meia-noite: viva
        exe_mod.executar(pac, tarefas, porta, agora=datetime(2026, 8, 12, 23, 50))
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 0, 10))
        assert not rel.falhas, f"20 minutos de espera e a coleta desistiu: {rel.falhas}"
        assert len(_sidecar(pac.pasta)["tarefas"]) == 1, "o task_id foi descartado"

        # 5h59 depois do pedido: ainda dentro do teto
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 5, 49))
        assert not rel.falhas, rel.falhas

        # 6h01: passou do teto — mas com --ignorar-idade a tarefa fica
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 5, 51),
                              forcar_idade=True)
        assert not rel.falhas and len(_sidecar(pac.pasta)["tarefas"]) == 1

        # 6h01, sem a flag: desiste, e a mensagem diz o teto que foi aplicado
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 5, 51))
        assert rel.falhas, "6h01 pendente e a coleta não desistiu"
        assert f"{teto} h" in rel.falhas[0][1], rel.falhas
        assert _sidecar(pac.pasta)["tarefas"] == []

        # e o caso espelhado: tudo no MESMO dia. Pedida às 08:00, às 14:01 já são
        # 6h01 — antes ela seguia viva até a meia-noite, 16 h depois do pedido
        exe_mod.executar(pac_mod.ler(caminho), tarefas, porta, agora=datetime(2026, 8, 14, 8, 0))
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 14, 13, 59))
        assert not rel.falhas, rel.falhas
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 14, 14, 1))
        assert rel.falhas, "6h01 pendente no mesmo dia e a coleta não desistiu"


def test_sidecar_so_com_data_nao_mata_tarefa_por_falta_da_hora():
    """Sidecar gravado até a 0.5.0 traz `pedido_em` só com a data.

    A hora não foi guardada, e inventá-la seria fingir precisão: supor meia-noite
    daria "24 h" a uma tarefa pedida às 23:50 e coletada dez minutos depois. A data
    sozinha vale como o FIM daquele dia — o engano possível é esperar demais, nunca
    matar tarefa viva.
    """
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("audio", "deep-dive")])
        porta = _PortaQueAindaGera()
        exe_mod.executar(pac, tarefas, porta)
        side = _sidecar(pac.pasta)
        side["tarefas"][0]["pedido_em"] = "2026-08-12"       # a forma da 0.5.0
        (pac.pasta / exe_mod.SIDECAR).write_text(json.dumps(side), encoding="utf-8")

        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 0, 10))
        assert not rel.falhas, f"tarefa de ontem à noite dada por morta: {rel.falhas}"
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 5, 59))
        assert not rel.falhas, rel.falhas
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta, agora=datetime(2026, 8, 13, 6, 1))
        assert rel.falhas, "passou do teto contado do fim do dia e não desistiu"

    # Sem saber quando foi pedida — ausente, ilegível, ou com fuso (editada à mão),
    # que não se subtrai da hora local — não se desiste, e sobretudo não se quebra.
    for ruim in ("", "ontem", None, "2026-08-12T10:00:00+00:00"):
        assert exe_mod.idade_em_horas(ruim, datetime(2026, 8, 20)) == 0.0, repr(ruim)


def test_ajuda_da_coleta_anuncia_o_teto_que_o_codigo_usa():
    """A ajuda dizia "6h" num literal solto, ao lado de um código que media dias.
    Agora o número sai da constante — mudar um sem o outro deixa de ser possível."""
    teto = f"{exe_mod.IDADE_MAXIMA_H} h"
    r = _cli("nlm_coleta.py", "--help")
    assert r.returncode == 0, r.stderr
    assert teto in " ".join(r.stdout.split()), r.stdout
    # o SKILL.md não tem como citar a constante — então o teste cita por ele
    skill = ROOT.parent / "SKILL.md"
    if skill.is_file():
        assert f"**{teto}**" in skill.read_text(encoding="utf-8"), \
            f"o SKILL.md não anuncia o teto de {teto}"


# -- N4: pacote sem tarefa, teto e nível -------------------------------------- #
def test_pacote_sem_tarefa_nao_ganha_notebook():
    """Áudio já feito (a mídia antiga está na pasta) e pacote sem notebook: o plano
    não tinha tarefa nenhuma, e mesmo assim o executor criava um notebook vazio e
    subia as fontes — 1 notebook órfão por pacote já pronto da matéria."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        pasta = assuntos / "crase" / "padrao--pestana"
        pac = pac_mod.ler(pasta / "_fonte-notebooklm.md")
        (pasta / _midia_antiga(pac, "podcast", ".m4a")).write_bytes(b"feito a mao no Estudio")

        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "audio")
        criados = len(_chamadas(estado, "create"))
        assert criados == 0, f"{criados} notebook criado para pacote sem tarefa nenhuma"
        assert not _chamadas(estado, "source", "add"), "subiu fonte para notebook que não devia existir"
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert pac_mod.ler(pasta / "_fonte-notebooklm.md").notebook_id == ""
        # pulado não é silêncio: vai no JSON, com o motivo
        ocioso = json.loads(r.stdout)["sem_nada_a_fazer"]
        assert [i["assunto"] for i in ocioso] == ["crase"], ocioso
        assert ocioso[0]["pulados"], ocioso


def test_recursos_nada_continua_criando_o_notebook():
    """O contrário do anterior, para o conserto não levar junto o que é pedido de
    propósito: `--recursos nada` É "crie o notebook e suba as fontes, sem recurso"."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "nada")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert len(_chamadas(estado, "create")) == 1
        assert len(_chamadas(estado, "source", "add")) == 1
        assert not _chamadas(estado, "generate")
        pac = pac_mod.ler(assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md")
        assert pac.status == "criado" and pac.url == plano_mod.url_do_notebook("nb-1")


def test_limite_conta_trabalho_e_nao_pacote_ja_concluido():
    """`--limite N` cortava os N primeiros PACOTES, concluídos ou não.

    No segundo dia os N primeiros são justamente os que já foram feitos: o comando
    rodava, dizia "0 disparadas" e nunca passava deles. Aqui o primeiro pacote está
    concluído de verdade (notebook criado, link do áudio registrado) e `--limite 1`
    tem de alcançar o segundo.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana"),
                                       ("sintaxe", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)
        pedido = ("--recursos", "audio")
        _cli("nlm_run.py", *alvo, *pedido, "--assunto", "crase")
        _cli("nlm_coleta.py", *alvo)
        assert len(_chamadas(estado, "generate")) == 1

        seco = _cli("nlm_run.py", *alvo, *pedido, "--limite", "1", "--dry-run")
        plano = json.loads(seco.stdout)
        assert plano["a_disparar"] == 1, f"o teto foi gasto com pacote concluído: {plano}"

        r = _cli("nlm_run.py", *alvo, *pedido, "--limite", "1")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert len(_chamadas(estado, "generate")) == 2, \
            "`--limite 1` não saiu do pacote que já estava concluído"
        assert _sidecar(assuntos / "regencia" / "padrao--pestana")["tarefas"], "era a vez da regência"
        assert not (assuntos / "sintaxe" / "padrao--pestana" / exe_mod.SIDECAR).exists(), \
            "o teto de 1 deixou passar o terceiro"


def test_filtro_por_nivel():
    """Com os dois níveis de cada assunto no vault, rodar a matéria pedia 2 recursos
    por assunto — e a quota é diária. `--nivel` escolhe um."""
    with tempfile.TemporaryDirectory() as d:
        assuntos = _montar_materia(Path(d), [("crase", "padrao--pestana"),
                                             ("crase", "detalhado--pestana"),
                                             ("regencia", "padrao--pestana")])
        if assuntos is None:
            return
        pedido = ("--recursos", "audio", "--dry-run")
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--nivel", "detalhado", *pedido)
        assert r.returncode == 0, r.stderr
        itens = json.loads(r.stdout)["itens"]
        assert [(i["assunto"], i["pacote"]) for i in itens] == \
            [("crase", "detalhado--pestana")], itens
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--nivel", "padrao", *pedido)
        assert json.loads(r.stdout)["a_disparar"] == 2
        # a coleta compartilha a seleção de pacotes — o filtro vale para ela também
        c = _cli("nlm_coleta.py", "--assuntos-dir", str(assuntos), "--nivel", "padrao",
                 "--dry-run")
        assert c.returncode == 0, c.stderr


def test_niveis_sao_os_da_concurso_aprofunda():
    """Guarda cruzada: o nível é o prefixo da pasta `{nivel}--{fonte}`, e quem define
    os níveis é o `aprofundamento_id.py` da skill irmã. Nível novo lá avisa aqui."""
    fonte = _da_irma("concurso-aprofunda", "scripts", "aprofundamento_id.py")
    if fonte is None:
        return
    m = re.search(r"^NIVEIS\s*=\s*\(([^)]*)\)", fonte.read_text(encoding="utf-8"), re.M)
    assert m, "não achei NIVEIS no aprofundamento_id.py"
    assert tuple(re.findall(r'"([a-z]+)"', m.group(1))) == plano_mod.NIVEIS


# -- N5: a versão da CLI ------------------------------------------------------ #
def test_versao_fora_da_faixa_avisa_sem_travar():
    """Nesta máquina há duas instalações: 0.3.4 no PATH e a da faixa na `.venv`.

    Fora de um projeto com `.venv`, o comando pega a do PATH — a faixa que guarda a
    credencial em outro caminho e aceita outras flags — e nada dizia isso: o sintoma
    era um `Auth not found` sem causa aparente. O aviso sai ANTES de tocar a rede e
    vai também no JSON; não trava, porque a faixa pode estar só desatualizada.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana")])
        exe, estado = _cli_falsa(d, {"versao": "0.3.4"})
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)

        r = _cli("nlm_run.py", *alvo, "--recursos", "audio", "--assunto", "crase")
        assert "0.3.4" in r.stderr and ">=0.8.7,<0.9" in r.stderr, \
            f"versão fora da faixa e nenhum aviso: {r.stderr!r}"
        saida = json.loads(r.stdout)
        assert "0.3.4" in saida.get("aviso_versao", ""), saida
        assert r.returncode == 0 and saida["disparadas"] == 1, "o aviso travou a execução"
        c = _cli("nlm_coleta.py", *alvo)
        assert "0.3.4" in c.stderr, f"a coleta não avisou: {c.stderr!r}"

        # dentro da faixa: silêncio
        (estado / "roteiro.json").write_text(json.dumps({"versao": "0.8.7"}), encoding="utf-8")
        r = _cli("nlm_run.py", *alvo, "--recursos", "audio", "--assunto", "regencia")
        assert "AVISO" not in r.stderr, r.stderr
        assert "aviso_versao" not in json.loads(r.stdout)


def test_aviso_de_versao_cobre_abaixo_acima_e_ilegivel():
    assert porta_mod.aviso_de_versao("0.8.7") == ""
    assert porta_mod.aviso_de_versao("0.8.12") == ""
    # 0.7.3 foi a faixa até a 0.7.0 da skill: hoje avisa, porque não renova mais a
    # sessão; 0.8.6 avisa porque o piso é a versão que de fato rodou contra a conta
    for fora in ("0.3.4", "0.7.3", "0.8.6", "0.9.0", "1.0.0"):
        assert fora in porta_mod.aviso_de_versao(fora), fora
    # versão ilegível não é versão boa: avisa, sem inventar número
    assert porta_mod.aviso_de_versao(""), "versão ilegível passou em silêncio"


def test_faixa_verificada_e_a_do_requirements():
    """Guarda cruzada: a faixa mora em dois lugares (o `pip` lê um, o aviso lê o
    outro). Subir a faixa no `requirements.txt` sem subir aqui faria o aviso
    disparar para a versão recém-instalada."""
    req = ROOT.parent / "requirements.txt"
    if not req.is_file():
        return
    m = re.search(r"^notebooklm-py>=([\d.]+),<([\d.]+)", req.read_text(encoding="utf-8"), re.M)
    assert m, "não achei o pin da notebooklm-py no requirements.txt"
    tupla = lambda v: tuple(int(x) for x in v.split("."))      # noqa: E731
    minima, teto = porta_mod.FAIXA_VERIFICADA
    assert tupla(m.group(1)) == minima, (m.group(1), minima)
    assert tupla(m.group(2)) == teto, (m.group(2), teto)


# --------------------------------------------------------------------------- #
# 0.7.0 — a porta manda a cada subcomando o que ELE aceita, e o dublê confere
# --------------------------------------------------------------------------- #
def _falsa(*argv: str, pasta: Path) -> subprocess.CompletedProcess:
    """O dublê, chamado direto — para afirmar sobre ELE."""
    return subprocess.run([sys.executable, str(CLI_FALSA), *argv], capture_output=True,
                          text=True, env={**os.environ, "NLM_FALSA_DIR": str(pasta)})


def test_duble_recusa_o_que_a_cli_real_recusa():
    """O dublê aceitava QUALQUER opção em qualquer subcomando. Foi por isso que a
    skill anunciou por meses `report:briefing` e `report:blog` — que a CLI real não
    tem — com a suíte verde, e é por isso que mandar `--length` ao `quiz` passaria
    sem ninguém ver. Agora ele responde como o Click: exit 2 e o erro no stderr.

    Na 0.7.x os dois primeiros casos eram `--language` em `quiz` e em `flashcards`;
    a 0.8 passou a aceitá-lo nos dois, e a lista seguiu o `--help` real."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        recusados = [
            (("generate", "quiz", "p", "-n", "nb", "--length", "long"), "No such option: --length"),
            (("generate", "flashcards", "p", "-n", "nb", "--format", "brief"), "No such option: --format"),
            (("generate", "mind-map", "um prompt", "-n", "nb"), "unexpected extra argument"),
            (("generate", "mind-map", "-n", "nb", "--no-wait"), "No such option: --no-wait"),
            (("generate", "report", "p", "-n", "nb", "--format", "briefing"), "Invalid value for '--format'"),
            (("generate", "report", "p", "-n", "nb", "--format", "blog"), "Invalid value for '--format'"),
            (("generate", "audio", "p", "-n", "nb", "--quantity", "more"), "No such option: --quantity"),
            (("generate", "video", "p", "-n", "nb", "--length", "long"), "No such option: --length"),
            (("generate", "audio", "p", "outro", "-n", "nb"), "unexpected extra argument"),
            (("artifact", "list", "-n", "nb", "--type", "podcast"), "Invalid value for '--type'"),
            (("share", "add", "-n", "nb"), "Missing argument"),
            (("share", "add", "a@example.com", "-n", "nb", "--permission", "owner"), "Invalid value"),
            (("share", "public", "--enable", "-n", "nb"), "No such command"),
            (("download", "audio", "x.m4a", "-n", "nb"), "No such command"),
        ]
        for argv, erro in recusados:
            r = _falsa(*argv, "--json", pasta=d)
            assert r.returncode == 2, f"{' '.join(argv)} foi aceito (rc={r.returncode})"
            assert erro in r.stderr and not r.stdout.strip(), (argv, r.stderr)
        aceitos = [
            ("generate", "quiz", "p", "-n", "nb", "--no-wait", "--quantity", "more", "--difficulty", "hard"),
            ("generate", "flashcards", "p", "-n", "nb", "--no-wait"),
            ("generate", "flashcards", "p", "-n", "nb", "--no-wait", "--language", "pt_BR", "--text-only"),
            ("generate", "report", "-n", "nb", "--format", "briefing-doc", "--append", "p", "--language", "pt_BR"),
            ("generate", "audio", "p", "-n", "nb", "--no-wait", "--language", "pt_BR", "--format", "debate", "--length", "long"),
            ("generate", "video", "p", "-n", "nb", "--no-wait", "--language", "pt_BR", "--format", "brief"),
            ("artifact", "list", "-n", "nb"),
            ("share", "status", "-n", "nb"),
            ("share", "add", "a@example.com", "-n", "nb", "--permission", "viewer", "--no-notify"),
        ]
        for argv in aceitos:
            r = _falsa(*argv, "--json", pasta=d)
            assert r.returncode == 0, (argv, r.stderr)
            json.loads(r.stdout)


def test_toda_variante_anunciada_e_aceita_pela_cli():
    """Para cada recurso que a skill diz gerar, e cada variante que ela anuncia, a
    `PortaCLI` de verdade monta o comando e o dublê estrito o aceita. Até a 0.6.0,
    2 das 10 variantes anunciadas (`report:briefing` e `report:blog`) eram erro de
    uso na CLI real: o `--format` do relatório é `briefing-doc` e `blog-post`."""
    with tempfile.TemporaryDirectory() as d:
        exe, estado = _cli_falsa(Path(d))
        if exe is None:
            return
        porta = porta_mod.PortaCLI(exe)
        recusadas = []
        for tipo, (variantes, _) in plano_mod.GERAVEIS.items():
            for variante in variantes or ("",):
                for nivel in ("padrao", "detalhado"):
                    r = porta.gerar("nb-1", tipo, "um prompt",
                                    {"variante": variante, "nivel": nivel})
                    if r.estado != porta_mod.PENDENTE:
                        recusadas.append(f"{tipo}:{variante} ({nivel}) — {r.detalhe}")
        assert not recusadas, (f"{len(recusadas)} combinação(ões) que a skill anuncia "
                               f"e a CLI recusa: {recusadas}")
        assert len(_chamadas(estado, "generate")) == 2 * sum(
            len(v) or 1 for v, _ in plano_mod.GERAVEIS.values())


def test_cada_subcomando_recebe_so_o_que_aceita():
    """`--language` vai para áudio, vídeo e relatório, e NÃO para teste e cartões,
    que não o têm; quantidade e dificuldade seguem o nível, como manda o roteiro do
    pacote (Standard/Medium na revisão, More/Hard no detalhado)."""
    with tempfile.TemporaryDirectory() as d:
        exe, estado = _cli_falsa(Path(d))
        if exe is None:
            return
        porta = porta_mod.PortaCLI(exe)
        for tipo in plano_mod.GERAVEIS:
            porta.gerar("nb-1", tipo, "o prompt do pacote", {"nivel": "detalhado"})
        porta.gerar("nb-1", "teste", "o prompt do pacote", {"nivel": "padrao"})
        argvs = {a[1]: a for a in _chamadas(estado, "generate")[:5]}
        assert set(argvs) == {"audio", "video", "report", "flashcards", "quiz"}
        for sub in ("audio", "video", "report"):
            assert argvs[sub][argvs[sub].index("--language") + 1] == "pt_BR", sub
        for sub in ("quiz", "flashcards"):
            a = argvs[sub]
            assert "--language" not in a, f"{sub} não tem --language"
            assert a[a.index("--quantity") + 1] == "more", a
            assert a[a.index("--difficulty") + 1] == "hard", a
        assert all("--no-wait" in a and a[2] == "o prompt do pacote" for a in argvs.values())
        padrao = _chamadas(estado, "generate")[5]
        assert padrao[padrao.index("--quantity") + 1] == "standard"
        assert padrao[padrao.index("--difficulty") + 1] == "medium"


def test_duracao_do_audio_segue_o_nivel():
    """O roteiro do pacote pede áudio de duração Default na revisão e Longer no nível
    detalhado. A automação mandava `--length long` para os dois — no `padrao`, um
    áudio mais longo (e mais caro em cota) do que o pacote manda gerar. Duração pedida
    explicitamente continua valendo sobre o nível."""
    with tempfile.TemporaryDirectory() as d:
        exe, estado = _cli_falsa(Path(d))
        if exe is None:
            return
        porta = porta_mod.PortaCLI(exe)
        for opcoes in ({"nivel": "padrao"}, {"nivel": "detalhado"},
                       {"nivel": "padrao", "duracao": "short"}):
            r = porta.gerar("nb-1", "audio", "o prompt do pacote", opcoes)
            assert r.estado == porta_mod.PENDENTE, r.detalhe
        duracoes = [a[a.index("--length") + 1] for a in _chamadas(estado, "generate")]
        assert duracoes == ["default", "long", "short"], duracoes


def test_relatorio_de_formato_pronto_leva_o_prompt_por_append():
    """Na biblioteca o prompt posicional só vale para `--format custom`: nos outros
    formatos ela usa o prompt embutido e descarta o posicional, e com `briefing-doc`
    ainda troca o formato para `custom` calada. O prompt do pacote só chega a um
    formato pronto por `--append`."""
    with tempfile.TemporaryDirectory() as d:
        exe, estado = _cli_falsa(Path(d))
        if exe is None:
            return
        porta = porta_mod.PortaCLI(exe)
        porta.gerar("nb-1", "relatorio", "o prompt", {"variante": "custom"})
        for variante in ("study-guide", "briefing-doc", "blog-post"):
            porta.gerar("nb-1", "relatorio", "o prompt", {"variante": variante})
        custom, *prontos = _chamadas(estado, "generate", "report")
        assert custom[2] == "o prompt" and "--append" not in custom
        assert custom[custom.index("--format") + 1] == "custom"
        for a in prontos:
            assert a[a.index("--append") + 1] == "o prompt", a
            assert a[2] == "-n", f"o prompt foi também como posicional: {a}"


def _cli_real() -> str | None:
    """O `notebooklm` da `.venv` do projeto, se existir e estiver na faixa verificada.

    A versão é lida do nome do `dist-info` instalado, sem executar nada: o único
    comando que este arquivo roda no executável real é `--help`.
    """
    for base in Path(__file__).resolve().parents:
        cand = base / ".venv" / "bin" / "notebooklm"
        if cand.is_file():
            for info in (base / ".venv" / "lib").glob(
                    "python*/site-packages/notebooklm_py-*.dist-info"):
                versao = info.name[len("notebooklm_py-"):-len(".dist-info")]
                if porta_mod.aviso_de_versao(versao) == "":
                    return str(cand)
            return None
    return None


def test_duble_espelha_o_help_da_cli_real():
    """O dublê só é estrito do jeito certo se a lista dele for a da CLI. Onde a
    `notebooklm-py` da faixa verificada está instalada, cada subcomando do dublê é
    comparado com o `--help` do executável real: mesmas opções, mesmas escolhas,
    mesma aridade de posicionais. Só `--help` é chamado — nada de rede, e com
    `NOTEBOOKLM_HOME` num temporário para nem tocar o perfil do usuário. Sem a
    biblioteca, o teste se abstém (a suíte passa sem ela)."""
    exe = _cli_real()
    if exe is None:
        return
    sys.path.insert(0, str(CLI_FALSA.parent))
    import cli_falsa
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "NOTEBOOKLM_HOME": d}
        for sub, (minimo, maximo, opcoes, escolhas) in cli_falsa.COMANDOS.items():
            r = subprocess.run([exe, *sub, "--help"], capture_output=True, text=True,
                               env=env, timeout=60)
            assert r.returncode == 0, (sub, r.stderr)
            uso = re.search(r"^Usage: .*?\[OPTIONS\](.*)$", r.stdout, re.M).group(1).split()
            assert (sum(not p.startswith("[") for p in uso), len(uso)) == (minimo, maximo), \
                f"{' '.join(sub)}: posicionais {uso}"
            reais, reais_escolhas = set(), {}
            for linha in r.stdout.split("Options:", 1)[1].splitlines():
                if not re.match(r"^  -", linha):
                    continue
                cabeca = re.split(r"\s{2,}", linha.strip(), maxsplit=1)[0]
                nomes = re.findall(r"(?<![\w-])(--?[A-Za-z][\w-]*)", cabeca.split("[")[0])
                reais.update(nomes)
                m = re.search(r"\[([^\]\s]+\|[^\]\s]+)\]", cabeca)
                if m:
                    for nome in nomes:
                        reais_escolhas[nome] = tuple(m.group(1).split("|"))
            reais.discard("--help")
            assert set(opcoes) == reais, (
                f"{' '.join(sub)}: só no dublê {sorted(set(opcoes) - reais)}, "
                f"só na CLI {sorted(reais - set(opcoes))}")
            assert escolhas == reais_escolhas, (sub, escolhas, reais_escolhas)


# --------------------------------------------------------------------------- #
# 0.7.0 — compartilhar com PESSOAS, e as contas fora de toda saída
# --------------------------------------------------------------------------- #
ANA, BIA = "ana.zq7@example.com", "bia.zq7@example.com"


def _montar_concurso(d: Path, aprofundamentos: list, contas=None) -> Path | None:
    """Uma matéria DENTRO da pasta de um concurso, como no vault: a raiz tem o
    `.meta.json` que a concurso-prep grava (aqui só a existência dele importa — é
    por ele que se acha a raiz) e, se `contas` vier, o `.notebooklm.json`."""
    raiz = d / "X_2026"
    materia = raiz / "_COMUM" / "03-APROFUNDAMENTO" / "portugues"
    materia.mkdir(parents=True, exist_ok=True)
    (raiz / ".meta.json").write_text('{"concurso": "X_2026"}\n', encoding="utf-8")
    if contas is not None:
        (raiz / ".notebooklm.json").write_text(
            json.dumps({"compartilhar_com": contas}), encoding="utf-8")
    return _montar_materia(materia, aprofundamentos)


def _sem_conta(texto: str, onde: str) -> None:
    """Nenhuma conta, nem pedaço dela, no texto."""
    for pedaco in ("example.com", "zq7", "@"):
        assert pedaco not in texto, f"conta vazou em {onde}: …{pedaco}…"


def test_contas_do_concurso_vem_da_raiz_e_nao_saem_em_texto():
    """A lista mora em `<CONCURSO>/.notebooklm.json`, e a raiz se acha pelo
    `.meta.json` subindo da pasta do pacote. O que este módulo deixa mostrar é
    contagem: nem o `repr`, nem o resumo, nem o motivo de um arquivo ruim citam conta."""
    import contas as contas_mod
    with tempfile.TemporaryDirectory() as d:
        raiz = Path(d) / "X_2026"
        pasta = raiz / "_COMUM" / "03-APROFUNDAMENTO" / "portugues" / "assuntos" / "crase" / "padrao--x"
        pasta.mkdir(parents=True)

        c = contas_mod.carregar(pasta)
        assert c.estado == contas_mod.SEM_RAIZ and c.para_a_porta() is None and not c.problema
        (raiz / ".meta.json").write_text("{}", encoding="utf-8")
        assert contas_mod.raiz_do_concurso(pasta) == raiz.resolve()

        c = contas_mod.carregar(pasta)
        assert c.estado == contas_mod.SEM_ARQUIVO and c.para_a_porta() is None
        assert not c.problema, "arquivo ausente não é erro: só não se compartilha"
        assert "nenhum notebook foi compartilhado" in c.motivo

        arquivo = raiz / ".notebooklm.json"
        arquivo.write_text(json.dumps({"compartilhar_com": [
            ANA, f"  {BIA} ", ANA.upper(), "sem arroba example.com", "--permission@example.com",
            7, None]}), encoding="utf-8")
        c = contas_mod.carregar(pasta)
        assert c.para_a_porta() == [ANA, BIA], "duplicata (a menos de caixa) e espaço saem"
        assert c.recusadas == 4 and c.problema, c.resumo()
        assert c.resumo() == {"estado": "ok", "contas": 2, "recusadas": 4, "motivo": c.motivo}
        for texto in (repr(c), json.dumps(c.resumo(), ensure_ascii=False), c.motivo):
            _sem_conta(texto, "contas.Contas")

        for ruim in ('{"compartilhar_com": "' + ANA + '"}', "[1, 2]", '{"compartilhar_com": [', ""):
            arquivo.write_text(ruim, encoding="utf-8")
            c = contas_mod.carregar(pasta)
            assert c.estado == contas_mod.INVALIDO and c.problema and c.para_a_porta() is None, ruim
            _sem_conta(c.motivo + repr(c), "o motivo do arquivo inválido")

        # raiz dita à mão (não há `.meta.json`), e o desligamento pedido
        outro = Path(d) / "solto"
        outro.mkdir()
        (outro / ".notebooklm.json").write_text(json.dumps({"compartilhar_com": [ANA]}),
                                                encoding="utf-8")
        assert contas_mod.carregar(Path(d), concurso_dir=outro).para_a_porta() == [ANA]
        c = contas_mod.carregar(pasta, desligado=True)
        assert c.estado == contas_mod.DESLIGADO and c.para_a_porta() is None and not c.problema


def test_quem_ja_tem_acesso_nao_e_adicionado_de_novo():
    """O compartilhamento roda a cada conferência, e `share add` em quem já está no
    notebook é o mesmo RPC do `share update`: rebaixaria a leitor quem o dono
    promoveu a editor. Lê-se quem já tem acesso, e só entra quem falta."""
    porta = porta_mod.PortaFalsa(acessos={"nb-1": [ANA.upper()]})
    resumo = exe_mod.compartilhar("nb-1", porta, [ANA, BIA])
    assert resumo == {"contas": 2, "ja_tinham": 1, "adicionadas": 1, "falhas": 0}, resumo
    assert [kw["conta"] for m, kw in porta.chamadas if m == "compartilhar"] == [BIA]
    # de novo: ninguém falta, nada é chamado além da leitura
    resumo = exe_mod.compartilhar("nb-1", porta, [ANA, BIA])
    assert resumo == {"contas": 2, "ja_tinham": 2, "adicionadas": 0, "falhas": 0}, resumo
    assert [m for m, _ in porta.chamadas].count("compartilhar") == 1


def test_notebook_e_compartilhado_antes_de_subir_as_fontes():
    """O `nlm_run` só compartilha o notebook que ELE cria. Se o envio de uma fonte
    cai depois da criação, a execução seguinte acha o notebook pronto e não o
    compartilharia mais — então o compartilhamento vem logo depois de criar."""
    class FonteCai(porta_mod.PortaFalsa):
        def subir_fonte(self, nb, caminho):
            raise porta_mod.ErroDaPorta("`source add` falhou (rc=1)")

    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        porta = FonteCai()
        try:
            exe_mod.executar(pac_mod.ler(caminho), [], porta, contas=[ANA, BIA])
        except porta_mod.ErroDaPorta:
            pass
        else:
            raise AssertionError("a queda no envio da fonte tem de subir")
        assert [kw["conta"] for m, kw in porta.chamadas if m == "compartilhar"] == [ANA, BIA], \
            "o notebook ficou criado e sem compartilhar"
        assert pac_mod.ler(caminho).notebook_id == "nb-1"


def test_notebook_criado_e_compartilhado_com_as_contas_como_leitoras():
    """Ao criar o notebook, a skill dá acesso de LEITURA a cada conta do
    `.notebooklm.json` do concurso — com o `share add` de verdade, sem link público
    e sem e-mail de aviso (seria um por notebook). E a saída só traz contagem."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")], contas=[ANA, BIA])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "nada")
        assert r.returncode == 0, (r.returncode, r.stderr)
        adds = _chamadas(estado, "share", "add")
        assert [a[2:] for a in adds] == [
            [conta, "-n", "nb-1", "--permission", "viewer", "--no-notify", "--json"]
            for conta in (ANA, BIA)], adds
        assert len(_chamadas(estado, "share", "status")) == 1
        assert not _chamadas(estado, "share", "public"), "link público não faz parte do fluxo"
        saida = json.loads(r.stdout)
        assert saida["compartilhamento"] == {"estado": "ok", "contas": 2}, saida
        assert saida["itens"][0]["compartilhamento"] == {
            "contas": 2, "ja_tinham": 0, "adicionadas": 2, "falhas": 0}, saida["itens"][0]
        assert "2 conta(s)" in r.stderr
        _sem_conta(r.stdout + r.stderr, "saída do nlm_run")

        # o notebook que JÁ existia não é compartilhado de novo pelo run: isso é do conferir
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "nada")
        assert len(_chamadas(estado, "share", "add")) == 2
        assert len(_chamadas(estado, "share", "status")) == 1


def test_sem_arquivo_de_contas_nao_compartilha_e_diz():
    """Arquivo ausente não é erro: nenhum `share` é chamado, a saída é 0 — e o
    comando DIZ que não compartilhou, senão quem esperava o contrário não saberia."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "nada")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert not _chamadas(estado, "share"), _chamadas(estado, "share")
        assert json.loads(r.stdout)["compartilhamento"]["estado"] == "sem-arquivo"
        assert ".notebooklm.json" in r.stderr and "nenhum notebook foi compartilhado" in r.stderr


def test_sem_compartilhar_pula_e_concurso_dir_aponta_a_raiz():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana"),
                                        ("regencia", "padrao--pestana")], contas=[ANA])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe, "--recursos", "nada")
        r = _cli("nlm_run.py", *alvo, "--assunto", "crase", "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert not _chamadas(estado, "share"), "--sem-compartilhar compartilhou"
        assert json.loads(r.stdout)["compartilhamento"]["estado"] == "desligado"

        # sem `.meta.json` não há como achar a raiz: diz isso, e --concurso-dir resolve
        (d / "X_2026" / ".meta.json").unlink()
        r = _cli("nlm_run.py", *alvo, "--assunto", "regencia", "--dry-run")
        assert json.loads(r.stdout)["compartilhamento"]["estado"] == "sem-raiz", r.stdout
        r = _cli("nlm_run.py", *alvo, "--assunto", "regencia",
                 "--concurso-dir", str(d / "X_2026"))
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert len(_chamadas(estado, "share", "add")) == 1


def test_as_contas_nunca_aparecem_em_saida_nenhuma():
    """Nem em stdout, nem em stderr, nem no JSON, nem no sidecar, nem no pacote, nem
    em mensagem de erro — inclusive quando o `share add` falha e o servidor devolve
    o e-mail DENTRO da mensagem, e quando a lista traz entrada malformada. O ciclo
    inteiro roda aqui, pelos três comandos, com a porta de verdade."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(
            d, [("crase", "padrao--pestana"), ("regencia", "padrao--pestana")],
            contas=[ANA, BIA, "outra.zq7 example.com", 7])
        exe, estado = _cli_falsa(d, {"share_add": ["ok", "erro"],
                                     "compartilhados": {"nb-2": [ANA]}})
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)
        passos = [
            ("situação", _cli("nlm_run.py", *alvo)),
            ("dry-run", _cli("nlm_run.py", *alvo, "--recursos", "audio", "--dry-run")),
            ("run", _cli("nlm_run.py", *alvo, "--recursos", "audio")),
            ("coleta", _cli("nlm_coleta.py", *alvo)),
            ("conferir --dry-run", _cli("nlm_conferir.py", *alvo, "--dry-run")),
            ("conferir", _cli("nlm_conferir.py", *alvo)),
            ("conferir --forcar", _cli("nlm_conferir.py", *alvo, "--forcar")),
        ]
        for nome, r in passos:
            assert r.stdout.strip(), f"{nome} não produziu saída: {r.stderr}"
            _sem_conta(r.stdout, f"stdout de {nome}")
            _sem_conta(r.stderr, f"stderr de {nome}")

        # o compartilhamento ACONTECEU, e a falha foi contada — não é silêncio vazio
        run = json.loads(dict(passos)["run"].stdout)
        feitos = {i["assunto"]: i["compartilhamento"] for i in run["itens"]}
        assert feitos["crase"] == {"contas": 2, "ja_tinham": 0, "adicionadas": 1, "falhas": 1,
                                   "motivo": "a CLI recusou: NOTEBOOKLM_ERROR"}, feitos
        assert feitos["regencia"] == {"contas": 2, "ja_tinham": 1, "adicionadas": 1,
                                      "falhas": 0}, feitos
        assert run["compartilhamento"]["recusadas"] == 2
        assert dict(passos)["run"].returncode == 2, "falha de compartilhamento saiu 0"
        # e o conferir completou o que tinha falhado
        conf = json.loads(dict(passos)["conferir"].stdout)
        assert {i["assunto"]: i["compartilhamento"]["adicionadas"] for i in conf["itens"]} == \
            {"crase": 1, "regencia": 0}, conf
        assert len(_chamadas(estado, "share", "add")) == 4

        # nada no vault além do arquivo que o usuário escreveu
        for arq in sorted((d / "X_2026").rglob("*")):
            if arq.is_file() and arq.name != ".notebooklm.json":
                _sem_conta(arq.read_text(encoding="utf-8"), str(arq.relative_to(d)))


def test_falha_ao_ler_os_acessos_nao_cita_conta_e_sai_2():
    """Se nem dá para ler quem já tem acesso, não se adiciona às cegas (rebaixaria
    editor). Vira falha contada, com o `code` da CLI e mais nada — a mensagem do
    servidor pode citar conta."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")], contas=[ANA, BIA])
        exe, estado = _cli_falsa(d, {"share_status": "erro", "compartilhados": {"nb-1": [ANA]}})
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "nada")
        assert r.returncode == 2, (r.returncode, r.stderr)
        assert not _chamadas(estado, "share", "add"), "adicionou sem saber quem já tinha acesso"
        feito = json.loads(r.stdout)["itens"][0]["compartilhamento"]
        assert feito["falhas"] == 2 and "NOTEBOOKLM_ERROR" in feito["motivo"], feito
        _sem_conta(r.stdout + r.stderr, "saída com o share status caído")
        # a porta, sozinha: a exceção não carrega a mensagem do servidor
        try:
            porta_mod.PortaCLI(exe).leitores("nb-1")
        except porta_mod.ErroDaPorta as e:
            _sem_conta(f"{e} {e.do_servidor} {e.__cause__} {e.__context__}", "ErroDaPorta")
        else:
            raise AssertionError("a leitura caída deveria levantar")


def test_arquivo_de_contas_invalido_nao_compartilha_e_sai_2():
    """O usuário PEDIU compartilhamento (o arquivo existe) e ele não vai sair: isso
    não pode terminar em 0. E o motivo não repete o conteúdo do arquivo."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        (d / "X_2026" / ".notebooklm.json").write_text(
            '{"compartilhar_com": "' + ANA + '"}', encoding="utf-8")
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--recursos", "nada")
        assert r.returncode == 2, (r.returncode, r.stderr)
        assert not _chamadas(estado, "share")
        assert len(_chamadas(estado, "create")) == 1, "o resto do trabalho não para por isso"
        assert json.loads(r.stdout)["compartilhamento"]["estado"] == "invalido"
        _sem_conta(r.stdout + r.stderr, "saída com o arquivo inválido")


# --------------------------------------------------------------------------- #
# 0.7.0 — conferir: o que já existe no notebook vira link
# --------------------------------------------------------------------------- #
def _pacote_com_notebook(d: Path, nb: str = "nb-velho", **campos) -> Path | None:
    """Um pacote real cujo notebook já existe — o caso do `conferir`. Os três campos
    são os que `executor.garantir_notebook` grava ao criar."""
    assuntos = _montar_concurso(d, [("crase", "padrao--pestana")])
    if assuntos is None:
        return None
    caminho = assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md"
    pac_mod.gravar_campos(caminho, {"notebooklm_id": nb,
                                    "notebooklm_url": plano_mod.url_do_notebook(nb),
                                    "notebooklm_status": "criado", **campos})
    return caminho


def _na_conta(estado: Path) -> list:
    """O que o comando fez NA CONTA: os dois primeiros argumentos de cada chamada,
    sem a sondagem de versão (que não fala com o NotebookLM)."""
    return [a[:2] for a in _chamadas(estado) if a != ["--version"]]


def _art(ident: str, tipo: str, status: str = "completed", titulo: str = "") -> dict:
    return {"id": ident, "type_id": tipo, "status": status, "title": titulo or ident,
            "created_at": "2026-11-30T10:00:00"}


def test_tarefa_dada_por_perdida_e_recuperada_pelo_conferir():
    """A coleta desiste da tarefa depois do teto, e o `nlm_run` seguinte a pediria de
    novo. Mas "perdida" pode ser só "demorou": o recurso está lá, no notebook. A
    desistência manda conferir antes de pedir; o `nlm_conferir` acha o recurso e
    grava o link; e o pedido seguinte não gasta cota com o que já existe."""
    from datetime import timedelta
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")])
        if assuntos is None:
            return
        exe, estado = _cli_falsa(d, {"status_artefato": "in_progress"})
        if exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)
        pasta = assuntos / "crase" / "padrao--pestana"
        r = _cli("nlm_run.py", *alvo, "--recursos", "audio", "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stderr)

        # sete horas depois, a geração ainda não terminou
        dados = _sidecar(pasta)
        dados["tarefas"][0]["pedido_em"] = (
            datetime.now() - timedelta(hours=7)).isoformat(timespec="seconds")
        (pasta / exe_mod.SIDECAR).write_text(json.dumps(dados), encoding="utf-8")
        r = _cli("nlm_coleta.py", *alvo)
        assert r.returncode == 2, (r.returncode, r.stderr)
        falhas = json.loads(r.stdout)["itens"][0]["falhas"]
        assert len(falhas) == 1 and "nlm_conferir.py" in falhas[0][1], falhas
        assert _sidecar(pasta)["tarefas"] == []

        # ela só demorou: agora está pronta no notebook
        (estado / "roteiro.json").write_text(
            json.dumps({"status_artefato": "completed"}), encoding="utf-8")
        r = _cli("nlm_conferir.py", *alvo, "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
        link = pac_mod.ler(pasta / "_fonte-notebooklm.md").link_de("audio")
        assert link.endswith("?artifactId=art-audio-0"), link
        r = _cli("nlm_run.py", *alvo, "--recursos", "audio", "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert len(_chamadas(estado, "generate")) == 1, \
            "o recurso recuperado pela conferência foi pedido de novo"


def test_conferir_preenche_os_links_que_faltam():
    """Lista os recursos do notebook e grava o link dos que estão prontos e ainda não
    têm link — o mapa mental feito à mão incluído. Na conta, só leitura: nenhuma
    chamada além de `artifact list`."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _pacote_com_notebook(d)
        exe, estado = _cli_falsa(d, {"artefatos": {"nb-velho": [
            _art("a-1", "audio"), _art("m-1", "mind_map"), _art("r-1", "report", "in_progress"),
            _art("q-1", "quiz", "failed"), _art("s-1", "slide_deck"), _art("i-1", "infographic")]}})
        if caminho is None or exe is None:
            return
        r = _cli("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                 "--executavel", exe, "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stderr, r.stdout)
        saida = json.loads(r.stdout)
        item = saida["itens"][0]
        assert saida["registrados"] == 2 and saida["pendencias"] == 0, saida
        assert {x["recurso"]: x["link"] for x in item["registrados"]} == {
            "audio": _link("nb-velho", "a-1"), "mapa_mental": _link("nb-velho", "m-1")}, item
        mapa = next(x for x in item["registrados"] if x["recurso"] == "mapa_mental")
        assert "aviso" in mapa, "o mapa pode ser do tipo nota: isso tem de ser dito"
        assert item["pulados"] == [["relatorio", "ainda em geração no notebook"]], item
        pac = pac_mod.ler(caminho)
        assert pac.link_de("audio") == _link("nb-velho", "a-1")
        assert pac.link_de("mapa_mental") == _link("nb-velho", "m-1")
        assert [pac.link_de(c) for c in ("video", "relatorio", "teste", "cartoes")] == [""] * 4
        assert pac.status == "criado", pac.status
        assert _na_conta(estado) == [["artifact", "list"]], \
            f"o conferir fez mais do que ler: {_chamadas(estado)}"

        # de novo: nada muda, e o pacote não é reescrito
        antes = caminho.read_bytes()
        r = _cli("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                 "--executavel", exe, "--sem-compartilhar")
        item = json.loads(r.stdout)["itens"][0]
        assert item["registrados"] == [] and sorted(item["inalterados"]) == ["audio", "mapa_mental"]
        assert caminho.read_bytes() == antes


def test_dois_recursos_do_mesmo_tipo_viram_pendencia_nomeada():
    """Nunca escolha silenciosa: o mais novo pode ser o rascunho, e o mais velho o que
    o usuário revisou. A pendência traz os identificadores e o link de cada candidato;
    nem `--forcar` escolhe. Quando o usuário registra um deles, a pendência some."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _pacote_com_notebook(d)
        exe, _ = _cli_falsa(d, {"artefatos": {"nb-velho": [
            _art("a-1", "audio", titulo="Resumo de março"),
            _art("a-2", "audio", titulo="Resumo refeito"), _art("v-1", "video")]}})
        if caminho is None or exe is None:
            return
        alvo = ("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                "--executavel", exe, "--sem-compartilhar")
        for extra in ((), ("--forcar",)):
            r = _cli(*alvo, *extra)
            assert r.returncode == 2, (extra, r.returncode, r.stderr)
            item = json.loads(r.stdout)["itens"][0]
            assert [x["recurso"] for x in item["registrados"]] in (["video"], []), item
            assert len(item["pendencias"]) == 1, item
            p = item["pendencias"][0]
            assert p["recurso"] == "audio" and "2 recursos" in p["motivo"], p
            assert [(c["id"], c["titulo"], c["link"]) for c in p["candidatos"]] == [
                ("a-1", "Resumo de março", _link("nb-velho", "a-1")),
                ("a-2", "Resumo refeito", _link("nb-velho", "a-2"))], p
            assert pac_mod.ler(caminho).link_de("audio") == "", "escolheu um dos dois"
        assert pac_mod.ler(caminho).link_de("video") == _link("nb-velho", "v-1")
        assert "pendência" in r.stderr

        # o usuário escolhe (com o link como o navegador mostra — o outro host)
        import recursos_notebooklm as rnb
        escolhido = f"https://{rnb.HOSTS_NOTEBOOKLM[-1]}/notebook/nb-velho?artifactId=a-2"
        assert pac_mod.registrar_link(caminho, "audio", escolhido)["estado"] == "registrado"
        r = _cli(*alvo)
        assert r.returncode == 0, (r.returncode, r.stdout)
        item = json.loads(r.stdout)["itens"][0]
        assert item["pendencias"] == [] and "audio" in item["inalterados"], item
        assert pac_mod.ler(caminho).link_de("audio") == escolhido


def test_conferir_nao_troca_link_diferente_sem_forcar():
    """O link que está no pacote pode ser o certo (o usuário apagou o recurso antigo
    e ainda não refez, ou aponta para outro notebook de propósito). Fica o que está,
    a divergência vira pendência com os dois endereços, e `--forcar` troca com backup."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _pacote_com_notebook(d)
        exe, _ = _cli_falsa(d, {"artefatos": {"nb-velho": [_art("a-novo", "audio")]}})
        if caminho is None or exe is None:
            return
        registrado = _link("nb-velho", "a-que-o-usuario-registrou")
        pac_mod.registrar_link(caminho, "audio", registrado)
        antes = caminho.read_bytes()
        alvo = ("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                "--executavel", exe, "--sem-compartilhar")

        r = _cli(*alvo)
        assert r.returncode == 2, (r.returncode, r.stderr)
        p = json.loads(r.stdout)["itens"][0]["pendencias"][0]
        assert (p["recurso"], p["link_registrado"], p["link_no_notebook"]) == \
            ("audio", registrado, _link("nb-velho", "a-novo")), p
        assert "--forcar" in p["motivo"]
        assert caminho.read_bytes() == antes, "o pacote foi reescrito sem --forcar"
        assert not list(caminho.parent.glob("*.bak"))

        r = _cli(*alvo, "--forcar")
        assert r.returncode == 0, (r.returncode, r.stderr, r.stdout)
        feito = json.loads(r.stdout)["itens"][0]["registrados"][0]
        assert (feito["link"], feito["link_anterior"]) == (_link("nb-velho", "a-novo"), registrado)
        bak = caminho.parent / feito["backup"]
        assert bak.read_bytes() == antes, "o backup não é o pacote como estava"
        assert pac_mod.ler(caminho).link_de("audio") == _link("nb-velho", "a-novo")


def test_conferir_dry_run_nao_escreve_nem_compartilha():
    """O dry-run lê o notebook (é o único jeito de saber o que há lá) e mostra o que
    gravaria. Não escreve no pacote, não cria backup e não compartilha — nem lê os
    acessos."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")], contas=[ANA])
        exe, estado = _cli_falsa(d, {"artefatos": {"nb-velho": [_art("a-1", "audio")]}})
        if assuntos is None or exe is None:
            return
        caminho = assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md"
        colado = "https://notebooklm.google.com/notebook/nb-velho"
        pac_mod.gravar_campos(caminho, {"notebooklm_url": colado})     # notebook feito à mão
        antes = {p.name: p.read_bytes() for p in caminho.parent.iterdir()}

        r = _cli("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                 "--executavel", exe, "--dry-run", "--forcar")
        assert r.returncode == 0, (r.returncode, r.stderr)
        saida = json.loads(r.stdout)
        assert saida["modo"] == "dry-run" and saida["registrados"] == 1, saida
        assert saida["itens"][0]["registrados"][0]["link"] == _link("nb-velho", "a-1")
        assert saida["itens"][0]["compartilhamento"] == {"contas": 1, "simulado": True}
        assert {p.name: p.read_bytes() for p in caminho.parent.iterdir()} == antes, \
            "o dry-run escreveu na pasta"
        assert _na_conta(estado) == [["artifact", "list"]], _chamadas(estado)
        assert "nada foi" in r.stderr

        # para valer: grava o link, o id do notebook colado à mão, e compartilha
        r = _cli("nlm_conferir.py", "--aprofundamento", str(caminho.parent), "--executavel", exe)
        assert r.returncode == 0, (r.returncode, r.stderr)
        pac = pac_mod.ler(caminho)
        assert pac.link_de("audio") == _link("nb-velho", "a-1")
        assert pac.url == colado and pac.campos["notebooklm_id"] == "nb-velho"
        assert len(_chamadas(estado, "share", "add")) == 1
        assert json.loads(r.stdout)["itens"][0]["compartilhamento"]["adicionadas"] == 1


def test_conferir_fecha_o_estado_conferir_quando_os_migrados_tem_link():
    """O vault migrado chega com `conferir` e a lista do que tinha mídia. O conferir
    grava os links e, quando TODOS os recursos da lista têm link, o estado vira
    `criado` — a mesma regra do `registrar_recurso.py`. Faltando um, continua."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _pacote_com_notebook(d, notebooklm_status="conferir",
                                       notebooklm_midias_migradas="audio,video")
        exe, estado = _cli_falsa(d, {"artefatos": {"nb-velho": [_art("a-1", "audio")]}})
        if caminho is None or exe is None:
            return
        alvo = ("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                "--executavel", exe, "--sem-compartilhar")
        r = _cli(*alvo)
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert json.loads(r.stdout)["itens"][0]["status"] == "conferir"
        assert pac_mod.ler(caminho).status == "conferir", "falta o vídeo"

        (estado / "roteiro.json").write_text(json.dumps({"artefatos": {"nb-velho": [
            _art("a-1", "audio"), _art("v-1", "video")]}}), encoding="utf-8")
        r = _cli(*alvo)
        assert json.loads(r.stdout)["itens"][0]["status"] == "criado", r.stdout
        pac = pac_mod.ler(caminho)
        assert pac.status == "criado" and pac.link_de("video") == _link("nb-velho", "v-1")
        assert pac.midias_migradas == ["audio", "video"], "a lista da migração não é apagada"


def test_recurso_sem_identificador_registra_o_notebook_e_diz():
    """Nunca fingir precisão: se a listagem não devolve o id do recurso, não se
    inventa `artifactId`. Grava-se o endereço do NOTEBOOK — o botão do site abre o
    lugar certo — e o JSON diz que o link não é do recurso."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _pacote_com_notebook(d)
        exe, _ = _cli_falsa(d, {"artefatos": {"nb-velho": [_art("", "video")]}})
        if caminho is None or exe is None:
            return
        r = _cli("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                 "--executavel", exe, "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stderr)
        feito = json.loads(r.stdout)["itens"][0]["registrados"][0]
        assert feito["link"] == plano_mod.url_do_notebook("nb-velho"), feito
        assert feito["especifico"] is False and "NOTEBOOK" in feito["aviso"], feito
        assert "artifactId" not in pac_mod.ler(caminho).link_de("video")


def test_pacote_sem_notebook_nao_e_tocado_pelo_conferir():
    """Conferir não cria nada: pacote sem notebook sai em `sem_notebook`, a CLI nem
    é chamada, e a biblioteca nem é exigida."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")], contas=[ANA])
        if assuntos is None:
            return
        caminho = assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md"
        antes = caminho.read_bytes()
        r = _cli("nlm_conferir.py", "--assuntos-dir", str(assuntos),
                 "--executavel", "notebooklm-que-nao-existe")
        assert r.returncode == 0, (r.returncode, r.stderr)
        saida = json.loads(r.stdout)
        assert saida["pacotes"] == 0, saida
        assert saida["sem_notebook"] == [{"assunto": "crase", "pacote": "padrao--pestana"}]
        assert caminho.read_bytes() == antes
        assert "nlm_run.py" in r.stderr


def test_conferir_compartilha_o_notebook_que_ja_existia():
    """Notebook criado antes de haver lista de contas (ou à mão) é compartilhado na
    conferência; `--sem-compartilhar` deixa a conferência só de leitura."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")], contas=[ANA, BIA])
        exe, estado = _cli_falsa(d, {"compartilhados": {"nb-velho": [BIA]}})
        if assuntos is None or exe is None:
            return
        caminho = assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md"
        pac_mod.gravar_campos(caminho, {"notebooklm_id": "nb-velho"})
        alvo = ("nlm_conferir.py", "--assuntos-dir", str(assuntos), "--executavel", exe)

        r = _cli(*alvo, "--sem-compartilhar")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert not _chamadas(estado, "share"), "--sem-compartilhar tocou no compartilhamento"

        r = _cli(*alvo)
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert [a[2] for a in _chamadas(estado, "share", "add")] == [ANA], \
            "só entra quem ainda não tem acesso"
        assert json.loads(r.stdout)["itens"][0]["compartilhamento"] == {
            "contas": 2, "ja_tinham": 1, "adicionadas": 1, "falhas": 0}
        _sem_conta(r.stdout + r.stderr, "saída do nlm_conferir")


# -- D1: a documentação que o agente lê --------------------------------------- #
def test_skill_md_documenta_toda_flag_dos_comandos():
    """O `SKILL.md` é o que o agente lê para montar o comando. Ele omitia `--limite`,
    `--forcar`, `--assunto`, `--executavel` e `--ignorar-idade` — 5 das 11 flags —,
    e flag que não está lá não existe para quem executa a skill."""
    skill = ROOT.parent / "SKILL.md"
    if not skill.is_file():
        return
    txt = skill.read_text(encoding="utf-8")
    faltando = []
    for script in ("nlm_run.py", "nlm_coleta.py", "nlm_conferir.py"):
        if not (ROOT / script).is_file():
            continue
        fonte = (ROOT / script).read_text(encoding="utf-8")
        for flag in re.findall(r'add_argument\("(--[a-z-]+)"', fonte):
            if not re.search(re.escape(flag) + r"(?![a-z-])", txt):
                faltando.append(f"{script} {flag}")
    assert not faltando, f"flags fora do SKILL.md: {faltando}"
    for morta in ("--midias", "--publicar"):
        assert morta not in txt, f"o SKILL.md ainda cita {morta}, que não existe mais"


def test_conferir_com_sessao_vencida_devolve_json_e_exit_1():
    """A primeira conferência real (2026-12-06) pegou a sessão vencida: exit 1 e
    stdout VAZIO. Quem chama lê JSON — saída vazia é "não sei o que houve". O erro
    que parou o comando sai em `interrompido`, com o `code` da CLI, e a conta citada
    numa mensagem de erro não chega à saída."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _pacote_com_notebook(d)
        exe, estado = _cli_falsa(d, {"erro_em": {"artifact list": ["AUTH_REQUIRED"]}})
        if caminho is None or exe is None:
            return
        antes = caminho.read_bytes()
        r = _cli("nlm_conferir.py", "--aprofundamento", str(caminho.parent),
                 "--executavel", exe, "--sem-compartilhar")
        assert r.returncode == 1, (r.returncode, r.stderr)
        saida = json.loads(r.stdout)            # era aqui que quebrava: stdout vazio
        assert saida["pacotes"] == 0 and saida["itens"] == [], saida
        parou = saida["interrompido"]
        assert parou["codigo"] == "AUTH_REQUIRED", parou
        assert parou["em"] == "crase/padrao--pestana", parou
        assert "notebooklm login" in parou["mensagem"], parou
        assert "INTERROMPIDO" in r.stderr and "notebooklm login" in r.stderr, r.stderr
        assert caminho.read_bytes() == antes, "o pacote mudou numa conferência que não leu nada"

    e = porta_mod.ErroDaPorta(f"NOTEBOOKLM_ERROR: no access for {ANA}",
                              codigo="codigo com espaço", do_servidor=f"no access for {ANA}")
    limpo = porta_mod.interrupcao("crase/padrao--pestana", e)
    assert ANA not in json.dumps(limpo) and "<conta>" in limpo["mensagem"], limpo
    assert limpo["codigo"] == "", "código que não tem cara de código saiu no JSON"


def test_conferir_interrompido_mostra_o_que_ja_tinha_feito():
    """A queda no SEGUNDO pacote não pode apagar o primeiro da saída: o link dele já
    está gravado no pacote. Antes o comando saía sem imprimir nada, e o que foi feito
    só se descobria abrindo os arquivos."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana"),
                                        ("regencia", "padrao--pestana")])
        exe, estado = _cli_falsa(d, {
            "artefatos": {"nb-1": [_art("a-1", "audio")], "nb-2": [_art("a-2", "audio")]},
            "erro_em": {"artifact list": ["ok", "AUTH_REQUIRED"]}})
        if assuntos is None or exe is None:
            return
        pacotes = {}
        for n, assunto in enumerate(("crase", "regencia"), 1):
            pacotes[assunto] = assuntos / assunto / "padrao--pestana" / "_fonte-notebooklm.md"
            pac_mod.gravar_campos(pacotes[assunto], {
                "notebooklm_id": f"nb-{n}", "notebooklm_url": plano_mod.url_do_notebook(f"nb-{n}"),
                "notebooklm_status": "criado"})
        r = _cli("nlm_conferir.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--sem-compartilhar")
        assert r.returncode == 1, (r.returncode, r.stderr)
        saida = json.loads(r.stdout)
        assert saida["pacotes"] == 1 and saida["registrados"] == 1, saida
        assert saida["itens"][0]["assunto"] == "crase", saida["itens"]
        assert saida["interrompido"]["em"] == "regencia/padrao--pestana", saida["interrompido"]
        assert pac_mod.ler(pacotes["crase"]).link_de("audio") == _link("nb-1", "a-1")
        assert not pac_mod.ler(pacotes["regencia"]).link_de("audio")


def test_run_com_sessao_vencida_devolve_json_e_exit_1():
    """O mesmo defeito, no comando que gera: a `create` recusada por falta de sessão
    saía com exit 1 e stdout vazio. Nada pode ter sido pedido nem gravado."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_concurso(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d, {"erro_em": {"create": ["AUTH_REQUIRED"]}})
        if assuntos is None or exe is None:
            return
        caminho = assuntos / "crase" / "padrao--pestana" / "_fonte-notebooklm.md"
        antes = caminho.read_bytes()
        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent), "--executavel", exe,
                 "--recursos", "audio", "--sem-compartilhar")
        assert r.returncode == 1, (r.returncode, r.stderr)
        saida = json.loads(r.stdout)            # era aqui que quebrava: stdout vazio
        assert saida["pacotes"] == 0 and saida["disparadas"] == 0, saida
        assert saida["interrompido"]["codigo"] == "AUTH_REQUIRED", saida["interrompido"]
        assert saida["interrompido"]["em"] == "crase/padrao--pestana", saida["interrompido"]
        assert _chamadas(estado, "generate") == [], "pediu geração sem ter notebook"
        assert caminho.read_bytes() == antes, "o pacote mudou sem o notebook ter sido criado"


def test_coleta_com_sessao_vencida_devolve_json_e_guarda_as_tarefas():
    """Terceiro comando, mesmo defeito: a coleta que cai na leitura dos recursos saía
    com stdout vazio. O que já foi coletado aparece, e a geração em voo do pacote que
    não deu para ler continua anotada — sessão vencida não é motivo para pedir de novo."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)
        r = _cli("nlm_run.py", *alvo, "--recursos", "audio")
        assert r.returncode == 0 and json.loads(r.stdout)["disparadas"] == 2, (r.stderr, r.stdout)
        em_voo = _sidecar(assuntos / "regencia" / "padrao--pestana")["tarefas"]
        assert em_voo, "o cenário precisa de uma geração em voo no segundo pacote"

        (estado / "roteiro.json").write_text(json.dumps(
            {"erro_em": {"artifact list": ["ok", "AUTH_REQUIRED"]}}), encoding="utf-8")
        c = _cli("nlm_coleta.py", *alvo)
        assert c.returncode == 1, (c.returncode, c.stderr)
        saida = json.loads(c.stdout)            # era aqui que quebrava: stdout vazio
        assert saida["registrados"] == 1 and len(saida["itens"]) == 1, saida
        assert saida["interrompido"]["codigo"] == "AUTH_REQUIRED", saida["interrompido"]
        assert saida["interrompido"]["em"] == "regencia/padrao--pestana", saida["interrompido"]
        assert _sidecar(assuntos / "regencia" / "padrao--pestana")["tarefas"] == em_voo, \
            "a tarefa em voo foi descartada por causa de uma sessão vencida"


def _run_standalone():
    fns = [v for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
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

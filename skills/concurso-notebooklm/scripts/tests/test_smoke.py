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
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pacote as pac_mod          # noqa: E402
import plano as plano_mod         # noqa: E402


# --------------------------------------------------------------------------- #
# fixture: pacote gerado pela concurso-aprofunda real
# --------------------------------------------------------------------------- #
def _gerador() -> Path | None:
    """O `notebooklm_pack.py` da skill irmã, quando as duas convivem.

    parents: [0]=tests [1]=scripts [2]=concurso-notebooklm [3]=skills [4]=repo.
    Mesmo precedente de `test_copia_do_aprofundamento_id_nao_divergiu`.
    """
    aqui = Path(__file__).resolve()
    rel = Path("concurso-aprofunda") / "scripts" / "notebooklm_pack.py"
    for cand in (aqui.parents[3] / rel, aqui.parents[4] / "skills" / rel):
        if cand.exists():
            return cand
    return None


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


# --------------------------------------------------------------------------- #
# pacote.py — leitura
# --------------------------------------------------------------------------- #
def test_le_o_nome_do_notebook_e_os_arquivos_do_frontmatter():
    """São contrato, não prosa: extrair nome de arquivo de texto corrido foi o que
    fez o roteiro do mapa mental e o do report chegarem vazios ao site."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        base = "populacao-situacao-rua--padrao--dec-7053--X_2026"
        assert p.nome_notebook == "X_2026 — População em Situação de Rua — padrao--dec-7053", \
            p.nome_notebook
        assert p.arquivo_de("podcast") == f"podcast-{base}.m4a", "arquivo do podcast"
        assert p.arquivo_de("video") == f"video-{base}.mp4", "arquivo do vídeo"
        assert p.arquivo_de("report") == f"report-{base}.md", "arquivo do report"
        assert p.status == "nao-criado" and p.url == "" and p.notebook_id == ""


def test_extrai_um_prompt_por_geravel():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        assert set(p.prompts) == {"podcast", "mapa_mental", "video", "report"}, p.prompts
        for chave, texto in p.prompts.items():
            assert texto.strip(), f"{chave} com prompt vazio"


def test_o_prompt_usado_e_o_do_pacote_byte_a_byte():
    """Reescrever o prompt aqui criaria duas versões do mesmo texto: a que o usuário
    copia no site e a que a automação envia — e elas divergiriam em silêncio."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        bruto = caminho.read_text(encoding="utf-8")
        assert p.prompts["podcast"] in bruto
        # e ancora na nota do vault, como a concurso-aprofunda garante
        assert "populacao-situacao-rua--padrao--dec-7053--X_2026.md" in p.prompts["podcast"]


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
        assert 'notebooklm_status: "criado"' in depois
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
        pac_mod.gravar_campos(caminho, {"notebooklm_status": "completo"})
        assert not list(caminho.parent.glob(".tmp-*")), "sobrou temporário"


def test_o_que_a_automacao_grava_sobrevive_a_regeracao_do_pacote():
    """O laço completo: a automação escreve, a concurso-aprofunda regera, e o dado
    continua lá. É o contrato que a 0.7.1 da skill irmã passou a garantir."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        caminho = _montar_pacote(d)
        if caminho is None:
            return
        pac_mod.gravar_campos(caminho, {
            "notebooklm_id": "abc-123",
            "notebooklm_url": plano_mod.url_do_notebook("abc-123"),
            "notebooklm_status": "completo"})
        _montar_pacote(d)                      # regera por cima
        p = pac_mod.ler(caminho)
        assert p.notebook_id == "abc-123", "o id do notebook"
        assert p.url.endswith("/abc-123"), "a URL"
        assert p.status == "completo", "o status"


# --------------------------------------------------------------------------- #
# plano.py — o que gerar
# --------------------------------------------------------------------------- #
def test_default_e_so_o_podcast_deep_dive():
    assert plano_mod.parse_midias(None) == [("podcast", "deep-dive")]


def test_nada_gera_zero_midias():
    assert plano_mod.parse_midias("nada") == []


def test_tudo_cobre_os_geraveis_automatizados():
    tipos = {t for t, _ in plano_mod.parse_midias("tudo")}
    assert tipos == {"podcast", "video", "report"}
    assert "mapa_mental" not in tipos, "mapa mental está fora da automação"


def test_variante_explicita_vence_o_padrao():
    assert plano_mod.parse_midias("podcast:debate,report") == [
        ("podcast", "debate"), ("report", "custom")]


def test_mapa_mental_e_recusado_com_a_razao():
    """Recusar explicando é diferente de ignorar: o usuário pediu e merece saber
    por que não vai acontecer."""
    try:
        plano_mod.parse_midias("mapa-mental")
    except plano_mod.MidiaInvalida as e:
        assert "JSON" in str(e), "a razão técnica precisa aparecer"
        assert "à mão" in str(e), "e o caminho alternativo também"
        return
    raise AssertionError("mapa mental deveria ser recusado")


def test_geravel_desconhecido_lista_os_validos():
    try:
        plano_mod.parse_midias("infografico")
    except plano_mod.MidiaInvalida as e:
        assert "podcast" in str(e) and "video" in str(e), str(e)
        return
    raise AssertionError("deveria recusar gerável desconhecido")


def test_variante_desconhecida_lista_as_validas():
    try:
        plano_mod.parse_midias("podcast:epico")
    except plano_mod.MidiaInvalida as e:
        assert "deep-dive" in str(e), str(e)
        return
    raise AssertionError("deveria recusar variante desconhecida")


def test_geravel_repetido_e_erro():
    try:
        plano_mod.parse_midias("podcast:brief,podcast:debate")
    except plano_mod.MidiaInvalida:
        return
    raise AssertionError("pedir o mesmo gerável duas vezes deveria falhar")


def test_arquivo_presente_nao_regera():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        (p.pasta / p.arquivo_de("podcast")).write_bytes(b"x")
        tarefas, pulados = plano_mod.planejar(p, [("podcast", "deep-dive")])
        assert not tarefas
        assert pulados and pulados[0][0] == "podcast"


def test_forcar_regera_mesmo_com_arquivo():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        (p.pasta / p.arquivo_de("podcast")).write_bytes(b"x")
        tarefas, _ = plano_mod.planejar(p, [("podcast", "deep-dive")], forcar=True)
        assert len(tarefas) == 1


def test_extensao_diferente_da_declarada_ainda_conta_como_feito():
    """O container real do download pode não ser o declarado. Regerar por causa
    disso queimaria quota do dia à toa."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        nome = p.arquivo_de("podcast").replace(".m4a", ".mp3")
        (p.pasta / nome).write_bytes(b"x")
        tarefas, pulados = plano_mod.planejar(p, [("podcast", "deep-dive")])
        assert not tarefas and pulados


def test_tarefa_carrega_o_nome_do_arquivo_e_o_prompt():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        p = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(p, [("podcast", "deep-dive")])
        t = tarefas[0]
        assert t.arquivo == p.arquivo_de("podcast")
        assert t.prompt == p.prompts["podcast"]
        assert t.rotulo == "podcast:deep-dive"


# --------------------------------------------------------------------------- #
# plano.py — URL e container
# --------------------------------------------------------------------------- #
def test_url_e_derivada_do_id_sem_rede():
    assert plano_mod.url_do_notebook("abc") == \
        "https://notebooklm.google.com/notebook/abc"
    assert plano_mod.url_do_notebook("") == ""


def test_container_sai_dos_bytes_nao_da_extensao():
    """O site casa prefixo E extensão: nome errado não vira outro tipo, vira
    INVISÍVEL — que é o pior desfecho, porque é silencioso."""
    assert plano_mod.container_dos_bytes(b"\x00\x00\x00\x18ftypM4A ") == ".m4a"
    # o cabeçalho REAL do NotebookLM, observado em 2026-07-31: brand `dash`,
    # fMP4 auto-contido com AAC. Não é o `M4A ` que se esperaria — e é por isso
    # que a checagem olha o `ftyp` na posição 4, não a brand.
    assert plano_mod.container_dos_bytes(b"\x00\x00\x00\x18ftypdash\x00\x00\x00\x00") == ".m4a"
    assert plano_mod.container_dos_bytes(b"ID3\x04\x00\x00") == ".mp3"
    assert plano_mod.container_dos_bytes(b"RIFF\x00\x00\x00\x00WAVEfmt ") == ".wav"
    assert plano_mod.container_dos_bytes(b"OggS\x00\x02\x00\x00") == ".ogg"
    assert plano_mod.container_dos_bytes(b"<!DOCTYPE html><html>") == ".html"
    assert plano_mod.container_dos_bytes(b"qualquer lixo") == ""


def test_container_de_video_nao_vira_m4a():
    """Regressão: QUALQUER `ftyp` devolvia `.m4a`, inclusive o de um MP4.

    Como `.m4a` não está em `EXTENSOES_ACEITAS["video"]`, todo vídeo baixado virava
    `video-x.mp4.m4a.desconhecido`: sumia do site e, pior, o glob de `ja_existe`
    passava a casar o arquivo morto — a quota tinha sido queimada e a mídia nunca
    mais era regerada sem `--forcar`.

    A caixa `ftyp` sozinha não separa áudio de vídeo: `isom`/`mp42`/`dash` servem aos
    dois. Brand de áudio (`M4A `) decide; brand genérico é desempatado pelo tipo da
    tarefa.
    """
    for brand in (b"isom", b"mp42", b"dash", b"avc1"):
        cab = b"\x00\x00\x00\x18ftyp" + brand + b"\x00\x00\x00\x00"
        assert plano_mod.container_dos_bytes(cab, "video") == ".mp4", brand
        assert plano_mod.container_dos_bytes(cab, "podcast") == ".m4a", brand
        # e o resultado tem de ser aceito pelo site, senão vira .desconhecido
        assert ".mp4" in plano_mod.EXTENSOES_ACEITAS["video"]

    # brand explícito de áudio manda, mesmo numa tarefa de vídeo
    audio = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00"
    assert plano_mod.container_dos_bytes(audio, "video") == ".m4a"
    # sem `tipo`, o padrão histórico continua (é o caso do podcast)
    assert plano_mod.container_dos_bytes(b"\x00\x00\x00\x18ftypdash") == ".m4a"


def test_parcial_orfao_nao_conta_como_feito():
    """Regressão: o glob `prefixo.*` casava `podcast-x.m4a.parcial`.

    Processo morto no meio do download deixa o `.parcial`; `ja_existe` dizia True, a
    mídia nunca era gerada e nunca aparecia — silêncio, que é o desfecho que a
    própria skill declara pior. Vale igual para o `.desconhecido`, que é o arquivo
    que já se sabe que o site não lê.
    """
    with tempfile.TemporaryDirectory() as d:
        pasta = Path(d)
        pac = pac_mod.Pacote(caminho=pasta / "_fonte-notebooklm.md",
                             campos={"arquivo_podcast": "podcast-crase.m4a"})

        (pasta / "podcast-crase.m4a.parcial").write_bytes(b"meio download")
        assert plano_mod.ja_existe(pac, "podcast") is False, "o .parcial contou como feito"

        (pasta / "podcast-crase.mp4.m4a.desconhecido").write_bytes(b"container errado")
        assert plano_mod.ja_existe(pac, "podcast") is False, "o .desconhecido contou como feito"

        # o arquivo bom conta — inclusive com outra extensão da mesma família
        (pasta / "podcast-crase.mp3").write_bytes(b"ID3")
        assert plano_mod.ja_existe(pac, "podcast") is True


def test_extensoes_do_podcast_sao_as_que_o_site_reconhece():
    """Guarda cruzada: se a concurso-publica mudar o catálogo, isto avisa aqui em
    vez de o arquivo sumir da página."""
    aqui = Path(__file__).resolve()
    rel = Path("concurso-publica") / "scripts" / "site_collector.py"
    fonte = next((c for c in (aqui.parents[3] / rel, aqui.parents[4] / "skills" / rel)
                  if c.exists()), None)
    if fonte is None:
        return
    txt = fonte.read_text(encoding="utf-8")
    import re
    m = re.search(r'"podcast":\s*\(\([^)]*\),\s*\(([^)]*)\)', txt)
    assert m, "não achei o catálogo de mídias da concurso-publica"
    aceitas = set(re.findall(r'"(\.[a-z0-9]+)"', m.group(1)))
    for ext in (".m4a", ".mp3", ".wav", ".ogg"):
        assert ext in aceitas, f"{ext} deixou de ser reconhecida como podcast"


# --------------------------------------------------------------------------- #
# porta.py — a fronteira, e o dublê que a espelha
# --------------------------------------------------------------------------- #
import inspect                    # noqa: E402
import porta as porta_mod         # noqa: E402
import executor as exe_mod        # noqa: E402


def test_dublê_tem_a_mesma_assinatura_do_protocolo():
    """Dublê e interface não podem divergir sem alguém ver — é o mesmo princípio do
    fixture que espelha o gerador real."""
    for nome, metodo in inspect.getmembers(porta_mod.PortaNotebookLM, inspect.isfunction):
        if nome.startswith("_"):
            continue
        real = getattr(porta_mod.PortaFalsa, nome, None)
        assert real is not None, f"PortaFalsa não implementa {nome}"
        esperado = list(inspect.signature(metodo).parameters)
        obtido = list(inspect.signature(real).parameters)
        assert esperado == obtido, f"{nome}: {esperado} != {obtido}"


def test_fonte_faltando_muda_o_codigo_de_saida():
    """Notebook criado sem a lei declarada não pode sair 0.

    A "pendência nomeada" ia só para o stdout: não mudava o exit code, não era
    gravada no vault e não bloqueava a geração. Quem automatiza olha o código de
    saída — e ele dizia que estava tudo bem.
    """
    rel = exe_mod.Relatorio(fontes_faltando=["lei-8742-1993-loas.pdf"])
    assert rel.codigo_saida == 2, rel.codigo_saida
    # quota tem precedência: é o único caso em que "rode amanhã" é a instrução
    rel2 = exe_mod.Relatorio(fontes_faltando=["x.pdf"], sem_quota=[("podcast", "teto")])
    assert rel2.codigo_saida == 4, rel2.codigo_saida


def test_nlm_run_usa_o_codigo_de_saida_do_relatorio():
    """`codigo_saida` era CÓDIGO MORTO: os dois comandos remontavam o exit à mão.

    `nlm_run.py` fazia `return 2 if falhou else 0` e `nlm_coleta.py` idem, com a
    quota remontada em outro ponto. Corrigir só a propriedade não mudaria nada —
    é preciso que os `main()` a consultem, senão a regra vive num lugar que
    ninguém lê.
    """
    fonte = (ROOT / "nlm_run.py").read_text(encoding="utf-8")
    assert "codigo_saida" in fonte, "nlm_run.py não consulta o codigo_saida"
    fonte_c = (ROOT / "nlm_coleta.py").read_text(encoding="utf-8")
    assert "codigo_saida" in fonte_c, "nlm_coleta.py não consulta o codigo_saida"


def test_fontes_subidas_e_faltando_sao_gravadas_no_pacote():
    """Sem isto, não há como saber com que fontes um podcast foi feito.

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
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        gerar = [kw for m, kw in porta.chamadas if m == "gerar"]
        assert len(gerar) == 1
        assert gerar[0]["prompt"] == pac.prompts["podcast"]
        assert gerar[0]["opcoes"]["idioma"] == "pt_BR", "o default da lib é 'en'"


def test_quota_de_um_tipo_nao_impede_os_outros():
    """As quotas são separadas por gerável: abortar tudo no primeiro estouro de
    áudio desperdiçaria os tetos muito mais folgados de report."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa(roteiro={"podcast": ["sem-quota"]})
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive"), ("report", "custom")])
        rel = exe_mod.executar(pac, tarefas, porta)
        assert [t for t, _ in rel.sem_quota] == ["podcast"]
        assert [t for t, _ in rel.disparadas] == ["report"]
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
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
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
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())
        assert "task_id" not in caminho.read_text(encoding="utf-8")
        side = json.loads((pac.pasta / exe_mod.SIDECAR).read_text(encoding="utf-8"))
        assert side["tarefas"][0]["tipo"] == "podcast"
        assert side["tarefas"][0]["task_id"]
        assert pac_mod.ler(caminho).status == "gerando"


def test_sidecar_e_invisivel_para_o_site():
    """Começa com `_`, como o próprio pacote — o coletor do site ignora os dois."""
    assert exe_mod.SIDECAR.startswith("_")


def test_coleta_baixa_nomeia_e_marca_completo():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        esperado = pac.arquivo_de("podcast")
        assert rel.baixadas == [esperado], rel.baixadas
        assert (pac.pasta / esperado).is_file()
        assert not list(pac.pasta.glob("*.parcial")), "não pode sobrar parcial"
        assert pac_mod.ler(caminho).status == "completo"


class _PortaQueCai(porta_mod.PortaFalsa):
    """Porta que derruba o download N vezes antes de funcionar — queda de rede."""

    def __init__(self, quedas: int = 99):
        super().__init__()
        self.quedas = quedas

    def baixar(self, nb, tipo, artifact_id, destino):
        if self.quedas > 0:
            self.quedas -= 1
            raise ConnectionError("a rede caiu no meio do download")
        return super().baixar(nb, tipo, artifact_id, destino)


def test_queda_no_download_nao_apaga_o_task_id():
    """Regressão: falha de transporte descartava a tarefa do sidecar para sempre.

    A mídia EXISTE no notebook — só o download caiu. Mas a tarefa não voltava para
    `restantes`, o sidecar era reescrito sem ela, e `nlm_coleta` passava a dizer
    "nada a coletar": a única saída virava regerar do zero, queimando quota. Uma
    queda de rede no meio de 66 assuntos perdia o dia inteiro.
    """
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = _PortaQueCai(quedas=1)
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)

        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert rel.baixadas == [], rel.baixadas
        sidecar = json.loads((pac.pasta / exe_mod.SIDECAR).read_text(encoding="utf-8"))
        assert len(sidecar["tarefas"]) == 1, "o task_id foi descartado"
        assert sidecar["tarefas"][0]["tentativas"] == 1, sidecar["tarefas"][0]
        assert not list(pac.pasta.glob("*.parcial")), "o parcial fica para trás"

        # a rede volta: a MESMA tarefa é coletada, sem regerar nada
        rel2 = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert rel2.baixadas == [pac.arquivo_de("podcast")], rel2.baixadas
        sidecar2 = json.loads((pac.pasta / exe_mod.SIDECAR).read_text(encoding="utf-8"))
        assert sidecar2["tarefas"] == [], sidecar2


def test_download_que_cai_sempre_desiste_com_teto():
    """O oposto do defeito: sem teto, um `task_id` já morto ficaria para sempre."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = _PortaQueCai()                       # cai sempre
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)

        for _ in range(exe_mod.MAX_TENTATIVAS_DOWNLOAD):
            rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        sidecar = json.loads((pac.pasta / exe_mod.SIDECAR).read_text(encoding="utf-8"))
        assert sidecar["tarefas"] == [], "desiste depois do teto"
        assert any("desistindo" in m for _, m in rel.falhas), rel.falhas


def test_html_no_lugar_da_midia_nao_e_retentado():
    """Falha TERMINAL: baixar de novo traria os mesmos bytes. Guardar o task_id
    aqui só adiaria a mesma falha, e o teto acabaria descartando de qualquer jeito."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        porta.conteudo = b"<!DOCTYPE html><html>erro</html>"
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        exe_mod.coletar(pac_mod.ler(caminho), porta)
        sidecar = json.loads((pac.pasta / exe_mod.SIDECAR).read_text(encoding="utf-8"))
        assert sidecar["tarefas"] == [], sidecar


def test_estados_e_uma_chamada_por_notebook():
    """A consulta relista todos os artefatos; perguntar por tarefa multiplicaria
    chamadas sem ganhar nada."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa()
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive"), ("report", "custom")])
        exe_mod.executar(pac, tarefas, porta)
        antes = [k for k, _ in porta.chamadas].count("estados")
        exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert [k for k, _ in porta.chamadas].count("estados") == antes + 1


def test_container_divergente_renomeia_e_corrige_o_pacote():
    """Se vier MP3 onde o pacote diz M4A, o arquivo é salvo com a extensão real E o
    pacote é corrigido — senão ele passa a mentir para o site."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa(conteudo=b"ID3\x04\x00\x00\x00\x00\x00\x00\x00\x00")
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        exe_mod.coletar(pac_mod.ler(caminho), porta)
        depois = pac_mod.ler(caminho)
        assert depois.arquivo_de("podcast").endswith(".mp3"), depois.arquivo_de("podcast")
        assert (pac.pasta / depois.arquivo_de("podcast")).is_file()


def test_download_html_e_descartado():
    """Página de erro salva com nome de mídia seria o pior desfecho: o site
    mostraria um player que não toca."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        porta = porta_mod.PortaFalsa(
            conteudo=b"<!DOCTYPE html><html><body>erro</body></html>")
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        rel = exe_mod.coletar(pac_mod.ler(caminho), porta)
        assert not rel.baixadas
        assert rel.falhas and "HTML" in rel.falhas[0][1]
        assert not list(pac.pasta.glob("podcast-*"))


def test_publicar_e_opt_in():
    """Sem a flag, o notebook não vira público — mas a URL é gravada assim mesmo,
    porque ela é derivável e funciona para o dono."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        porta = porta_mod.PortaFalsa()
        exe_mod.executar(pac_mod.ler(caminho), [], porta)
        assert not any(m == "publicar" for m, _ in porta.chamadas)
        assert pac_mod.ler(caminho).url.startswith("https://notebooklm.google.com/")
        exe_mod.executar(pac_mod.ler(caminho), [], porta, publicar=True)
        assert any(m == "publicar" for m, _ in porta.chamadas)


def test_cli_roda_dry_run_sem_a_biblioteca():
    """O dry-run é o relatório honesto do backlog, e não pode exigir dependência."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        r = subprocess.run(
            [sys.executable, str(ROOT / "nlm_run.py"),
             "--aprofundamento", str(caminho.parent), "--dry-run"],
            capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        saida = json.loads(r.stdout)
        assert saida["a_disparar"] == 1
        assert saida["itens"][0]["tarefas"] == ["podcast:deep-dive"]


def test_cli_sem_executavel_degrada_com_exit_2():
    """Sem a biblioteca o pacote manual continua completo — é degradação, não erro
    de rede (que seria 1, e onde instalar não resolveria)."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        r = subprocess.run(
            [sys.executable, str(ROOT / "nlm_run.py"),
             "--aprofundamento", str(caminho.parent),
             "--executavel", "notebooklm-que-nao-existe"],
            capture_output=True, text=True)
        assert r.returncode == 2, (r.returncode, r.stderr)
        assert "manual" in r.stderr


def test_cli_recusa_midia_invalida_com_exit_3():
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        r = subprocess.run(
            [sys.executable, str(ROOT / "nlm_run.py"),
             "--aprofundamento", str(caminho.parent), "--midias", "mapa-mental"],
            capture_output=True, text=True)
        assert r.returncode == 3
        assert "JSON" in r.stderr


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


def test_relatorio_nunca_carrega_cookie():
    """Segredo em log é vazamento silencioso: o relatório vai para o terminal, para
    o `--json` e para onde o usuário colar."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        rel = exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())
        texto = json.dumps(rel.como_dict(), ensure_ascii=False)
        for proibido in ("__Secure", "SID=", "SAPISID", "storage_state"):
            assert proibido not in texto, proibido


# --------------------------------------------------------------------------- #
# 0.6.0 — retomada, quota, teto de idade, pacote ocioso, versão da CLI
#
# Os defeitos desta leva moravam na `PortaCLI` e na fiação dos dois comandos, que a
# `PortaFalsa` não alcança. Por isso boa parte dos testes abaixo roda o comando de
# verdade contra um executável falso (`cli_falsa.py`) — a porta real, sem rede.
# --------------------------------------------------------------------------- #
import re                         # noqa: E402
import shlex                      # noqa: E402
from datetime import datetime     # noqa: E402

CLI_FALSA = Path(__file__).resolve().with_name("cli_falsa.py")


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


# -- N1: retomar depois da quota --------------------------------------------- #
def test_retomar_depois_da_quota_nao_pede_de_novo_o_que_esta_em_voo():
    """A saída 4 manda repetir o MESMO comando — e repetir gastava a quota em dobro.

    O plano só olhava o disco. Mídia pedida e ainda não coletada não tem arquivo,
    então voltava a ser tarefa; o executor a pedia de novo e trocava o `task_id` do
    sidecar pelo novo, deixando a geração anterior órfã no notebook. Medido aqui:
    3 pacotes, a quota estoura no terceiro — a retomada pedia 3 gerações quando só
    1 faltava. As 2 que já estavam em voo saíam em duplicata, da quota do dia
    seguinte.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana"),
                                       ("regencia", "padrao--pestana"),
                                       ("sintaxe", "padrao--pestana")])
        exe, estado = _cli_falsa(d, {"generate": ["ok", "ok", "quota"]})
        if assuntos is None or exe is None:
            return
        comando = ("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe)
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
        assert sum("já pedida" in m for m in motivos) == 2, motivos
        # e a mensagem da quota tem de mandar coletar: havia 2 mídias em voo, e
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
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta)
        primeiro = _sidecar(pac.pasta)["tarefas"]

        rel = exe_mod.executar(pac_mod.ler(caminho), tarefas, porta)
        pedidos = [k for k, _ in porta.chamadas].count("gerar")
        assert pedidos == 1, f"`gerar` chamado {pedidos}×: a mídia em voo foi pedida de novo"
        assert _sidecar(pac.pasta)["tarefas"] == primeiro, "o task_id em voo foi trocado"
        assert not rel.disparadas, rel.disparadas
        assert [t for t, _ in rel.pulados] == ["podcast"], rel.pulados


def test_dry_run_nao_conta_o_que_esta_em_voo_como_backlog():
    """O dry-run é o relatório honesto do backlog — e mídia já pedida não é backlog."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
        exe_mod.executar(pac, tarefas, porta_mod.PortaFalsa())

        r = _cli("nlm_run.py", "--aprofundamento", str(caminho.parent), "--dry-run")
        assert r.returncode == 0, r.stderr
        saida = json.loads(r.stdout)
        assert saida["a_disparar"] == 0, f"mídia em voo listada como a disparar: {saida}"
        pulados = saida["itens"][0]["pulados"]
        assert pulados and "já pedida" in pulados[0]["motivo"], pulados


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
                   "--executavel", exe, "--forcar")
        _cli(*comando)
        _cli(*comando)
        pedidas = len(_chamadas(estado, "generate"))
        assert pedidas == 1, f"{pedidas} gerações para uma mídia só"


def test_ciclo_inteiro_pela_porta_de_verdade():
    """Run → coleta → run, com a `PortaCLI` real falando com o executável falso.

    Até aqui nenhuma operação da `PortaCLI` tinha teste — só `achar_executavel` e
    `disponivel`. É o ciclo que sustenta a retomada: depois de coletada, a mídia
    está no disco e o run seguinte não pede nada.
    """
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        alvo = ("--assuntos-dir", str(assuntos), "--executavel", exe)
        pasta = assuntos / "crase" / "padrao--pestana"

        r1 = _cli("nlm_run.py", *alvo)
        assert r1.returncode == 0, (r1.returncode, r1.stderr)
        c = _cli("nlm_coleta.py", *alvo)
        assert c.returncode == 0, (c.returncode, c.stderr, c.stdout)
        pac = pac_mod.ler(pasta / "_fonte-notebooklm.md")
        assert (pasta / pac.arquivo_de("podcast")).is_file(), "a mídia não foi salva"
        assert pac.status == "completo", pac.status
        assert _sidecar(pasta)["tarefas"] == []

        r2 = _cli("nlm_run.py", *alvo)
        assert r2.returncode == 0, (r2.returncode, r2.stderr)
        assert len(_chamadas(estado, "generate")) == 1
        assert len(_chamadas(estado, "create")) == 1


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
        lidas = {f: porta.gerar("nb-1", "podcast", "um prompt", {"variante": "deep-dive"})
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
        pedir = lambda: porta.gerar("nb-1", "podcast", "um prompt", {})   # noqa: E731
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
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe)
        assert r.returncode == 2, (r.returncode, r.stderr)
        assert "quota" not in r.stderr.lower(), r.stderr
        assert len(_chamadas(estado, "generate")) == 2, "o laço parou na primeira falha"
        assert json.loads(r.stdout)["disparadas"] == 1


# -- N3: o teto de idade ------------------------------------------------------ #
class _PortaQueAindaGera(porta_mod.PortaFalsa):
    """Nada fica pronto: a listagem não traz a tarefa. É o que se vê para tarefa em
    geração — e também para tarefa morta, daí o teto de idade."""

    def estados(self, nb):
        self._reg("estados", nb=nb)
        return {}


def test_pedido_em_guarda_a_hora():
    """Sem a hora no sidecar não há como medir horas: `pedido_em` era só a data, e
    o "teto de 6 h" multiplicava dias inteiros por 24."""
    with tempfile.TemporaryDirectory() as d:
        caminho = _montar_pacote(Path(d))
        if caminho is None:
            return
        pac = pac_mod.ler(caminho)
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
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
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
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
        tarefas, _ = plano_mod.planejar(pac, [("podcast", "deep-dive")])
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
    """Podcast já no disco (feito à mão no Estúdio) e pacote sem notebook: o plano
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
        (pasta / pac.arquivo_de("podcast")).write_bytes(b"feito a mao no Estudio")

        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe)
        criados = len(_chamadas(estado, "create"))
        assert criados == 0, f"{criados} notebook criado para pacote sem tarefa nenhuma"
        assert not _chamadas(estado, "source", "add"), "subiu fonte para notebook que não devia existir"
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert pac_mod.ler(pasta / "_fonte-notebooklm.md").notebook_id == ""
        # pulado não é silêncio: vai no JSON, com o motivo
        ocioso = json.loads(r.stdout)["sem_nada_a_fazer"]
        assert [i["assunto"] for i in ocioso] == ["crase"], ocioso
        assert ocioso[0]["pulados"], ocioso


def test_midias_nada_continua_criando_o_notebook():
    """O contrário do anterior, para o conserto não levar junto o que é pedido de
    propósito: `--midias nada` É "crie o notebook e suba as fontes, sem mídia"."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        assuntos = _montar_materia(d, [("crase", "padrao--pestana")])
        exe, estado = _cli_falsa(d)
        if assuntos is None or exe is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--executavel", exe,
                 "--midias", "nada")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert len(_chamadas(estado, "create")) == 1
        assert len(_chamadas(estado, "source", "add")) == 1
        assert not _chamadas(estado, "generate")


def test_limite_conta_trabalho_e_nao_pacote_ja_concluido():
    """`--limite N` cortava os N primeiros PACOTES, concluídos ou não.

    No segundo dia os N primeiros são justamente os que já foram feitos: o comando
    rodava, dizia "0 disparadas" e nunca passava deles. Aqui o primeiro pacote está
    concluído de verdade (notebook criado, podcast no disco) e `--limite 1` tem de
    alcançar o segundo.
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
        _cli("nlm_run.py", *alvo, "--assunto", "crase")
        _cli("nlm_coleta.py", *alvo)
        assert len(_chamadas(estado, "generate")) == 1

        seco = _cli("nlm_run.py", *alvo, "--limite", "1", "--dry-run")
        plano = json.loads(seco.stdout)
        assert plano["a_disparar"] == 1, f"o teto foi gasto com pacote concluído: {plano}"

        r = _cli("nlm_run.py", *alvo, "--limite", "1")
        assert r.returncode == 0, (r.returncode, r.stderr)
        assert len(_chamadas(estado, "generate")) == 2, \
            "`--limite 1` não saiu do pacote que já estava concluído"
        assert _sidecar(assuntos / "regencia" / "padrao--pestana")["tarefas"], "era a vez da regência"
        assert not (assuntos / "sintaxe" / "padrao--pestana" / exe_mod.SIDECAR).exists(), \
            "o teto de 1 deixou passar o terceiro"


def test_filtro_por_nivel():
    """Com os dois níveis de cada assunto no vault, rodar a matéria pedia 2 podcasts
    por assunto — e a quota é diária. `--nivel` escolhe um."""
    with tempfile.TemporaryDirectory() as d:
        assuntos = _montar_materia(Path(d), [("crase", "padrao--pestana"),
                                             ("crase", "detalhado--pestana"),
                                             ("regencia", "padrao--pestana")])
        if assuntos is None:
            return
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--nivel", "detalhado",
                 "--dry-run")
        assert r.returncode == 0, r.stderr
        itens = json.loads(r.stdout)["itens"]
        assert [(i["assunto"], i["pacote"]) for i in itens] == \
            [("crase", "detalhado--pestana")], itens
        r = _cli("nlm_run.py", "--assuntos-dir", str(assuntos), "--nivel", "padrao",
                 "--dry-run")
        assert json.loads(r.stdout)["a_disparar"] == 2
        # a coleta compartilha a seleção de pacotes — o filtro vale para ela também
        c = _cli("nlm_coleta.py", "--assuntos-dir", str(assuntos), "--nivel", "padrao",
                 "--dry-run")
        assert c.returncode == 0, c.stderr


def test_niveis_sao_os_da_concurso_aprofunda():
    """Guarda cruzada: o nível é o prefixo da pasta `{nivel}--{fonte}`, e quem define
    os níveis é o `aprofundamento_id.py` da skill irmã. Nível novo lá avisa aqui."""
    aqui = Path(__file__).resolve()
    rel = Path("concurso-aprofunda") / "scripts" / "aprofundamento_id.py"
    fonte = next((c for c in (aqui.parents[3] / rel, aqui.parents[4] / "skills" / rel)
                  if c.exists()), None)
    if fonte is None:
        return
    m = re.search(r"^NIVEIS\s*=\s*\(([^)]*)\)", fonte.read_text(encoding="utf-8"), re.M)
    assert m, "não achei NIVEIS no aprofundamento_id.py"
    assert tuple(re.findall(r'"([a-z]+)"', m.group(1))) == plano_mod.NIVEIS


# -- N5: `.bak` e a versão da CLI --------------------------------------------- #
def test_bak_nao_conta_como_midia_feita():
    """Renomear o podcast para `.m4a.bak` é o gesto natural de quem quer gerar de
    novo — e o glob `prefixo.*` casava o backup: "já existe", nunca regerado.

    É o terceiro sufixo que esse glob deixa passar (`.parcial` e `.desconhecido`
    saíram na 0.4.0). A lista de exclusão virou lista de ACEITE: feito é o nome
    exato com extensão que o site lê, a mesma regra que ele usa para publicar.
    """
    with tempfile.TemporaryDirectory() as d:
        pasta = Path(d)
        pac = pac_mod.Pacote(caminho=pasta / "_fonte-notebooklm.md",
                             campos={"arquivo_podcast": "podcast-crase.m4a",
                                     "arquivo_report": "report-crase.md"})

        (pasta / "podcast-crase.m4a.bak").write_bytes(b"a versao anterior")
        assert plano_mod.ja_existe(pac, "podcast") is False, "o .bak contou como feito"
        # as outras formas de backup que o repositório usa, e resto de download
        for nome in ("report-crase.bak.md", "report-crase.md.bak", "report-crase.md.crdownload"):
            (pasta / nome).write_bytes(b"x")
        assert plano_mod.ja_existe(pac, "report") is False, "backup do report contou como feito"

        # o que o site lê continua contando — inclusive em outra extensão aceita
        (pasta / "podcast-crase.MP3").write_bytes(b"ID3")
        assert plano_mod.ja_existe(pac, "podcast") is True
        (pasta / "report-crase.pdf").write_bytes(b"%PDF")
        assert plano_mod.ja_existe(pac, "report") is True


def test_versao_fora_da_faixa_avisa_sem_travar():
    """Nesta máquina há duas instalações: 0.3.4 no PATH e 0.7.3 na `.venv`.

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

        r = _cli("nlm_run.py", *alvo, "--assunto", "crase")
        assert "0.3.4" in r.stderr and "0.7.3" in r.stderr, \
            f"versão fora da faixa e nenhum aviso: {r.stderr!r}"
        saida = json.loads(r.stdout)
        assert "0.3.4" in saida.get("aviso_versao", ""), saida
        assert r.returncode == 0 and saida["disparadas"] == 1, "o aviso travou a execução"
        c = _cli("nlm_coleta.py", *alvo)
        assert "0.3.4" in c.stderr, f"a coleta não avisou: {c.stderr!r}"

        # dentro da faixa: silêncio
        (estado / "roteiro.json").write_text(json.dumps({"versao": "0.7.3"}), encoding="utf-8")
        r = _cli("nlm_run.py", *alvo, "--assunto", "regencia")
        assert "AVISO" not in r.stderr, r.stderr
        assert "aviso_versao" not in json.loads(r.stdout)


def test_aviso_de_versao_cobre_abaixo_acima_e_ilegivel():
    assert porta_mod.aviso_de_versao("0.7.3") == ""
    assert porta_mod.aviso_de_versao("0.7.12") == ""
    for fora in ("0.3.4", "0.7.2", "0.8.0", "1.0.0"):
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
    for script in ("nlm_run.py", "nlm_coleta.py"):
        fonte = (ROOT / script).read_text(encoding="utf-8")
        for flag in re.findall(r'add_argument\("(--[a-z-]+)"', fonte):
            if not re.search(re.escape(flag) + r"(?![a-z-])", txt):
                faltando.append(f"{script} {flag}")
    assert not faltando, f"flags fora do SKILL.md: {faltando}"


# --------------------------------------------------------------------------- #
# 0.7.0 — o recurso é um link, e a tabela dos recursos é a da concurso-aprofunda
# --------------------------------------------------------------------------- #
import recursos_notebooklm as rnb  # noqa: E402


def _da_irma(skill: str, *partes: str) -> Path | None:
    """Um arquivo de outra skill do repositório, ou None quando esta foi instalada
    sem ela. Mesmos dois layouts de `_gerador`."""
    aqui = Path(__file__).resolve()
    rel = Path(skill).joinpath(*partes)
    return next((c for c in (aqui.parents[3] / rel, aqui.parents[4] / "skills" / rel)
                 if c.exists()), None)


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

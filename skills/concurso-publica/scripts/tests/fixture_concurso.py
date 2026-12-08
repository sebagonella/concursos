#!/usr/bin/env python3
"""
fixture_concurso.py - O concurso de teste, na forma que o vault realmente tem.

Mora fora do `test_smoke.py` porque tem DOIS consumidores: a suíte da skill e a
suíte do `deploy.sh` (`scripts/tests/test_deploy.sh`, na raiz do repo), que
precisa de um concurso construível sem inventar o seu próprio.

Fixture divergente é teste que se autoconfirma — foi assim que o bug do `_GERAL`
ficou verde por meses (assuntos sob `03-MAPAS-MATERIAS`, caminho que a
`concurso-aprofunda` nunca emite) e assim que a chave `notebooklm_url`, que o
template nunca escrevia, passou a ser esperada pelo parser. Um segundo fixture
para o deploy seria a terceira vez. Por isso: um só, aqui.
"""
import contextlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path

# Identidade do aprofundamento principal do fixture. Exportadas porque a suíte
# monta nomes de arquivo a partir delas — o nome-base é `{assunto}--{id}--{CONCURSO}`
# e repetir a string em 20 testes é como o fixture antigo saiu do lugar sem ninguém
# notar.
CONCURSO_FIX = "TESTE_2026"
APROF_CRASE = "padrao--pestana"
NOME_BASE_CRASE = f"crase--{APROF_CRASE}--{CONCURSO_FIX}"

# Os recursos do NotebookLM que o fixture traz por padrão: dois dos seis, para os
# outros quatro exercitarem o caminho "sem link". Um endereço em cada host aceito,
# e o do áudio com `?` e `&` — é o que um endereço real tem, e é o que o HTML
# precisa escapar.
LINK_AUDIO_CRASE = "https://notebooklm.google.com/notebook/nb-crase?artifactId=audio-1&hl=pt-BR"
LINK_MAPA_CRASE = "https://notebook.google.com/notebook/nb-crase/mapa-mental"
RECURSOS_CRASE = {"audio": LINK_AUDIO_CRASE, "mapa_mental": LINK_MAPA_CRASE}
URL_NB_CRASE = "https://notebooklm.google.com/notebook/x"


def _mat_vault(base: Path, materia: str = "portugues",
               escopo: str = "CARGO-X") -> Path:
    """Pasta da matéria no VAULT, como a `concurso-aprofunda` a cria.

    Era `{CARGO}/03-MAPAS-MATERIAS/{materia}/` — caminho que a skill nunca emite, e
    que por isso mesmo mantinha o bug do `_GERAL` invisível. Agora espelha o real:
    `{ESCOPO}/03-APROFUNDAMENTO/{materia}/`.
    """
    return base / escopo / "03-APROFUNDAMENTO" / materia


def _scripts_da_aprofunda() -> Path | None:
    """A pasta `scripts/` da `concurso-aprofunda`, quando as duas skills convivem.

    Devolve None se a irmã não estiver ao lado (skill instalada sozinha) — mesmo
    precedente de `test_copia_do_aprofundamento_id_nao_divergiu`.
    """
    # parents: [0]=tests [1]=scripts [2]=concurso-publica [3]=skills [4]=repo.
    aqui = Path(__file__).resolve()
    for cand in (aqui.parents[3] / "concurso-aprofunda" / "scripts",
                 aqui.parents[4] / "skills" / "concurso-aprofunda" / "scripts"):
        if (cand / "notebooklm_pack.py").exists():
            return cand
    return None


def _template_pack() -> str | None:
    """O `.tpl` real do pacote, quando a irmã está ao lado; senão None."""
    scripts = _scripts_da_aprofunda()
    if scripts is None:
        return None
    tpl = scripts.parent / "assets" / "templates" / "fonte-notebooklm.md.tpl"
    return tpl.read_text(encoding="utf-8") if tpl.exists() else None


def _rodar_da_aprofunda(script: str, *args, aceitos=(0,)) -> str:
    """Roda um script da skill irmã como o usuário o roda: pela linha de comando.

    Por processo, e não por `import`: as duas skills têm módulos de MESMO nome
    (`aprofundamento_id`, `recursos_notebooklm`), e importar os da irmã neste
    processo faria o teste da cópia sincronizada comparar um módulo consigo mesmo.
    """
    caminho = _scripts_da_aprofunda() / script
    assert caminho.exists(), f"a concurso-aprofunda ao lado não tem `{script}`"
    r = subprocess.run([sys.executable, str(caminho), *map(str, args)],
                       capture_output=True, text=True,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert r.returncode in aceitos, (
        f"{script} saiu com {r.returncode}: {r.stderr.strip()[:500]}")
    return r.stdout


def _pacote_minimo(nome_base: str, concurso: str, assunto: str) -> str:
    """Sem a irmã ao lado, um mínimo honesto — com o frontmatter e as seções que a
    tabela de recursos define, e nada além. É o que mantém a suíte rodando com a
    skill instalada sozinha; os testes que dependem do pacote REAL se abstêm."""
    scripts = str(Path(__file__).resolve().parents[1])
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from recursos_notebooklm import RECURSOS, chave_link, titulo_secao
    links = "".join(f'{chave_link(r.chave)}: ""\n' for r in RECURSOS)
    secoes = "".join(
        f"## {n}. {titulo_secao(r)}\n\nStudio → **{r.rotulo}** → clique em **Customize**.\n"
        f"- **Formato:** padrão\n\n```\nPrompt de {r.rotulo} sobre {assunto}.\n```\n\n"
        for n, r in enumerate(RECURSOS, start=2))
    return (f'---\ntipo: fonte-notebooklm\nnotebooklm_status: nao-criado\n'
            f'notebooklm_url: ""\n{links}'
            f'nome_notebook: "{concurso} — {assunto}"\n---\n'
            f"# Pacote\n\n## 1. Fontes para subir no notebook\n\n"
            f"1. **`{nome_base}.md`** — o resumo curado.\n\n{secoes}")


def _pack_como_a_aprofunda_gera(aprof_dir: Path, concurso: str = CONCURSO_FIX,
                                materia: str = "Português") -> str:
    """Gera o pacote do aprofundamento com o GERADOR REAL da skill irmã, e devolve
    o texto — frontmatter incluído.

    Três versões desta função existiram, e cada uma deixou passar um defeito:
    primeiro a palavra `pack` como corpo; depois um corpo com `- Studio → …` **como
    bullet**, que no template real é parágrafo (o vault produziu `roteiro: []`);
    por fim o template real preenchido à mão, sob um frontmatter de duas linhas que
    o gerador nunca escreveu. O pacote passou a carregar no FRONTMATTER o que o
    site lê (os links dos recursos), então é o frontmatter que não pode mais ser
    inventado: roda-se `notebooklm_pack.py` na pasta, como no vault.
    """
    if _scripts_da_aprofunda() is None:
        nota = next(p for p in sorted(aprof_dir.glob("*.md"))
                    if not p.name.startswith(("_", "flashcards-")))
        (aprof_dir / "_fonte-notebooklm.md").write_text(
            _pacote_minimo(nota.stem, concurso, f"Crase — {aprof_dir.name}"),
            encoding="utf-8")
    else:
        # `assuntos/` é a pasta-avó do aprofundamento canônico
        _rodar_da_aprofunda("notebooklm_pack.py", "--assuntos-dir", aprof_dir.parents[1],
                            "--concurso", concurso, "--materia", materia)
    return (aprof_dir / "_fonte-notebooklm.md").read_text(encoding="utf-8")


def _registrar_recurso(aprof_dir: Path, recurso: str, link: str) -> None:
    """Registra o link de um recurso como no vault: pelo `registrar_recurso.py`.

    É ele que grava a chave no lugar fixo e passa o notebook a `criado`. Sem a
    irmã — ou com uma irmã anterior à 0.19.0, que não tem o registrador —, a mesma
    edição é feita na linha: o valor no lugar da chave vazia, ou a chave nova logo
    depois de `notebooklm_url` quando o pacote ainda não a traz."""
    scripts = _scripts_da_aprofunda()
    if scripts is not None and (scripts / "registrar_recurso.py").exists():
        _rodar_da_aprofunda("registrar_recurso.py", "--pasta", aprof_dir,
                            "--recurso", recurso, "--link", link)
        return
    pack = aprof_dir / "_fonte-notebooklm.md"
    linhas = pack.read_text(encoding="utf-8").split("\n")
    chave, nova = f"notebooklm_link_{recurso}:", f'notebooklm_link_{recurso}: "{link}"'
    if any(l.startswith(chave) for l in linhas):
        linhas = [nova if l.startswith(chave) else l for l in linhas]
    else:
        i = next(n for n, l in enumerate(linhas) if l.startswith("notebooklm_url:"))
        linhas.insert(i + 1, nova)
    pack.write_text("\n".join(linhas).replace("notebooklm_status: nao-criado",
                                               "notebooklm_status: criado"),
                    encoding="utf-8")


# O pacote do fixture é sempre o mesmo para a mesma combinação de opções (a nota
# de onde ele sai é fixa), e gerá-lo custa dois ou três processos. A suíte monta o
# concurso mais de cem vezes: gera-se uma vez por combinação e reusa-se o TEXTO —
# que continua sendo, byte a byte, a saída do gerador e do registrador reais.
_PACOTES_GERADOS: dict[tuple, str] = {}


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
def _montar_concurso(base: Path, com_recursos=True, com_url_nb=False, meta=None,
                     com_midia_local=False):
    """Monta um concurso mínimo: 1 cargo, 1 matéria, 2 assuntos.

    `com_recursos` registra no pacote do `crase` o link de dois recursos do
    NotebookLM (`RECURSOS_CRASE`: áudio e mapa mental); os outros quatro ficam sem
    link. `com_url_nb` preenche o endereço do notebook. `com_midia_local` deixa na
    pasta a mídia BAIXADA do modelo anterior — que o site ignora e conta.

    `meta` sobrescreve o `.meta.json`. Existe para o `site-model-exemplo.json`
    poder ser regerado daqui com um metadado realista, continuando a ser saída
    de verdade do coletor — exemplo escrito à mão é exemplo que diverge.
    """
    base.mkdir(parents=True, exist_ok=True)
    mat = _mat_vault(base)
    (base / ".meta.json").write_text(json.dumps(
        meta or {"orgao": "TESTE", "ano": 2026, "banca": "Banca X"}),
        encoding="utf-8")

    # ------------------------------------------------------------------ #
    # assunto completo: crase — no layout CANÔNICO
    #
    # Era `assuntos/crase/crase.md`, um `.md` solto na pasta do assunto. Esse é o
    # layout LEGADO, e medindo o vault real ele não existe mais: 0 arquivos assim
    # contra 178 no canônico. Como a maioria dos ~100 testes de página parte daqui,
    # a suíte inteira exercitava `legado: True`, `fontes_id: []`, `n_fontes_id:
    # None` e id `"unico"` — o caminho que a `concurso-aprofunda` NÃO emite. É a
    # terceira encarnação do mesmo defeito (`_GERAL`, `notebooklm_url`), agora na
    # dimensão do layout: fixture divergente é teste que se autoconfirma.
    #
    # O nome-base repete o identificador porque o Obsidian resolve wikilink por
    # NOME de arquivo — e todo artefato do aprofundamento (o `.md`, os flashcards,
    # as mídias) carrega o mesmo nome-base, como no vault.
    # ------------------------------------------------------------------ #
    NOME_BASE = f"crase--{APROF_CRASE}--{CONCURSO_FIX}"
    crase = mat / "assuntos" / "crase" / APROF_CRASE
    crase.mkdir(parents=True)
    (crase / f"{NOME_BASE}.md").write_text(
        # frontmatter na ordem e com as chaves do `assunto.md.tpl` real
        f'---\ntitle: "Crase"\nmateria: "Português"\nmateria_id: portugues\n'
        f'topico_id: [emprego-do-acento-indicativo-de-crase]\n'
        f'topico: ["1. Emprego do acento indicativo de crase"]\n'
        f'concurso: "{CONCURSO_FIX}"\ntipo: assunto-aprofundado\n'
        f'localizacao_livro: "Livro.pdf — págs. 10–20"\n'
        f'confianca_localizacao: alta\nprioridade: alta\n'
        f'aprofundamento: "{APROF_CRASE}"\nnivel: padrao\nfontes: "Pestana"\n'
        f'tags: [concurso/aprofundamento, portugues, crase]\nstatus: concluido\n'
        f'fontes_notebook: []\n---\n'
        "Resumo.\n- [x] Ler\n- [ ] Revisar\n- [ ] Questões\n", encoding="utf-8")
    (crase / f"flashcards-{NOME_BASE}.md").write_text(
        "---\ntipo: flashcards\n---\n#flashcards\n\nP1\n??\nR1\n\nP2\n??\nR2\n",
        encoding="utf-8")
    (crase / f"flashcards-{NOME_BASE}.csv").write_text("P1;R1;t\nP2;R2;t\n",
                                                       encoding="utf-8")
    # O pacote: gerador real, depois os links pelo registrador real, depois o
    # endereço do notebook (que no vault quem grava é a `concurso-notebooklm`, no
    # mesmo lugar fixo do frontmatter). Tem de ser gerado ANTES de existir a
    # pasta do assunto legado, que o gerador também enxergaria.
    opcoes = (bool(com_recursos), bool(com_url_nb))
    if opcoes not in _PACOTES_GERADOS:
        _pack_como_a_aprofunda_gera(crase)
        if com_recursos:
            for recurso, link in RECURSOS_CRASE.items():
                _registrar_recurso(crase, recurso, link)
        pack = crase / "_fonte-notebooklm.md"
        txt = pack.read_text(encoding="utf-8")
        if com_url_nb:
            vazia = next(l for l in txt.split("\n") if l.startswith("notebooklm_url:"))
            assert vazia.split(":", 1)[1].strip() in ('""', ""), vazia
            txt = txt.replace(vazia, f'notebooklm_url: "{URL_NB_CRASE}"')
            pack.write_text(txt, encoding="utf-8")
        _PACOTES_GERADOS[opcoes] = txt
    (crase / "_fonte-notebooklm.md").write_text(_PACOTES_GERADOS[opcoes],
                                                encoding="utf-8")
    if com_midia_local:
        (crase / f"podcast-{NOME_BASE}.m4a").write_bytes(b"AAA")
        (crase / f"mapa-mental-{NOME_BASE}.png").write_bytes(b"PNG")

    # ------------------------------------------------------------------ #
    # assunto no layout LEGADO, de propósito: `regencia-verbal-e-nominal`
    #
    # O vault não tem mais nenhum, mas o coletor ainda aceita (`_arquivo_principal`
    # trata `{pasta}.md`), e caminho aceito sem teste é caminho que apodrece. Fica
    # UM — o secundário —, para o canônico ser o que a suíte exercita por padrão.
    # Traz também o flashcard de nome mais curto que o slug, que é outro caso real.
    # ------------------------------------------------------------------ #
    reg = mat / "assuntos" / "regencia-verbal-e-nominal"
    reg.mkdir(parents=True)
    (reg / "regencia-verbal-e-nominal.md").write_text(
        '---\ntitle: "Regência"\nstatus: concluido\n---\nResumo.\n', encoding="utf-8")
    (reg / "flashcards-regencia.md").write_text(  # nome mais curto que o slug
        "---\n---\n#flashcards\nP::R\n", encoding="utf-8")

    _montar_secoes(base)
    return base


def _montar_secoes(base: Path):
    """As pastas numeradas que a concurso-prep gera e o site ainda não publica.

    Junto com `_mat_vault()`, é o que faz o fixture ter a MESMA forma que o vault:
    foi exatamente um fixture divergente (assuntos sob `03-MAPAS-MATERIAS`, caminho
    que a concurso-aprofunda nunca emite) que manteve o bug do `_GERAL` verde.
    """
    def escrever(rel: str, texto: str):
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(texto, encoding="utf-8")

    escrever("00-INDICE.md",
             '---\ntipo: moc\n---\n# TESTE 2026\n\n'
             '- [[_COMUM/01-EDITAL/edital-resumo|Resumo do edital]]\n')

    escrever("_COMUM/01-EDITAL/edital-resumo.md",
             '---\ntipo: documentacao\n---\n# Resumo do edital\n\n'
             '## Estrutura da prova\n\n| Bloco | Questões |\n|---|---|\n| Geral | 20 |\n\n'
             '## Leis citadas\n\nVer [[_COMUM/04-MATERIAIS/livros-recomendados]].\n')
    escrever("_COMUM/01-EDITAL/analise-banca.md",
             '---\ntipo: documentacao\n---\n# Análise da banca\n\n'
             '## Pegadinhas comuns\n\n- Literalidade da lei.\n')
    (base / "_COMUM" / "01-EDITAL" / "edital-original.pdf").write_bytes(b"%PDF-1.4 x")

    escrever("_COMUM/04-MATERIAIS/livros-recomendados.md",
             '---\ntipo: material\n---\n# Livros\n\n## Português\n\n- Um livro.\n')
    escrever("_COMUM/04-MATERIAIS/leis-baixadas/00-INDICE.md",
             '---\ntipo: moc\n---\n# Leis\n\n- [[lei-1234-1990|Lei 1.234/1990]]\n')
    (base / "_COMUM" / "04-MATERIAIS" / "leis-baixadas"
     / "lei-1234-1990.pdf").write_bytes(b"%PDF-1.4 lei")

    escrever("_COMUM/05-HISTORICO-CONCURSO/concursos-anteriores.md",
             '---\ntipo: historico\n---\n# Edições anteriores\n\n## Análise\n\nTexto.\n')
    (base / "_COMUM" / "05-HISTORICO-CONCURSO" / "provas-anteriores").mkdir(parents=True)
    (base / "_COMUM" / "05-HISTORICO-CONCURSO" / "provas-anteriores"
     / "prova-2019.pdf").write_bytes(b"%PDF-1.4 prova")

    escrever("_COMUM/06-SINERGIA/concursos-similares.md",
             '---\ntipo: sinergia\n---\n# Sinergia\n\n## Critério aplicado\n\nTexto.\n')

    escrever("CARGO-X/02-CRONOGRAMA/cronograma-macro.md",
             '---\ntipo: cronograma\n---\n# Cronograma\n\n## Fases\n\n- [ ] Fase 1\n')
    escrever("CARGO-X/07-DISCURSIVA/guia-discursiva.md",
             '---\ntipo: documentacao\n---\n# Discursiva\n\n## Critérios\n\n- Coesão.\n')
    escrever("CARGO-X/08-TITULOS.md",
             '---\ntipo: documentacao\n---\n# Títulos\n\n- [ ] Diploma\n')
    escrever("CARGO-X/99-Status.md",
             '---\ntipo: status\n---\n# Status\n\n## Marcos\n\n- [x] Inscrição\n- [ ] Prova\n')

    # índice de matérias, com a linha de onde saem ordenação e selos
    escrever("CARGO-X/03-MAPAS-MATERIAS/00-INDICE.md",
             '---\ntipo: moc\n---\n# Mapas\n\n'
             '- [[01-portugues|01 · Português]] — ~10–12 q · 🟡 média\n')
    # Mapa de matéria. O template é rígido, mas o vault real varia dentro dele, e o
    # fixture precisa espelhar ESSA variação — não a forma idealizada. Daqui vêm:
    # as três formas do rótulo de pegadinhas (com e sem emoji, com e sem o nome da
    # banca), blocos REPETIDOS de subtópicos com sufixo temático, um H3 fora do
    # template (`Leis-chave`, `🧠 …` com tabela), checkbox já marcado, URL nua e
    # wikilink no material, e o mesmo H4 em dois tópicos (que colidiria de id).
    escrever("CARGO-X/03-MAPAS-MATERIAS/01-portugues.md",
             '---\ntipo: mapa-materia\nmateria: "Português"\n---\n'
             '# Mapa de Estudo — Português\n\n'
             '## 1. Emprego do acento indicativo de crase 🔴\n\n'
             '### Tópicos do edital (literais)\n\n> Crase.\n\n'
             '### Leis-chave\n\n- Acordo Ortográfico de 1990.\n\n'
             '#### Fontes\n\n- Manual da banca.\n\n'
             '### Subtópicos derivados — TEORIA\n\n'
             '- [x] Regra geral\n- [ ] Casos proibidos\n\n'
             '#### Detalhe do bloco\n\n- [ ] Antes de masculino\n\n'
             '### Subtópicos derivados — LEI 8.662/1993 (DECORAR ARTIGOS)\n\n'
             '- [ ] Artigo 4º\n'
             '- Observação sem checkbox\n\n'
             '### Material recomendado\n\n'
             '- Livro: *Gramática* — Pestana (Método).\n'
             '- Questões: https://qconcursos.com/crase\n'
             '- Lei: [[lei-1234-1990.pdf]]\n\n'
             '### ⚠️ Pegadinhas da banca neste tópico\n\n'
             '- Antes de verbo.\n- Antes de pronome.\n\n'
             '### Meta\n\n- [ ] 30 questões resolvidas\n\n'
             '---\n\n'
             '## 2. Reconhecimento de tipos textuais\n\n'
             '### Tópicos do edital (literais)\n\n> Tipos textuais.\n\n'
             '### Subtópicos derivados — TEORIA\n\n- [ ] Narração\n\n'
             '#### Detalhe do bloco\n\n- [ ] Dissertação\n\n'
             '### Pegadinhas da Quadrix neste tópico\n\n- Trocar tipo por gênero.\n\n'
             '### 🧠 Quem faz o quê — tabela de ouro\n\n'
             '| Tipo | Marca |\n|---|---|\n| Narração | Tempo |\n\n'
             '#### Fontes\n\n- Caderno de questões.\n\n'
             '### Meta\n\n- [ ] 10 questões resolvidas\n\n'
             '## ✍️ Meu resumo\n\nRASCUNHO-NAO-PUBLICAR\n-\n\n'
             '## ✅ Checklist Final\n\n- [ ] Revisar crase\n- [ ] Simulado\n')


def dir_aprof_crase(base: Path, materia: str = "portugues",
                    escopo: str = "CARGO-X") -> Path:
    """A pasta do aprofundamento principal — onde moram o `.md`, os flashcards e o
    pacote (com os links dos recursos).

    Existe porque `assuntos/crase` deixou de ser a pasta que guarda arquivos: no
    layout canônico ela só contém pastas de aprofundamento. Teste que lê o pacote
    quer ESTA pasta, e apontar para a de cima faz o arquivo ser ignorado em
    silêncio — que é o modo de falha mais caro desta suíte.
    """
    return _mat_vault(base, materia, escopo) / "assuntos" / "crase" / APROF_CRASE


# --------------------------------------------------------------------------- #
# pastas escritas por OUTRAS skills: radar e base composta
# --------------------------------------------------------------------------- #
# Fora do `_montar_concurso` de propósito: ele roda mais de cem vezes na suíte, e
# estas duas custam três processos cada. Quem precisa chama; e quem chama pergunta
# antes se a skill irmã está ao lado (`falta_para_*`), para o teste se abster
# dizendo por quê — nunca para inventar a forma da pasta.
def _scripts_da_irma(skill: str, script: str) -> Path | None:
    """A pasta `scripts/` de uma skill irmã, quando ela está ao lado; senão None."""
    aqui = Path(__file__).resolve()
    for cand in (aqui.parents[3] / skill / "scripts",
                 aqui.parents[4] / "skills" / skill / "scripts"):
        if (cand / script).exists():
            return cand
    return None


def _rodar_da_irma(caminho: Path, *args, env: dict | None = None) -> str:
    """Roda o script de uma skill irmã pela linha de comando, como no vault."""
    r = subprocess.run([sys.executable, str(caminho), *map(str, args)],
                       capture_output=True, text=True,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})})
    assert r.returncode == 0, (
        f"{caminho.name} saiu com {r.returncode}: {r.stderr.strip()[:500]}")
    return r.stdout


FEED_DO_RADAR = "rss-gran-busca-anpd.xml"


def falta_para_o_radar() -> str | None:
    """Por que o fixture do radar não pode ser gerado — ou None, se pode."""
    scripts = _scripts_da_irma("concurso-radar", "radar_gravar.py")
    if scripts is None:
        return "a concurso-radar não está ao lado desta skill"
    if not (scripts / "radar_coletar.py").exists():
        return "a concurso-radar ao lado não tem radar_coletar.py"
    if not (scripts / "tests" / "fixtures" / FEED_DO_RADAR).exists():
        return f"a concurso-radar ao lado não traz o feed gravado {FEED_DO_RADAR}"
    return None


def montar_radar(base: Path) -> dict:
    """`_COMUM/09-RADAR/` escrito pela `concurso-radar` DE VERDADE.

    O coletor real lê um feed gravado (fixture da própria radar, por `file://`,
    sem rede) e deixa os itens pendentes no estado; o lote classificado faz o
    papel do agente — é a única parte escrita aqui, e passa pela validação do
    gravador —; e o `radar_gravar.py` real escreve a linha do tempo, uma nota por
    item e o resultado. Sobra na pasta exatamente o que sobra no vault: `radar.json`,
    `.radar-estado.json`, `.radar-classificado.json`, `.radar-ultimo-resultado.json`,
    `00-LINHA-DO-TEMPO.md` e `itens/*.md`.

    O primeiro item sai como `edital` de relevância alta (evento crítico, não
    confirmado em fonte oficial); os demais como `banca`, média. Devolve o
    resultado que o gravador imprime.
    """
    assert falta_para_o_radar() is None, falta_para_o_radar()
    scripts = _scripts_da_irma("concurso-radar", "radar_gravar.py")
    radar = base / "_COMUM" / "09-RADAR"
    radar.mkdir(parents=True, exist_ok=True)
    feed = scripts / "tests" / "fixtures" / FEED_DO_RADAR
    (radar / "radar.json").write_text(json.dumps({
        "concurso": base.name, "termos": ["ANPD"],
        "fontes": [{"id": "gran", "tipo": "rss", "url": feed.as_uri(),
                    "origem": "imprensa"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    env = {"RADAR_PERMITIR_FILE": "1"}
    coleta = json.loads(_rodar_da_irma(scripts / "radar_coletar.py",
                                       "--concurso-dir", base, env=env))
    assert coleta["novos"], f"o coletor não achou item no feed gravado: {coleta}"
    itens = [{"id": n["id"],
              "classe": "edital" if i == 0 else "banca",
              "relevancia": "alta" if i == 0 else "media",
              "confirmado_em_fonte_oficial": False,
              "resumo": f"Resumo próprio do item {i + 1}, escrito para o teste.",
              "acao_sugerida": "Conferir no site da banca."}
             for i, n in enumerate(coleta["novos"])]
    lote = radar / ".radar-classificado.json"
    lote.write_text(json.dumps({"concurso": coleta["concurso"], "itens": itens},
                               ensure_ascii=False), encoding="utf-8")
    return json.loads(_rodar_da_irma(scripts / "radar_gravar.py", "--concurso-dir", base,
                                     "--lote", lote, env=env))


def falta_para_a_base_composta() -> str | None:
    """Por que o fixture da base composta não pode ser gerado — ou None, se pode."""
    scripts = _scripts_da_irma("concurso-prep", "compor_base.py")
    if scripts is None:
        return "a concurso-prep não está ao lado desta skill"
    if not (scripts / "validate_parsed.py").exists():
        return "a concurso-prep ao lado não tem validate_parsed.py"
    if not (scripts.parent / "assets" / "templates"
            / "dossie-base-composta.md.tpl").exists():
        return "a concurso-prep ao lado não tem o template do dossiê da base composta"
    return None


def _edital_de_referencia(sigla: str, ano: int, materias: list) -> dict:
    """Um edital de referência no contrato da Etapa 2 da prep (o que o agente
    `edital-parser` devolve). Não há script que o gere; por isso cada um passa pelo
    `validate_parsed.py` real antes de servir de entrada ao `compor_base.py`."""
    return {
        "orgao": f"Agência {sigla}", "orgao_sigla": sigla, "ano": ano, "banca": "Cebraspe",
        "datas_chave": {"prova_data": f"{ano}-04-21"},
        "cargos_validados": [{"nome_completo": "Especialista em Regulação",
                              "sigla": "ESPECIALISTA"}],
        "estrutura_prova": {"objetiva": {"total_questoes": 120},
                            "discursiva": {"presente": True}},
        "materias": [{"nome": nome, "materia_id": mid, "tipo": "gerais",
                      "subitem_edital": "14.2", "topicos": topicos,
                      "cargos_ids": ["ESPECIALISTA"]}
                     for nome, mid, topicos in materias],
    }


def montar_base_composta(base: Path) -> dict:
    """A árvore do concurso inaugural (sem edital anterior), pelos scripts reais
    da `concurso-prep`:

      _COMUM/05-HISTORICO-CONCURSO/editais-de-referencia/
          edital-<orgao>-<ano>-cebraspe.pdf           o edital baixado
          edital-<orgao>-<ano>-cebraspe.parsed.json   validado por `validate_parsed.py`
      _COMUM/01-EDITAL/
          certos.json                 entrada do `--certos`
          base-composta.json          escrita pelo `compor_base.py` real (`--out`)
          dossie-evidencias.md        o template real, com os `{{…}}` preenchidos
          documentos-oficiais/*.pdf   (ver abaixo)

    `documentos-oficiais/` é a única pasta que NENHUMA skill escreve: existe na
    árvore real do ensaio da ANPD, posta à mão. Entra aqui com dois PDFs porque é o
    caso que o site precisa publicar — e um deles tem o mesmo nome de um arquivo da
    raiz da seção, que é a colisão que os testes provam. Devolve a base composta.
    """
    assert falta_para_a_base_composta() is None, falta_para_a_base_composta()
    scripts = _scripts_da_irma("concurso-prep", "compor_base.py")
    edital = base / "_COMUM" / "01-EDITAL"
    refs_dir = base / "_COMUM" / "05-HISTORICO-CONCURSO" / "editais-de-referencia"
    oficiais = edital / "documentos-oficiais"
    for pasta in (edital, refs_dir, oficiais):
        pasta.mkdir(parents=True, exist_ok=True)

    pt = ["1 Compreensão e interpretação de textos de gêneros variados.",
          "2 Domínio da ortografia oficial."]
    referencias = [
        _edital_de_referencia("ANVISA", 2024, [
            ("Língua Portuguesa", "lingua-portuguesa", pt),
            ("Gestão de Projetos", "gestao-projetos", ["1 Conceitos básicos de projetos."])]),
        _edital_de_referencia("ANA", 2024, [
            ("Língua Portuguesa", "lingua-portuguesa", pt),
            ("Raciocínio Lógico", "raciocinio-logico", ["1 Estruturas lógicas."])]),
    ]
    arquivos = []
    for ref in referencias:
        nome = f'edital-{ref["orgao_sigla"].lower()}-{ref["ano"]}-cebraspe'
        (refs_dir / f"{nome}.pdf").write_bytes(b"%PDF-1.4 edital de referencia " + nome.encode())
        parsed = refs_dir / f"{nome}.parsed.json"
        parsed.write_text(json.dumps(ref, ensure_ascii=False, indent=2), encoding="utf-8")
        _rodar_da_irma(scripts / "validate_parsed.py", parsed)
        arquivos.append(parsed)

    certos = edital / "certos.json"
    certos.write_text(json.dumps({
        "fonte": "Lei nº 15.352/2026 e Termo de Referência (13/11/2026)",
        "materias": [{"nome": "Proteção de Dados", "materia_id": "protecao-dados",
                      "topicos": ["Lei nº 13.709/2018 (Lei Geral de Proteção de Dados "
                                  "Pessoais)."]}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    saida = edital / "base-composta.json"
    _rodar_da_irma(scripts / "compor_base.py", "--referencias", *arquivos,
                   "--certos", certos,
                   "--orgao", "Agência Nacional de Proteção de Dados", "--sigla", "ANPD",
                   "--ano", "2027", "--banca", "Cebraspe",
                   "--cargo", "Especialista em Regulação", "--cargo-sigla", "ESPECIALISTA",
                   "--out", saida)
    composta = json.loads(saida.read_text(encoding="utf-8"))

    # o dossiê: o template REAL, preenchido como o agente o preenche (não há script)
    tpl = (scripts.parent / "assets" / "templates"
           / "dossie-base-composta.md.tpl").read_text(encoding="utf-8")
    linhas = "\n".join(f'| {m["nome"]} | {m.get("confianca", "")} |'
                       for m in composta["materias"])
    valores = {
        "DATA_GERACAO": "2026-12-06", "ORGAO_SLUG": "anpd", "ANO": "2027",
        "ORGAO": "ANPD", "LIMIAR_PCT": "50", "N_REFERENCIAS": str(len(referencias)),
        "TABELA_FATOS_OFICIAIS": "| Fato | Fonte |\n|---|---|\n"
                                 "| Banca contratada | OFICIAL — contrato, 13/11/2026 |",
        "TABELA_CERTO": "| Matéria | Nível |\n|---|---|\n" + linhas,
        "TABELA_PROVAVEL": "| Matéria | Nível |\n|---|---|\n" + linhas,
        "TABELA_POR_ESPECIALIDADE": "Nenhuma.",
        "TABELA_ESPECULATIVO": "Nenhuma.",
        "ESTRUTURA_ESTIMADA": "120 questões objetivas e uma discursiva.",
        "TABELA_REFERENCIAS": "| Edital |\n|---|\n" + "\n".join(
            f'| {r["orgao_sigla"]} {r["ano"]} |' for r in referencias),
        "O_QUE_NAO_SE_SABE": "- A data da prova.",
    }
    for chave, valor in valores.items():
        tpl = tpl.replace("{{" + chave + "}}", valor)
    assert "{{" not in tpl, f"marcador do template do dossiê sem valor: {tpl[tpl.index('{{'):][:60]}"
    (edital / "dossie-evidencias.md").write_text(tpl, encoding="utf-8")

    (oficiais / "termo-de-referencia.pdf").write_bytes(b"%PDF-1.4 termo de referencia")
    # homônimo do `edital-original.pdf` que o `_montar_secoes` põe na raiz da seção
    (oficiais / "edital-original.pdf").write_bytes(b"%PDF-1.4 OFICIAL da subpasta")
    return composta


# --------------------------------------------------------------------------- #
# estudo de uma pessoa (`{CARGO}/10-ESTUDO/{PESSOA}/`) — pela planeja e pela simula
# --------------------------------------------------------------------------- #
# O estudo não é escrito aqui: o concurso, o perfil, o check-in e o plano saem dos
# geradores REAIS da concurso-planeja (o `cenario()` da suíte dela, que monta a matriz
# com o `matriz_prova.py` da prep), e o simulado é MONTADO e CORRIGIDO pela
# concurso-simula (o `sim_real()` da suíte da planeja, com recortes de verdade quando há
# poppler). A suíte da publica só pede o que precisa e constrói o site.
DATA_DO_BUILD = "2026-12-10"          # dentro do primeiro plano (07/12 a 13/12)


def _testes_da_irma(skill: str) -> Path | None:
    aqui = Path(__file__).resolve()
    for cand in (aqui.parents[3] / skill / "scripts" / "tests",
                 aqui.parents[4] / "skills" / skill / "scripts" / "tests"):
        if cand.is_dir():
            return cand
    return None


def falta_para_o_estudo() -> str | None:
    """Por que o fixture do estudo não pode ser gerado — ou None, se pode."""
    for skill, arq in (("concurso-planeja", "test_simulados.py"),
                       ("concurso-simula", "test_correcao.py")):
        t = _testes_da_irma(skill)
        if t is None or not (t / arq).exists():
            return f"a suíte da {skill} não está ao lado desta skill"
    return None


def _modulos_do_estudo():
    t = _testes_da_irma("concurso-planeja")
    for caminho in (t, t.parent):
        if str(caminho) not in sys.path:
            sys.path.insert(0, str(caminho))
    sys.dont_write_bytecode = True
    import painel                                           # noqa: E402
    import test_planejar                                    # noqa: E402
    import test_simulados                                   # noqa: E402
    return painel, test_planejar, test_simulados


@contextlib.contextmanager
def concurso_com_estudo(publicar: str | None = "sim", corrigir: bool = True,
                        banco: bool = False, segundo_checkin: bool = True):
    """Um concurso (BB_2027_PREVISTO, cargo AGENTE-COMERCIAL) com a PESSOA-A cadastrada,
    o perfil respondido (`publicar_no_site` = `publicar`, ou sem resposta se None), um
    plano de 07/12 a 13/12 com uma caixa marcada no Obsidian, um segundo check-in que dá
    outro item como feito por mensagem, o SIM-01 montado (e corrigido, se `corrigir`) e
    o painel com o `00-PAINEL.json`. `banco` copia o banco de questões da simula para o
    `_COMUM/11-BANCO-QUESTOES/` do concurso.

    Devolve um objeto com `c` (a pasta do concurso), `pessoa` (a pasta dela, em
    `_PESSOAS/`), `inscricao` (a pasta dela no cargo: os simulados), `itens` (do plano),
    `marcado` (o id da caixa marcada) e `pela_mensagem` (o id dado como feito no
    check-in)."""
    assert falta_para_o_estudo() is None, falta_para_o_estudo()
    painel, tp, ts = _modulos_do_estudo()
    campos = {} if publicar is None else {"publicar_no_site": publicar}
    with tp.cenario(**campos) as (raiz, c, pessoa):
        ck1 = tp.novo_checkin(raiz, pessoa, "2026-12-07", "2026-12-13", tp.SEMANA_1)
        rc, out = tp.planejar_(ck1, "--aplicar")
        assert rc == 0, out
        its = tp.itens(pessoa, "2026-12-07--2026-12-13")
        estudos = [it for it in its if it["tipo"] == "estudo"]
        marcado, pela_mensagem = estudos[0]["id"], estudos[1]["id"]
        tp.marcar(pessoa, "2026-12-07--2026-12-13", {marcado: "x 2026-12-08"})
        if segundo_checkin:
            tp.novo_checkin(raiz, pessoa, "2026-12-14", "2026-12-20",
                            {d: "1h" for d in ("2026-12-14", "2026-12-15", "2026-12-16",
                                               "2026-12-17", "2026-12-18", "2026-12-19",
                                               "2026-12-20")},
                            feitos=str(its.index(next(i for i in its if i["id"] == pela_mensagem)) + 1))
        ts.sim_real(pessoa, corrigir=corrigir, banco_para=c if banco else None)
        rc, out = tp.rodar(painel, pessoa, "--hoje", DATA_DO_BUILD, "--aplicar")
        assert rc == 0 and out.get("aplicado_json"), out
        yield types.SimpleNamespace(raiz=raiz, c=c, pessoa=pessoa, inscricao=tp.inscricao(c),
                                    itens=its, marcado=marcado, pela_mensagem=pela_mensagem)


# Nomes públicos, para quem importa de fora da suíte da skill.
montar_concurso = _montar_concurso

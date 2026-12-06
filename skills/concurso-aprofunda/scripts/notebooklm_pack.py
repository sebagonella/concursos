#!/usr/bin/env python3
"""
notebooklm_pack.py - Subsistema C (camada manual) da skill concurso-aprofunda.

Para cada assunto já aprofundado, gera um "_fonte-notebooklm.md": o pacote de
embarque para criar, MANUALMENTE, um notebook por assunto no NotebookLM —
com as fontes a subir, um prompt pronto e o roteiro de cliques de cada um dos
recursos de `recursos_notebooklm.RECURSOS` (áudio, vídeo, mapa mental, cartões,
teste e relatório), nos dois níveis.

Nenhum recurso é baixado para o vault: o pacote guarda o LINK de cada um, numa
chave `notebooklm_link_<recurso>` do frontmatter, gravada pelo
`registrar_recurso.py` e herdada aqui a cada regeneração.

Arquitetura de duas camadas (decidida com o usuário):
  - Esta é a CAMADA MANUAL (garantida): não depende de nenhuma API frágil.
  - A camada automatizada (skill `concurso-notebooklm`) reusa este mesmo pacote.

Decisão de design: UM notebook POR ASSUNTO (não por matéria), para manter o
material focado e a qualidade dos derivados alta, e para casar com o
reaproveitamento entre concursos (um notebook de "Crase/Pestana" é reusável).

Uso:
    python notebooklm_pack.py --assuntos-dir <.../assuntos> \
        --concurso "SEDES_2026" --materia "Língua Portuguesa" \
        [--leis-dir <.../leis-baixadas>] [--template <tpl>]

Para cada subpasta de assunto que tenha o .md preenchido, cria o _fonte-notebooklm.md.
"""
import argparse
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aprofundamento_id import (  # noqa: E402
    arquivo_principal, eh_pasta_aprofundamento, localizacoes,
)
from renomear_aprof import frontmatter_sem_linha_vazia  # noqa: E402
from assuntos_do_topico import TASKS_MARCADOR  # noqa: E402
from backup import caminho_de_backup  # noqa: E402
from recursos_notebooklm import (  # noqa: E402
    RECURSOS, CHAVES, CHAVES_LINK, chave_link, titulo_secao,
)


def slug(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", texto).strip("-")


def ler_frontmatter(md: Path) -> dict:
    try:
        txt = md.read_text(encoding="utf-8")
    except Exception:
        return {}
    return frontmatter_do_texto(txt)


def frontmatter_do_texto(txt: str) -> dict:
    """O mesmo que `ler_frontmatter`, para um texto que já está na memória — o
    pacote que uma simulação montou e ainda não gravou, por exemplo."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", txt, re.DOTALL)
    fm = {}
    if m:
        for linha in m.group(1).split("\n"):
            if ":" in linha:
                k, _, v = linha.partition(":")
                v = v.strip()
                # remover comentário inline do YAML ("padrao   # padrao | detalhado"),
                # preservando '#' dentro de valores entre aspas (ex.: URLs com fragmento)
                if not v.startswith(('"', "'")):
                    v = re.split(r"\s+#", v, maxsplit=1)[0].strip()
                fm[k.strip()] = v.strip('"').strip("'")
    fm["_corpo"] = txt[m.end():] if m else txt
    return fm


# `arquivo_principal` mudou de casa para `aprofundamento_id`, que é o módulo com
# cópia sincronizada na concurso-publica — assim a skill irmã usa a MESMA função em
# vez de manter a sétima cópia. Segue importável daqui porque é por este nome que os
# outros scripts (e a concurso-afere) a alcançam.


def pastas_de_aprofundamento(assunto_dir: Path) -> list[Path]:
    """Lista as pastas que contêm um aprofundamento deste assunto.

    Formato atual: {assunto}/{nivel}--{N}f--f1-{fonte}/
    Formatos aceitos por compatibilidade de leitura:
      - {assunto}/aprofundamentos/{id}/   (0.2.x)
      - {assunto}/{assunto}.md            (legado plano)
    """
    achadas = [d for d in sorted(assunto_dir.iterdir())
               if d.is_dir() and eh_pasta_aprofundamento(d.name)]
    antiga = assunto_dir / "aprofundamentos"
    if antiga.is_dir():
        achadas += [d for d in sorted(antiga.iterdir()) if d.is_dir()]
    if (assunto_dir / f"{assunto_dir.name}.md").exists():
        achadas.append(assunto_dir)          # legado convive
    return achadas


def tem_placeholder(corpo: str) -> bool:
    return bool(re.search(r"\{[A-Z_]{3,}\}", corpo))


# Números que sozinhos não identificam norma nenhuma: ano é o caso real e caro.
# `pnas-2004-texto-integral.pdf` tem 2004 como PRIMEIRO grupo de 3-5 dígitos, então
# qualquer corpo que citasse o ano arrastava a PNAS inteira para o notebook.
_RE_ANO = re.compile(r"^(19|20)\d{2}$")


def _numeros_de_norma(stem: str) -> list[str]:
    """Os números do nome do arquivo que podem identificar uma norma, sem os anos."""
    return [n for n in re.findall(r"\d{3,5}", stem) if not _RE_ANO.match(n)]


# O que qualifica um número como NORMA. Sem isto, qualquer número casa: no vault,
# "Cap. 3 — Ortografia 105–142" e "(p. 105)" mandavam a LC 105 (sigilo bancário)
# para o notebook de ortografia, e "art. 109" puxaria a Resolução CNAS 109.
# Página é número, artigo é número, inciso é número — norma é número COM NOME.
_MARCADOR_NORMA = (
    r"(?:lei(?:\s+complementar|\s+federal|\s+distrital|\s+org[âa]nica)?|lc|ldb"
    r"|decreto(?:\s+federal|\s+distrital)?|dec"
    r"|resolu[çc][ãa]o(?:\s+conjunta)?|res|portaria|port"
    r"|emenda(?:\s+constitucional)?|ec|medida\s+provis[óo]ria|mp|s[úu]mula)"
)


def _corpo_tem_numero(corpo_digitos: str, numero: str) -> bool:
    """O número aparece no corpo COMO NORMA, não como página ou artigo.

    Duas exigências, cada uma nascida de um falso positivo real:

    1. **fronteira**: `105` não pode casar dentro de `1050` — a comparação era
       substring crua;
    2. **marcador**: o número precisa vir depois de "Lei", "Decreto",
       "Resolução"… em até ~40 caracteres, que cobre "Lei Complementar nº
       105/2001" e "Resolução CMN nº 4.949/2021" sem alcançar a frase seguinte.

    O milhar já foi removido pelo chamador, então `8.742` no texto e `8742` no
    nome do arquivo são a mesma lei.
    """
    return re.search(rf"{_MARCADOR_NORMA}[^.\n]{{0,40}}?(?<!\d){re.escape(numero)}(?!\d)",
                     corpo_digitos, re.IGNORECASE) is not None


# Siglas que nomeiam A NORMA, não o órgão que a editou nem o sistema que ela criou.
# A distinção é julgamento, não derivação, e por isso a lista é explícita: medindo o
# vault, "token alfabético final do stem" pegava CDC e LGPD mas também SEGURANCA,
# CLIENTE e HISTORICO, enquanto qualquer regra que aceitasse BACEN fazia toda menção
# ao Banco Central arrastar duas circulares específicas (7 casos), e SUAS — o sistema —
# arrastava a NOB (21 casos). Referência a "CDC" É referência à Lei 8.078; referência
# a "BACEN" não é referência à Circular 3.978.
# Para acrescentar: só entra sigla que o leitor usaria NO LUGAR do número da norma.
_APELIDOS_DE_NORMA = {
    "CDC": "lei-8078",
    "ECA": "lei-8069",
    "LGPD": "lei-13709",
    "LOAS": "lei-8742",
    "LBI": "lei-13146",
    "PNAS": "pnas-",
    "PLD": "pld",
    "PRSA": "prsa-",
    "PRSAC": "prsac-",
}


def _corpo_tem_apelido(corpo: str, stem: str) -> bool:
    """O corpo cita a norma pelo apelido consagrado dela (CDC, LGPD, ECA…)."""
    return any(marca in stem.lower() and re.search(rf"\b{sigla}\b", corpo)
               for sigla, marca in _APELIDOS_DE_NORMA.items())


def leis_relacionadas(corpo: str, leis_dir: Path | None, fm: dict | None = None) -> list[str]:
    """As leis a subir no notebook — declaradas, ou sugeridas pela heurística.

    `fontes_notebook:` no frontmatter é a DECISÃO: quando existe, manda, e a
    heurística nem roda. Sem ele, a heurística sugere — e quem chama deve ecoar o
    que ela escolheu, porque adivinhação silenciosa foi o que pôs leis não
    declaradas em ~75 aprofundamentos do vault.
    """
    # Tolera as duas grafias do frontmatter: `a.pdf, b.pdf` e a lista YAML inline
    # `[a.pdf, b.pdf]`. A `concurso-publica` lê este MESMO campo com `lista_yaml`,
    # que aceita ambas — divergir aqui faria o nome vir com colchete colado,
    # nunca casar com arquivo em disco e virar "fonte faltando" sem motivo
    # aparente. Mesmo campo, dois leitores: têm de ler igual.
    bruto = str((fm or {}).get("fontes_notebook") or "").strip()
    if bruto.startswith("[") and bruto.endswith("]"):
        bruto = bruto[1:-1]
    declaradas = [x.strip().strip('"').strip("'") for x in bruto.split(",") if x.strip()]
    if declaradas:
        return declaradas
    if not leis_dir or not leis_dir.exists():
        return []
    # o corpo sem separador de milhar: "Lei nº 8.742/1993" -> "...8742/1993..."
    corpo_digitos = re.sub(r"(?<=\d)[.\s](?=\d)", "", corpo)
    # Um container por norma: `.md` e `.pdf` do mesmo arquivo são o MESMO texto,
    # não duas fontes. O `.md` vence — é texto puro, menor, e o modelo ingere
    # melhor. Medido: 9 pacotes do vault subiam a norma duas vezes, e um deles
    # mandava 9 fontes que eram a nota + 4 leis × 2 containers.
    por_stem: dict[str, Path] = {}
    for arq in sorted(list(leis_dir.glob("*.md")) + list(leis_dir.glob("*.pdf"))):
        if not (any(_corpo_tem_numero(corpo_digitos, n) for n in _numeros_de_norma(arq.stem))
                or _corpo_tem_apelido(corpo, arq.stem)):
            continue
        atual = por_stem.get(arq.stem)
        if atual is None or (atual.suffix == ".pdf" and arq.suffix == ".md"):
            por_stem[arq.stem] = arq
    return [p.name for p in por_stem.values()]


def clausula_fonte(nota: str) -> str:
    """A âncora de TODO prompt é a nota curada do vault — nunca o livro.

    Subir o livro (ou o recorte dele) é **opcional**: `montar_lista_fontes` o marca
    como *(Referência)*. Prompt que nomeasse a obra mandava o modelo consultar uma
    fonte que pode não estar no notebook — o prompt e a instrução de fontes se
    contradiziam. Aqui só entra o nome do `.md` do aprofundamento, que é sempre o
    item 1 da lista de fontes e, por isso, sempre está no notebook.

    Se um prompt novo precisar citar material, cite POR AQUI. Há teste que varre
    todos os blocos de prompt gerados e falha se algum nomear PDF, página ou obra.
    """
    return f'Baseie-se na nota "{nota}" deste notebook.'


# --------------------------------------------------------------------------- #
# Um prompt por recurso, nos dois níveis
# --------------------------------------------------------------------------- #
# `padrao` pede REVISÃO (o que mais cai, direto ao ponto); `detalhado` pede
# tratamento EXAUSTIVO (casos especiais, exceções, exemplos resolvidos,
# divergências). Antes só o áudio variava: um aprofundamento detalhado saía com
# mapa mental, vídeo e relatório de revisão.
#
# Três limites valem para todos, e há teste para cada um:
#   - a âncora é `clausula_fonte(nota)` — nunca o livro, a página ou a obra;
#   - o prompt cabe no campo "Customize" do Estúdio (550 caracteres no pior caso
#     real de título e de nome de nota);
#   - todo recurso da tabela tem prompt aqui, e nada aqui fica fora da tabela.
def montar_prompt_audio(assunto: str, nivel: str = "padrao", nota: str = "") -> str:
    fonte = f" {clausula_fonte(nota)}" if nota else ""
    if nivel == "detalhado":
        return (
            f"Faça um episódio APROFUNDADO sobre {assunto} para concurso público."
            f"{fonte} Trate os casos especiais e as exceções, não só a regra "
            f"geral. Traga exemplos resolvidos comentando o raciocínio e mencione "
            f"as divergências entre autores quando existirem. Público: candidato "
            f"que já domina o básico e quer fechar o assunto."
        )
    return (
        f"Foque em {assunto} para um concurso público.{fonte} Explique as regras "
        f"principais de forma didática, com exemplos práticos, e destaque as "
        f"pegadinhas e os erros mais comuns que as bancas exploram. Priorize o que "
        f"mais cai em prova objetiva. Tom de aula de revisão para quem já estudou o "
        f"básico: direto ao ponto, sem enrolação."
    )


def montar_prompt_video(assunto: str, nivel: str = "padrao", nota: str = "") -> str:
    fonte = f" {clausula_fonte(nota)}" if nota else ""
    if nivel == "detalhado":
        return (
            f"Faça uma videoaula COMPLETA sobre {assunto} para concurso público."
            f"{fonte} Percorra o assunto inteiro: regra geral, casos especiais e "
            f"exceções. Resolva um exemplo de cada caso, passo a passo, e mostre "
            f"onde a banca costuma inverter a regra. Público: candidato que já "
            f"domina o básico e quer esgotar o assunto."
        )
    return (
        f"Faça uma videoaula de revisão sobre {assunto} para quem estuda para "
        f"concurso.{fonte} Enfatize as regras que mais caem e mostre 2 ou 3 exemplos "
        f"resolvidos passo a passo. Dedique um trecho às pegadinhas clássicas de "
        f"banca. Público: candidato que já viu o básico e quer fixar e evitar erros."
    )


def montar_prompt_mapa_mental(assunto: str, nivel: str = "padrao", nota: str = "") -> str:
    # aqui a cláusula vai na FRENTE: a frase de abertura termina em dois-pontos que
    # introduzem a lista de ramos, e encaixar no meio partiria a enumeração
    fonte = f"{clausula_fonte(nota)} " if nota else ""
    if nivel == "detalhado":
        return (
            f"{fonte}Construa o mapa mental COMPLETO de {assunto} com estes ramos "
            f"centrais: (1) CONCEITO; (2) REGRAS gerais; (3) CASOS ESPECIAIS e "
            f"exceções, um nó por caso; (4) EXEMPLOS resolvidos; (5) PEGADINHAS de "
            f"prova; (6) DIVERGÊNCIAS entre autores; (7) CONEXÕES com outros "
            f"assuntos. Não deixe de fora nenhum subtópico da nota. Rótulos curtos."
        )
    return (
        f"{fonte}Construa o mapa mental de {assunto} com estes ramos centrais: "
        f"(1) CONCEITO/definição; (2) REGRAS gerais; (3) CASOS ESPECIAIS e exceções; "
        f"(4) PEGADINHAS de prova; (5) CONEXÕES com outros assuntos. "
        f"Sob cada ramo, agrupe os subtópicos como nós-filhos, do mais cobrado ao "
        f"menos. Priorize o que cai em concurso e mantenha os rótulos curtos."
    )


def montar_prompt_cartoes(assunto: str, nivel: str = "padrao", nota: str = "") -> str:
    fonte = f" {clausula_fonte(nota)}" if nota else ""
    if nivel == "detalhado":
        return (
            f"Crie cartões de estudo que ESGOTEM {assunto} para concurso público."
            f"{fonte} Um conceito por cartão: frente com pergunta direta, verso com "
            f"a resposta curta e o porquê. Além das regras gerais, faça um cartão "
            f"para cada caso especial, cada exceção e cada divergência entre autores "
            f"que a nota registra. Não crie cartão sobre o que a nota não traz."
        )
    return (
        f"Crie cartões de estudo de {assunto} para revisão de concurso público."
        f"{fonte} Um conceito por cartão: frente com pergunta direta, verso com "
        f"resposta curta. Cubra as regras que mais caem e as pegadinhas clássicas "
        f"de banca. Não repita cartão nem crie cartão sobre o que a nota não traz."
    )


def montar_prompt_teste(assunto: str, nivel: str = "padrao", nota: str = "") -> str:
    fonte = f" {clausula_fonte(nota)}" if nota else ""
    if nivel == "detalhado":
        return (
            f"Monte um teste EXIGENTE sobre {assunto}, no estilo de prova objetiva "
            f"de concurso.{fonte} Cobre os casos especiais e as exceções, não só a "
            f"regra geral, com alternativas erradas que diferem da certa por um "
            f"detalhe. No gabarito, explique por que a certa está certa e por que "
            f"cada errada está errada."
        )
    return (
        f"Monte um teste de revisão sobre {assunto}, no estilo de prova objetiva de "
        f"concurso.{fonte} Questões de múltipla escolha sobre as regras que mais "
        f"caem, com alternativas erradas plausíveis, construídas sobre as pegadinhas "
        f"clássicas de banca. Explique o gabarito de cada questão em uma frase."
    )


def montar_prompt_relatorio(assunto: str, nivel: str = "padrao", nota: str = "") -> str:
    fonte = f" {clausula_fonte(nota)}" if nota else ""
    if nivel == "detalhado":
        return (
            f"Gere um guia de estudos COMPLETO de {assunto} para concurso.{fonte} "
            f"Estrutura: 1) Regras, da geral às exceções; 2) Quadro de casos "
            f"especiais; 3) Exemplos resolvidos com o raciocínio; 4) Pegadinhas de "
            f"banca, com exemplo de cada; 5) Divergências entre autores, se a nota "
            f"registrar; 6) Questões para treinar, com gabarito comentado."
        )
    return (
        f"Gere um guia de estudos de {assunto} para concurso.{fonte} Use esta "
        f"estrutura: 1) Resumo das regras essenciais; 2) Quadro de casos "
        f"(obrigatório/proibido/facultativo, quando aplicável); 3) Lista de "
        f"pegadinhas com exemplo de cada; 4) 5 dicas rápidas de memorização. Seja "
        f"objetivo e use exemplos curtos."
    )


# Recurso -> quem escreve o prompt dele. As chaves são as de `RECURSOS`: recurso
# novo na tabela sem função aqui derruba o gerador na importação, não na 92ª pasta.
PROMPTS = {
    "audio": montar_prompt_audio,
    "video": montar_prompt_video,
    "mapa_mental": montar_prompt_mapa_mental,
    "cartoes": montar_prompt_cartoes,
    "teste": montar_prompt_teste,
    "relatorio": montar_prompt_relatorio,
}
assert set(PROMPTS) == set(CHAVES), "recurso sem prompt, ou prompt sem recurso"

# Marcadores que o template de antes desta tabela usava. Um `--template` próprio,
# escrito contra eles, continua sendo preenchido.
MARCADORES_ANTIGOS = {"PROMPT_MINDMAP": "mapa_mental", "PROMPT_REPORT": "relatorio"}


def recursos_por_extenso() -> str:
    """"resumo em áudio, resumo em vídeo, … e relatório" — da tabela, na ordem dela."""
    nomes = [r.rotulo.lower() for r in RECURSOS]
    return ", ".join(nomes[:-1]) + " e " + nomes[-1]


def tabela_recursos() -> str:
    """A tabela da seção "Como registrar": recurso, `--recurso` e chave do link."""
    linhas = ["| Recurso | `--recurso` | Chave no frontmatter |", "|---|---|---|"]
    linhas += [f"| {r.icone} {r.rotulo} | `{r.chave}` | `{chave_link(r.chave)}` |"
               for r in RECURSOS]
    return "\n".join(linhas)


def montar_perguntas(assunto: str) -> str:
    qs = [
        f"Quais são as 5 regras mais importantes de {assunto} para concurso?",
        f"Quais as pegadinhas mais comuns de {assunto} em provas?",
        f"Me dê 10 exemplos comentados sobre {assunto}.",
        f"Qual a diferença entre os casos que mais confundem em {assunto}?",
    ]
    return "\n".join(f"- {q}" for q in qs)


def montar_lista_fontes(assunto_md: Path, leis: list[str], fm: dict) -> str:
    linhas = [f"1. **`{assunto_md.name}`** — o resumo curado deste assunto (fonte principal)."]
    # um item por fonte: num aprofundamento combinado o recorte de UMA delas não
    # representa o material, e listar só a primeira faria o usuário subir metade
    for loc in localizacoes(fm):
        linhas.append(f"{len(linhas) + 1}. *(Referência)* trecho do livro: {loc} — opcional, "
                      "suba o recorte dessas páginas se quiser mais profundidade.")
    n = len(linhas) + 1
    for lei in leis:
        linhas.append(f"{n}. **`{lei}`** — legislação relacionada (já baixada pela concurso-prep).")
        n += 1
    return "\n".join(linhas)


# chaves do pacote que o gerador NÃO sabe reconstruir: são escritas por fora, à mão
# pelo usuário, pelo `registrar_recurso.py` ou pela automação. `notebooklm_url`,
# `notebooklm_status` e os links dos recursos têm lugar fixo no template; qualquer
# outra `notebooklm_*` é reemitida no bloco EXTRA.
CAMPOS_FIXOS_NB = ("notebooklm_url", "notebooklm_status") + CHAVES_LINK
# `[ \t]*`, e não `\s*`: com MULTILINE o `\s*` atravessa a quebra de linha, e uma
# chave de valor vazio SEM aspas (`notebooklm_link_audio:`) herdava a linha seguinte
# inteira como valor — e a chave seguinte deixava de existir. Com seis chaves de
# link em sequência, apagar um link à mão passaria o do vizinho para o lugar dele.
CHAVE_NB = re.compile(r"^(notebooklm_[a-z0-9_]+):[ \t]*(.*)$", re.MULTILINE)


def herdar_campos(destino: Path) -> dict:
    """Lê do pack existente tudo que o gerador não sabe reconstruir.

    Devolve `{"url":…, "status":…, "links": {recurso: link}, "extras": {chave:
    valor}}`. O corpo do pacote é 100% derivável do assunto — fontes, prompts,
    roteiro, perguntas —, mas o bloco `notebooklm_*` não: ele é escrito por FORA,
    pelo usuário que cola o link ou pela automação que registra o notebook criado.
    Sem herdar, a regeneração manda tudo para o `.bak.md` e o site perde os botões
    "Abrir" sem erro nenhum.

    O `status` volta como estava gravado — inclusive os valores antigos (`completo`,
    `parcial`): traduzi-los é trabalho da migração, não de uma regeneração.

    Herda por PREFIXO, não por lista: campo novo que a automação passe a gravar
    sobrevive sozinho, sem precisar lembrar de vir aqui. Foi justamente esquecer de
    estender esta função que apagaria `notebooklm_id` na primeira regeração.
    """
    if not destino.exists():
        return campos_do_texto("")
    try:
        txt = destino.read_text(encoding="utf-8")
    except OSError:
        return campos_do_texto("")
    return campos_do_texto(txt)


def campos_do_texto(txt: str) -> dict:
    """O bloco `notebooklm_*` de um pacote já lido, no formato de `herdar_campos`.

    Separado para quem precisa conferir um pacote que ainda não está no disco: a
    migração compara o que o pacote tinha com o que o regenerado teria, antes de
    gravar, e recusa a troca se algum campo se perdesse no caminho.
    """
    vazio = {"url": "", "status": "nao-criado", "links": {}, "extras": {}}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", txt, re.DOTALL)
    if not m:
        return vazio

    achados = {}
    for chave, bruto in CHAVE_NB.findall(m.group(1)):
        valor = bruto.strip().strip('"').strip("'")
        if valor.lower() in ("", "null", "~"):
            continue
        achados[chave] = valor

    return {
        "url": achados.get("notebooklm_url", ""),
        "status": achados.get("notebooklm_status", "nao-criado"),
        "links": {c: achados[chave_link(c)] for c in CHAVES if chave_link(c) in achados},
        "extras": {k: v for k, v in achados.items() if k not in CAMPOS_FIXOS_NB},
    }


def sobrepor_campos(herdado: dict, campos: dict) -> dict:
    """O herdado com as chaves `notebooklm_*` de `campos` gravadas por cima.

    É por onde um script grava no pacote um campo que o gerador não deriva (o
    estado traduzido, `notebooklm_midias_migradas`) SEM editar o arquivo por fora:
    o valor entra como se tivesse sido herdado, e sai no lugar que o template lhe
    dá. Editar o pacote depois de gerado poria a chave noutra posição, e a
    regeneração seguinte a mudaria de lugar — pacote reescrito, e mais um backup,
    sem nada ter mudado.

    Valor vazio tira a chave (o estado vazio volta a `nao-criado`). Chave fora do
    prefixo `notebooklm_` é erro de quem chama: o resto do pacote sai do assunto.
    """
    out = {"url": herdado["url"], "status": herdado["status"],
           "links": dict(herdado["links"]), "extras": dict(herdado["extras"])}
    links_por_chave = {chave_link(c): c for c in CHAVES}
    for chave, valor in campos.items():
        if not chave.startswith("notebooklm_"):
            raise ValueError(f"só campos `notebooklm_*` podem ser sobrepostos: {chave!r}")
        valor = str(valor or "").strip()
        if chave == "notebooklm_url":
            out["url"] = valor
        elif chave == "notebooklm_status":
            out["status"] = valor or "nao-criado"
        else:
            alvo, nome = ((out["links"], links_por_chave[chave])
                          if chave in links_por_chave else (out["extras"], chave))
            if valor:
                alvo[nome] = valor
            else:
                alvo.pop(nome, None)
    return out


def bloco_links_nb(links: dict) -> str:
    """As chaves de link dos recursos, TODAS, na ordem da tabela.

    Vazia entre aspas até haver link: a chave existir no lugar de sempre é o que
    deixa colar o endereço à mão sem adivinhar o nome dela.
    """
    return "\n".join(f'{chave_link(c)}: "{links.get(c, "")}"' for c in CHAVES)


def bloco_extras_nb(extras: dict) -> str:
    """As chaves `notebooklm_*` herdadas que não têm lugar fixo no template."""
    return "\n".join(f'{k}: "{v}"' for k, v in sorted(extras.items()))


# --------------------------------------------------------------------------- #
# O que o usuário faz NO CORPO do pacote e a regeneração tem de devolver
# --------------------------------------------------------------------------- #
_TAREFA = re.compile(r"^(\s*[-*+]\s+)\[(.)\]\s+(.*?)\s*$")


def _chave_da_tarefa(texto: str) -> str:
    """O texto da tarefa sem o que o Obsidian Tasks acrescenta ao marcá-la.

    Marcar pela interface do plugin grava `✅ 2026-11-02` no fim da linha; comparar
    o texto cru faria a tarefa marcada nunca casar com a do template.
    """
    return TASKS_MARCADOR.split(texto, maxsplit=1)[0].strip()


def herdar_marcacoes(antigo: str, novo: str) -> tuple[str, int, list[str]]:
    """Devolve ao pacote regenerado as caixas que o usuário já marcou.

    O bloco `notebooklm_*` do frontmatter já era herdado (`herdar_campos`); o
    `## ✅ Checklist` do corpo não. Como o corpo sai inteiro do template, toda
    regeneração devolvia as seis caixas a `- [ ]` — e pior: uma caixa marcada
    bastava para o pacote contar como "mudou", então rodar o gerador sem ter
    mudado NADA no assunto já reescrevia o pacote e zerava o checklist.

    Casa a tarefa pelo TEXTO (sem os marcadores do Obsidian Tasks) e, quando casa,
    repõe a linha antiga inteira — o `[x]` e a data de conclusão que o plugin
    gravou. Tarefa marcada que não existe mais no pacote novo (o template mudou o
    texto, ou a linha era do usuário) NÃO é reposta: volta na lista de retorno,
    para o relatório dizer que ela ficou só no backup.

    Devolve (texto novo, nº de marcações repostas, tarefas marcadas sem par).
    """
    marcadas: dict[str, list[str]] = {}
    for linha in antigo.split("\n"):
        m = _TAREFA.match(linha)
        if m and m.group(2) != " ":
            marcadas.setdefault(_chave_da_tarefa(m.group(3)), []).append(linha)
    if not marcadas:
        return novo, 0, []
    linhas, repostas = novo.split("\n"), 0
    for i, linha in enumerate(linhas):
        m = _TAREFA.match(linha)
        if not m or m.group(2) != " ":
            continue
        fila = marcadas.get(_chave_da_tarefa(m.group(3)))
        if fila:
            linhas[i] = fila.pop(0)
            repostas += 1
    sem_par = [l.strip() for fila in marcadas.values() for l in fila]
    return "\n".join(linhas), repostas, sem_par


def guardar_pacote(destino: Path) -> tuple[Path, Path | None]:
    """Backup do pacote antes de regenerar. Devolve (o recente, a geração que desceu).

    `_fonte-notebooklm.bak.md` continua sendo o backup MAIS RECENTE, com o nome de
    sempre: é por esse nome exato que `renomear_aprof.ACOMPANHAM` o leva junto numa
    renomeação, que `ampliar_aprofundamento.py` o deixa de fora de uma derivação e
    que o `fix_notebooklm_packs.py` e o `SKILL.md` mandam o usuário procurar o link
    perdido. Mudar o nome quebraria todos eles sem erro nenhum.

    O que mudou é o que acontece com o `.bak.md` que JÁ estava lá: era sobrescrito,
    então a segunda regeneração destruía a única cópia do pacote original. Agora
    ele desce para o primeiro nome livre — `_fonte-notebooklm.md.bak`,
    `.md.2.bak`… —, terminado em `.bak` e não em `.md`, para não aparecer no
    Obsidian nem entrar no `glob("*.md")` de ninguém. Ordem cronológica:
    `.md.bak` (a mais antiga), `.md.2.bak`, …, `.bak.md` (a imediatamente anterior).
    """
    recente, desceu = planejar_backup(destino)
    if desceu:
        recente.replace(desceu)
    shutil.copy2(destino, recente)
    return recente, desceu


def planejar_backup(destino: Path) -> tuple[Path, Path | None]:
    """Os nomes que `guardar_pacote` usaria, sem escrever: (o recente, o que desce).

    Separado para a simulação (`gerar_para_pasta(simular=True)`) poder dizer quais
    backups a regeneração criaria — quem recolhe backup depois precisa da lista
    antes de qualquer arquivo existir.
    """
    recente = destino.with_suffix(".bak.md")
    desceu = None
    if recente.exists() and recente.read_bytes() != destino.read_bytes():
        desceu = caminho_de_backup(destino)
    return recente, desceu


def preencher(tpl: str, ctx: dict) -> str:
    out = tpl
    for k, v in ctx.items():
        out = out.replace("{" + k + "}", str(v))
    return frontmatter_sem_linha_vazia(out)


def gerar_para_pasta(pasta: Path, subdir: Path, *, concurso: str = "", materia: str = "",
                     leis_dir: Path = None, tpl: str, campos: dict | None = None,
                     simular: bool = False) -> dict:
    """Gera/atualiza o `_fonte-notebooklm.md` de UMA pasta de aprofundamento.

    Extraída de `main()` para que quem mexe numa pasta só (ampliar_aprofundamento.py,
    depois de renomear) não regenere os pacotes de todos os irmãos, espalhando
    `.bak.md` alheios.

    `subdir` é a pasta do ASSUNTO — a comparação `pasta == subdir` é o que
    distingue o layout plano legado (sem sufixo no nome do notebook).

    `campos` são chaves `notebooklm_*` a gravar por cima do que foi herdado do
    pacote anterior (ver `sobrepor_campos`). `simular=True` não escreve nada — nem
    o pacote, nem backup — e devolve o mesmo relatório, com `texto` (o pacote que
    seria gravado) e os nomes de backup que seriam usados.

    Devolve {"estado": "gerado"|"inalterado"|"pulado", ...}; nunca levanta. Em
    "gerado" sobre pacote que já existia vêm também `backup` (o `.bak.md`),
    `backup_anterior` (a geração que desceu dele, se havia), e — quando o usuário
    tinha caixas marcadas — `marcacoes_preservadas` e `marcacoes_nao_reaplicadas`.
    """
    assunto_md = arquivo_principal(pasta)
    if assunto_md is None:
        return {"estado": "pulado", "motivo": "sem .md principal", "pasta": str(pasta)}
    fm = ler_frontmatter(assunto_md)
    if tem_placeholder(fm.get("_corpo", "")):
        return {"estado": "pulado", "motivo": "placeholder por preencher",
                "pasta": f"{subdir.name}/{pasta.name}"}

    assunto = fm.get("title", subdir.name)
    leis = leis_relacionadas(fm.get("_corpo", ""), leis_dir, fm=fm)
    base = assunto_md.stem          # nome único do aprofundamento
    nivel = (fm.get("nivel") or "padrao").strip()
    # a nota do vault é a âncora dos prompts; o livro NUNCA entra neles
    nota = assunto_md.name
    sufixo_nome = "" if pasta == subdir else f" — {fm.get('aprofundamento', pasta.name)}"
    ctx = {
        "ASSUNTO": assunto + sufixo_nome,
        "MATERIA": materia or fm.get("materia", ""),
        "CONCURSO": concurso or fm.get("concurso", ""),
        "TAG_ASSUNTO": subdir.name,
        "SLUG_ASSUNTO": base,
        "LISTA_FONTES": montar_lista_fontes(assunto_md, leis, fm),
        "PERGUNTAS_CHAT": montar_perguntas(assunto),
        "RECURSOS_POR_EXTENSO": recursos_por_extenso(),
        "TABELA_RECURSOS": tabela_recursos(),
    }
    # um título e um prompt por recurso, da tabela — nos dois níveis
    for r in RECURSOS:
        ctx[f"TITULO_{r.chave.upper()}"] = titulo_secao(r)
        ctx[f"PROMPT_{r.chave.upper()}"] = PROMPTS[r.chave](assunto, nivel, nota)
    for marcador, chave in MARCADORES_ANTIGOS.items():
        ctx[marcador] = ctx[f"PROMPT_{chave.upper()}"]
    destino = pasta / "_fonte-notebooklm.md"

    # Campos que o USUÁRIO preenche viajam do pack antigo para o novo. Sem isso, a
    # regeneração manda o link do notebook e os dos recursos para o `.bak.md`, e
    # os botões "Abrir" desaparecem do site sem erro nenhum — são a única
    # informação do pacote que não dá para regerar.
    herdado = herdar_campos(destino)
    if campos:
        herdado = sobrepor_campos(herdado, campos)
    ctx["NOTEBOOKLM_URL"] = herdado["url"]
    ctx["NOTEBOOKLM_STATUS"] = herdado["status"]
    ctx["NOTEBOOKLM_LINKS"] = bloco_links_nb(herdado["links"])
    extras = dict(herdado["extras"])
    if "{NOTEBOOKLM_LINKS}" not in tpl:
        # `--template` próprio, de antes dos links: sem o marcador não há lugar
        # fixo, e o link já registrado sumiria. Vai no bloco dos demais campos.
        extras.update({chave_link(c): v for c, v in herdado["links"].items()})
    ctx["NOTEBOOKLM_EXTRA"] = bloco_extras_nb(extras)

    novo = preencher(tpl, ctx)
    bak = desceu = None
    repostas, sem_par = 0, []
    # preservar trabalho do usuário: só sobrescreve com backup, e só se mudou
    if destino.exists():
        antigo = destino.read_text(encoding="utf-8")
        # as caixas marcadas voltam ANTES da comparação: sem isso, marcar uma
        # tarefa já fazia o pacote contar como alterado e ser reescrito
        novo, repostas, sem_par = herdar_marcacoes(antigo, novo)
        if antigo == novo:
            return {"estado": "inalterado", "arquivo": str(destino)}
        bak, desceu = planejar_backup(destino) if simular else guardar_pacote(destino)
    if not simular:
        destino.write_text(novo, encoding="utf-8")
    return {"estado": "gerado", "arquivo": str(destino),
            **({"backup": str(bak)} if bak else {}),
            **({"backup_anterior": str(desceu)} if desceu else {}),
            **({"marcacoes_preservadas": repostas} if repostas else {}),
            **({"marcacoes_nao_reaplicadas": sem_par} if sem_par else {}),
            **({"texto": novo} if simular else {})}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assuntos-dir", type=Path, required=True)
    ap.add_argument("--concurso", default="")
    ap.add_argument("--materia", default="")
    ap.add_argument("--leis-dir", type=Path, default=None)
    ap.add_argument("--template", type=Path,
                    default=Path(__file__).resolve().parents[1] / "assets/templates/fonte-notebooklm.md.tpl")
    args = ap.parse_args()

    tpl = args.template.read_text(encoding="utf-8")
    gerados, pulados, inalterados, backups = [], [], [], []
    anteriores, repostas, sem_par = [], 0, {}

    for subdir in sorted(args.assuntos_dir.iterdir()):
        if not subdir.is_dir():
            continue
        # um pacote POR APROFUNDAMENTO: fontes diferentes = notebooks diferentes
        for pasta in pastas_de_aprofundamento(subdir):
            r = gerar_para_pasta(pasta, subdir, concurso=args.concurso,
                                 materia=args.materia, leis_dir=args.leis_dir, tpl=tpl)
            if r["estado"] == "pulado":
                # "sem .md principal" não é pendência de preenchimento: a pasta
                # simplesmente não é um aprofundamento, e antes era ignorada calada
                if r.get("motivo") != "sem .md principal":
                    pulados.append(r["pasta"])
            elif r["estado"] == "inalterado":
                inalterados.append(r["arquivo"])
            else:
                gerados.append(r["arquivo"])
                if r.get("backup"):
                    backups.append(r["backup"])
                if r.get("backup_anterior"):
                    anteriores.append(r["backup_anterior"])
                repostas += r.get("marcacoes_preservadas", 0)
                if r.get("marcacoes_nao_reaplicadas"):
                    sem_par[r["arquivo"]] = r["marcacoes_nao_reaplicadas"]

    print(json.dumps({
        "gerados": len(gerados),
        "inalterados": len(inalterados),
        "backups": backups,
        # o `.bak.md` que já existia não é mais sobrescrito: desce para cá
        "backups_anteriores": anteriores,
        # caixas `- [x]` do checklist devolvidas ao pacote regenerado; as que não
        # acharam a tarefa no pacote novo ficaram só no backup, e têm de ser ditas
        "marcacoes_preservadas": repostas,
        "marcacoes_nao_reaplicadas": sem_par,
        "pulados_sem_preenchimento": pulados,
        "arquivos": gerados,
    }, indent=2, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
validar_assuntos.py — confere que os `.md` de assunto têm as seções do template.

Existe por um defeito silencioso: 16 assuntos de norma jurídica do vault foram
escritos com uma estrutura própria (`🧩 Estrutura da norma`, `📌 Artigos-chave`,
`⚠️ Pegadinhas Quadrix`, `🔗 Relacionados`) que **não existe em nenhum template
da skill**. O conteúdo ficou bom; o que sumiu foi a seção `📝 Para estudar
depois`, que é onde vivem 100% das tarefas de estudo do vault. Resultado: cinco
matérias inteiras apareciam no site sem tarefa nenhuma, sem erro em lugar nenhum.

O arcabouço sai de `build_subject_md.py` a partir do template; o resumo é escrito
por cima. Nada garantia que a escrita preservasse as seções — agora garante.

Uso:
    python validar_assuntos.py --materia-dir <.../03-APROFUNDAMENTO/{materia}>
    python validar_assuntos.py --concurso-dir <.../CONCURSOS/SEDES_2026>
    python validar_assuntos.py --concurso-dir <...> --corrigir   # acrescenta o que falta

O validador acusa duas coisas, e só uma delas tem conserto automático:

  - **seção obrigatória ausente** — `--corrigir` acrescenta (com backup `.md.bak`,
    `.md.2.bak`…), e só a que de fato falta;
  - **incoerência de frontmatter** (`fontes:` ou localizações que não batem com o id
    da pasta) — exige decisão humana. `--corrigir` a reporta como NÃO corrigida.

As duas chegavam juntas ao `--corrigir` numa lista só, e ele acrescentava a seção
de tarefas a TODO arquivo acusado, tivesse ou não a seção: os 13 aprofundamentos do
vault que só tinham localização faltando ganhariam uma segunda `📝 Para estudar
depois` a cada execução — e saída 0, dizendo que estava consertado.

Saída: 0 sem pendência · 1 enquanto sobrar alguma (com `--corrigir`, só o que ele
não sabe consertar) · 2 erro de uso ou nenhum aprofundamento encontrado.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aprofundamento_id as aid  # noqa: E402
import notebooklm_pack as nlp  # noqa: E402
from backup import guardar  # noqa: E402

# As seções que o site e o fluxo dependem de encontrar. Deliberadamente curta:
# cobrar o template inteiro engessaria a escrita, que varia entre livro e norma.
# Aqui está só o que QUEBRA alguma coisa quando falta.
OBRIGATORIAS = {
    "Para estudar depois": (
        "é onde vivem as tarefas de estudo; sem ela a matéria aparece no site "
        "sem tarefa nenhuma"),
}

def campo(md: Path, nome: str) -> str:
    txt = md.read_text(encoding="utf-8")
    m = re.search(rf'^{nome}:\s*"?(.+?)"?\s*$', txt, re.MULTILINE)
    return m.group(1).strip() if m else ""


def titulo_do(md: Path) -> str:
    t = campo(md, "title")
    if t:
        return t
    m = re.search(r"^#\s+(.+)$", md.read_text(encoding="utf-8"), re.MULTILINE)
    return m.group(1).strip() if m else md.stem


def cabecalhos(txt: str) -> str:
    """Os títulos de seção do texto, numa string só para busca por trecho.

    Do nível 2 para baixo: `### 📝 Para estudar depois` é a seção, escrita um nível
    abaixo — tratá-la como ausente faria o `--corrigir` criar a segunda.
    """
    return " · ".join(re.findall(r"^#{2,}\s+(.+)$", txt, re.MULTILINE))


def faltantes(md: Path) -> list[str]:
    achados = cabecalhos(md.read_text(encoding="utf-8"))
    return [nome for nome in OBRIGATORIAS if nome not in achados]


def _frontmatter(md: Path) -> dict:
    m = re.match(r"---\n(.*?)\n---\n", md.read_text(encoding="utf-8"), re.S)
    out = {}
    if m:
        for linha in m.group(1).split("\n"):
            if ":" in linha:
                k, v = linha.split(":", 1)
                out[k.strip()] = v.strip().strip('"')
    return out


def incoerencias(md: Path, pasta: Path) -> list[str]:
    """Avisos de frontmatter que não bate com a identidade da pasta.

    Duas conferências, ambas já implementadas na convenção — aqui elas
    finalmente são CHAMADAS. `conferir_localizacoes` existia desde a 0.4 e
    nenhum script a invocava; `conferir_fontes` nasceu porque o campo `fontes:`
    podia divergir do id sem que nada percebesse, e era dele que o site tirava a
    contagem exibida (selo inflado em 15 dos 29 assuntos multi-nível do vault).

    A comparação é de CONTAGEM, nunca de re-derivação do slug: `slug_fonte` sobre
    "Lei Federal nº 11.340/2006 (Lei Maria da Penha)" devolve `penha`, não
    `lei-11340`, e re-derivar acusaria 8 falsos positivos entre os 55 slugs.
    """
    fm = _frontmatter(md)
    avisos = aid.conferir_fontes(fm, pasta.name)
    # Localização só se cobra de quem se declara de LIVRO. Norma e material
    # próprio não têm página: a fonte é a própria norma (`fonte_norma:`) ou o
    # texto escrito do zero. Cobrar de todos daria 42 falsos positivos nos 177
    # aprofundamentos do vault — e validador que grita onde não há defeito é
    # validador que se aprende a ignorar.
    if aid.localizacoes(fm):
        avisos += aid.conferir_localizacoes(fm, pasta.name)
    return avisos


def secao_de_tarefas(md: Path, slug_assunto: str) -> str:
    """O bloco a acrescentar, montado só com o que o arquivo já afirma.

    Nada de página inventada: a leitura sai do campo `fontes:` do frontmatter,
    que é o que o arquivo declara, e o link dos flashcards sai do arquivo que
    EXISTE ao lado. Um `[[flashcards-{slug}]]` genérico nasceria morto — o nome
    real carrega o identificador do aprofundamento (`flashcards-loas--padrao--
    lei-8742--SEDES_2026`), que é justamente a convenção que impede dois
    `crase.md` de colidirem.
    """
    titulo = titulo_do(md)
    fontes = campo(md, "fontes")
    itens = [f"Ler {fontes}" if fontes else "Ler o material deste assunto"]
    fc = sorted(md.parent.glob("flashcards-*.md"))
    if fc:
        itens.append(f"Revisar os flashcards deste assunto ([[{fc[0].stem}]])")
    itens.append(f"Resolver questões da banca sobre {titulo}")
    # Sem tarefa de "gerar podcast/mapa mental": era pendência de GERAÇÃO de
    # conteúdo contada como tarefa de estudo, e entrava na barra de progresso.
    # O que falta gerar no NotebookLM está no pacote, pelos links dos recursos.
    corpo = "\n".join(f"- [ ] {i}" for i in itens)
    return f"\n## 📝 Para estudar depois\n\n{corpo}\n"


# Quem sabe montar cada seção obrigatória. `--corrigir` só conserta o que tem
# construtor aqui; qualquer outra pendência é reportada como não corrigida.
CONSTRUTORES = {"Para estudar depois": secao_de_tarefas}


def inserir(md: Path, bloco: str) -> Path | None:
    """Acrescenta antes do rodapé de fonte-notebooklm, se houver; senão, no fim.

    Devolve o backup gravado, ou `None` quando não escreveu nada.

    Nunca reescreve o que já está no arquivo — o resumo é trabalho do usuário. E
    **só insere o que falta**: se a seção que o bloco traz já existe, não toca no
    arquivo nem cria backup. A conferência mora aqui, e não só em quem chama, porque
    foi o chamador que errou — passava para cá todo arquivo com QUALQUER pendência.

    O backup é `.md.bak`, **não** `.bak.md`: quem acha o arquivo principal do
    aprofundamento pega o primeiro `*.md` em ordem, e `…SEDES_2026.bak.md`
    ordena ANTES de `…SEDES_2026.md` — o backup viraria o aprofundamento. Com
    `.md.bak` o `glob("*.md")` nem o enxerga, e o site já o ignora por extensão.
    Havendo um `.md.bak` anterior, o nome é o próximo livre (`.md.2.bak`…).
    """
    txt = md.read_text(encoding="utf-8")
    do_bloco, do_arquivo = cabecalhos(bloco), cabecalhos(txt)
    if any(nome in do_bloco and nome in do_arquivo for nome in OBRIGATORIAS):
        return None
    marca = "\n---\n<!-- fonte-notebooklm:"
    if marca in txt:
        cabeca, _, cauda = txt.partition(marca)
        novo = cabeca.rstrip("\n") + "\n" + bloco + marca + cauda
    else:
        novo = txt.rstrip("\n") + "\n" + bloco
    bak = guardar(md)
    md.write_text(novo, encoding="utf-8")
    return bak


def varrer(raiz: Path) -> list[dict]:
    """Todo `.md` principal de aprofundamento sob `raiz`, com as pendências dele.

    `faltam` (seções ausentes) e `incoerencias` (frontmatter × id) vêm SEPARADAS:
    a primeira o `--corrigir` conserta, a segunda não. Somadas numa lista só é que
    viraram "tudo que está errado se resolve acrescentando a seção de tarefas".
    """
    achados = []
    for assuntos_dir in sorted(raiz.rglob("assuntos")):
        if not assuntos_dir.is_dir():
            continue
        for assunto_dir in sorted(p for p in assuntos_dir.iterdir() if p.is_dir()):
            for pasta in nlp.pastas_de_aprofundamento(assunto_dir):
                md = nlp.arquivo_principal(pasta)
                if md is None:
                    continue
                achados.append({"md": md, "assunto": assunto_dir.name,
                                "faltam": faltantes(md),
                                "incoerencias": incoerencias(md, pasta)})
    return achados


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--concurso-dir", type=Path)
    ap.add_argument("--materia-dir", type=Path)
    ap.add_argument("--corrigir", action="store_true",
                    help="acrescenta a seção obrigatória ausente, e só ela (backup "
                         ".md.bak, .md.2.bak…). Incoerência de frontmatter não tem "
                         "conserto automático: é reportada e mantém a saída 1")
    args = ap.parse_args()

    raiz = args.concurso_dir or args.materia_dir
    if not raiz or not raiz.is_dir():
        sys.stderr.write("ERRO: informe --concurso-dir ou --materia-dir\n")
        return 2

    achados = varrer(raiz)
    # Quem varre e não acha nada FALHA ALTO. Sair com sucesso sobre zero arquivos
    # é como o `fix_notebooklm_packs` que achava 0 dos 158 pacotes e passava.
    if not achados:
        sys.stderr.write(f"ERRO: nenhum aprofundamento encontrado em {raiz}\n")
        return 2

    pendentes = [a for a in achados if a["faltam"] or a["incoerencias"]]
    print(f"{len(achados)} aprofundamento(s) conferido(s) — "
          f"{len(pendentes)} com pendência.")
    if not pendentes:
        return 0

    corrigidos = sem_secao = nao_corrigidos = 0
    for a in pendentes:
        md, rotulo = a["md"], f"{a['assunto']}/{a['md'].parent.name}"
        for nome in a["faltam"]:
            print(f"  ✗ {rotulo}: falta a seção `{nome}`")
            construtor = CONSTRUTORES.get(nome)
            if not args.corrigir:
                sem_secao += 1
            elif construtor and (bak := inserir(md, construtor(md, a["assunto"]))):
                corrigidos += 1
                print(f"    ✓ seção acrescentada (backup em {bak.name})")
            else:
                nao_corrigidos += 1
                print("    ✗ NÃO corrigido: não há como montar esta seção sozinho")
        for inc in a["incoerencias"]:
            nao_corrigidos += 1
            print(f"  ✗ {rotulo}: {inc}")
            if args.corrigir:
                print("    ✗ NÃO corrigido: é incoerência de frontmatter, e escolher "
                      "qual lado está certo é decisão sua")

    if args.corrigir:
        # O que sobrou é o que este script não sabe consertar. Sair 0 aqui era
        # afirmar "consertado" sobre 13 arquivos em que nada foi consertado.
        print(f"\n{corrigidos} seção(ões) acrescentada(s); "
              f"{nao_corrigidos} pendência(s) NÃO corrigida(s).")
        return 1 if nao_corrigidos else 0

    if sem_secao:
        for nome, porque in OBRIGATORIAS.items():
            print(f"\n`{nome}` {porque}.")
        print("Rode de novo com --corrigir para acrescentar a seção ausente.")
    if nao_corrigidos:
        print("\nIncoerência de frontmatter não tem conserto automático: acerte o "
              "campo (ou complete a localização) à mão.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

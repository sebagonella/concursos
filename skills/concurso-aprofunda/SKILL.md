---
name: concurso-aprofunda
version: 0.22.0
description: Use quando o usuário já tem uma preparação de concurso montada no vault (pela skill concurso-prep) e quer APROFUNDAR uma matéria a partir de um material denso — tipicamente um livro de referência (PDF/EPUB) que está no vault. A skill localiza no livro cada assunto já mapeado daquela matéria (via sumário ou busca por densidade de termos), gera um arquivo .md por assunto no vault com resumo completo próprio + ponteiros de página + trechos-âncora curtos citados (Modelo 2, sem copiar a obra), e produz flashcards nativos (Obsidian + Anki). Prepara também o insumo para a Etapa NotebookLM (podcast, mapa mental), tratada separadamente. Suporta DOIS NÍVEIS de profundidade (padrao = resumo de revisão; detalhado = tratamento exaustivo com exemplos resolvidos e questões comentadas) e VÁRIOS APROFUNDAMENTOS por assunto (fontes diferentes convivem lado a lado). Triggers - "aprofundar português com o livro X", "pegar os assuntos do livro", "mapear o livro de referência", "gerar flashcards do assunto", "extrair assuntos do material para o vault", "aprofundar mais/mais detalhado esse assunto", "aprofundar com outro livro/outra fonte", "versão detalhada do assunto".
---

# concurso-aprofunda

Segunda etapa do fluxo de preparação. Consome a saída da `concurso-prep` (os assuntos já mapeados em `03-MAPAS-MATERIAS/`) e um **material denso** (livro de referência) para produzir estudo aprofundado por assunto.

## Pré-condições

1. Já existe uma pasta de concurso gerada pela `concurso-prep` (ex.: `SEDES_2026/`).
2. A matéria tem assuntos mapeados (lista de tópicos no mapa da matéria).
3. **Uma fonte densa OU nenhuma**:
   - com livro de referência no vault (PDF com texto, PDF escaneado, ou EPUB) → fluxo completo, com localização por página;
   - **sem fonte externa** (`--proprio`) → o conteúdo é escrito do zero, e as etapas de localização no livro não se aplicam.

## Aprofundamentos: fontes e níveis

Um assunto pode ter **vários aprofundamentos**. Cada um vive na sua própria pasta,
direto sob a pasta do assunto:

```
30_AREAS/CARREIRA/CONCURSOS/{ORGAO}_{ANO}[_PREVISTO]/{_COMUM|CARGO}/
└── 03-APROFUNDAMENTO/{slug-materia}/assuntos/{slug-assunto}/
    └── {nivel}--{fonte1}[+{fonte2}]/
        ├── {slug-assunto}--{nivel}--{fonte1}[+...]--{CONCURSO}.md
        ├── flashcards-{slug-assunto}--{nivel}--{fonte1}[+...]--{CONCURSO}.md / .csv
        ├── cards.json
        └── _fonte-notebooklm.md
```

**Princípio: cada componente existe porque diferencia alguma coisa.**

| Componente | Onde | Diferencia |
|---|---|---|
| `{nivel}` | pasta e arquivo | profundidade (`padrao` \| `detalhado`) |
| `{fonteN}` | pasta e arquivo | origem (autor do livro ou identificador da norma) |
| `{CONCURSO}` | **só no arquivo** | contexto — o mesmo livro serve a vários concursos |

O que **não** entra, por não diferenciar nada: contador de fontes (`2f` é derivável
contando os `+`) e índice posicional (`f1-`, `f2-` — a ordem já está na sequência).

Duas decisões que valem registrar:

- **O concurso vai só no nome do arquivo, e no fim.** A pasta já vive dentro do
  concurso, então o path resolve; mas o Obsidian resolve wikilink pelo **nome do
  arquivo**, e dois concursos com o mesmo livro gerariam homônimos. Vai no fim
  porque o discriminador que se procura é o assunto — concurso é desempate.
- **A fonte aparece mesmo quando há só uma.** Omiti-la obrigaria a **renomear** o
  aprofundamento existente quando surgisse uma segunda fonte, e renomear quebra
  wikilink e progresso do usuário.
- **A ordem das fontes é significativa e nunca canonicalizada.** `padrao--a+b` e
  `padrao--b+a` são pastas diferentes; ordenar alfabeticamente renomearia material
  que ninguém pediu para mexer (4 pastas do vault já não estão em ordem). A ordem
  espelha a cronologia: a fonte 1 é de onde o texto foi escrito, as seguintes
  completam. Por isso `ampliar_aprofundamento.py` acrescenta **no fim** por padrão,
  e trata conjunto igual em outra ordem como pendência.

Exemplos reais:

| Situação | Pasta |
|---|---|
| Livro único | `padrao--pestana` · `detalhado--pestana` |
| Duas fontes | `detalhado--pestana+abreu` |
| Norma única | `padrao--lei-8742` |
| Três normas | `padrao--leidf-7008+dec-42872+port-42` |

O slug da fonte é o **sobrenome de um autor** (livro) ou o **identificador da norma**:
`lei-8742`, `lc-105`, `leidf-6938`, `dec-7053`, `res-cmn-4893`, `res-conj-cnas-conanda-1`.
Alteração posterior da mesma norma **não** é fonte nova.

Quando o nome da fonte não permite deduzir autor/norma (obra com dois autores, arquivo
sem autor no nome), passe **`--fontes-slug`**. O script avisa quando a derivação sai
suspeita, em vez de gravar um path ruim no vault.

A convenção é implementada em `scripts/aprofundamento_id.py` — **fonte de verdade**,
com leitura retrocompatível dos formatos anteriores. A `concurso-publica` tem cópia
sincronizada; há teste que falha se divergirem.

### Níveis (`--nivel`)

| Nível | Resumo | Para quê |
|---|---|---|
| `padrao` (default) | ~350-500 palavras | revisão: regras principais, subtópicos, pegadinhas |
| `detalhado` | ~1200-2500 palavras | domínio: desenvolvimento completo, quadro de casos, exemplos resolvidos passo a passo, questões comentadas, divergências entre autores |

O nível escolhe o template (`assunto.md.tpl` ou `assunto-detalhado.md.tpl`) e vai
para o frontmatter, que a skill `concurso-publica` usa para montar o seletor no site.

### Onde cada fonte foi localizada

Num aprofundamento combinado, a fonte 1 fica em `localizacao_livro:` e as demais em
`localizacao_2:`, `localizacao_3:`, ... Chaves **numeradas** e não uma só com
separador porque os ponteiros reais contêm `;` dentro deles
(`"pp. 5 a 7 (arts. 1º a 4º); art. 7º VI na p. 1"`), e chave única seria ambígua.
A fonte 1 continua onde sempre esteve, para os arquivos de fonte única já existentes
seguirem válidos sem tocar em nada.

Para gerar já com N fontes, passe **um `--mapa` por fonte**, na mesma ordem de
`--fontes` (o `book_index.py` indexa um livro por execução, então N fontes já são N
execuções). Assunto que não for localizado numa das fontes é gravado como **"não
localizado"** — some seria falso negativo: o leitor não saberia se a fonte não cobre
o assunto ou se ninguém procurou.

### Ampliar um aprofundamento existente

Um aprofundamento já escrito pode receber uma fonte nova. Como a identidade **é** o
conjunto de fontes e o id **é** o path, isso é necessariamente uma renomeação —
`padrao--pestana` vira `padrao--pestana+rosenthal`. O script cuida de tudo que a
renomeação quebra: nome-base dos arquivos, wikilinks dos índices, o `notebooklm_url`
já colado, os links dos recursos e o pacote inteiro (e a mídia baixada do modelo
antigo, se ainda houver alguma na pasta).

```bash
# 1. indexar a fonte nova (uma execução por livro — o book_index indexa um por vez)
python scripts/book_index.py --livro <rosenthal.pdf> \
    --assuntos assuntos.json --out mapa-rosenthal.json

# 2. a matéria INTEIRA, todos os assuntos que tenham aquele id (dry-run é o padrão).
#    Em lote, o ponteiro vem do --mapa: ele resolve a página POR ASSUNTO.
python scripts/ampliar_aprofundamento.py \
    --assuntos-dir <.../lingua-portuguesa/assuntos> \
    --aprofundamento padrao--pestana \
    --fonte "Gramática para Concursos (Rosenthal)" \
    --mapa mapa-rosenthal.json

# 3. conferido o relatório (slugs derivados, movimentos, pendências), aplicar
... --aplicar

# UMA pasta só: aí --localizacao é o atalho, porque o ponteiro é um só
python scripts/ampliar_aprofundamento.py \
    --aprof-dir <.../assuntos/crase/padrao--pestana> \
    --fonte "Gramática para Concursos (Rosenthal)" \
    --localizacao "Rosenthal, Gramática para Concursos — págs. 413–432" --aplicar
```

Flags de segurança e de exceção: `--modo derivar` (copia em vez de mover) · `--posicao
inicio|<n>` (a fonte nova não entra no fim) · `--fonte-slug` (a derivação do slug não acerta)
· `--permitir-permutacao` (já existe o mesmo conjunto em outra ordem) ·
`--manter-status` (não rebaixar para `revisar`) · `--raiz-links` (escopo da reescrita
de wikilink; o padrão é a pasta `CONCURSOS`). `--copiar-midias` é aceita e **não tem
mais efeito** desde a 0.19.0 (avisa no JSON e no stderr): não há mídia a levar — o
recurso é um link, e o link é do notebook do aprofundamento de origem.

**Exit codes:** `0` tudo certo · `1` erro de uso ou **nenhum alvo encontrado** · `2` há
pendência ou conflito para conferir (o dry-run também sai 2 quando encontra pendência).

**Ampliar ou criar variante?**

> **Amplie** (`--modo ampliar`, o padrão) quando a fonte nova responde às **mesmas
> perguntas do edital** com evidência melhor ou mais completa — ela confirma,
> completa ou corrige o texto que já existe. O produto final é **um** material.
>
> **Crie variante** (execução nova, id próprio) quando a fonte nova responde a
> **perguntas diferentes**, ou quando a divergência entre as fontes **é o objeto de
> estudo**.
>
> **Derive** (`--modo derivar`) quando não souber: nasce a variante já semeada com o
> texto atual, as duas convivem, e apagar a que sobrar é barato. Mover é irreversível
> sem git; copiar não é.

Três desempates práticos: mesmo `topico_id` nas duas fontes → **ampliar**. Os recursos
já gerados no notebook continuam válidos para o conteúdo mesclado → **ampliar**; vai
mudar tanto que precisa refazer → **derivar**. Um `padrao` que ganharia +800 palavras → **não amplie**:
crie `detalhado--{f1}+{f2}` e preserve o `padrao--{f1}` como revisão rápida — nível e
fonte são eixos independentes.

> ⚠️ **A nota antiga continua dentro do notebook já criado.** `garantir_fontes()` da
> `concurso-notebooklm` sobe fonte pelo nome e **só adiciona**, nunca remove. Depois de
> ampliar, apague a nota antiga no NotebookLM antes de gerar os recursos de novo, ou o
> modelo verá duas versões do mesmo assunto. O script nomeia o arquivo na pendência e
> grava `notebooklm_fonte_obsoleta` no pacote. Os recursos que **já tinham link**
> foram gerados do texto antigo: saem listados em `notebooklm_midias_obsoletas` (e no
> JSON, em `recursos_com_link`) — gere de novo e troque o link com
> `registrar_recurso.py --forcar`. A obsolescência é deduzida dos **links**, não de
> arquivo na pasta.

### Migrar material antigo

```bash
# 1. conferir o que muda (padrão: dry-run, nada é escrito)
python scripts/migrar_aprofundamentos.py --raiz <.../CONCURSOS> --dry-run

# 2. aplicar, com overrides para as fontes que a derivação não acerta
python scripts/migrar_aprofundamentos.py --raiz <.../CONCURSOS> \
    --overrides examples/overrides-fontes.json --aplicar
```

Move (não copia) os aprofundamentos dos formatos antigos para o padrão atual,
atualiza o frontmatter (`nivel`, `aprofundamento`, `fontes`) e **reescreve os
wikilinks** dos índices de matéria, que ficam fora de `assuntos/` e apontam para
o path completo — sem isso a migração deixa o vault cheio de link quebrado.

Nunca sobrescreve pasta de destino existente e recusa migrar quando o slug da
fonte sai suspeito, reportando pendência em vez de gravar um path ruim.
É opcional para leitura: o site lê os formatos antigos também.

### Migrar um vault da 0.18.0

Até a 0.18.0 a mídia do NotebookLM era **baixada** para a pasta do aprofundamento.
`migrar_recursos_notebooklm.py` leva um concurso inteiro para o recurso por link.
**Simula por padrão**, e o JSON da simulação é o mesmo que a aplicação emite:

```bash
# 1. simular: nada é escrito, nem no vault nem no backup
python scripts/migrar_recursos_notebooklm.py --concurso-dir <.../CONCURSOS/SEDES_2026> \
    --relatorio ~/migracao-sedes.json

# 2. conferido o JSON, aplicar
python scripts/migrar_recursos_notebooklm.py --concurso-dir <.../CONCURSOS/SEDES_2026> --aplicar
```

Nesta ordem: **regenera os pacotes** pelo gerador (os `notebooklm_*` são herdados) e,
no mesmo ato, marca `notebooklm_status: conferir` + `notebooklm_midias_migradas` onde
havia mídia e traduz `completo`/`parcial` para `criado` (há notebook) ou `nao-criado`;
**tira a mídia do vault** — copia para o `--backup-dir`, confere o SHA-256 e só então
apaga o original, com `manifesto.json`; **remove a tarefa "(Etapa NotebookLM)"** das
notas de assunto (só a linha exata dos templates antigos, e só desmarcada); e **recolhe
os `*.bak` / `*.bak.md`** da árvore do concurso para `backups-do-conteudo/`.

- **Nenhum link é inventado.** O pacote fica em `conferir` até cada recurso listado
  ganhar link com `registrar_recurso.py`; recurso que já tinha link não entra na lista.
- **Pasta com mídia e sem notebook registrado não é esvaziada** — o backup seria a
  única cópia. Sai em `sem_notebook` e a mídia fica; só `--incluir-sem-notebook` a migra.
- Mídia é reconhecida pelo **prefixo** do nome (`podcast-`, `video-`, `mapa-mental-`,
  `report-`…), não pela extensão: pega `podcast-x.m4a.bak` e nunca o
  `mapa-localizacao*.json`, a nota, o baralho ou o sidecar da automação.
- O backup fica **fora do vault** (padrão
  `~/.local/share/concursos/backup/<data>-recursos-notebooklm/<CONCURSO>/`); `--backup-dir`
  dentro do concurso ou do vault é recusado, e a falta de espaço é vista antes da
  primeira cópia.
- **Parou no meio** (cópia, hash)? Sai com 1 e diz onde em `parou_em`; nada do arquivo
  em que parou é apagado. Rodar de novo **com o mesmo `--backup-dir`** retoma sem
  duplicar — o padrão leva a data do dia, então no dia seguinte passe-o explícito.
- Leia no JSON antes de aplicar: `pacotes.pulados`, `sem_notebook`,
  `tarefas.nao_tocadas` (linha marcada ou com outro texto: listada, nunca mexida) e
  `wikilinks_pendentes` (links para a mídia que sai: listados, não reescritos).
- `--so-backups` faz só o último passo, e serve a qualquer concurso.

### Quando o edital sai: levar o aprofundamento para a versão oficial

A reconciliação (`reconciliar.py`, da `concurso-prep`) cria a versão oficial **ao lado**
da prevista e não renomeia nada: o `03-APROFUNDAMENTO/` fica na prevista. Levá-lo é
`transportar_aprofundamento.py`, por **cópia** (ADR de 2026-12-08). Antes, a tabela de
equivalência dos tópicos de cada cargo (`{CARGO}/10-ESTUDO/equivalencias.json`), gravada
pelo `continuidade.py` da `concurso-planeja` — o comando está no `SKILL.md` dela, seção
"Quando o edital sai", e no relatório do `reconciliar.py`. Sem a tabela, o transporte
recusa e diz o comando.

```bash
# simula por padrão; leia o JSON (copiados, pendências), depois --aplicar
python scripts/transportar_aprofundamento.py --concurso-dir <.../CONCURSOS/BB_2027>
```

- **Muda na cópia:** o concurso no nome dos arquivos, no `concurso:`, na tag do baralho e
  nos wikilinks para o que também foi copiado; o `topico_id` e o `topico:` de cada
  assunto, pela tabela (só par `certo`). O link por caminho para o que a oficial também
  tem no mesmo lugar (a lei baixada) passa a ser o dela; o que não diz o concurso e
  ficaria ambíguo com a prevista ganha a pasta do concurso.
- **Fica igual:** o pacote do NotebookLM, salvo o `concurso:` — ele descreve o notebook
  que já existe (`nome_notebook`, links, fontes e prompts com o nome de lá); o
  `cards.json`, o `.csv` do Anki e o `_notebooklm-estado.json`. O histórico de revisão
  do Spaced Repetition vai junto, dentro do baralho.
- **Não vai:** as aferições (`00-AFERICAO-*`), que mediram o material da prevista.
- **Vira pendência, sem cópia:** tópico com par só provável ou sem par, matéria que mudou
  de id, assunto sem `topico_id`, assunto que já existe na oficial (nunca sobrescrito).
  Decida o par no `continuidade.py --decisoes` e rode de novo: o que já foi copiado é
  pulado.
- **A prevista não muda:** com `--aplicar`, o script confere por hash que ela ficou byte
  a byte igual (`anterior_intacta`). No Obsidian, os flashcards aparecem duas vezes —
  o baralho da prevista fica congelado ao lado do novo.

## Escopo desta versão

Cobre a localização no livro, os `.md` de assunto em dois níveis, os flashcards
nativos (Obsidian + Anki) e o **pacote NotebookLM**, que a `concurso-publica`
publica como página com prompts copiáveis. A geração dos recursos acontece fora
daqui — à mão no NotebookLM, ou pela `concurso-notebooklm` — e **nada é baixado**: o
que volta para o vault é o link de cada recurso. Ver "Ponte NotebookLM".

## Parâmetros

| Parâmetro | Obrigatório | Default | Descrição |
|---|---|---|---|
| `livro` | **sim, exceto com `proprio`** | — | Caminho do livro no vault (PDF/EPUB) |
| `proprio` | não | false | **Aprofundamento sem fonte externa**: o conteúdo é escrito do zero, do conhecimento próprio. Dispensa `livro` e `fontes`, e a identidade vira `{nivel}--proprio`. Vale nos dois níveis |
| `materia` | sim | — | Matéria a aprofundar (ex.: "Língua Portuguesa") |
| `topico` | não | matéria inteira | **Aprofundar só UM tópico do edital**: número (`4`), slug ou trecho do título. Sem ele, a matéria inteira |
| `materia-id` | não | slug da matéria | Slug estável da matéria — o join com o mapa do edital |
| `topico-id` | **sim na prática** | derivado de `topico` | Slug do tópico gravado em cada assunto. Sem ele o assunto nasce órfão e o site não consegue agrupá-lo; o script avisa. Vindo do `assuntos_do_topico.py`, já vem pronto junto com o título legível |
| `concurso` | sim | — | Pasta do concurso (ex.: "SEDES_2026") |
| `nivel` | não | `padrao` | **`padrao`** = resumo de revisão (~350-500 palavras) · **`detalhado`** = tratamento exaustivo (~1200-2500 palavras, com desenvolvimento completo, quadro de casos, exemplos resolvidos, questões comentadas e divergências entre autores) |
| `fontes` | não | nome do livro | Nome(s) da(s) fonte(s), separados por vírgula. Define a identidade do aprofundamento junto com o nível. **Várias fontes numa mesma execução geram UM aprofundamento combinado**; execuções separadas geram aprofundamentos distintos do mesmo assunto. Ignorado com `proprio` |
| `fontes-slug` | não | derivado | Slugs das fontes, na mesma ordem de `fontes`. Sobrepõe a derivação automática (sobrenome do autor / identificador da norma). Use quando o nome da fonte não permite deduzir — obra com dois autores, arquivo sem autor no nome, documento sem número de norma |
| `mapa` | não | — | **Onde cada fonte foi localizada**, um `mapa-localizacao.json` por fonte, na MESMA ordem de `fontes`. Vale nas duas operações: gerando do zero (`build_subject_md.py --mapa`, repetível) e ampliando (`ampliar_aprofundamento.py --mapa`). **No modo em lote é o único caminho correto**, porque o ponteiro de página é POR ASSUNTO — ver `localizacao` |
| `ocr` | não | `auto` | `auto` (OCR só se o PDF for imagem), `forcar`, `nunca` |
| `so-encontrados` | não | false | Não gerar arcabouço para assuntos não localizados no livro |
| `flashcards` | não | true | Gerar flashcards nativos por assunto |
| `fonte-adicional` | não | — | **Ampliar um aprofundamento já escrito** com uma fonte nova. Renomeia `{nivel}--{a}` para `{nivel}--{a}+{b}` e leva junto flashcards, wikilinks, o `notebooklm_url` e os links dos recursos. Ver *Ampliar um aprofundamento existente* |
| `modo` | não | `ampliar` | Com `fonte-adicional`: **`ampliar`** move (o id antigo deixa de existir) · **`derivar`** copia (os dois convivem, o novo nasce semeado) |
| `posicao` | não | `fim` | Onde a fonte nova entra na ordem do id. `fim` mantém o prefixo estável e espelha a cronologia; a ordem nunca é canonicalizada |
| `localizacao` | não | — | Ponteiro de página da fonte nova (`localizacao_2:`), como texto. É o **atalho para UMA pasta só**: aplica o mesmo valor a todos os alvos, então **não use em lote** — num lote de 11 assuntos gravaria a página certa de um e errada de dez. Para lote, use `mapa`. Sem nenhum dos dois, a fonte entra sem localização e vira pendência explícita — nunca página inventada. `mapa` e `localizacao` juntos são erro de uso |

## Fluxo (9 etapas)

> **Com `topico` o fluxo estreita**: em vez de montar `assuntos.json` da matéria
> inteira na etapa 1, roda-se
> `scripts/assuntos_do_topico.py --concurso-dir <...> --materia-id <slug> --topico <N>`,
> que já devolve `{materia, materia_id, topico_id, topico, assuntos}` — a saída serve
> direto de entrada para a etapa 2 (`book_index.py --assuntos`) ou para a etapa 4
> (`build_subject_md.py --assuntos`). Use `--listar` para ver os tópicos disponíveis.
>
> É o modo recomendado para matéria grande: `conhecimentos-bancarios` tem 24 tópicos, e
> aprofundar tudo de uma vez é uma sessão que não termina.

> **Com `--proprio` o fluxo encurta**: as etapas 2, 2b, 3 e 3b (localização no
> livro, reaproveitamento, pendências, cobertura) **não se aplicam** — não há
> livro para localizar. Vai-se da etapa 1 direto para a 4, com `--assuntos` no
> lugar de `--mapa`. As etapas 5 a 8 valem iguais.

```
1. Ler os assuntos mapeados da matéria
   - Fonte: os mapas de matéria — .md PLANOS em {concurso}/{CARGO}/03-MAPAS-MATERIAS/
     ou em {concurso}/_COMUM/03-MAPAS-COMUNS/ (matérias comuns a vários cargos)
   - Montar assuntos.json = {materia, assuntos:[...]}
   - ANOTAR de qual tópico (`## N.`) cada assunto veio: é isso que vira
     --topico-id/--topico na etapa 4. A skill lê o mapa aqui, então ela SABE —
     e sem registrar, o assunto nasce sem vínculo com o plano do edital.

2. Localizar cada assunto no livro   [Subsistema A]   (pular com --proprio)
   - scripts/book_index.py --livro <livro> --assuntos assuntos.json --out mapa-localizacao.json
   - Detecta tipo (PDF-texto/escaneado/EPUB); usa sumário (TOC) ou densidade de termos
   - Saída: para cada assunto {paginas, confianca, metodo}
   - `--out` NÃO grava por cima de um mapa que já existe com outro conteúdo: o mapa
     é corrigido à mão depois de gerado (página conferida no livro, artigo→página
     de uma norma). Nesse caso sai com 3, o mapa recalculado vem no stdout com
     `gravacao.estado: "ja_existia"`, e a decisão é sua: outro `--out` (um mapa por
     tópico ou por fonte) ou `--forcar`, que grava com backup (`.bak`, `.2.bak`…).
     NÃO use `--forcar` por reflexo — ele troca a página conferida pelo palpite.

2b. Verificar REAPROVEITAMENTO entre concursos   [antes de gerar/preencher]
   - scripts/reuse_finder.py --vault-concursos <CONCURSOS/> --livro <livro> \
       --assuntos assuntos.json --concurso-atual <concurso>
   - Percorre os concursos já salvos no vault e verifica se cada assunto JÁ foi
     aprofundado com O MESMO LIVRO (mesmo assunto + mesmo livro = mesmo trabalho).
   - Para os assuntos "reaproveitaveis": copiar o .md (e flashcards) já preenchido
     do concurso de origem, validando as páginas (se divergirem muito, é outra
     edição — avisar e revalidar). Registrar no novo .md a origem do reaproveitamento.
   - Só os assuntos "sem_fonte" precisam ser preenchidos do zero.
   - Regra: só reaproveita material EFETIVAMENTE preenchido (status != nao-iniciado
     e sem placeholders pendentes). Nunca reaproveita arcabouço vazio.
   - Aprofundamento SEM `localizacao_livro` (norma, material próprio) não casa com
     livro nenhum: o script compara livros, e campo vazio não é "o mesmo livro".

3. Revisar pendências de localização
   - Assuntos "nao_encontrado" ou de confiança baixa vão para pendências
   - Apresentar ao usuário os que precisam de conferência manual (NÃO fingir precisão)

3b. Relatório de cobertura do livro   [opcional, recomendado]
   - scripts/book_coverage.py --mapa mapa-localizacao.json --out 00-COBERTURA-LIVRO.md
   - Lista as faixas de páginas do livro FORA do edital (o que dá para pular) e
     a % de cobertura. Útil para economizar tempo de estudo.

3c. Classificar os assuntos por PRIORIDADE (alta | media | base)
   - O Claude classifica cada assunto pelo peso na prova e pela dificuldade típica,
     considerando o perfil da banca. Grava em prioridades.json e passa ao builder:
     scripts/build_subject_md.py ... --prioridades prioridades.json
   - A prioridade vai para o frontmatter de cada assunto e é usada pela skill
     concurso-publica para agrupar os assuntos no site.

3d. Gerar "Como a {BANCA} cobra {MATÉRIA}"  [bússola da matéria]
   - Template: assets/templates/como-banca-cobra.md.tpl
   - Salvar como COMO-A-BANCA-COBRA-{MATERIA}.md na pasta da matéria.
   - O Claude preenche: estilo da banca nesta matéria, o que mais cai, formato das
     questões, armadilhas recorrentes e como isso muda o estudo. Use a análise de
     banca da concurso-prep (_COMUM/) como insumo, especializando-a PARA ESTA MATÉRIA.
   - Este documento é exibido no site (concurso-publica) antes da lista de assuntos.

4. Gerar o arcabouço .md por assunto   [Subsistema B]
   - COM livro:
     scripts/build_subject_md.py --mapa mapa-localizacao.json --out-dir <assuntos/> \
       --concurso <concurso> --fontes "<nome da fonte>" --nivel <padrao|detalhado> \
       --materia "<matéria>" --materia-id <slug> \
       --topico-id <slug-do-topico> --topico "<N. Título do tópico>" \
       [--prioridades prioridades.json]
   - SEM fonte externa:
     scripts/build_subject_md.py --assuntos assuntos.txt --proprio --out-dir <assuntos/> \
       --concurso <concurso> --nivel <padrao|detalhado> \
       --materia "<matéria>" --materia-id <slug> \
       --topico-id <slug-do-topico> --topico "<N. Título do tópico>"
     (`assuntos.txt` = um assunto por linha; identidade vira {nivel}--proprio)
   - SEMPRE passe --fontes e --nivel: eles definem a identidade do aprofundamento
     ({nivel}--{fonte}) e permitem que o mesmo assunto tenha várias versões.
     Com --proprio, --fontes é ignorado e a identidade é {nivel}--proprio.
   - SEMPRE passe --topico-id: é o que liga o assunto ao plano do edital e o que
     permite ao site agrupar por tópico. Sem ele o script avisa e o assunto fica
     num balde "ainda sem tópico". Vindo do assuntos_do_topico.py, ele já está no JSON.
   - NÃO sobrescreve arcabouço existente: assunto que já tem .md é PULADO e
     reportado em `ja_existiam`. É o .md que guarda o resumo escrito à mão.
     Regerar de propósito exige --forcar, que faz backup antes e o reporta em
     `backups`: .md.bak na primeira vez, .md.2.bak na seguinte — backup nunca apaga
     backup, então o .md.bak é sempre a cópia mais antiga (a original).
   - Se o usuário não disser o nível, pergunte OU use `padrao` e avise que existe
     o `detalhado`. Se ele pedir "mais completo/aprofundado/detalhado", use `detalhado`.
   - Cria assuntos/{assunto}/{nivel}--{fonte}/{assunto}--{nivel}--{fonte}--{CONCURSO}.md
   - Se o nome da fonte não deixa deduzir autor/norma, passe --fontes-slug
     (ex.: --fontes-slug "kotler"); o script avisa quando o slug sai suspeito.

5. PREENCHER o conteúdo de cada assunto  [tarefa do AGENTE — Modelo 2]
   O conjunto de seções DEPENDE DO NÍVEL escolhido na etapa 4.

   NÍVEL `padrao` (template assunto.md.tpl) — resumo de revisão:
   - RESUMO_COMPLETO: resumo próprio e completo do assunto (redigido do zero,
     didático, cobrindo o que o concurso exige). NÃO copiar o texto do livro.
   - RELEVANCIA_CONCURSO: por que cai na prova, peso, ligação com a banca
   - SUBTOPICOS: desmembramento do assunto
   - CITACOES: 1–3 trechos CURTOS do livro (definição-chave, uma regra), entre
     aspas, com a página. Trechos curtos apenas — nunca parágrafos inteiros.
   - PEGADINHAS: erros clássicos e pontos de atenção da banca
   - RELACIONADOS / NORMA: conexões com outros assuntos e legislação
   NÍVEL `detalhado` (template assunto-detalhado.md.tpl) — além das seções acima:
   - VISAO_GERAL: mapa do assunto em poucas linhas, situando as partes
   - DESENVOLVIMENTO: tratamento completo, cada regra COM SUA JUSTIFICATIVA
     (não só o enunciado); é a seção mais longa do documento
   - QUADRO_CASOS: tabela de casos (obrigatório/proibido/facultativo, quando
     aplicável) ou quadro comparativo equivalente para o assunto
   - EXEMPLOS_RESOLVIDOS: 3 a 5 exemplos trabalhados PASSO A PASSO, mostrando o
     raciocínio, não só a resposta
   - QUESTOES_COMENTADAS: questões no estilo da banca, com o comentário de por que
     cada alternativa está certa ou errada
   - DIVERGENCIAS: onde os autores/gramáticos discordam e o que a banca costuma
     adotar (deixar vazio se não houver divergência relevante)

   > Regra de direitos autorais: o resumo é original; do livro entram só
   > localização (páginas) e trechos curtos citados. Não reproduzir a obra.
   > Isso vale IGUALMENTE no nível detalhado — mais profundidade significa mais
   > análise própria, NUNCA mais transcrição da obra.

   COM `--proprio` (templates assunto-proprio*.md.tpl):
   - Não há `CITACOES` nem `⚓ Trechos-âncora`: sem obra, não há o que citar.
   - Entra `ONDE_CONFERIR`: a norma, o dispositivo ou o enunciado oficial que
     permite ao estudante checar o que está escrito.

   > Regra de honestidade sem fonte: **não inventar número de lei, artigo,
   > súmula ou jurisprudência**. Sem livro para ancorar, a única defesa contra
   > erro é a citação verificável — e o que não for seguro vira pendência
   > explícita, nunca vai para o texto. É o mesmo princípio de "não inventar
   > página": material sem fonte não é licença para chutar, é obrigação de
   > escrever só o que se sustenta.

   > **As seções do template não são negociáveis.** Preencher é substituir os
   > marcadores do arcabouço, nunca reescrever o arquivo com uma estrutura
   > própria. Aconteceu com 25 assuntos de norma do vault: foram escritos com
   > `🧩 Estrutura da norma`, `📌 Artigos-chave`, `⚠️ Pegadinhas Quadrix` e
   > `🔗 Relacionados` — títulos que não existem em template nenhum — e no
   > caminho sumiu a `## 📝 Para estudar depois`, que é **onde vivem 100% das
   > tarefas de estudo do vault**. Cinco matérias inteiras passaram a aparecer
   > no site sem tarefa nenhuma, e nada avisou.

5c. VALIDAR as seções obrigatórias  [comando]
   - scripts/validar_assuntos.py --concurso-dir <.../CONCURSOS/{CONCURSO}>
   - Falha (saída 1) listando os assuntos com pendência, que são de duas
     naturezas: seção obrigatória ausente e incoerência de frontmatter (`fontes:`
     ou localizações que não batem com o id da pasta).
   - `--corrigir` conserta SÓ a primeira: acrescenta a seção ausente (e apenas se
     ela de fato falta) com backup `.md.bak` (`.md.2.bak`… se já houver um),
     montando as tarefas só com o que o arquivo já declara (o `fontes:` do
     frontmatter e o arquivo de flashcards que existe ao lado) — nada de página
     inventada nem de wikilink adivinhado. É idempotente.
   - Incoerência de frontmatter NÃO tem conserto automático: sai como
     "NÃO corrigido" e a saída continua 1 até alguém acertar o campo ou completar a
     localização. Saída 0 do `--corrigir` significa "não sobrou nada", nunca
     "rodei".
   - Varrer e não achar nada **falha alto**: sair com sucesso sobre zero arquivos
     é o defeito que fez o `fix_notebooklm_packs` achar 0 dos 158 pacotes.

5b. MESCLAR, quando o aprofundamento foi AMPLIADO  [tarefa do AGENTE]
   Só se aplica depois de `ampliar_aprofundamento.py`. Ampliar NÃO é reescrever do
   zero: o texto existente é a SEMENTE e se edita cirurgicamente. A contribuição da
   fonte nova cai em quatro baldes:

   - CONFIRMA  -> não escreve nada. No máximo acrescenta a segunda referência de
     página em `⚓ Trechos-âncora`.
   - COMPLETA  -> acrescenta o que faltava, no mesmo tom e nível de detalhe do que
     já está escrito. O que a fonte nova não acrescenta não vira texto novo:
     ampliar não é inflar.
   - CORRIGE   -> substitui o trecho errado E REGISTRA a correção no resumo final.
     O usuário pode ter estudado o texto errado; sumir com o erro em silêncio é
     pior que o erro.
   - DIVERGE   -> NÃO escolhe lado no corpo. Vai para `## 🔀 Divergências entre
     autores` ({DIVERGENCIAS} do template detalhado), nomeando cada fonte e o que a
     banca costuma adotar. No nível `padrao`, que não tem esse slot, vira uma linha
     em `⚠️ Pegadinhas` marcada como divergência de fonte — ou é o gatilho para
     subir para `detalhado`.

   Cada citação em `⚓ Trechos-âncora` passa a carregar FONTE e PÁGINA:
   `> "trecho curto" (Pestana, p. 412)`. Sem isso o leitor não sabe qual livro abrir.

   > Direitos autorais (Modelo 2) continuam valendo INTEGRALMENTE: da fonte nova
   > entram só localização e trechos curtos citados. Mais profundidade é mais
   > análise própria, NUNCA mais transcrição.

   FLASHCARDS: ACRESCENTAR, NUNCA REGENERAR. O plugin Spaced Repetition grava o
   histórico de revisão DENTRO do `.md` do baralho (comentário `<!--SR:…-->` abaixo
   de cada cartão): regerar o arquivo apaga o histórico. Produza o `cards.json` só
   com os cartões NOVOS (os que a fonte nova trouxe) e rode a etapa 6 com
   `--acrescentar` e o `--aprofundamento` NOVO — o script anexa ao fim os cartões
   cuja frente ainda não está no baralho e não muda um byte do resto. `--forcar`
   regenera (com backup) e perde o histórico: só com pedido explícito do usuário.

   Ao fim, `status: revisar` até o usuário conferir (o script já rebaixa).

6. Gerar flashcards nativos por assunto  [se flashcards=true]
   - O Claude produz cards.json (front/back/tag) a partir do conteúdo redigido
   - scripts/flashcards_gen.py --cards cards.json --out-dir <pasta-do-aprofundamento>
   - IMPORTANTE: a --out-dir é a pasta do APROFUNDAMENTO
     (assuntos/{assunto}/{nivel}--{fonte}/), não a do assunto.
   - Passe --aprofundamento <id> (ou --nome-base) E --concurso: sem eles os
     arquivos saem com o nome legado, o wikilink do .md não resolve e o baralho
     fica fora de `#flashcards/<concurso>/<materia>` (misturado a outros concursos).
   - Cartão simples (`?`) é o padrão. `--reverso` (`??`) dobra o baralho: só para
     pares e vocabulário. Não ponha linha em branco dentro de front/back — o script
     une os parágrafos e avisa.
   - Baralho já existe? O script NÃO regenera: reporta em `ja_existiam`. Para somar
     cartões, `--acrescentar`.
     Cada aprofundamento tem seus próprios flashcards, derivados da sua fonte.
   - No nível `detalhado`, gere mais cartões (cobrindo casos especiais e exceções)
   - Saída: flashcards-{slug}.md (Obsidian) + .csv (Anki)

7. Preparar a ponte NotebookLM  [Subsistema C — o pacote; a geração dos recursos é manual]
   - scripts/notebooklm_pack.py --assuntos-dir <assuntos/> --concurso <c> --materia <m> [--leis-dir <...>]
   - Gera um pacote POR APROFUNDAMENTO: fontes diferentes merecem notebooks
     diferentes no NotebookLM (o material de origem não é o mesmo).
   - Gera _fonte-notebooklm.md: nome do notebook, fontes a subir e SEIS prompts
     prontos, com o roteiro de cliques de cada um — resumo em áudio, mapa mental,
     resumo em vídeo, cartões de estudo, teste e relatório. Vale para os dois níveis,
     e os seis prompts mudam com o nível (`padrao` = revisão; `detalhado` =
     tratamento exaustivo). Cada prompt cabe em 550 caracteres e aponta para a nota
     do vault, nunca para o livro.
   - Nada é baixado. O frontmatter sai com seis chaves `notebooklm_link_<recurso>: ""`
     (audio, video, mapa_mental, cartoes, teste, relatorio), em lugar fixo: é o LINK
     do recurso que fica no vault, e é ele que o site mostra. A lista dos recursos
     mora num lugar só, `recursos_notebooklm.py`, de onde template, gerador e
     registrador derivam.
   - Registrar um recurso gerado:
       scripts/registrar_recurso.py --pasta <pasta do aprofundamento> \
           --recurso {audio|video|mapa_mental|cartoes|teste|relatorio} --link <url>
     Só aceita `https` em `notebook.google.com` ou `notebooklm.google.com`. Link
     diferente já registrado: pula, reporta no JSON e sai com 3; `--forcar` troca
     com backup; `--limpar` tira o link. O passo a passo está na última seção do
     próprio pacote ("Como registrar um recurso gerado").
   - `notebooklm_status` grava `nao-criado`, `criado`, `gerando` ou `conferir`. O
     registrador faz duas transições e só elas: `nao-criado` → `criado` no primeiro
     link, e `conferir` → `criado` quando todos os recursos de
     `notebooklm_midias_migradas` têm link. Quem lê tolera `completo` e `parcial`,
     de pacotes antigos.
   - UM notebook POR ASSUNTO (decisão de design: foco e qualidade; casa com reaproveitamento).
   - O frontmatter sai com notebooklm_url: "" para o usuário colar o link depois de
     criar o notebook — é o que faz o botão "Abrir no NotebookLM" aparecer no site.
   - Reexecutar é SEGURO: herdar_campos() traz do pack antigo TODO o bloco
     `notebooklm_*` — herança por PREFIXO, não por lista de campos. O corpo do pacote
     é 100% derivável do assunto, mas esse bloco é escrito por FORA: pelo usuário que
     cola o link, ou pela concurso-notebooklm que registra o notebook criado. Sem
     isso a URL digitada à mão iria para o .bak.md e o botão desapareceria do site
     sem erro nenhum — e cada campo novo da automação repetiria o mesmo sumiço.
   - Os links registrados também voltam, sem duplicar a chave — e regerar um
     pacote que só tem link novo não o reescreve.
   - O `## ✅ Checklist` saiu do pacote na 0.19.0 (junto com a seção "Arquivos
     gerados"): o que diz que um recurso existe é o link. Ao regerar um pacote
     ANTIGO que tinha caixa marcada, a marcação não tem para onde voltar — ela é
     listada em `marcacoes_nao_reaplicadas`, no JSON, e fica no backup.
   - Backup do pacote: `_fonte-notebooklm.bak.md` é sempre a versão IMEDIATAMENTE
     anterior. O que já estava nele não é mais sobrescrito: desce para
     `_fonte-notebooklm.md.bak`, `.md.2.bak`… (reportado em `backups_anteriores`).
   - Sem --leis-dir a seção de fontes lista só o .md do assunto; passe a pasta de
     leis-baixadas para as normas relacionadas entrarem como fonte sugerida.

8. Validar e resumir
   - Conferir que nenhum {PLACEHOLDER} sobrou nos .md preenchidos
   - Apresentar: assuntos localizados/gerados, pendências de conferência,
     flashcards gerados, e os pacotes NotebookLM prontos para executar
```

## Estrutura gerada

```
30_AREAS/CARREIRA/CONCURSOS/{ORGAO}_{ANO}[_PREVISTO]/{_COMUM|CARGO}/03-APROFUNDAMENTO/{materia-slug}/
├── 00-INDICE-{MATERIA}.md              # índice da matéria (ganha coluna "no livro")
├── 00-COBERTURA-LIVRO.md               # o que no livro está fora do edital
├── mapa-localizacao.json               # onde cada assunto está no livro
└── assuntos/
    ├── concordancia-verbal-e-nominal/
    │   └── padrao--pestana/
    │       ├── concordancia-verbal-e-nominal--padrao--pestana--SEDES_2026.md
    │       ├── flashcards-concordancia-verbal-e-nominal--padrao--pestana--SEDES_2026.md
    │       ├── flashcards-concordancia-verbal-e-nominal--padrao--pestana--SEDES_2026.csv
    │       ├── cards.json
    │       └── _fonte-notebooklm.md    # fontes + os 6 prompts + os links dos recursos
    └── emprego-do-acento-indicativo-de-crase/
        ├── padrao--pestana/          # dois aprofundamentos do mesmo assunto,
        └── detalhado--pestana/       # lado a lado
```

> Matéria comum a vários cargos (ex.: Português) fica em `_COMUM/`; matéria
> específica fica na pasta do cargo.

## Ponte NotebookLM

O modo manual é **o caminho garantido**, e o ciclo está fechado:

1. Esta skill gera o `_fonte-notebooklm.md` por aprofundamento — as fontes a subir (o
   `.md` do assunto e, com `--leis-dir`, as normas relacionadas) e os prompts prontos.
2. A `concurso-publica` publica esse pacote como **página do site**, em
   `…/{assunto}/notebooklm/`, com **botão de copiar** em cada prompt: os prompts vão
   daqui direto para o campo "Customize" do Estúdio, sem reescrever nada.
3. O usuário sobe as fontes e gera os recursos no Estúdio. **Nada é baixado**: o
   recurso fica no NotebookLM (Gemini Notebook), e o usuário registra o **link** dele
   com `registrar_recurso.py`. O site passa a mostrar o botão "Abrir" daquele recurso.
4. O usuário cola a URL do notebook em **`notebooklm_url:`** no pack, e o site passa a
   mostrar o botão "Abrir no NotebookLM". Regerar o pack **preserva** esse valor e os
   links registrados (ver `herdar_campos()` na Etapa 7).

Divisão de responsabilidades por artefato:
- **Resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste e
  relatório** → gerados no NotebookLM, guardados por link.
- **Flashcards (Obsidian/Anki) e resumo** → gerados nativamente por esta skill, com
  melhor controle e sem dependência frágil. Os "cartões de estudo" do NotebookLM
  não substituem o baralho nativo: é nele que mora o histórico de revisão.

> **A automação existe, na `concurso-notebooklm`, e é camada opcional.** Ela executa
> este mesmo pacote — cria o notebook, sobe as fontes e dispara as gerações —,
> poupando os passos **3 e 4** acima (o 1 é insumo dela e o 2 segue igual). Até a
> 0.6.0 ela ainda **baixa** os arquivos para a pasta e não grava o link de cada
> recurso: o site não publica esses arquivos (só os conta), então o link continua
> sendo registrado com `registrar_recurso.py`. Continua
> valendo o motivo de ela ser separada: não há API pública de consumidor do NotebookLM,
> e a via da comunidade (`notebooklm-py`) usa endpoints internos não-documentados do
> Google, que quebram sem aviso. Por isso a dependência mora **só lá**, esta skill
> segue sem ela, e o modo manual nunca é substituído.
>
> **Mapa mental fica fora da automação**: a biblioteca não aceita prompt customizado
> para ele. O roteiro da seção 3 do pacote continua sendo o caminho.

## Scripts

Em `scripts/`:
- `aprofundamento_id.py` — **convenção de nomes de aprofundamento (fonte de verdade)**: monta e lê `{nivel}--{fonte}`; a `concurso-publica` tem cópia sincronizada
- `textmatch.py` — normalização e similaridade textual (compartilhado)
- `backup.py` — **o nome do backup, num lugar só**: primeiro nome livre (`X.bak`, `X.2.bak`…), porque backup nunca apaga backup. Todo script que grava por cima de arquivo do usuário importa daqui — não monte o nome na mão
- `book_index.py` — **(Subsistema A)** localiza assuntos no livro (TOC ou densidade). `--out` não sobrescreve mapa existente e diferente (saída 3); `--forcar` grava com backup
- `reuse_finder.py` — reaproveitamento: acha assuntos já aprofundados com o mesmo livro em outros concursos
- `notebooklm_pack.py` — gera o pacote NotebookLM por aprofundamento (camada manual): seis prompts e as seis chaves de link
- `recursos_notebooklm.py` — **os seis recursos do NotebookLM, num lugar só (fonte de verdade)**: chave, rótulo e título de seção de cada um, a regra do endereço e os estados do notebook; a `concurso-publica` tem cópia sincronizada
- `registrar_recurso.py` — grava no pacote o **link** de um recurso gerado (`--pasta`, `--recurso`, `--link`; `--limpar`; `--forcar`): confere o endereço, não troca um link por outro sem `--forcar`, faz backup e escreve de forma atômica. Saída: uma linha JSON
- `fix_notebooklm_packs.py` — atualiza os _fonte-notebooklm.md de um concurso já existente (com backup), sem regenerar resumos/flashcards
- `migrar_recursos_notebooklm.py` — **migra um concurso da mídia baixada (até a 0.18.0) para o recurso por link**: regenera os pacotes, marca `conferir`, tira a mídia do vault com cópia conferida por SHA-256 e manifesto, remove a tarefa "(Etapa NotebookLM)" e recolhe os backups. Simula por padrão; a pasta sem notebook registrado só é esvaziada com flag própria. Saída: um JSON com antes/depois
- `book_coverage.py` — relatório de cobertura: o que no livro está fora do edital (pulável)
- `build_subject_md.py` — **(Subsistema B)** gera o arcabouço .md por assunto
- `validar_assuntos.py` — confere que cada `.md` de assunto tem as seções obrigatórias do template e que o frontmatter bate com o id da pasta (`--corrigir` acrescenta a seção que falta, com backup; incoerência de frontmatter é reportada como não corrigida e mantém a saída 1). Existe porque 25 assuntos foram escritos fora do template e perderam a seção das tarefas, sem erro nenhum
- `flashcards_gen.py` — geração nativa de flashcards (Obsidian + Anki). Passe `--aprofundamento`/`--nome-base` para o nome do arquivo casar com o wikilink do `.md`
- `migrar_baralhos.py` — leva baralhos gravados até a 0.16 para o formato atual (`??`→`?`, tag `flashcards/<concurso>/<materia>`; `--unir-orfaos` cola a resposta cortada por linha em branco). Simula por padrão; `--aplicar` grava com backup
- `ampliar_aprofundamento.py` — **acrescenta fonte(s) a um aprofundamento existente** (modos `ampliar`/`derivar`), renomeando pasta, arquivos e wikilinks e preservando o notebook já criado e os links dos recursos (dry-run por padrão)
- `renomear_aprof.py` — máquina de renomeação compartilhada pelo migrador, pelo ampliador e pelo transporte: quais arquivos viajam e como o wikilink é reescrito. **Não reimplemente**: há teste que trava a identidade das funções
- `migrar_aprofundamentos.py` — move material antigo para o padrão de pastas atual e reescreve os wikilinks (dry-run por padrão)
- `propor_vinculos.py` → `aplicar_vinculos.py` — **conserta o vínculo de material legado**: o primeiro varre os aprofundamentos e propõe `materia_id`/`topico_id` para os que estão sem, num JSON para revisão humana; o segundo grava o que foi aprovado. Existem porque o link mapa↔assunto **nunca** é inferido por slug (casa em ~18% dos tópicos), e sem `topico_id` gravado a cobertura do site fica desconhecida — não zero
- `migrar_fontes_notebook.py` — declara `fontes_notebook:` nos aprofundamentos já escritos (dry-run por padrão, `--completar` reexamina acrescentando sem nunca remover)
- `transportar_aprofundamento.py` — **leva o aprofundamento da versão anterior para a oficial**, por cópia, com o concurso e o tópico de cada assunto trocados pela tabela de equivalência da `concurso-planeja`; aferição não vai, par incerto vira pendência, a anterior é conferida por hash. Simula por padrão
- `tests/test_smoke.py` — smoke tests; `tests/test_transportar.py` — o transporte, com o fixture dos geradores reais e a tabela do `continuidade.py` de verdade

### Consertar vínculo de material legado

Assunto escrito antes de a convenção existir não tem `topico_id`, e o site então
mostra a matéria com cobertura **desconhecida** (nunca zero — falso zero esconde
trabalho feito). O conserto é em dois passos, com revisão humana no meio:

```bash
# varre o concurso INTEIRO: não há filtro por matéria — o `materia_id` é proposto
# dentro do JSON, um por matéria, para você conferir
python3 scripts/propor_vinculos.py --concurso-dir <...> \
    --out vinculos.json          # propõe; NÃO grava
# abra o vinculos.json, confira e corrija à mão o que estiver errado
python3 scripts/aplicar_vinculos.py --vinculos vinculos.json --aplicar
```

O passo do meio não é cerimônia: o casamento por slug erra em 4 de 5 tópicos, e um
vínculo errado afirma cobertura que não existe.

## Comportamento e princípios

- **Nunca fingir localização.** Confiança baixa/não-encontrado vira pendência explícita.
- **Direitos autorais (Modelo 2).** O resumo é original; do livro entram só páginas e trechos curtos citados. A skill não extrai o texto integral da obra.
- **Degradação graciosa.** Sem OCR, PDFs-imagem viram pendência com aviso. Sem `notebooklm-py`, a ponte fica manual.
- **Preservar trabalho do usuário.** Re-execuções não sobrescrevem resumos/cards já preenchidos sem aviso. O padrão é um só: pula o existente, reporta no JSON, e `--forcar` grava com backup — que nunca apaga backup (`.bak`, `.2.bak`…).
- **Sem fonte externa é uma escolha declarada, não a ausência de argumentos.** `--proprio` grava `{nivel}--proprio`; deixar a lista de fontes vazia sem a flag significa que a derivação FALHOU, e o script avisa. Confundir os dois faria material deliberado parecer erro de configuração — e o inverso.
- **Sem fonte, não inventar dispositivo.** Número de lei, artigo, súmula ou jurisprudência de que não se tenha certeza vira pendência, não texto.

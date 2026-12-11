---
name: concurso-prep
version: 1.22.3
description: Use quando o usuário fornecer um edital de concurso público (PDF/DOCX/MD) e pedir para montar a estrutura de estudos completa, OU quando pedir para começar a estudar para um concurso ainda SEM edital/data (concurso previsto/esperado — usa o edital anterior como proxy), OU quando o edital oficial sair/for retificado e for preciso reconciliar/atualizar o que já foi gerado. Triggers comuns - "preparar concurso", "analisar edital", "montar cronograma de concurso", "estudar para concurso da {órgão}", "concurso previsto sem edital", "começar antes do edital", "edital saiu, atualizar", "edital foi retificado", "reconciliar edital". Gera no vault Obsidian estrutura completa - cronograma adaptativo (ou relativo sem datas no modo previsto), mapas por matéria, materiais de referência (leis baixadas em Markdown E PDF), histórico do órgão, provas anteriores e concursos com sinergia. Suporta multi-cargo (pasta única com subpastas por cargo), modo previsto (--modo previsto) e reconciliação/retificação (--reconciliar).
---

# Skill: Preparação Automática para Concursos Públicos

Esta skill orquestra a geração de uma estrutura de estudos completa para um concurso, replicando o fluxo de análise manual que produz cronograma + mapas de matéria + materiais + histórico + sinergias no vault Obsidian.

## Parâmetros aceitos

| Parâmetro | Obrigatório | Default | Descrição |
|---|---|---|---|
| `--edital` | sim | — | Caminho do PDF/DOCX/MD do edital (relativo ao vault ou absoluto). No modo `previsto`, é o edital ANTERIOR usado como proxy |
| `--cargo` | sim | — | Cargo pretendido. Multi-cargo: separar por vírgula. Ex: `"EDAS:Administração,TDAS:Administrativo"` |
| `--modo` | não | `oficial` | `oficial` (edital vigente, com datas) ou `previsto` (concurso esperado, edital ainda não publicado — usa edital anterior como proxy, sem datas) |
| `--base` | não | `edital-anterior` | (modo previsto) De onde vem o conteúdo previsto: `edital-anterior` (o `--edital` é o edital passado do mesmo concurso) ou `composta` (**concurso inaugural**, sem edital anterior do órgão: o conteúdo é composto de documentos oficiais + editais de referência — ver "Modo previsto com base composta"). Com `composta`, `--edital` não é exigido |
| `--reconciliar` | não | false | Aciona o fluxo de reconciliação/atualização. Cobre DOIS casos: (a) **previsto → oficial** (o edital saiu): gera a versão oficial em pasta NOVA `{ORGAO}_{ANO}`, ao lado da prevista — que não é renomeada nem alterada —, e amarra as duas com `scripts/reconciliar.py`; (b) **oficial → oficial retificado** (o edital mudou): CASO B, ainda em prosa. A skill detecta o caso pela versão VIVA da cadeia (`scripts/versoes.py`). Exige `--edital` apontando para o edital novo/retificado |
| `--ano-esperado` | não | ano corrente + 1 | (modo previsto) Ano estimado do concurso previsto, usado no nome da pasta `{ORGAO}_{ANO}_PREVISTO`. Ex: `--ano-esperado 2027` |
| `--formatos-lei` | não | `md,pdf` | Formatos em que as leis baixadas são salvas: `md`, `pdf` ou ambos. Padrão gera os dois (Markdown para o vault + PDF fiel) |
| `--vault-root` | não | auto-detect | Raiz do vault Obsidian |
| `--horas-dia` | não | 4 | Horas disponíveis de estudo por dia |
| `--force-overwrite` | não | false | Substituir pasta destino se já existir. **Não vale na reconciliação**: versão anterior nunca é substituída nem renomeada |
| `--no-download` | não | false | Pular downloads (modo offline) |

## Pré-condições

Antes de executar:

1. Verificar existência do arquivo de edital
2. Confirmar que o vault tem estrutura `30_AREAS/CARREIRA/CONCURSOS/` (criar se ausente)
3. Confirmar ferramentas disponíveis: WebSearch, WebFetch, Bash, Read, Write, Task

## Convenção de nomeação de pastas (OBRIGATÓRIA)

**Todas as pastas geradas devem estar em UPPERCASE.** Os nomes de cargo são convertidos para slug (sem acento, sem espaço) e então para maiúsculas.

Regras de slugificação de cargo:
1. Remover acentos (Administração → Administracao)
2. Substituir espaços e separadores por hífen (EDAS Administração → EDAS-Administracao)
3. Converter tudo para UPPERCASE → `EDAS-ADMINISTRACAO`

Exemplos:
- `"EDAS Administração"` → pasta `EDAS-ADMINISTRACAO`
- `"TDAS Administrativo"` → pasta `TDAS-ADMINISTRATIVO`
- `"Técnico Judiciário - Área Administrativa"` → pasta `TECNICO-JUDICIARIO-AREA-ADMINISTRATIVA`

Pasta do concurso: `{ORGAO_SIGLA}_{ANO}` também em UPPERCASE → ex: `SEDES_2026`.

Pastas fixas (`_COMUM`, `01-EDITAL`, `02-CRONOGRAMA`, etc.) também em UPPERCASE.

> **Importante**: o nome "bonito" do cargo (com acento e espaços) vai apenas no **título interno** dos arquivos `.md` (no `# Cabeçalho` e no frontmatter), nunca no nome de pasta ou arquivo.

Helper disponível: `scripts/slugify.py "EDAS Administração"` retorna `EDAS-ADMINISTRACAO`.

> **A fonte do nome é `cargos_validados[].sigla`, da Etapa 2 — não o texto digitado em
> `--cargo`.** Slugificar o parâmetro faz o nome da pasta depender de como a pessoa
> escreveu: `"TDAS Agente Social"` vira `TDAS-AGENTE-SOCIAL`, enquanto o mesmo cargo no
> vault é `AGENTE-SOCIAL`. O `--cargo` serve para **localizar** o cargo no edital; quem
> nomeia a pasta é a sigla que o parser devolveu.

## Modos de operação (OFICIAL vs PREVISTO)

A skill opera em dois modos, controlados por `--modo`.

### Modo `oficial` (default)

Edital vigente, com cronograma e datas reais. Fluxo completo das 10 etapas com cronograma ancorado na data da prova. É o comportamento original.

### Modo `previsto`

Para concursos **esperados mas ainda sem edital publicado** (banca contratada, expectativa forte, autorização publicada). O usuário fornece o **edital anterior** do mesmo concurso como proxy de conteúdo.

Diferenças em relação ao modo oficial:

1. **Sem datas**: ignora qualquer cronograma/datas do edital proxy. Não há data de prova, inscrição, etc.
2. **Cronograma relativo**: gera o cronograma em "Semana 1, Semana 2, ..." sem datas-calendário, organizado por ordem de prioridade de matérias e ritmo de horas/dia. O aluno avança no próprio passo.
3. **Marcação PROVISÓRIO**: todo arquivo gerado recebe, no frontmatter e no topo, um aviso `status: PREVISTO` e banner `> ⚠️ CONTEÚDO PROVISÓRIO — baseado no edital anterior ({ANO_PROXY}). Sujeito a alteração quando o edital oficial for publicado.`
4. **Pasta com sufixo de versão**: a pasta do concurso recebe sufixo `_PREVISTO` → ex: `SEDES_2027_PREVISTO`. Isso evita colisão e deixa claro o status.
5. **Etapas de datas adaptadas**: a Etapa 4 (cronograma) usa o template relativo; o `cronograma-oficial.md` é substituído por `cronograma-relativo.md` com aviso de ausência de datas.
6. **Histórico e sinergias**: continuam funcionando normalmente (até mais úteis, pois é tudo que se tem). O edital proxy entra automaticamente como "edital de referência" no histórico.
7. **`.meta.json`**: registra `modo: previsto`, `edital_proxy_ano: {ANO}`, `data_geracao`, e os hashes do conteúdo programático para permitir o diff futuro.

### Modo `previsto` com base composta (`--base composta`): concurso inaugural

Para o **primeiro concurso de um órgão**: não há edital anterior para servir de
proxy — no máximo processos seletivos simplificados, que não são o mesmo concurso.
O que existe é de dois tipos, e a skill nunca os mistura:

| Nível | De onde vem | O que a skill faz com ele |
|---|---|---|
| **certo** | documentos oficiais **do próprio concurso** (portaria de autorização, termo de referência/ETP da contratação da banca, contrato) e a **lei da carreira** | mapa de matéria, leis baixadas, recomendação de aprofundar já |
| **provável** | disciplina cobrada de **todos os cargos** em ≥ metade dos **editais de referência** (mesma banca, órgãos análogos) — e nunca em um só | mapa de matéria; aprofundar os de maior frequência |
| **especulativo** | aparece em poucas referências, ou só como específica de um cargo/especialidade (`depende_de_especialidade`: vale se o concurso novo tiver aquela especialidade, e isso só o edital diz) | listado no dossiê, **fora** do plano — sem mapa, sem cronograma |

Passos (substituem a Etapa 2; da Etapa 3 em diante o fluxo é o do modo previsto):

1. **Dossiê oficial.** Reúna o que o concurso já publicou, cada fato com fonte, data
   e marca `OFICIAL` × `IMPRENSA`. Previsão de imprensa ("edital sai dia X") entra
   como previsão, nunca como fato. O estudo técnico da contratação da banca costuma
   **citar os concursos que o próprio órgão tomou como referência** — é a melhor
   lista de referências que existe; use-a antes de procurar outra.
2. **Editais de referência.** Baixe-os para `05-HISTORICO-CONCURSO/editais-de-referencia/`
   (mínimo 2; ideal 4–6, da mesma banca) e rode o `edital-parser` em cada um, em
   paralelo. Cada saída é validada com `validate_parsed.py`.
3. **Certos.** Escreva `certos.json` só com o que tem documento por trás (`fonte`
   obrigatória por matéria): a lei que o órgão aplica, a lei da carreira, o que o
   termo de referência nomear.
4. **Compor.** `scripts/compor_base.py --referencias … --certos certos.json --out
   01-EDITAL/base-composta.json`. Leia `candidatas_a_equivalencia` (pares de editais
   **diferentes**, parecidos no nome ou no conteúdo): decidir que "Informática" e
   "Noções de TI" são a mesma disciplina é **seu** juízo — escreva
   `equivalencias.json` e rode de novo. O script nunca funde sozinho. Sem esse passo
   quase nada chega a provável: cada edital dá um nome à mesma disciplina.
5. **Mostre o resumo ao usuário e confirme** (matérias certas, prováveis e
   especulativas) antes de gerar qualquer mapa.
6. A `base-composta.json` cumpre o contrato da Etapa 2: siga da Etapa 3 em diante
   com ela. `materias[].topicos` traz só certo + provável — é o que o diff vai
   comparar com o edital oficial.
7. Gere `01-EDITAL/dossie-evidencias.md` (template `dossie-base-composta.md.tpl`) —
   é o documento que diz ao aluno o que estudar agora e o que esperar.

Diferenças em relação ao previsto clássico: o banner diz **"base composta"** em vez
de "edital anterior ({ANO_PROXY})"; o `.meta.json` leva `base_previsao: "composta"`,
`referencias[]` e, por matéria, `confianca`/`frequencia` (não há `edital_proxy_ano`);
a análise de banca vale por inteiro (a banca é conhecida), mas a **estrutura da prova
é estimativa** (`estrutura_prova.estimada: true`) e todo arquivo que a cite diz isso;
não se gera `08-TITULOS` nem cronograma semanal antes do edital.

**Nunca fingir precisão**: sem especialidade/cargo definido, não se inventa conteúdo
específico — ele fica no especulativo. Quando o edital sair, é `--reconciliar`
normal (CASO A).

### Reconciliação (`--reconciliar`): quando o edital oficial sai

Quando o edital oficial é publicado, o usuário roda novamente com `--reconciliar --edital "caminho/edital-oficial.pdf" --modo oficial`. Decisão de design: **versão lado a lado, e a pasta nunca é renomeada**.

1. **A versão prevista não é tocada**: a pasta `{ORGAO}_{ANO}_PREVISTO` fica onde está, com o mesmo nome, byte a byte (`scripts/reconciliar.py` prova por hash). Renomeá-la quebrava de uma vez tudo o que carrega o nome da pasta: links por caminho, `concurso:` das notas, nome dos arquivos do aprofundamento, tag dos baralhos, `nome_notebook`, radar.
2. **A versão oficial nasce ao lado**, em pasta nova `{ORGAO}_{ANO}` (o mesmo nome de um concurso que já nasce oficial), pelo fluxo completo no modo oficial, com datas reais.
3. **A versão é metadado**: o `.meta.json` da nova recebe `versao: "V2-OFICIAL"` e `reconciliado_de: "<pasta prevista>"`. A versão viva é a que nenhuma irmã declara em `reconciliado_de` — pergunte a `scripts/versoes.py`, nunca ao sufixo do nome.
4. **Relatório** em `{ORGAO}_{ANO}/00-DIFF-PREVISTO-VS-OFICIAL.md`, rendido por `reconciliar.py` a partir do `diff_editais.py`: o que da previsão se confirmou, matéria a matéria e por nível de confiança (🟢 mantido · 🔀 alterado · ↪ está em outra matéria · ❔ não confirmado · 🆕 novo), as matérias que não estavam previstas, os cargos, as estimativas conferidas (questões, datas) e o que o edital trouxe de estrutura.
5. **O que é do concurso é copiado** para a nova (documentos oficiais, normas e provas já baixadas, lista de contas dos notebooks); **o que é da previsão fica só na anterior** (dossiê, base composta, editais de referência), com apontamento no relatório.
6. **O estudo já feito** (aprofundamentos, baralhos, radar) continua válido na pasta anterior. Levá-lo para a nova é de cada skill dona; o relatório lista o que ficou pendente, sem fingir que fez.

### Re-execução no modo previsto (edital proxy atualizado, mas ainda sem oficial)

Se o usuário rodar de novo em modo previsto (ex: trocou o edital proxy por um mais recente, ou ajustou cargo), aplica-se a idempotência normal (preserva `99-Status.md` e arquivos editados manualmente), sem criar versão nova — continua sendo V1-PREVISTO.

## Fluxo de execução (10 etapas)

### Etapa 1 — Bootstrap e validação

```
1.1 Verificar existência do edital no caminho fornecido
1.2 Detectar formato (PDF/DOCX/MD); converter para texto se necessário
1.3 Detectar vault root (procurar .obsidian/ subindo na árvore se não fornecido)
1.4 Criar diretório de logs: {vault}/30_AREAS/CARREIRA/CONCURSOS/.logs/
1.5 Iniciar log de execução chamando scripts/log_helper.py com timestamp e parâmetros
1.6 Determinar MODO:
    - Se --reconciliar: ir para o fluxo de RECONCILIAÇÃO (ver seção dedicada)
    - Se --modo previsto: sufixo de pasta = "_PREVISTO"; ignorar datas; usar cronograma relativo
    - Se --modo oficial (default): fluxo completo com datas
1.7 Definir nome da pasta do concurso:
    - oficial:  {ORGAO_SIGLA}_{ANO}
    - previsto: {ORGAO_SIGLA}_{ANO_ESPERADO}_PREVISTO
      (ANO_ESPERADO = ano corrente+1 se não informado; pode vir do nome do arquivo ou perguntado)
```

### Etapa 2 — Parse do edital (subagent `edital-parser`)

Delegar para o subagent `edital-parser` via Task tool, passando:
- caminho do edital extraído
- lista de cargos pretendidos
- **o `.meta.json` do concurso, se já existir** (é de lá que saem os `materia_id`
  já declarados — ver 2.2)

**O contrato de saída é `assets/schema-edital.json`, e só ele.** Não descreva aqui um
formato paralelo: até a 1.5.0, este arquivo documentava uma `materias[]` plana e o
`agents/edital-parser.md` documentava três chaves (`materias_gerais`,
`materias_especificas_comuns`, `materias_especificas_cargo`). Dois documentos, dois
contratos, e a conversão de um para o outro ficava com o modelo — foi assim que o
`.meta.json` do SEDES e o do BB saíram com schemas diferentes entre si e do
documentado, e que o BB ficou sem o conteúdo programático de um cargo inteiro.

```
2.1 Rodar o edital-parser. Ele grava o JSON no caminho combinado.
2.2 Resolver a identidade das matérias:
      python3 scripts/materia_id.py --parsed <saida.json> --meta <pasta-do-concurso>
    - id `declarado`/`similar`: REUSAR, sempre. É o vínculo com o aprofundamento.
    - id `novo`: é PROPOSTA. Confirmar com o usuário antes de gravar (o script
      sai com código 2 justamente para não deixar passar batido).
    - matéria marcada como `candidato a divisão`: perguntar ao usuário se ela é
      uma matéria ou várias. Quem decide granularidade é gente, não heurística.
2.3 Validar o contrato ANTES de seguir:
      python3 scripts/validate_parsed.py <saida.json>
    Saída fora do schema PARA o fluxo. Nenhuma etapa seguinte roda com contrato
    quebrado — todas assumem este formato.
```

> **Por que a confirmação humana existe.** A granularidade da matéria é juízo, não
> dado: duas execuções desta skill sobre o MESMO edital do SEDES produziram 5-6
> matérias em 15/07 e 20 em 01/08. Como o `materia_id` liga mapa, aprofundamento e
> site, re-derivá-lo deixaria 20 mapas órfãos dos 90 assuntos já aprofundados. A
> decisão está no ADR `identidade-da-materia-declarada-e-persistida`: a estabilidade
> não vem de uma regra de derivação melhor, vem de **não re-derivar**.

### Etapa 3 — Análise da banca (WebSearch direto, sem subagent)

```
3.1 Buscar "perfil da banca {BANCA}" + "estilo de prova {BANCA}" + "pegadinhas {BANCA}"
3.2 Identificar características recorrentes (tipo de questão, padrão de cobrança)
3.3 Salvar em {OUTPUT_DIR}/_COMUM/01-EDITAL/analise-banca.md usando template
```

### Etapa 4 — Cronograma macro

**Branch por modo:**

**Modo `oficial`** (com datas):
```
4.1 Calcular dias entre hoje e data_prova
4.2 Aplicar lógica adaptativa (ver tabela abaixo)
4.3 Distribuir matérias por fase, ponderando por peso
4.4 Para multi-cargo: gerar cronograma por cargo, marcando matérias compartilhadas
4.5 Salvar o cronograma DO CARGO em {OUTPUT_DIR}/{CARGO_SLUG_UPPER}/02-CRONOGRAMA/
    usando cronograma-macro.md.tpl.
    O cronograma-oficial.md (datas do concurso: inscricao, prova, resultado) vai em
    {OUTPUT_DIR}/_COMUM/01-EDITAL/, com cronograma-oficial.md.tpl — ele e do
    CONCURSO e igual para todos os cargos, entao nao se repete por cargo.
4.6 (opcional) Detalhe semanal: cronograma-semanal.md.tpl gera
    {CARGO_SLUG_UPPER}/02-CRONOGRAMA/cronograma-semanal.md, com uma materia foco por
    semana mais as de manutencao. Gerar quando o usuario pedir esse nivel de detalhe;
    o macro sozinho ja e um cronograma completo.
```

**Modo `previsto`** (sem datas — cronograma relativo):
```
4.1 NÃO calcular datas. Ignorar qualquer data do edital proxy.
4.2 Definir nº de semanas com base no volume de conteúdo e em --horas-dia
    (ex: matérias densas como SUAS/AFO recebem mais semanas)
4.3 Distribuir matérias por ORDEM DE PRIORIDADE em "Semana 1, Semana 2, ..."
    sem datas-calendário. O aluno avança no próprio ritmo.
4.4 Para multi-cargo: idem, relativo, por cargo
4.5 Salvar em {OUTPUT_DIR}/{CARGO_SLUG_UPPER}/02-CRONOGRAMA/ usando
    cronograma-relativo.md.tpl. NÃO gerar cronograma-oficial.md.
4.6 Inserir banner PROVISÓRIO no topo de cada arquivo do cronograma.
```

**Lógica adaptativa de fases (apenas modo oficial):**

| Dias restantes | Fases | Distribuição |
|---|---|---|
| > 180 | Fundação → Aprofundamento → Reta Final → Preparação Final | 35/35/20/10% |
| 90-180 | Fundação → Aprofundamento → Reta Final | 40/40/20% |
| 30-90 | Revisão Acelerada → Simulados Intensivos | 60/40% |
| < 30 | Modo Emergência (revisão+simulados intercalados) | 100% |

**Fases no modo previsto** (sem datas, por blocos relativos):

| Bloco relativo | Foco |
|---|---|
| Bloco 1 (Fundação) | Matérias-base de maior peso e maior incidência histórica |
| Bloco 2 (Aprofundamento) | Específicas do cargo + matérias densas |
| Bloco 3 (Consolidação) | Revisão + questões + simulados livres |

> No modo previsto, o aluno é orientado a **avançar continuamente** e, quando o edital sair, rodar `--reconciliar` para ganhar datas e ajustar o ritmo.

### Etapa 5 — Coleta de materiais (subagent `material-collector`)

Delegar `material-collector` com:
- `materias`: objetos `{materia_id, nome, cargos_ids[], topicos[]}` — **não** só o
  nome. Sem `cargos_ids` o subagent não tem como rotear por escopo.
- `escopos`: `_COMUM` e cada `CARGO`, com o path de cada um
- `leis_citadas`: as leis citadas no edital (extraídas pelo edital-parser)
- `banca`, `concurso_dir`

O subagent vai:
1. Montar o **catálogo de obras** de cada escopo, pesquisando (mínimo 2 buscas por
   matéria) e confirmando autor/editora/edição/ISBN em fonte primária. Entrada sem
   autor não é descartada nem maquiada: vai com `⚠️ Pendência` dizendo o que se
   procurou.
2. Listar canais YouTube gratuitos (URLs)
3. Listar plataformas de questões (URLs filtradas pela banca quando possível)
4. **Baixar PDFs das leis** citadas no edital:
   - Federais: `planalto.gov.br/ccivil_03/_ato{ANO}/LEI/L{NUMERO}.htm`
   - DF: `sinj.df.gov.br`
   - Resoluções: portais oficiais (MDS, CNAS, CFP, etc.)
5. Salvar **no escopo de cada matéria** — a mesma regra de `cargos_ids[]` que vale
   para os mapas na Etapa 6: matéria de vários cargos vai em
   `{OUTPUT_DIR}/_COMUM/04-MATERIAIS/`, matéria de um cargo só vai em
   `{OUTPUT_DIR}/{CARGO}/04-MATERIAIS/`.

**Guardar o `catalogos[].entradas[]` que o subagent devolve** — é ele que vai
inline para os mapas na etapa seguinte. Sem isso a Etapa 6 volta a redigitar obra
de memória, que é o defeito que a ordem nova corrige.

> **Só se baixa o que é livre.** Normas de fonte oficial, provas de banca, obra em
> domínio público e publicação de órgão. De livro comercial entra **metadado e onde
> obter** — nunca a obra. É o Modelo 2 do projeto, e vale igual aqui.


> **Por que os materiais vêm ANTES dos mapas.** Até 03/08/2026 a ordem era a
> inversa, e o `materia-mapper` recebia a instrução de "reaproveitar a
> bibliografia de `04-MATERIAIS/livros-recomendados.md`" — arquivo que, nesta
> etapa, **ainda não tinha sido escrito**. Ele então redigitava a obra de
> memória. O resultado medido nos dois concursos do vault: 473 itens de material
> nos mapas contra 62 nos catálogos, com 15,6% (BB) e 5,9% (SEDES) de
> interseção, e o mesmo livro do Pestana com 4 grafias e 3 editoras
> contraditórias. O consumidor rodava antes do produtor; inverter é a correção
> de raiz, e sem ela nenhuma instrução de "reaproveite o catálogo" funciona.

### Etapa 6 — Mapas por matéria (subagents `materia-mapper` em paralelo)

Para cada matéria do edital, despachar um subagent `materia-mapper` em paralelo via múltiplas chamadas Task na mesma resposta. Input para cada um, **tudo inline no prompt**:
- nome da matéria
- **`materia_id`** (slug estável da matéria — é o que liga o mapa ao aprofundamento)
- subitem do edital
- tópicos literais do edital
- banca (para perfil de cobrança)
- cargo (para contexto)
- **`catalogo`**: as entradas de material do escopo, vindas da Etapa 5
  (`[{ancora, titulo, autor, editora, cobre}]`). É de onde saem os `Livro:` de cada
  tópico, citados por âncora — `[[livros-recomendados#^mat-pestana-gramatica|…]]`.

> **Inline, literalmente.** Mesmo tendo `Read` desde a 1.6.0, o `materia-mapper`
> recebe os tópicos literais e o catálogo **no texto do prompt**. Passar caminho tem
> um modo de falha observado: ele vai à web reconstruir os tópicos do edital a partir
> de blog de cursinho. (Até 03/08/2026 esta nota afirmava que o agent não lê arquivo
> — o frontmatter já dizia o contrário havia uma versão inteira. Dois documentos com
> contratos diferentes é o padrão de defeito que esta skill já pagou caro para
> aprender.)

**Onde gravar — a regra do escopo.** Uma matéria pertence a **`cargos_ids[]`** (quais
cargos a cobram, da Etapa 2):

| `cargos_ids[]` | Destino |
|---|---|
| mais de um cargo | `{OUTPUT_DIR}/_COMUM/03-MAPAS-COMUNS/{NN}-{materia-slug}.md` |
| um cargo só | `{OUTPUT_DIR}/{CARGO_SLUG_UPPER}/03-MAPAS-MATERIAS/{NN}-{materia-slug}.md` |

> **`cargos_ids`, não `cargos`.** São dois campos: `cargos` traz o nome legível
> ("EDAS Serviço Social") e `cargos_ids` traz o slug (`EDAS-SERVICO-SOCIAL`). Rotear
> pelo primeiro cria pasta com espaço e acento — `EDAS Serviço Social/03-MAPAS-MATERIAS/` —
> contra a convenção UPPERCASE que o próprio validador checa.

Quando a matéria vale para mais de um cargo mas **não para todos**, gravar em `_COMUM` do
mesmo jeito e declarar a aplicabilidade no `00-INDICE.md` da pasta (ex.: "⚠️ Só TDAS —
Agente e Cuidador Social").

> Esta regra existe porque a ausência dela custou caro. A skill escrevia **sempre** por
> cargo, então num concurso multi-cargo a mesma matéria comum era mapeada N vezes — no BB
> viraram 5 matérias × 2 cargos = 10 arquivos quase idênticos — e o `_COMUM/03-MAPAS-COMUNS/`
> que o README, o `SETUP-VAULT.md` e o `site_collector.py` leem **nunca era escrito**. O
> consumidor lia o que o produtor não produzia, e o efeito visível era matéria aprofundada
> aparecendo no site sem aba Plano.

**Importante**: rodar todos os mapeamentos em paralelo na mesma mensagem (uma chamada Task por matéria). Para 8 matérias = 8 chamadas Task simultâneas.

**Ao terminar, conferir a cobertura**: toda matéria do edital tem de ter mapa. O
`validate_output.py` checa isso na Etapa 10, mas um subagent que falhou (2 retries e
segue) é mais barato de reprocessar agora do que depois.

### Etapa 7 — Histórico do órgão (subagent `historico-researcher`)

Delegar com:
- nome do órgão e siglas históricas (ex: Sedes ⇒ Sedes/Sedest/Sedestmidh)
- cargo pretendido (para verificar se houve vaga em edições anteriores)

O subagent vai:
1. Pesquisar concursos do órgão nos últimos 15 anos
2. Identificar bancas anteriores
3. Verificar histórico de vagas para o cargo
4. **Baixar PDFs de editais anteriores** quando disponíveis publicamente
5. Identificar URLs de provas anteriores (mas só baixar se for prova com o cargo específico),
   com o gabarito de **depois dos recursos**
6. Salvar em `{OUTPUT_DIR}/_COMUM/05-HISTORICO-CONCURSO/`

### Etapa 8 — Sinergias (subagent `sinergia-finder`)

Delegar com:
- banca atual
- lista de matérias do edital

O subagent vai:
1. Buscar concursos recentes (últimos 5 anos) da mesma banca
2. Filtrar por aqueles com pelo menos 3 matérias em comum
3. **Baixar até 3 provas anteriores** (com o gabarito de **depois dos recursos**: o do dia da
   prova ainda muda) priorizando:
   - mesma banca + mesma matéria-chave do cargo (ex: AFO, SUAS)
   - concursos do mesmo estado/região
4. Salvar em `{OUTPUT_DIR}/_COMUM/06-SINERGIA/`

### Etapa 9 — Discursiva (condicional)

Se `estrutura_prova.discursiva.presente == true`:

```
9.1 Identificar formato (estudo de caso / dissertação / redação)
9.2 Extrair critérios de avaliação do edital
9.3 Gerar lista de temas prováveis baseada em matérias específicas + atualidades do órgão
9.4 Sugerir estrutura padrão de resposta
9.5 Calendarizar treinos (mínimo 6-8 ao longo do cronograma)
9.6 Salvar em {OUTPUT_DIR}/{CARGO_SLUG_UPPER}/07-DISCURSIVA/guia-discursiva.md
    (nome fixo: o SEDES gerou `guia-discursiva.md` e o BB `discursiva.md`, porque a
    etapa so dizia a pasta)
```

### Etapa 9b — Avaliação de títulos (condicional, POR CARGO)

Títulos raramente valem para todos os cargos: no SEDES, o edital os dá
**exclusivamente ao EDAS**, e o TDAS não tem. Por isso a condição é por cargo, lida de
`estrutura_prova_por_cargo[{CARGO}].titulos.presente`, com queda para
`estrutura_prova.titulos.presente` quando não houver divergência entre cargos.

Se verdadeiro, para cada cargo elegível:

```
9b.1 Extrair do edital o QUADRO DE ATRIBUIÇÃO DE PONTOS: alínea, título aceito,
     pontuação por item e máximo por alínea (é uma tabela do edital — copiar os
     valores, nunca estimá-los)
9b.2 Registrar o total máximo e a regra de teto ("ainda que a soma exceda")
9b.3 Extrair as regras de entrega: onde enviar, prazo, formato, o que desclassifica
     um documento (ilegível, alínea errada)
9b.4 Montar checklist acionável de documentos a reunir, separando titulação
     acadêmica de experiência profissional — a alínea de experiência costuma ser a
     de maior peso e a que exige mais tempo de coleta
9b.5 Salvar em {OUTPUT_DIR}/{CARGO_SLUG_UPPER}/08-TITULOS.md usando titulos.md.tpl
```

> **Por que isto existe.** O artefato já era publicado pelo site (o `site_collector`
> reconhece `08-TITULOS` e trata arquivo solto, não só pasta) e já existia no vault —
> feito à mão. Só o **produtor** faltava: nenhuma etapa gerava. A Etapa 10 passa a
> checar os dois lados: cargo com títulos e sem arquivo, e arquivo sem títulos no meta.

> **Não inventar pontuação.** O quadro de pontos é dado do edital. Alínea que não
> ficar clara vira pendência para conferência humana, como manda a regra geral.

### Etapa 10 — Índices, validação e finalização

```
10.1 Gerar 00-INDICE.md de cada pasta com links wikilink para todos os arquivos
10.2 Gerar 99-Status.md com checklist global de progresso
10.3 Rodar scripts/validate_output.py para checar:
     - Todos os {placeholders} preenchidos
     - Links wikilink resolvem
     - Soma de questões bate com total da prova
     - (modo oficial) Cronograma termina antes da prova
     - (modo previsto) Cronograma é relativo e banner PROVISÓRIO presente
     - Cargo com títulos tem 08-TITULOS.md (e não há 08-TITULOS.md em cargo que o
       meta diz não ter títulos — os dois lados denunciam erros diferentes)
     - PDFs baixados são válidos
     - Identidade: nome de arquivo, `concurso:`, tag de flashcards, `nome_notebook` e
       radar falam da PASTA em que estão (material copiado de outro concurso sem
       trocar o identificador)
     - Link por caminho que passa por pasta de concurso existe COMO caminho
     - (versão leve) o que `gerado_sem` declara não é cobrado; a declaração e a base
       composta são conferidas
     Rodar no vault grava um log em `.logs/<concurso>/`: use `--sem-log` em ensaio ou
     conferência. Depois de mexer num concurso que já tem pendência conhecida, compare
     com `--base <validação anterior>.json`: a saída separa só os problemas NOVOS.
10.4 Gravar .meta.json (formato JSON nativo — item 11) contendo, no mínimo:
     - orgao, orgao_sigla, ano, banca, modo, data_geracao
     - datas_chave (prova_data etc.; null no modo previsto)
     - estrutura_prova COMPLETA (objetiva.total_questoes, discursiva, titulos,
       vagas_ac, vagas_total, salario) — necessária para o DIFF ESTRUTURAL (item 16).
       `vagas_ac` e `salario` ficam na RAIZ: é de lá que o site os lê.
     - estrutura_prova_por_cargo quando a estrutura DIFERIR entre cargos. No SEDES,
       títulos valem exclusivamente para o EDAS; gravar um único
       `titulos.presente: false` com uma observação em prosa afirma o falso para um
       dos três cargos — num campo que alimenta o diff estrutural da retificação
     - materias[] com o CONTEÚDO PROGRAMÁTICO INTEGRAL: cada matéria com
       nome, subitem_edital e a lista `topicos` completa (item 7 — o diff exige
       materias[].topicos íntegros; gravar só hashes quebra a reconciliação)
     - edital_hash: SHA-256 do texto extraído do edital (item 21 — permite detectar
       automaticamente, numa reconciliação futura, se o edital fornecido é o mesmo
       ou uma versão diferente/retificada)
     - por-cargo (multi-cargo): repetir estrutura_prova/materias por cargo quando divergirem
10.4b Matriz da prova por cargo — quantas questões e quanto vale cada matéria PARA UM
     cargo, que o planejador de estudo (concurso-planeja) e o corretor de simulado leem:
     `python3 scripts/matriz_prova.py <pasta>` (simula; mostra a fonte de cada número).
     Cargo `INCOMPLETO` (matéria sem número, soma que não fecha com o total da prova)
     não é gravado: resolva no .meta.json, nunca invente o número. Com o ok do usuário,
     `--aplicar` grava em `estrutura_prova_por_cargo[CARGO].objetiva` (backup fora do
     vault). Na versão leve, sem números por matéria, é normal ficar INCOMPLETO.
10.4c Regra de correção por cargo — a penalidade por erro e os mínimos que eliminam, em
     forma de conta, para o corretor de simulado (concurso-simula). A prosa do edital
     (`estrutura_prova.objetiva.criterios_eliminacao`) é lida por VOCÊ, não por regex:
     `python3 scripts/correcao_prova.py <pasta>` mostra a matriz de cada cargo, os
     critérios e a regra gravada; escreva a regra num JSON (tipo, alternativas,
     penalidade_por_erro, minimos com escopo total/bloco/materia/cada_bloco/cada_materia e
     percentual ou maior_que_pontos, fonte) e confira com `--de regra.json`. Regra que cita
     bloco ou matéria fora da matriz de um cargo não é gravada em nenhum. Com o ok do
     usuário, `--aplicar` grava em `estrutura_prova_por_cargo[CARGO].correcao` (ao lado da
     matriz, que o matriz_prova.py reescreve inteira; backup fora do vault).
10.5 Finalizar log com sumário (tempo total, arquivos gerados, downloads ok/falhos)
10.6 Apresentar ao usuário sumário com:
     - Estrutura criada
     - Quantidade de arquivos gerados
     - Pendências (se houver)
     - Próximos passos sugeridos
```

## Fluxo de RECONCILIAÇÃO (`--reconciliar`)

Acionado com `--reconciliar --edital "<edital novo>.pdf"`. Cobre **dois casos**, detectados automaticamente pelo estado da pasta existente do concurso. Não roda as 10 etapas isoladamente — executa este fluxo dedicado e, dentro dele, gera a nova versão oficial.

### R.0 — Detecção de caso (item 4)

```
R.0.1 Descobrir a pasta-alvo do concurso (item 5: buscar por PREFIXO, não por ano fixo):
      - Derivar {ORGAO} do edital novo. Listar em CONCURSOS/ todas as pastas que
        casem com "{ORGAO}_*" (qualquer ano/sufixo).
      - Para cada candidata, ler .meta.json e casar por orgao (+ cargo, se multi-cargo).
      - A pasta-alvo é a versão VIVA da cadeia: `python3 scripts/versoes.py <candidata> --json`
        (campo `viva`). NUNCA escolher pelo sufixo do nome: a pasta não é renomeada, e
        depois de uma reconciliação a prevista continua se chamando `…_PREVISTO`.
R.0.2 Calcular o hash com `python3 scripts/edital_hash.py <edital> --comparar <pasta-alvo>`.
      NAO calcule o hash de outro jeito: o script e a fonte de verdade e define a
      canonicalizacao do texto (CRLF, espaco no fim de linha, linhas em branco no
      fim). Quando o calculo ficava a cargo do modelo, o SEDES gravou o hash dos
      BYTES do PDF e o BB gravou o do TEXTO — duas convencoes, e no SEDES o
      "edital identico" nunca era reconhecido.
      - Se IGUAL: avisar "o edital fornecido é idêntico ao já processado; nada a reconciliar"
        e encerrar.
      - Se DIFERENTE: seguir.
      (Previsão por base composta não tem edital próprio: `edital_hash` é null e não há
      o que comparar — segue.)
R.0.3 Determinar o caso:
      - CASO A (previsto → oficial): a pasta-alvo é uma versão prevista (`modo: previsto`).
      - CASO B (oficial → retificado): a pasta-alvo já é oficial.
```

### CASO A — previsto → oficial

A pasta prevista **não é renomeada nem alterada em momento algum**. Tudo o que se grava,
grava-se na pasta nova.

```
A.1 DIAGNÓSTICO, antes de gerar qualquer pasta (não grava nada):
      python3 scripts/reconciliar.py --anterior <pasta prevista> \
              --edital-parsed <edital.parsed.json da Etapa 2>
    Ler no JSON e apresentar ao usuário:
    - `nova.pasta`: o nome PROPOSTO para a pasta oficial — o da prevista sem o sufixo
      (`ANPD_2027_PREVISTO` -> `ANPD_2027`). Edital de dezembro com prova no ano seguinte
      faz o parser dizer outro ano: aí sai um aviso, e quem decide é o usuário
      (`--nome-novo`). Nome é proposta, não derivação.
    - `diff.previsto`: o que foi previsto se confirmou? (ver A.4)
    - `diff.mapa_cargos`: quem virou quem.
    - `materia_ids`: os ids da prevista que a oficial reaproveita. Os de
      `novos_a_confirmar` são PROPOSTA — confirmar antes de gravar (materia_id.py).
    - `estudo_na_anterior` e `pendencias_de_outras_skills`: o que já existe de estudo e
      quem leva.
A.2 Executar as 10 etapas no modo oficial -> pasta NOVA {ORGAO}_{ANO} (o nome confirmado
    em A.1), reaproveitando os `materia_id` da prevista.
A.3 Amarrar. Primeiro a simulação (é o padrão), depois, com o usuário de acordo:
      python3 scripts/reconciliar.py --anterior <prevista> --nova <oficial> [--aplicar]
    O script:
    - copia o que é DO CONCURSO e continua valendo: `01-EDITAL/documentos-oficiais/`,
      `04-MATERIAIS/leis-baixadas/`, `05-HISTORICO-CONCURSO/provas-anteriores/` e o
      `.notebooklm.json` (por bytes, sem ler; nem o hash vai para a saída). Copia se
      ausente; igual = JA-OK; diferente = CONFLITO e fica o da pasta nova (`--forcar`
      troca, guardando o da nova no backup, fora do vault);
    - grava no .meta.json da nova: `versao`, `reconciliado_de`, `data_reconciliacao`,
      `pasta` e a contagem do diff (`reconciliacao`);
    - rende `00-DIFF-PREVISTO-VS-OFICIAL.md` na raiz da nova.
    Depois, a matriz da prova por cargo da oficial (passo 10.4b): é o edital que dá os
    números, e o planejador de cada pessoa depende deles.
    Saída 0 = feito; 1 = o resultado não é o que a simulação previu; 2 = recusado (nada
    gravado). `anterior.intacta` no JSON é a prova, por hash, de que a prevista não mudou.
    NÃO copie à mão o que o script não copia: dossiê, base composta e editais de
    referência são a base da PREVISÃO e ficam só na anterior (o relatório aponta).
A.4 Ler o diff — é o mesmo `scripts/diff_editais.py`, que o reconciliar chama:
    - a seção `previsto` responde "o que foi previsto se confirmou?" MATÉRIA A
      MATÉRIA: por nível de confiança (certas/prováveis), em quais cargos, e cada tópico
      como mantido, alterado, `movido` (está em OUTRA matéria do edital — NÃO é para
      parar de estudar) ou não confirmado. Traz também as matérias do edital que não
      estavam previstas e as estimativas conferidas (total de questões, datas). É ela
      que abre o relatório.
    - `candidatas_a_equivalencia`: pares que PODEM ser a mesma matéria com outro nome.
      Decidir é seu juízo — escreva o `equivalencias.json` e rode de novo com
      `--equivalencias` (o `01-EDITAL/equivalencias.json` da base composta já é usado
      sozinho, e o resultado diz qual arquivo leu).
    - cargo que mudou de nome: o diff só casa cargo de MESMO nome. UM cargo previsto sem
      par no edital (o cargo provisório do concurso inaugural) é comparado com todos, e
      `mapa_cargos.origem` sai `automatico` — aí os números POR CARGO são alternativos
      (um por escolha de cargo) e não se somam. Em qualquer outro caso, pergunte ao
      usuário quem virou quem e passe `--mapa-cargos V1=V2[,V2b]`; sem isso o script
      recusa (saída 2).
A.5 Escrever, no 00-DIFF, a seção "O que muda no meu estudo": a leitura em prosa do
    relatório. Só o miolo entre as marcas `reconciliar:inicio/fim` é refeito pelo
    script; o que estiver fora delas é preservado em toda re-execução.
A.6 Migração de progresso assistida (regra do item 17, abaixo) — só se
    `estudo_na_anterior.caixas_marcadas` for maior que zero.
A.7 Apresentar as `pendencias_de_outras_skills`: aprofundamentos e baralhos
    (concurso-aprofunda), notebooks (concurso-notebooklm), radar (concurso-radar), perfil
    de estudo de cada pessoa (concurso-planeja), banco de questões (concurso-simula: um
    comando por prova, com o uso que ela tinha; o vínculo aos tópicos é refeito sobre os
    mapas oficiais), site (concurso-publica). Nenhuma é feita
    por esta skill; `comando: null` quer dizer que
    ainda não existe script para aquilo — não improvise um. O radar tem: a pendência
    traz o comando do `radar_transportar.py` (simula por padrão; aplicar é escrita no
    vault, com o sim do usuário, na máquina onde o job diário roda). Até lá o radar
    segue rodando na pasta prevista, e isso é o certo. O aprofundamento também tem: um
    `continuidade.py` (concurso-planeja) por cargo, que grava a tabela de equivalência dos
    tópicos, e depois o `transportar_aprofundamento.py` (concurso-aprofunda), que copia os
    assuntos com o tópico novo; as aferições ficam na prevista. O perfil de estudo também tem: um
    comando `iniciar_pessoa.py --copiar-respostas-de` por pessoa (confira o `--cargo` se
    o edital deu outro nome ao cargo). O banco de questões também: um `extrair_banco.py`
    por prova, e depois o `vincular.py` da concurso-simula sobre os mapas oficiais.
A.8 Validar: `validate_output.py <oficial>` (os checks `versoes` e `identidade` têm de
    sair limpos) e `validate_output.py <prevista> --base <validação anterior>` (nada novo).
    Índice raiz de CONCURSOS/: a prevista como "📦 anterior (prevista)"; a oficial como "✅ viva".
```

### CASO B — oficial → oficial RETIFICADO (item 4)

> **Ainda em prosa.** `reconciliar.py` recusa este caso (saída 2). A regra do desenho
> vale aqui também: a pasta oficial vigente **não é renomeada nem alterada**, e o nome
> da pasta retificada é decisão a confirmar com o usuário antes de gerar.

```
B.1 Determinar o próximo selo de versão da pasta oficial vigente:
    - Se a vigente é *_OFICIAL (sem número) ou *_V2-OFICIAL -> nova = *_V3-RETIFICADO
    - Se já houver retificações, incrementar: V3 -> V4 -> ... (ler maior Vn existente)
    NUNCA sobrescrever a oficial vigente; ela é arquivada como referência.
B.2 Ler o .meta.json da versão oficial vigente (conteúdo programático + estrutura)
B.3 Executar as 10 etapas no modo oficial sobre o edital RETIFICADO -> {ORGAO}_{ANO}_V{n}-RETIFICADO
B.4 diff (vigente vs retificada) com scripts/diff_editais.py, que roda POR CARGO
    (aceita --cargo para restringir a um):
    - inclui o DIFF ESTRUTURAL (item 16): vagas, salário, nº de questões, pesos,
      presença de discursiva, datas — retificações costumam mexer nesses campos
B.5 Gerar {…}_V{n}-RETIFICADO/00-DIFF-RETIFICACAO.md (mesmo template de diff,
    cabeçalho ajustado para "vigente vs retificado")
B.6 Migração de progresso assistida (item 17): copiar o ARQUIVO de mapa inteiro
    dos tópicos mantidos/alterados, marcando no topo os tópicos que mudaram/saíram
B.7 Índice: versão anterior = "📦 arquivada (pré-retificação)"; retificada = "✅ ativa"
B.8 Gravar no .meta.json da retificada: retificado_de: V{n-1}, data_reconciliacao,
    edital_hash (novo), contagem de mudanças (incl. estruturais)
```

### Regra de migração de progresso (item 17)

A granularidade é por **arquivo de matéria** (o "Meu resumo" e os checkboxes vivem no arquivo da matéria, não por tópico isolado):

- Matéria **integralmente mantida**: copiar o arquivo de mapa inteiro da versão anterior para a nova, sem alteração.
- Matéria **parcialmente alterada**: copiar o arquivo inteiro e inserir, no topo, um bloco `> ⚠️ REVISAR` listando os tópicos que mudaram (🔀) ou saíram (🔴) e os novos (🆕) a estudar.
- Matéria **nova**: criar do zero (sem migração).

### Multi-cargo na reconciliação (item 8)

Quando o concurso tem mais de um cargo (`_COMUM/` + subpastas por cargo), a reconciliação roda **por cargo**: o diff de conteúdo programático e a migração de progresso são executados uma vez para cada subpasta de cargo. O `_COMUM/` (edital, materiais, histórico, sinergia) é reconciliado uma única vez e compartilhado. O relatório de diff é gerado por cargo (`{CARGO}/00-DIFF-*.md`) mais um resumo consolidado na raiz.

Ao final (ambos os casos), apresentar sumário: tópicos mantidos/removidos/novos/alterados, mudanças estruturais, quanto de progresso migrou e o que exige revisão manual.

## Estrutura gerada (referência)

```
{vault}/30_AREAS/CARREIRA/CONCURSOS/{ORGAO_SIGLA}_{ANO}/
├── 00-INDICE.md
├── .meta.json                        # metadata para re-execuções
├── _COMUM/                          # materiais compartilhados (multi-cargo)
│   ├── 01-EDITAL/
│   │   ├── edital-original.pdf
│   │   ├── edital-resumo.md
│   │   ├── cronograma-oficial.md
│   │   └── analise-banca.md
│   ├── 04-MATERIAIS/
│   │   ├── livros-recomendados.md
│   │   ├── canais-youtube.md
│   │   ├── plataformas-questoes.md
│   │   └── leis-baixadas/
│   │       ├── 00-INDICE.md
│   │       ├── *.md              # cada lei em Markdown (linkável no vault)
│   │       └── *.pdf             # e em PDF (arquivo fiel)
│   ├── 05-HISTORICO-CONCURSO/
│   │   ├── concursos-anteriores.md
│   │   ├── editais-anteriores/*.pdf
│   │   └── provas-anteriores/*.pdf
│   └── 06-SINERGIA/
│       ├── concursos-similares.md
│       └── provas-baixadas/*.pdf
├── {CARGO-SLUG-UPPER-1}/            # ex: EDAS-ADMINISTRACAO
│   ├── 02-CRONOGRAMA/
│   ├── 03-MAPAS-MATERIAS/
│   ├── 07-DISCURSIVA/               # se aplicável
│   ├── 08-TITULOS.md                # se o cargo tiver avaliação de títulos
│   └── 99-Status.md
└── {CARGO-SLUG-UPPER-2}/            # se multi-cargo, ex: TDAS-ADMINISTRATIVO
    └── ...
```

**Variações do nome da pasta do concurso conforme o estado:**

| Estado | Nome da pasta | Quando |
|---|---|---|
| Oficial direto | `SEDES_2026` | `--modo oficial` (default), edital já publicado |
| Previsto | `SEDES_2027_PREVISTO` | `--modo previsto`, sem edital ainda |
| Pós-reconciliação (anterior) | `SEDES_2027_PREVISTO` — o MESMO nome | a versão prevista depois que o oficial saiu: não é renomeada; a oficial a declara em `reconciliado_de` |
| Pós-reconciliação (viva) | `SEDES_2027` | versão oficial, em pasta nova: `versao: V2-OFICIAL` no `.meta.json`, datas reais + diff |

No modo previsto, dentro da pasta:
- `_COMUM/01-EDITAL/` contém `edital-proxy.pdf` (o anterior) em vez de `edital-original.pdf`
- `02-CRONOGRAMA/` contém `cronograma-relativo.md` (não `cronograma-oficial.md`)
- Todos os `.md` têm banner `> ⚠️ CONTEÚDO PROVISÓRIO`
- A versão oficial reconciliada inclui adicionalmente `00-DIFF-PREVISTO-VS-OFICIAL.md`

## Idempotência (re-execução)

Se a pasta destino já existe:

1. Ler `.meta.json` com hashes da geração anterior
2. Comparar com estado atual dos arquivos
3. Se algum arquivo foi modificado pelo usuário (hash diferente), **preservar** e listar em pendências
4. Sem `--force-overwrite`, perguntar: substituir tudo / atualizar mantendo mudanças / abortar

## Tratamento de erros

- **Edital sem dados claros**: pedir confirmação ao usuário (modo interativo)
- **Lei não encontrada**: registrar em `.logs/{ORGAO}_{ANO}/pendencias.md` e seguir
- **Banca desconhecida**: usar perfil genérico + alertar usuário
- **Subagent timeout**: 2 retries, depois falha graciosa preservando o que já foi feito
- **Download falho**: registrar em `.logs/downloads-falhos.md` com URL para tentativa manual

## Logs

Localização base: `{vault}/30_AREAS/CARREIRA/CONCURSOS/.logs/`

Item 15 — **logs por concurso**: quando `defaults.logs_por_concurso: true` (padrão), os arquivos de pendências/downloads ficam em subpasta por concurso, evitando misturar execuções de concursos diferentes:

```
.logs/
├── execucao-{TIMESTAMP}.log          # log geral da execução (com carimbo do concurso)
├── {ORGAO}_{ANO}/
│   ├── downloads-falhos.md           # URLs que falharam, para retry manual
│   ├── downloads-suspeitos.md        # baixados de fora da whitelist (item 12)
│   └── pendencias.md                 # coisas que precisam de ação humana
└── {OUTRO_ORGAO}_{ANO}/ ...
```

Os subcomandos de `scripts/log_helper.py` aceitam `--concurso {ORGAO}_{ANO}` para escrever na subpasta correta.

## Templates usados

Todos em `assets/templates/`:
- `edital-resumo.md.tpl`
- `cronograma-oficial.md.tpl`
- `cronograma-relativo.md.tpl` — **(modo previsto)** cronograma sem datas
- `cronograma-macro.md.tpl`
- `cronograma-semanal.md.tpl` — **(opcional, Etapa 4.6)** detalhe semana a semana
- `analise-banca.md.tpl`
- `mapa-materia.md.tpl`
- `livros-recomendados.md.tpl` — **(Etapa 5)** o catálogo de material do escopo
- `historico-concurso.md.tpl`
- `concursos-similares.md.tpl`
- `discursiva.md.tpl`
- `titulos.md.tpl` — **(Etapa 9b)** avaliação de títulos, por cargo elegível
- `diff-reconciliacao.md.tpl` — **(reconciliação)** moldura do `00-DIFF`; quem preenche é o `reconciliar.py`, não o agente
- `dossie-base-composta.md.tpl` — **(previsto, base composta)** dossiê de evidências do concurso inaugural
- `indice-pasta.md.tpl`
- `status.md.tpl`

## Scripts utilitários

Em `scripts/`:
- `extract_edital.py` — extrai texto do PDF via pdftotext
- `materia_id.py` — **FONTE DE VERDADE da identidade de matéria**: resolve o
  `materia_id` reusando o que já está declarado no `.meta.json`, em vez de re-derivar.
  Não reimplemente a convenção em outro script
- `material_id.py` — **FONTE DE VERDADE da identidade de um material**: a âncora do
  catálogo (`^mat-pestana-gramatica`, block id do Obsidian), o conjunto canônico de
  prefixos e o casamento **exato ou nada** entre item de mapa e entrada de catálogo.
  Não reimplemente a convenção em outro script
- `migrar_materiais.py` — **(migração)** constrói o catálogo dos concursos já
  gerados a partir do que existe (mapas + catálogo legado), deduplica por obra e
  reescreve o item do mapa para ponteiro **só no casamento exato**. Dry-run por
  padrão; faz backup antes de tocar em qualquer arquivo
- `validate_parsed.py` — valida a saída da Etapa 2 contra `assets/schema-edital.json`;
  roda ANTES da Etapa 3 e para o fluxo se o contrato estiver quebrado
- `compor_base.py` — **(previsto, base composta)** agrupa matérias e tópicos entre editais de referência, conta a frequência e classifica em certo/provável/especulativo; a saída cumpre o contrato da Etapa 2
- `fetch_lei.py` — **baixa lei de fonte oficial e gera MD + PDF** (item 9); omite a redação revogada (riscada na fonte) e conta quantos trechos saíram; não sobrescreve `.md` existente diferente sem `--forcar` (que faz `.bak`)
- `fetch_pdf.py` — baixa um PDF e **só grava o que é PDF** (valida o `%PDF-` antes de tocar no disco, sempre): página de erro não vira `.pdf`, download ruim não apaga o arquivo bom, PDF diferente já existente é preservado (saída 6; `--forcar` faz `.bak`). Stdout é uma linha JSON. É o que os subagentes usam para editais e provas
- `slugify.py` — converte cargo/órgão em slug UPPERCASE para nome de pasta
- `diff_editais.py` — **(reconciliação)** compara conteúdo programático + estrutura da
  prova entre versões, **por cargo**. Com a V1 prevista, confere também o previsto
  **matéria a matéria** (por confiança), as estimativas e trata o cargo provisório
  (`--mapa-cargos`, `--equivalencias`). Lê `materias[].cargos_ids` e `materias_por_cargo`
- `edital_hash.py` — **fonte de verdade do `edital_hash`**: SHA-256 do texto
  canonicalizado, mais o `edital_pdf_sha256` dos bytes. Não calcule o hash em outro lugar
- `migrar_meta.py` — **(migração)** completa o `.meta.json` de um concurso gerado por
  versão anterior: `cargos_validados`, `estrutura_prova_por_cargo`, `cargos_ids` e as
  matérias que ficaram de fora. Dry-run por padrão; pendência impede a escrita
- `correcao_prova.py` — a regra de correção da objetiva POR CARGO (tipo, penalidade por erro, mínimos que eliminam), escrita pelo agente a partir dos critérios do edital e conferida contra a matriz do cargo; grava ao lado dela, em `estrutura_prova_por_cargo[CARGO].correcao`. Simulação por padrão; backup fora do vault
- `matriz_prova.py` — a matriz da prova POR CARGO (questões, valor por questão e bloco de cada matéria), proposta das três formas em que o `.meta.json` a guarda, com a fonte de cada número; cargo incompleto não é gravado. Simulação por padrão; backup fora do vault
- `versoes.py` — a cadeia de versões de um concurso: rótulo, antecessora, sucessora e a versão VIVA, lidos do `.meta.json` (a pasta nunca é renomeada)
- `reconciliar.py` — amarra a versão oficial à prevista: diagnóstico com o edital parseado (antes de gerar), e depois cópia do que é do concurso, campos de versão no `.meta.json` e o `00-DIFF` rendido. Simulação por padrão; nunca escreve na pasta anterior; backup fora do vault
- `validate_output.py` — validação pós-geração; `--sem-log` (não escreve no vault) e `--base` (só os problemas novos contra uma validação anterior)
- `log_helper.py` — utilitário de logging (com subpasta por concurso)
- `tests/test_smoke.py` — suíte de smoke tests (pytest ou standalone)

## Comportamento padrão

- Sempre rodar em **modo completo** (não há modo draft)
- Sempre tentar **baixar** leis (em MD+PDF) e provas (a menos de `--no-download`)
- Sempre preservar arquivos modificados pelo usuário em re-execuções
- Sempre gerar log simples (tempo + falhas)
- Sempre validar output antes de finalizar

## Idioma

Todo o conteúdo gerado em **Português brasileiro**.

## Sumário final apresentado ao usuário

Ao terminar, mostrar:
```
✅ Estrutura gerada em: {caminho}
📊 Arquivos criados: {N}
📥 PDFs baixados: {ok}/{total}
⏱️ Tempo total: {duração}
⚠️ Pendências: {qtd} (ver .logs/pendencias.md)

Próximos passos sugeridos:
1. Abrir {OUTPUT_DIR}/00-INDICE.md no Obsidian
2. Revisar o cronograma em 02-CRONOGRAMA/
3. Conferir pendências em .logs/pendencias.md
4. Começar pelo assunto de prioridade alta identificado em 03-MAPAS-MATERIAS/
```

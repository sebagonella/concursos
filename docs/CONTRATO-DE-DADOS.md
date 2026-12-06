# Contrato de dados entre as skills

As seis skills não se chamam. Elas se comunicam **pelo vault**: uma escreve
arquivos, a seguinte os lê. Esse acoplamento é de propósito — o usuário edita o
material entre as etapas, e um formato intermediário em memória o deixaria de fora.

O preço é que os nomes de campo viram contrato público sem parecer contrato. Este
documento existe porque, até ele, as chaves só existiam nos `.md.tpl`: quem
precisasse consertar vínculo de material legado tinha de ler o gerador para
descobrir que `topico_id` é **lista**, e o `ARQUITETURA.md` chegou a afirmar que a
Etapa 2 lia o `.meta.json` — que nenhum dos seus 17 scripts abre.

> Quando este documento e o código divergirem, **o código vence** e este documento
> está com defeito. Os `.md.tpl` de `skills/*/assets/templates/` são a fonte.

---

## O mapa geral

```
concurso-prep ──> .meta.json          ──> concurso-prep (diff), afere, publica
              └─> mapas de matéria    ──> concurso-aprofunda, publica
                  materiais/leis      ──> aprofunda (fontes), publica

concurso-aprofunda ──> .md do assunto ──> publica, afere
                   ├─> flashcards      ──> publica (quiz)
                   └─> _fonte-notebooklm.md ──> notebooklm (executa), publica (página
                                                 dos prompts + links dos recursos)

concurso-notebooklm ──> notebooklm_url, notebooklm_status,
                        notebooklm_link_<recurso>         ──> publica
                    (não baixa mais nada; a mídia baixada até a 0.6.0 que ainda
                     estiver na pasta conta como recurso já feito, e a publica só
                     a conta)

usuário ──> <CONCURSO>/.notebooklm.json ──> notebooklm (com quem compartilhar)

concurso-afere ──> 00-AFERICAO-*.md ──> publica

concurso-radar ──> _COMUM/09-RADAR/   ──> (ninguém: é para o humano ler)
```

Uma leitura que **não** existe, e é o engano comum: a `concurso-aprofunda` não abre
o `.meta.json`. O que ela lê são os mapas.

Outra que não existe: nenhuma skill lê o `09-RADAR/`. O radar informa uma pessoa, e é
ela quem decide rodar a reconciliação — ver [Radar](#radar-09-radar).

---

## 1. `.meta.json` — a metadata do concurso

Fica na raiz da pasta do concurso. **JSON, não YAML** — decisão travada, porque o
motor de diff precisa do conteúdo programático integral e YAML aninhado a essa
profundidade é frágil de editar à mão.

| Campo | Tipo | Quem escreve | Quem lê |
|---|---|---|---|
| `orgao`, `orgao_sigla`, `ano`, `banca` | string / int | prep | publica (`meta`), afere (banca) |
| `modo` | `oficial` \| `previsto` | prep | afere (ressalva de tautologia), publica |
| `edital_hash` | string SHA-256 | prep | prep (detecta edital alterado) |
| `materias[].nome` / `.materia_id` / `.tipo` | string | prep | prep (diff), publica |
| `materias[].topicos[]` | lista de string | prep | prep (**motor de diff**) |
| `materias[].cargos_ids[]` | lista, `^[A-Z0-9-]+$` | prep | prep, publica |
| `estrutura_prova.objetiva.total_questoes` | int | prep | prep (diff), publica |
| `estrutura_prova.discursiva` | `{"presente": bool, "tipo"?: str}` | prep | prep (diff) |
| `estrutura_prova.titulos` | `{"presente": bool}` | prep | prep (diff) |
| `estrutura_prova_por_cargo` | `{SIGLA: {discursiva, titulos}}` | prep | prep (diff **por cargo**) |
| `cargos_validados[]` | lista de objeto | prep | publica (vagas/salário multi-cargo) |
| `datas_chave.prova_data` | `YYYY-MM-DD` | prep | prep (diff), publica |

**`cargos_ids`, não `cargos`.** Rotear pelo nome do cargo cria pastas como
`EDAS Serviço Social/`. O schema (`skills/concurso-prep/assets/schema-edital.json`)
exige o formato UPPERCASE.

**`discursiva` é objeto, não booleano.** `{"presente": false}` é *truthy* em Python:
avaliar o dict em vez do campo fez o diff estrutural devolver zero mudanças quando a
retificação ligava ou desligava a discursiva.

---

## 2. Mapa de matéria — o que a Etapa 2 realmente lê

Um `.md` por matéria, em `{ESCOPO}/03-MAPAS-MATERIAS/` ou, quando a matéria vale
para mais de um cargo, em `_COMUM/03-MAPAS-COMUNS/`.

### Frontmatter

| Campo | Tipo | Observação |
|---|---|---|
| `tipo` | `mapa-materia` | |
| `materia` | string | rótulo de leitura ("Língua Portuguesa") |
| `materia_id` | slug | **identidade declarada**, nunca re-derivada do nome |
| `cargos` | lista | quem cobra esta matéria |
| `subitem_edital` | string | o item do edital de onde ela saiu |
| `prioridade` | `alta` \| `media` \| `base` | selo no site |
| `questoes_estimadas` | int | selo no site — a chave é esta, não `estimativa_questoes` |

### Corpo

Um `## ` por tópico do edital; dentro dele, H3 do template (`Tópicos do edital
(literais)`, `Subtópicos derivados`, `Material recomendado`, `Pegadinhas da banca`,
`Meta`). H3 fora do template é **publicado assim mesmo e avisado** na geração — e
rótulo repetido no mesmo tópico **acumula**, nunca sobrescreve.

---

## 3. `.md` do assunto aprofundado

O path é o contrato tanto quanto o frontmatter:

```
{ESCOPO}/03-APROFUNDAMENTO/{materia}/assuntos/{assunto}/
└── {nivel}--{fonte1}[+{fonte2}]/
    ├── {assunto}--{nivel}--{fonte1}[+…]--{CONCURSO}.md
    ├── flashcards-{mesmo-nome-base}.md / .csv
    ├── cards.json
    └── _fonte-notebooklm.md
```

A regra vive em `skills/concurso-aprofunda/scripts/aprofundamento_id.py`, que é
fonte de verdade com cópia sincronizada em `concurso-publica` — travada por teste
nas duas skills.

| Campo | Tipo | Quem lê | Observação |
|---|---|---|---|
| `title` | string | publica | |
| `materia`, `materia_id` | string / slug | publica, afere | |
| **`topico_id`** | **lista** `[slug, …]` | publica (cobertura) | ver abaixo |
| `topico` | lista de string | publica | o literal do edital |
| `concurso` | string | publica | |
| `tipo` | `assunto-aprofundado` | publica | |
| `localizacao_livro` | string livre | publica | ponteiro da **fonte 1** |
| `localizacao_2`, `localizacao_3`… | string livre | publica | uma por fonte adicional |
| `confianca_localizacao` | `alta` \| `media` \| `baixa` | publica | `baixa` vira pendência |
| `prioridade` | `alta` \| `media` \| `base` | publica | agrupa os cards |
| `aprofundamento` | string | publica | o id (`padrao--pestana`) |
| `nivel` | `padrao` \| `detalhado` | publica, afere | |
| `fontes` | string | publica | texto legível; o id manda |
| `fontes_notebook` | lista | aprofunda (`notebooklm_pack.py`), publica | `[]` declarado ≠ ausente; a `concurso-notebooklm` **não** lê este campo — ver §4 |
| `status` | `nao-iniciado` \| `revisar` \| `concluido` | publica | |

Os campos `notebooklm_*` **não** moram aqui: ficam no pacote do aprofundamento (§4),
que é de onde a `concurso-publica` os lê.

**Tarefas do corpo.** As caixas da seção de tarefas são o que a `concurso-publica`
conta como tarefa de estudo. A linha `(Etapa NotebookLM) Gerar podcast/mapa mental…`
saiu dos quatro templates na `concurso-aprofunda` 0.19.0, e o `validar_assuntos.py
--corrigir` não a repõe: gerar recurso é pendência do pacote, não tarefa de estudo.
Assunto escrito antes ainda pode trazê-la — ela é lida como qualquer outra caixa.

### `topico_id` é lista

`build_subject_md.py` grava `[{valor}]` e o `site_collector` itera
(`for t in a.get("topico_id") or []`). Escrever uma string crua faz a cobertura não
casar nada — **silenciosamente**, que é o modo de falha que o projeto proíbe.

Quem grava `topico_id`/`materia_id` em material legado é o par
`propor_vinculos.py` → `aplicar_vinculos.py`, da `concurso-aprofunda`.

### Localização é por fonte, em chaves numeradas

`localizacao_livro` é a fonte 1; as demais vão em `localizacao_2`, `localizacao_3`.
Chave única com `;` não serve — os ponteiros reais contêm `;` dentro deles. E **nada
é obrigado a ser parseável**: metade dos valores do vault é prosa livre. Quem quiser
página tenta extrair e **degrada**, nunca exige o formato.

---

## 4. `_fonte-notebooklm.md` — contrato da automação e do site

O que a automação e o site consomem vive no **frontmatter**, nunca no texto corrido:
extrair nome de arquivo por regex de prosa foi o que fez o roteiro do mapa mental e o
do report chegarem vazios ao site. Vale igual para o link de um recurso: endereço
citado no corpo do pacote não é recurso.

| Campo | Quem escreve | Quem lê |
|---|---|---|
| `nome_notebook` | aprofunda | notebooklm (cria o notebook), publica (exibe) |
| `notebooklm_link_audio` / `_video` / `_mapa_mental` / `_cartoes` / `_teste` / `_relatorio` | aprofunda (`registrar_recurso.py`; o gerador emite as seis vazias, entre aspas, em lugar fixo); notebooklm (`nlm_coleta.py` e `nlm_conferir.py`, pela mesma regra de endereço — nenhum dos dois troca um link por outro sem `--forcar`) | publica (botão "Abrir" do recurso; selos); notebooklm (recurso com link não é gerado de novo) |
| `notebooklm_url` | notebooklm, ou o usuário à mão | publica (botão do notebook); notebooklm (do notebook criado à mão, é daqui que sai o id) |
| `notebooklm_status` | notebooklm (os quatro valores abaixo); aprofunda (`registrar_recurso.py`, duas transições) | publica (exibe na página do pacote) |
| `notebooklm_id` | notebooklm | notebooklm |
| `notebooklm_midias_migradas` | a migração das mídias antigas (ainda não existe) — lista separada por vírgula, ex.: `"audio,video"` | aprofunda (`registrar_recurso.py`: quando todas têm link, `conferir` vira `criado`); notebooklm (a mesma transição, e recurso listado conta como **já feito**: não é gerado de novo) |
| `notebooklm_midias_obsoletas` | aprofunda (`ampliar_aprofundamento.py`) — os recursos que tinham link quando a fonte foi acrescentada | ninguém por código: é aviso para quem abre o pacote |
| `notebooklm_fontes_subidas` / `_faltando` | notebooklm | ninguém por código: é o registro, para quem abre o pacote, de com que fontes os recursos foram gerados |
| `arquivo_podcast` / `_mapa_mental` / `_video` / `_report` | aprofunda | notebooklm, **só** para achar pelo nome exato a mídia baixada que ainda está na pasta (vault não migrado) — e funciona sem eles, pelo nome da convenção. A publica não lê mais. A automação deixou de baixar na 0.7.0: nada mais depende destas chaves |

**O recurso é um link, e nada é baixado.** São seis recursos por aprofundamento, nos
dois níveis — resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste
e relatório —, e a lista mora num lugar só: `recursos_notebooklm.py`, fonte de verdade
na `concurso-aprofunda`, com cópia sincronizada na `concurso-publica` e na
`concurso-notebooklm`, cada cópia travada por teste na suíte de quem a guarda.

**O endereço.** Só `https`, e o host tem de ser **exatamente** `notebook.google.com`
ou `notebooklm.google.com` (o produto foi renomeado para Gemini Notebook em 2026 e o
endereço antigo redireciona). A regra é a mesma para quem grava e para quem lê: o
`registrar_recurso.py` recusa o que não passa, e a `concurso-publica` confere de novo
na leitura — o frontmatter também se edita à mão —, não publica o botão e põe o
endereço recusado em `avisos`. A `concurso-notebooklm` monta o endereço do recurso
como a biblioteca monta — `https://<primeiro host>/notebook/<id>?artifactId=<id>`,
os dois ids percent-encodados — e o passa pela mesma regra antes de gravar. Sem o
identificador do recurso ela grava o endereço do **notebook** e diz isso no JSON
(`"especifico": false`): não inventa endereço. Para decidir se um link registrado é
"outro link", os dois hosts contam como o mesmo.

**`notebooklm_status`.** O que se grava daqui em diante:

| Valor | Significa |
|---|---|
| `nao-criado` | o pacote existe, o notebook ainda não |
| `criado` | o notebook existe (o primeiro link registrado já o prova) |
| `gerando` | há geração em andamento |
| `conferir` | havia mídia baixada: alguém precisa conferir o recurso no notebook e registrar o link |

Quem lê **tolera** os valores do modelo anterior, `completo` e `parcial`, com ou sem
aspas — o vault ainda os tem —, e não os traduz para um estado de hoje.

A `concurso-notebooklm` grava os quatro, e só eles: `criado` ao criar o notebook,
`gerando` enquanto houver geração pedida e não coletada (a memória disso é o sidecar),
de volta a `criado` quando a coleta esvazia o sidecar. `conferir` só sai — para
`criado` — quando **todos** os recursos de `notebooklm_midias_migradas` têm link, que
é a mesma regra do `registrar_recurso.py`; quem preenche esses links sem gerar nada
é o `nlm_conferir.py`, a partir do que existe no notebook.

**O que saiu do pacote** na `concurso-aprofunda` 0.19.0: a seção "Arquivos gerados"
(wikilinks para mídia local) e o checklist de seis caixas. Entrou a seção fixa "Como
registrar um recurso gerado", **sem bloco de código cercado** — ver a tabela do corpo,
abaixo. A `concurso-publica` continua lendo o pacote anterior (quatro seções de
prompt, `arquivo_*`, "Arquivos gerados", checklist): publica os quatro prompts, diz
quais recursos ficaram sem prompt e ignora o resto. A mídia que ainda estiver baixada
nas pastas não é publicada: é contada em `midia_local_ignorada` (§5).

Do **corpo** a automação lê duas coisas, pela estrutura e não pela prosa
(`pacote.py`):

| Trecho do corpo | Quem escreve | O que a notebooklm lê |
|---|---|---|
| Seção `## 1. Fontes para subir no notebook` | aprofunda (`montar_lista_fontes`) | de cada item numerado, o nome de arquivo entre crases — são as fontes a subir, nesta ordem. Item sem nome entre crases (o recorte do livro, marcado *(Referência)*) não sobe |
| Primeiro bloco cercado de cada seção de recurso | aprofunda | o prompt, enviado byte a byte. A seção é reconhecida pelo título, com a `recurso_da_secao` da tabela — a mesma regra com que o site a reconhece, para os seis recursos, e que casa também os títulos do pacote anterior, de quatro seções. A automação envia cinco (áudio, vídeo, relatório, cartões e teste); o prompt do mapa mental é lido e fica para o modo manual. Seção que não é de recurso **não pode ter bloco cercado** |

É por aqui que o `fontes_notebook` do assunto (§3) chega ao notebook: a
`concurso-aprofunda` o lê ao montar a lista da seção 1, e a `concurso-notebooklm`
sobe o que a lista traz. Mudar `fontes_notebook` sem regerar o pacote não muda o que
sobe; e a ficha do site mostra o **declarado** (`fontes_notebook`), não o que subiu
(`notebooklm_fontes_subidas`).

O estado volátil fica no sidecar `_notebooklm-estado.json`, fora do frontmatter —
ele muda a cada execução e cada mudança dispararia o backup do gerador. É também a
memória do que já foi **pedido**: enquanto uma tarefa está lá, o recurso não é pedido
de novo.

| Chave do sidecar | Conteúdo |
|---|---|
| `notebook_id` | o mesmo do frontmatter |
| `tarefas[].tipo` | a chave do recurso (`audio`, `video`, `relatorio`, `cartoes`, `teste`). Sidecar gravado até a 0.6.0 traz `podcast` e `report`, lidos como `audio` e `relatorio` |
| `tarefas[].task_id` | o id da geração em voo — que é também o id do recurso no notebook: é por ele que a coleta acha o recurso na listagem e monta o link |
| `tarefas[].pedido_em` | data **e hora** ISO do pedido (`2026-12-05T13:15:00`) — o teto de idade da coleta é contado daqui. Sidecar gravado até a 0.5.0 traz só a data, que vale como o fim daquele dia |
| `tarefas[].forcado` | presente (`true`) quando a geração foi pedida com `--forcar` sobre um recurso que já tinha registro: na coleta, o link novo substitui o anterior, com backup do pacote. Sem a marca, link diferente já registrado vira pendência |

O sidecar não guarda mais `arquivo` nem `tentativas` (eram do download); os que
vierem de um sidecar antigo são ignorados.

**Com quem compartilhar — `<CONCURSO>/.notebooklm.json`.** Fica na raiz da pasta do
concurso (a que tem o `.meta.json`), no vault, escrito pelo usuário; só a
`concurso-notebooklm` lê.

```json
{"compartilhar_com": ["pessoa@example.com", "outra@example.com"]}
```

| Chave | Conteúdo |
|---|---|
| `compartilhar_com` | lista de e-mails que recebem acesso de **leitura** a cada notebook do concurso — ao criar (`nlm_run.py`) e ao conferir (`nlm_conferir.py`). Nunca link público |

Arquivo ausente = nada é compartilhado, e o comando diz isso. O conteúdo **não é dado
de saída**: nenhuma conta vai para stdout, stderr, JSON de resultado, sidecar,
frontmatter ou mensagem de erro — só a contagem. Entrada sem forma de e-mail é
contada e ignorada, nunca citada.

---

## 5. Modelo do site (`site-model.json`)

Saída do `site_collector.py`, entrada do `site_builder.py`. É contrato público
(`--modelo` está documentado no `SKILL.md`), e o exemplo vivo está em
`skills/concurso-publica/examples/site-model-exemplo.json` — **gerado pelo coletor**,
nunca escrito à mão.

Chaves de topo: `concurso`, `dir`, `meta`, `escopos[]`, `cargos[]` (alias de
compatibilidade), `descartados_placeholder[]`, `baralhos_sem_cartao[]`, `avisos[]`,
`midia_local_ignorada`, `resumo`.

- **`avisos[]`** — endereço do NotebookLM que não passou na conferência (§4): onde
  está, em que chave e por quê. Não virou botão.
- **`midia_local_ignorada`** — `{arquivos, bytes, pastas[]}`: a mídia baixada que
  ainda está nas pastas de aprofundamento. Não é copiada nem ganha rota.

As duas vão também no JSON que o `site_builder.py` imprime ao terminar.

Dentro de cada escopo, as que mais confundem:

- **`progresso`** × **`progresso_tarefas`** — o primeiro é só o das matérias; o
  segundo soma matérias + documentos de seção + `99-Status.md`, e é o que a barra do
  escopo mostra.
- **`assuntos`** × **`assuntos_herdados`** — a segunda é chave à parte que a
  agregação de progresso **ignora**, senão os mesmos checkboxes contariam nos dois
  escopos.
- **`cobertura.vinculo_ausente`** — matéria com assuntos sem `topico_id`. Não é
  zero: é *desconhecido*, e ela fica fora do denominador agregado.
- **`mapa_em`** — a matéria usa o mapa de outro escopo, e por isso **não** soma os
  itens do plano (quem soma é quem guarda o arquivo).
- **`recursos`** — no assunto e em cada aprofundamento: `{audio, video,
  mapa_mental, cartoes, teste, relatorio}` → link conferido ou `null`. No assunto é
  a **união** dos aprofundamentos (indicador de presença, para o selo); o botão de
  cada aba usa o do aprofundamento. Substituiu `midias` (8 tipos, nome de arquivo).
- **`pack_notebooklm`** — `nome_notebook`, `status`, `url`, `fontes[]`,
  `prompts[]` (`chave`, `rotulo`, `icone`, `prompt`, `roteiro[]`), `perguntas[]`,
  `links` e `formato_anterior`. Saíram `checklist`, `progresso` e
  `prompts[].arquivo_saida`.

---

## Aferição (`00-AFERICAO-*.md`)

Escrita pela `concurso-afere`, publicada pela `concurso-publica`. Uma matéria tem
legitimamente **várias** — a segunda rodada usa `--out` com nome próprio
(`…-2-POS-CORRECAO.md`).

`provas_aferidas_n` no frontmatter é obrigatório: o validador barra superlativo sem
ele, porque com uma prova só a conclusão não se sustenta (com 1 prova a aferição de
Português concluiu "empate técnico"; com 3, inverteu).

| Campo | Tipo | Observação |
|---|---|---|
| `questoes_aferidas`, `provas_aferidas_n` | int | a amostra; o validador confere a soma das contagens contra o primeiro |
| `gabarito_fonte` | `preliminar` \| `definitivo` \| texto | `preliminar` põe a ressalva no documento e é o que o `comparar_gabaritos.py` usa |
| `cargo_prova`, `tipo_caderno` | string | **Quadrix**: a seção do gabarito (`TDAS - AGENTE SOCIAL`, tipo `A` ou `unico`) — sem eles não dá para reconferir com o definitivo |
| `area_prova` | string | **Quadrix**: a área de onde vieram as questões ("Conhecimentos Gerais") |
| `questoes_anuladas` | int | anuladas ficam fora do denominador e dentro da amostra |

### Mapa questão → matéria (Quadrix)

Arquivo de trabalho entre as duas etapas da aferição Quadrix — fora do vault, criado por
`build_afericao.py --area --mapa-out` e consumido por `--mapa`. Formato
`concurso-afere/mapa-questoes@1`: cabeçalho com `prova`, `gabarito`, `cargo_prova`,
`tipo`, `gabarito_fonte`, `area`, `faixa` e `candidatas` (`ESCOPO/materia_id`), e
`questoes: {"N": {"gabarito": "C", "materia": "···"}}`. O agente troca cada `···` por uma
candidata ou por `fora-do-vault`; o `gabarito` do mapa é conferido contra o PDF relido e
**não** é fonte de nada.

---

## Radar (`09-RADAR`)

Escrito pela `concurso-radar` em `{CONCURSO}/_COMUM/09-RADAR/`, lido por pessoas. Não há
consumidor automático, e isso é decisão: o radar só informa. Aqui o contrato é **interno
à skill** — entre o coletor, o agente e o gravador — e vale registrá-lo pelo mesmo motivo
do resto deste documento: os nomes de campo são o que impede uma metade de inventar o que
a outra não produz.

| Arquivo | Quem escreve | Quem lê |
|---|---|---|
| `radar.json` | o humano (ou `--configurar`, com confirmação) | coletor, gravador (`concurso`, `tags`) |
| `.radar-estado.json` | coletor (pendentes, erro por fonte) e gravador (vistos) | os dois |
| `.radar-classificado.json` | o agente | gravador |
| `.radar-ultimo-resultado.json` | gravador | `radar-headless.sh` (o agente gravou? houve evento crítico?) |
| `00-LINHA-DO-TEMPO.md` | gravador, **só acrescentando no fim** | o humano; o coletor (a marca `<!-- radar:ID -->` vale como "já visto") |
| `itens/AAAA-MM-DD-<slug>.md` | gravador, **só criando** | o humano; o gravador (`radar_id`, para não duplicar) |

**O lote do coletor** (`radar_coletar.py`, stdout): `concurso`, `coletado_em`, `novos[]`,
`adiados`, `ja_vistos`, `fontes_ok[]`, `fontes_com_erro[]` (`fonte`, `tipo`, `erro`,
`detalhe`, `erros_seguidos`) e `filtrados` (contagem por motivo). Cada item de `novos`:

| Campo | Tipo | Observação |
|---|---|---|
| `id` | 16 hex | hash do endereço canônico (sem esquema, sem `utm_*` e afins). No `pncp_contrato`, hash do número de controle **mais** o retrato do contrato: muda quando o contrato muda |
| `fonte`, `origem` | string | o `id` da fonte no `radar.json` e `oficial` \| `imprensa` |
| `titulo`, `url` | string | como a fonte publicou; a URL sai sem parâmetros de rastreamento |
| `publicado_em` | ISO 8601 \| `null` | `null` quando a fonte não informa — a sonda `url_existe` nunca informa |
| `resumo_fonte` | string, até 300 caracteres | o trecho que a própria fonte oferece (`description` do feed). O corpo integral (`content:encoded`) **nunca** é lido |

**O lote classificado** (o que o agente entrega): `{"concurso", "itens": [{id, classe,
relevancia, confirmado_em_fonte_oficial, resumo, acao_sugerida?}]}`. Só o julgamento —
título, URL, data e fonte o gravador tira do item **pendente no estado**, pelo `id`.
`classe` ∈ `edital`, `retificacao`, `cronograma`, `banca`, `vagas`,
`conteudo-programatico`, `irregularidade`, `resultado`, `rumor`, `outro`; `relevancia` ∈
`alta`, `media`, `baixa`. Valor fora da lista recusa o lote inteiro.

**Estados de um item.** *Pendente* (coletado, ainda não gravado) → *visto*, com um
`destino`: `nota` (alta ou média: virou nota e linha), `descartado-baixa` (não virou nada,
só é lembrado) ou `confirmado-manual` (`--confirmar`). A passagem só acontece depois da
escrita; job interrompido encontra o item ainda pendente.

**Frontmatter da nota** (`itens/*.md`): `title`, `tipo: noticia-concurso`, `concurso`,
`classe`, `relevancia`, `origem`, `confirmado_em_fonte_oficial`, `fonte`, `url`,
`publicado_em`, `coletado_em`, `radar_id`, `data`, `data_atualizacao`, `status`, `tags`.

**Evento crítico** é `classe` ∈ {`edital`, `retificacao`, `irregularidade`} **com**
`relevancia: alta`. É o único que o job leva ao Log do Dia com linha própria.

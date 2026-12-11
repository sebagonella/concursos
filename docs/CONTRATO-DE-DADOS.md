# Contrato de dados entre as skills

As oito skills não se chamam. Elas se comunicam **pelo vault**: uma escreve
arquivos, a seguinte os lê. Esse acoplamento é de propósito — o usuário edita o
material entre as etapas, e um formato intermediário em memória o deixaria de fora.
(A `concurso-simula` importa código de duas outras — os leitores de prova da
`concurso-afere` e o `conteudo.py` da `concurso-planeja` — para não reler o que elas já
leem; os dados, também ela só troca pelo vault.)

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

concurso-radar ──> _COMUM/09-RADAR/   ──> publica (seção Radar, só leitura)

concurso-planeja ──> _PESSOAS/{PESSOA}/          ──> concurso-planeja (o planejador lê o
                     perfil.md (o que é da pessoa)   perfil, os check-ins e os planos da
                     checkins/<período>.md           própria pessoa, de todas as versões
                     planos/<período>.md + .json     do concurso); publica (a página de
                     00-PAINEL.md + .json (derivado) estudo, só de quem escreveu
                   + {CARGO}/10-ESTUDO/{PESSOA}/
                     perfil-do-cargo.md (inscrição)
                                                     `publicar_no_site:: sim` no perfil:
                                                     plano do período, painel e simulados)
concurso-planeja ──> {CARGO}/07-DISCURSIVA/temas-provaveis.md ──> concurso-planeja (um tema
                                                     por semana); publica (seção Discursiva)
lê: .meta.json (materias[].cargos_ids, banca, estrutura_prova, estrutura_prova_por_cargo
    [CARGO].objetiva, datas_chave.prova_data), os mapas (`## N. Título`), os assuntos
    (`topico_id`), as provas anteriores, as tags das notas do cargo, as faixas de fase do
    `config.yml` da concurso-prep, os simulados da pessoa (`simulados/SIM-NN/`:
    `simulado.json`, `resultado.json`, as linhas `causa-NN::` do `resultado.md`) e o `uso`
    das provas do banco de questões — por arquivo, sem importar código da concurso-simula

concurso-simula ──> _COMUM/11-BANCO-QUESTOES/      ──> concurso-simula (o vínculo e o
                    <prova>.json (uma por prova)       montador de simulado); prep (a
                    00-BANCO.md (derivado)             reconciliação lista o banco);
                                                       publica (conhece a pasta e não
                                                       publica)
concurso-simula ──> {CARGO}/10-ESTUDO/{PESSOA}/simulados/SIM-NN/ ──> concurso-simula (o
                    caderno.md, folha-de-respostas.md,    montador evita o que a pessoa
                    simulado.json, recortes/*.png,        já viu; o corretor lê a folha e
                    resultado.md + resultado.json         grava o resultado); planeja (o
                                                          plano aponta para o montado; o
                                                          painel lê o resultado e as causas);
                                                          publica (caderno, folha e resultado
                                                          na página de estudo, com a escolha
                                                          da pessoa; nunca os JSON)
lê: o caderno e o gabarito em 05-HISTORICO-CONCURSO/provas-anteriores/ (pela afere: a capa,
    o par prova × gabarito, a tabela do caderno e as anuladas), .meta.json
    (estrutura_prova_por_cargo[*].objetiva.materias[].nome → materia_id; a matriz do cargo
    para montar; a `correcao` do cargo para corrigir), os mapas (`## N. Título` → topico_id, pelo `conteudo.py` da
    concurso-planeja) e os planos da pessoa (a prova anterior que ela fez inteira)
```

Uma leitura que **não** existe, e é o engano comum: a `concurso-aprofunda` não abre
o `.meta.json`. O que ela lê são os mapas.

Outra que não existe: nenhuma skill **age** sobre o `09-RADAR/`. A `concurso-publica`
o exibe (linha do tempo e itens), e mais nada; o radar informa uma pessoa, e é ela
quem decide rodar a reconciliação — ver [Radar](#radar-09-radar).

Onde cada pasta e arquivo mora, quem escreve e o que vai para o site está na
[Árvore de um concurso](#árvore-de-um-concurso), logo abaixo.

---

## Árvore de um concurso

O que existe dentro de `CONCURSOS/{CONCURSO}/`, de ponta a ponta: quem escreve cada
pasta e arquivo, o que ele contém e se vai para o site. É a referência única — o
`SETUP-VAULT.md` desenha a árvore, o `SKILL.md` de cada skill detalha a parte dela, e
os dois apontam para cá.

Foi levantada **lendo o que cada skill escreve** (scripts e templates), não de
memória. O que não deu para confirmar no código está marcado como *não confirmado*,
com o motivo — é pendência, não fato.

**As duas primeiras tabelas são dado, não prosa.** O primeiro nível está declarado em
`ARVORE`, no `site_collector.py` da `concurso-publica`, e um teste compara as duas
tabelas com ela, linha a linha: caminho, quem escreve e o sim/não do site. Quem
acrescenta uma pasta muda os dois lugares na mesma PR. O que estiver no primeiro
nível de um concurso e **não** constar aqui entra em `avisos` no JSON do build
(nome e lugar) e não é publicado — o build segue.

### Na raiz do concurso

<!-- arvore:concurso -->
| Caminho | Quem escreve | O que contém | No site |
|---|---|---|---|
| `.meta.json` | `concurso-prep` | Metadata do concurso e o conteúdo programático integral (§1) | **não** — metadado; só o recorte do bloco `meta` do modelo chega à capa |
| `.notebooklm.json` | à mão | Configuração: as contas com quem o notebook é compartilhado. *Não confirmado:* o arquivo é criado por outra mudança, ainda fora deste código — o que se sabe é o nome e a natureza | **não** — configuração, nunca publicada |
| `00-INDICE.md` | `concurso-prep` | Índice do concurso para o Obsidian | **não** — a navegação do site é calculada |
| `00-DIFF-*.md` | `concurso-prep` | Relatório da reconciliação (`00-DIFF-PREVISTO-VS-OFICIAL.md`, `00-DIFF-RETIFICACAO.md`) | **não** — lê-se no vault, ao lado da versão anterior |
| `_COMUM/` | `concurso-prep` | O que vale para todos os cargos | **sim** — escopo: o hub `comum/` |
| `<CARGO>/` | `concurso-prep` | Uma pasta por cargo, em UPPERCASE (`EDAS-ADMINISTRACAO`) | **sim** — escopo: um hub por cargo |

Toda pasta da raiz que não seja oculta é lida como escopo. Arquivo solto fora desta
lista, e pasta em que nada foi reconhecido, viram aviso.

### No primeiro nível de um escopo (`_COMUM` ou um cargo)

<!-- arvore:escopo -->
| Caminho | Quem escreve | O que contém | No site |
|---|---|---|---|
| `00-INDICE.md` | `concurso-prep` | Índice da pasta para o Obsidian | **não** — a navegação do site é calculada |
| `00-DIFF-*.md` | `concurso-prep` | Relatório da reconciliação daquele cargo | **não** — lê-se no vault |
| `01-EDITAL/` | `concurso-prep` | O edital, o resumo dele, a análise da banca e, no concurso inaugural, o dossiê da base composta | **sim** — seção **Edital** |
| `02-CRONOGRAMA/` | `concurso-prep` | Cronogramas do cargo (macro, semanal; relativo no modo previsto) | **sim** — seção **Cronograma** |
| `03-MAPAS-MATERIAS/` | `concurso-prep` | Um mapa de matéria por `.md` (§2), do cargo | **sim** — aba Plano de cada matéria |
| `03-MAPAS-COMUNS/` | `concurso-prep` | O mesmo, para as matérias comuns a vários cargos (no `_COMUM`) | **sim** — aba Plano de cada matéria |
| `03-APROFUNDAMENTO/` | `concurso-aprofunda` | Uma pasta por matéria aprofundada (§3). A `concurso-afere` e a `concurso-notebooklm` também escrevem aqui dentro | **sim** — aba Estudo de cada matéria e as páginas de assunto |
| `04-MATERIAIS/` | `concurso-prep` | Bibliografia, canais, plataformas e as leis baixadas | **sim** — seção **Materiais** |
| `05-HISTORICO-CONCURSO/` | `concurso-prep` | Concursos anteriores, editais e provas; no concurso inaugural, os editais de referência | **sim** — seção **Histórico do concurso** |
| `06-SINERGIA/` | `concurso-prep` | Concursos parecidos e as provas deles | **sim** — seção **Sinergia** |
| `07-DISCURSIVA/` | `concurso-prep` | Guia da prova discursiva do cargo | **sim** — seção **Discursiva** |
| `08-TITULOS.md` | `concurso-prep` | Avaliação de títulos do cargo, quando o edital prevê. Arquivo solto, não pasta | **sim** — seção **Títulos** |
| `09-RADAR/` | `concurso-radar` | Notícias e atos oficiais do concurso (só no `_COMUM`) | **sim** — seção **Radar** |
| `10-ESTUDO/` | `concurso-planeja` | Uma inscrição por pessoa que estuda o cargo: o perfil do cargo e os simulados dela (o perfil, os planos e o painel moram em `_PESSOAS/`) ([Estudo por pessoa](#estudo-por-pessoa-10-estudo)) | **não** como seção — dado pessoal, fora da barra do cargo; vira a [página de estudo](#a-página-de-estudo-no-site) só de quem escreveu `publicar_no_site:: sim` no perfil |
| `11-BANCO-QUESTOES/` | `concurso-simula` | O banco de questões das provas anteriores: um JSON por prova e o resumo `00-BANCO.md` (só no `_COMUM`; [Banco de questões](#banco-de-questões-11-banco-questoes)) | **não** — lê-se no vault; a página de simulado ainda não existe |
| `99-Status.md` | `concurso-prep` | Checklist global de progresso do cargo | **não** — é lido (os checkboxes entram na barra de tarefas do escopo), não vira página |

Nomes ocultos (começam com `.`) e backups não são conteúdo nem estrutura: ficam de
fora sem aviso. Pasta de layout anterior que ainda guarde matéria
(`{CARGO}/{materia}/assuntos/…`) é publicada como matéria, e também não avisa.

### Dentro de cada pasta

Regra geral de uma **seção** (`01`, `02`, `04` a `09`): a varredura é recursiva; todo
`.md` vira documento (uma página) e todo outro arquivo vira anexo (copiado para
`arquivos/`, com a subpasta preservada). Ficam de fora, sem aviso: `00-INDICE*.md`,
`.json` (dado de trabalho), backups, temporários e tudo o que estiver sob nome oculto.
Os anexos saem **agrupados por subpasta**, e dois `.md` de mesmo nome em subpastas
diferentes ganham slugs distintos — nome de arquivo repete entre subpastas.

| Caminho | Quem escreve | O que contém | No site |
|---|---|---|---|
| `01-EDITAL/edital-original.pdf` · `edital-proxy.pdf` | `concurso-prep` | O edital (o anterior, como proxy, no modo previsto) | sim — anexo |
| `01-EDITAL/edital-resumo.md` · `cronograma-oficial.md` · `analise-banca.md` | `concurso-prep` | Templates `edital-resumo`, `cronograma-oficial`, `analise-banca` | sim — documentos |
| `01-EDITAL/dossie-evidencias.md` | `concurso-prep` (o agente, do template `dossie-base-composta.md.tpl`) | Dossiê do concurso inaugural: certo, provável, especulativo | sim — documento |
| `01-EDITAL/base-composta.json` | `concurso-prep` (`compor_base.py --out`) | A base composta, no contrato da Etapa 2 | não — dado de trabalho |
| `01-EDITAL/certos.json` · `equivalencias.json` | o agente da `concurso-prep` | Entradas do `compor_base.py` (`--certos`, `--equivalencias`). O `equivalencias.json` é lido também pelo `diff_editais.py` na reconciliação: com a V1 dada como pasta, ele procura `*/01-EDITAL/equivalencias.json` e usa se houver exatamente um. *Não confirmado* para o `certos.json`: o `SKILL.md` dá o nome, mas a pasta não é fixada por código — é onde a árvore do ensaio da ANPD o tem | não — dado de trabalho |
| `01-EDITAL/documentos-oficiais/*.pdf` | posta à mão (ou por script avulso) na versão prevista; na reconciliação, `concurso-prep` (`reconciliar.py`) a copia para a versão oficial | Atos do próprio concurso (portaria de autorização, contrato da banca, termo de referência) | sim — anexos, no grupo **Documentos oficiais** |
| `02-CRONOGRAMA/cronograma-macro.md` · `cronograma-semanal.md` · `cronograma-relativo.md` | `concurso-prep` | O relativo substitui os de data no modo previsto | sim — documentos |
| `03-MAPAS-*/{NN}-{materia}.md` | `concurso-prep` (agente `materia-mapper`) | O mapa de uma matéria (§2) | sim — aba Plano; os itens entram nas tarefas |
| `03-MAPAS-*/00-INDICE.md` | `concurso-prep` | Índice dos mapas, para o Obsidian | não |
| `04-MATERIAIS/livros-recomendados.md` · `canais-youtube.md` · `plataformas-questoes.md` · `pendencias-material.md` | `concurso-prep` (agente `material-collector`) | Referências, sem reprodução de conteúdo | sim — documentos |
| `04-MATERIAIS/leis-baixadas/*.md` · `*.pdf` | `concurso-prep` | Cada norma em Markdown e em PDF | sim — documentos e anexos, no grupo **Leis baixadas** |
| `05-HISTORICO-CONCURSO/concursos-anteriores.md` | `concurso-prep` (agente `historico-researcher`) | Histórico do órgão | sim — documento |
| `05-HISTORICO-CONCURSO/editais-anteriores/*.pdf` · `provas-anteriores/*.pdf` | `concurso-prep`; em `provas-anteriores/` ficam também o caderno e o gabarito que a `concurso-afere` mede | Editais e provas do próprio órgão | sim — anexos, um grupo por subpasta |
| `05-HISTORICO-CONCURSO/editais-de-referencia/*.pdf` | `concurso-prep` (modo base composta) | Editais de órgãos análogos, da mesma banca | sim — anexos, no grupo **Editais de referência** |
| `05-HISTORICO-CONCURSO/editais-de-referencia/*.parsed.json` | o agente `edital-parser`. *Não confirmado:* o caminho de saída é combinado na chamada, não fixado por código — é onde a árvore do ensaio os tem | Cada edital de referência no contrato da Etapa 2 | não — dado de trabalho |
| `05-HISTORICO-CONCURSO/00-AFERICOES.md` | *não confirmado:* o `SKILL.md` da `concurso-afere` o cita como hub, mas nenhum script o escreve | Que provas já foram aferidas | sim, se existir — documento |
| `06-SINERGIA/concursos-similares.md` · `provas-baixadas/*.pdf` | `concurso-prep` (agente `sinergia-finder`) | Concursos com matérias em comum e as provas deles | sim — documento e anexos |
| `07-DISCURSIVA/guia-discursiva.md` | `concurso-prep` | Template `discursiva` | sim — documento |
| `07-DISCURSIVA/temas-provaveis.md` | `concurso-planeja` (`temas.py gravar`; quem escolhe os temas é o agente, quem valida e escreve é o script) | Os temas prováveis da discursiva do cargo, cada um com o id e a base declarada ([Temas da discursiva](#temas-da-discursiva)) | sim — documento da seção Discursiva |
| `09-RADAR/00-LINHA-DO-TEMPO.md` | `concurso-radar` (`radar_gravar.py`, só acrescentando) | Uma linha por item de relevância alta ou média | sim — documento, a um clique da seção Radar |
| `09-RADAR/itens/AAAA-MM-DD-<slug>.md` | `concurso-radar` (`radar_gravar.py`, só criando) | Uma nota por item, com frontmatter (`classe`, `relevancia`, `confirmado_em_fonte_oficial`, `fonte`, `url`, `publicado_em`) | sim — a lista da seção Radar sai do frontmatter; cada nota tem página |
| `09-RADAR/radar.json` | à mão (ou `--configurar`) | Configuração: termos e fontes | não — configuração |
| `09-RADAR/.radar-estado.json` · `.radar-classificado.json` · `.radar-ultimo-resultado.json` | `concurso-radar` | Estado do coletor, o último lote do agente e o último resultado do gravador | não — estado |
| `10-ESTUDO/equivalencias.json` | `concurso-planeja` (`continuidade.py`, com simulação; quem decide o par provável é o agente ou a pessoa) | Na versão viva, o par de cada tópico de cada versão anterior: `de.<VERSÃO>.topicos["materia/topico"] = {para, confianca: certo\|provavel\|sem_par, criterio, origem?}`. Só o `certo` traduz o histórico. Lido **pelo arquivo** também pela `concurso-aprofunda` (`transportar_aprofundamento.py`), que troca o `topico_id` de cada assunto copiado para a oficial — sem importar código da planeja | **nunca** |
| `10-ESTUDO/{PESSOA}/perfil-do-cargo.md` | `concurso-planeja` (`iniciar_pessoa.py` cria; `perfil.py preencher` grava as respostas do cargo) | A inscrição da pessoa no cargo: as respostas do cargo (banca, concursos anteriores, meta) e a tabela de matérias | **nunca** — dado pessoal; a nota existir é o que faz a pessoa ter página no cargo |
| `_PESSOAS/{PESSOA}/perfil.md` | `concurso-planeja` (`iniciar_pessoa.py` cria; `perfil.py preencher` grava as respostas) | O perfil da pessoa: rotina, tempo, como estuda, simulados, discursiva, site, em linhas `campo:: valor` | **nunca** — dado pessoal; só a linha `publicar_no_site::` é lida, para decidir se a pessoa tem página |
| `_PESSOAS/{PESSOA}/checkins/*.md` | `concurso-planeja` (`checkin.py`) | O tempo de cada dia e o que foi feito do plano anterior | **nunca** |
| `_PESSOAS/{PESSOA}/planos/<período>.md` · `.json` | `concurso-planeja` (`planejar.py`) | O plano do período e o que é cada item; o `.json` diz o `concurso` e o `cargo` do plano | com o `sim` da pessoa, o `.md` do período em curso vira a seção Plano da página dela no cargo do plano; o `.json` é só lido |
| `_PESSOAS/{PESSOA}/00-PAINEL.md` · `00-PAINEL.json` | `concurso-planeja` (`painel.py`, refeito a cada plano) | O painel da pessoa, derivado dos planos e dos check-ins dela; o `.json` traz os mesmos números para a automação | com o `sim` da pessoa, a nota vira a seção Painel e o `.json` dá as barras; sem ele, não |
| `10-ESTUDO/{PESSOA}/simulados/SIM-NN/` | `concurso-simula` (`montar_simulado.py` cria; `corrigir_simulado.py` transcreve na folha e grava o resultado) | Um simulado da pessoa: caderno (e o `caderno.pdf`, do `caderno_pdf.py`, para mandar por mensagem), folha de respostas, `simulado.json`, os recortes da prova original e, depois de corrigido, o resultado ([Simulado](#simulado-10-estudopessoasimulados)) | com o `sim` da pessoa, `caderno.md`, `folha-de-respostas.md` e `resultado.md` viram páginas e os recortes são copiados; os `.json`, nunca |

Dentro de `03-APROFUNDAMENTO/` a regra é outra — não é seção, é a matéria:

| Caminho | Quem escreve | O que contém | No site |
|---|---|---|---|
| `{materia}/00-INDICE-{MATERIA}.md` | `concurso-aprofunda` | Índice da matéria | não vira página — é lido (o nome da matéria), e o wikilink para ele leva à página dela |
| `{materia}/00-COBERTURA-LIVRO.md` | `concurso-aprofunda` (`book_coverage.py`) | O que no livro está fora do edital | sim — bloco "Cobertura desta matéria" |
| `{materia}/00-PENDENCIAS-FORA-DO-LIVRO.md` · `00-GUIA-NOTEBOOKLM.md` | *não confirmado:* nenhum script nem `SKILL.md` atual os escreve; a `concurso-publica` os lê quando existem (material de versões anteriores) | O que o edital pede e o livro não tem; a ordem sugerida dos assuntos | o primeiro, sim — no bloco de cobertura; o segundo é só lido (prioridade de cada assunto) |
| `{materia}/COMO-A-BANCA-COBRA-{MATERIA}.md` | `concurso-aprofunda` | A bússola da banca | sim — recolhida, no topo da aba Estudo |
| `{materia}/00-AFERICAO-{MATERIA}[--sufixo].md` | `concurso-afere` (`build_afericao.py`) | O material medido contra a prova real | sim — recolhida, na aba Estudo |
| `{materia}/mapa-localizacao.json` | `concurso-aprofunda` (`book_index.py`) | Onde cada assunto está no livro | não — dado de trabalho |
| `{materia}/mapa-aliases.json` | à mão (opcional) | O link fino tópico do mapa → assuntos | não — é lido |
| `{materia}/assuntos/{assunto}/{nivel}--{fonte}[+{fonte2}]/` | `concurso-aprofunda` | Um aprofundamento do assunto; vários convivem lado a lado | sim — uma aba na página do assunto |
| `…/{assunto}--{nivel}--{fonte}--{CONCURSO}.md` | `concurso-aprofunda` | O resumo próprio (§3) | sim — o corpo da aba |
| `…/flashcards-{…}.md` | `concurso-aprofunda` (`flashcards_gen.py`) | Baralho do Obsidian, com o histórico de revisão dentro | sim — o quiz |
| `…/flashcards-{…}.csv` · `cards.json` | `concurso-aprofunda` | Baralho do Anki e o insumo do gerador | não |
| `…/_fonte-notebooklm.md` | `concurso-aprofunda` (`notebooklm_pack.py`) | O pacote do NotebookLM (§4) | sim — a página do pacote e os links dos recursos |
| `…/_notebooklm-estado.json` | `concurso-notebooklm` (`executor.py`) | Sidecar com o estado da execução | não — estado |
| `…/` mídia baixada (`podcast-*`, `video-*`, `report-*.md`, …) | `concurso-notebooklm`, ou baixada à mão | Recurso em arquivo, do formato anterior ao link | não — contada em `midia_local_ignorada` |

### O que nunca é conteúdo

| O quê | Como se reconhece | No JSON do build |
|---|---|---|
| **Backup** | `*.bak`, `*.bak.md`, `*.N.bak`, `*.N.bak.md` — ao lado do arquivo, em qualquer pasta | contado em `backups_no_conteudo` (`arquivos`, `bytes`) |
| **Estado e sidecar** | nome oculto (`.radar-estado.json`) ou `_notebooklm-estado.json` | — |
| **Configuração** | `.notebooklm.json`, `09-RADAR/radar.json` | — |
| **Dado de trabalho** | qualquer `.json` dentro de uma seção; `mapa-localizacao.json`, `cards.json` | — |
| **Mídia baixada** | os prefixos do `CATALOGO_MIDIAS`, nas pastas de aprofundamento | contada em `midia_local_ignorada` |
| **Arcabouço não preenchido** | `.md` que ainda tenha `{MARCADOR}` de template | listado em `descartados_placeholder` |

### Fora da pasta do concurso

`CONCURSOS/_PESSOAS/{PESSOA}/` é da `concurso-planeja` (desde a 0.10.0): o perfil, os
check-ins, os planos e o painel de uma pessoa, em qualquer concurso que ela estude
([Estudo por pessoa](#estudo-por-pessoa-10-estudo)). O `_` no começo a tira da lista de
concursos de toda skill que varre `CONCURSOS/`.

`CONCURSOS/.logs/` é da `concurso-prep`: `execucao-{TIMESTAMP}.log` e, por concurso,
`{ORGAO}_{ANO}/downloads-falhos.md`, `downloads-suspeitos.md` e `pendencias.md`. Fica
ao lado das pastas de concurso, não dentro delas — o site, que recebe um
`--concurso-dir`, nunca a vê.

---

## 1. `.meta.json` — a metadata do concurso

Fica na raiz da pasta do concurso. **JSON, não YAML** — decisão travada, porque o
motor de diff precisa do conteúdo programático integral e YAML aninhado a essa
profundidade é frágil de editar à mão.

| Campo | Tipo | Quem escreve | Quem lê |
|---|---|---|---|
| `orgao`, `orgao_sigla`, `ano`, `banca` | string / int | prep | publica (`meta`), afere (banca) |
| `modo` | `oficial` \| `previsto` | prep | afere (ressalva de tautologia), publica |
| `edital_proxy_ano` | int, só no previsto montado sobre o edital anterior | prep | publica (a capa diz de que ano são vagas, salário e questões) |
| `edital_hash` | string SHA-256 | prep | prep (detecta edital alterado) |
| `materias[].nome` / `.materia_id` / `.tipo` | string | prep | prep (diff), publica |
| `materias[].topicos[]` | lista de string | prep | prep (**motor de diff**) |
| `materias[].cargos_ids[]` | lista, `^[A-Z0-9-]+$` | prep | prep, publica |
| `estrutura_prova.objetiva.total_questoes` | int | prep | prep (diff), publica |
| `estrutura_prova.discursiva` | `{"presente": bool, "tipo"?: str}` | prep | prep (diff) |
| `estrutura_prova.titulos` | `{"presente": bool}` | prep | prep (diff) |
| `estrutura_prova_por_cargo` | `{SIGLA: {discursiva, titulos, objetiva?}}` | prep | prep (diff **por cargo**: só `discursiva` e `titulos`) |
| `estrutura_prova_por_cargo[SIGLA].objetiva` | `{materias: [{materia_id, nome, questoes, valor_questao, bloco, fonte}], total_questoes, total_pontos, origem, gravado_em}` — a matriz da prova do cargo; `fonte` ∈ `cargos_gerados`, `blocos`, `materias` | prep (`matriz_prova.py`; cargo incompleto não é gravado) | planeja (peso de cada matéria no plano da pessoa); simula (quantas de cada matéria no simulado) |
| `estrutura_prova_por_cargo[SIGLA].correcao` | `{tipo: multipla_escolha\|certo_errado, alternativas?, penalidade_por_erro (0 a 1, fração do valor da questão), minimos: [{escopo: total\|bloco\|materia\|cada_bloco\|cada_materia, alvo?, percentual \| maior_que_pontos}], fonte?, origem, gravado_em}` — a regra de correção da objetiva; `alvo` é o nome do bloco ou o `materia_id`, e tem de estar na matriz do cargo. Ao lado de `objetiva`, que o `matriz_prova.py` reescreve inteira | prep (`correcao_prova.py`, a partir da regra que o agente escreve lendo `criterios_eliminacao`) | simula (o corretor de simulado) |
| `cargos_validados[]` | lista de objeto | prep | publica (vagas/salário multi-cargo) |
| `datas_chave.prova_data` | `YYYY-MM-DD` | prep | prep (diff), publica |
| `pasta` | string | prep (versão leve) | prep (validador: tem de ser o nome da pasta) |
| `base_previsao` | `composta` | prep (`compor_base.py`) | prep (validador: confere `confianca`, `fonte_certa`, `referencias`) |
| `base_composta_sha256` | string SHA-256 dos bytes de `01-EDITAL/base-composta.json` | prep (versão leve) | prep (validador) |
| `gerado_sem[]` | lista de rótulo: `mapas de matéria`, `cronograma`, `análise de banca`, `pasta do cargo`, `sinergia` | prep (versão leve) | prep (validador: não cobra o declarado, e confere a declaração) |
| `estrutura_prova.estimada` | bool | prep (`compor_base.py`) | prep (diff: divergência vira "estimativa não confirmada") |
| `versao` | rótulo: `V1-PREVISTO`, `V2-OFICIAL`, `V3-RETIFICADO` | prep (`reconciliar.py`; a versão leve já nasce com `V1-PREVISTO`) | prep (`versoes.py`, validador); publica (etiqueta `retificado`) |
| `reconciliado_de` | nome da pasta **irmã** que esta versão substitui | prep (`reconciliar.py`) | prep (`versoes.py`: a versão viva é a que nenhuma irmã declara aqui; validador); radar (qual radar roda); publica (etiquetas `oficial` e `substituído`, aviso da capa) |
| `data_reconciliacao` · `reconciliacao` | `YYYY-MM-DD` · contagem do diff (matérias, confirmadas, tópicos mantidos/alterados/…) | prep (`reconciliar.py`) | — (registro) |
| `datas_previstas` | `{chave: YYYY-MM-DD}` — `edital`, `prova_objetiva_e_discursivas` ou as chaves de `datas_chave` | prep (versão leve) | prep (diff: estimativas conferidas) |

**A pasta nunca é renomeada; a versão é metadado.** Na reconciliação a versão oficial
nasce em pasta nova, ao lado (`{ORGAO}_{ANO}`), e a prevista fica onde está. Quem liga as
duas é `reconciliado_de`, e quem responde "qual é a versão viva?" é `versoes.py` — nunca
o sufixo do nome. `reconciliar.py` é o único que grava esses campos, e o que ele faz com
cada parte da pasta anterior é fixo:

| Da pasta anterior | Na reconciliação |
|---|---|
| `.notebooklm.json`, `01-EDITAL/documentos-oficiais/`, `04-MATERIAIS/leis-baixadas/`, `05-HISTORICO-CONCURSO/provas-anteriores/` | **copiado** como está (é do concurso e continua valendo). Copia se ausente; igual = nada; diferente = conflito, e fica o da pasta nova. Os `00-INDICE.md` não são copiados: a skill os regera |
| `01-EDITAL/dossie-evidencias.md`, `base-composta.json`, `certos.json`, `equivalencias.json`, `edital-proxy.pdf`, `05-HISTORICO-CONCURSO/editais-de-referencia/`, `editais-anteriores/` | **fica só na anterior** (é a base da previsão); o `00-DIFF` da nova aponta para lá |
| mapas, cronograma, índices, sinergia, discursiva, títulos, `99-Status.md` | **regerado** do edital oficial pela skill, na pasta nova |
| `03-APROFUNDAMENTO/` | **não é desta skill**: continua na anterior até a `concurso-aprofunda` levar (`transportar_aprofundamento.py`, por cópia, depois do `continuidade.py` de cada cargo; as aferições ficam na anterior); o relatório lista como pendência, com os comandos |
| `09-RADAR/` | **não é desta skill**: continua na anterior — e rodando — até a `concurso-radar` levar (`radar_transportar.py`); o relatório traz o comando |
| `{CARGO}/10-ESTUDO/` | **não é desta skill**: a inscrição de cada pessoa fica na anterior; na nova o perfil do cargo nasce pela `concurso-planeja` (`iniciar_pessoa.py --copiar-respostas-de`), e o relatório lista as pessoas com o comando de cada uma. A pasta da pessoa (`_PESSOAS/`) não é de versão nenhuma e não muda |
| `_COMUM/11-BANCO-QUESTOES/` | **não é desta skill**: fica na anterior; na nova ele nasce pela `concurso-simula` (`extrair_banco.py`, das provas copiadas, com o uso que cada uma tinha), e o vínculo aos tópicos é refeito sobre os mapas oficiais; o relatório traz um comando por prova |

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
| `notebooklm_midias_migradas` | a migração das mídias antigas (`migrar_recursos_notebooklm.py`, aprofunda 0.20.0) — lista separada por vírgula, ex.: `"audio,video"`; só entram recursos da tabela, e o que já tinha link fica de fora | aprofunda (`registrar_recurso.py`: quando todas têm link, `conferir` vira `criado`); notebooklm (a mesma transição, e recurso listado conta como **já feito**: não é gerado de novo) |
| `notebooklm_midias_obsoletas` | aprofunda (`ampliar_aprofundamento.py`) — os recursos que tinham link quando a fonte foi acrescentada | ninguém por código: é aviso para quem abre o pacote |
| `notebooklm_fontes_subidas` / `_faltando` | notebooklm | ninguém por código: é o registro, para quem abre o pacote, de com que fontes os recursos foram gerados |
| `arquivo_podcast` / `_mapa_mental` / `_video` / `_report` | **ninguém, desde a aprofunda 0.21.0** — só existem em pacote antigo, ainda não regenerado | notebooklm, **só** em pacote antigo, para achar pelo nome exato a mídia baixada que ainda está na pasta; sem eles vale o nome da convenção. A publica não lê |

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

Chaves de topo: `concurso`, `dir`, `meta`, `substituido_por`, `escopos[]`, `cargos[]`
(alias de compatibilidade), `descartados_placeholder[]`, `baralhos_sem_cartao[]`,
`avisos[]`, `midia_local_ignorada`, `backups_no_conteudo`, `resumo`.

- **Versão do concurso** — `meta.modo`, `meta.versao` e `meta.reconciliado_de` vêm do
  `.meta.json`; `substituido_por` é o nome da pasta irmã que declara este concurso em
  `reconciliado_de` (ou `null`). É disso que saem as etiquetas `previsto`, `oficial`,
  `retificado` e `substituído` do índice e o aviso da capa — **nunca do sufixo do nome
  da pasta**, que não muda na reconciliação. Os quatro vão também para o manifesto
  (`.concurso.json`), de onde o índice raiz os lê; só manifesto antigo, sem esses
  campos, cai no nome.

- **`avisos[]`** — o que ficou de fora e alguém precisa saber, uma frase por caso:
  endereço do NotebookLM que não passou na conferência (§4: onde está, em que chave e
  por quê — não virou botão) e pasta ou arquivo do primeiro nível que não consta da
  [Árvore de um concurso](#árvore-de-um-concurso) (nome e lugar — não foi publicado).
- **`midia_local_ignorada`** — `{arquivos, bytes, pastas[]}`: a mídia baixada que
  ainda está nas pastas de aprofundamento. Não é copiada nem ganha rota.
- **`backups_no_conteudo`** — `{arquivos, bytes}`: os backups ao lado do conteúdo
  (`*.bak`, `*.bak.md`, `*.N.bak`, `*.N.bak.md`), em qualquer pasta do concurso. Nunca
  são publicados; a contagem é só para se saber quanto disso o vault carrega.

As três vão também no JSON que o `site_builder.py` imprime ao terminar.

Em cada seção (`escopos[].secoes[]`), `documentos[]` e `anexos[]` trazem `subpasta` (de
onde vieram, relativa à seção) e `grupo` (o rótulo dela). O `slug` de um documento é
único dentro da seção: o da raiz fica limpo, o homônimo de subpasta leva o nome dela.
Na seção de `modo: "radar"`, cada documento de `itens/` traz ainda `radar`: `{data,
classe, relevancia, critico, confirmado, origem, fonte, url}`, lido do frontmatter da
nota — `url` é `null` quando não é `http(s)`.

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
- **`estudo[]`** — as pessoas do escopo que escreveram `publicar_no_site:: sim`, cada uma
  `{pasta, slug, nome, dir, painel, dados, plano, simulados[]}` ([a página de
  estudo](#a-página-de-estudo-no-site)). Fica **fora** de `progresso_tarefas`: o progresso é
  de cada pessoa.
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
consumidor automático que **aja** sobre ele, e isso é decisão: o radar só informa. Aqui o
contrato é **interno à skill** — entre o coletor, o agente e o gravador — e vale
registrá-lo pelo mesmo motivo do resto deste documento: os nomes de campo são o que impede
uma metade de inventar o que a outra não produz.

A `concurso-publica` **exibe** a pasta, só leitura: a seção Radar lista os itens pelo
frontmatter da nota (`title`, `classe`, `relevancia`, `confirmado_em_fonte_oficial`,
`fonte`, `url`, `publicado_em`) e publica a linha do tempo e cada nota como página. Esses
campos passaram a ter um leitor fora da skill — mudá-los é mudar o site. O `radar.json` e
os três arquivos de estado nunca são publicados (ver
[Árvore de um concurso](#árvore-de-um-concurso)).

| Arquivo | Quem escreve | Quem lê |
|---|---|---|
| `radar.json` | o humano (ou `--configurar`, com confirmação) | coletor, gravador (`concurso`, `tags`) |
| `.radar-estado.json` | coletor (pendentes, erro por fonte) e gravador (vistos) | os dois |
| `.radar-classificado.json` | o agente | gravador |
| `.radar-ultimo-resultado.json` | gravador | `radar-headless.sh` (o agente gravou? houve evento crítico?) |
| `00-LINHA-DO-TEMPO.md` | gravador, **só acrescentando no fim** | o humano; o coletor (a marca `<!-- radar:ID -->` vale como "já visto") |
| `itens/AAAA-MM-DD-<slug>.md` | gravador, **só criando** | o humano; o gravador (`radar_id`, para não duplicar) |

**Reconciliação.** A pasta do concurso não é renomeada; a versão nova nasce ao lado. Quem leva
o radar para ela é o `radar_transportar.py`, que escreve `radar.json`, `.radar-estado.json`,
`00-LINHA-DO-TEMPO.md` e `itens/*.md` **na pasta nova**, trocando o nome do concurso (`concurso:`,
alvo dos links, `title`) e as tags `concurso/…` pelas da pasta nova. Na anterior não escreve nada;
o lote e o último resultado não são levados. O radar vivo de uma cadeia de versões é o da versão mais
nova que tem `radar.json` (`radar_comum.substituido_por`): antes do transporte é a anterior,
depois é a nova, e nunca as duas.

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

---

## Estudo por pessoa (`10-ESTUDO`)

Escrito pela `concurso-planeja` em duas pastas (desde a 0.10.0; ADR de 08/12/2026):

- `CONCURSOS/_PESSOAS/{PESSOA}/` — o que é da pessoa em qualquer concurso: `perfil.md`,
  `checkins/`, `planos/`, `00-PAINEL.md` e `.json`. O tempo do dia é um só, e por isso o
  check-in e o plano também.
- `{CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/` — a **inscrição** no cargo: `perfil-do-cargo.md`
  (o nível nas matérias dele, a banca, a meta) e `simulados/`. A nota existir é a pessoa
  estar inscrita; só contam as versões vivas. Inscrita em mais de um cargo, o check-in e o
  plano juntam todas as inscrições (desde a planeja 0.11.0; entre a 0.10.0 e ela, a pessoa
  era recusada com `varios_cargos`).

Até a 0.9.x tudo morava na inscrição; o `migrar_pessoa.py` leva essa pasta para o formato
novo, e a `concurso-publica` avisa e não publica a pessoa que ainda está no formato antigo.

Existe porque as caixas de marcar das notas de conteúdo são de
uma pessoa só, e duas pessoas podem estudar o mesmo cargo: o progresso de cada uma mora
na pasta dela, e **nenhuma skill lê ou soma** essas caixas fora dela (a `concurso-publica`
só mostra a pasta de quem escolheu, numa página própria e fora da barra do cargo; ver a
[árvore](#no-primeiro-nível-de-um-escopo-_comum-ou-um-cargo) e
[a página de estudo](#a-página-de-estudo-no-site)).

`{PESSOA}` é um apelido em UPPERCASE (`^[A-Z0-9][A-Z0-9-]*$`). O nome real fica só no vault.

**O perfil** é o questionário respondido, em duas notas. Cada pergunta tem um dono
(`Campo.dono`, no `perfil.py`) e mora na nota dele; a leitura junta as duas
(`perfil.ler_juntos`). O frontmatter:

| Campo | `_PESSOAS/{PESSOA}/perfil.md` | `{CARGO}/10-ESTUDO/{PESSOA}/perfil-do-cargo.md` |
|---|---|---|
| `tipo` | `perfil-de-estudo` | `perfil-do-cargo` |
| `status` | `pendente` enquanto há pendência; `ativo` quando completo | o mesmo, para a nota |
| `pessoa`, `concurso`, `cargo` | só `pessoa` | as três pastas |
| `questionario_versao` | inteiro; muda quando uma pergunta muda de sentido (3 desde a 0.10.0: cada nota numera as próprias perguntas) | o mesmo |
| `data`, `data_atualizacao`, `tags` | as do vault, com `area/carreira` e `concurso/estudo` | as do vault; as tags de concurso e de cargo são as das notas vizinhas, mais `area/carreira` e `concurso/estudo` |

Nota sem `tipo` de um dono só (`perfil.md` com `cargo:` no frontmatter) é o formato
anterior à 0.10.0.

No corpo, **o contrato são só duas formas de linha** — o resto da nota é da pessoa:

- `campo:: valor` — uma por pergunta. O valor fica como a pessoa escreveu; a leitura
  (`perfil.py ler`) normaliza. Os campos e as opções estão em `CAMPOS`, no `perfil.py`.
- `| Nome <!-- materia:<materia_id> --> | nível | gosta |` — a tabela de matérias do cargo
  (`materias[].cargos_ids` do `.meta.json`), só no perfil do cargo. Nível de 0 a 3; gosta,
  sim ou não.

A leitura devolve `respostas` (valores canônicos: listas para escolha múltipla, inteiro
para o número de semanas, pares de datas ISO para `datas_sem_estudo`), `materias`,
`pendencias` (campo ou matéria e o problema) e `completo`. Valor fora das opções é
pendência, nunca chute.

`publicar_no_site::` (desde o questionário 2) é a exceção ao "valor como a pessoa
escreveu": opcional, gravado sempre na forma canônica (`sim` ou `não`), porque quem o lê é
outra skill — a `concurso-publica`, que só publica com `sim` e não tem a lista de
sinônimos. Linha ausente (perfil do questionário 1) ou em branco é **não**. O
`perfil.py preencher` acrescenta a linha que falta num perfil anterior, no fim da seção
dela, sem tocar nas respostas dadas.

**O check-in** (`checkins/AAAA-MM-DD--AAAA-MM-DD.md`, um por período, de 1 a 28 dias; o nome
e o frontmatter dizem o mesmo período, e períodos não se cruzam) é a entrada de cada plano.
Frontmatter: `tipo: checkin-de-estudo`, `status` (`pendente` → `respondido`), `pessoa`,
`concurso`, `cargo` (os da inscrição), `inicio`, `fim`, `plano_anterior` (o nome do plano cujos itens ele
lista, ou vazio), `plano_anterior_versao` (só quando o plano é de uma versão anterior do
concurso: o concurso dele, desde a planeja 0.8.0), `checkin_versao`, `data`, `data_atualizacao`,
`tags`. Com mais de uma inscrição (0.11.0), `concurso` e `cargo` dão lugar a `inscricoes`
(`CONCURSO/CARGO` de cada uma) e a `divisao_entre` (os rótulos dos concursos que a pergunta
`divisao::` aceita: a sigla do órgão, ou o nome da pasta quando duas siglas se repetem). No
corpo, o contrato:

- `| dia <!-- dia:AAAA-MM-DD --> | tempo | horário |` — uma linha por dia. O tempo é o que a
  pessoa escreveu (`1h30`, `50 min`, `0`); a leitura dá minutos, e o que não se entende é
  pendência.
- `N. descrição <!-- item:AAAA-MM-DD.N -->` — a lista do plano anterior, numerada, com o id.
- `feitos::` (os números da lista, `todos` ou `nenhum`; em branco = marcou no plano),
  `rever::` e `mudou::` (texto livre, opcionais).
- `divisao::` (só com mais de um concurso; opcional) — `RÓTULO N%` para cada concurso de
  `divisao_entre`, somando 100. Em branco, a divisão é automática; a que não fecha é
  recusada (`divisao_invalida`).

**O plano** (`planos/AAAA-MM-DD--AAAA-MM-DD.md` e `.json`, o mesmo período do check-in) é
gravado pelo `planejar.py` e nunca regerado por cima de caixa marcada. O `.md` é o que a
pessoa lê e marca: um item por linha, `- [ ] … <!-- plano:AAAA-MM-DD.N -->`. O `.json` diz
o que é cada item, e é o que o próximo plano lê:

| Campo do item | Valor |
|---|---|
| `id` | `AAAA-MM-DD.N` — o dia e a ordem no dia; o mesmo do comentário no `.md` |
| `data`, `minutos` | o dia planejado e a duração |
| `tipo` | `estudo`, `revisao`, `simulado`, `correcao`, `revisao_pedida`, `discursiva` |
| `resumo` | a descrição curta, que o check-in seguinte lista |
| `materia_id`, `unidade` | (estudo, revisão) a unidade é `materia_id/topico_id[/assunto]` |
| `topico_id`, `assunto` | (estudo) o tópico do mapa e o assunto aprofundado, ou `null` |
| `etapa` | (revisão) 1, 7 ou 30 |
| `prova` | (simulado) o nome do PDF da prova anterior usada, ou `null` |
| `simulado` | (simulado, correção) o `SIM-NN` montado pela concurso-simula para o qual o item aponta, ou `null` (a montar, ou prova anterior em PDF); o `SIM-NN` que tem `resultado.json` faz o item contar como feito |
| `tema_id`, `tema` | (discursiva) o id e o título do tema de `temas-provaveis.md`; ausentes quando o cargo não tem a nota |
| `concurso`, `cargo` | só no plano de mais de uma inscrição: de qual delas é o item (a revisão pedida não tem) |

Além dos itens: `planejador_versao` (4 desde a 0.11.0; 3 desde a 0.4.0), `pessoa`,
`concurso`, `cargo`, `inicio`, `fim`, `data`, `entradas` (o SHA-256 do perfil, do check-in e
das orientações, e a data da matriz), `fase` e o `ciclo` e as `pendencias` do período.

No plano de **mais de uma inscrição**, `concurso`, `cargo` e `fase` são `null`, e vêm
`inscricoes[]` (`{concurso, cargo, rotulo, fatia, minutos_neste_plano, fase,
matriz_gravada_em}`) e `divisao` (`automatica` ou `declarada`); cada entrada do `ciclo` leva
`concurso` e `cargo`. A unidade é `(concurso, unidade)`: no mesmo concurso, a do `_COMUM`
conta nos dois cargos; entre concursos, a mesma chave são duas unidades.

`fase` é `null` sem `datas_chave.prova_data`, ou `{nome, numero, de, inicio, fim, faixa,
prova, faltam_dias, muda_em?}`: a fase do primeiro dia do período, com as faixas de
`cronograma.fases` do `config.yml` da concurso-prep (lidas de lá) aplicadas ao horizonte que
vai do **primeiro plano da pessoa** até a prova. Nesta versão ela informa e não muda o ciclo.

O `.md` pode ter, antes dos dias, a seção `## Orientações do período`: o recado curto que o
agente escreveu (`--orientacoes`; até 12 linhas e 1.500 caracteres, sem título, caixa ou
comentário — o que há para marcar é só o que o script pôs, com id).

**O painel** (`00-PAINEL.md`) é derivado: tempo declarado, planejado e feito por período;
sessões, unidades e revisões por matéria; simulados (a nota de cada corrigido, o acerto por
matéria somado, os tópicos com mais erros e brancos, as causas contadas) e discursivas com a
situação; lacunas (inclusive simulado montado e não corrigido, erro sem causa e causa fora
das quatro).
Frontmatter: `tipo: painel-de-estudo`, `pessoa`, `concurso`, `cargo`, `data`,
`gerado_por: painel.py`, `conteudo_sha256` (o hash do corpo) e `tags`. Corpo cujo hash não
confere foi editado à mão: é `CONFLITO` e não é tocado sem `--forcar`, que faz backup fora do
vault.

Ao lado, **`00-PAINEL.json`** (desde a planeja 0.5.0): os mesmos números, para a automação.
É gravado junto com a nota (ou sozinho, quando a nota já está igual e ele falta); com a nota
em `CONFLITO`, não é tocado.

| Campo | Valor |
|---|---|
| `tipo`, `versao`, `gerado_por` | `painel-de-estudo-dados`, `2` (desde a planeja 0.7.0; antes, `1`), `painel.py` |
| `pessoa`, `concurso`, `cargo`, `data` | as pastas e o dia do painel |
| `periodos[]` | `{plano, versao, inicio, fim, declarado_min, planejado_min, feito_min, itens, itens_feitos, feitos[], por_dia[]}` — `feitos` são os ids dos itens feitos (a união abaixo) |
| `periodos[].por_dia[]` (v2) | `{data, declarado_min, planejado_min, feito_min}`, todo dia do check-in e do plano; o feito conta no dia para o qual o item foi planejado (o check-in por mensagem diz o que foi feito, não quando); `declarado_min` é `null` sem o check-in |
| `por_materia[]` | `{materia_id, materia, pontos, nivel, unidades, unidades_estudadas, sessoes_feitas, revisoes_feitas, ultimo_estudo}`; `null` sem a matriz da prova |
| `inscricoes[]` | só com mais de uma inscrição (planeja 0.11.0): `{concurso, cargo, rotulo, por_materia, simulados}` de cada uma; aí `concurso`, `cargo` e `por_materia` do topo são `null` e `simulados` é `[]`. O tempo (`periodos`) é um só |
| `simulados[]` (v2) | os **corrigidos**, do mais antigo ao mais novo: `{id, versao, escopo, indicativo, feito_em, total: {questoes, acertos, erros, brancos, pontos, maximo, percentual}, passaria, materias[]: {materia_id, materia, questoes, acertos, percentual}, causas: {conteudo, interpretacao, distracao, tempo}, sem_causa}`; lista vazia quando nenhum foi corrigido |

### A página de estudo no site

A `concurso-publica` publica o estudo de uma pessoa **só** com `publicar_no_site:: sim` no
perfil dela; qualquer outro valor que não seja `não` (ou vazio) fica de fora e entra em
`avisos`. A versão substituída (a que uma irmã declara em `reconciliado_de`) não publica estudo,
mesmo com o `sim` no perfil antigo: quem publica é a versão viva, e o build avisa em
`avisos`. Rotas: `{concurso}/{cargo}/estudo/` (as pessoas), `…/estudo/{apelido}/` (plano do
período, simulados, barras por matéria e painel) e `…/estudo/{apelido}/sim-nn/{resultado,
caderno,folha}/`. O plano é o do período que contém a data do build (`--hoje`; sem um em
curso, o último que já começou). A caixa de um item aparece marcada se está marcada no
`.md` **ou** se o id está em `feitos[]` do período no `00-PAINEL.json` — o site não
recalcula o progresso. Com o plano de mais de uma inscrição, a página de cada cargo leva só
os itens daquele cargo e uma linha dizendo onde está o resto, e do painel o tempo e a seção
`## RÓTULO · …` dela (publica 0.33.1). As páginas não têm campo de entrada e pedem `noindex`; perfil,
check-ins, os `.json` e o banco de questões nunca chegam ao site.

**O atalho** (desde a publica 0.31.0): o manifesto de cada concurso (`.concurso.json`, que o
nginx não serve) leva `estudo[]` com `{nome, concurso, cargo, rota, situacao, barra}` de cada
pessoa que publica. A página inicial junta os de todos os concursos (menos a versão
substituída) no bloco `#estudo`; a capa mostra os do concurso; e todo o site ganha o link
"Estudo" no cabeçalho, só quando o bloco existe. O botão "abrir sempre aqui neste aparelho"
guarda a rota da página no navegador (`localStorage`, chave `concursos:meu-estudo`): o link
do cabeçalho vira "Meu estudo". Nada sai do aparelho; não é isolamento.

**A seção Evolução** (desde a publica 0.32.0) desenha, em SVG do build, o `por_dia[]` do
plano mostrado, o tempo por período (só com dois ou mais), a nota de cada simulado, o acerto
por matéria do mais recente e as causas somadas, sempre do `00-PAINEL.json` v2. Com o JSON
na v1, a seção é um aviso, e o build também avisa em `avisos`.

**O que foi feito** é a união de duas fontes, sempre pelo id: a caixa marcada no plano
(`[x]`; o `[-]` do plugin Tasks é cancelado e não conta), com a data do `✅ AAAA-MM-DD` que o
plugin escreve, ou a data planejada; e o número em `feitos::` do check-in. O simulado e a
correção de um `SIM-NN` que tem `resultado.json` também contam, com o `feito_em` (e o
`corrigido_em`) do resultado. Os planos de uma versão anterior do concurso (o `concurso` do
`.json`) contam pela cadeia `reconciliado_de`, e os simulados deles são lidos da inscrição
daquela versão — lida, nunca escrita.

### Temas da discursiva

`{CARGO}/07-DISCURSIVA/temas-provaveis.md`, escrito pelo `temas.py` a partir do JSON do
agente. Frontmatter: `tipo: temas-de-discursiva`, `concurso`, `cargo`, `data`,
`data_atualizacao`, `tags`. Cada tema, no corpo:

```
## <título>
<!-- tema:<id> -->

<recorte, opcional>

- **Base — <rótulo>:** <texto> ([[<caminho no vault>|<rótulo>]])
```

O contrato é o H2 com a linha do id logo abaixo; título e recorte são livres para a pessoa
reescrever. Tema sem a linha do id não entra no plano e vira problema na leitura. Os rótulos
de base e o que cada uma exige como fonte (um arquivo **da pasta do concurso**, que existe):
`conteúdo do edital` (`edital`), `atribuição do cargo` (`cargo`), `já cobrado pela banca`
(`banca`), `notícia do radar` (`radar`, só de `_COMUM/09-RADAR/`) e `atualidade`
(`atualidade`, a única que pode citar endereço http(s)). Tema sem base é recusado. A ordem
da nota é a ordem em que o plano usa os temas; o treinado (pelo `tema_id` do item feito)
não se repete enquanto houver tema não treinado.

---

## Banco de questões (`11-BANCO-QUESTOES`)

Escrito pela `concurso-simula` em `{CONCURSO}/_COMUM/11-BANCO-QUESTOES/`: um `<prova>.json`
por prova anterior (o nome é o do PDF do caderno) e o resumo `00-BANCO.md`. O banco é do
concurso, não de uma pessoa; o que cada pessoa faz nos simulados vai para a inscrição dela
(`10-ESTUDO/{PESSOA}/`).

| Campo | Valor |
|---|---|
| `tipo` | `banco-de-questoes` |
| `extrator_versao` | inteiro; muda quando o leitor muda o que produz |
| `extraido_em` | data e hora ISO da extração |
| `prova` | `{arquivo, sha256, gabarito, gabarito_sha256, banca, ano, cargo_da_prova, versao, caderno, total_questoes}`. Os caminhos são relativos à pasta do concurso; `caderno` é o número da capa ("GABARITO n"), que escolhe a tabela do gabarito |
| `uso` | `treino` (entra nos simulados), `medicao` (reservada à aferição da concurso-afere) ou `excluida`. Declarado na extração, nunca presumido |
| `materias` | `[{nome, materia_id, de, ate}]`: as faixas da capa. `materia_id` sai do nome casado com a matriz da prova; `null` quando não casa |
| `textos` | `[{id, antes_da_questao, conteudo, paginas, regioes, figura}]`: o texto-base, linha a linha como na prova (as questões citam linha e parágrafo). `id` é `t<n>`, o número da questão que ele antecede |
| `questoes` | a tabela abaixo |
| `avisos` | o que o leitor não conseguiu: marca não achada, faixa sem matéria, linhas que sobraram |

Cada questão:

| Campo | Valor |
|---|---|
| `id` | `<prova>#<n>`: estável, e é por ele que o vínculo e o simulado apontam a questão |
| `numero` | o número na prova |
| `materia_id` | o da faixa da capa, ou `null` |
| `texto` | o id do texto-base (o último antes da questão, dentro da mesma faixa), ou `null` |
| `enunciado`, `alternativas` | o texto; `alternativas` é `{A: …, E: …}`. Figura vira `[figura]` |
| `gabarito`, `anulada` | a letra da tabela do caderno; `null` na anulada |
| `conferencia`, `motivos` | `ok` ou `revisar`. Motivos: `figura`, `tabela`, `alternativas` (fora do padrão), `alternativas-iguais` (fórmula achatada), `bloco-depois-da-e`, `enunciado` (vazio), `marca-vizinha`, `gabarito` (sem resposta), `materia` (sem matéria) |
| `paginas`, `regioes` | as páginas do PDF e um retângulo por página, faixa e coluna, em fração da página (0 a 1) |
| `sha256` | do enunciado e das alternativas, sem diferença de espaço e caixa: acha a mesma questão em outra prova e leva o vínculo numa reextração |
| `duplicada_de` | (opcional) o id da mesma questão numa prova já extraída |
| `topico` | `null` até o vínculo; depois `{topico_id, numero, titulo, mapa, confianca, por, em}`, com `topico_id` de um `## N. Título` do mapa daquela matéria, ou `{topico_id: null, motivo, por, em}` quando a questão não cabe em tópico nenhum |

O resumo (`00-BANCO.md`) é derivado e refeito a cada extração e a cada vínculo: provas e uso,
questões por matéria e as que esperam conferência, com a página. Frontmatter: `tipo:
banco-de-questoes`, `concurso`, `data_atualizacao`, `gerado_por: resumo_banco.py`,
`conteudo_sha256` (o hash do corpo) e `tags`. Editado à mão é `CONFLITO`, como o painel.

---

## Simulado (`10-ESTUDO/{PESSOA}/simulados/`)

Escrito pela `concurso-simula` (`montar_simulado.py`), uma pasta `SIM-NN` por simulado, na
pasta da pessoa. Cada simulado é uma pasta nova, gravada de uma vez (numa pasta temporária
e um rename): nada é sobrescrito, e uma falha no meio não deixa simulado pela metade.

| Arquivo | O que contém |
|---|---|
| `caderno.md` | As questões numeradas de 1 a N, por bloco e matéria, com o texto-base antes da primeira questão dele. A questão que o leitor marcou para conferência entra como o recorte da prova original (`![[…/recortes/qNN-1.png]]`), com o número que ela tem lá. **Sem gabarito.** Frontmatter: `tipo: simulado-caderno`, `status`, `simulado`, `pessoa`, `concurso`, `cargo`, `escopo`, `questoes`, `tempo_minutos`, `data`, `data_atualizacao`, `tags` (as do perfil do cargo) |
| `caderno.pdf` | Opcional, do `caderno_pdf.py`: o caderno e, na última página, a folha para imprimir. Derivado só do `caderno.md` e dos `recortes/`; o hash deles vai nos metadados (`caderno_sha256=` nas palavras-chave), e é por ele que o PDF é `IGUAL` ou `DESATUALIZADO`. O site não o publica |
| `folha-de-respostas.md` | `data::`, `tempo_gasto_minutos::` e uma linha `NN::` por questão, em branco, para a pessoa preencher (ou para transcrever a resposta que veio por mensagem). O valor é uma das letras do simulado, ou vazio ou `-` para branco; qualquer outra coisa é pendência na correção. Frontmatter: `tipo: simulado-folha` e os mesmos campos |
| `simulado.json` | `{tipo: simulado, versao, id, concurso, cargo, pessoa, criado_em, semente, escopo: completo\|parcial, incompleto, tempo_minutos, materias: [{materia_id, nome, bloco, pedidas, montadas, disponiveis}], questoes: [{n, id, materia_id, banco, numero, texto, sha256, recorte: [caminhos]}], avisos}`. `id` é o do banco (`<prova>#<n>`): é por ele que o corretor acha a resposta. **Sem gabarito** |
| `recortes/qNN-K.png` · `texto-qNN-K.png` | A região da página da prova original (poppler, 150 dpi), uma por região da questão ou do texto-base com figura |
| `resultado.md` | A correção, para ler: nota, por bloco e por matéria, os mínimos do edital, os tópicos a rever (link para o mapa) e, por erro ou branco, a resposta certa e uma linha `causa-NN::` que a pessoa preenche (`conteudo`, `interpretacao`, `distracao`, `tempo`; acento é aceito). Frontmatter: `tipo: simulado-resultado`, `status: concluido`, `simulado`, `pessoa`, `concurso`, `cargo`, `escopo`, `feito_em`, `corrigido_em`, `pontos`, `maximo`, `percentual`, `passaria`, `indicativo`, `data`, `data_atualizacao`, `tags` |
| `resultado.json` | `{tipo: simulado-resultado, versao, simulado, concurso, cargo, pessoa, escopo, indicativo, feito_em, corrigido_em, tempo_gasto_minutos, tempo_minutos, regra, total, blocos: {nome: soma}, materias: [soma + materia_id, nome], minimos: [{escopo, alvo, regra, exigido, obtido, passou}], passaria, topicos: [{materia_id, materia, topico_id, titulo, numero, mapa, questoes, acertos, erros, brancos}], questoes: [{n, id, materia_id, resposta, gabarito, situacao, pontos, topico_id}], avisos}`. `soma` é `{questoes, acertos, erros, brancos, fora_da_conta, pontos, maximo, percentual}`; `situacao` ∈ `acerto`, `erro`, `branco`, `anulada`, `sem_gabarito` (as duas últimas fora da conta). `passaria` é `null` quando nenhum mínimo se aplica; `indicativo` é `true` no simulado parcial ou incompleto |

O montador só usa questões `uso: treino`, nunca a anulada; a quantidade de cada matéria é a
da matriz do cargo (`--materia` e `--questoes` montam um parcial). Nenhuma questão que a
pessoa já viu volta: os ids e a impressão digital (`sha256`) dos simulados dela, nesta
versão do concurso e nas anteriores (`reconciliado_de`), e as provas que ela fez inteiras
pelo plano de estudo (o `prova` do item de simulado). Falta de questão não se completa:
`incompleto: true`, com o aviso no JSON e no caderno.

O corretor (`corrigir_simulado.py corrigir`) lê a folha, a resposta certa no banco (pelo
`id`) e a regra do cargo (`estrutura_prova_por_cargo[CARGO].correcao`): acerto vale o
`valor_questao` da matéria, erro desconta `penalidade_por_erro` × esse valor, branco vale
zero. Cada mínimo percentual se mede sobre o máximo do escopo **no simulado**; o de pontos
(`maior_que_pontos`) é estrito. A causa escrita pela pessoa (`causa-NN::`) é dela: a
recorreção (`--forcar`) a leva como foi escrita.


---
name: concurso-notebooklm
version: 0.7.1
description: >
  Use quando o usuário quiser EXECUTAR automaticamente os pacotes NotebookLM que a
  skill concurso-aprofunda já preparou no vault — criar o notebook, subir as fontes,
  gerar os recursos PEDIDOS (resumo em áudio, vídeo, relatório, cartões, teste) e
  registrar no pacote o LINK de cada um, que é o que a skill concurso-publica mostra
  no site. Nada é baixado para o vault e nada é gerado sem pedido explícito. Também
  confere notebooks que já existem (preenche os links que faltam) e os compartilha
  com as contas do concurso. Roda SOB DEMANDA, por assunto ou por matéria inteira. É
  camada OPCIONAL sobre o modo manual, que continua valendo integralmente. Triggers -
  "gerar o áudio desse assunto", "gerar o podcast desse assunto", "criar os notebooks
  dessa matéria", "rodar o NotebookLM automaticamente", "automatizar o pacote do
  NotebookLM", "registrar os links do NotebookLM no vault", "conferir os notebooks
  dessa matéria", "compartilhar os notebooks do concurso".
---

# concurso-notebooklm

Executa o que a [`concurso-aprofunda`](../concurso-aprofunda/SKILL.md) preparou. O
pacote `_fonte-notebooklm.md` de cada aprofundamento já é **contrato completo** — ele
declara o nome do notebook, as fontes a subir e um prompt por recurso. Esta skill só
executa; não recalcula nada.

**Nada é baixado.** O recurso gerado fica no notebook, e o que esta skill grava no
vault é o **link** dele, em `notebooklm_link_<recurso>` — o mesmo campo que o
`registrar_recurso.py` da `concurso-aprofunda` grava à mão e que o site transforma no
botão "Abrir".

**Nada é gerado sem pedido explícito.** Sem `--recursos`, o comando só mostra como
está cada recurso de cada pacote.

> **A automação é camada opcional.** O modo manual — abrir o pacote, copiar o prompt,
> clicar no Estúdio, registrar o link — continua sendo o caminho garantido, e é o que
> vale quando a biblioteca não está instalada ou quando o Google muda o que ela usa
> por baixo.

## Como usar

```bash
# 1. ver a situação de cada recurso — não gera nada, não toca a rede
python3 scripts/nlm_run.py --aprofundamento <.../assuntos/crase/padrao--pestana>
python3 scripts/nlm_run.py --assuntos-dir <.../lingua-portuguesa/assuntos>

# 2. pedir recursos: é o `--recursos` que gera
python3 scripts/nlm_run.py --assuntos-dir <.../lingua-portuguesa/assuntos> \
    --leis-dir <.../04-MATERIAIS/leis-baixadas> --recursos audio
    --recursos audio:debate,relatorio,cartoes,teste     --recursos tudo
    --recursos nada          # só cria o notebook e sobe as fontes

# recortar a matéria: alguns assuntos, um nível, um teto de pacotes
    --assunto crase --assunto regencia      --nivel padrao      --limite 10

# conferir o plano sem tocar em nada
    --dry-run
```

A geração leva minutos, então `nlm_run.py` **não espera** — 66 assuntos seriam horas
com um processo segurando a sessão. Depois:

```bash
# 3. registrar no pacote o link do que ficou pronto
python3 scripts/nlm_coleta.py --assuntos-dir <...>
```

Roda quantas vezes quiser: o que já foi registrado sai do sidecar e o que ainda gera
fica nele para a próxima passada. Ao final, republique o site.

```bash
# notebook que JÁ existe: preencher os links que faltam (não gera, não gasta cota)
python3 scripts/nlm_conferir.py --assuntos-dir <...> --dry-run
python3 scripts/nlm_conferir.py --assuntos-dir <...>
```

### Todas as flags

| Flag | Comando | O que faz |
|---|---|---|
| `--aprofundamento <pasta>` | run · coleta · conferir | uma pasta `{nivel}--{fonte}` |
| `--assuntos-dir <pasta>` | run · coleta · conferir | a matéria inteira (exclui a anterior) |
| `--assunto <slug>` | run · coleta · conferir | restringe a estes assuntos; repetível; só com `--assuntos-dir` |
| `--nivel <padrao ou detalhado>` | run · coleta · conferir | só os aprofundamentos deste nível; só com `--assuntos-dir` |
| `--recursos <lista>` | run | o que gerar — ver [O que se pode gerar](#o-que-se-pode-gerar). **Sem ela nada é gerado** |
| `--leis-dir <pasta>` | run | onde estão as leis que o pacote declara como fonte |
| `--limite <n>` | run | teto de pacotes **com trabalho** nesta execução; pacote já concluído não gasta o teto |
| `--forcar` | run | regera mesmo com o recurso já registrado; o link novo substitui o anterior na coleta, com backup — mas não repete o que está em voo |
| `--forcar` | conferir | troca o link já registrado pelo do recurso que está no notebook, com backup; não escolhe entre dois do mesmo tipo |
| `--sem-compartilhar` | run · conferir | não compartilha o notebook com as contas do `.notebooklm.json` |
| `--concurso-dir <pasta>` | run · conferir | a raiz do concurso, onde fica o `.notebooklm.json` (padrão: a pasta acima do pacote que tem `.meta.json`) |
| `--dry-run` | run · coleta · conferir | mostra o plano (ou o que está em voo, ou o que seria gravado) sem escrever nada |
| `--ignorar-idade` | coleta | não desiste de tarefa pendente há mais de 6 h |
| `--executavel <caminho>` | run · coleta · conferir | qual `notebooklm` usar (padrão: o da `.venv` do projeto; sem ela, o do PATH) |

## O que se pode gerar

As chaves são as da tabela de recursos (`recursos_notebooklm.py`) — as mesmas do
`notebooklm_link_*` e do `registrar_recurso.py`.

| `--recursos` | No Estúdio | Subcomando da CLI | Variantes | Padrão |
|---|---|---|---|---|
| `audio` | Resumo em áudio | `generate audio` | `deep-dive` · `brief` · `critique` · `debate` | `deep-dive` |
| `video` | Resumo em vídeo | `generate video` | `explainer` · `brief` | `explainer` |
| `relatorio` | Relatório | `generate report` | `custom` · `study-guide` · `briefing-doc` · `blog-post` | `custom` |
| `cartoes` | Cartões de estudo | `generate flashcards` | — | — |
| `teste` | Teste | `generate quiz` | — | — |

**Não há recurso padrão.** Dois tokens especiais: `tudo` (os cinco acima) e `nada`
(cria o notebook e sobe as fontes, sem gerar). A variante vai depois de dois-pontos:
`audio:debate`.

Cada subcomando recebe **só o que ele aceita** — conferido no `--help` da 0.8.7:

- `--language pt_BR` vai para áudio, vídeo e relatório. **Teste e cartões não
  recebem `--language`** (a 0.7.x não tinha; a 0.8 passou a aceitar, e mandá-lo ainda
  não foi exercitado contra a conta); levam `--quantity` e `--difficulty`, que seguem o nível do
  aprofundamento como manda o roteiro do pacote: `standard`/`medium` no `padrao`,
  `more`/`hard` no `detalhado`.
- No relatório, o prompt do pacote vai como argumento só no formato `custom`. Nos
  formatos prontos (`study-guide`, `briefing-doc`, `blog-post`) a biblioteca descarta
  o argumento e usa o prompt embutido — então o prompt do pacote vai por `--append`.

> **Mapa mental continua manual.** O `generate mind-map` da CLI não aceita prompt como
> argumento (só `--instructions`, e só no tipo guardado como nota), não tem
> `--no-wait` (é síncrono, e o `nlm_run` não espera) e muda de tipo padrão na 0.8.0.
> Pedir `mapa_mental` é recusado **com a razão**, não ignorado. Gere-o à mão com o
> prompt da seção "Mapa mental (Mind Map)" do pacote e registre o link — com o
> `registrar_recurso.py --recurso mapa_mental` da `concurso-aprofunda`, ou rodando o
> `nlm_conferir.py`, que acha o mapa no notebook.

## O que conta como "já feito"

Recurso já feito **não é gerado de novo** sem `--forcar` — a cota é diária e curta.
Três sinais, e basta um:

| Sinal | De onde vem |
|---|---|
| link em `notebooklm_link_<recurso>` | a coleta, o `nlm_conferir.py` ou o registro à mão |
| mídia antiga na pasta | vault ainda não migrado: o arquivo que a versão anterior baixava (nome do `arquivo_*` quando o pacote o declara; senão `{prefixo}-{nota do assunto}`), numa extensão do tipo |
| a chave em `notebooklm_midias_migradas` | a migração do vault tirou o arquivo e deixou o recurso para conferir |

Nos dois últimos o recurso existe no notebook e falta só o link: rode o
`nlm_conferir.py`. O **pacote pode vir sem `arquivo_*`** — a skill funciona com e sem
eles, e nunca os escreve.

### Retomar — depois da quota, ou de qualquer interrupção

Repita o **mesmo comando**. Além do "já feito", o plano consulta o sidecar:

- **tarefa no sidecar** = recurso pedido e ainda não coletado → pulado
  (`já pedido em … e ainda não coletado`). Vale inclusive com `--forcar`.

Coletar antes ou depois de retomar dá no mesmo. O que não pode é não coletar: recurso
em voo só vira link pela `nlm_coleta.py`, e o `nlm_run.py` termina lembrando disso
sempre que há geração em voo nos pacotes que percorreu — inclusive quando para na
quota. Tarefa que segue pendente **6 h** depois do pedido é dada por perdida pela
coleta e voltaria a ser pedida no run seguinte; `--ignorar-idade` a segura. **Antes
de pedir de novo, rode `nlm_conferir.py`**: "perdida" pode ser só "demorou", e se o
recurso estiver no notebook o link é registrado e ele não é regerado.

Pacote sem recurso a pedir **e** sem notebook não é tocado — nem notebook, nem fontes —
e sai no JSON, em `sem_nada_a_fazer`, com o motivo. Para só criar o notebook e subir
as fontes, peça `--recursos nada`. Pacote sem recurso a pedir mas **com** notebook
segue tendo as fontes conferidas (a lei que faltava e agora está no disco sobe); não
gasta quota nem o `--limite`.

## Conferir um notebook que já existe

`nlm_conferir.py` lista os recursos do notebook (`artifact list`) e grava o link dos
que estão prontos e ainda não têm link no pacote. É o caminho para o vault que veio
da versão que baixava mídia (estado `conferir`, ou mídia antiga na pasta), para o
recurso gerado à mão — o mapa mental sempre — e para conferir, a qualquer momento, se
pacote e notebook dizem a mesma coisa. Vale também para o notebook criado à mão, de
que o pacote só tem o `notebooklm_url`.

Na conta, **só lê** — a exceção é o compartilhamento (abaixo), que `--sem-compartilhar`
pula. O que ele **não decide sozinho** vira `pendencias` no JSON e saída **2**:

- **dois recursos do mesmo tipo** no notebook: lista os candidatos (`id`, título,
  data e link de cada um) e não escolhe — nem com `--forcar`. Registre o certo com o
  `registrar_recurso.py`; na conferência seguinte a pendência some;
- **link diferente já registrado**: fica o que está, e o JSON traz os dois endereços.
  `--forcar` troca, guardando o pacote como estava em `_fonte-notebooklm.md.bak`.

Recurso ainda em geração fica para a próxima passada (`pulados`). Pacote sem notebook
não é tocado e sai em `sem_notebook`. `--dry-run` **lê** o notebook — é o único jeito
de saber o que há lá — e não escreve nada: nem no pacote, nem no compartilhamento.

Se a listagem não trouxer o identificador de um recurso, grava-se o endereço do
**notebook** e o JSON diz isso (`"especifico": false`): não se inventa endereço. O
link do mapa mental sai com um aviso: o mapa guardado como nota pode não abrir pelo
endereço do recurso — confira.

## Compartilhar com pessoas

Os notebooks de um concurso são compartilhados com uma lista de contas, **como
leitoras** — nunca por link público. A lista fica no **vault**, na raiz da pasta do
concurso (a que tem o `.meta.json`), e nunca neste repositório:

```json
{"compartilhar_com": ["pessoa@example.com", "outra@example.com"]}
```

em `<CONCURSO>/.notebooklm.json`. O `nlm_run.py` compartilha o notebook **que ele
cria**; o `nlm_conferir.py`, todo notebook que confere. Antes de adicionar, lê quem
já tem acesso (`share status`) e só adiciona quem falta, com
`share add <conta> --permission viewer --no-notify` — sem e-mail de aviso, que seria
um por notebook.

- **As contas nunca aparecem** em stdout, stderr, JSON, sidecar, pacote ou mensagem
  de erro: só a contagem (`contas`, `ja_tinham`, `adicionadas`, `falhas`).
- **Arquivo ausente** = não compartilha, e o comando diz isso. Não é erro.
- Arquivo ilegível, entrada sem forma de e-mail ou adição recusada → saída **2**. A
  adição que falhou é refeita pelo `nlm_conferir.py`.

## Estados

`notebooklm_status` segue a tabela dos recursos — os mesmos quatro valores que o
template e o `registrar_recurso.py` usam:

| Estado | Quando |
|---|---|
| `nao-criado` | o pacote ainda não tem notebook |
| `criado` | há notebook, e nada em geração |
| `gerando` | há recurso pedido e ainda não coletado |
| `conferir` | veio da migração: os recursos existem no notebook e falta registrar os links. Só sai — para `criado` — quando **todos** os recursos de `notebooklm_midias_migradas` têm link, pela mesma regra do `registrar_recurso.py` |

`completo` e `parcial`, gravados até a 0.6.0, são **lidos sem quebrar e não são
traduzidos** por uma passada de manutenção; pedir um recurso novo leva o pacote a
`gerando` e daí a `criado`.

### Códigos de saída

| | |
|---|---|
| **0** | tudo que foi pedido foi feito (ou nada foi pedido) |
| **1** | rede ou autenticação — instalar não resolve. O comando **para ali**, e o JSON sai mesmo assim, com `interrompido` |
| **2** | degradação parcial (biblioteca ausente, falha isolada, fonte faltando) **ou pendência** que só uma pessoa decide |
| **3** | argumentos inválidos |
| **4** | **quota atingida** — retomável com o mesmo comando |

O **4** é separado do 2 de propósito: é o único caso em que "rode de novo amanhã" é
a instrução certa. Falha do `generate` que **não** é quota (rede, autenticação, flag
que a versão instalada não conhece) sai **2** e não interrompe a matéria: é do item,
não da conta.

Na saída **1** o JSON traz `interrompido`: `{"em": "<assunto>/<aprofundamento>",
"codigo": "<code da CLI, ou vazio>", "mensagem": "…"}`. Os pacotes processados **antes**
da queda aparecem em `itens` como sempre — o que eles gravaram está gravado —, e os
seguintes não foram tocados. `AUTH_REQUIRED` é sessão ausente ou vencida: refaça o
login (ver Instalação) e repita o **mesmo** comando.

## Por que a dependência é frágil, e o que isso impõe

A `notebooklm-py` não é oficial: roda sobre endpoints internos do Google, com IDs de
RPC fixos no código. O próprio projeto declara que não há garantia de estabilidade, e
trata quebra do Google como evento de *patch* — a cadência observada é de algumas
semanas. Consequências que valem como regra desta skill:

- **Nada aqui pode ser obrigatório.** Sem a biblioteca, a skill degrada e avisa; o
  pacote manual segue completo.
- **A lógica não toca a rede.** `pacote.py` e `plano.py` são stdlib puro e testáveis
  sem conexão. Quando o Google mudar algo, quebra num arquivo só.
- **Conta dedicada.** A credencial de sessão dá acesso à conta Google inteira. Ela
  nunca entra no repo nem no vault — o vault sincroniza com o Drive.

## Módulos

| Arquivo | Responsabilidade |
|---|---|
| `scripts/recursos_notebooklm.py` | **cópia sincronizada** da tabela dos seis recursos, da regra do endereço e dos estados — a fonte é a da `concurso-aprofunda`, e há teste que compara |
| `scripts/pacote.py` | ler e escrever o `_fonte-notebooklm.md` — o único que toca o arquivo |
| `scripts/plano.py` | decidir o que gerar, o que já está feito, o endereço de cada recurso e o próximo estado |
| `scripts/porta.py` | a fronteira com o NotebookLM — e o dublê que a espelha |
| `scripts/contas.py` | ler o `.notebooklm.json` do concurso; só deixa sair contagem |
| `scripts/executor.py` | junta plano e porta; cria, sobe, dispara, coleta, confere e compartilha |
| `scripts/nlm_run.py` · `nlm_coleta.py` · `nlm_conferir.py` | os três comandos |
| `scripts/salvar_sessao.py` | recupera um login que o detector quebrado não gravou |

**A fronteira é a CLI, não a API Python.** A biblioteca expõe as duas, mas a API é
`async` e mora em módulos com underscore que o próprio projeto declara instáveis; a
CLI é a superfície pública e devolve JSON. Falar com ela por subprocess mantém esta
skill **síncrona**, como o resto do repositório, e é o mesmo padrão que o
`fetch_lei.py` usa para o `pdftotext`.

**Onde cada dado mora:** durável e humano (`notebooklm_id`, `url`, `status`, data e o
link de cada recurso) vai para o **frontmatter do pacote**; volátil e de máquina (os
`task_id` em voo) vai para o sidecar `_notebooklm-estado.json`, que começa com `_` e
por isso o site ignora. Id opaco num documento curado é ruído, e cada mudança dele
dispararia o backup do gerador. O sidecar é também a memória do que já foi **pedido**
(com a hora, em `pedido_em`): o pacote só sabe do que chegou.

**O endereço do recurso** é montado como a biblioteca monta
(`…/notebook/<id>?artifactId=<id>`, os dois ids percent-encodados), com o primeiro
host da tabela, e passa pela mesma `link_invalido` do `registrar_recurso.py` e do
site. O identificador da tarefa que o `generate` devolve **é** o do recurso — é por
ele que a coleta acha o recurso na listagem.

## Convenções invioláveis

As que seguem vieram de **defeito real** e trazem o número que as originou — é o
número que impede a regressão: sem ele a regra vira opinião, e opinião se "melhora"
de volta ao defeito.

De onde vêm os números: os de recurso em voo, quota e pacote sem tarefa foram medidos
reproduzindo o defeito contra a 0.5.0, e os da 0.7.0 (pedido explícito, "já feito",
variantes, `arquivo_*`) contra a 0.6.0, sempre com a `PortaCLI` real falando com um
executável falso (`scripts/tests/cli_falsa.py`); os do teto de idade, com as datas
passadas ao executor. **Nenhum desses veio de execução contra o NotebookLM.** As duas
instalações vêm do `requirements.txt` e do `CHANGELOG.md` (0.2.0 e a verificação em
campo de 2026-07-31).

- **Nada é gerado sem pedido explícito**: o comando sem flag nenhuma era o que se
  digitava para "ver como está", e o padrão era `podcast:deep-dive`. Medido com 2
  pacotes: **2 notebooks criados e 2 áudios pedidos**, exit 0 — a cota do dia saindo
  por um comando que parecia consulta. Sem `--recursos` o comando mostra a situação
  dos seis recursos de cada pacote e não chama a CLI nem uma vez.
- **"Já feito" são três sinais, e nenhum deles queima cota**: só arquivo no disco
  contava. Medido: com o áudio gerado à mão e o **link registrado** (nenhum arquivo na
  pasta), pedir o áudio criava **1 notebook e 1 geração** de um recurso que o site já
  exibia; com `notebooklm_midias_migradas: "audio,video"`, pedir os dois dava **2
  gerações**. Conta como feito o link, a mídia antiga na pasta e a chave na lista da
  migração (`plano.ja_feito`) — e o motivo do pulo diz qual, e o que fazer.
- **A porta manda a cada subcomando o que ele aceita, e o dublê recusa o resto**: o
  dublê da CLI aceitava qualquer opção, e por isso **2 das 10** variantes anunciadas
  (`report:briefing` e `report:blog`) eram erro de uso na CLI real — o `--format` do
  relatório é `briefing-doc` e `blog-post` — com a suíte verde. `study-guide`
  funcionava, mas o prompt do pacote ia como argumento, que a biblioteca descarta
  nesse formato. Agora o `cli_falsa.py` tem a lista de opções de cada subcomando,
  transcrita do `--help`, responde como o Click (exit 2) ao que está fora dela, e há
  teste que compara a lista com o `--help` do executável real quando ele está
  instalado.
- **O pacote pode vir sem `arquivo_*`**: o plano pulava o tipo que não os declarava.
  Medido num pacote sem eles, com tudo pedido: **0 gerações**, três motivos "o pacote
  não declara…" e exit 0 — a skill parava de funcionar no dia em que o template os
  perdesse. Nada que a skill faz depende deles; só servem, quando existem, para achar
  a mídia antiga pelo nome exato.
- **Recurso em voo não se pede de novo**: a saída 4 manda repetir o mesmo comando, e o
  plano só olhava o que tinha chegado — recurso pedido e ainda não coletado não tem
  registro, então voltava a ser tarefa. Medido com 3 pacotes e a quota estourando no
  terceiro: a retomada pedia **3** gerações quando só **1** faltava. As 2 que já
  estavam em voo saíam em duplicata, da quota do dia seguinte, e o executor ainda
  trocava o `task_id` do sidecar pelo novo — a geração anterior ficava órfã no
  notebook, sem ninguém para coletá-la. O pacote é a memória do que **chegou**; o
  sidecar, do que foi **pedido**. O plano consulta os dois (`executor.em_voo`), o
  executor se recusa a trocar `task_id` vivo mesmo que o plano erre, e `--forcar` não
  muda isso: forçar é regerar o que já existe, e o que está em voo já está sendo
  gerado. A mensagem da quota manda **coletar** — "repita o comando", sozinha, era a
  instrução que disparava o defeito.
- **Quota se lê no que a CLI disse, por termo inteiro**: `"rate" in msg` casava com a
  palavra `generate` — gene-*rate*. A mensagem do erro é composta por `_rodar` com o
  nome do comando, e das **5** mensagens que ele levanta **3** o carregam (timeout,
  saída não-JSON, rc≠0). Medido: **4 de 4** falhas de transporte do `generate` saíam
  como quota — exit 4, "retome amanhã", laço interrompido —, inclusive o erro de uso
  (rc=2) de uma versão que não conhece a flag. Classifica-se só o `code` e o `message`
  do envelope de erro da CLI (`RATE_LIMITED` na 0.7.3), nunca texto escrito por nós, e
  os termos casam inteiros. Task vazia continua sendo quota: é como o servidor recusa
  sem erro explícito, e o sinal sobrevive a mudança de mensagem.
- **O teto de idade é em horas de relógio**: `IDADE_MAXIMA_H = 6` era aplicado como
  `dias × 24 > 6` sobre um `pedido_em` que guardava só a data — o teto real era a
  **virada do dia**. Pedida às 23:50 e coletada à 00:10, a tarefa tinha **20 minutos**
  e era dada por morta: saía do sidecar, e o run seguinte a pedia de novo. Pedida à
  00:05 e coletada às 23:55, tinha **23h50** e seguia viva. `pedido_em` leva a hora, a
  idade é medida em horas, e a ajuda e a mensagem de desistência citam a constante em
  vez de repetir o número. Sidecar antigo, só com a data, vale como o **fim** daquele
  dia: a hora não foi guardada e não se inventa, e o engano possível passa a ser
  esperar demais — nunca matar tarefa viva, que é o engano que custa quota.
- **Pacote sem tarefa não ganha notebook, e o teto conta trabalho**: com o áudio já
  feito e nenhum notebook, o plano saía vazio e o executor era chamado assim mesmo
  — medido, **1 notebook criado e 1 fonte subida** para um pacote sem nada a fazer,
  com exit 0. E `--limite N` cortava os N primeiros **pacotes**: com o primeiro
  concluído, `--limite 1` rodou **3 vezes seguidas com 0 disparadas**, sem nunca sair
  dele. São três situações, não duas (`plano.situacao`): **trabalho** (há recurso a
  pedir, ou `--recursos nada` sem notebook) executa e gasta o teto; **manutenção**
  (nada novo, notebook existe) executa só para conferir fontes, sem gastar o teto;
  **ocioso** (nada a pedir, nenhum notebook) não é tocado e sai no JSON, em
  `sem_nada_a_fazer`. `--recursos nada` continua criando o notebook: é exatamente o
  que ele pede.
- **Mídia antiga é o nome exato numa extensão do tipo**: o glob `prefixo.*` deixou
  passar **3 sufixos**, consertados em duas levas — `.parcial` e `.desconhecido` na
  0.4.0, `.bak` na 0.6.0, este de quem renomeou a mídia justamente para gerar de novo.
  Nos três a resposta era "já existe", o recurso nunca era gerado e nada avisava.
  Lista de exclusão só cobre o sufixo que já doeu; a regra é lista de **aceite**
  (`plano.MIDIA_ANTIGA`) — prefixos e extensões do `CATALOGO_MIDIAS` da
  `concurso-publica`, que é quem conta essa mídia no build, e há teste que compara os
  dois. Casar só o prefixo também não serve: pegaria a própria nota de um assunto
  chamado `mapa-de-riscos` ou `relatorio-de-gestao`.
- **Versão fora da faixa é aviso antes da rede, nunca silêncio**: a máquina de origem
  tem **duas** instalações da `notebooklm-py` — 0.3.4 no PATH e a da faixa na `.venv` —, e
  a 0.3.x guarda a credencial em outro caminho: pegar a errada dá `Auth not found`
  logo depois de um login que funcionou (0.2.0; na 0.2.1 viu-se que o próprio
  `requirements.txt` pinava a faixa culpada). O comando lê `--version`, compara com
  `FAIXA_VERIFICADA` e avisa no stderr **antes** de tocar a rede e no JSON, em
  `aviso_versao`; versão ilegível também avisa. É aviso e não bloqueio porque a
  automação é camada opcional. A faixa mora em dois lugares (`requirements.txt` e
  `porta.py`), e há teste que os compara.

As demais não nasceram de bug — são decisões de desenho, o contrato com as skills
vizinhas:

- **O prompt enviado é o do pacote, byte a byte.** Reescrevê-lo aqui criaria duas
  versões do mesmo texto — a que o usuário copia no site e a que a automação manda —
  e elas divergiriam sem ninguém ver.
- **Link registrado não se troca calado.** A coleta e a conferência pulam o recurso
  que já tem outro link e põem os dois endereços em `pendencias`; só `--forcar`
  troca, e guarda o pacote como estava num `.bak` que nunca apaga o `.bak` anterior.
  Os dois hosts da tabela contam como o mesmo endereço — o link que o usuário copiou
  do navegador não é "outro link".
- **Dois recursos do mesmo tipo não se desempatam.** O mais novo pode ser o rascunho.
  Vira pendência com os identificadores, e quem escolhe é uma pessoa.
- **Sem identificador, o endereço é o do notebook — e isso é dito.** Nunca fingir
  precisão: não se inventa `artifactId`.
- **Conta de quem recebe o compartilhamento não é dado de saída.** Só contagem, em
  todo lugar; o erro do servidor é reduzido ao `code`, porque a mensagem pode citar a
  conta.
- **Fonte que não existe vira pendência nomeada.** Subir de menos em silêncio deixaria
  o notebook sem a lei e ninguém veria.
- **O que a automação grava sobrevive à regeração do pacote.** A `concurso-aprofunda`
  herda por prefixo `notebooklm_*` desde a 0.7.1 — o link de cada recurso incluído;
  sem isso o endereço iria para o `.bak.md` na primeira vez que alguém regerasse.
- **Queda de rede ou de sessão não esvazia a saída.** Até a 0.7.0, **3 de 3** comandos
  (`nlm_run`, `nlm_coleta`, `nlm_conferir`) saíam com exit 1 e **0 byte** no stdout
  quando a CLI falhava no meio do laço: a mensagem ia só para o stderr, e os pacotes
  já processados sumiam do relato. Foi o que a primeira conferência real devolveu, em
  2026-12-06, com a sessão vencida desde julho. O laço para, o JSON sai com o que foi
  feito e com `interrompido` (`em`, `codigo`, `mensagem`), e a conta que a CLI cite na
  mensagem é trocada por `<conta>`. A geração em voo do pacote que não deu para ler
  **continua anotada**: sessão vencida não é motivo para pedir de novo.

## Instalação

```bash
pip install -r skills/concurso-notebooklm/requirements.txt
```

A suíte de testes passa **sem** a biblioteca instalada — o `install.sh` roda os testes
logo depois de copiar a skill, e quem só quer o modo manual não deve ser bloqueado.

**Login.** A sessão fica em `~/.notebooklm/profiles/<perfil>/`, e a skill usa o
**perfil padrão** da biblioteca (`notebooklm profile list` · `profile switch <nome>`) —
ela não escolhe conta. Em máquina acessada por ssh, sem janela de navegador:

```bash
pip install 'notebooklm-py[cookies]'
notebooklm auth inspect --browser chrome            # quais contas o navegador tem
notebooklm login --browser-cookies 'chrome::<perfil do Chrome>' \
    --account <conta> --profile-name <perfil>       # lê a sessão já aberta no navegador
notebooklm auth check
```

Se a leitura reclamar de sessão velha, abra o NotebookLM nesse perfil do navegador uma
vez e repita. Não use `--master-token` em conta pessoal: é credencial permanente da
conta inteira.

Os três comandos leem a versão do `notebooklm` que vão usar (`--version`). Fora da
faixa do `requirements.txt` — ou se a versão não puder ser lida —, **avisam** no
stderr antes de tocar a rede e em `aviso_versao` no JSON, e seguem: é aviso, não
bloqueio. Se o aviso aparecer e houver outra instalação, aponte para ela com
`--executavel`.

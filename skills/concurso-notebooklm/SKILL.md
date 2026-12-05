---
name: concurso-notebooklm
version: 0.6.0
description: >
  Use quando o usuário quiser EXECUTAR automaticamente os pacotes NotebookLM que a
  skill concurso-aprofunda já preparou no vault — criar o notebook, subir as fontes,
  gerar as mídias (podcast, vídeo, relatório) e salvar os arquivos com o nome que a
  skill concurso-publica reconhece, prontos para o site. Roda SOB DEMANDA, por
  assunto ou por matéria inteira, e grava de volta no vault o endereço do notebook e
  o estado da geração. É camada OPCIONAL sobre o modo manual, que continua valendo
  integralmente. Triggers - "gerar o podcast desse assunto", "criar os notebooks
  dessa matéria", "rodar o NotebookLM automaticamente", "automatizar o pacote do
  NotebookLM", "baixar as mídias do NotebookLM para o vault".
---

# concurso-notebooklm

Executa o que a [`concurso-aprofunda`](../concurso-aprofunda/SKILL.md) preparou. O
pacote `_fonte-notebooklm.md` de cada aprofundamento já é **contrato completo** — ele
declara o nome do notebook, o nome de cada arquivo de saída, as fontes a subir e um
prompt por gerável. Esta skill só executa; não recalcula nada.

> **A automação é camada opcional.** O modo manual — abrir o pacote, copiar o prompt,
> clicar no Estúdio — continua sendo o caminho garantido, e é o que vale quando a
> biblioteca não está instalada ou quando o Google muda o que ela usa por baixo.

## Como usar

```bash
# um aprofundamento
python3 scripts/nlm_run.py --aprofundamento <.../assuntos/crase/padrao--pestana>

# a matéria inteira, com as leis como fonte
python3 scripts/nlm_run.py --assuntos-dir <.../lingua-portuguesa/assuntos> \
    --leis-dir <.../04-MATERIAIS/leis-baixadas>

# recortar a matéria: alguns assuntos, um nível, um teto de pacotes
    --assunto crase --assunto regencia      --nivel padrao      --limite 10

# escolher o que gerar (padrão: podcast:deep-dive)
    --midias podcast:debate,report      --midias tudo      --midias nada

# ativar o link público do notebook (padrão: não)
    --publicar

# conferir sem tocar em nada
    --dry-run
```

A geração leva minutos, então `nlm_run.py` **não espera** — 66 assuntos seriam horas
com um processo segurando a sessão. Depois:

```bash
python3 scripts/nlm_coleta.py --assuntos-dir <...>
```

Roda quantas vezes quiser: o que já está no disco é pulado e o que ainda gera fica
no sidecar para a próxima passada. Ao final, republique o site.

### Todas as flags

| Flag | Comando | O que faz |
|---|---|---|
| `--aprofundamento <pasta>` | run · coleta | uma pasta `{nivel}--{fonte}` |
| `--assuntos-dir <pasta>` | run · coleta | a matéria inteira (exclui a anterior) |
| `--assunto <slug>` | run · coleta | restringe a estes assuntos; repetível; só com `--assuntos-dir` |
| `--nivel <padrao ou detalhado>` | run · coleta | só os aprofundamentos deste nível; só com `--assuntos-dir` |
| `--leis-dir <pasta>` | run | onde estão as leis que o pacote declara como fonte |
| `--midias <lista>` | run | o que gerar — ver [O que se pode gerar](#o-que-se-pode-gerar) |
| `--publicar` | run | ativa o link público do notebook |
| `--limite <n>` | run | teto de pacotes **com trabalho** nesta execução; pacote já concluído não gasta o teto |
| `--forcar` | run | regera mesmo com o arquivo no disco — mas não repete o que está em voo |
| `--dry-run` | run · coleta | mostra o plano (ou o que está em voo) sem tocar em nada |
| `--ignorar-idade` | coleta | não desiste de tarefa pendente há mais de 6 h |
| `--executavel <caminho>` | run · coleta | qual `notebooklm` usar (padrão: o da `.venv` do projeto; sem ela, o do PATH) |

### Retomar — depois da quota, ou de qualquer interrupção

Repita o **mesmo comando**. Dois sinais dizem o que não refazer, e o plano consulta os
dois:

- **arquivo no disco** = mídia feita → pulada (`já existe arquivo na pasta`);
- **tarefa no sidecar** = mídia pedida e ainda não coletada → pulada
  (`já pedida em … e ainda não coletada`). Vale inclusive com `--forcar`.

Coletar antes ou depois de retomar dá no mesmo. O que não pode é não coletar: mídia em
voo só vira arquivo pela `nlm_coleta.py`, e o `nlm_run.py` termina lembrando disso
sempre que há mídia em voo nos pacotes que percorreu — inclusive quando para na
quota. Tarefa que segue pendente **6 h** depois do pedido é dada por perdida pela
coleta e volta a ser pedida no run seguinte; `--ignorar-idade` a segura.

Pacote sem mídia a pedir **e** sem notebook não é tocado — nem notebook, nem fontes —
e sai no JSON, em `sem_nada_a_fazer`, com o motivo. Para só criar o notebook e subir
as fontes, peça `--midias nada`. Pacote sem mídia a pedir mas **com** notebook segue
tendo as fontes conferidas (a lei que faltava e agora está no disco sobe) e o
`--publicar` aplicado; não gasta quota nem o `--limite`.

### Códigos de saída

| | |
|---|---|
| **0** | tudo que foi pedido foi feito |
| **1** | rede ou autenticação — instalar não resolve |
| **2** | degradação parcial (biblioteca ausente, falha isolada) |
| **3** | argumentos inválidos |
| **4** | **quota atingida** — retomável com o mesmo comando |

O **4** é separado do 2 de propósito: é o único caso em que "rode de novo amanhã" é
a instrução certa. Falha do `generate` que **não** é quota (rede, autenticação, flag
que a versão instalada não conhece) sai **2** e não interrompe a matéria: é do item,
não da conta.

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
| `scripts/pacote.py` | ler e escrever o `_fonte-notebooklm.md` — o único que toca o arquivo |
| `scripts/plano.py` | decidir o que gerar, nomear a saída, adivinhar o container pelos bytes |
| `scripts/porta.py` | a fronteira com o NotebookLM — e o dublê que a espelha |
| `scripts/executor.py` | junta plano e porta; cria, sobe, dispara e coleta |
| `scripts/nlm_run.py` · `nlm_coleta.py` | os dois comandos |
| `scripts/salvar_sessao.py` | recupera um login que o detector quebrado não gravou |

**A fronteira é a CLI, não a API Python.** A biblioteca expõe as duas, mas a API é
`async` e mora em módulos com underscore que o próprio projeto declara instáveis; a
CLI é a superfície pública e devolve JSON. Falar com ela por subprocess mantém esta
skill **síncrona**, como o resto do repositório, e é o mesmo padrão que o
`fetch_lei.py` usa para o `pdftotext`.

**Onde cada dado mora:** durável e humano (`notebooklm_id`, `url`, `status`, data) vai
para o **frontmatter do pacote**; volátil e de máquina (os `task_id` em voo) vai para
o sidecar `_notebooklm-estado.json`, que começa com `_` e por isso o site ignora. Id
opaco num documento curado é ruído, e cada mudança dele dispararia o backup do
gerador. O sidecar é também a memória do que já foi **pedido** (com a hora, em
`pedido_em`): o disco só sabe do que chegou.

## O que se pode gerar

| Gerável | Variantes | Padrão |
|---|---|---|
| `podcast` | `deep-dive` · `brief` · `critique` · `debate` | `deep-dive` |
| `video` | `explainer` · `brief` | `explainer` |
| `report` | `custom` · `study-guide` · `briefing` · `blog` | `custom` |

O **default é `podcast:deep-dive`**. Dois tokens especiais: `nada` (cria o notebook e
sobe as fontes, sem gerar mídia) e `tudo`.

> **Mapa mental está fora da automação, por ora.** Duas razões técnicas: a biblioteca
> não aceita prompt customizado para ele — o `PROMPT_MINDMAP` do pacote não seria
> enviado — e o download vem em **JSON**, formato que o catálogo de mídias da
> `concurso-publica` não reconhece: o arquivo ficaria **invisível no site**. Pedir
> `mapa-mental` é recusado **com a razão**, não ignorado. Gere-o à mão pelo roteiro
> da seção 3 do pacote.

## Convenções invioláveis

As sete primeiras vieram de **defeito real** e trazem o número que as originou — é o
número que impede a regressão: sem ele a regra vira opinião, e opinião se "melhora"
de volta ao defeito.

De onde vêm os números: os de mídia em voo, quota e pacote sem tarefa foram medidos
reproduzindo o defeito contra a 0.5.0, com a `PortaCLI` real falando com um
executável falso (`scripts/tests/cli_falsa.py`); os do teto de idade, com as datas
passadas ao executor. **Nenhum desses veio de execução contra o NotebookLM.** As duas
instalações e os números da extensão vêm do `requirements.txt` e do `CHANGELOG.md`
(0.2.0, 0.4.0 e a verificação em campo de 2026-07-31).

- **Mídia em voo não se pede de novo**: a saída 4 manda repetir o mesmo comando, e o
  plano só olhava o disco — mídia pedida e ainda não coletada não tem arquivo, então
  voltava a ser tarefa. Medido com 3 pacotes e a quota estourando no terceiro: a
  retomada pedia **3** gerações quando só **1** faltava. As 2 que já estavam em voo
  saíam em duplicata, da quota do dia seguinte, e o executor ainda trocava o `task_id`
  do sidecar pelo novo — a geração anterior ficava órfã no notebook, sem ninguém para
  coletá-la. O disco é a memória do que **chegou**; o sidecar, do que foi **pedido**.
  O plano consulta os dois (`executor.em_voo`), o executor se recusa a trocar
  `task_id` vivo mesmo que o plano erre, e `--forcar` não muda isso: forçar é regerar
  o que já existe, e o que está em voo já está sendo gerado. A mensagem da quota manda
  **coletar** — "repita o comando", sozinha, era a instrução que disparava o defeito.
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
- **Pacote sem tarefa não ganha notebook, e o teto conta trabalho**: com o podcast já
  no disco e nenhum notebook, o plano saía vazio e o executor era chamado assim mesmo
  — medido, **1 notebook criado e 1 fonte subida** para um pacote sem nada a fazer,
  com exit 0. E `--limite N` cortava os N primeiros **pacotes**: com o primeiro
  concluído, `--limite 1` rodou **3 vezes seguidas com 0 disparadas**, sem nunca sair
  dele. São três situações, não duas (`plano.situacao`): **trabalho** (há mídia a
  pedir, ou `--midias nada` sem notebook) executa e gasta o teto; **manutenção** (nada
  novo, notebook existe) executa só para conferir fontes e publicar, sem gastar o
  teto; **ocioso** (nada a pedir, nenhum notebook) não é tocado e sai no JSON, em
  `sem_nada_a_fazer`. `--midias nada` continua criando o notebook: é exatamente o que
  ele pede.
- **Feito é o nome exato com extensão que o site lê**: o glob `prefixo.*` de
  `ja_existe` deixou passar **3 sufixos**, consertados em duas levas — `.parcial` e
  `.desconhecido` na 0.4.0, `.bak` na 0.6.0, este de quem renomeou a mídia justamente
  para gerar de novo. Nos três a resposta era "já existe", a mídia nunca era gerada e
  nada avisava. Lista de exclusão só cobre o sufixo que já doeu; a regra é lista de
  **aceite** — o nome declarado, ou o mesmo nome numa extensão de `EXTENSOES_ACEITAS`
  para o tipo —, que é a regra do `CATALOGO_MIDIAS` da `concurso-publica`. Presença de
  arquivo segue sendo o único sinal de "feito": um segundo lugar guardando "isto já
  foi gerado" envelheceria em desacordo com o disco.
- **Versão fora da faixa é aviso antes da rede, nunca silêncio**: a máquina de origem
  tem **duas** instalações da `notebooklm-py` — 0.3.4 no PATH e 0.7.3 na `.venv` —, e
  a 0.3.x guarda a credencial em outro caminho: pegar a errada dá `Auth not found`
  logo depois de um login que funcionou (0.2.0; na 0.2.1 viu-se que o próprio
  `requirements.txt` pinava a faixa culpada). O comando lê `--version`, compara com
  `FAIXA_VERIFICADA` e avisa no stderr **antes** de tocar a rede e no JSON, em
  `aviso_versao`; versão ilegível também avisa. É aviso e não bloqueio porque a
  automação é camada opcional. A faixa mora em dois lugares (`requirements.txt` e
  `porta.py`), e há teste que os compara.
- **A extensão sai dos bytes, e o tipo da tarefa desempata**: o site casa prefixo
  **e** extensão, então nome com extensão errada não vira outro tipo de mídia — vira
  invisível. E a caixa `ftyp` sozinha não separa áudio de vídeo: `container_dos_bytes`
  devolvia `.m4a` para **qualquer** `ftyp`, e todo vídeo baixado virava
  `video-x.mp4.m4a.desconhecido` (0.4.0). Brand de áudio decide; brand genérico —
  `isom`, `mp42`, `dash`, `avc1`, os **4** que o teste cobre — é desempatado pelo tipo
  da tarefa. O podcast real chega como `ftypdash`, AAC estéreo a ~257 kbps (medido em
  2026-07-31), e sai `.m4a`.

As demais não nasceram de bug — são decisões de desenho, o contrato com as skills
vizinhas:

- **O prompt enviado é o do pacote, byte a byte.** Reescrevê-lo aqui criaria duas
  versões do mesmo texto — a que o usuário copia no site e a que a automação manda —
  e elas divergiriam sem ninguém ver.
- **O nome do arquivo salvo vem do `arquivo_*` do frontmatter**, que é exatamente o
  que o `CATALOGO_MIDIAS` da `concurso-publica` detecta. Nome fora do padrão não vira
  outro tipo de mídia: vira **invisível**, que é pior por ser silencioso.
- **Fonte que não existe vira pendência nomeada.** Subir de menos em silêncio deixaria
  o notebook sem a lei e ninguém veria.
- **O que a automação grava sobrevive à regeração do pacote.** A `concurso-aprofunda`
  herda por prefixo `notebooklm_*` desde a 0.7.1; sem isso o endereço iria para o
  `.bak.md` na primeira vez que alguém regerasse.

## Instalação

```bash
pip install -r skills/concurso-notebooklm/requirements.txt
```

A suíte de testes passa **sem** a biblioteca instalada — o `install.sh` roda os testes
logo depois de copiar a skill, e quem só quer o modo manual não deve ser bloqueado.

Os dois comandos leem a versão do `notebooklm` que vão usar (`--version`). Fora da
faixa do `requirements.txt` — ou se a versão não puder ser lida —, **avisam** no
stderr antes de tocar a rede e em `aviso_versao` no JSON, e seguem: é aviso, não
bloqueio. Se o aviso aparecer e houver outra instalação, aponte para ela com
`--executavel`.

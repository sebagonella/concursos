# Changelog — concurso-notebooklm

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

## [0.7.1] - 2026-12-06

A 0.7.0 saiu sem ter sido executada contra o NotebookLM. Esta é a versão do primeiro
uso real — com a `notebooklm-py` 0.8.7, porque a 0.7.3 já não renovava a sessão — e
do que ele mostrou.

### Mudou
- **A faixa verificada da `notebooklm-py` sobe de `>=0.7.3,<0.8` para `>=0.8.7,<0.9`**
  (`requirements.txt` e `FAIXA_VERIFICADA`). O piso é a versão exata que rodou contra
  a conta; 0.8.0–0.8.6 nunca foram exercitadas aqui.
  - **Executado contra a conta, pelos comandos da skill:** `create`, `share add`
    (leitoras, sem aviso), `source list`, `source add` (5 fontes),
    `generate report --no-wait`, `artifact list` até `completed` e o link gravado no
    pacote; e o `nlm_conferir.py` em 16 notebooks que já existiam (18 links, por
    recurso). O link por recurso abre direto o recurso.
  - **Não executado na 0.8.7:** `generate audio|video|quiz|flashcards` e a recusa por
    quota (`RATE_LIMITED`). Cobertos pela comparação com o `--help` e pelo dublê.
- **O dublê dos testes passa a espelhar o `--help` da 0.8.7.** O teste que compara os
  dois achou 16 opções novas em 7 subcomandos e 3 valores de escolha novos (`--later` nos cinco `generate`,
  `--language`/`--images`/`--text-only` em cartões e teste, `--question-types` no
  teste, `--label`/`--status` no `source list`, `--fallback-fetch` e
  `--cleanup-on-failure` no `source add`, `short` no vídeo, `fantasy-map` e `file` na
  listagem). **Nenhuma opção que a skill manda sumiu.** A skill segue sem mandar
  `--language` a cartões e teste: a 0.8 aceita, mas isso não foi exercitado.

### Corrigido
- **Queda de rede ou de sessão deixava o stdout vazio.** `nlm_run.py`,
  `nlm_coleta.py` e `nlm_conferir.py` — **3 de 3** — escreviam o erro só no stderr e
  saíam com exit 1 e **0 byte** de JSON, mesmo depois de ter processado pacotes. Foi
  o que a primeira conferência real devolveu, com a sessão vencida desde julho. Agora
  o laço para, o JSON sai com o que foi feito e com `interrompido` (`em`, `codigo`,
  `mensagem`), e o exit continua 1. A conta que a CLI cite na mensagem vira `<conta>`.
  4 testes novos; os 4 falham no código anterior com `JSONDecodeError`.
- **`status_id` do dublê estava com `pending` e `in_progress` trocados** em relação
  ao `ArtifactStatus` da biblioteca (1 e 2). Ninguém lê o campo; fixture corrigida.

### Documentação
- Login por leitura da sessão do navegador (`login --browser-cookies`, extra
  `[cookies]`), perfis da biblioteca e o que fazer com sessão vencida. A seção do
  login pelo Playwright que travava na 0.7.3 ficou como histórico: na 0.8.7 esse
  caminho não foi testado.

## [0.7.0] - 2026-12-06

A mídia gerada no NotebookLM **deixa de ser baixada** para o vault: guarda-se o link de
cada recurso em `notebooklm_link_<recurso>`, que a `concurso-aprofunda` 0.19.0 pôs no
pacote e a `concurso-publica` 0.27.0 mostra no site. Esta versão adapta a automação a
esse modelo. Os números abaixo foram medidos contra a 0.6.0, com a `PortaCLI` real
falando com o executável falso — agora estrito. **Nada desta versão foi executado
contra o NotebookLM**: os argumentos de cada subcomando foram conferidos no `--help`
da `notebooklm-py` 0.7.3, e as formas de JSON e do endereço, no código-fonte dela.

### Mudou (quebra o uso anterior)
- **Nada é gerado sem pedido explícito.** `--recursos <lista>` é obrigatório para
  gerar; sem ele o `nlm_run.py` mostra a situação dos seis recursos de cada pacote
  (`link`, `em-voo`, `midia-antiga`, `migrado`, `falta`) e não chama a CLI. O padrão
  `podcast:deep-dive` saiu. Medido na 0.6.0: o comando sem flag nenhuma, em 2 pacotes,
  **criava 2 notebooks e pedia 2 áudios**, com exit 0.
- **`--midias` virou `--recursos`, com as chaves da tabela**: `audio`, `video`,
  `relatorio`, `cartoes`, `teste` — as mesmas do `notebooklm_link_*` e do
  `registrar_recurso.py`. `podcast` e `report` são recusados dizendo o nome de hoje.
  `tudo` são os cinco; `nada` segue criando só o notebook e subindo as fontes.
- **A coleta registra o link em vez de baixar.** Recurso pronto vira
  `notebooklm_link_<recurso>`, com o endereço montado como a biblioteca monta
  (`…/notebook/<id>?artifactId=<id>`, ids percent-encodados, primeiro host da tabela)
  e validado pela mesma `link_invalido` do `registrar_recurso.py` e do site. O JSON
  da coleta traz `registrados` (antes `baixadas`), `inalterados` e `pendencias`.
- **Estados**: grava-se `nao-criado`, `criado`, `gerando` e `conferir`, os da tabela.
  `completo` e `parcial` são lidos sem quebrar e não são traduzidos. `conferir` só
  sai — para `criado` — quando todos os recursos de `notebooklm_midias_migradas` têm
  link, a mesma regra do `registrar_recurso.py` (há teste que roda os dois sobre o
  mesmo pacote e compara o arquivo).
- **Saída 2 também para pendência** que só uma pessoa decide (link diferente já
  registrado, dois recursos do mesmo tipo) e para problema no compartilhamento.

### Adicionado
- **Cartões e teste automatizados**, e cada subcomando com os argumentos que ele
  aceita: `--language` vai para áudio, vídeo e relatório; teste e cartões não o têm e
  levam `--quantity`/`--difficulty`, que seguem o nível do aprofundamento como manda
  o roteiro do pacote (`standard`/`medium` no `padrao`, `more`/`hard` no `detalhado`).
- **`nlm_conferir.py`**: para o pacote cujo notebook já existe, lista os recursos
  (`artifact list`) e preenche os links que faltam. Na conta, só lê. Dois recursos do
  mesmo tipo viram **pendência nomeada** (id, título, data e link de cada candidato),
  nunca escolha — nem com `--forcar`; link diferente já registrado não é trocado sem
  `--forcar`, que guarda o pacote num `.bak`. `--dry-run` lê o notebook e não escreve
  nada. Acha também o mapa mental feito à mão, e o notebook criado à mão (de que o
  pacote só tem o `notebooklm_url`). E recupera a geração que a coleta deu por
  perdida depois do teto de 6 h e que só tinha demorado: a mensagem da desistência
  passa a mandar conferir antes de pedir de novo.
- **Compartilhamento com pessoas**: as contas ficam em `<CONCURSO>/.notebooklm.json`
  (`{"compartilhar_com": [...]}`), no vault. O `nlm_run.py` compartilha o notebook que
  cria (logo depois de criar, antes de subir as fontes: se o envio de uma fonte cai,
  a execução seguinte já não o trata como recém-criado) e o `nlm_conferir.py` o que
  confere, como leitor
  (`share add --permission viewer --no-notify`), só para quem ainda não tem acesso
  (`share status`). `--sem-compartilhar` pula; `--concurso-dir` diz a raiz quando ela
  não se acha pelo `.meta.json`. **Nenhuma conta aparece** em stdout, stderr, JSON,
  sidecar, pacote ou mensagem de erro — só contagem; o erro do servidor é reduzido ao
  `code`. Arquivo ausente = não compartilha, e o comando diz.
- **`recursos_notebooklm.py`**, cópia sincronizada da tabela da `concurso-aprofunda`
  (recursos, regra do endereço, estados), com teste de sincronia. `contas.py` lê a
  lista de contas.
- **Notebook criado à mão é reconhecido** pelo `notebooklm_url`: o id sai do endereço,
  e pedir um recurso não cria um segundo notebook nem troca o endereço colado.

### Corrigido
- **A duração do áudio segue o nível.** O roteiro do pacote pede Default na revisão e
  Longer no detalhado; a automação mandava `--length long` para os dois, e no `padrao`
  saía um áudio mais longo (e mais caro em cota) do que o pacote manda gerar. `duracao`
  pedida explicitamente continua valendo sobre o nível.
- **Recurso com link registrado era gerado de novo.** Só arquivo no disco contava como
  feito. Medido: áudio feito à mão, link registrado, nenhum arquivo — pedir o áudio
  **criava 1 notebook e 1 geração**; com `notebooklm_midias_migradas: "audio,video"`,
  pedir os dois dava **2 gerações**. "Já feito" passa a ser link registrado, mídia
  antiga na pasta ou a chave na lista da migração; o motivo do pulo diz qual.
- **`report:briefing` e `report:blog` eram erro de uso na CLI real** — **2 das 10**
  variantes anunciadas. O `--format` do relatório é `briefing-doc` e `blog-post`. E em
  `study-guide` o prompt do pacote ia como argumento, que a biblioteca descarta fora
  do formato `custom`: agora vai por `--append`.
- **O dublê da CLI aceitava qualquer opção**, e por isso o item acima ficou verde. O
  `cli_falsa.py` tem a lista de opções, escolhas e posicionais de cada subcomando,
  responde com erro de uso (exit 2) ao que está fora dela, e um teste a compara com o
  `--help` do executável real quando ele está instalado.
- **Pacote sem `arquivo_*` não gerava nada**: o plano pulava o tipo ("o pacote não
  declara `arquivo_podcast`"). Medido com tudo pedido: **0 gerações** e exit 0. A
  skill funciona com e sem eles, e nunca os escreve.
- **O host antigo estava fixo no `plano.py`** (e no dublê da porta). O endereço sai
  dos hosts da tabela; há teste que procura host escrito no código.
- **Sidecar da 0.6.0 com geração em voo**: `tipo: podcast`/`report` é lido como
  `audio`/`relatorio` — senão o recurso em voo na hora da atualização seria pedido de
  novo.

### Removido
- **Todo o código de download**: `baixar`, `publicar` e `estados` da porta; a
  nomeação pelo container (`container_dos_bytes`, `EXTENSOES_ACEITAS`,
  `_baixar_e_nomear`, as tentativas de download); `--publicar` e o `share public`;
  os testes de download e de container; a simulação de `download` no dublê. O sidecar
  não guarda mais `arquivo` nem `tentativas`.

### Como vir da 0.6.0
A mídia já baixada continua na pasta e conta como "feito": nada é regerado. Rode
`nlm_conferir.py --dry-run` e depois sem ele para registrar os links do que existe
no notebook. Geração em voo no momento da atualização é coletada normalmente.

## [0.6.0] - 2026-12-05

Seis defeitos de uma auditoria só-leitura, todos em torno da mesma pergunta: o que a
skill faz depois de uma execução que não terminou. Os números abaixo foram medidos
reproduzindo cada defeito contra a 0.5.0 — os de retomada, quota, notebook e teto de
pacotes com a `PortaCLI` real falando com um executável falso; os do teto de idade,
com as datas passadas ao executor. **Nenhum veio de execução contra o NotebookLM.**

### Corrigido
- **Retomar depois da quota pedia de novo tudo o que estava em voo.** A saída 4 manda
  repetir o mesmo comando, mas `planejar()` só olhava o disco — mídia pedida e ainda
  não coletada não tem arquivo — e `executar()` trocava a tarefa do mesmo tipo no
  sidecar. Medido com 3 pacotes e a quota estourando no terceiro: a retomada pedia
  **3** gerações quando só **1** faltava; as 2 em voo saíam em duplicata, da quota do
  dia seguinte, e os `task_id` anteriores eram trocados, deixando as gerações órfãs no
  notebook. Agora o plano consulta o sidecar (`executor.em_voo`) e pula com o motivo
  `já pedida em … e ainda não coletada`; o executor se recusa a trocar `task_id` vivo
  mesmo que o plano erre; e `--forcar` não muda isso — forçar é regerar o que já
  existe, e o que está em voo já está sendo gerado. A mensagem da quota passa a mandar
  **coletar**: "repita o comando", sozinha, era a instrução que disparava o defeito.
- **Toda falha do `generate` era lida como quota.** `"rate" in msg` casava com a
  palavra `generate` (gene-*rate*), porque a mensagem do erro é composta por `_rodar`
  com o nome do comando: das **5** mensagens que ele levanta, **3** o carregam.
  Medido: **4 de 4** falhas de transporte (rc=1, erro de uso rc=2, saída não-JSON,
  timeout) saíam como quota — exit 4, "retome amanhã", laço interrompido. A
  classificação passa a olhar só o `code` e o `message` do envelope de erro da CLI
  (`RATE_LIMITED` na 0.7.3), com termos inteiros; `ErroDaPorta` ganha `codigo` e
  `do_servidor` para separar o que a CLI disse do que nós escrevemos. O `RATE_LIMITED`
  real e a task vazia continuam sendo quota. Falha que não é quota sai **2** e o laço
  segue: é do item, não da conta.
- **O teto de "6 h" era a virada do dia.** `pedido_em` guardava só a data e a conta
  era `dias × 24 > 6`. Pedida às 23:50 e coletada à 00:10, a tarefa tinha **20
  minutos** e era dada por morta — saía do sidecar e o run seguinte a pedia de novo;
  pedida à 00:05 e coletada às 23:55, tinha **23h50** e seguia viva. `pedido_em` passa
  a levar a hora, a idade é medida em horas de relógio, e a ajuda do `nlm_coleta` e a
  mensagem de desistência citam `IDADE_MAXIMA_H` em vez de repetir o número. Sidecar
  antigo, só com a data, vale como o **fim** daquele dia: a hora não foi guardada e
  não se inventa.
- **Pacote sem tarefa nenhuma ganhava notebook.** Com o podcast já no disco e nenhum
  notebook, o plano saía vazio e o executor era chamado assim mesmo: **1 notebook
  criado e 1 fonte subida** para nada, com exit 0. Pacote sem mídia a pedir e sem
  notebook deixa de ser tocado e sai no JSON, em `sem_nada_a_fazer`, com o motivo.
  `--midias nada` continua criando o notebook — é o que ele pede —, e pacote que já
  tem notebook segue tendo as fontes conferidas.
- **`--limite` contava pacote já concluído.** O corte era nos N primeiros pacotes da
  lista: com o primeiro concluído, `--limite 1` rodou **3 vezes seguidas com 0
  disparadas**, sem nunca sair dele. O teto passa a contar pacotes **com trabalho**.
- **`podcast-x.m4a.bak` contava como mídia feita.** É o terceiro sufixo que o glob
  `prefixo.*` de `ja_existe` deixa passar (`.parcial` e `.desconhecido` saíram na
  0.4.0), e o gesto que o produz é o de quem renomeia a mídia justamente para gerar de
  novo. A lista de exclusão virou lista de **aceite**: feito é o nome declarado, ou o
  mesmo nome numa extensão que o site lê para o tipo.

### Adicionado
- **`--nivel padrao|detalhado`**, nos dois comandos: com os dois níveis de cada assunto
  no vault, rodar a matéria pedia duas mídias por assunto, e a quota é diária. O nível
  é o prefixo da pasta `{nivel}--{fonte}`; há guarda cruzada com o
  `aprofundamento_id.py` da `concurso-aprofunda`.
- **Aviso de versão da `notebooklm-py`.** Os comandos leem `--version` do executável
  que vão usar e, fora da faixa do `requirements.txt` (ou com a versão ilegível),
  avisam no stderr **antes** de tocar a rede e no JSON, em `aviso_versao`. Não trava:
  a automação é camada opcional. A máquina de origem tem duas instalações (0.3.4 no
  PATH, 0.7.3 na `.venv`), e pegar a errada dava `Auth not found` sem causa aparente.
  Há teste comparando a faixa do código com a do `requirements.txt`.
- `assunto` em cada item do JSON dos dois comandos (o nome da pasta, `padrao--pestana`,
  repete em todos os assuntos) e `situacao` no dry-run.
- `scripts/tests/cli_falsa.py` — um `notebooklm` de mentira para os testes passarem em
  `--executavel`. Nenhuma operação da `PortaCLI` tinha teste; os defeitos de quota
  moravam nela e na fiação dos comandos, onde a `PortaFalsa` não chega. As formas de
  JSON foram lidas no código-fonte da 0.7.3, não inventadas.

### Mudou
- `executor.executar()` e `coletar()` recebem `agora` (`datetime`) no lugar de `hoje`
  (texto com a data). Nenhum chamador do repositório passava o argumento.
- `nlm_run.py` sem nada a executar sai **0** sem exigir a biblioteca: para dizer que
  não há nada a fazer não é preciso falar com o NotebookLM.
- `--limite` negativo é recusado (exit 3).

### Documentação
- `SKILL.md` ganha a tabela de todas as flags — omitia **5 das 11** (`--assunto`,
  `--limite`, `--forcar`, `--executavel`, `--ignorar-idade`) —, a seção "Retomar" e as
  convenções desta leva, cada uma com o número medido. Há teste que falha quando uma
  flag do `argparse` não está no `SKILL.md`. As convenções seguem no `SKILL.md`:
  movê-las para um `CONVENCOES.md` próprio exige a entrada no índice "Por skill" do
  `CLAUDE.md` da raiz (o CI confere o par), e a raiz não foi tocada nesta leva.
- `docs/CONTRATO-DE-DADOS.md` dizia que a `concurso-notebooklm` lê `fontes_notebook`.
  Não lê: sobe o que a seção 1 do pacote lista, e quem lê o campo é a
  `concurso-aprofunda`, ao montar essa lista. Corrigido, junto com a linha que dava a
  `concurso-publica` como leitora de `notebooklm_fontes_subidas` e com o formato novo
  do `pedido_em`.

### Testes
- 23 novos (53 → 76). Contra a 0.5.0, **20 falham**: 14 numa asserção — entre eles
  `test_retomar_depois_da_quota_nao_pede_de_novo_o_que_esta_em_voo`,
  `test_falha_de_generate_nao_e_lida_como_quota`, `test_pedido_em_guarda_a_hora`,
  `test_pacote_sem_tarefa_nao_ganha_notebook`,
  `test_limite_conta_trabalho_e_nao_pacote_ja_concluido` e
  `test_bak_nao_conta_como_midia_feita` — e 6 por API que não existia (o relógio
  injetável do teto de idade, `eh_quota`, `aviso_de_versao`, `FAIXA_VERIFICADA`,
  `NIVEIS`). Para o teto de idade, cujo teste depende do relógio injetável, o defeito
  foi reproduzido à parte na API antiga, e é de lá que saem os 20 minutos e as 23h50.
  Os 3 que passam nos dois lados são guardas do que **não** podia mudar: o
  `RATE_LIMITED` real segue quota, `--midias nada` segue criando o notebook, e o ciclo
  run → coleta → run fecha.

## [0.5.0] - 2026-08-12

### Corrigido
- **Falha transitória de download apagava o `task_id` para sempre.** Quando
  `porta.baixar` levantava, a tarefa entrava em `falhas` e **não** voltava para
  `restantes`: o sidecar era reescrito sem ela, `nlm_coleta` passava a dizer "nada a
  coletar" e a única saída virava regerar do zero — queimando quota por uma mídia
  que **existe** no notebook. Uma queda de rede no meio de 66 assuntos perdia o dia
  inteiro. Agora `_baixar_e_nomear` devolve `(destino, retentavel)` e separa a falha
  de TRANSPORTE (a tarefa fica, com contador) da TERMINAL (HTML no lugar da mídia,
  container irreconhecível — rebaixar daria os mesmos bytes). `MAX_TENTATIVAS_DOWNLOAD`
  põe teto, para um `task_id` já morto não ficar no sidecar para sempre.

### Testes
- `test_queda_no_download_nao_apaga_o_task_id` (falha contra a 0.4.0 com "o task_id
  foi descartado"), mais o teto e a não-retentativa do caso terminal.

## [0.4.0] - 2026-08-12

### Corrigido
- **Todo vídeo baixado virava `.desconhecido` e sumia.** `container_dos_bytes`
  devolvia `.m4a` para **qualquer** caixa `ftyp`, inclusive o `ftypisom`/`ftypmp42`
  de um MP4 — e `.m4a` não está em `EXTENSOES_ACEITAS["video"]`, então o arquivo era
  renomeado para `video-x.mp4.m4a.desconhecido`. Pior que perder o vídeo: a quota já
  tinha sido queimada, o arquivo morto passava a casar o glob de `ja_existe`, e a
  mídia nunca mais era regerada sem `--forcar`. A caixa `ftyp` sozinha não separa
  áudio de vídeo (`isom`, `mp42`, `dash` servem aos dois); agora brand de áudio
  (`M4A `, `M4B `…) decide, `qt  ` vira `.mov`, e brand genérico é desempatado pelo
  **tipo da tarefa**. O `ftypdash` real do podcast, observado em 2026-07-31, continua
  saindo `.m4a`.
- **`.parcial` órfão contava como mídia feita.** Um processo morto no meio do
  download deixa `podcast-x.m4a.parcial`, e o glob `prefixo.*` de `ja_existe` casava:
  a mídia nunca era gerada e nunca aparecia no site, sem erro em lugar nenhum — o
  desfecho silencioso que esta skill declara ser o pior. `.parcial` e `.desconhecido`
  saíram do glob.

### Testes
- `test_container_de_video_nao_vira_m4a` e `test_parcial_orfao_nao_conta_como_feito`.
  O segundo falha contra a 0.3.0 com "o .parcial contou como feito"; o primeiro
  demonstra o antigo devolvendo `.m4a` para `ftypisom`, destino
  `video-x.mp4.m4a.desconhecido`.

## [0.3.0] - 2026-08-06

### Corrigido

- **`Relatorio.codigo_saida` era CÓDIGO MORTO.** A propriedade existia e **nenhum chamador a
  usava**: `nlm_run.py` remontava `2 if falhou else 0` à mão e a quota noutro ponto,
  `nlm_coleta.py` idem. A regra do código de saída vivia num lugar que ninguém lia — então
  acrescentar `fontes_faltando` só a ela não teria mudado nada. Os dois `main()` passam a
  consultar o relatório, tomando o **pior** código entre os pacotes processados.
- **Fonte declarada que falta em disco passa a sair 2.** Notebook montado sem a lei que o
  próprio pacote declara não é sucesso: a "pendência nomeada" ia só para o stdout, e quem
  automatiza olha o **exit code**, que dizia que estava tudo bem. A quota mantém precedência
  (4), porque é o único caso em que "rode amanhã" é a instrução certa.
- O aviso das fontes faltantes sai junto do **bloco final** do `nlm_run`, não no meio: mensagem
  no meio de saída longa não se lê.

### Adicionado

- **`notebooklm_fontes_subidas` e `notebooklm_fontes_faltando` gravados no pacote.** Antes o
  relatório morria no stdout da execução e não havia como saber, depois, com que fontes um
  podcast foi gerado — a não ser abrindo o notebook. O prefixo `notebooklm_` é deliberado:
  `herdar_campos` herda por prefixo, então os campos sobrevivem a toda regeração futura do
  pacote sem código novo. Fontes que já estavam no notebook entram na conta, porque também
  sustentam a mídia gerada.

## [0.2.1] - 2026-07-31

### Corrigido
- **O `requirements.txt` instalava a versão que a 0.2.0 tinha acabado de diagnosticar
  como culpada.** O pin era `>=0.3.4,<0.4`, mas todo o ciclo foi verificado contra a
  **0.7.3**, e a 0.3.4 é justamente a faixa que grava a credencial em outro caminho —
  a causa do `Auth not found` registrado abaixo. Quem seguisse o `README` e rodasse
  `pip install -r` recebia o bug pronto. A faixa passa a ser `>=0.7.3,<0.8`, com o
  motivo no próprio arquivo para ninguém baixar de volta sem saber o que quebra.

## [0.2.0] - 2026-07-31

A **camada de rede**. A skill passa a criar o notebook, subir as fontes, disparar as
gerações e coletar os arquivos — verificado ponta a ponta contra o NotebookLM real.

### Adicionado
- `scripts/porta.py` — a fronteira. **A fronteira é a CLI, não a API Python**: a
  biblioteca expõe as duas, mas a API é `async` e mora em módulos com underscore que o
  próprio projeto declara instáveis; a CLI é a superfície pública, devolve JSON e foi
  a que se verificou em campo. Por subprocess, a skill fica **síncrona** como o resto
  do repositório, e a degradação vira trivial: sem o executável, não há o que importar.
  O vocabulário de estado é **nosso**, não o da biblioteca — é o que faz a fronteira
  sobreviver ao Google renomear coisas. A `PortaFalsa` vive no mesmo módulo do
  Protocol, e há teste comparando as assinaturas: dublê e interface não podem divergir
  sem alguém ver.
- `scripts/executor.py` — junta plano e porta. **Não recria notebook que já existe**
  (reexecutar sobre 66 assuntos criaria 66 duplicados e queimaria a quota) e **não
  ressobe fonte que já está lá**. A quota é tratada **por tipo**: esgotar áudio não
  impede report, cujo teto é muito mais folgado.
- `scripts/nlm_run.py` e `scripts/nlm_coleta.py` — os dois comandos. O `run` **não
  espera**: são minutos por item, e 66 itens seriam horas com um processo segurando a
  sessão. Ele grava os `task_id` e diz o comando da coleta; a coleta roda quantas
  vezes quiser.
- **Código de saída 4 para quota**, separado do 2. É o único caso em que "rode de novo
  amanhã" é a instrução certa, e o relatório diz que o teto **não** é informado pelo
  servidor — o que se sabe é que ele recusou.
- 19 testes novos, todos com o dublê e sem rede.

### Corrigido
- **`Auth not found` logo depois de um login bem-sucedido.** Com duas instalações da
  biblioteca (uma no `~/.local`, outra na venv do projeto), o `PATH` escolhe a errada —
  e as versões guardam a credencial em caminhos **diferentes**: a 0.3.x em
  `$NOTEBOOKLM_HOME/storage_state.json`, a 0.7.x em `profiles/<nome>/`. Os comandos
  passam a preferir o `notebooklm` da venv do projeto, e caminho explícito continua
  sendo respeitado. Foi encontrado rodando de verdade, não em teste.

### Onde cada dado mora
- **Durável e humano → frontmatter do pacote**: `notebooklm_id`, `notebooklm_url`,
  `notebooklm_status`, `notebooklm_gerado_em`. O usuário os lê no Obsidian e o site os
  publica.
- **Volátil e de máquina → sidecar `_notebooklm-estado.json`**: os `task_id` em voo.
  Não vão para o frontmatter porque são ruído num documento curado; porque mudam a
  cada execução, e cada mudança dispararia o backup `.bak.md` do gerador; e porque um
  `task_id` velho é indistinguível de um vivo — a consulta devolve "pendente" para
  tarefa desconhecida, daí também o teto de idade de 6 h na coleta.

## [0.1.0] - 2026-07-31

Primeira versão: **camada de contrato**. Lê o pacote, decide o que gerar, nomeia a
saída e grava os metadados de volta no vault. **Ainda não fala com o NotebookLM** —
a fronteira de rede é a próxima etapa, e foi separada de propósito: a lógica de
negócio é stdlib puro e testável sem conexão, então quando o Google mudar algo por
baixo da biblioteca, quebra num arquivo só.

### Adicionado
- `scripts/pacote.py` — único módulo que toca o `_fonte-notebooklm.md`. Lê o
  frontmatter (nome do notebook, `arquivo_*` de cada gerável, `notebooklm_*`), um
  prompt por gerável e a lista de fontes; resolve cada fonte num arquivo real do
  disco; e grava campos de volta de forma **atômica**, preservando o resto byte a
  byte. Pacote sem frontmatter **falha alto**: seguir em frente criaria um notebook
  sem saber para qual assunto.
- `scripts/plano.py` — decide o que gerar, pulando o que já tem arquivo na pasta
  (mesma regra de presença que o site usa, para não haver um segundo lugar guardando
  "isto já foi gerado"). Valida `--midias` à mão, no padrão do `--formatos` do
  `fetch_lei.py`, nomeando as opções válidas em vez de falhar seco. Deriva a URL do
  notebook do id, sem rede. E adivinha o container pelos **bytes**, porque a
  biblioteca grava no caminho que recebe: nome com extensão errada não vira outro
  tipo de mídia, vira **invisível** para o site — pior, por ser silencioso.
- 26 testes, verdes **sem** a `notebooklm-py` instalada. Os pacotes usados como
  fixture são gerados pelo `notebooklm_pack.py` de verdade, e há guarda cruzada que
  falha se a `concurso-publica` mudar as extensões aceitas para podcast.

### Verificado em campo (2026-07-31)

Primeira execução real contra o NotebookLM, com a `notebooklm-py` **0.7.3** e conta
dedicada. O que se confirmou:

- **`notebooklm login` não funciona nesta versão.** Ela espera a página no host antigo
  (`page.wait_for_url` em `cli/services/playwright_login.py`), e desde o rebrand
  "Gemini Notebook" o Google leva a sessão para `notebook.google.com`. A espera de 5
  minutos estoura sempre. `NOTEBOOKLM_BASE_URL` **não** contorna: o host novo não está
  na lista branca de `_env.py`. Contorno documentado no README — `--browser-cookies`,
  que nem usa Playwright — e `scripts/salvar_sessao.py` para recuperar um login que
  já aconteceu no perfil persistente.
- **Só a detecção quebra.** Com a credencial salva, `auth check`, `list`, `create`,
  `source add`, `generate audio` e `share` respondem normalmente. O `auth check`
  mostra `OSID` nos **dois** hosts.
- **O título da fonte é o nome do arquivo.** `source add` não recebe título, e isso é
  sorte boa: os prompts do pacote ancoram na nota **pelo nome do arquivo**, então a
  âncora resolve sozinha. Regra que decorre disso: **nunca renomear no upload**.
- **A URL de compartilhamento é a que `plano.url_do_notebook()` deriva**, byte a byte
  — confirmado contra o `share_url` devolvido pelo Google. Derivar não custa rede;
  `share public` é a chamada que muda acesso, e é outra coisa.
- **O idioma é `pt_BR`, com underscore.** O default da biblioteca é `en` — esquecer
  produziria podcasts em inglês e queimaria a quota do dia.
- **O container do áudio é `.m4a`, e a incógnita está resolvida.** O download chega
  como ISO-BMFF de brand `dash` (`ftypdash`), **AAC estéreo, ~257 kbps**, fMP4
  auto-contido — `moov` no início, seguido de `sidx`/`moof`/`mdat`. Toca no `<audio>`
  do site, e `.m4a` é extensão correta para ele. Ou seja: o nome que o pacote já
  declarava estava certo, e a checagem por bytes confirma em vez de presumir.
- **Ciclo completo verificado num assunto real** (`especificos-cargo ·
  populacao-situacao-rua · padrao--dec-7053`): notebook criado, 5 fontes subidas,
  podcast de **17 min** gerado com o prompt do pacote, link de compartilhamento
  ativo, metadados gravados no vault e **o site publicando o player sem nenhum passo
  manual** — inclusive o botão "Abrir no NotebookLM", que veio do `notebooklm_url`
  que a automação escreveu.

### Decidido
- **Mapa mental fora da automação, por ora.** Duas razões técnicas: a biblioteca não
  aceita prompt customizado para ele — o `PROMPT_MINDMAP` do pacote não seria
  enviado — e o download vem em **JSON**, que o `CATALOGO_MIDIAS` da
  `concurso-publica` não reconhece: o arquivo ficaria invisível no site. Pedir
  `mapa-mental` é **recusado com a razão**, não ignorado.
- **Default `podcast:deep-dive`**, com `nada` e `tudo` como tokens especiais.
- **O prompt enviado é o do pacote, byte a byte.** Reescrevê-lo aqui criaria duas
  versões do mesmo texto — a que o usuário copia no site e a que a automação manda.

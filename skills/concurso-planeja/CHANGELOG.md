# Changelog — concurso-planeja

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

## [0.11.1] - 2026-12-11

### Corrigido
- **Nada mandava levar os temas da discursiva na reconciliação** (`SKILL.md`, "Quando o edital
  sai"). Escritos do zero na pasta da oficial, os temas ganham outro id, e o plano volta a
  propor o que a pessoa já treinou. Agora vão com o mesmo id e o mesmo título, com as bases
  conferidas contra o edital novo. Nenhum script mudou.

## [0.11.0] - 2026-12-08

### Adicionado
- **O plano de quem estuda mais de um cargo** (fase 5b do ADR de 08/12/2026). Um check-in e
  um plano por pessoa, juntando todas as inscrições vivas; até aqui a pessoa inscrita em
  dois cargos era recusada (`varios_cargos`).
  - O ciclo é um só: a matéria é o par (inscrição, matéria), com o peso dentro da sua
    prova vezes a **fatia** da inscrição. A fatia é automática (o que falta estudar em
    cada prova × a urgência: 1 sem data ou a 180 dias ou mais, até 3 no dia da prova) ou a
    declarada no check-in (`divisao:: BB 70%, PRF 30%`, pergunta que só aparece com mais de
    um concurso). Divisão que não cita todos, cita um desconhecido ou não soma 100% é
    recusada (`divisao_invalida`).
  - A unidade passa a ser (concurso, chave): no mesmo concurso a matéria do `_COMUM` é
    estudada uma vez e conta nos dois cargos; entre concursos a mesma chave não se
    confunde.
  - Simulado com a frequência da pessoa, um por vez, para o cargo cujo último simulado é o
    mais antigo; discursiva alternando entre os cargos que a têm.
  - No `.json`, cada item leva `concurso` e `cargo`, e o plano traz `inscricoes` e
    `divisao`; no `.md`, uma linha por prova no cabeçalho e a coluna Concurso no ciclo.
- `perfil.py ler|preencher --inscricao CONCURSO/CARGO`, para a pasta da pessoa inscrita em
  mais de um cargo; sem ele, a recusa diz quais inscrições há.
- Painel de vários cargos: o tempo uma vez só e uma seção por inscrição; no
  `00-PAINEL.json`, `inscricoes` com as matérias e os simulados de cada uma.
- `tests/test_varios_cargos.py`: dois cargos do mesmo concurso, dois concursos, divisão
  automática, declarada e recusada, urgência, simulado único, discursiva alternada e o
  painel. Falham na 0.10.0.

### Alterado
- `planejador_versao` 4. Com uma inscrição, o plano é o de antes: o da pessoa do BB,
  refeito, saiu igual ao gravado item por item, e o painel saiu idêntico.
- O histórico de uma inscrição conta o estudo e a revisão feitos em outro cargo do mesmo
  concurso, nas matérias que os dois têm; simulado, correção e discursiva continuam do
  cargo.
- `iniciar_pessoa.py` não avisa mais que o plano de vários cargos não existe: diz como
  responder e gravar o perfil do cargo novo.

## [0.10.0] - 2026-12-08

### Alterado
- **A pessoa tem pasta própria** (ADR de 08/12/2026): `_PESSOAS/{PESSOA}/` guarda o perfil
  dela (rotina, tempo, como estuda, simulados, discursiva, site), os check-ins, os planos e
  o painel; `{CARGO}/10-ESTUDO/{PESSOA}/` passa a ser a **inscrição** no cargo, com o
  `perfil-do-cargo.md` (nível nas matérias, banca, concursos anteriores, meta) e os
  simulados. É o primeiro passo do plano de quem estuda mais de um concurso: o tempo do
  dia é um só, então o check-in e o plano também.
- Cada pergunta tem um dono (`Campo.dono`). O questionário passa à versão 3: cada nota
  numera as próprias perguntas, e `perfil.py questionario --so pessoa|cargo` dá só uma
  delas (quem já tem o perfil responde só o do cargo novo). `perfil.py ler` e `preencher`
  recebem a pasta da pessoa e juntam ou distribuem as respostas pelas duas notas; resposta
  mandada à nota errada é recusada.
- `iniciar_pessoa.py` cria a nota que falta (a da pessoa, a do cargo ou as duas) e avisa
  quando a pessoa já está inscrita noutro cargo; `--copiar-respostas-de` aponta para o
  `perfil-do-cargo.md` da versão anterior e traz só as respostas do cargo.
- `checkin.py`, `planejar.py` e `painel.py` recebem `_PESSOAS/{PESSOA}`. O cargo vem da
  inscrição viva; cada plano diz no `.json` o `concurso` e o `cargo`, e o histórico lê os
  planos da prevista pela cadeia `reconciliado_de` (os simulados, nas inscrições de cada
  versão). O `plano_anterior_versao` do check-in passa a ser o concurso do plano.

### Adicionado
- `migrar_pessoa.py`: leva a pasta de antes da 0.10.0 para o formato novo. Divide o perfil
  pelo dono de cada resposta, move check-ins, planos e painel (iguais, conferidos por hash;
  o único link trocado é o `checkin:` do plano) e deixa os simulados no cargo. Simula por
  padrão, faz backup fora do vault e recusa sem gravar: pasta da pessoa que já existe,
  resposta pessoal diferente em dois cargos, planos em mais de uma pasta. Numa cópia do BB,
  o plano e o painel refeitos depois da migração saíram iguais aos de antes.
- Recusa `varios_cargos` no check-in e no plano de quem está inscrita em mais de um cargo,
  até existir o plano que reparte o tempo (5b do ADR); `sem_inscricao` para quem não está
  inscrita em nenhum.
- Convenção "A pessoa tem pasta própria, e o tempo do dia é um só".

## [0.9.1] - 2026-12-08

### Alterado
- "Quando o edital sai" diz que a tabela de equivalência (`equivalencias.json`) também é o
  que o `transportar_aprofundamento.py` da `concurso-aprofunda` usa para levar o
  aprofundamento para a oficial com o tópico novo de cada assunto.

## [0.9.0] - 2026-12-07

### Adicionado
- **`continuidade.py`: o par de cada tópico entre versões do concurso.** A chave da unidade
  sai do título do tópico no mapa. Se o edital oficial reescreve o título, o estudo feito na
  prevista deixava de ser reconhecido: voltava como estudo do zero e a revisão sumia.
  - **Como casa:** o script lê o literal do edital que cada mapa guarda (`### Tópicos do
    edital (literais)`) e propõe, para cada tópico de cada versão anterior, o da versão viva.
  - **Os três resultados:**
    - `certo`: mesma chave, ou o mesmo literal num tópico só;
    - `provavel`: literal parecido, pela regra do `diff_editais.py` da concurso-prep, copiada
      e conferida por teste. Espera decisão e não é usado enquanto isso;
    - `sem_par`.
  - **Decisões:** vêm num JSON (`--decisoes`) e se preservam nas execuções seguintes.
  - **Gravação:** grava `{CARGO}/10-ESTUDO/equivalencias.json` na versão viva, com simulação
    e backup fora do vault.
- **O histórico das versões anteriores é lido traduzido** pela tabela (`progresso.py`). Sem a
  tabela, ou com par provável sem decisão, o plano avisa e diz o comando.
- **`conteudo.topicos_do_mapa` entrega o literal do edital de cada tópico.**

## [0.8.0] - 2026-12-07

### Corrigido
- **O estudo feito nunca some calado.** O plano reconhece o estudo pela chave da unidade, e
  a chave muda quando o conteúdo muda. Antes:
  - a revisão de unidade que não existia mais era descartada sem aviso;
  - o tópico estudado pelo mapa que ganhava assuntos voltava como estudo do zero, um por
    assunto, sem as revisões.

  Agora o histórico é traduzido para o conteúdo atual antes de planejar e de montar o painel
  (`progresso.traduzir_para_o_conteudo`):
  - **Tópico que ganha assuntos:** cada assunto herda o estudo e as revisões do tópico, com
    a mesma data, e a revisão seguinte já aponta para a nota do assunto. A sessão continua
    contando uma vez.
  - **Unidade estudada que sumiu:** vira aviso no plano e no painel, com a chave.
- **O primeiro check-in da oficial pergunta pelo último plano da prevista.** O
  `plano_anterior` segue a cadeia `reconciliado_de`, e a nota leva `plano_anterior_versao`.
  O `feitos::` respondido na oficial vale para os itens daquele plano. Antes, o check-in não
  tinha plano anterior, e o que a pessoa fez por mensagem se perdia.
- Os três testes novos usam um concurso reconciliado de verdade, pelo `reconciliar.py` da
  concurso-prep, e falham na 0.7.0.

## [0.7.0] - 2026-12-07

### Adicionado
- **`00-PAINEL.json` na versão 2**, com dois campos novos para os gráficos da página de
  estudo do site (concurso-publica 0.32.0):
  - **`periodos[].por_dia[]`:** para cada dia do check-in e do plano, o disponível, o
    planejado e o feito, em minutos. O feito conta no dia para o qual o item foi
    planejado, porque o check-in por mensagem diz o que foi feito, mas não quando.
  - **`simulados[]`:** os simulados corrigidos, com total, se passaria, acerto por
    matéria e causas contadas. Esses números o painel já calculava e não gravava.
- O teste do JSON confere que o `por_dia` soma o planejado e o feito do período e repete o
  disponível de cada dia do check-in, inclusive o de 0 h. O teste falha na 0.6.0.

## [0.6.0] - 2026-12-07

### Adicionado
- **"Mapa mental" entre as opções da pergunta 10** (como a pessoa aprende): `mapa_mental`.
  A primeira pessoa a responder o questionário o citou, e a resposta não tinha onde entrar:
  fora das opções, ela foi recusada e acabou nas observações. "Flash card", em duas
  palavras, passa a ser lido como `flashcards`. A pergunta não muda de sentido, então
  `questionario_versao` continua 2.

## [0.5.0] - 2026-12-07

### Adicionado
- **A pergunta `publicar_no_site` no perfil** (questionário 2). Ela vem por último, para
  não mudar a numeração das perguntas da versão 1. É opcional e o padrão é **não**:
  "quer ver o seu plano, o painel e os simulados no site de estudo da casa? Ele abre em
  qualquer aparelho ligado à rede de casa, sem senha." É a única resposta gravada na forma
  canônica (`sim`/`não`, campo `canonico`): quem a lê é a `concurso-publica`, que não tem
  a lista de sinônimos daqui. Um "claro" vira `sim` na nota.
- **`00-PAINEL.json`, ao lado do painel.** São os números da nota em dado: por período,
  o tempo, os itens e **os ids feitos**; por matéria, as unidades estudadas. A página de
  estudo do site lê este arquivo e não refaz a conta pelas caixas. O "feito" é a união da
  caixa, do `feitos::` do check-in e do simulado corrigido, e só esta skill sabe calculá-la.
  Medido no ensaio: pelas caixas, 0 de 44 itens feitos; pelo painel, 2 de 44 (5 h 50 de
  30 h). O JSON acompanha a nota: é gravado quando ela é, ou sozinho quando ela já está
  igual e o JSON falta. Com a nota em `CONFLITO`, não é tocado (`status_json` no JSON de
  saída).

### Corrigido
- **O `perfil.py preencher` recusava campo que a nota não tem.** Com isso, os perfis já
  criados, com o questionário 1, não teriam onde gravar a resposta nova. Agora a linha
  que falta é acrescentada no fim da seção dela (ou numa seção nova), com o número
  seguinte ao maior da nota, e nenhuma resposta dada muda. A operação sai marcada com
  `linha_nova`. Campo da discursiva ausente continua recusado: a ausência pode ser o
  cargo sem discursiva.

## [0.4.0] - 2026-12-07

### Adicionado
- **`simulados.py`: os simulados da pessoa, lidos da pasta dela.** O que a
  `concurso-simula` grava em `simulados/SIM-NN/` — `simulado.json`, `resultado.json` e as
  linhas `causa-NN::` do `resultado.md` — é lido sem importar código dela: cada skill é
  instalada sozinha, e o contrato é o arquivo. Causa fora das quatro (conteúdo,
  interpretação, distração, tempo) não é trocada pela mais parecida: vira lacuna com o
  texto que a pessoa escreveu.
- **O simulado do plano é o montado.** Quando o simulado vence, o item aponta para o
  `SIM-NN` montado e ainda não corrigido (caderno e folha de respostas), e a correção, para
  o resultado. Sem um montado e com prova de treino no banco, o item diz "a montar" e a
  saída traz `montar_simulado`. Sem banco, continua a prova anterior do cargo em PDF. O
  item do plano ganha a chave `simulado`.
- **O simulado corrigido conta como feito**, mesmo sem a caixa marcada, com a data em que
  foi feito; o corrigido fora de qualquer plano também conta para o próximo vencimento.
- **Painel:** tabela dos simulados (nota, se passaria, erros e brancos, quantos sem causa),
  acerto por matéria somado nos simulados, os dez tópicos com mais erros e brancos (com
  link para o cabeçalho do mapa) e a contagem das causas; nas lacunas, o simulado montado e
  não corrigido, o erro sem causa e a causa inválida.

### Mudado
- `planejador_versao` 3: o texto do item de simulado e de correção mudou.

## [0.3.0] - 2026-12-07

### Adicionado
- **`temas.py`: os temas prováveis da discursiva do cargo**, em
  `{CARGO}/07-DISCURSIVA/temas-provaveis.md`. Quem escolhe é o agente; quem valida e
  escreve é o script. Todo tema traz pelo menos uma base — conteúdo do edital, atribuição
  do cargo, tema que a banca já cobrou, notícia do radar ou atualidade — com a fonte num
  arquivo da pasta do concurso que existe (endereço externo só para atualidade). Tema sem
  base, fonte inexistente ou tipo desconhecido recusa o JSON inteiro. Nota existente é
  preservada: os temas novos são acrescentados ao fim; `--forcar` reescreve com backup fora
  do vault. Cada tema é um H2 com `<!-- tema:id -->` logo abaixo.
- **A discursiva do plano roda os temas**: o próximo da nota que a pessoa ainda não treinou
  (pelo `tema_id` do item feito); o não feito volta; esgotada a lista, recomeça pelo
  treinado há mais tempo. O item liga a nota de temas e a de critérios da concurso-prep.
- **`painel.py`: o painel da pessoa** (`00-PAINEL.md`), derivado dos planos e dos
  check-ins — tempo declarado, planejado e feito por período; sessões, unidades e revisões
  por matéria; simulados e discursivas; lacunas. O hash do corpo vai no frontmatter:
  painel editado à mão é `CONFLITO` e não é tocado sem `--forcar`.
- **`fase.py`: a fase do estudo**, pela data da prova e pelas faixas de `cronograma.fases`
  do `config.yml` da concurso-prep (lidas de lá, com PyYAML opcional), contando do primeiro
  plano da pessoa. Vai no cabeçalho do plano, no JSON e no painel; sem data de prova, não há
  fase. Nesta versão informa e não muda o ciclo.
- **`--orientacoes`** no `planejar.py`: o recado curto do agente para o período (até 12
  linhas e 1.500 caracteres; sem título, caixa ou comentário), numa seção antes dos dias,
  com o hash nas `entradas` do JSON.
- `planejador_versao` 2; itens de discursiva com `tema_id` e `tema`; `fase` no JSON;
  `proximo_passo` (o comando do painel) depois de gravar.
- `conteudo.notas_de_discursiva` separa a nota de temas da de critérios.
- Duas regras novas no `CONVENCOES.md`, indexadas no `CLAUDE.md` da raiz.

### Medido
- As cinco provas anteriores do BB no vault (Agente Comercial 2023 A, B e C; Agente de
  Tecnologia 2021 e 2023) trazem a proposta de redação: pessoas com deficiência, internet e
  desinformação, desbancarizados e cidadania, educação na pandemia, bom atendimento nas
  instituições financeiras. A nota de discursiva do cargo listava 10 temas prováveis sem
  nenhuma base — e dizia "20 a 30 linhas", quando as cinco provas pedem 25 a 30.
- Ensaio na cópia do BB fora do vault: 11 temas gravados e relidos; o plano de duas
  semanas pôs um tema por semana, na ordem; o site publicou a nota na seção Discursiva sem
  os comentários de id, e `10-ESTUDO/` continuou fora.

### Ainda não
- A fase mudando o ciclo (a reta final trocando estudo novo por questões) depende do banco
  de questões da `concurso-simula`.
- Correção da redação.

## [0.2.0] - 2026-12-06

### Adicionado
- **`planejar.py`: o plano do período, calculado por script.** A mesma entrada dá o mesmo
  plano. Ciclo, não grade: cada matéria recebe uma fatia das sessões proporcional a
  `pontos na prova × (1 − domínio)` — os pontos vêm da matriz da prova do cargo
  (concurso-prep 1.20.0) e o domínio do nível declarado no perfil —, e a próxima sessão vai
  para a matéria mais atrasada em relação à sua fatia, contando o que foi FEITO. Unidade de
  estudo é um assunto aprofundado do tópico (pelo `topico_id` que ele declara; `detalhado`
  antes de `padrão`) ou o tópico do mapa quando não há assunto. Revisões de 15 min a +1,
  +7 e +30 dias, até 1/3 do dia; simulado completo (uma prova anterior do cargo ainda não
  feita) no dia com mais tempo quando vence, com a correção no dia seguinte; discursiva a
  cada 7 dias; a revisão pedida no check-in. Saem `planos/<período>.md` e o `.json` que diz
  o que é cada item. Plano existente é `PULADO`; `--forcar` regera com backup fora do vault
  e é recusado se já há caixa marcada.
- **`checkin.py`: o check-in curto de cada período** — o tempo de cada dia, o que foi feito
  do plano anterior (a lista vem numerada, com o id de cada item), o que rever e o que
  mudou. Nota no vault, texto para mensagem, leitura e preenchimento com o mesmo padrão do
  perfil. Período que cruza outro é recusado.
- **`progresso.py`**: o que a pessoa fez, pelas caixas dos planos dela (com a data do `✅`
  do plugin Tasks) e pelos números de `feitos::` do check-in, lidos pelo id e nunca pela
  prosa. Segue a cadeia `reconciliado_de`: o que foi estudado na versão prevista não volta
  ao plano da oficial.
- **`conteudo.py`**: o que o plano lê do concurso. Os ids de tópico são os da
  concurso-aprofunda (teste compara as duas implementações nos mesmos mapas).
- `nome_do_cargo` passou para o `planeja_comum.py` (o plano e o perfil usam).
- Quatro regras novas no `CONVENCOES.md`, indexadas no `CLAUDE.md` da raiz.

### Medido
- Ensaio numa cópia do BB fora do vault, com uma pessoa fictícia e três semanas: o ciclo
  distribuiu as sessões pelas 8 matérias do Agente Comercial; o que foi marcado no
  Obsidian e o que foi informado por mensagem contaram; o não feito voltou de onde parou;
  o simulado caiu no sábado de 6 h com a prova A do Agente Comercial 2023.
- A primeira versão das revisões acumulava: três revisões de 15 min por sessão de estudo de
  50 min (45 min) não cabem em 1/3 do dia, e numa semana de 1 h por dia sobravam 11. Daí a
  regra de absorção e o horizonte de 60 dias.

### Ainda não
- Painel da pessoa (`00-PAINEL.md`), temas prováveis de discursiva, fases pela data da
  prova (`config.yml`) e o simulado montado do banco de questões (`concurso-simula`).

## [0.1.0] - 2026-12-06

### Adicionado
- **Skill nova.** Plano de estudo por pessoa, começando pelo cadastro e pelo questionário
  de perfil. O plano do período (`planejar.py`) fica para a 0.2.0.
- **`10-ESTUDO/{PESSOA}/` por cargo.** Tudo o que é de uma pessoa mora na pasta dela: no
  BB_2027_PREVISTO duas pessoas estudam o mesmo cargo, e as caixas de marcar das notas de
  conteúdo (5 marcadas de 1.357) não dizem de quem é o progresso.
- **`perfil.py`**: as perguntas num lugar só (`CAMPOS`), de onde saem a nota do vault
  (`campo:: valor` e tabela de matérias com o id em comentário), o texto para mandar por
  mensagem e o roteiro em JSON (`questionario --json`: número da pergunta → campo, porque a
  numeração muda com o cargo). `ler` normaliza as respostas e devolve as pendências;
  `preencher` grava um JSON de respostas, com simulação por padrão, tudo-ou-nada quando há
  resposta inválida, `CONFLITO` para resposta já dada e `--forcar` com backup fora do
  vault. O `status` do perfil passa de `pendente` a `ativo` quando nada mais falta.
- **`iniciar_pessoa.py`**: cria a pasta e o perfil em branco com as matérias do cargo
  (`materias[].cargos_ids`) e as perguntas da discursiva só quando o cargo tem discursiva.
  Recusa a versão substituída (com o nome da viva) e a versão leve sem pasta de cargo;
  ecoa sempre o apelido derivado; nunca toca perfil existente. `--copiar-respostas-de`
  leva as respostas de outra versão do concurso (só as matérias que existem nas duas).
- `CONVENCOES.md` com as cinco regras da skill, indexadas no `CLAUDE.md` da raiz.

### Medido
- No BB (Agente Comercial): 8 matérias na tabela (as 4 básicas comuns, Conhecimentos
  Bancários e as 3 específicas do cargo; nenhuma do Agente de Tecnologia) e 19 perguntas
  (17 sem discursiva).

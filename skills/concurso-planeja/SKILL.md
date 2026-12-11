---
name: concurso-planeja
version: 0.11.1
description: >
  Use quando o usuário quiser montar o PLANO DE ESTUDO de uma pessoa para um concurso que
  já tem pasta no vault — começando pelo cadastro de quem vai estudar e pelo questionário
  de perfil (rotina, horas por semana, nível em cada matéria do cargo, como aprende,
  simulados, discursiva, meta). Cada pessoa tem a própria pasta em `_PESSOAS/{PESSOA}/`
  (perfil, check-ins, planos, painel), porque o progresso e o tempo são de cada uma, e uma
  inscrição em cada cargo que estuda, `{CARGO}/10-ESTUDO/{PESSOA}/` (o nível nas matérias
  dele e os simulados): duas pessoas podem estudar o mesmo cargo. O questionário sai como nota no vault e como texto para mandar
  por mensagem a quem não usa o Obsidian; a resposta colada na conversa é transcrita e
  gravada com simulação antes. A cada período, um check-in curto (o tempo de cada dia e o
  que foi feito do plano anterior) vira o plano daqueles dias: um ciclo pesado pela matriz
  da prova e pelo nível da pessoa, com revisões espaçadas, simulado completo e discursiva,
  calculado por script, e um painel da pessoa (tempo planejado e feito, matérias, lacunas).
  A discursiva usa os temas prováveis do cargo, cada um com a base que o sustenta (edital,
  atribuição do cargo, tema que a banca já cobrou, radar). Nada é planejado sem o perfil e
  o check-in respondidos, e nada é gerado sem pedido. Triggers - "montar o plano de estudo
  da X", "plano da semana da X", "cadastrar quem vai estudar o concurso", "questionário de
  estudo", "perfil de estudo", "mandar o questionário para a X", "registrar as respostas
  da X", "check-in da X", "rotina de estudo da X", "o que a X fez do plano", "o perfil da X
  está completo?", "painel da X", "como a X está indo", "temas prováveis da redação",
  "temas da discursiva do cargo".
---

# concurso-planeja

Planeja o estudo **de uma pessoa** para um concurso que já existe no vault. O plano nunca
nasce do nada: nasce do perfil que a própria pessoa respondeu e, depois, do que ela fez
nos planos anteriores e nos simulados.

> **Estado desta versão (0.11.1):** cadastra a pessoa, cuida do questionário de perfil, do
> check-in de cada período, monta o plano (com o tema da discursiva, a fase do estudo e as
> orientações do período) e o painel da pessoa; escreve os temas prováveis da discursiva
> do cargo. O simulado do plano é o que a `concurso-simula` montou para a pessoa, e o painel
> lê a correção dele. Quem estuda **mais de um cargo** tem um check-in e um plano só, com o
> tempo repartido entre eles (passo 6). **Ainda não:** a equivalência de tópicos entre
> concursos (fase 5c: hoje o estudo de um concurso não conta no outro) e a fase mudando o
> ciclo (hoje ela só informa).

## Onde mora cada coisa

A pessoa tem **duas pastas** (ADR de 08/12/2026, "a pessoa tem pasta própria"):

```
30_AREAS/CARREIRA/CONCURSOS/
├── _PESSOAS/{PESSOA}/                     o que é dela, em qualquer concurso
│   ├── perfil.md                          rotina, tempo, como estuda, simulados, site
│   ├── checkins/  planos/                 um por período — o tempo do dia é um só
│   └── 00-PAINEL.md · 00-PAINEL.json
└── {CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/  a inscrição naquele cargo
    ├── perfil-do-cargo.md                 o nível nas matérias, a banca, a meta
    └── simulados/SIM-NN/                  da concurso-simula: são da prova do cargo
```

O perfil do cargo existir é a pessoa estar inscrita nele. Cada pergunta do questionário
tem um dono (`Campo.dono`, em `perfil.py`), e é ele que diz em que nota ela mora. A pasta
de antes da 0.10.0 (tudo no cargo) vai para o formato novo com o `migrar_pessoa.py`.

## Pré-condições

1. A pasta do concurso existe (`30_AREAS/CARREIRA/CONCURSOS/{CONCURSO}/`) e é a **versão
   viva** — nenhuma irmã declara `reconciliado_de` apontando para ela.
2. A pasta do cargo existe (`{CONCURSO}/{CARGO}/`). A versão leve de um concurso sem edital
   (`gerado_sem: ["pasta do cargo", …]`, como a ANPD prevista) não tem: o perfil nasce
   depois da reconciliação com o edital. O questionário em texto pode ser respondido antes.
3. Para o **plano**: a matriz da prova do cargo no `.meta.json`
   (`estrutura_prova_por_cargo[CARGO].objetiva` — quantas questões e quanto vale cada
   matéria). Quem grava é a concurso-prep: `scripts/matriz_prova.py <CONCURSO> --cargo
   <CARGO>` (simula; `--aplicar` com o ok do dono). Sem ela o planejador recusa — peso
   inventado é pior que peso ausente.

Os scripts ficam em `scripts/`, relativos a esta pasta. Todos simulam por padrão, gravam
só com `--aplicar` e devolvem um JSON no stdout (código 0 = feito ou nada a fazer; 1 = o
resultado não é o que a simulação previu; 2 = recusado, nada gravado).

## Privacidade — antes de tudo

O nome real das pessoas e as respostas delas (rotina, cansaço, ansiedade…) **ficam só no
vault**. Não vão para o repositório, PR, log, commit nem prompt de subagente. A pasta da
pessoa usa um **apelido** combinado com o dono. O JSON de respostas que você monta para
`perfil.py preencher` e `checkin.py preencher` vai para um arquivo temporário fora do vault e do repositório (a
pasta de rascunho da sessão) e é apagado depois.

## Fluxo

### 1. Cadastrar a pessoa

Confirme com o dono o concurso, o cargo e o apelido. Depois simule:

```bash
python3 scripts/iniciar_pessoa.py --concurso-dir <CONCURSO> --cargo <CARGO> --pessoa <APELIDO>
```

Mostre ao dono o que o JSON diz: o nome da pasta (`pessoa` — o apelido derivado é sempre
ecoado, e vira aviso se difere do informado), as matérias que entraram na tabela, se há
perguntas de discursiva, as tags e quem mais já estuda o cargo (`pessoas_no_cargo`). Com o
ok, rode de novo com `--aplicar`. Nascem as duas notas: `_PESSOAS/{PESSOA}/perfil.md` e o
`perfil-do-cargo.md` da inscrição. Nota que já existe é `PULADO` e nunca é regerada: quem
já tem o perfil (de outro concurso) ganha só o do cargo novo, e o JSON diz o que fazer: as
perguntas do cargo (`perfil.py questionario --so cargo`) e a gravação na inscrição nova
(`perfil.py preencher <pasta da pessoa> --inscricao CONCURSO/CARGO`). Com mais de uma
inscrição, `perfil.py ler` e `preencher` sobre a pasta da pessoa pedem o `--inscricao`.

### 2. Mandar o questionário

```bash
python3 scripts/perfil.py questionario --concurso-dir <CONCURSO> --cargo <CARGO>
```

Entregue o texto ao dono, que manda à pessoa. Quem já tem o perfil pessoal (de outro
concurso) responde só o do cargo: `--so cargo`. Quem usa o Obsidian pode responder direto
nas notas (a resposta vai depois do `::`, na mesma linha).

### 3. Registrar as respostas que chegaram por mensagem

1. Pegue o roteiro da numeração — ela muda com o cargo:
   `perfil.py questionario --concurso-dir <CONCURSO> --cargo <CARGO> --json`.
2. Transcreva a resposta colada num JSON, **com as palavras da pessoa**:
   `{"campos": {"horas_semana": "de 5 a 10 h", …}, "materias": {"<materia_id>": {"nivel": 2, "gosta": "sim"}}}`.
   A nota guarda o que a pessoa escreveu; quem normaliza é a leitura. A exceção é
   `publicar_no_site` (a última pergunta, opcional): é gravada como `sim` ou `não`,
   porque quem a lê é o site. Sem um sim claro da pessoa, deixe fora do JSON — sem a
   resposta, nada dela vai para o site. Perfil criado antes da pergunta (questionário 1)
   não tem a linha: o `preencher` a acrescenta no fim, sem tocar no resto. Não separe
   as respostas por nota: o `preencher` da pasta da pessoa manda cada uma para a nota dona
   dela.
3. **Não adivinhe.** Resposta ambígua, ausente ou fora das opções fica fora do JSON e vira
   pergunta de volta ao dono. Nível de matéria só de 0 a 3.
4. Simule: `perfil.py preencher <_PESSOAS/APELIDO> --respostas <arquivo.json>`. O JSON lista cada
   operação (`A-FAZER`, `IGUAL`, `CONFLITO`) e as pendências que sobram. Resposta inválida
   recusa tudo, sem gravar nada — corrija e simule de novo.
5. Com o ok do dono, `--aplicar`. Resposta já dada e diferente é `CONFLITO` e fica; trocar
   exige `--forcar`, que guarda a versão anterior **fora do vault**
   (`~/.local/share/concursos/backup/<data>-perfil-de-estudo/`).

Quando nada mais falta, o `status` do perfil passa de `pendente` a `ativo`.

### 4. Conferir

```bash
python3 scripts/perfil.py ler <_PESSOAS/APELIDO>
```

Devolve as respostas das duas notas, normalizadas, a tabela de matérias e as `pendencias`
(cada uma diz de que nota é). `completo: true` quer dizer que o planejador tem tudo o que
precisa.

### 5. O check-in do período

Cada plano cobre um período que a pessoa escolhe (de 1 a 28 dias; uma semana é o usual) e
nasce de um check-in curto. Crie a nota do período (simule e, com o ok, `--aplicar`):

```bash
python3 scripts/checkin.py novo --pessoa-dir <…/_PESSOAS/APELIDO> --inicio AAAA-MM-DD --fim AAAA-MM-DD
python3 scripts/checkin.py mensagem <checkins/AAAA-MM-DD--AAAA-MM-DD.md>   # para mandar por mensagem
```

O check-in pergunta o **tempo de cada dia** (e, se quiser, o horário), **o que foi feito
do plano anterior** — a lista vem pronta, numerada; quem usa o Obsidian pode só marcar as
caixas no próprio plano —, um assunto difícil para rever e o que mudou. Resposta por
mensagem: transcreva com as palavras da pessoa num JSON
`{"dias": {"AAAA-MM-DD": {"tempo": "1h30", "horario": "20h"}}, "campos": {"feitos": "1, 3-5", "rever": "…", "mudou": "…"}}`
e grave com `checkin.py preencher <nota> --respostas <arquivo.json>` (simula; `--aplicar`).
Tempo que não se entende ("uma tarde") e número fora da lista são recusados — volte à
pessoa. Período que cruza outro plano ou check-in é recusado: cada dia é de um plano só.

Quem está inscrita em **mais de um concurso** recebe uma pergunta a mais: se quer dividir
o tempo entre eles (`divisao::`, ex.: `BB 70%, PRF 30%`). Em branco, o plano divide
sozinho (passo 6). O nome é o rótulo do concurso que a nota lista em `divisao_entre` — a
sigla do órgão, ou o nome da pasta quando dois têm a mesma sigla.

Se `mudou` disser algo que muda o perfil (rotina, meta, uma matéria que ficou fácil),
atualize o perfil com `perfil.py preencher --forcar` **antes** de planejar.

### 6. O plano

```bash
python3 scripts/planejar.py <checkins/AAAA-MM-DD--AAAA-MM-DD.md>            # simula
python3 scripts/planejar.py <checkins/AAAA-MM-DD--AAAA-MM-DD.md> --aplicar  # grava
```

A aritmética é do script, e a mesma entrada dá o mesmo plano. Mostre ao dono a `agenda`
do JSON (dia a dia), o `ciclo` (sessões por matéria), as `pendencias` (o que não coube) e
os `avisos`. O que o plano agenda, e por quê:

- **Estudo**, uma sessão do tamanho do foco declarado por **unidade**: um assunto
  aprofundado do tópico (ligado pelo `topico_id` que o assunto declara; o nível
  `detalhado` antes do `padrão`) ou, sem assunto, o tópico do mapa. Depois, questões da
  banca. A ordem é a do mapa.
- **Ciclo, não grade**: cada matéria tem uma fatia proporcional a `pontos na prova ×
  (1 − domínio)`, com o domínio do nível declarado (0 → 0; 1 → 0,25; 2 → 0,5; 3 → 0,8). A
  próxima sessão vai para a matéria mais atrasada em relação à sua fatia, contando o que
  foi **feito**. O que não foi feito volta, de onde parou.
- **Revisões** de 15 min a +1, +7 e +30 dias do estudo feito, até 1/3 do dia. Atrasada é
  absorvida pela etapa seguinte; 60 dias depois do estudo a unidade sai das revisões.
- **Simulado completo** quando vence (`simulado_a_cada_semanas` desde o último feito), no
  dia com mais tempo que comporte a duração da prova — o dia inteiro é dele —, e a correção
  no dia seguinte. De onde ele vem, nesta ordem:
  1. o simulado da pessoa **montado e ainda não corrigido** (`simulados/SIM-NN/`, da
     `concurso-simula`): o item leva o link para o caderno e para a folha; a correção manda
     escrever a causa de cada erro no resultado, que a simula grava ao lado. O resultado não
     tem link no plano: ainda não existe, e o link clicado no Obsidian criaria a nota vazia
     que o corretor toma por correção feita;
  2. sem um montado, mas com prova de **treino** no banco de questões: o item diz "a
     montar" e a saída traz `montar_simulado` — monte com a `concurso-simula` e simule o
     plano de novo, para o item apontar para o caderno;
  3. sem banco: uma prova anterior **do cargo** ainda não feita, inteira, em PDF.
- **Discursiva**, uma a cada 7 dias, se o cargo tem e a pessoa topou, com o próximo tema de
  `07-DISCURSIVA/temas-provaveis.md` que ela ainda não treinou (passo 8). O tema não feito
  volta; esgotada a lista, recomeça pelo treinado há mais tempo. Sem a nota de temas, o
  item fica sem tema e o plano avisa.
- **Revisão pedida** no check-in, no primeiro dia com tempo.

**A fase** (`fase.py`) sai da data da prova (`datas_chave.prova_data`) e das faixas do
`config.yml` da concurso-prep, contando do **primeiro plano** da pessoa; vai no cabeçalho, no
JSON e no painel. Sem data de prova, não há fase — o plano diz isso. Nesta versão ela
informa: não muda o ciclo.

**As orientações do período** são o único texto do plano que é seu. Depois da simulação,
leia o JSON (`ciclo`, `pendencias`, `avisos`, `fase`), o painel e o `mudou::`/`rever::` do
check-in e escreva, num arquivo fora do vault, até 12 linhas curtas — cada uma apoiada num
fato desses (um número, uma lacuna, uma mudança), nunca conselho genérico. Sem título, sem
caixa de marcar. Grave com `--aplicar --orientacoes <arquivo>`; o plano é recusado se o
texto passar do limite. Sem nada a dizer, não passe `--orientacoes`.

Saem dois arquivos: `planos/<período>.md` (o que a pessoa lê e marca) e
`planos/<período>.json` (o que é cada item, pelo id). Plano do período que já existe é
`PULADO`; `--forcar` regera com backup fora do vault, e é recusado se alguma caixa já foi
marcada — regerar apagaria o progresso.

**Mais de um cargo** (ADR de 08/12/2026, fase 5b). O plano é um só, e o ciclo também: a
matéria do ciclo é o par (inscrição, matéria), com o peso de cada uma **dentro da sua
prova** vezes a **fatia** da inscrição.

- A fatia é **automática** — o que falta estudar em cada prova (os pontos da matriz ainda
  não dominados, sobre o total dela) vezes a urgência: 1 sem data de prova ou com ela a
  180 dias ou mais, subindo em linha reta até 3 no dia da prova; prova que já passou sai
  da divisão — ou a **declarada** no `divisao::` do check-in. Dois cargos do mesmo
  concurso repartem a fatia dele pela automática. Divisão que não cita todos os concursos,
  cita um que a pessoa não tem ou não soma 100% é recusada (`divisao_invalida`): volte à
  pessoa, o script não completa.
- No **mesmo concurso**, a unidade de uma matéria do `_COMUM` é a mesma nos dois cargos:
  estudada uma vez, conta nos dois. **Entre concursos**, nada se compartilha — a mesma
  chave (`lingua-portuguesa/…`) no BB e na PRF são duas unidades (a equivalência é a 5c).
- O **simulado** tem uma frequência só, a da pessoa — dois cargos não querem dizer dois
  dias inteiros de prova. A vez é do cargo cujo último simulado é o mais antigo; no
  empate, o de fatia maior. A **discursiva** alterna do mesmo jeito entre os cargos que a
  têm.
- Cada item leva `concurso` e `cargo` no `.json`, e o de simulado, correção e discursiva
  leva a sigla no texto; o `.json` traz `inscricoes` (a fatia e os minutos de cada uma) e
  `divisao` (`automatica` ou `declarada`). O cabeçalho do plano lista uma linha por prova,
  e o ciclo ganha a coluna Concurso.

Com **uma** inscrição, nada disso aparece e o plano é o de antes, item por item: no BB, o
plano refeito da pessoa saiu igual ao gravado, exceto o `planejador_versao` (3 → 4).

O que a pessoa fez é lido das caixas do plano (`[x]`; a data do `✅` do plugin Tasks, se
houver) e dos números de `feitos::` no check-in seguinte. Os dois valem. O simulado (e a
correção dele) do `SIM-NN` que já tem resultado conta como feito mesmo sem a caixa, com a
data em que foi feito; e um simulado corrigido que não veio de plano nenhum também conta
para o próximo vencimento.

### 7. O painel

Depois de cada plano gravado (o JSON do `planejar.py` traz o comando em `proximo_passo`):

```bash
python3 scripts/painel.py <…/_PESSOAS/APELIDO>            # simula
python3 scripts/painel.py <…/_PESSOAS/APELIDO> --aplicar  # grava 00-PAINEL.md e 00-PAINEL.json
```

O `00-PAINEL.json` traz os mesmos números em dado, para o site: é dele que a página de
estudo da `concurso-publica` tira as barras e o que conta como feito. Ela não refaz a
conta pelas caixas, e por isso quem responde por mensagem também aparece com o que fez.
Painel anterior à 0.5.0 não tem o JSON: rode o `painel.py --aplicar`, que grava só o JSON
quando a nota já está igual. Desde a 0.7.0 o JSON (versão 2) traz também o tempo de cada
dia do período e os simulados corrigidos, de onde saem os gráficos do site. Painel da
versão 1 continua lido, sem os gráficos, até o próximo `--aplicar`.

Com mais de um cargo, o painel tem o **tempo uma vez só** (o período é da pessoa) e uma
seção por inscrição (`## BB · …`, `## PRF · …`) com as matérias, os simulados e a
discursiva daquele cargo; as lacunas levam o rótulo do cargo na frente. No JSON,
`concurso`, `cargo`, `por_materia` e `simulados` do topo ficam vazios e cada inscrição
vem em `inscricoes`, com os dela: a página de estudo de cada cargo pega a sua.

O painel é derivado dos planos, dos check-ins e dos simulados: tempo declarado, planejado
e feito por período; sessões, unidades e revisões por matéria; a nota de cada simulado
corrigido, o acerto por matéria somado, os tópicos com mais erros e brancos (com link para
o mapa) e as causas que a pessoa anotou; discursivas; lacunas (matéria sem sessão feita, o
que ficou sem marcar, revisões não feitas, simulado montado e não corrigido, erro sem
causa, causa fora das quatro). A causa é da pessoa: o painel conta, nunca escolhe uma por
ela. É `CRIAR`, `ATUALIZAR` ou
`IGUAL`. Painel editado à mão é `CONFLITO` e não é tocado — mostre ao dono; `--forcar` refaz
com backup fora do vault. Para "como a X está indo", leia o painel e responda com os números
dele.

### 8. Os temas da discursiva

Uma vez por cargo com discursiva (e quando o dono pedir para renovar). Pesquise no vault
antes de propor — cada tema precisa de **pelo menos uma base**, com a fonte apontando para
um arquivo da pasta do concurso:

- **banca** — o que ela já cobrou: o enunciado da redação nas provas anteriores
  (`pdftotext -layout <prova>.pdf` e procure "REDAÇÃO"; a proposta vem depois dos textos
  motivadores) e a análise da banca. Diga o ano e o cargo.
- **cargo** — as atribuições do cargo no edital (no BB, o item 2.1.4).
- **edital** — o tópico do mapa que dá conteúdo ao tema (matéria e número do tópico).
- **radar** — a nota de `_COMUM/09-RADAR/` (só se o concurso tem radar).
- **atualidade** — fato público recente; é a única base que pode citar endereço http(s).

Escreva o JSON num arquivo fora do vault e do repositório, na ordem de probabilidade (é a
ordem em que o plano usa):

```json
{"temas": [{"id": "golpes-digitais-e-protecao-do-cliente",
            "titulo": "Golpes digitais e fraudes financeiras: como proteger o cliente bancário?",
            "recorte": "Uma ou duas frases do que discutir.",
            "bases": [{"tipo": "banca", "texto": "em 2023 a banca cobrou …",
                       "fonte": "_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/<prova>.pdf"}]}]}
```

Não repita como tema o que a banca acabou de cobrar — use-o como base. Não invente fonte nem
tópico: confira no mapa o número e o título antes de citar. Simule com
`temas.py gravar --concurso-dir <CONCURSO> --cargo <CARGO> --de <arquivo.json>`, mostre a
`previa` ao dono e, com o ok, `--aplicar`. Qualquer problema (tema sem base, fonte que não
existe, tipo desconhecido) recusa tudo. Nota que já existe é preservada: os temas novos são
acrescentados ao fim e os que ela já tem ficam como estão — `--forcar` reescreve com backup.
A nota é publicada no site, na seção Discursiva do cargo (não é dado pessoal).

## Quando o edital sai (reconciliação)

A pasta da pessoa não muda: os planos da prevista e os da oficial moram nela. A inscrição
da versão anterior fica onde está, como registro; na nova, o perfil do cargo nasce
trazendo as respostas:

```bash
python3 scripts/iniciar_pessoa.py --concurso-dir <NOVA> --cargo <CARGO> --pessoa <APELIDO> \
  --copiar-respostas-de <ANTERIOR>/<CARGO>/10-ESTUDO/<APELIDO>/perfil-do-cargo.md
```

Vai o texto das respostas; da tabela, só as matérias que existem nas duas versões. Matéria
nova fica como pendência — o nível dela é pergunta para a pessoa. O relatório do
`reconciliar.py` (concurso-prep) lista as pessoas e traz este comando.

Cada plano diz de que versão é (`concurso` no JSON), e o planejador lê os da prevista pela
cadeia `reconciliado_de`: a unidade estudada na prevista, com a mesma chave na oficial, não
volta. Os simulados seguem a mesma cadeia, nas inscrições.
Grave a matriz da prova da oficial (passo 10.4b da concurso-prep) antes do primeiro plano.

**Case os tópicos das duas versões antes do primeiro plano da oficial.** A chave da unidade
sai do título do tópico no mapa, e o edital oficial pode reescrever o título: aí o estudo
feito na prevista deixa de ser reconhecido. O `continuidade.py` propõe o par de cada tópico
pelo literal do edital que o mapa guarda:

```bash
python3 scripts/continuidade.py --concurso-dir <NOVA> --cargo <CARGO>            # simula
```

- `certo` (mesma chave, ou o mesmo literal num tópico só) vale direto;
- `provavel` (literal parecido, pela regra do `diff_editais.py` da prep) **espera decisão** e
  o plano não o usa enquanto isso. Julgue cada pendente pelos literais e títulos que o
  relatório traz, mostre ao usuário e grave a decisão num JSON fora do vault,
  `{"materia/topico-antigo": "materia/topico-novo"}` (ou `null`, se não tem par);
- `sem_par` é tópico que saiu do edital ou mudou demais: o estudo dele vira aviso.

Com o ok do usuário: `--decisoes decisoes.json --aplicar`. Grava
`{CARGO}/10-ESTUDO/equivalencias.json` na versão viva, do cargo e não da pessoa; a decisão
gravada se preserva nas execuções seguintes, e o arquivo anterior vai para o backup fora do
vault. Sem o arquivo, o plano da oficial avisa e diz este comando.

**Os temas da discursiva vão junto.** Antes de propor temas novos na pasta da oficial, leve
os da anterior com o mesmo id e o mesmo título: é pelo id que o plano sabe que a pessoa já
treinou o tema. Confira as bases contra o edital novo e os arquivos da pasta nova. Tema cuja
base caiu sai. Os novos entram no fim.

A mesma tabela leva o **aprofundamento** para a oficial: depois de gravá-la em cada cargo,
o `transportar_aprofundamento.py` da `concurso-aprofunda` copia os assuntos com o tópico
novo de cada um (par incerto fica na prevista, como pendência). Sem ele, na oficial todo
tópico volta a ser "tópico inteiro".

O primeiro check-in da oficial pergunta pelo **último plano da prevista**: a nota leva
`plano_anterior_versao` com a versão dele, e o `feitos::` respondido ali vale para os itens
daquele plano. Unidade estudada cuja chave não existe na oficial (título do tópico reescrito
pelo edital, aprofundamento que ainda não veio) aparece como **aviso** no plano e no painel,
com a chave, nunca some calada.

O tópico estudado pelo mapa que depois ganha assuntos aprofundados passa o estudo a cada
assunto, com a mesma data e as mesmas revisões: não volta como estudo do zero, e a revisão
seguinte já aponta para a nota do assunto.

## A pasta de antes da 0.10.0

Até a 0.9.x, tudo da pessoa morava no cargo (`{CARGO}/10-ESTUDO/{PESSOA}/perfil.md`,
`checkins/`, `planos/`, painel). O planejador, o painel e o site não leem mais esse
formato: o site avisa e não publica a pessoa até ela migrar.

```bash
python3 scripts/migrar_pessoa.py --concursos-dir <…/CONCURSOS> --pessoa <APELIDO>            # simula
python3 scripts/migrar_pessoa.py --concursos-dir <…/CONCURSOS> --pessoa <APELIDO> --aplicar
```

Divide o perfil pelo dono de cada resposta, move check-ins, planos e painel para
`_PESSOAS/{PESSOA}/` (iguais, conferidos por hash; o único link trocado é o `checkin:` do
plano, contado no JSON) e deixa os simulados no cargo. Tudo o que muda vai antes para o
backup fora do vault. Recusa, sem gravar: a pasta da pessoa já existe, a mesma pergunta
pessoal respondida diferente em dois cargos, planos em mais de uma pasta. Mostre a
simulação ao dono e aplique com o ok dele; depois, `painel.py --aplicar`.

## O que esta skill não faz

- Não leva o estudo de um concurso para outro (a fase 5c do ADR de 08/12/2026): o tópico
  de Língua Portuguesa estudado no BB volta no plano da PRF. A tabela de equivalência de
  tópicos entre concursos vem quando os dois estiverem em uso.

- Não lê nem marca as caixas das notas de conteúdo (assuntos, mapas, `99-Status.md`): elas
  são de uma pessoa só, e o progresso de cada pessoa é dela (ver `CONVENCOES.md`).
- Não cria evento em agenda externa: o plano fica no vault (e no site, quando publicado).
- Não monta nem corrige simulado (é da `concurso-simula`): lê o que ela gravou na pasta da
  pessoa, sem importar código dela — o contrato é o arquivo.
- Não corrige a redação: o plano manda corrigir pelos critérios da banca, na nota de
  discursiva da concurso-prep.
- Não escreve a matriz da prova: lê a que a concurso-prep gravou.

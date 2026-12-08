# Estrutura, Comandos, Evolução de Skills e Domínio — `14_concursos`

> Referência operacional complementar do [`CLAUDE.md`](../CLAUDE.md) (o `CLAUDE.md` da raiz é a fonte única de regras).

## O que é este projeto

Coleção de **skills do Claude Code** que automatizam a preparação para concursos públicos brasileiros, gerando conteúdo estruturado direto num **vault Obsidian**.

O fluxo tem três etapas encadeadas, mais uma camada opcional:

1. **`concurso-prep`** (Etapa 1) — a partir de um edital (PDF/DOCX/MD), monta a estrutura completa de estudos: cronograma, mapas por matéria, análise da banca, histórico do órgão, materiais (leis baixadas em MD+PDF), sinergias entre concursos. Suporta concurso *previsto* (sem edital ainda) e *reconciliação/retificação* quando o edital sai ou muda.
2. **`concurso-aprofunda`** (Etapa 2) — consome a saída da Etapa 1 + um livro de referência denso. Localiza cada assunto no livro, gera um `.md` por assunto (resumo próprio + ponteiros de página + citações curtas), flashcards nativos e o pacote para gerar seis recursos no NotebookLM (resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste e relatório), guardados por link — nenhuma mídia é baixada para o vault.
3. **`concurso-publica`** (Etapa 3) — transforma a pasta de um concurso em **site estático** que espelha a organização do vault (`{concurso}/{comum|cargo}/`) e publica **todo** o conteúdo abaixo do concurso: edital, cronograma, mapas de matéria, materiais e leis, histórico, sinergia, discursiva, títulos e o aprofundamento, com os recursos do NotebookLM por link (nenhuma mídia é copiada), quiz de flashcards e uma página por assunto para o pacote NotebookLM. Cada matéria abre em duas visões — **Plano** (o mapa do edital) e **Estudo** (os assuntos aprofundados). Decisões travadas: gerador próprio em Python (sem Node), por concurso, uso local/rede doméstica, **site só leitura** (progresso lido do vault na geração; o vault é a única fonte de verdade), link NotebookLM apenas se `notebooklm_url:` preenchida (sem iframe do Google).
4. **`concurso-notebooklm`** (camada opcional sobre a Etapa 2) — **executa** os pacotes que a `concurso-aprofunda` preparou: cria o notebook, sobe as fontes, gera os recursos **pedidos** (áudio, vídeo, relatório, cartões e teste; nada é gerado sem `--recursos`) e registra no pacote o **link** de cada um, pela mesma regra do `registrar_recurso.py` da `concurso-aprofunda`. Nada é baixado. Também confere notebooks que já existem (`nlm_conferir.py` preenche os links que faltam) e os compartilha com as contas do `.notebooklm.json` do concurso. Roda **sob demanda**, por assunto ou por matéria. A biblioteca usada (`notebooklm-py`) **não é oficial** e quebra sem aviso, então a automação é sempre **opcional** e o modo manual segue completo.
5. **`concurso-afere`** (Etapa 5) — a única que **olha para trás**: com a prova real (caderno + gabarito oficial), mede quantas questões o material aprofundado responde, por nível `padrao`/`detalhado`, e aponta o que corrigir. Afere **uma matéria, várias (`--materia`) ou todas as de um cargo (`--cargo`)**; na **Quadrix**, que divide a prova por área, afere **uma área por vez**, com o vínculo questão → matéria julgado pelo agente. O script prepara o determinístico e **o agente julga** — nota inventada por script não vale nada.
6. **`concurso-radar`** (fora das etapas) — acompanha **notícias e atos oficiais** de um concurso que já tem pasta no vault e registra o que há de novo em `_COMUM/09-RADAR/`: uma linha do tempo e uma nota por item relevante, com fonte, data e a marca de confirmado (ou não) em fonte oficial. O coletor é determinístico e **não usa IA**; o agente só é chamado quando há item novo, para classificar e resumir; a escrita é de um gravador que não sobrescreve nada. Roda sob demanda ou **uma vez por dia sem interação**, por timer, através do runner headless do vault. **Só informa**: edital publicado vira aviso com ação sugerida, e quem roda a reconciliação é uma pessoa.
7. **`concurso-planeja`** (por pessoa) — o plano de estudo de **uma pessoa**: cadastra quem estuda em `_PESSOAS/{PESSOA}/` (perfil, check-ins, planos, painel) e a inscrição no cargo em `{CARGO}/10-ESTUDO/{PESSOA}/` (nível nas matérias, simulados), cuida do questionário de perfil e do check-in de cada período (nota no vault, texto para mensagem, transcrição com simulação, leitura com pendências) e monta o plano do período por script, com o painel da pessoa; escreve também os temas prováveis da discursiva do cargo, cada um com a base declarada. O progresso de cada pessoa mora na pasta dela — as caixas das notas de conteúdo são de uma pessoa só.
8. **`concurso-simula`** (sobre as provas anteriores) — o banco de questões do concurso em `_COMUM/11-BANCO-QUESTOES/`: lê o caderno da Cesgranrio pela geometria do PDF (`pdftohtml -xml`), pega a resposta da tabela do caderno do exemplar e as anuladas (pela `concurso-afere`), casa a matéria da capa com a matriz da prova, marca para conferência o que o leitor não garante e, com o agente, liga cada questão a um tópico do mapa (pelo `conteudo.py` da `concurso-planeja`). Os simulados montados do banco vêm na versão seguinte.

O repositório é versionado no GitHub e instalado localmente no Claude Code do usuário.

## Estrutura

```
skills/
├── concurso-prep/          # Etapa 1 — edital → estrutura de estudos
│   ├── SKILL.md            # orquestrador (fluxo de 10 etapas)
│   ├── agents/             # 5 subagents especializados
│   ├── assets/templates/   # templates .md.tpl
│   ├── scripts/            # utilitários Python
│   └── examples/
├── concurso-aprofunda/     # Etapa 2 — livro → assuntos aprofundados
│   ├── SKILL.md
│   ├── assets/templates/
│   ├── scripts/
│   └── examples/
├── concurso-publica/       # Etapa 3 — concurso → site estático
│   ├── SKILL.md
│   ├── assets/             # site.css, site.js (sem CDN: o site roda offline)
│   ├── scripts/            # site_collector.py, site_builder.py, md2html.py,
│   │                       # recursos_notebooklm.py (cópia sincronizada da aprofunda)
│   └── examples/           # site-model-exemplo.json (contrato coletor→builder)
├── concurso-notebooklm/    # camada opcional — executa os pacotes no NotebookLM
    ├── SKILL.md
    └── scripts/            # nlm_run, nlm_coleta, nlm_conferir (os três comandos);
                            # pacote.py (contrato), plano.py (o que gerar), porta.py
                            # (a CLI), executor.py, contas.py (com quem compartilhar),
                            # recursos_notebooklm.py (cópia sincronizada da aprofunda)
├── concurso-afere/        # Etapa 5 — prova real → nota do material
│   ├── SKILL.md
│   ├── assets/templates/  # afericao-materia.md.tpl
│   └── scripts/           # prova_id, gabarito, casar_materias, build/validar_afericao
├── concurso-planeja/      # por pessoa — perfil e check-in → plano do período em _PESSOAS/{PESSOA}/
│   ├── SKILL.md
│   ├── assets/templates/  # perfil.md.tpl, perfil-do-cargo.md.tpl (as molduras; as perguntas vêm do perfil.py)
│   ├── scripts/           # perfil (CAMPOS, questionário, ler, preencher),
│   │                      # checkin, planejar (ciclo, revisões, simulado),
│   │                      # temas (discursiva), painel, fase,
│   │                      # conteudo (matriz, mapas, assuntos), progresso,
│   │                      # simulados (lê o que a concurso-simula grava),
│   │                      # iniciar_pessoa, migrar_pessoa (pasta antiga → _PESSOAS/),
│   │                      # continuidade, planeja_comum
│   └── examples/          # respostas-exemplo.json
├── concurso-simula/       # provas anteriores → banco de questões em _COMUM/11-BANCO-QUESTOES/
│   ├── SKILL.md           #   e simulado de cada pessoa em 10-ESTUDO/{PESSOA}/simulados/
│   └── scripts/           # leitor_cesgranrio (o caderno pela geometria), extrair_banco,
│                          # vincular (preparar/aplicar), resumo_banco, montar_simulado,
│                          # recorte (a página da prova pelo poppler), corrigir_simulado
│                          # (transcrever/corrigir), simula_comum;
│                          # tests/caderno.py (o XML sintético do pdftohtml)
└── concurso-radar/        # fora das etapas — notícias e atos oficiais → 09-RADAR
    ├── SKILL.md
    ├── assets/templates/  # noticia.md.tpl, linha-do-tempo.md.tpl
    ├── scripts/           # radar_coletar (sem IA), radar_gravar (escrita do dia a dia),
    │                      # radar_fontes, radar_comum, radar-headless.sh (job diário) e
    │                      # radar_transportar (leva o radar na reconciliação)
    └── examples/          # radar.json de exemplo

scripts/install.sh          # instalador único; grava no .claude/ DESTE repo (~/.claude só com --global)
scripts/test-all.sh         # roda as suítes de todas as skills + as de shell
scripts/tests/              # suítes dos scripts de shell (os que mexem no ambiente)
├── test_install.sh         # instalação/desinstalação em repo e HOME de mentira, incluindo os subagents
├── test_test_all.sh        # o próprio runner (--only inválido falha) e o guarda de cache do CI
└── test_deploy.sh          # deploy com ssh/rsync/docker stubados, sem tocar a rede
deploy/                     # Docker + rsync para servir o site num servidor doméstico
├── docker-compose.yml      # nginx:alpine, bind mount, ${CONCURSOS_PORTA:-8099}, 0.5 CPU / 128 MB
├── nginx.conf              # serve na raiz na porta 8099 (default `concursos.casa` em `deploy/nginx.conf`)
├── deploy.sh               # reconstrói o build do vault e sincroniza via SSH
├── README.md               # instalação, troca de porta e troubleshooting
├── agendado/               # timer do systemd de usuário: o site acompanha o vault de hora em hora
│   ├── concursos-deploy.service
│   ├── concursos-deploy.timer
│   └── README.md           # instalação no servidor, conferir pelo journal, atualizar o código
└── radar/                  # timer do systemd de usuário para o job da concurso-radar
    ├── concurso-radar.service
    ├── concurso-radar.timer
    └── README.md           # instalação no servidor e como ler o journal
docs/
├── ARQUITETURA.md          # decisões de projeto e o porquê + diagrama do fluxo
├── SETUP-VAULT.md          # preparar o vault Obsidian
├── fluxo-concurso.mmd      # fonte Mermaid do diagrama (o README renderiza o bloco)
└── fluxo-concurso.png      # export do .mmd, para onde o Mermaid não renderiza;
                            # regerar junto ao editar o .mmd (comando no cabeçalho dele)
```

> O índice navegável de toda a documentação está no [`README.md`](../README.md#documentação).
> O contrato de dados entre as etapas — quem escreve cada campo e quem o lê — está em
> [`docs/CONTRATO-DE-DADOS.md`](CONTRATO-DE-DADOS.md); o ciclo de contribuição, em
> [`CONTRIBUTING.md`](../CONTRIBUTING.md).

## Comandos e Evolução de Skills (ponteiro)

Para evitar deriva entre arquivos, comandos essenciais (`install.sh`, `test-all.sh`, `deploy.sh`) e todas as regras de evolução, SemVer e bash defensivo vivem exclusivamente em [`../CLAUDE.md#comandos-essenciais`](../CLAUDE.md#comandos-essenciais) e [`../CLAUDE.md#ao-evoluir-uma-skill`](../CLAUDE.md#ao-evoluir-uma-skill).

## Ao criar uma skill nova

Skills novas para o mesmo propósito (ex.: publicação web, geração de simulados) entram em `skills/<nome>/` seguindo o mesmo padrão: `SKILL.md` com frontmatter (`name`, `version`, `description` com triggers), `scripts/` com utilitários e testes, `assets/templates/`, `examples/`. O `scripts/install.sh` descobre skills automaticamente — não precisa editá-lo.

Reaproveite o que já existe antes de duplicar: `textmatch.py` (normalização/similaridade), `slugify.py` (convenção de nomes), o motor de diff em `diff_editais.py`.

## Contexto do domínio

Vocabulário recorrente: **edital** (o documento que rege o concurso), **banca** (organizadora; ex.: Quadrix, Cebraspe), **retificação** (alteração oficial do edital), **cargo**, **conteúdo programático**, **discursiva**, **concurso previsto** (esperado, sem edital publicado).

O vault de destino segue PARA/Johnny-Decimal, com os concursos em `30_AREAS/CARREIRA/CONCURSOS/`.

## Escopo e limites

- O conteúdo gerado é material de estudo — **não substitui a leitura do edital oficial**. Datas e regras devem ser conferidas na fonte.
- A integração com o NotebookLM tem **dois modos, e o manual é o garantido**: não há API pública de consumidor, e a via da comunidade (`notebooklm-py`) usa endpoints não-oficiais que quebram sem aviso. A `concurso-aprofunda` prepara o pacote e o usuário sobe e clica; a `concurso-notebooklm` executa o mesmo pacote automaticamente, como **camada opcional** — nunca em substituição. Sem a biblioteca, a skill degrada e o pacote continua completo.

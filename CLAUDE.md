# CLAUDE.md — `14_concursos`

> **Estado: em fechamento desde 2026-12-08.** O repositório é público e fica como contribuição aberta: aqui entram só correções pontuais (com o mesmo rigor de sempre — teste que falha no código antigo, versão nos 3 lugares). Funcionalidade nova vai para o módulo privado na suíte, não para cá. Nada pessoal entra em arquivo, commit ou PR: nomes de pessoas, caminhos da máquina, e-mail (o `user.email` deste clone é o noreply do GitHub), IP ou nome de host de casa.

> Núcleo operacional para Claude Code e Antigravity (`agy`). **Fonte única de regras** (não resumir/duplicar em `.claude/CLAUDE.md` ou `docs/` — resumo deriva e já deixou uma skill inteira de fora antes do guarda do CI). Integração com o vault em `.claude/CLAUDE.md`.
>
> **Stack:** Python 3 (skills e scripts, quase só stdlib; deps opcionais como `reportlab`/OCR com degradação graciosa), Bash (`install`/`test`/`deploy`), Docker + `nginx:alpine`, Markdown/Obsidian.

## O que é este projeto

Coleção de 8 skills que automatizam a preparação para concursos públicos brasileiros gerando conteúdo estruturado no vault (`30_AREAS/CARREIRA/CONCURSOS/`):
1. **`concurso-prep`** (Etapa 1): edital → cronograma, mapas por matéria, análise de banca, histórico, leis e sinergias (suporta previsto e retificação).
2. **`concurso-aprofunda`** (Etapa 2): livro de referência → `.md` por assunto (Modelo 2, sem texto integral), flashcards e pacote NotebookLM.
3. **`concurso-publica`** (Etapa 3): concurso → site estático só leitura em Python (sem Node; vault é a única fonte de verdade).
4. **`concurso-notebooklm`** (opcional sobre Etapa 2): executa pacotes via `notebooklm-py` (não-oficial; modo manual sempre completo).
5. **`concurso-afere`** (Etapa 5): prova real + gabarito → mede cobertura por nível `padrao`/`detalhado` (script prepara, agente julga).
6. **`concurso-radar`** (fora do fluxo de etapas, 1x ao dia sem interação): fontes de notícia e atos oficiais → linha do tempo e notas em `_COMUM/09-RADAR/` (coletor sem IA, agente classifica, gravador escreve; só informa, nunca reconcilia).
7. **`concurso-planeja`** (por pessoa, sob demanda): questionário de perfil e check-in de cada período → `_PESSOAS/{PESSOA}/` (perfil, check-ins, planos, painel), com uma inscrição por cargo em `{CARGO}/10-ESTUDO/{PESSOA}/` (nível nas matérias, simulados) (respostas na nota do vault ou por mensagem, transcritas com simulação) → plano do período calculado por script (ciclo pesado pela matriz da prova, revisões, simulado, discursiva com os temas prováveis do cargo) e painel da pessoa. Os temas (`07-DISCURSIVA/temas-provaveis.md`) trazem cada um a sua base. O progresso é de cada pessoa, nunca das caixas das notas de conteúdo.
8. **`concurso-simula`** (sobre as provas anteriores, sob demanda): caderno + gabarito → banco de questões em `_COMUM/11-BANCO-QUESTOES/` (o caderno lido pela geometria do PDF, a resposta da tabela do caderno do exemplar, a matéria pela matriz da prova, um `uso` declarado por prova; o que o leitor não garante vai para conferência) e o vínculo de cada questão a um tópico do mapa (script prepara, agente julga) → simulado de cada pessoa em `{CARGO}/10-ESTUDO/{PESSOA}/simulados/SIM-NN/` (matriz do cargo, só treino e só o que ela não viu, recorte da prova onde o leitor não garante, sem gabarito na pasta dela) → correção pela regra da banca gravada no `.meta.json` (as letras da folha ou da mensagem transcrita; nota, mínimos, tópicos a rever e a causa de cada erro, escrita pela pessoa).

## Tabela de despacho (leia sob demanda antes de agir)

| Quando a tarefa envolver... | Leia primeiro |
|---|---|
| Árvore completa de `skills/`, `scripts/`, `deploy/`, comandos `install.sh`/`test-all.sh`/`deploy.sh`, guia de criação/evolução de skills, domínio e limites | `docs/GUIA-CONTRIBUICAO-E-ESTRUTURA.md` |
| Arquitetura, decisões e contrato de dados entre etapas | `docs/ARQUITETURA.md`, `docs/CONTRATO-DE-DADOS.md`, `docs/SETUP-VAULT.md` |
| Índice geral e checklist completo do CI | `README.md`, `CONTRIBUTING.md` |

## Comandos essenciais
```bash
bash scripts/install.sh [--only <skill>|--uninstall|--global]  # padrão: .claude/ DESTE repo (~/.claude só com --global); reiniciar sessão após instalar
bash scripts/test-all.sh                                       # todas as suítes + shell tests
./deploy/deploy.sh --concurso-dir <dir> [--dry-run|--so-este|--setup]
```

## Convenções invioláveis

Estas regras vieram de bugs reais. Quebrá-las volta a quebrar coisas, e o **número
medido** que acompanha cada uma é o que impede a regressão: sem ele a regra vira
opinião, e opinião se "melhora" de volta ao defeito.

As **transversais** estão aqui na íntegra. As que valem para **uma skill só** moram
no `CONVENCOES.md` dela — carregado junto com a skill, quando é relevante, em vez de
em todo turno de toda sessão. O índice abaixo diz onde cada uma está; o título é o
mesmo nos dois lugares, então dá para saltar direto.

### Valem em todo o repositório

- **Slugs em UPPERCASE** para pastas de concurso e cargo: `SEDES_2026`, `EDAS-ADMINISTRACAO`, `_COMUM`. O validador checa isso.

- **Metadata em `.meta.json`** (não YAML). Deve conter o **conteúdo programático integral** (`materias[].topicos`) — o motor de diff depende disso — e o `edital_hash` (SHA-256) para detectar edital alterado.

- **Nunca sobrescrever versão anterior** numa reconciliação — **nem renomear a pasta dela**. A versão oficial nasce ao lado, como `{ORGAO}_{ANO}`, e a anterior fica onde está, byte a byte (`reconciliar.py` prova por hash). `V1-PREVISTO` → `V2-OFICIAL` → `V3-RETIFICADO` são **rótulos no `.meta.json`** (`versao`, `reconciliado_de`), não nomes de pasta; a versão viva é a que nenhuma irmã declara em `reconciliado_de` (`versoes.py`), nunca a que o sufixo sugere. O desenho antigo renomeava a prevista para `…_V1-PREVISTO`, e o nome da pasta está dentro do conteúdo: no BB, em 168 nomes de arquivo, 112 `concurso:`, 56 `nome_notebook`, 56 baralhos (a tag `flashcards/<concurso>/`) e 36 links por caminho, fora o radar. Renomear quebrava tudo isso de uma vez, em silêncio.

- **Direitos autorais (Modelo 2)**: a Etapa 2 **não** extrai o texto integral de livros protegidos. Do livro entram apenas localização (páginas) e **trechos curtos citados**. O resumo é sempre original, escrito do zero. Não relaxar isso.

- **Nunca fingir precisão**: localização de assunto com baixa confiança ou não encontrada vira **pendência explícita** para conferência humana. Não inventar página.

- **Fixture tem de espelhar a saída real da skill anterior**: dois defeitos ficaram verdes por anos porque o fixture inventava o que o gerador não produz — assuntos sob `03-MAPAS-MATERIAS` (a `concurso-aprofunda` usa `03-APROFUNDAMENTO`) e uma chave `notebooklm_url` que o template nunca escrevia. Fixture divergente é teste que se autoconfirma.

- **Preservar trabalho do usuário**: re-execuções não apagam resumos, flashcards ou progresso. Scripts que sobrescrevem artefatos do usuário devem fazer backup — e **num lugar só**: quem faz é `notebooklm_pack.py`, que copia para `.bak.md` apenas quando o conteúdo mudou. O wrapper `fix_notebooklm_packs.py` duplicava esse backup incondicionalmente e o resultado era sobrescrito logo depois. **A regra não pega por analogia**: a proteção existia no `build_subject_md.py` desde a 0.6.0 e mesmo assim uma auditoria achou quatro escritas destrutivas em quatro skills — flashcards regerados por cima (pior de todos: o Spaced Repetition grava o histórico de revisão **dentro do próprio `.md`**, então regerar o baralho zera semanas de revisão e o arquivo continua lá, com cara de intacto), aferição já julgada sobrescrita, `--cobertura` escrevendo sem `--aplicar` e ainda truncando o que houvesse abaixo do marcador, e o gêmeo perdedor da consolidação indo para o `unlink()` com até 10% de conteúdo exclusivo. O padrão é sempre o mesmo — **pula o existente, reporta no JSON (não só no stderr), e `--forcar` faz `.md.bak`** —, e quem escreve script novo copia esse padrão, não improvisa outro.

- **Link com rótulo dentro de tabela leva a barra escapada** (`[[alvo\|rótulo]]`): crua, o Obsidian a lê como divisória de coluna e a linha sai com uma coluna a mais. Três geradores escreviam a barra crua — o resumo do banco (as 5 linhas da tabela de provas do BB já estavam gravadas assim), o resultado do simulado e o painel da pessoa, os dois últimos pegos no ensaio antes de chegar ao vault. O site lê as duas formas, então o defeito não aparece nele: confira a nota no Obsidian, ou teste que nenhuma linha `| … |` tem `[[…|…]]` sem a barra escapada.

- **O que a automação consome é contrato, não prosa**: `nome_notebook` e os seis `notebooklm_link_*` (o link de cada recurso gerado no NotebookLM — nenhuma mídia é baixada para o vault) vivem no frontmatter do pacote, em chave plana e lugar fixo. Extrair nome de arquivo por regex de texto corrido foi o que fez o roteiro do mapa mental e o do report chegarem vazios ao site — e endereço citado no corpo do pacote não é recurso pelo mesmo motivo.

### Por skill

**`concurso-aprofunda`** — [skills/concurso-aprofunda/CONVENCOES.md](skills/concurso-aprofunda/CONVENCOES.md)

- Path canônico do aprofundamento
- A fonte fica no nome mesmo quando é única, e o concurso sempre
- Acrescentar fonte é renomear, e a renomeação quebra sete coisas
- A ordem das fontes é significativa e nunca canonicalizada
- Localização é por fonte, em chaves numeradas
- Em norma, o `book_index` é triagem, não localização — e "média" ali é o teto, não um juízo
- Tópico multi-fonte é o desenho do edital, não descuido do mapa
- Flashcards se acrescentam, nunca se regeneram numa mescla
- Slug derivado é sempre ecoado, não só quando suspeito
- Nome de arquivo repete o identificador do aprofundamento
- O aprofundamento vai para a versão oficial por cópia, e a anterior não muda
- Mover material no vault reescreve wikilink
- Flashcards do Obsidian
- O arcabouço nunca sobrescreve conteúdo
- Regra de layout mora no gerador, nunca copiada
- O prompt do NotebookLM aponta para a nota do vault, nunca para o livro

**`concurso-publica`** — [skills/concurso-publica/CONVENCOES.md](skills/concurso-publica/CONVENCOES.md)

- O site é derivado, o vault é a fonte
- O site mostra; quem marca é o vault
- O site espelha COMUM/cargo
- Progresso é barra, em todo lugar
- Tarefas de estudo é tudo o que há para marcar
- O mapa conta para quem guarda o arquivo
- Matéria com aprofundamento tem aba Estudo, mesmo que o material more no comum
- Documento longo no topo de uma aba esconde o que a aba existe para mostrar
- Asset publicado leva a versão do conteúdo na URL
- Barra ausente, vazia e desconhecida são três coisas
- Tarefa pertence a quem guarda o arquivo; cobertura pertence a quem tem o edital
- Nunca inferir o link mapa↔assunto por slug
- Nada escrito no tópico do mapa se perde em silêncio
- Cobertura é contagem; qualidade não se inventa
- Selo de recurso no card só para o que existe
- Índice de nomes é para wikilink; navegação é calculada
- Estudo de uma pessoa só vai ao site com o sim dela
- Cores só via variáveis de tema

**`concurso-planeja`** — [skills/concurso-planeja/CONVENCOES.md](skills/concurso-planeja/CONVENCOES.md)

- O progresso é da pessoa, não da nota de conteúdo
- A pergunta mora num lugar só
- Resposta fora das opções é pendência, nunca chute
- Nome de pessoa só no vault
- O perfil nasce na versão viva e com pasta de cargo
- Sem matriz da prova, sem plano
- O progresso é lido pelo id, nunca pela prosa
- Plano com caixa marcada não se regera
- Revisão atrasada é absorvida, nunca acumula
- Tema de discursiva sem base não entra
- A fase conta do primeiro plano e só existe com data de prova
- A pessoa tem pasta própria, e o tempo do dia é um só
- O estudo feito nunca some calado

**`concurso-afere`** — [skills/concurso-afere/CONVENCOES.md](skills/concurso-afere/CONVENCOES.md)

- Aferir prova é casar VERSÃO e CARGO, ou falhar alto
- Na aferição, `SEM MATERIAL` nunca vira nota baixa
- A conclusão não excede a amostra
- Cobertura de tópico é tautológica quando o vault veio do mesmo edital da prova
- O `detalhado` não é superconjunto do `padrao`
- Na Quadrix, tipo não é prova
- Anulada sai do denominador e entra na amostra

**`concurso-simula`** — [skills/concurso-simula/CONVENCOES.md](skills/concurso-simula/CONVENCOES.md)

- O caderno se lê pela geometria, não pelo texto corrido
- A marca da questão é o número sozinho no começo da coluna
- Questão que o leitor não garante vai para conferência
- A resposta é a da tabela do caderno do exemplar, e a amostra se confere antes de gravar
- O uso da prova é declarado, nunca presumido
- Matéria pelo nome da matriz, nunca pelo parecido
- O simulado nunca repete questão que a pessoa já viu
- Questão que o leitor não garante entra como recorte da prova original
- O gabarito não fica na pasta da pessoa
- A correção segue a regra gravada da banca, nunca uma presumida
- Resposta que não é letra nem branco é pendência, nunca palpite
- A causa do erro é da pessoa e sobrevive à recorreção

**deploy** — [deploy/README.md](deploy/README.md#por-que-o-deploy-reconstrói-todos-os-concursos-e-não-só-o-que-você-pediu)

- Deploy é sincronização, e por isso reconstrói o build inteiro

## Ao evoluir uma skill

1. **Plano antes de implementar:** apresente o plano e espere aprovação antes de codar.
2. **Testes & bugfix:** rode `bash scripts/test-all.sh`; toda correção ganha teste que reproduz o bug e **falha** no código antigo.
3. **Versionamento SemVer (3 lugares checados pelo CI):** frontmatter `SKILL.md`, linha `Versão atual:` do `README.md` da skill e topo do `CHANGELOG.md` — esquecer o `README.md` quebrou o CI na `0.14.0`.
4. **Higiene & bash defensivo:** sem `__pycache__`, sem expansão de chaves em `sh`; **`printf '%s\n' "${vazio[@]}"` emite 1 linha em branco** e já fez `rm -rf "$CLAUDE_DIR/skills/$s"` apagar `skills/` inteiro. Sempre testar array vazio com `((${#arr[@]}))` e defender todo laço destrutivo com `[[ -n "$s" ]] || continue`.
5. **Degradação graciosa & CI:** deps opcionais (`reportlab`/OCR) nunca travam o fluxo; manter links/âncoras, índice `Por skill`, `05-HISTORICO-CONCURSO` e bloco Mermaid sincronizados (ver [`CONTRIBUTING.md`](CONTRIBUTING.md#o-que-o-ci-confere) e [`docs/GUIA-CONTRIBUICAO-E-ESTRUTURA.md`](docs/GUIA-CONTRIBUICAO-E-ESTRUTURA.md)).

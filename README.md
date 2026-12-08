# concursos-vault-skills

[![tests](https://github.com/sebagonella/concursos/actions/workflows/tests.yml/badge.svg)](https://github.com/sebagonella/concursos/actions/workflows/tests.yml)

Skills do [Claude Code](https://claude.com/claude-code) que automatizam a preparação para **concursos públicos brasileiros**, gerando material de estudo estruturado direto num **vault Obsidian** — e publicando tudo como site navegável.

> **Estado do projeto (dezembro de 2026): em fechamento.** As oito skills funcionam e ficam
> aqui como contribuição aberta, sob a licença MIT — use, adapte e abra PR com correções.
> A evolução (progresso de cada pessoa com conta própria, acesso fora da rede de casa,
> backend) continua num projeto privado, fora deste repositório; aqui entram só correções
> pontuais. O site publicado por estas skills é **só leitura e para a rede de casa**, sem
> autenticação: não o exponha na internet.

## As skills

| Skill | Etapa | O que faz |
|---|---|---|
| **`concurso-prep`** | 1 | Do **edital** → estrutura completa de estudos: cronograma adaptativo (até 4 fases, conforme o prazo), mapas por matéria, análise da banca, histórico do órgão, leis baixadas (MD+PDF), sinergias entre concursos |
| **`concurso-aprofunda`** | 2 | Do **livro de referência** → um `.md` por assunto (resumo próprio + páginas do livro + citações curtas), flashcards (Obsidian/Anki) e o pacote para gerar seis recursos no NotebookLM — resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste e relatório —, guardados por **link**, sem baixar mídia. Aceita **várias fontes** por aprofundamento, e sabe **acrescentar uma fonte ao que já está escrito** |
| **`concurso-publica`** | 3 | Do **vault** → site estático navegável com **todo** o conteúdo do concurso, espelhando a organização em COMUM e cargos: edital, cronograma, mapas de matéria, leis, histórico, sinergia, discursiva e o aprofundamento — com os recursos do NotebookLM a um link de distância, flashcards como quiz e os prompts do pacote a um toque. Só leitura: nada se marca nem se envia pelo site |
| **`concurso-notebooklm`** | 3+ | Executa os pacotes NotebookLM que a Etapa 2 deixou prontos: cria o notebook, sobe as fontes, gera os recursos **pedidos** (áudio, vídeo, relatório, cartões e teste — nada sem pedido explícito) e registra no pacote o **link** de cada um. Nada é baixado. Confere notebooks que já existem, preenchendo os links que faltam, e os compartilha com as contas do concurso. **Opcional** — o modo manual continua valendo, e a biblioteca usada não é oficial |
| **`concurso-afere`** | 5 | Mede o material já aprofundado contra a **prova real** (caderno + gabarito oficial): quantas questões o conteúdo responde, por nível `padrao`/`detalhado`, onde falha e o que corrigir. Afere uma matéria, várias ou todas as de um cargo |
| **`concurso-planeja`** | — | Plano de estudo **por pessoa**: cada pessoa tem a própria pasta (`_PESSOAS/{PESSOA}/`, com perfil, check-ins, planos e painel) e uma inscrição em cada cargo que estuda (`{CARGO}/10-ESTUDO/{PESSOA}/`, com o nível nas matérias e os simulados), e responde um **questionário de perfil** — rotina, horas por semana, nível em cada matéria do cargo, como aprende, simulados, discursiva e meta —, na nota do vault ou por mensagem. A cada período, um **check-in** curto (o tempo de cada dia e o que foi feito) vira o **plano** daqueles dias, calculado por script: ciclo pesado pela matriz da prova e pelo nível da pessoa, revisões, simulado e discursiva com os **temas prováveis** do cargo (cada um com a base que o sustenta), e um **painel** da pessoa |
| **`concurso-simula`** | — | Das **provas anteriores** (caderno + gabarito oficial) → **banco de questões** do concurso: cada questão com enunciado, alternativas, texto-base, a resposta do caderno certo, a matéria e a página, e o que o leitor do PDF não garante marcado para conferência. O agente liga cada questão a um tópico do mapa da matéria. Do banco saem os **simulados** de cada pessoa: a matriz do cargo, só questões que ela ainda não viu, a questão com figura como recorte da prova original e nenhum gabarito na pasta dela. A correção segue a regra da banca: nota, mínimos do edital, tópicos a rever e a causa de cada erro |
| **`concurso-radar`** | — | Acompanha **notícias e atos oficiais** do concurso (feeds de imprensa, busca do gov.br, contrato no PNCP, arquivo no site da banca) e registra o que há de novo numa linha do tempo, com fonte, data e se está confirmado em fonte oficial. Roda uma vez por dia sem interação e só chama a IA quando há item novo. **Só informa** — não reconcilia edital nem mexe no plano de estudo |

Cada etapa consome a saída da anterior; a `concurso-radar` corre ao lado, sem etapa, a `concurso-planeja` é de cada pessoa que estuda, e a `concurso-simula` trabalha sobre as provas anteriores que a Etapa 1 guardou.

## O fluxo, do edital ao site no ar

```mermaid
flowchart TB
    edital["📄 <b>Edital</b> · PDF · DOCX · MD<br/><i>sem edital ainda? usa o anterior como proxy (modo previsto)</i>"]

    subgraph E1["<b>Etapa 1 · concurso-prep</b> — o edital vira estrutura de estudo"]
        direction LR
        a1["<b>edital-parser</b><br/>programa por cargo"]
        a2["<b>materia-mapper</b><br/>1 por matéria,<br/>em paralelo"]
        a3["<b>historico-researcher</b><br/>bancas e vagas<br/>anteriores"]
        a4["<b>material-collector</b><br/>leis em MD <i>e</i> PDF,<br/>de fonte oficial"]
        a5["<b>sinergia-finder</b><br/>provas da<br/>mesma banca"]
        a1 --> a2
        a2 ~~~ a3 ~~~ a4 ~~~ a5
    end

    vaultA["🗂️ <b>Vault · estrutura</b><br/><code>.meta.json</code> (programa integral + edital_hash)<br/><b>_COMUM/</b> 01-EDITAL · 03-MAPAS-COMUNS · 04-MATERIAIS · 05-HISTORICO-CONCURSO · 06-SINERGIA<br/><b>{CARGO}/</b> 02-CRONOGRAMA · 03-MAPAS-MATERIAS · 07-DISCURSIVA · 08-TITULOS · 99-Status"]

    livro["📚 <b>Livro de referência</b><br/>PDF · EPUB, em 40_RECURSOS/LIVROS"]

    subgraph E2["<b>Etapa 2 · concurso-aprofunda</b> — o livro vira assunto aprofundado"]
        direction LR
        b1["<b>book_index</b><br/>acha no sumário; densidade<br/>de termos como rede<br/><i>baixa confiança = pendência,<br/>nunca página inventada</i>"]
        b2["<b>reuse_finder</b><br/>reaproveita (livro, assunto)<br/>já feito em outro concurso"]
        b3["<b>Claude escreve o resumo</b><br/><i>Modelo 2: páginas e citações<br/>curtas, nunca a obra</i>"]
        b1 --> b3
        b2 --> b3
    end

    vaultB["🗂️ <b>Vault · aprofundamento</b><br/><b>03-APROFUNDAMENTO/</b>{materia}/assuntos/{assunto}/{nivel}--{fonte}/<br/>resumo próprio · flashcards (Obsidian + Anki) · <code>_fonte-notebooklm.md</code>"]

    subgraph NB["<b>NotebookLM</b> — o mesmo pacote, por dois caminhos"]
        direction LR
        subgraph MAN["<b>manual</b> — o caminho garantido"]
            direction TB
            n1["Sobe as fontes e<br/>cola os 6 prompts"]
            n2["Gera áudio · vídeo · mapa mental ·<br/>cartões · teste · relatório<br/><i>nada é baixado</i>"]
            n3["<b>registrar_recurso</b><br/>grava o link de cada um em<br/><code>notebooklm_link_*:</code>"]
            n1 --> n2 --> n3
        end
        subgraph AUTO["<b>concurso-notebooklm</b> — opcional"]
            direction TB
            m1["<b>nlm_run --recursos</b><br/>cria o notebook, sobe as fontes,<br/>compartilha e dispara só o que<br/>foi pedido — não espera"]
            m2["<b>nlm_coleta</b><br/>o que ficou pronto vira link em<br/><code>notebooklm_link_*:</code><br/><i>nada é baixado</i>"]
            m3["<b>nlm_conferir</b><br/>notebook que já existe: lê os<br/>recursos e preenche os links<br/>que faltam — não gera nada"]
            m1 --> m2
            m2 ~~~ m3
        end
        MAN ~~~ AUTO
    end

    vaultC["🗂️ <b>Vault · com os links</b><br/>o recurso fica no NotebookLM; o pacote guarda o <b>link</b> de cada um"]

    subgraph E3["<b>Etapa 3 · concurso-publica</b> — o vault vira site"]
        direction LR
        c1["<b>site_collector</b><br/>escopos → seções → matérias<br/>(mapa + aprofundamento);<br/>progresso lido dos checkboxes"]
        c2["<b>montar_rotas</b><br/>decide onde cada página mora<br/>e indexa os nomes do vault<br/><i>antes de renderizar: o wikilink<br/>precisa de URL que ainda não existe</i>"]
        c3["<b>site_builder</b><br/>capa → escopo → seção →<br/>matéria (Plano | Estudo) →<br/>assunto → pacote NotebookLM"]
        c1 --> c2 --> c3
    end

    site["🌐 <b>out/site/</b> — {concurso}/{comum|cargo}/…<br/>assets locais, sem CDN: roda offline"]

    subgraph D["<b>Deploy</b> · deploy.sh"]
        direction LR
        d1["<b>rsync --delete</b> via SSH<br/><i>bind mount: sem rebuild,<br/>sem restart</i>"]
        d2["nginx:alpine · 0,5 CPU / 128 MB<br/>concursos.casa:8099"]
        d1 --> d2
    end

    nav["📱 <b>Estudo no navegador</b><br/>celular · tablet · rede doméstica"]

    edital --> E1
    E1 --> vaultA
    vaultA --> E2
    livro --> E2
    E2 --> vaultB
    vaultB --> NB
    NB --> vaultC
    vaultC --> E3
    E3 --> site
    site --> D
    D --> nav

    prova["📄 <b>Prova real</b><br/>caderno + gabarito oficial<br/><i>versão A/B/C · caderno 1-4</i>"]

    subgraph E5["<b>Etapa 5 · concurso-afere</b> — a prova mede o material"]
        direction TB
        af1["🔎 <code>prova_id</code> confere <b>versão E cargo</b><br/><i>par errado devolve resposta plausível e errada</i>"]
        af2["📊 faixa pela <b>capa</b> · gabarito do <b>caderno certo</b><br/>matéria da prova ↔ matéria do vault"]
        af3["⚖️ <b>o agente julga</b> questão a questão<br/>✅ responde · ⚠️ parcial · ❌ não responde · ⬜ sem material"]
        af1 --> af2 --> af3
    end

    prova --> E5
    vaultC --> E5
    E5 --> afout["🎯 <b>Aferição no vault</b><br/>nota por nível e por prova · lacunas nomeadas<br/><i>⬜ sem material fica FORA do denominador</i>"]
    afout -.->|"o que corrigir"| E2

    ret["♻️ <b>Edital saiu ou foi retificado</b><br/><code>concurso-prep --reconciliar</code> · diff_editais compara o programa<br/>versão nova <b>ao lado</b> da anterior, que não é renomeada<br/><i>nunca sobrescreve: preserva o progresso já marcado</i>"]
    vaultA -.-> ret
    ret -.-> vaultA

    classDef fonte fill:#E8ECF8,stroke:#16307E,stroke-width:2px,color:#101425
    classDef vaultBox fill:#FFFDF0,stroke:#C9A227,stroke-width:2px,color:#23262E
    classDef manual fill:#FFF3E0,stroke:#C0392B,stroke-dasharray:5 3,color:#23262E
    classDef auto fill:#F3EFFA,stroke:#5B3FA8,stroke-dasharray:5 3,color:#23262E
    classDef saida fill:#E9F5EE,stroke:#1E7A4C,stroke-width:2px,color:#23262E
    classDef recon fill:#FBE9E7,stroke:#C0392B,color:#23262E

    class edital,livro fonte
    class vaultA,vaultB,vaultC vaultBox
    class n1,n2,n3 manual
    class m1,m2,m3 auto
    class site,nav,afout saida
    class ret recon
    class prova fonte
```

Fonte em [`docs/fluxo-concurso.mmd`](docs/fluxo-concurso.mmd), que traz também as notas
de layout, e export em [`docs/fluxo-concurso.png`](docs/fluxo-concurso.png) para onde o
Mermaid não renderiza. Por que este desenho e não outro está em
[`docs/ARQUITETURA.md`](docs/ARQUITETURA.md#o-fluxo-completo-do-edital-ao-site-no-ar).

### Destaques

- **Modo previsto**: começa a estudar antes do edital sair, usando o edital anterior como proxy (cronograma sem datas, tudo marcado como provisório).
- **Reconciliação e retificação**: quando o edital sai (ou é retificado), gera nova versão em pasta ao lado — a anterior não é renomeada nem alterada; `V1-PREVISTO` → `V2-OFICIAL` → `V3-RETIFICADO` são rótulos no `.meta.json` —, com diff de conteúdo programático e de estrutura da prova (vagas, salário, nº de questões), preservando o progresso já feito.
- **Reaproveitamento entre concursos**: se um assunto já foi aprofundado com o mesmo livro em outro concurso, a skill detecta e reaproveita em vez de refazer.
- **Localização automática no livro**: casa cada assunto do edital com as páginas do livro (via sumário ou densidade de termos), com score de confiança — e marca como pendência o que não achou com segurança.
- **Vários aprofundamentos por assunto**: o mesmo assunto pode ter versões de fontes diferentes e em dois níveis (padrão para revisão, detalhado para domínio), selecionáveis no site.
- **Uma matéria, duas visões**: no site, cada matéria abre em **Plano** (os tópicos do edital, com o literal do edital, os subtópicos derivados, o material recomendado, as pegadinhas da banca e a meta de questões) ou **Estudo** (os assuntos aprofundados) — o plano e o conteúdo no mesmo lugar.
- **Pacote NotebookLM acionável**: cada assunto tem uma página com as fontes a subir e os 6 prompts com botão de copiar, para não precisar reescrevê-los a cada geração; o que já foi gerado aparece como link para o NotebookLM.
- **Site de estudo**: tema claro/escuro, concursos por órgão, escopos COMUM/cargo, assuntos por prioridade, wikilinks do vault virando navegação. Nenhuma mídia é copiada para o site; ele roda offline, sem CDN (os recursos do NotebookLM abrem no próprio NotebookLM).

## Instalação

```bash
git clone <url-do-repo>
cd concursos-vault-skills

# instala todas as skills no .claude/ DESTE repositório (o padrão)
bash scripts/install.sh

# ou apenas uma
bash scripts/install.sh --only concurso-aprofunda

# ver o que há disponível
bash scripts/install.sh --list
```

> **A instalação é local ao projeto.** As skills vão para `.claude/skills/` e os subagents para `.claude/agents/`, na raiz deste repositório — de onde quer que o script seja chamado — e valem nas sessões do Claude Code abertas aqui. Nada é escrito em `~/.claude/`, que é dividido com todos os outros projetos: instalar lá exige `--global` explícito. Quem instalou globalmente numa versão anterior remove a cópia antiga com `bash scripts/install.sh --global --uninstall`; senão as duas convivem, e a antiga pode ser a que o Claude Code carrega.

> **Reinicie a sessão do Claude Code** depois de instalar/atualizar — as skills são carregadas no início da sessão.

### Pré-requisitos

- Python 3.10+
- `poppler-utils` (`pdftotext`) — para ler editais e livros em PDF
- Opcionais: `reportlab` (leis em PDF), `tesseract-ocr` (livros escaneados), `python-docx` (editais .docx)
- Só para a **automação** do NotebookLM (Etapa 4), que é opcional: `notebooklm-py>=0.8.7,<0.9` — cliente **não-oficial**, que roda sobre endpoints internos do Google e quebra sem aviso. A faixa é pinada de propósito, e a credencial dá acesso à **conta inteira**: use uma conta dedicada e nunca guarde o arquivo de sessão no repositório nem no vault, que sincroniza com o Drive. Detalhe em [`skills/concurso-notebooklm/requirements.txt`](skills/concurso-notebooklm/requirements.txt)

```bash
pip install -r skills/concurso-prep/requirements.txt
```

Todas as dependências Python são **opcionais** e degradam com aviso: sem `reportlab` as leis saem só em `.md`, sem OCR o PDF escaneado vira pendência. A geração do site não tem dependência externa nenhuma — o conversor Markdown→HTML é próprio, justamente para o site funcionar offline.

## Uso

Dentro do vault, no Claude Code:

```
# Etapa 1
Use a skill concurso-prep:
- edital: "99_INBOX/edital-sedes-2026.pdf"
- cargo: "EDAS Administração"

# Etapa 2
Use a skill concurso-aprofunda:
- livro: "40_RECURSOS/livros/gramatica-pestana.pdf"
- materia: "Língua Portuguesa"
- concurso: "SEDES_2026"

# Etapa 2 com DUAS fontes desde o início (geram UM aprofundamento combinado)
Use a skill concurso-aprofunda:
- livros: "…/gramatica-pestana.pdf", "…/gramatica-rosenthal.pdf"
- materia: "Língua Portuguesa"
- concurso: "SEDES_2026"
- nivel: detalhado

# Etapa 2 — ACRESCENTAR uma fonte ao que já está escrito
Use a skill concurso-aprofunda para ampliar o aprofundamento padrao--pestana
de Língua Portuguesa do SEDES_2026 com o livro "…/gramatica-rosenthal.pdf"

# Etapa 3 (site)
Use a skill concurso-publica para gerar o site do concurso SEDES_2026
```

Veja o `README.md` de cada skill para todos os parâmetros.

## Publicar o site (servidor doméstico)

O site gerado pela Etapa 3 pode ser servido num container Docker enxuto. Tudo em [`deploy/`](deploy/):

```bash
# 1ª vez: prepara o servidor e sobe o container
./deploy/deploy.sh --setup

# a cada atualização do vault: gera o site e sincroniza (rsync)
./deploy/deploy.sh --concurso-dir ~/vault/.../CONCURSOS/SEDES_2026
./deploy/deploy.sh --concurso-dir <...> --dry-run      # conferir antes
```

O container usa **bind mount**, então atualizar o site é só sincronizar arquivos — sem rebuild de imagem nem restart. Limites dimensionados para ~3 usuários simultâneos (0.5 CPU / 128 MB). Detalhes, troca de porta e troubleshooting em [`deploy/README.md`](deploy/README.md).

## Radar diário (servidor doméstico)

A `concurso-radar` roda sozinha uma vez por dia, por timer do systemd de usuário. O job consulta as fontes sem IA e só chama o agente — pelo runner headless do vault, com teto de custo — quando há item novo:

```bash
skills/concurso-radar/scripts/radar-headless.sh --dry-run     # consulta as fontes e mostra o que faria
```

Units do timer e instalação passo a passo em [`deploy/radar/README.md`](deploy/radar/README.md).

## Documentação

### Comece por aqui

| Documento | Para quê |
|---|---|
| [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md) | **As decisões de projeto e o porquê de cada uma**: por que uma skill por ciclo de vida e não uma só, por que o site é derivado, por que a automação do NotebookLM é camada opcional, como funciona a identidade de um aprofundamento, e a arquitetura de informação do site |
| [`docs/SETUP-VAULT.md`](docs/SETUP-VAULT.md) | Preparar o vault Obsidian: estrutura esperada em `30_AREAS/CARREIRA/CONCURSOS/`, plugins e fluxo de trabalho |
| [`CLAUDE.md`](CLAUDE.md) | **Convenções invioláveis** — todas vieram de bug real, e o número medido que acompanha cada uma é o que impede a regressão. As transversais estão lá na íntegra; as de uma skill só, no `CONVENCOES.md` dela, indexadas em [Por skill](CLAUDE.md#por-skill) |
| [`deploy/README.md`](deploy/README.md) | Servir o site num servidor doméstico: Docker, rsync, DNS local, troca de porta e troubleshooting |
| [`deploy/radar/README.md`](deploy/radar/README.md) | Ligar o radar diário no servidor: timer do systemd de usuário, ensaio, como ler o journal |
| [`docs/CONTRATO-DE-DADOS.md`](docs/CONTRATO-DE-DADOS.md) | **O que uma skill escreve e a seguinte lê**, campo a campo: `.meta.json`, frontmatter do mapa e do assunto, contrato do pacote NotebookLM e o modelo do site. Abre com a **árvore de um concurso**: cada pasta e arquivo, quem escreve, o que vai para o site e o que nunca é conteúdo. As skills não se chamam — conversam pelo vault, e por isso os nomes de campo são contrato público |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | O ciclo de contribuição, como rodar os testes e **o que cada guarda do CI barra** |
| [`docs/fluxo-concurso.mmd`](docs/fluxo-concurso.mmd) | Fonte Mermaid do diagrama acima, com as notas de layout que o bloco renderizado não mostra |

### Por skill

Cada skill tem a mesma anatomia: `SKILL.md` é o orquestrador que o Claude executa, `README.md` é a referência de uso para humanos, `CHANGELOG.md` registra o que mudou e **por que**.

| Skill | Orquestrador | Uso | Histórico |
|---|---|---|---|
| `concurso-prep` | [`SKILL.md`](skills/concurso-prep/SKILL.md) | [`README.md`](skills/concurso-prep/README.md) | [`CHANGELOG.md`](skills/concurso-prep/CHANGELOG.md) |
| `concurso-aprofunda` | [`SKILL.md`](skills/concurso-aprofunda/SKILL.md) | [`README.md`](skills/concurso-aprofunda/README.md) | [`CHANGELOG.md`](skills/concurso-aprofunda/CHANGELOG.md) |
| `concurso-publica` | [`SKILL.md`](skills/concurso-publica/SKILL.md) | [`README.md`](skills/concurso-publica/README.md) | [`CHANGELOG.md`](skills/concurso-publica/CHANGELOG.md) |
| `concurso-notebooklm` | [`SKILL.md`](skills/concurso-notebooklm/SKILL.md) | [`README.md`](skills/concurso-notebooklm/README.md) | [`CHANGELOG.md`](skills/concurso-notebooklm/CHANGELOG.md) |
| `concurso-afere` | [`SKILL.md`](skills/concurso-afere/SKILL.md) | [`README.md`](skills/concurso-afere/README.md) | [`CHANGELOG.md`](skills/concurso-afere/CHANGELOG.md) |
| `concurso-radar` | [`SKILL.md`](skills/concurso-radar/SKILL.md) | [`README.md`](skills/concurso-radar/README.md) | [`CHANGELOG.md`](skills/concurso-radar/CHANGELOG.md) |
| `concurso-planeja` | [`SKILL.md`](skills/concurso-planeja/SKILL.md) | [`README.md`](skills/concurso-planeja/README.md) | [`CHANGELOG.md`](skills/concurso-planeja/CHANGELOG.md) |
| `concurso-simula` | [`SKILL.md`](skills/concurso-simula/SKILL.md) | [`README.md`](skills/concurso-simula/README.md) | [`CHANGELOG.md`](skills/concurso-simula/CHANGELOG.md) |

### Subagents da Etapa 1

A `concurso-prep` distribui o trabalho entre cinco subagents, cada um com o próprio prompt versionado:

| Subagent | O que faz |
|---|---|
| [`edital-parser`](skills/concurso-prep/agents/edital-parser.md) | Transforma o edital em dados estruturados: órgão, banca, datas, vagas, estrutura da prova e conteúdo programático por cargo |
| [`materia-mapper`](skills/concurso-prep/agents/materia-mapper.md) | Um por matéria, em paralelo: deriva subtópicos, prioridades, pegadinhas da banca e checklists |
| [`historico-researcher`](skills/concurso-prep/agents/historico-researcher.md) | Bancas e vagas das edições anteriores do órgão, com download dos editais públicos |
| [`material-collector`](skills/concurso-prep/agents/material-collector.md) | Baixa leis, decretos e resoluções de fonte oficial, em Markdown **e** PDF |
| [`sinergia-finder`](skills/concurso-prep/agents/sinergia-finder.md) | Acha concursos da mesma banca com matérias em comum e baixa provas para treino |

### Exemplos executáveis

| Exemplo | Cenário |
|---|---|
| [`concurso-prep/examples/sedes-2026-mock`](skills/concurso-prep/examples/sedes-2026-mock/README.md) | Caso de teste com o edital real da Sedes/DF 2026 (Instituto Quadrix) |
| [`concurso-prep/examples/previsto-reconciliacao`](skills/concurso-prep/examples/previsto-reconciliacao/README.md) | O ciclo completo de um concurso esperado ainda sem edital, até a reconciliação |
| [`concurso-aprofunda/examples/portugues-demo`](skills/concurso-aprofunda/examples/portugues-demo/README.md) | Exercita a Etapa 2 sem precisar de um livro real |

> [`.claude/CLAUDE.md`](.claude/CLAUDE.md) não é documentação de uso: é o contexto que o Claude Code carrega ao abrir o repo, com os caminhos do vault do autor.

## Desenvolvimento

```bash
bash scripts/test-all.sh              # testes de todas as skills
bash scripts/test-all.sh --only concurso-prep
```

Cada skill tem `scripts/tests/test_smoke.py`, que **roda standalone, sem pytest**. Toda correção de bug ganha um teste que a reproduz — vários dos testes atuais existem porque o defeito voltou uma vez.

Convenções e diretrizes de contribuição estão no [`CLAUDE.md`](CLAUDE.md) — vale ler antes de mexer, pois várias regras vieram de bugs reais.

## Nota sobre direitos autorais

A Etapa 2 trabalha com livros protegidos por direitos autorais e **não extrai o texto integral** deles. Cada arquivo de assunto traz um resumo **original**, a **localização** no livro (páginas) e, no máximo, **trechos curtos citados** com atribuição. O objetivo é orientar o estudo no livro, não substituí-lo. O site publica esse material e nunca o livro: nem por cópia, nem por link — o PDF fica fora da árvore servida.

## Licença

MIT — veja [LICENSE](LICENSE).

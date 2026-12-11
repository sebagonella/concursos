---
name: concurso-publica
version: 0.33.3
description: Use quando o usuário quiser transformar a estrutura de um concurso já gerada no vault (pelas skills concurso-prep e concurso-aprofunda) em um site estático navegável para uso local/rede doméstica. Publica TODO o conteúdo abaixo da pasta do concurso, espelhando a organização do vault (COMUM e um galho por cargo) - edital e análise da banca, cronograma, mapas de matéria, materiais e leis baixadas, histórico, sinergia, discursiva, títulos, o radar de notícias e o aprofundamento. Cada matéria tem duas visões (Plano, do mapa do edital, e Estudo, dos assuntos aprofundados); no Plano, cada tópico leva o literal do edital, os subtópicos derivados, o material recomendado, as pegadinhas da banca, a meta de questões e as seções que o mapa tiver além dessas. Cada assunto tem os seis recursos do NotebookLM (resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste e relatório) a um clique, por link para o notebook — nenhuma mídia é copiada para o site —, flashcards como quiz e uma página com os prompts do pacote NotebookLM prontos para copiar. De quem escolheu no perfil, publica também a página de estudo (plano do período, painel e simulados, sem gabarito). O site é só leitura. Triggers - "publicar o concurso como site", "gerar páginas web do concurso", "site do vault", "ver o material no navegador", "montar o site de estudo", "levar os mapas de matéria para a web", "ver as pegadinhas da banca no site", "publicar o pacote do NotebookLM", "ver o plano da X no site", "página de estudo no site".
---

# concurso-publica

Terceira etapa do fluxo: **vault → site estático**. Consome a saída das etapas 1 e 2 e gera páginas navegáveis. Os recursos do NotebookLM entram **por link**: o site não guarda nem toca mídia.

## Princípios (decisões aprovadas pelo dono do projeto)

1. **Gerador próprio** (Python + templates), sem dependência de Node/Quartz.
2. **Por concurso**: `--concurso-dir` aponta para uma pasta de concurso; nada de vault inteiro.
3. **Local/rede doméstica** nesta versão — sem publicação externa, sem autenticação.
4. **Site só leitura**: o progresso é lido do vault (checkboxes dos `.md`) na geração e exibido; o site nunca edita nada. Não há formulário, campo nem requisição no HTML e no JS gerados, e a única coisa guardada no navegador é a escolha do tema — há teste que varre o site inteiro por isso. O vault é a única fonte de verdade; o site é derivado regenerável.
5. **NotebookLM por link**: cada um dos seis recursos (resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste, relatório) vira um botão "Abrir" quando o pacote do aprofundamento tem o link dele (`notebooklm_link_<recurso>:`), e o botão "Abrir no NotebookLM" aparece só se `notebooklm_url:` estiver preenchida. Sem iframe do Google (bloqueado por política deles) e **sem mídia copiada**: quem toca o áudio é o NotebookLM.

Recurso sem link = sem botão "Abrir" (fica o caminho até o prompt), sem quebrar
(degradação graciosa). O endereço é conferido na leitura — só `https` e só os hosts
`notebook.google.com` e `notebooklm.google.com`; o que não passa não vira botão e
entra em `avisos`.

## Estrutura de saída

```
out/site/
├── index.html                            todos os concursos, por órgão
├── assets/                               css e js compartilhados
└── {concurso}/
    ├── index.html                        capa: ficha da prova + um card por escopo
    ├── .concurso.json                    manifesto (alimenta o índice raiz)
    ├── comum/
    │   ├── index.html                    hub do escopo
    │   ├── edital/{doc}/                 resumo · análise da banca · cronograma oficial
    │   ├── materiais/{doc}/              livros · canais · plataformas · leis
    │   ├── materiais/arquivos/…          anexos copiados (PDF das leis)
    │   ├── historico/, sinergia/
    │   ├── radar/                        itens (do mais novo) + linha do tempo
    │   └── materias/{materia}/
    │       ├── index.html                abas Plano | Estudo
    │       └── {assunto}/
    │           ├── index.html            aprofundamento (abas por fonte/nível)
    │           └── notebooklm/index.html  pacote: fontes + prompts com copiar
    └── {cargo}/                          idem, mais cronograma/, discursiva/, titulos/
        └── estudo/                       só com o `sim` da pessoa no perfil (ver abaixo)
            ├── index.html                as pessoas que escolheram publicar
            └── {apelido}/
                ├── index.html            plano do período, simulados, barras, painel
                └── sim-01/{resultado,caderno,folha}/   + recortes/ do caderno
```

**O estudo de uma pessoa só vai ao site com o `sim` dela.** As pastas
`_PESSOAS/{PESSOA}/` (perfil, planos, painel) e `{CARGO}/10-ESTUDO/{PESSOA}/` (a inscrição:
perfil do cargo e simulados) são da `concurso-planeja` e são dado pessoal, e o site da casa
abre sem senha. A página da pessoa só existe, em cada cargo onde ela está inscrita, com
`publicar_no_site:: sim` no perfil, e só na
versão viva do concurso. A pasta ainda no formato antigo (o perfil e os planos no cargo,
antes da planeja 0.10.0) não é publicada, e o build avisa: ela se migra com o
`migrar_pessoa.py` da planeja: a substituída não publica estudo, e o build avisa.
Sem a linha, em branco ou `não`: nada, calado. Outro valor: nada, e uma linha em `avisos`.
Quem estuda **mais de um cargo** tem um plano e um painel só (planeja 0.11.0). A página de
cada cargo mostra os itens daquele cargo, com uma linha dizendo que o plano junta outros e
onde eles estão, e do painel o tempo e a seção daquele cargo. Os itens do outro concurso
ficam de fora porque os links deles, resolvidos aqui pelo nome do arquivo, abririam o mapa
deste concurso. A página única da pessoa, com todos os cargos, fica para a suíte.
O plano mostrado é o do período que contém a data do build (`--hoje`, padrão hoje). Se
nenhum está em curso, é o último que já começou. Um item aparece feito se a caixa está
marcada **ou** se o `00-PAINEL.json` da planeja o dá como feito, por check-in ou por
simulado corrigido: o site não recalcula o progresso. Os links do plano e dos tópicos a
rever vão para o tópico na aba Plano da matéria (`#tN`). O caderno embute os recortes da
prova e imprime limpo. A seção **Evolução** desenha os gráficos do `00-PAINEL.json` v2: o
tempo de cada dia do plano (planejado, feito e o disponível do check-in), o tempo por
período, a nota dos simulados, o acerto por matéria e as causas dos erros. Cada gráfico tem
os números numa tabela recolhida. As barras por matéria vêm em ordem de pontos na prova. A página inicial e a capa do concurso têm o bloco **Estudo de cada
pessoa**, com um card por pessoa, e todo o site tem o link "Estudo" no cabeçalho. Na página
da pessoa, o botão "abrir sempre aqui neste aparelho" troca esse link por "Meu estudo", que
leva direto a ela; o endereço fica só no navegador. **Nunca** vão para o site o perfil, os check-ins, nenhum `.json`
nem o banco de questões, onde está o gabarito. A barra da pessoa não entra na do cargo.

O caminho espelha a organização do vault (`_COMUM` e um galho por cargo). Seção com
um documento só e sem anexo **é** o documento — índice de um item é página inútil.

**O que é espelhado está declarado num lugar só.** A `ARVORE` do `site_collector.py`
lista cada pasta e arquivo do primeiro nível — da raiz do concurso e de um escopo —,
com quem escreve, se é publicado e por quê; a tabela das seções (`SECOES`) é derivada
dela. A mesma lista, para leitura, é a seção "Árvore de um concurso" do
`docs/CONTRATO-DE-DADOS.md` do repositório (sem link de propósito: este arquivo
também é lido de onde a skill foi instalada), e um teste trava as duas. Consequências:

- **Pasta ou arquivo de primeiro nível que não está na árvore vira aviso**
  (`avisos`, no JSON do build: nome e lugar) e não é publicado; o build segue. O
  conhecido-e-não-publicado (`00-INDICE`, `99-Status`, `00-DIFF-*`, `.meta.json`,
  `.notebooklm.json`), o oculto e o backup não avisam.
- **Dentro de uma seção, tudo é publicado menos o que não é conteúdo**: `.json` (dado
  de trabalho — `base-composta.json`, `*.parsed.json`, `radar.json`), backups,
  temporários e o que estiver sob nome oculto ficam no vault.
- **Subpasta de seção é grupo**: os anexos saem agrupados pela subpasta do vault, com
  rótulo (`documentos-oficiais` → "Documentos oficiais", `editais-de-referencia` →
  "Editais de referência"), e dois `.md` de mesmo nome em subpastas diferentes ganham
  slugs distintos.

**A seção Radar** (`_COMUM/09-RADAR/`, escrita pela `concurso-radar`) lista os itens
do mais novo para o mais antigo, lidos do frontmatter de cada nota — data, classe,
relevância, se foi confirmado em fonte oficial, e o selo de evento crítico —, com o
link da fonte abrindo em outra aba. A linha do tempo fica a um clique, não embutida:
ela só cresce, e documento longo no topo esconderia os itens. Cada nota e a linha do
tempo têm página própria. `radar.json` e os arquivos de estado nunca são publicados.

**Uma matéria, duas visões.** O mapa de matéria (`03-MAPAS-*`) e o aprofundamento
(`03-APROFUNDAMENTO`) cobrem o mesmo recorte por ângulos diferentes: o mapa é o plano
do edital, o aprofundamento é o conteúdo. Ficam na mesma página, em abas — separá-los
obrigaria a saber em qual procurar.

**O link tópico→assunto só sai com casamento exato.** Dos 203 tópicos dos 24 mapas do
vault, cerca de 18% casam por slug: um tópico pode explodir em 7 assuntos, nas
matérias de "lei como fonte" o assunto **é** uma norma (relação N:M), e assuntos
reaproveitados de outro concurso seguem o slug do outro edital. Sem casamento, a
página **não afirma nada** — o falso negativo, um tópico lido como "não tem
aprofundamento" quando ele existe com outro nome, esconderia trabalho já feito. Quem
quiser o link fino preenche `mapa-aliases.json` na pasta da matéria (opcional):

```json
{ "Domínio da estrutura morfossintática do período": ["crase", "regencia-verbal-e-nominal"] }
```

`00-INDICE.md` e `99-Status.md` são **derivados, não republicados**: a navegação do
site é o índice, e os checkboxes do status entram na **barra de tarefas de estudo**
do escopo, somados aos dos assuntos e aos dos documentos de seção. Republicá-los
criaria uma segunda lista que envelhece.

**As duas barras.** Escopo e matéria mostram duas medidas empilhadas, sempre nesta
ordem: **tarefas de estudo** (verde `--confere` — o visto de concluído: o que eu fiz)
em cima e **tópicos do edital** (azul `--tinta` — a caneta: o material que existe)
embaixo. O assunto mostra só a de tarefas.

**O que entra em "tarefas de estudo":** os assuntos (a **união** dos aprofundamentos,
não só o principal), os **itens do plano** do mapa do edital, os documentos de seção e
o `99-Status.md`. Os mapas ficaram de fora na 0.17.0 e voltaram na 0.18.0 — o argumento
de que 1.998 itens nunca marcados afogariam as ~200 do aprofundamento não se sustentou:
"Ler as páginas" e "Resolver 30 questões" são a mesma espécie de trabalho, e a exclusão
deixava **12 das 22 matérias do vault sem barra nenhuma**. O mapa conta para quem guarda
o arquivo: matéria com `mapa_em` (mapa emprestado pelo cruzamento) não o soma.

**Os assets levam a versão do conteúdo na URL** (`site.css?v=<hash>`). Sem isso o
navegador serve HTML novo com CSS velho enquanto o `expires` do nginx não vence — e o
defeito é invisível, porque a página renderiza, só renderiza errado.

**Como o aprofundamento é lido.** O padrão de pastas da `concurso-aprofunda` é

```
assuntos/{slug-assunto}/{nivel}--{fonte1}[+{fonte2}]/
```

e o nível e as fontes saem do **nome da pasta**, que é mais confiável que o
frontmatter (material antigo pode não ter `nivel:`). Até a 0.21 isso valia só
para o nível: a **contagem** de fontes saía do campo `fontes:`, texto livre, e a
mesma obra grafada de dois jeitos entre os níveis fazia o selo dizer "3 fontes"
onde havia 2 — em 15 dos 29 assuntos multi-nível do vault.

**Duas listas de fonte convivem na página, e nunca se somam:**

| | o que é | de onde vem |
|---|---|---|
| **Fontes do aprofundamento** | o que sustenta o **texto escrito** | o id da pasta, exibido pelo nome da obra |
| **Fontes do notebook** | o que **sobe** para gerar os recursos | `fontes_notebook:`, a nota + as leis de apoio |

Elas divergem por natureza: um assunto de norma tem **1** fonte e manda **6** ao
notebook; um de livro tem **2** e manda **1**, porque o livro não está no vault.
Escrever "fontes" duas vezes sem qualificador na mesma tela é o que confundia.

Os layouts anteriores
(`aprofundamentos/{id}/` e o legado plano) continuam sendo lidos — o site não pode
quebrar por material que o usuário ainda não migrou. Vários aprofundamentos do mesmo
assunto viram abas na página, e cada aba mostra os recursos do notebook **daquele**
aprofundamento — são notebooks diferentes, com links diferentes.

> A convenção vive em `scripts/aprofundamento_id.py`, **cópia sincronizada** da
> fonte em `concurso-aprofunda`. Não edite aqui: edite lá e copie por cima. Há
> teste de smoke que falha se as duas divergirem.

Nos cards de assunto, um selo sinaliza **quantas fontes** e **quais níveis**
existem (Padrão / Detalhado / ambos), reaproveitando a bolha do cartão-resposta:
meia bolha = padrão, bolha cheia = detalhado. A aba que abre é a do nível `padrao`.

**Selo só para o recurso que existe** — isto é, que tem link. No card, os ausentes
não aparecem: numa matéria de 11 assuntos, mostrar os seis em cinza são 66 ícones que
afogam o título. A grade completa, com os ausentes, fica na página do assunto — onde
"falta gerar" é acionável, porque é de lá que se chega ao prompt do NotebookLM.

**Recursos no NotebookLM.** Em cada aprofundamento, um bloco lista os **seis
recursos** (resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste,
relatório): com link, o botão **Abrir** leva ao recurso em outra aba; sem link, **ver
prompt** leva ao cartão daquele prompt na página do pacote. A tabela dos recursos e a
regra do endereço vivem em `scripts/recursos_notebooklm.py`, **cópia sincronizada**
da fonte em `concurso-aprofunda` (mesmo regime do `aprofundamento_id.py`).

**Nenhuma mídia é publicada.** O site não copia, não embute e não registra rota para
áudio, vídeo, imagem de mapa, slides, infográfico, relatório, teste ou tabela. O que
ainda estiver baixado nas pastas de aprofundamento é ignorado e **contado** no JSON
de resultado do build (`midia_local_ignorada`: arquivos, bytes e pastas), para se
saber o que falta migrar para link.

O site tem tema claro/escuro, índice raiz com os concursos agrupados por órgão
(deploy incremental via manifesto `.concurso.json`), assuntos agrupados por
prioridade, a seção "Como a banca cobra" antes da lista e sumário lateral em
documento longo.

Suíte de smoke completa (`bash scripts/test-all.sh`), com uma regressão por defeito já corrigido.

> O histórico de versões vive no [`CHANGELOG.md`](CHANGELOG.md). Este arquivo descreve
> o estado atual: uma lista de "novidades da versão X" aqui vira changelog duplicado e
> já ficou sete versões para trás uma vez.

## Fluxo

```
1. Coletar o modelo
   scripts/site_collector.py --concurso-dir <.../CONCURSOS/SEDES_2026> --out site-model.json
   - Acha os ESCOPOS primeiro (_COMUM + cargos), depois o que há dentro de cada
   - Seções numeradas pela ARVORE (de onde sai a SECOES): documentos (.md) e
     anexos (o resto, menos JSON de trabalho, backup e oculto), por subpasta
   - O que está no primeiro nível e a ARVORE não conhece entra em `avisos`
   - Conta (sem publicar) os backups ao lado do conteúdo
   - Matérias: aprofundamento (assuntos/) unido ao mapa de matéria, pelo slug
   - Lê do pacote os links dos recursos do NotebookLM e confere cada endereço;
     a presença no assunto é a UNIÃO dos aprofundamentos
   - Conta (sem publicar) a mídia baixada que ainda estiver nas pastas
   - Lê progresso dos checkboxes (mapa contado à parte do aprofundamento)
   - Extrai o pacote NotebookLM: fontes, os prompts (seis; quatro no pacote do
     formato anterior) e perguntas

2. Gerar as páginas — em dois passos
   - montar_rotas(): decide onde cada página mora e indexa os nomes do vault.
     Vem antes de renderizar porque o resolvedor de wikilinks precisa da URL de
     páginas que ainda não existem
   - renderizar: capa → hub de escopo → seção → documento → matéria (Plano|Estudo)
     → assunto → pacote NotebookLM

3. Empacotar
   - out/site/{CONCURSO}/ com assets locais (sem CDN; funciona offline)
   - abrir via index.html ou servir na rede local (python -m http.server)
```

## O modelo coletado (o contrato entre coletor e builder)

`site-model.json`: concurso → meta → **escopos[]** → { `tipo` (comum/cargo),
`nome`, `slug`, `secoes[]`, `materias[]`, `progresso` }.

- **`secoes[]`** — `ordinal`, `rotulo`, `slug`, `registro` (estudo/consulta), `modo`,
  `documentos[]` (título, slug, resumo, progresso, subpasta, grupo) e `anexos[]`
  (arquivo, bytes, subpasta, grupo). O `slug` do documento é único na seção. Na
  seção de `modo: "radar"`, cada documento de `itens/` traz `radar` (`data`,
  `classe`, `relevancia`, `critico`, `confirmado`, `origem`, `fonte`, `url`).
- **`materias[]`** — o de sempre (`assuntos[]` com `recursos`, `flashcards`,
  `progresso`, `aprofundamentos[]`) mais `mapa` (tópicos do edital) e, quando as
  duas metades vivem em escopos diferentes, `aprofundamento_em` / `mapa_em`.
  `recursos` é `{audio, video, mapa_mental, cartoes, teste, relatorio}` → link
  conferido ou `null`.
- **`mapa.topicos[]`** — `numero`, `titulo`, `slug`, `prioridade`, `progresso`,
  `subtopicos[]` (`texto`, `feito`, `grupo`) e **`blocos[]`**: todos os H3 do
  tópico na ordem do documento, cada um com `chave` (`topicos_edital`,
  `subtopicos`, `material`, `pegadinhas`, `meta` ou `extra`), o `rotulo` literal do
  vault, o `sufixo` temático, o `markdown` cru e os `itens`. `mapa.rotulos_extras`
  lista os rótulos fora do template, que a geração avisa no stderr.
  `blocos[]` substituiu o dict `secoes` da 0.7.x — que perdia bloco repetido — mas
  o builder ainda lê o formato antigo.
- Cada aprofundamento traz `recursos` (os links do notebook dele), `midia_local`
  (mídia baixada ainda na pasta, só para contagem) e `pack_notebooklm` com os
  prompts extraídos, os `links` e o `status` do notebook.
- No topo: `avisos[]` (endereço do NotebookLM recusado na leitura; pasta ou arquivo
  de primeiro nível fora da árvore conhecida), `midia_local_ignorada` (`arquivos`,
  `bytes`, `pastas`) e `backups_no_conteudo` (`arquivos`, `bytes` — os `*.bak`,
  `*.bak.md`, `*.N.bak` e `*.N.bak.md` de qualquer pasta do concurso). Os três vão
  também no JSON que o `site_builder.py` imprime ao terminar.

`cargos[]` continua presente como **alias** de `escopos[]`: `--modelo
site-model.json` é contrato público e um `site-model.json` salvo antes não deve
quebrar. Ver docstring do `site_collector.py` para o formato completo.

### A versão do concurso (prevista, oficial, substituída)

Quando o edital sai, a `concurso-prep` cria a versão oficial numa pasta **ao lado** da
prevista, e nenhuma das duas é renomeada. O site publica as duas, e diz qual é qual pelo
**metadado**, não pelo nome da pasta:

- o modelo traz `meta.modo`, `meta.versao`, `meta.reconciliado_de` (do `.meta.json`) e
  `substituido_por` (a pasta irmã que declara este concurso em `reconciliado_de`);
- o índice de concursos mostra as etiquetas `previsto`, `oficial`, `retificado` e
  `substituído`, põe a versão em vigor antes da que ela substituiu e diz, no cartão da
  substituída, qual é a que vale;
- no previsto, a ficha da capa diz de que ano são as vagas, o salário e as questões
  (`edital_proxy_ano`): são os do edital anterior, não os do concurso esperado;
- a capa de cada versão leva um aviso de uma linha, com link para o índice — que é
  refeito a cada build com todos os concursos publicados, então nunca é link morto.

Para as duas aparecerem certas, as duas precisam ser construídas: publique a oficial
(`--concurso-dir` dela) e deixe o deploy reconstruir a prevista, como ele já faz.

## Scripts

- `site_collector.py` — varre o concurso e monta o modelo do site
- `site_builder.py` — gera as páginas HTML, com os recursos do NotebookLM por link e o quiz de flashcards
- `site_graficos.py` — os gráficos da seção Evolução, em SVG sem biblioteca e com cor só por classe
- `site_estudo.py` — lê o estudo de quem escolheu publicar (`10-ESTUDO/`): o plano do período, o painel e os simulados
- `recursos_notebooklm.py` — tabela dos seis recursos e regra do endereço (cópia sincronizada da `concurso-aprofunda`)
- `md2html.py` — conversor Markdown→HTML próprio (sem dependências; o site roda offline)
- `tests/test_smoke.py` — suíte standalone

### Gerar o site

```bash
python scripts/site_builder.py --concurso-dir <.../SEDES_2026> --out out/site
# abrir out/site/index.html, ou servir: python -m http.server -d out/site
# --hoje AAAA-MM-DD escolhe o plano do período de cada pessoa (padrão: hoje)
```

Saída: capa do concurso → índice por matéria → página por assunto (resumo renderizado,
os seis recursos do NotebookLM por link e o quiz de flashcards) → página do pacote
(os prompts, cada um com botão de copiar).

O JSON impresso ao terminar traz `paginas`, `avisos`, `midia_local_ignorada` e
`backups_no_conteudo`. `avisos` vazio é o esperado; cada linha dele é algo que **não**
foi publicado e alguém precisa olhar.

### Direção visual

Paleta e elementos tirados do mundo da prova de concurso: papel, tinta de caneta
esferográfica azul (a que o edital exige), marca-texto e caneta vermelha de correção.
O elemento-assinatura é a **bolha do cartão-resposta**, hoje usada onde ela não mede
progresso: o selo de nível do aprofundamento (meia = padrão, cheia = detalhado) e o
marcador das listas de tarefa lidas do vault. **Progresso é sempre barra** — a bolha
tentou medi-lo duas vezes e falhou das duas: primeiro valendo 38 tarefas cada, depois
convivendo com a barra e pondo o mesmo número com duas aparências em telas vizinhas.
Tipografia por stack de sistema — sem webfonts, porque o site precisa funcionar offline
na rede doméstica.

## Deploy (servidor doméstico)

Em `deploy/`: ambiente Docker para servir o site em `concursos.casa:8099`.

- `docker-compose.yml` — nginx:alpine com bind mount do site; publica a porta **8099**;
  limites 0.5 CPU / 128 MB (dimensionado para ~3 usuários simultâneos; servir estático é I/O, não CPU)
- `nginx.conf` — serve o site na **raiz** (`/`), com healthcheck e logs enxutos.
  O caminho antigo `/concursos/<algo>` redireciona para `/<algo>`, preservando deep links
- `deploy.sh` — roda na máquina do vault: gera o site e sincroniza via rsync/SSH.
  Como o container usa bind mount, **não há rebuild nem restart** a cada atualização.
- `README.md` — instalação, snippet do proxy reverso, verificação e troubleshooting

```bash
./deploy.sh --setup                                    # 1ª vez
./deploy.sh --concurso-dir <.../SEDES_2026>            # atualizações
./deploy.sh --concurso-dir <...> --dry-run             # conferir antes
```

## Fora de escopo desta versão

Backend, login, sincronização site→vault, qualquer marcação ou edição pelo site
(inclusive na página de estudo: a pessoa marca no Obsidian ou responde o check-in),
iframe do NotebookLM, hospedagem ou cópia de mídia, PWA/offline-first.

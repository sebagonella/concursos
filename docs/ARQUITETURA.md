# Arquitetura

## Visão geral

O projeto é uma coleção de skills do Claude Code que produzem material de estudo dentro de um vault Obsidian. Nenhuma delas é um serviço rodando: são **instruções + scripts** que o Claude Code executa sob demanda.

Três etapas encadeadas, cada uma consumindo a saída da anterior, mais uma camada
opcional sobre a segunda:

1. **`concurso-prep`** — o edital vira a estrutura de estudo no vault.
2. **`concurso-aprofunda`** — o livro de referência vira assunto aprofundado, com flashcards e o pacote do NotebookLM.
3. **`concurso-publica`** — o vault vira site estático, servido por Docker na rede doméstica.
4. **`concurso-notebooklm`** — camada **opcional** que executa os pacotes do NotebookLM. Ver "NotebookLM manual, automação como camada opcional".
5. **`concurso-afere`** — mede o material contra a **prova real**. É a única etapa que olha para trás: com o caderno e o gabarito oficial, apura quantas questões o conteúdo escrito responde, compara os níveis `padrao` e `detalhado` e aponta o que corrigir. O script prepara o determinístico (versão do caderno, faixa de questões, gabarito, casamento de matéria) e **o agente julga** — nota que script inventa é nota que não vale.
6. **`concurso-radar`** — fora das etapas, ao lado delas: acompanha notícias e atos oficiais do concurso e registra o que há de novo em `_COMUM/09-RADAR/`. É a única que **roda sem ninguém pedir** — uma vez por dia, por timer — e nem assim é um serviço: é um job que consulta as fontes, termina, e só chama o agente quando há item novo. Ver "O radar corre ao lado, e só informa".
7. **`concurso-planeja`** — o plano de estudo de **uma pessoa**. Começa por um questionário de perfil que a pessoa responde (na nota do vault ou por mensagem); a cada período, um check-in curto vira o plano daqueles dias. Guarda o que é dela em `_PESSOAS/{PESSOA}/` (perfil, check-ins, planos, painel) e, em cada cargo que estuda, uma inscrição em `{CARGO}/10-ESTUDO/{PESSOA}/` (nível nas matérias, simulados). Ver "O estudo é por pessoa".
8. **`concurso-simula`** — o banco de questões do concurso, feito das provas anteriores que a `concurso-prep` guardou: cada questão com a resposta do caderno certo, a matéria e a página, e o vínculo a um tópico do mapa, julgado pelo agente; e o simulado de cada pessoa, montado dele. Escreve em `_COMUM/11-BANCO-QUESTOES/` e em `{CARGO}/10-ESTUDO/{PESSOA}/simulados/`. Ver "O banco de questões sai do PDF pela geometria".

## O fluxo completo, do edital ao site no ar

O diagrama é renderizado no [README](../README.md#o-fluxo-do-edital-ao-site-no-ar)
— fica onde quem chega ao repositório o vê primeiro. A fonte é
[`fluxo-concurso.mmd`](fluxo-concurso.mmd).

Duas coisas no diagrama merecem nota, porque não são escolha estética. A **espinha é
linear** — uma aresta entre etapas consecutivas — e o vault aparece em **três
estados** em vez de uma caixa única com setas entrando e saindo de todo lado: com
fan-out (`a --> b & c`) e cross-links pontilhados, o layout automático do Mermaid
embaralha a ordem de leitura e a Etapa 3 acaba desenhada acima da Etapa 2. Já os
links `~~~` dentro da Etapa 1 são **invisíveis, só de posicionamento**: os quatro
subagents rodam em paralelo, mas sem nenhuma aresta o Mermaid empilha todos no
mesmo rank e a caixa sai alta e vazia.

## Padrão comum às skills

Cada skill segue a mesma anatomia:

- **`SKILL.md`** — o orquestrador. Frontmatter (`name`, `version`, `description` com triggers de ativação) + o fluxo em etapas numeradas que o Claude executa.
- **`scripts/`** — utilitários Python determinísticos (parsing, matching, geração de arquivos, validação). Tudo que *não* depende de julgamento fica aqui, para ser testável.
- **`assets/templates/`** — templates `.md.tpl` com placeholders `{MAIUSCULO}`.
- **`agents/`** (opcional) — subagents especializados, quando o trabalho se beneficia de paralelismo (a `concurso-prep` usa 5).
- **`scripts/tests/test_smoke.py`** — suíte que roda standalone, sem pytest.

### Divisão de trabalho: script vs. agente

Princípio central: **o script monta o arcabouço; o agente preenche o julgamento.**

O `build_subject_md.py`, por exemplo, cria o arquivo do assunto com a localização no livro e as seções vazias marcadas com placeholders. Quem escreve o resumo, escolhe as citações e identifica as pegadinhas é o Claude, na etapa 5 do fluxo. Isso mantém os scripts testáveis e o conteúdo de qualidade.

## Decisões de projeto

### Uma skill por ciclo de vida, não uma só

Cada skill tem responsabilidade e ciclo de vida próprios: `concurso-prep` roda uma vez por edital (e de novo em retificações); `concurso-aprofunda` roda por matéria/livro, quantas vezes for preciso; `concurso-publica` roda a cada vez que se quer republicar o site; `concurso-notebooklm` roda sob demanda, quando se quer gerar a mídia. Separá-las evita uma skill monolítica e permite evoluir cada uma sem risco para as outras — e, no caso da quarta, isola uma dependência frágil das três que não a têm.

### O site é derivado, o vault é a fonte

A `concurso-publica` nunca escreve no vault: lê e gera `out/site/`. O progresso exibido vem dos checkboxes dos `.md` — o site é **só leitura**. Isso elimina o problema de duas fontes de verdade divergindo. Regenerar o site é sempre seguro e idempotente.

### Vários aprofundamentos por assunto

Um assunto pode ser aprofundado com fontes diferentes e em dois níveis. A identidade é `{nivel}--{fonte1}[+{fonte2}]` e cada aprofundamento vive na própria pasta, direto sob a pasta do assunto:

```
assuntos/emprego-do-acento-indicativo-de-crase/
├── padrao--pestana/
│   └── emprego-do-acento-indicativo-de-crase--padrao--pestana--SEDES_2026.md
└── detalhado--pestana/
```

O identificador carrega **só o que diferencia**: nível (profundidade), fonte (origem) e — no nome do arquivo — concurso (contexto). Um contador de fontes e um índice posicional existiram numa versão anterior e foram removidos: ambos eram deriváveis do resto, e nome de arquivo que não desempata é custo permanente sem retorno. Já o concurso foi acrescentado por um motivo empírico: 18 arquivos colidiam entre `SEDES_2026` e `BB_2027_PREVISTO`, que usam o mesmo livro para os mesmos assuntos.

A ordem dos componentes é deliberada: **nível primeiro** faz os aprofundamentos do mesmo assunto ordenarem juntos por profundidade na listagem do sistema de arquivos, que é como o usuário navega no Obsidian.

O slug da fonte é o sobrenome de um autor (livro) ou o identificador da norma (`lei-8742`, `res-cmn-4893`). Essa dualidade não é acidente: cerca de 40% do material do vault vem de legislação, que não tem autor — um padrão só com "sobrenome" não cobriria o caso real. Quando a derivação automática não consegue deduzir (obra com dois autores, arquivo sem autor no nome), o script **avisa e exige slug explícito** em vez de gravar um path ruim; é o mesmo princípio de "nunca fingir precisão" aplicado a nomes.

Os nomes de arquivo repetem o identificador porque o Obsidian resolve wikilinks por nome de arquivo, e dois `crase.md` seriam ambíguos. Os formatos anteriores (`aprofundamentos/{id}/` e arquivo direto na pasta do assunto) continuam sendo lidos: quem não migrar não pode ficar sem site.

A convenção é implementada uma única vez, em `skills/concurso-aprofunda/scripts/aprofundamento_id.py`. Como as skills são instaladas de forma independente, a `concurso-publica` não pode importá-la — tem uma **cópia sincronizada**, com teste de smoke nas duas pontas que falha se divergirem. Cópia com detector de drift foi preferida a um pacote compartilhado porque o instalador copia skills isoladas para `.claude/skills/` (do repositório; `~/.claude/skills/` só com `--global`), sem resolução de dependências.

#### Acrescentar uma fonte é renomear — e por que isso não é acidente

Como o id **é** o conjunto de fontes e o id **é** o path, não existe "adicionar fonte sem mexer no nome": `padrao--pestana` vira `padrao--pestana+rosenthal`. A alternativa seria omitir a fonte do nome quando há só uma — e foi exatamente isso que se recusou, porque então *toda* segunda fonte forçaria uma renomeação, em vez de só as ampliações deliberadas.

A renomeação é feita por `ampliar_aprofundamento.py`, em dois modos que diferem apenas em mover ou copiar: **ampliar** (o id antigo deixa de existir; o texto vira a semente da mescla) e **derivar** (os dois convivem). Modelar as duas operações como um script só, e não dois, veio de constatar que o trabalho mecânico é idêntico — o que muda é `shutil.move` × `shutil.copy2` e o que **não** viaja na cópia.

A cópia deliberadamente **não** leva `notebooklm_url`, o sidecar de estado nem os links dos recursos (`notebooklm_link_*`) — e nenhuma mídia: desde a `concurso-aprofunda` 0.19.0 nada é baixado, e `--copiar-midias` ficou sem efeito. O motivo é o inverso do que faz a herança existir no modo ampliar: duas pastas apontando para o mesmo notebook fariam a `concurso-notebooklm` subir a nota da variante para dentro do notebook do original — porque `garantir_fontes()` sobe fonte **pelo nome e só adiciona, nunca remove**. Essa mesma característica é a razão de o ampliar emitir pendência nomeada em vez de tentar consertar sozinho: remover fonte do notebook exigiria importar a dependência frágil (`notebooklm-py`), que por decisão de projeto mora só na skill irmã.

A ordem das fontes é **significativa e nunca canonicalizada**. Ordenar alfabeticamente parece limpeza, mas renomearia material que ninguém pediu para mexer — quatro pastas do vault já estão fora de ordem alfabética. A ordem codifica cronologia de composição: a fonte 1 é aquela de onde o texto foi escrito, as seguintes completam. Daí acrescentar **no fim** ser o padrão, e conjunto igual em outra ordem ser pendência em vez de escolha silenciosa.

#### Localização por fonte: chaves numeradas, não separador

Um aprofundamento combinado precisa de um ponteiro de página **por fonte**. A fonte 1 fica em `localizacao_livro` e as demais em `localizacao_2`, `localizacao_3`. Três decisões aqui:

- **Numeradas, e não uma chave só com separador**, porque os ponteiros reais do vault já contêm `;` dentro deles (`"pp. 5 a 7 (arts. 1º a 4º); art. 7º VI na p. 1"`) — um separador seria ambíguo por construção.
- **A fonte 1 não virou `localizacao_1`**, para a retrocompatibilidade ser passiva: 122 arquivos de fonte única continuam documentos válidos sem tocar em nada, e nenhum dos quatro consumidores precisou mudar para continuar correto.
- **Nada é obrigado a ser parseável.** Dos 122 valores, só 61 casam o molde `— págs. N–M`; o resto é prosa (`"slides 12 a 21"`). É texto humano com atribuição de fonte — quem quiser página tenta extrair e **degrada**, nunca exige o formato.

O `book_index.py` continua indexando **um livro por execução**: N fontes já são N execuções, e juntá-las num arquivo só criaria um quarto formato e um lugar novo onde "de qual livro é esta página" se perde. Por isso `--mapa` é repetível, pareado por posição com `--fontes` — e por isso, no modo em lote do ampliador, `--mapa` é o único caminho correto: o ponteiro é por assunto, e um `--localizacao` único gravaria a página certa de um assunto e errada de todos os outros.

### A arquitetura de informação do site

O site espelha a organização do vault: `{concurso}/{comum|cargo}/`, com as seções
numeradas e `materias/{materia}/{assunto}/`. O espelho é deliberado — é a estrutura
que o usuário já navega no Obsidian, e inventar outra obrigaria a manter duas
taxonomias na cabeça.

**Hub e trilha, não árvore.** Não há sidebar com árvore de pastas. Cada nível é uma
página que explica o que há embaixo, e a trilha no topo diz onde se está.
Reproduzir o explorador do Obsidian no navegador não acrescentaria nada: quem abre o
site vem consumir, não gerenciar.

**Dois registros visuais.** As pastas numeradas do vault existem para ordenar no
explorador de arquivos — `05-HISTORICO-CONCURSO` vem antes de `06-SINERGIA` porque alguém
escolheu os números. Espelhar essa numeração como *peso visual* faria "Sinergia"
competir com "Crase". Por isso o que se **estuda** ganha card com progresso, e o que
se **consulta** vira lista tipográfica, num registro mais quieto.

**Uma matéria, duas visões.** O mapa de matéria e o aprofundamento cobrem o mesmo
recorte por ângulos diferentes: o mapa é o plano do edital (tópicos e checklists), o
aprofundamento é o conteúdo (resumo, páginas do livro, flashcards). Ficam na mesma
página, em abas. Separá-los em duas seções obrigaria a saber em qual procurar.

**O tópico se abre por camadas, e a divisão não é estética.** Cada tópico do mapa
carrega cinco subseções — o literal do edital, os subtópicos derivados, o material
recomendado, as pegadinhas da banca e a meta — mais o que o autor do mapa tiver
escrito além disso. Publicá-las todas inline resolveria o problema errado: a maior
matéria do vault tem 24 tópicos, e cinco blocos densos em cada um viram um documento
em que nada se acha. Ficam sempre à vista o **literal do edital**, que é a autoridade
da página e ocupa uma linha, e o **checklist de subtópicos**, que é a superfície de
varredura; o resto vai para um `<details>` cujo resumo **conta o que há dentro**
(`⚠️ 7 pegadinhas · 📚 3 materiais`) — dobra muda obrigaria a abrir 24 tópicos para
descobrir onde está o que interessa. `<details>` nativo, e não acordeão em
JavaScript, porque abre sem JS, imprime e é o que faz o Ctrl+F do Chrome saltar para
dentro do tópico; o botão *Expandir tudo* existe porque o Firefox não faz isso na
busca da página.

**Nada escrito no tópico se perde em silêncio.** O parser reconhece cinco rótulos de
H3, mas o vault escreve mais: `Leis-chave`, `Conceitos-chave / fórmulas`,
`Referência legal` e blocos mnemônicos 🧠 somam 50 blocos dentro de tópicos
numerados. Antes eles não casavam nenhum padrão e eram descartados sem aviso —
justamente o conteúdo mais trabalhoso de escrever. Rótulo desconhecido passa a ser
publicado com o texto do vault **e avisado na geração**: publicar sem avisar
esconderia que o template e o vault divergiram; avisar sem publicar era o bug.

**Cada bloco é uma lista, não um dicionário.** Guardar as subseções num dict
chave→markdown era lossy por construção: um tópico com `### Subtópicos derivados —
TEORIA` e `— LEI 8.662/1993` tinha o primeiro sobrescrito pelo segundo. Eram 57
subtópicos em 5 tópicos, e o sintoma estava na página: uma lista com 1 item sob um
rodapé dizendo `0/22 itens do plano`. Vale como regra geral — **a lista exibida e o
contador têm de contar a mesma coisa**, e há teste que trava esse invariante em
todos os tópicos.

**O link fino tópico→assunto não é derivável, e por isso não é inventado.** Dos 203
tópicos dos 24 mapas do vault, cerca de 18% casam com o slug de um assunto. As
causas são legítimas: um tópico do edital pode explodir em vários assuntos (no SEDES,
"Domínio da estrutura morfossintática" cobre 7); nas matérias aprofundadas por
legislação o assunto **é** uma norma, então a relação é N:M e há tópico atendido por
assunto de *outra* matéria; e assuntos reaproveitados de outro concurso mantêm o slug
do edital de origem. O perigo não é a ausência de link — é o **falso negativo**: um
tópico sem link lido como "não tem aprofundamento" quando ele existe com outro nome
esconderia trabalho já feito. Aplica-se aqui a mesma regra de nunca fingir precisão
que rege a localização no livro: sem casamento exato, a página não afirma nada. Quem
quiser o link fino preenche um `mapa-aliases.json` opcional.

**O pacote NotebookLM é página por assunto, não por pacote.** Hoje são 158 pacotes no
vault para 121 assuntos: entre `padrao--X` e `detalhado--X` do mesmo assunto, só o
prompt de áudio diferia quando a decisão foi tomada — o resto era nome de arquivo. Uma
página por pacote daria ~95% de conteúdo repetido, então as versões viram abas. (Desde a
`concurso-aprofunda` 0.19.0 os seis prompts mudam com o nível; as abas ficaram, porque
fontes, roteiro e perguntas continuam os mesmos.) E é a única página do site cuja razão
de existir é uma **ação**: eram 158 roteiros prontos e um punhado de mídias geradas, ou
seja, o gargalo nunca foi ter o roteiro, é executá-lo. Daí o botão de copiar em cada
prompt — e, depois, a `concurso-notebooklm`, que ataca o mesmo gargalo por baixo.

**Índices do vault são derivados, não republicados.** `00-INDICE.md` e `99-Status.md`
existem para navegar no Obsidian; na web, a navegação do site **é** o índice, e o
progresso do status vira a barra do hub do escopo. Republicá-los criaria uma segunda
lista que envelhece — mas eles continuam sendo *lidos*, porque é deles que saem a
ordenação das matérias e os selos de questões e prioridade (só 1 dos 24 mapas traz
`estimativa_questoes` no frontmatter).

**Rotas antes de renderizar.** O build tem dois passos: primeiro decide onde cada
página vai morar e indexa os nomes de arquivo do vault, depois renderiza. A ordem é
imposta pelo resolvedor de wikilinks — para virar `href`, `[[crase]]` precisa da URL
de uma página que talvez ainda não tenha sido gerada. Com um passo só, o resolvedor
não conseguia ver além dos assuntos irmãos da mesma matéria, e todo wikilink que
atravessasse matéria ou apontasse para documento morria por construção. O índice tem
três classes de alvo, porque nem todo alvo é página: página, artefato embutido
(flashcards, que viram âncora do quiz) e arquivo copiado (anexo). Mídia do NotebookLM
**não** é alvo desde a `concurso-publica` 0.27.0: o site não a copia — o recurso é um
link para fora, guardado no pacote.

Cuidado que vale registrar: o índice de nomes resolve por *basename*, e nomes repetem
entre escopos (`lingua-portuguesa` existe no comum e em cada cargo do BB;
`cronograma-macro.md` existe em três cargos do SEDES). Ele serve para **wikilink**,
onde a ambiguidade é inerente ao formato. Link de **navegação** é sempre calculado da
rota da própria página — usar o índice fazia o hub do cargo apontar para a matéria do
comum e deixava a própria órfã.

### Deploy por sincronização de arquivos

O container Docker serve o site por **bind mount**, não por cópia para dentro da imagem. Atualizar é `rsync`: sem rebuild, sem restart, sem downtime. Servir estático é I/O, não CPU — por isso 0.5 CPU e 128 MB bastam com folga para uso doméstico.

O container responde **direto** em `concursos.casa:8099`, servindo na raiz — sem proxy reverso na frente. A configuração anterior (subpath `/concursos` atrás do proxy de outro host) foi abandonada por acrescentar uma peça sem benefício num ambiente de rede doméstica. O caminho antigo continua redirecionando, com `rewrite`, para preservar deep links.

Duas diretivas do nginx merecem registro porque não são óbvias: `absolute_redirect off` e `port_in_redirect off`. O container escuta na 80 e é publicado na 8099; sem elas o nginx monta o cabeçalho `Location` dos redirects com a porta **interna**, e todo link antigo cai numa porta que não existe do lado de fora.

Como o gerador sempre emitiu **links relativos**, mudar de subpath para raiz não exigiu nenhuma alteração no `site_builder.py` — o mesmo site funciona nos dois modos.

### Versões lado a lado, nunca sobrescrita

Quando um edital previsto vira oficial, ou um oficial é retificado, a estrutura antiga **fica onde está**, não é substituída **nem renomeada**: a versão nova nasce em pasta ao lado (`{ORGAO}_{ANO}`) e declara no `.meta.json` de quem veio (`versao`, `reconciliado_de`). `V1-PREVISTO` → `V2-OFICIAL` → `V3-RETIFICADO` são rótulos, e a versão viva é a que nenhuma irmã declara como antecessora (`versoes.py`). O motivo é preservar o trabalho do estudante — se o diff errar, nada se perdeu —, e `reconciliar.py` garante isso por construção: não escreve na pasta anterior e confere o hash da árvore dela. Renomear a pasta, como o desenho antigo fazia, quebrava tudo o que carrega o nome dela (links por caminho, `concurso:` das notas, nomes de arquivo do aprofundamento, tag dos baralhos, `nome_notebook`, radar). A migração de progresso é feita por arquivo de matéria, com aviso do que mudou. O aprofundamento vai para a nova por **cópia**, com o `transportar_aprofundamento.py` da `concurso-aprofunda`, que troca o concurso no conteúdo e o tópico de cada assunto pela tabela de equivalência da `concurso-planeja`; a anterior continua byte a byte.

### Modelo 2 (direitos autorais)

Três modelos foram considerados para o material extraído do livro:

1. ponteiros + resumo original;
2. **ponteiros + resumo original + trechos curtos citados** ← adotado;
3. extração integral do texto.

O modelo 3 foi descartado: reproduz a obra. O modelo 2 entrega o que ajuda de fato a estudar (onde ler, o que é essencial, o que a banca cobra) sem copiar o livro.

### NotebookLM manual, automação como camada opcional

Não existe API pública de consumidor do NotebookLM. A via da comunidade (`notebooklm-py`) usa endpoints internos não-documentados do Google e pode quebrar sem aviso. Por isso a `concurso-aprofunda` **gera o pacote de embarque** (fontes a subir, prompts prontos por gerável, roteiro de cliques) e o usuário executa — manualmente, sempre que quiser.

A automação **entrou**, na `concurso-notebooklm`, e entrou exatamente na forma prevista: skill **separada**, para a dependência não contaminar as outras três — nenhuma delas tem dependência Python obrigatória, e a `concurso-publica` não tem nenhuma; e camada **sobre** o modo manual, nunca em substituição. Sem a biblioteca instalada, a skill degrada e o pacote continua completo — a suíte dela passa sem a dependência, porque o `install.sh` roda os testes logo depois de copiar.

A divisão interna existe pelo mesmo motivo da fragilidade: **a lógica não toca a rede**. `pacote.py` (ler/escrever o pacote) e `plano.py` (o que gerar, o que já está feito, o endereço de cada recurso) são stdlib puro e testáveis sem conexão; a fronteira de rede é fina e injetável. Quando o Google mudar algo por baixo, quebra num arquivo só.

Desde a `concurso-notebooklm` 0.7.0 a automação **não baixa nada**: o recurso fica no notebook e ela grava no pacote o link dele, pela mesma tabela e pela mesma regra de endereço de quem registra à mão. E **não gera nada sem pedido explícito** — a cota é diária, e o comando sem argumentos é o que se digita para ver como está. Uma restrição descoberta ao ler a biblioteca moldou o escopo: o `generate mind-map` **não recebe o prompt do pacote como os outros recursos** (não tem argumento, só `--instructions`, e só num dos dois tipos de mapa), é síncrono e muda de tipo padrão na versão seguinte. Por isso o mapa mental ficou **fora** da geração automática, e pedi-lo é recusado **com a razão**, não ignorado — mas o mapa feito à mão é achado pela conferência do notebook, que registra o link.

### Localização no livro: TOC primeiro, densidade como rede

O `book_index.py` tenta casar os assuntos com o **sumário** do livro (preciso quando existe). Sem sumário utilizável, cai para **densidade de termos** por página. Ambos retornam um score, e baixa confiança vira pendência explícita — a skill nunca inventa uma página.

### O radar corre ao lado, e só informa

A `concurso-radar` não entra no diagrama do fluxo porque não é etapa: nenhuma skill **age** sobre o que ela escreve — a `concurso-publica` só o exibe, na seção Radar —, e ela não consome a saída de nenhuma além de saber que a pasta do concurso existe. Três decisões a moldam.

**Coletor sem IA, agente só com novidade.** Consultar as fontes todo dia é trabalho determinístico; decidir se uma manchete é edital publicado ou previsão de cursinho é julgamento. Separar os dois faz o dia normal — sem novidade — custar zero: o `radar_coletar.py` consulta, casa termos, descarta o já visto e, com o lote vazio, o job termina sem chamar o agente. É a mesma divisão script × agente das outras skills, com uma consequência a mais: o custo acompanha a quantidade de notícia, não a de dias.

**Uma única porta de escrita.** O agente entrega um JSON com o julgamento (classe, relevância, confirmado ou não em fonte oficial, resumo) e quem escreve no vault é o `radar_gravar.py` — que recusa classe fora da lista, pega título e endereço do que o coletor guardou (endereço retranscrito por modelo é link quebrado) e nunca sobrescreve nota nem linha. Um item só deixa de ser *pendente* depois que a nota e a linha estão no disco: job interrompido repete trabalho, não perde notícia. A exceção nomeada é o `radar_transportar.py`: quando o concurso é reconciliado e a versão oficial nasce em pasta ao lado, é ele que leva notas, linha do tempo, estado e configuração para lá, por cópia com troca do identificador — sem agente, sem escrever na pasta anterior. Até esse transporte o radar segue rodando na anterior; depois dele, só na nova (o job pula o concurso substituído).

**Só informa.** Edital publicado vira um item `edital` com a ação sugerida ("rodar a concurso-prep com --reconciliar"), e para aí. A reconciliação reescreve o plano de estudo de alguém e depende de conferir o edital de verdade; disparada por uma manchete, seria a skill fingindo precisão em escala. Pelo mesmo motivo, o que a imprensa antecipa é `rumor`, com `confirmado_em_fonte_oficial: false`, por mais confiável que o veículo pareça — e o gravador recusa a combinação contrária.

A execução sem interação usa o runner headless do vault em vez de chamar o agente direto: é ele que sincroniza o vault antes e depois, aplica o perfil de permissões e o teto de custo, e registra no Log do Dia. Como o runner recebe o texto desse registro **antes** de o agente rodar, o evento crítico — que só se conhece depois — vai ao Log do Dia numa segunda chamada, sem IA, com a linha montada a partir do resultado do gravador. Instalação em [`deploy/radar/README.md`](../deploy/radar/README.md).

### O estudo é por pessoa

Até a `concurso-planeja` o vault tinha um cronograma por cargo e caixas de marcar nas notas de conteúdo — e caixa de marcar é de uma pessoa só. Quando duas pessoas passaram a estudar o mesmo cargo do BB, com rotinas que mudam a cada semana, nenhum dos dois servia: não havia como dizer quem tinha feito o quê (havia 5 caixas marcadas de 1.357), nem como planejar para quem tem 6 horas nesta semana e 15 na próxima. Três decisões a moldam.

**Uma pasta por pessoa, e uma inscrição por cargo.** `_PESSOAS/{PESSOA}/` guarda o que é da pessoa em qualquer concurso — o perfil (rotina, tempo, como estuda), os check-ins, os planos e o painel —, e `{CARGO}/10-ESTUDO/{PESSOA}/` é a inscrição dela naquele cargo: o nível nas matérias, a banca, a meta e os simulados. O progresso dela são as caixas **dos planos dela**. Até a planeja 0.9.x tudo morava no cargo; a pessoa que estuda dois concursos teria duas rotinas e dois planos gastando as mesmas horas, e por isso a pasta saiu do cargo (ADR de 08/12/2026), primeiro passo do plano que reparte o tempo entre concursos. As notas de conteúdo continuam de todos e nenhuma caixa delas é lida pelo planejador; a `concurso-publica` conhece a pasta e não a publica, nem a soma à barra do cargo. O nome real da pessoa fica só no vault — a pasta usa um apelido.

**O questionário é contrato.** As perguntas moram num lugar só (`CAMPOS`, no `perfil.py`), e dele saem a nota do vault (uma resposta por linha `campo:: valor`), o texto para mandar por mensagem e o roteiro que o agente usa para transcrever a resposta que voltou. A nota guarda o que a pessoa escreveu; normalizar é da leitura, e o que não casa com as opções é pendência — nunca chute.

**O plano é do script, o texto é do agente.** O cronograma da `concurso-prep` é prosa escrita pelo modelo, com uma rotina suposta. O planejador (`planejar.py`) faz a aritmética — peso de cada matéria (a matriz da prova do cargo, que a `concurso-prep` grava no `.meta.json`), domínio da pessoa, tempo declarado no check-in para cada dia, revisões, simulados — e a mesma entrada dá o mesmo plano. É um **ciclo**, não uma grade: a próxima sessão vai para a matéria mais atrasada em relação à sua fatia, contando o que foi feito, e o que não foi feito volta de onde parou. Ao agente fica o texto: transcrever as respostas, o recado do período (`--orientacoes`, curto e sem caixa de marcar) e os temas prováveis de discursiva — escolhidos por ele, validados pelo `temas.py`, que recusa tema sem base com fonte no concurso.

### O banco de questões sai do PDF pela geometria

O plano de estudo marcava simulado, mas o simulado era a prova anterior inteira em PDF: sem saber de que tópico é cada questão, o erro não diz o que estudar. A `concurso-simula` tira as questões do PDF e as liga ao mapa. Duas decisões a moldam.

**O caderno é lido pela posição, não pelo texto.** A prova da Cesgranrio tem duas colunas, texto-base que atravessa a página, parágrafo numerado com o mesmo número em negrito da questão e alternativa que pula de coluna. O texto do `pdftotext` perde essa geometria — recortar "até a próxima marca" errou 39 das 70 questões da prova A do BB —, então o leitor usa o XML posicional do `pdftohtml` (o mesmo pacote) e lê por faixas e colunas. O que ele não garante (figura, tabela, fórmula achatada) vai para conferência com a página, em vez de entrar no banco como se estivesse inteiro.

**O que outra skill já sabe ler não se relê.** A capa, o par prova × gabarito e a tabela do caderno vêm da `concurso-afere`, que já os lia para aferir; o mapa da matéria e o id de cada tópico, do `conteudo.py` da `concurso-planeja`, que é o mesmo id do aprofundamento. A `concurso-simula` importa esses módulos em vez de copiá-los, e por isso exige as duas instaladas ao lado. O custo apareceu no primeiro uso: o banco leu o gabarito inteiro de uma vez, coisa que a aferição nunca fazia, e expôs que a tabela do caderno 4 engolia a do 5 — corrigido na afere 0.7.0, com um teste lá.

**O simulado é de uma pessoa e nunca repete o que ela viu.** O montador tira da matriz do cargo quantas questões de cada matéria, usa só as provas de treino e exclui tudo o que a pessoa já viu — os simulados dela, nesta versão do concurso e nas anteriores, e as provas que ela fez inteiras pelo plano. Por isso o banco é finito por pessoa: o treino do Agente Comercial dá três simulados completos, e o quarto é recusado em vez de repetir. A questão que o leitor não garante entra como o recorte da página original (poppler, sem PIL), porque o texto dela saiu incompleto; e o gabarito fica no banco, nunca na pasta da pessoa, que ela abre inteira no Obsidian. A correção usa a regra (penalidade e mínimos) do `.meta.json`, gravada por cargo pela `concurso-prep` a partir dos critérios do edital, e recusa sem ela: a mesma folha do ensaio vale 83 pontos pela regra da Cesgranrio e 70 se o erro anulasse um acerto. A resposta que a pessoa não deu com clareza e a causa de cada erro são dela — o corretor não escolhe nenhuma das duas.

## Fluxo de dados entre as skills

A `concurso-prep` grava duas coisas que as etapas seguintes consomem, e **cada consumidor lê a sua**:

- **`.meta.json`** na raiz da pasta do concurso, com o conteúdo programático integral e o `edital_hash`. Quem o lê é a própria `concurso-prep` (motor de diff da reconciliação), a `concurso-afere` (banca e `modo: previsto`) e a `concurso-publica` (bloco `meta` do modelo).
- **os mapas de matéria** em `03-MAPAS-MATERIAS/` e `03-MAPAS-COMUNS/`, um `.md` por matéria com frontmatter (`materia`, `materia_id`, `cargos`) e um H2 por tópico do edital. É **daqui** que a `concurso-aprofunda` tira o que procurar no livro — via `achar_mapa()` e `assuntos_do_topico.py` —, e nenhum dos seus 17 scripts abre o `.meta.json`.

A distinção não é detalhe de implementação: quem for consertar vínculo de material legado precisa saber que o `topico_id` do aprofundamento aponta para um tópico do MAPA, não para uma entrada do `.meta.json`. O contrato completo, campo a campo, está em [CONTRATO-DE-DADOS.md](CONTRATO-DE-DADOS.md).

O `reuse_finder.py` varre o vault inteiro procurando `(livro, assunto)` já aprofundados em **outros** concursos, para reaproveitar em vez de refazer.

A `concurso-radar` fica fora dessa cadeia: escreve só em `_COMUM/09-RADAR/`, que a `concurso-publica` exibe como a seção Radar (linha do tempo e itens, só leitura — a configuração e o estado não saem do vault) e nenhuma outra skill lê, e do restante da pasta lê, no máximo, o `.meta.json` ao montar a configuração.

A `concurso-planeja` também fica fora dela: lê o `.meta.json` (as matérias de cada cargo, a banca, a duração e a data da prova e se há discursiva), as faixas de fase do `config.yml` da concurso-prep e as tags das notas do cargo, e escreve em `{CARGO}/10-ESTUDO/` e, no cargo, na nota de temas da discursiva (`07-DISCURSIVA/temas-provaveis.md`, que o site publica). Quem lê o que ela escreve é ela mesma — e a `concurso-prep`, que no relatório da reconciliação lista as pessoas com perfil na versão anterior. Ela lê também os simulados da pessoa que a `concurso-simula` grava (o montado e não corrigido vira o simulado do plano; o resultado e as causas anotadas vão para o painel) e o `uso` das provas do banco — **pelo arquivo, sem importar código da simula**. A seta de import só vai num sentido: a simula importa o `conteudo.py` da planeja; se a planeja importasse a simula, as duas passariam a depender uma da outra e a planeja deixaria de funcionar sozinha, que é como ela funciona sem banco de questões (o simulado cai para a prova anterior em PDF).

A `concurso-simula` lê as provas anteriores e os gabaritos (pela `concurso-afere`), a matriz da prova no `.meta.json` e os mapas (pela `concurso-planeja`), e escreve em `_COMUM/11-BANCO-QUESTOES/` e, para cada pessoa, em `{CARGO}/10-ESTUDO/{PESSOA}/simulados/` (lendo os planos dela, para saber que prova ela já fez). O site conhece as duas pastas e não as publica; a `concurso-prep` lista o banco no relatório da reconciliação.

O que há em cada pasta de um concurso, quem escreve e o que vai para o site está numa tabela só: [Árvore de um concurso](CONTRATO-DE-DADOS.md#árvore-de-um-concurso).

## Dependências e degradação

Todas as dependências Python são opcionais e o comportamento degrada com aviso, nunca com falha total:

| Ausente | Efeito |
|---|---|
| `reportlab` / `weasyprint` | leis saem só em `.md` (sem PDF) |
| `pyyaml` | apenas `.meta.yml` legado indisponível; `.meta.json` é o padrão |
| `python-docx` | editais `.docx` não são processados (PDF e MD seguem) |
| `tesseract` | PDFs escaneados viram pendência em vez de serem lidos |
| `notebooklm-py` | a `concurso-notebooklm` degrada: a camada de contrato (ler o pacote, planejar, mostrar a situação de cada recurso) continua, só a execução some. O pacote manual segue completo, e a suíte dela passa sem a biblioteca — o `install.sh` roda os testes logo depois de copiar |
| `pdftotext` | bloqueia leitura de PDF (é o único praticamente obrigatório) |

A `notebooklm-py` é caso à parte por ser a única **não-oficial**: roda sobre endpoints
internos do Google e quebra sem aviso, o que é justamente o motivo de viver numa skill
só. O `requirements.txt` dela pina a faixa `0.8.x` a partir da 0.8.7, verificada em campo; a 0.3.x grava
a credencial em outro caminho e ter as duas instaladas produz um `Auth not found` que
parece erro de login.

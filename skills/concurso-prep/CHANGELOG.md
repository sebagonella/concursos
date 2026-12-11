# Changelog

Todas as mudanças notáveis da skill `concurso-prep` são documentadas aqui.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/)
e o projeto adota [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.22.3] - 2026-12-11

### Corrigido
- **Nada mandava baixar o gabarito de depois dos recursos** (`SKILL.md` e os agentes
  `sinergia-finder` e `historico-researcher`). No BB, três das quatro provas de 2023 ficaram
  com o gabarito do dia da prova, e quatro questões anuladas pela banca seguiam com resposta.
  Os agentes passam a procurar o definitivo na página do concurso; se só houver o preliminar,
  a nota diz. Nenhum script mudou.

## [1.22.2] - 2026-12-08

### Alterado
- A reconciliação lista as pessoas pela inscrição no cargo (`perfil-do-cargo.md`, da
  `concurso-planeja` 0.10.0, ou o `perfil.md` do formato antigo) e o comando de cada uma
  copia o perfil do cargo; o relatório diz que a pasta da pessoa, em `_PESSOAS/`, não muda.

## [1.22.1] - 2026-12-08

### Corrigido
- `reconciliar.py` listava o aprofundamento como pendência **sem ferramenta**
  (`comando: null`, "ainda não há script de transporte"). Desde a `concurso-aprofunda`
  0.22.0 há: a pendência traz o `continuidade.py` (concurso-planeja) de cada cargo e o
  `transportar_aprofundamento.py`, e some quando cada aprofundamento da anterior já
  existe na pasta nova. O texto do `00-DIFF` acompanha. Reproduzido em teste no código
  antigo.

## [1.22.0] - 2026-12-07

### Adicionado
- **`correcao_prova.py`: a regra de correção da objetiva, por cargo, como contrato.** O
  corretor de simulado da `concurso-simula` precisa da nota com a penalidade da banca e de
  saber se a pessoa passaria; o `.meta.json` só tinha a regra em prosa
  (`criterios_eliminacao`: "Aproveitamento inferior a 50% …", "Nota 0 (zero) em qualquer
  uma das disciplinas"). O agente lê a prosa e escreve a regra num JSON; o script a confere
  contra a matriz do cargo (bloco e matéria têm de existir nela; percentual de 0 a 100;
  penalidade de 0 a 1; um, e só um, de `percentual` ou `maior_que_pontos` por mínimo) e
  grava em `estrutura_prova_por_cargo[CARGO].correcao`. Sem `--de`, mostra a matriz, os
  critérios do edital e a regra gravada. Regra que não fecha com a matriz de um cargo não é
  gravada em nenhum; regra diferente da gravada é `CONFLITO` (`--forcar` troca, com backup).
- A regra mora **ao lado** de `objetiva`, não dentro: o `matriz_prova.py` reescreve o bloco
  `objetiva` inteiro, e a regra sumiria na primeira regravação da matriz (há teste). O diff
  de editais não a vê.

## [1.21.0] - 2026-12-07

### Adicionado
- **O relatório da reconciliação lista o banco de questões.** O banco
  (`_COMUM/11-BANCO-QUESTOES/`, da `concurso-simula`) fica na pasta anterior; as provas
  anteriores já são copiadas para a nova, mas o banco não, e o vínculo de cada questão a um
  tópico é do mapa da prevista — o id muda quando o título do tópico muda no edital
  oficial. `pendencias_de_outras_skills` ganha a da `concurso-simula`: um comando de
  `extrair_banco.py` por prova, com o uso que ela tinha no banco anterior, e a pendência sai
  prova a prova quando o banco dela já existe na nova.

### Testes
- Um novo (134 na suíte principal): duas provas, dois comandos com o uso de cada uma, e a
  pendência diminui quando uma delas é levada.

## [1.20.0] - 2026-12-06

### Adicionado
- **`matriz_prova.py`: a matriz da prova por cargo, como contrato.** Quantas questões,
  quanto vale cada uma e em que bloco está cada matéria, para UM cargo, gravado em
  `estrutura_prova_por_cargo[CARGO].objetiva` — o campo que já guardava a discursiva e os
  títulos de cada cargo (o diff só lê esses dois; teste confere que a chave nova não vira
  mudança). O planejador da `concurso-planeja` e o corretor de simulado precisam do peso
  de cada matéria para um cargo, e até aqui isso era prosa espalhada em três formas:
  no BB, `materias[].questoes` traz os números do Agente de Tecnologia
  (Conhecimentos Bancários = 5; o Comercial tem 10), `cargos_gerados[].especificos` traz
  os específicos de cada cargo e os blocos da objetiva trazem o valor por questão.
  Precedência fixa — `cargos_gerados`, blocos, `materias[]` (com aviso quando a matéria
  é dividida entre cargos) —, com a fonte de cada número no JSON. Simulação por padrão;
  `--aplicar` com backup do `.meta.json` fora do vault; `IGUAL` na segunda passada;
  matriz gravada diferente é `CONFLITO` (`--forcar` troca).
- Passo 10.4b no `SKILL.md` e lembrete no CASO A da reconciliação.

### Medido
- BB: Agente Comercial 70 questões / 100 pontos e Agente de Tecnologia 70 / 100, os
  dois fechando com o total da prova. SEDES: só o Agente Social fecha (60 / 100, pelo
  peso do grupo); Cuidador e Assistente somam 46 e 33 das 60 questões — as matérias
  específicas deles não estão no `.meta.json` — e ficam `INCOMPLETO`, sem gravar. ANPD
  prevista (versão leve): `INCOMPLETO`, como deve ser. É por esses dois cargos do
  SEDES que soma divergente é pendência, e não aviso: como aviso, a matriz deles seria
  gravada com cara de completa.

## [1.19.2] - 2026-12-06

### Corrigido
- **O relatório da reconciliação não via o estudo por pessoa.** A `concurso-planeja`
  (0.1.0) guarda o perfil de cada pessoa em `{CARGO}/10-ESTUDO/{PESSOA}/`, e no dia do
  edital esse perfil ficava na prevista sem uma linha no relatório. `camada_de_estudo`
  passa a contar as pessoas, e `pendencias_de_outras_skills` traz um comando por pessoa
  (`iniciar_pessoa.py --copiar-respostas-de`), que deixa de aparecer quando o perfil já
  existe na pasta nova. Reproduzido em teste no código antigo.

## [1.19.1] - 2026-12-06

### Corrigido
- `reconciliar.py` listava o radar como pendência **sem ferramenta** (`comando: null`,
  "ainda não há script de transporte"). Desde a `concurso-radar` 0.2.0 há: a pendência
  passa a trazer o comando do `radar_transportar.py` com as duas pastas, e some quando a
  pasta nova já tem `radar.json`. O texto do `00-DIFF` acompanha.

## [1.19.0] - 2026-12-06

### Alterado
- **A reconciliação não renomeia mais pasta.** O desenho antigo renomeava
  `{ORGAO}_{ANO}_PREVISTO` para `…_V1-PREVISTO` e gerava `…_V2-OFICIAL`. O nome da
  pasta está dentro do conteúdo — no BB, em 168 nomes de arquivo, 112 `concurso:`, 56
  `nome_notebook`, 56 baralhos (tag `flashcards/<concurso>/`) e 36 links por caminho,
  fora o radar —, e renomear quebrava tudo de uma vez. Agora a oficial nasce ao lado,
  como `{ORGAO}_{ANO}`, a prevista fica onde está, e `V1-PREVISTO`/`V2-OFICIAL` são
  rótulos no `.meta.json` (`versao`, `reconciliado_de`). Nunca chegou a haver
  reconciliação real: nenhuma pasta do vault precisa migrar.
- `diff-reconciliacao.md.tpl` vira a moldura do `00-DIFF`; quem preenche é o script.
  O template antigo fixava `_V1-PREVISTO`/`_V2-OFICIAL` nos links e não tinha lugar
  para confiança, cargos nem estimativas.
- `config.yml`: saem `sufixo_v1`/`sufixo_v2` (nenhum script lia).

### Adicionado
- **`versoes.py`**: a cadeia de versões lida do `.meta.json` — `rotulo`,
  `antecessora`, `sucessoras`, `viva`, `cadeia`, `propor_nome`. Bifurcação e ciclo são
  erro nomeado.
- **`reconciliar.py`**: com `--edital-parsed`, diagnóstico antes de gerar a pasta
  (nome proposto, o que se confirmou, mapa de cargos, `materia_id` reaproveitados, o
  estudo que existe e de quem é). Com `--nova`, copia o que é do concurso, grava os
  campos de versão e rende o `00-DIFF-PREVISTO-VS-OFICIAL.md`. Simulação por padrão;
  não escreve na pasta anterior (guarda no código + hash da árvore antes e depois);
  backup fora do vault só do que altera; segunda passada sem mudança; o miolo do
  `00-DIFF` é refeito e o que o usuário escreveu fora das marcas é preservado; saída
  0/1/2. Retificação (CASO B) é recusada: segue em prosa.
- Validador, check `versoes`: `reconciliado_de` que aponta para pasta inexistente,
  prevista que declara antecessora, falta de `versao` ou de `00-DIFF`, cadeia que
  bifurca; pasta substituída sai como INFO com o nome da viva.

### Medido
Ensaio fora do vault, ANPD prevista contra o edital da ANVISA 2024 como oficial
fictício: 13 operações (11 cópias, meta, diff), anterior idêntica por hash, segunda
passada com 13 `JA-OK`; no diagnóstico, 2 `materia_id` reaproveitados e 45 novos, 1
cargo previsto para 4, total de questões confirmado (120).

## [1.18.0] - 2026-12-06

### Corrigido
- **Link por caminho morto passava.** `[[SEDES_2026_V1-PREVISTO/00-INDICE]]` era
  resolvido pelo nome do arquivo: como existe ALGUM `00-INDICE`, o link "resolvia" e
  a pasta do caminho nem era olhada. Agora, caminho que passa por uma pasta de
  concurso tem de existir como caminho. Nos três concursos do vault: nenhum achado
  novo (não há link assim quebrado hoje); o defeito apareceria na primeira pasta
  renomeada.
- **Rodar o validador no vault escrevia no vault sem dizer.** O log em
  `.logs/<concurso>/` continua, mas o JSON passa a trazer `log` (o arquivo gravado,
  ou `null`) e `--sem-log` desliga a escrita.
- **A versão leve do concurso inaugural dava 10 problemas, 9 deles "falta mapa"**, numa
  árvore que nasce sem mapas por decisão (medido na ANPD_2027_PREVISTO). O que
  `gerado_sem` declara deixa de ser cobrado e vira INFO; sobra 1, o `06-SINERGIA`, que
  a declaração de lá não cobre.

### Adicionado
- **`gerado_sem` é conferido, não só obedecido** (`versao_leve`): declarou "sem
  mapas" e há mapa = declaração vencida, e a cobertura volta a valer; rótulo
  desconhecido não dispensa nada e é dito. Rótulos: `mapas de matéria`, `cronograma`,
  `análise de banca`, `pasta do cargo`, `sinergia`.
- **Base composta conferida**: matéria sem `confianca`, certa sem `fonte_certa`,
  provável sem `referencias`, e `base-composta.json` diferente do
  `base_composta_sha256` registrado no `.meta.json`.
- **Identidade** (`identidade`): arquivo `…--<OUTRO_CONCURSO>.md`, `concurso:`,
  `nome_notebook` e tag `flashcards/<concurso>/` de outro concurso; `pasta` do
  `.meta.json` diferente da pasta; `radar.json` e estado do radar de outro concurso.
  Nos três concursos do vault: zero achado.
- `--base <validação anterior>.json`: `base.novos`, `base.total_novos` e
  `base.resolvidos`; com ela a saída é 0 quando não há problema novo.

## [1.17.0] - 2026-12-06

### Corrigido
- **O diff da reconciliação mandava descartar todo o previsto quando o cargo mudava
  de nome.** `diff_editais.py` só casava cargo de MESMO nome. O previsto de concurso
  inaugural nasce com cargo provisório (`ESPECIALISTA`) e o edital traz
  `ESPECIALISTA-AREA-1..4`. Medido no vault, com o previsto da ANPD (8 matérias, 74
  tópicos) contra o edital da ANVISA 2024: **0 mantidos, 74 removidos, 973 novos** e
  "CARGO REMOVIDO: ESPECIALISTA". Agora, com UM cargo previsto sem par no edital, ele
  é comparado com todos os cargos do edital e `mapa_cargos.origem` diz `automatico`
  (mesmo ensaio: 36 mantidos e 11 alterados dos 74). Nos outros casos, `--mapa-cargos
  V1=V2[,V2b]` (`V1=*` para todos); mapa que não fecha com os metas é erro (saída 2).
- Com um cargo previsto comparado a N do edital, a soma em `resumo` conta cada tópico
  N vezes: o JSON leva `resumo.cargos_alternativos` e o texto não imprime a soma.

### Adicionado
- **O previsto conferido matéria a matéria** (seção `previsto`, só quando a V1 é
  prevista): cada matéria prevista casa com a do edital por `materia_id`, por
  equivalência declarada ou por nome idêntico — nunca por semelhança. Sai por nível
  de confiança ("certas: 1 de 3 confirmadas"), com os cargos em que a matéria caiu e
  cada tópico contado uma vez: mantido, alterado, **movido** (está em outra matéria
  do edital; não é para parar de estudar) ou não confirmado. Tópico de uma palavra só
  ("3.2.1 Conceito.") nunca é dado como movido.
- `materias_novas` (matérias do edital que não estavam previstas, com os cargos) e
  `candidatas_a_equivalencia` (pares suspeitos; quem decide é quem lê).
- `--equivalencias <json>`, no formato do `compor_base.py`. Com a V1 dada como pasta,
  o `01-EDITAL/equivalencias.json` da base composta é usado sozinho — só quando há
  exatamente um — e o resultado diz qual arquivo leu.
- **Estimativas conferidas** (`previsto.estimativas`): total de questões e discursiva
  de `estrutura_prova.estimada`, e as datas de `datas_previstas`, cada uma como
  confirmada, não confirmada (com a diferença em dias) ou sem par no edital parseado.
  No diff estrutural, a divergência de um campo estimado leva `estimativa: true`.

### Alterado
- O limiar e a conta do "par suspeito de equivalência" saem do `compor_base.py` e
  passam a morar em `diff_editais.par_suspeito`, usado pelos dois. Sem mudança de
  resultado: a base composta da ANPD regerada é idêntica à gravada.
- `compor_base.py`: o comentário de `LIMIAR_TEMA` dizia "o mesmo do diff"; não é (0,75
  contra 0,72). O valor fica; o comentário passa a dizer a verdade.

## [1.16.1] - 2026-12-05

### Corrigido
- **`fetch_pdf.py` gravava página de erro como `.pdf`.** A validação do cabeçalho
  `%PDF-` só rodava com `--require-pdf`; sem a flag, o "arquivo não encontrado" em
  HTML que o site da banca devolve com status 200 era salvo como `edital-2019.pdf`,
  com saída 0 e "OK: salvo". A validação passa a ser feita **sempre** e **antes** de
  tocar no disco (`--require-pdf` segue aceita, sem efeito).
- **Download ruim apagava o arquivo bom.** A resposta era escrita direto no destino
  e, não sendo PDF, o destino era apagado — junto com o PDF válido que estava lá.
  Agora o destino só muda quando há um PDF de verdade para pôr no lugar (gravação
  atômica, via `.parcial`).
- **Preservar trabalho do usuário**: PDF diferente já existente não é sobrescrito
  (saída 6); `--forcar` substitui com backup no primeiro nome livre (`X.pdf.bak`,
  `X.pdf.2.bak`…). Mesmo arquivo é no-op. O `.pdf` com HTML dentro, deixado pela
  versão antiga, é substituído sem `--forcar` — e vai para o backup mesmo assim.
- Erro HTTP definitivo (400, 401, 403, 404, 410) não é mais repetido 3 vezes com
  espera; `IncompleteRead` e conexão cortada deixam de subir como traceback.

### Alterado
- O stdout é uma linha JSON (`gravado`, `inalterado`, `preservado`, `backup`,
  `substituiu_invalido`, `bytes`, `content_type`, `aviso`). PDF sem `%%EOF` no fim
  sai com `aviso` de possível truncamento — aviso, não recusa.
- `historico-researcher` e `sinergia-finder` passam a baixar editais e provas pelo
  `fetch_pdf.py` (antes não nomeavam ferramenta, e o `curl` direto tem o mesmo
  defeito da página de erro). `material-collector` idem para norma servida em PDF.
- 7 testes (`test_fetch_pdf_*`); 6 falham no código antigo.

## [1.16.0] - 2026-12-05

### Adicionado
- **Concurso inaugural: `--modo previsto --base composta`.** O modo previsto exigia
  o edital anterior do mesmo concurso como proxy — e o primeiro concurso de um órgão
  não tem um (caso real: a ANPD, com banca contratada e 50 vagas autorizadas, só tinha
  no histórico um processo seletivo simplificado). A base passa a poder ser
  **composta**: documentos oficiais do próprio concurso e a lei da carreira dão o que
  é **certo**; editais de referência (mesma banca, órgãos análogos) dão o que é
  **provável**, por frequência; o resto é **especulativo** e fica fora do plano de
  estudo.
- **`compor_base.py`**: a parte que é conta. Agrupa matérias e tópicos entre as
  referências (com a mesma medida de "mesmo tema" do `diff_editais.py`), conta em
  quantas referências distintas cada um aparece e classifica. Não funde disciplina de
  nome parecido por conta própria — lista os pares em `candidatas_a_equivalencia` e
  espera o `--equivalencias` do agente. A saída **cumpre o contrato da Etapa 2**
  (passa no `validate_parsed.py`), então o resto do fluxo roda sem saber que a base é
  composta; `materias[].topicos` leva só certo + provável, que é o que o diff
  comparará com o edital oficial. Estrutura da prova sai marcada `estimada: true`.
  Exige ≥ 2 referências, avisa referência de outra banca, e `--out` não sobrescreve
  base ajustada à mão sem `--forcar` (que faz `.bak`).
- Três regras saíram do **primeiro ensaio com editais reais** (ANVISA e ANA 2024,
  ANAC e ANTT 2023, para a ANPD), que a versão só-fixture não pegava:
  - **Uma referência só nunca é "provável".** Com 2 editais e limiar 0,5, a fração
    sozinha pôs 65 matérias no plano, entre elas Farmacologia e Hidrologia.
  - **Matéria que só aparece como específica de um cargo não é provável**: fica
    fora do plano com `depende_de_especialidade: true`. Microeconomia está em 3 dos
    4 editais — sempre no cargo de Economia.
  - **Candidata a equivalência só entre editais diferentes, por palavra inteira**
    (nome ou conteúdo). A comparação letra a letra propunha "Hidrologia ~
    Toxicologia" e "Língua Portuguesa ~ Língua Inglesa" (29 pares com 2 editais;
    17 com 4, depois da correção).
  - O mesmo nome de banca escrito de dois jeitos (`Cebraspe` × `Cebraspe (Centro
    Brasileiro de…)`) deixou de ser avisado como "outra banca".
  - **Matéria certa fica com o nome e a redação do documento oficial.** Fundida por
    equivalência com a disciplina da ANVISA onde a LGPD é cobrada, "Proteção de dados
    pessoais" saía chamada "Transparência e Confidencialidade". E a equivalência
    passou a usar o nome de quem dá o id ao grupo, não o mais frequente.
- Template `dossie-base-composta.md.tpl` (o que se sabe, com fonte e data; os três
  níveis; o que **não** se sabe; o gatilho da reconciliação).
- 17 testes (`test_base_composta_*`, o fixture conferido contra o schema).

### Sem mudança
- Reconciliação: quando o edital sair, é o `--reconciliar` de sempre (CASO A).

## [1.15.0] - 2026-12-05

### Corrigido
- **`fetch_lei.py` gravava redação revogada como vigente.** O Planalto mantém o
  texto antigo na página, riscado (`<strike>`, `<s>`, `<del>` ou
  `style="text-decoration:line-through"`), e o extrator não olhava para nenhum dos
  quatro. Medido nas normas do `BB_2027_PREVISTO`: a LGPD trazia o **Art. 55-A seis
  vezes** (cinco revogadas — "Autoridade", "órgão da Presidência") e 26 cabeças de
  artigo repetidas; a Lei 9.613 tinha 12; a 12.846, 10. Rebaixadas com esta versão:
  **0 repetidas nas três**, com 152, 93 e 46 parágrafos revogados omitidos. O riscado
  agora sai do texto e a contagem vai para o frontmatter
  (`trechos_revogados_omitidos`) e para o cabeçalho — omitir sem contar seria trocar
  um silêncio por outro. Dispositivo revogado com a nota fora do risco mantém o
  rótulo (`Art. 13. (Revogado pela Lei nº 13.974, de 2020)`); rótulo que sobra sem
  texto (`Art. 16.`) some.
- **Página inteira saía com 0 caracteres.** `meta` e `link` estavam em `_SKIP`, mas
  são elementos vazios: sem tag de fechamento, o contador de "pulando" nunca voltava
  a zero. A Lei 9.613 (que abre com `<meta>` fora do `<head>`) dava
  `ERRO: so 0 chars` — registrado como "contornado" em 15/07 e ainda no código.
- **Quebra de linha do fonte HTML virava parágrafo.** O artigo era cortado no meio
  da frase e deixava de casar com `ART_RE`: o Estatuto da PcD saía com 10 artigos
  realçados de 131, o CDC com 9 de 130. Espaço em branco dentro de texto HTML é
  espaço.
- **Fonte em PDF virava `.md` de lixo.** As circulares do Bacen são servidas em PDF;
  os bytes eram decodificados como texto e gravados (230 mil caracteres, exit 0).
  Agora é exit `7`, nada gravado, com a indicação de usar `fetch_pdf.py`.
- **Rebaixar a lei apagava as anotações do `.md`.** Sem conferência, sem backup,
  exit 0. Agora: igual ao que seria gravado → `inalterados`; diferente → preservado e
  exit `6`; `--forcar` grava depois de copiar o atual para `.bak` — e **backup não
  apaga backup** (`.bak`, `.2.bak`, `.3.bak`…: o segundo `--forcar` destruía a única
  cópia do original). PDF existente só é regenerado com `--forcar`.
- **Norma toda riscada falha alto** (exit `5`, com o motivo), em vez de gravar
  cabeçalho sem lei.

### Adicionado
- `--manter-revogado`: guarda a redação revogada como `~~riscado~~` em vez de omitir.
- `--forcar` e os exit codes `6` e `7`.
- Stdout passa a ser **uma linha JSON** (`gravados`, `inalterados`, `preservados`,
  `backups`, `trechos_revogados`, `chars`) no lugar de `md=…,pdf=…`. O
  `material-collector` foi atualizado; ele é instruído a **não** usar `--forcar` por
  conta própria.
- 11 testes (`test_fetch_lei_*`) sobre recortes do HTML real do Planalto; o script
  não tinha nenhum.

### Pendente no vault
- As 7 normas do Planalto do `BB_2027_PREVISTO` precisam ser rebaixadas com
  `--forcar` — o código corrigido não conserta o que já foi gravado. (O `SEDES_2026`
  só tem as leis em PDF.)

## [1.14.0] - 2026-08-12

### Corrigido
- **`_read` engolia erro de encoding e três checks aprovavam por vacuidade.**
  `except Exception: return ""` transformava o arquivo em string vazia:
  `check_placeholders` não achava placeholder em nada, `check_wikilinks` não achava
  wikilink, e `faixa_estimada` caía em "sem estimativa". Um `.md` gravado em
  latin-1 — acontece com texto colado de PDF — era **aprovado em silêncio pelo
  validador que existe para reprovar**. Agora lê com `errors="replace"`, o conteúdo
  continua sendo analisado, e o encoding vira issue nomeada em `check_encoding`.
- **Dois pontos da mesma família, achados pelo teste novo:** o mesmo arquivo
  latin-1 **derrubava o validador inteiro** com `UnicodeDecodeError` — em
  `validate_output._itens_de_material` e em `migrar_materiais.materias_do_concurso`,
  que liam direto sem passar pelo helper. Traceback no lugar de relatório é pior que
  silêncio. As leituras de ANÁLISE passaram a degradar; as que reescrevem o arquivo
  continuam estritas de propósito — ler com `errors="replace"` e gravar de volta
  trocaria os bytes do usuário por U+FFFD.
- **`migrar_meta` marcava matéria como comum a TODOS os cargos no palpite.**
  `elif especificas: cargos = sorted(todos)` é a única atribuição do laço que não
  vem de campo declarado — a matéria vira básica só por **não** constar como
  específica de ninguém. O cross-check com o vault existia, mas só roda quando há
  mapa: sem mapa, o palpite atravessava calado, contra o "nunca escolhe no palpite"
  do próprio docstring. A inferência fica (sem ela a migração não completa) e agora
  é **nomeada** como pendência quando o vault não a confirma.

### Testes
- `test_arquivo_nao_utf8_e_acusado_em_vez_de_aprovado_em_branco`,
  `test_inferencia_por_omissao_vira_pendencia_quando_o_vault_nao_confirma` e os dois
  pares que travam o oposto (sem defeito, sem alarme). Falham contra a 1.13.0.

## [1.13.0] - 2026-08-12

### Corrigido
- **O diff estrutural era cego à discursiva — na forma que o schema exige.**
  `bool(_get(m, "estrutura_prova", "discursiva"))` avaliava o **dict**, e
  `bool({"presente": false})` é `True`. O `schema-edital.json` exige exatamente
  `{"presente": bool}` (required), então uma retificação que **liga ou desliga** a
  discursiva devolvia `[]` — zero mudanças, no campo que o B.4 aponta como o que
  retificação mexe. O teste que "cobria" isso usava `None -> {"tipo": "x"}`, a forma
  dos exemplos e não a do schema: fixture que não espelha o contrato é teste que se
  autoconfirma. Agora a leitura passa por `_presente_de()`, que trata as três formas
  que convivem no vault (ausente = desconhecido, `{"presente": bool}`, e dict legado
  sem a chave = presente).
- **`titulos` não entrava no diff.** A Etapa 9b virou central na 1.8.0 e o validador
  confere os dois lados, mas a retificação que **tira** a prova de títulos passava em
  silêncio.
- **`estrutura_prova_por_cargo` nunca foi lido pelo diff** — sendo que a descrição do
  campo no próprio schema diz que ele "alimenta o diff estrutural da retificação".
  No SEDES é o único lugar onde se sabe que títulos valem só para o
  ASSISTENTE-SOCIAL e que a discursiva dele é "estudo de caso" enquanto a dos outros
  dois é "redação". Agora entram no diff, por cargo: presença da discursiva, **tipo**
  dela e presença dos títulos.

### Testes
- `test_diff_estrutural_le_a_forma_do_schema_da_discursiva`,
  `test_diff_estrutural_pega_titulos` e `test_diff_estrutural_por_cargo_da_prova`.
  Os três falham contra a 1.12.0 devolvendo `[]` / `set()` — literalmente "nenhuma
  mudança" onde há mudança.

## [1.12.0] - 2026-08-06

### Corrigido
- **`migrar_materiais.py --cobertura` escrevia sem `--aplicar`, sem backup e truncando.**
  O `main` chamava `atualizar_cobertura()` sem consultar a flag, enquanto o topo do
  arquivo anuncia "dry-run por padrão: sem `--aplicar`, nada é escrito" — e todos os
  outros caminhos de escrita do mesmo catálogo fazem backup. Agrava que
  `base = texto[:corte]` **descarta tudo o que estiver depois do marcador de
  cobertura**: uma nota escrita à mão no fim do catálogo sumia numa execução que o
  usuário acreditava ser só relatório. Agora respeita `--aplicar` e faz `.md.bak`.
- **`--fundir` também escrevia sem `--aplicar`.** Fazia backup, então o dano era
  recuperável, mas quebrar o contrato anunciado é o que corrói a confiança de rodar o
  script. Agora o dry-run relata o que fundiria e só age com `--aplicar`.
- **`consolidar_mapas_comuns.py` APAGAVA o gêmeo perdedor.** `s.unlink()` era a única
  exclusão sem backup do repositório. Com `--limiar 0.90` (o default), gêmeos que
  divergem em até 10% são consolidados **sem pendência** e o primeiro em ordem
  alfabética de cargo vence — e esses 10% podem ser exatamente o "Meu resumo" escrito
  à mão, que só existe no perdedor. Agora o perdedor vira `.md.bak` e o relatório
  distingue duplicata **idêntica** (nada se perde) de **DIVERGENTE** (conteúdo próprio
  só existe aí).

### Testes
- `test_cobertura_sem_aplicar_nao_escreve_e_nao_trunca` — falha contra a 1.11.0 em
  `dry_run_nao_escreve`.
- `test_consolidar_guarda_o_gemeo_divergente_em_bak` — falha contra a 1.11.0 com "o
  gêmeo divergente foi APAGADO em vez de guardado". Os testes vizinhos já cobriam os
  dois extremos (gêmeos idênticos e gêmeos abaixo do limiar); faltava o meio, que é
  onde mora o dano.

## [1.11.0] - 2026-08-03

### Adicionado
- **`migrar_materiais.py --so-mapas`** — a segunda fase da migração: o tópico do mapa
  aponta para a entrada do catálogo em vez de redigitar título e autor. 120 itens
  migrados nos dois concursos, com **zero ambíguos**. O catálogo é a AUTORIDADE e não
  é reconstruído: reconstruir depois que a pesquisa corrigiu uma autoria cria
  duplicata em vez de resolvê-la (medido: +23 entradas).
- Casamento em três degraus, todos exatos: título normalizado de forma estrita; as
  grafias registradas nas fusões (procedência gravada quando se DECIDIU que duas
  entradas eram a mesma obra); e o sobrenome, quando o título é ambíguo e o mapa traz
  o autor. Foi o terceiro degrau que levou os ambíguos de 6 a zero.
- **Normas ligadas ao PDF baixado** — 28 itens, casando por número e ano da norma.
  Antes eram 2 de 473 itens do vault linkando para algo efetivamente baixado.
- **`--cobertura`** — matéria com mapa e nenhuma obra vira lacuna DECLARADA no
  catálogo, que o site publica. O validador cobra que a ausência esteja escrita, não
  que a bibliografia exista.
- **`--fundir MANTER=REMOVER`** e **`--enriquecimento --aplicar`** — edição do catálogo
  existente, para consolidar duplicatas e absorver metadado pesquisado sem passar pela
  consolidação.

### Corrigido
- **Frase de qualificação caía no campo do autor** (`apenas consulta`, `foco em
  CESGRANRIO`, `coletâneas de referência`). A lista de palavras nunca daria conta; o
  sinal estrutural é a maiúscula, o mesmo que já separa editora de prosa.
- **A pasta do catálogo era usada como prova de escopo**, e o catálogo do BB mora em
  `_COMUM` trazendo 25 livros de TI — matéria de um cargo só. Quem manda é a matéria.
- **Tags do YAML viravam obras** (o frontmatter não era pulado) e **`--json` escrevia
  texto no stdout**, quebrando quem consumia com `json.load`.

### Notas
- Conferido em cópia isolada antes de aplicar no vault: mesma contagem de itens (158)
  e de linhas (2.816), e zero alterações fora dos blocos de material.
- Testes: 62 + **82** (`test_material_id`) + **81** (`test_migrar_materiais`).

## [1.10.0] - 2026-08-03

### Corrigido
- **O consumidor da bibliografia rodava ANTES do produtor.** A Etapa 5 (mapas) vinha
  antes da Etapa 6 (materiais), e o `materia-mapper` recebia a instrução de
  "reaproveitar `04-MATERIAIS/livros-recomendados.md`" — arquivo que ainda não tinha
  sido escrito. Ele então redigitava a obra de memória. As duas etapas trocaram de
  lugar: materiais é a 5, mapas é a 6, e o catálogo vai **inline** para o mapper.
- **O catálogo era gravado sempre em `_COMUM`, por caminho escrito à mão.** Agora
  vale a mesma regra de `cargos_ids[]` dos mapas: matéria de um cargo só tem catálogo
  no cargo. Media-se, no vault, 5 dos 7 escopos sem catálogo nenhum — e o do BB
  intitulado "Agente de Tecnologia", sem seção para as 3 matérias exclusivas do
  Agente Comercial (99 itens de material sem bibliografia correspondente).
- **O `material-collector` não tinha passo de pesquisa.** Tinha `WebSearch` no
  frontmatter e uma instrução de "identificar 1-3 livros consagrados" — sem query,
  sem fonte, sem critério. Passa a exigir no mínimo 2 buscas por matéria e
  confirmação de autor/editora/edição/ISBN em fonte primária (site da editora, Open
  Library/Google Books, biblioteca), com **piso de autor**: sem ele a entrada vai
  marcada como pendência dizendo o que se procurou. Era impossível distinguir "não
  encontrei" de "não procurei".
- **O retorno do collector eram só contagens.** `"livros_listados": 28` não permitia
  a nenhuma etapa posterior citar ou conferir a bibliografia — a raiz mecânica da
  divergência. Agora devolve `catalogos[].entradas[]` inteiras.
- Três contratos conflitantes sobre a mesma coisa: ISBN exigido em 3 lugares com 3
  redações; o `SKILL.md` afirmando que o `materia-mapper` não lê arquivo quando o
  frontmatter já dizia o contrário desde a 1.6.0; e `edital-resumo.md.tpl` com
  `04-Materiais` em CamelCase, wikilink que não resolve em filesystem case-sensitive.

### Adicionado
- **`scripts/material_id.py`** — fonte de verdade da identidade de um material: a
  âncora do catálogo (`^mat-pestana-gramatica`, block id do Obsidian), o conjunto
  canônico de prefixos e o casamento **exato ou nada** entre item de mapa e entrada.
  65 testes, todos com linhas literais do vault.
- **`assets/templates/livros-recomendados.md.tpl`** — o catálogo nunca teve template;
  nascia da prosa dentro do agent, sem contrato de formato versionado.
- **`check_material` no `validate_output.py`** — escopo com mapa tem catálogo, `Livro:`
  de mapa resolve para âncora existente, entrada sem autor está marcada como
  pendência, e prefixo fora do conjunto vira aviso (nunca erro: descartar item
  apagaria conteúdo escrito à mão). Rodado contra o vault, acusa exatamente os 7
  problemas que a auditoria mediu.

- **`scripts/migrar_materiais.py`** — migração dos concursos já gerados. Lê também
  o bloco de nível 2 do mapa de Português do SEDES (11 itens que um leitor só de
  `###` perderia inteiros) e o catálogo legado, para não jogar fora 62 itens já
  pesquisados. Dry-run por padrão, backup antes de escrever, e o ponteiro de
  leitura (`— cap. 4`) sobrevive à reescrita: é a única parte do item que o
  catálogo não guarda. 27 testes.

### Notas
- A auditoria de 03/08/2026 nos dois concursos: 473 itens de material nos mapas contra
  62 nos catálogos; interseção de 15,6% (BB) e 5,9% (SEDES); Pestana com 4 grafias e 3
  editoras contraditórias; 25 livros sem autor; 31 prefixos distintos; 2 dos 473 itens
  linkando para algo baixado.
- Testes: 62 -> 62 + **76** (`test_material_id.py`) + **27** (`test_migrar_materiais.py`). O `test-all.sh` passou a rodar
  toda `test_*.py` da skill, não só `test_smoke.py`.

## [1.9.0] - 2026-08-01

### Adicionado
- **`scripts/migrar_meta.py`** — completa o `.meta.json` dos concursos já gerados, sem
  reexecutar a skill. A alternativa seria rodar tudo de novo, e ela é pior: o ganho é
  ~90% metadado, mas a reexecução **regeneraria a prosa dos mapas** (11 do SEDES e 3 do
  BB têm resumo escrito) e custaria até 20 subagents. O que falta é dado, e dado se
  corrige cirurgicamente.

  Cada campo vem de uma fonte que já existe no próprio meta:

  | campo | de onde |
  |---|---|
  | `cargos_validados[]` | `cargos_multi` (SEDES) / `cargos_gerados` (BB) |
  | `estrutura_prova_por_cargo` | `cargos_multi[].titulos`/`.discursiva` |
  | `edital_hash` | recalculado do texto, por `edital_hash.py` |
  | `materias[].cargos_ids` | `materias_por_cargo` / `cargos_gerados[].especificos` |
  | matérias ausentes | anexo do edital, **conferido** contra os mapas |

  Medido nos dois concursos: SEDES ganha 3 `cargos_validados`, o
  `estrutura_prova_por_cargo` que corrige o `titulos: false` mentiroso, o hash certo e
  `cargos_ids` em 5/5; o BB ganha as **3 matérias do AGENTE-COMERCIAL** que não existiam
  no meta — sem elas, reconciliar aquele cargo o perderia inteiro — e `cargos_ids` em 10/10.

### Corrigido (defeitos do próprio migrador, achados no dry-run contra o vault real)
- **Rodapé de página entrando no meio do tópico.** O número da página vem em linha
  própria antes do form feed e, ao juntar as linhas, virava conteúdo: o item 1 de
  Conhecimentos de Informática saía como `ambiente Linux (SUSE 34 SLES 15 SP2)`.
- **A seção não terminava no anexo seguinte**: o último tópico de Vendas e Negociação
  engolia `ANEXO IV - CRONOGRAMA`, porque o cabeçalho do anexo usa travessão e não
  dois-pontos.
- **`_COMUM` não quer dizer "todos os cargos"**, e sim "mais de um" — a Etapa 5 manda
  gravar ali a matéria que vale para 2 de 3. Tratar como "todos" dava falso alarme no
  `fundamentos-suas` do SEDES, que é só do TDAS.
- **Conferência ausente virava silêncio**: matéria extraída do edital sem mapa para
  cruzar passava sem aviso. Agora é pendência — é a mesma armadilha do check que
  "passava" por não encontrar nada.
- `--json` era poluído pelo aviso de dry-run e não era JSON válido.

### Corrigido (dois defeitos que só apareceram ao APLICAR no vault)
- **As matérias novas saíam sem `materia_id`** — logo, sem o campo que as liga ao
  aprofundamento e ao site. O id não é derivado do nome (isso seria re-derivar
  identidade, o que o ADR proíbe): sai do `materia_id` que o mapa correspondente já
  declara. Sem mapa de onde tirá-lo, é pendência.
- **`tipo: 'especificos'`** é vocabulário legado e não existe no schema. Passa a ser
  normalizado pelo escopo: `especificos_comuns` quando vale para mais de um cargo,
  `especificos_cargo` quando é de um só.

### Notas
- 9 testes novos; 62 na suíte da skill.
- A conferência das matérias extraídas **rodou de verdade** nos três casos do BB:
  14/14, 4/4 e 17/17 tópicos entre edital e mapa.
- Fora do escopo deste script, e ainda pendentes no BB: os dois `00-INDICE.md` que a
  Etapa 10.1 gera. São conteúdo, não metadado.

## [1.8.1] - 2026-08-01

Higiene: os itens pequenos que o diagnóstico levantou e que, somados, eram o que fazia
duas execuções da skill produzirem estruturas diferentes.

### Corrigido
- **O `SKILL.md` se contradizia sobre o cronograma.** A Etapa 4.5 mandava gravar o
  `cronograma-oficial.md` em `{CARGO}/02-CRONOGRAMA/`; a árvore de "Estrutura gerada"
  o punha em `_COMUM/01-EDITAL/`, e é o que o vault faz. Resolvido a favor da árvore,
  com o motivo escrito: o cronograma oficial é **do concurso** (inscrição, prova,
  resultado) e igual para todos os cargos — repeti-lo por cargo seria duplicar. O que é
  por cargo é o `cronograma-macro.md`.
- **O nome do arquivo da discursiva não era fixo**: a Etapa 9.6 só dizia a pasta, então
  o SEDES gerou `guia-discursiva.md` e o BB `discursiva.md`. Fixado em
  `guia-discursiva.md`. (Arquivos já existentes não são renomeados — renomear quebra
  wikilink e progresso.)
- **O log de validação ignorava o item 15**: `validate_output.py` gravava sempre na raiz
  de `.logs/`, e o vault real acumulou **43 `validacao-*.json` soltos**, sem como saber
  de qual concurso era cada um. Passa a gravar em `.logs/{CONCURSO}/`.

### Modificado
- **`cronograma-semanal.md.tpl` deixou de ser órfão.** Estava listado nos templates e
  nunca foi produzido em nenhuma das duas execuções reais. Em vez de apagá-lo — são 55
  linhas úteis, com uma matéria foco por semana e checkboxes, e o modo previsto já fala
  em "Semana 1, Semana 2…" — ganhou uso declarado como **Etapa 4.6 opcional**, gerada
  quando o usuário pedir esse nível de detalhe. Sem mudança na saída padrão.

### Notas
- 1 teste novo; 53 na suíte da skill.
- Fica **pendente e é do usuário**: `SEDES_2026/.meta.yml.arquivado`, resíduo da migração
  para `.meta.json`. É arquivo no vault, e a skill não escreve no vault sem confirmação.

## [1.8.0] - 2026-08-01

### Adicionado
- **Etapa 9b — avaliação de títulos, por cargo.** O artefato `08-TITULOS.md` já era
  publicado pelo site (o `site_collector` reconhece `08-TITULOS` e trata arquivo solto,
  não só pasta) e já existia no vault, feito à mão. O que faltava era o **produtor**:
  nenhuma etapa da skill gerava. A etapa extrai do edital o quadro de atribuição de
  pontos (alínea, título, pontuação, máximo), o teto total, as regras de entrega e monta
  o checklist de documentos, separando titulação acadêmica de experiência profissional —
  que costuma ser a alínea de maior peso e a que exige mais tempo de coleta.
- **A condição é POR CARGO**, lida de `estrutura_prova_por_cargo[{CARGO}].titulos.presente`
  com queda para o campo agregado. Títulos raramente valem para todos: no SEDES o edital
  os dá **exclusivamente ao EDAS**.
- `assets/templates/titulos.md.tpl`, modelado no artefato real do vault.
- **`check_titulos` no validador, nos dois sentidos** — cargo elegível sem
  `08-TITULOS.md`, e arquivo existindo em cargo que o meta diz não ter títulos. Cada
  lado denuncia um erro diferente. Rodado contra o SEDES real, o segundo caso dispara na
  hora: o ASSISTENTE-SOCIAL tem o arquivo e o `.meta.json` grava um único
  `titulos.presente: false` com a ressalva em prosa — o campo afirma o falso para um dos
  três cargos, e é campo que alimenta o diff estrutural da retificação.

### Notas
- 4 testes novos; 52 na suíte da skill.
- A etapa não inventa pontuação: o quadro é dado do edital, e alínea que não ficar clara
  vira pendência para conferência humana.

## [1.7.0] - 2026-08-01

Segunda metade da revisão comportamental: reconciliação, coleta e o subagent que não
conseguia ler o próprio template. O fluxo de reconciliação **nunca tinha rodado** — não
existe nenhum `V2`/`V3` no vault — então ele foi executado ponta a ponta em sandbox,
sobre cópia do SEDES e do BB, nos dois casos (A: previsto → oficial; B: oficial →
retificado). Um defeito novo apareceu só por causa disso, e está abaixo.

### Corrigido
- **A reconciliação multi-cargo era cega.** `diff_editais.py` lia apenas `materias[]` e
  não conhecia `materias_por_cargo`. Medido no SEDES real: removendo 3 tópicos da matéria
  específica do ASSISTENTE-SOCIAL, o diff reportava **0 removidos** — num concurso de 3
  cargos, mudança em 2 deles passava em silêncio. Agora roda **por cargo** (item 8), lê
  `materias[].cargos_ids` e `materias_por_cargo`, aceita `--cargo`, e avisa quando um
  cargo é criado ou extinto entre as versões.
- **O diff estrutural não via vagas nem salário** — os campos que, junto com as datas,
  são o que retificação mexe (B.4). Ele procurava `vagas_ac`/`salario` na raiz, e o
  `.meta.json` do SEDES guarda em `cargo.vagas_imediatas`/`cargo.remuneracao`. Achado ao
  rodar o CASO B: mudar as vagas de 133 para 150 não produzia mudança nenhuma. Passa a
  procurar nos dois lugares e a comparar **por cargo**, porque uma retificação pode mexer
  nas vagas de um só.
- **O cabeçalho do relatório era fixo** em "Previsto (V1) vs Oficial (V2)", inclusive
  numa retificação — o B.5 manda ajustar.
- **`edital_hash` era regra sem executor.** O `SKILL.md` define, desde a 1.3.0, o SHA-256
  do **texto extraído**; sem script, cada execução escolheu: o SEDES gravou o hash dos
  **bytes do PDF**, o BB gravou o do texto (mais um `edital_pdf_sha256` que o SKILL não
  definia). No SEDES, portanto, o R.0.2 nunca reconhecia "edital idêntico", e um mesmo
  edital re-salvo viraria `V3-RETIFICADO` espúrio. Novo `scripts/edital_hash.py`, com
  canonicalização definida (CRLF, espaço no fim de linha, linhas em branco no fim) — sem
  ela o hash muda com detalhe irrelevante. Diagnostica o caso do SEDES por nome e recusa
  hashear PDF-imagem, porque texto vazio colide entre editais diferentes.
- **`fetch_lei.py` gravava casca e reportava sucesso.** Com o Planalto sem responder, ele
  avisava "texto extraido muito curto", **gravava o `.md` só com cabeçalho (384 chars),
  imprimia `OK md:` e saía com `rc=0`** — o arquivo entrava no vault com cara de lei
  baixada. Agora abaixo de `MIN_CHARS_LEI` (800) **nada é gravado** e o exit é 5.
- **O `materia-mapper` não tinha `Read`** (`tools: WebSearch, Write`) e o Passo 6 da spec
  dele mandava usar `assets/templates/mapa-materia.md.tpl` — um arquivo que ele não
  conseguia abrir. O template estava morto para o único agent que deveria consumi-lo, e o
  frontmatter era improvisado a cada execução: três execuções seguidas produziram três
  formatos diferentes (`questoes_estimadas: 8-10`, `questoes_estimadas: 4`,
  `estimativa_questoes: "4-6"`), nenhum igual ao template, nenhum com `cargos:`. Ganhou
  `Read`, mais a instrução explícita de que os tópicos literais vêm inline e de que ir à
  web buscá-los não é alternativa.
- **Os templates não traziam o frontmatter que o vault exige.** Só o `mapa-materia` tinha
  `tipo:`; nenhum tinha `status:`/`data:`. Os campos existiam nos arquivos do vault
  porque foram inventados na hora — daí o mesmo artefato ter saído `tipo: mapa-materia`
  num concurso e `tipo: documentacao` no outro. Os 12 templates passam a trazer `data`,
  `data_atualizacao`, `tipo` e `status`, com valores do vocabulário canônico do vault.
- **`tipo: reconciliacao` não existe no vocabulário do vault** (divergência pré-existente
  no `diff-reconciliacao.md.tpl`). Sem consumidor e sem nenhuma nota usando; passou a
  `documentacao`.

### Notas
- 9 testes novos; 48 na suíte da skill.
- O que a reconciliação ponta a ponta mostrou e **não** é código: no `.meta.json` do
  SEDES, todo o conteúdo específico de um cargo é **um único "tópico"** de milhares de
  caracteres. O diff funciona, mas a granularidade dele é a do meta — remover "um tópico"
  ali apaga o programa inteiro do cargo. É consequência da granularidade grosseira do run
  de 15/07, e a decisão de identidade declarada abre o caminho para corrigir sem quebrar
  vínculo.

## [1.6.0] - 2026-08-01

Revisão comportamental da skill: em vez de reler a documentação, rodou-se a 1.5.0 em
sandbox contra o edital do SEDES que o vault já tinha processado em 15/07. O que os
dois resultados não batendo revelou está abaixo.

### Adicionado
- **`assets/schema-edital.json` — contrato único da Etapa 2.** Até aqui o `SKILL.md`
  documentava uma `materias[]` plana e o `agents/edital-parser.md` documentava três
  chaves (`materias_gerais`, `materias_especificas_comuns`, `materias_especificas_cargo`).
  Dois documentos do mesmo repo, contratos incompatíveis, e a conversão de um para o
  outro ficava com o modelo, sem regra escrita: é a raiz de o `.meta.json` do SEDES e o
  do BB terem saído com schemas diferentes entre si e do documentado — e de o BB ter
  ficado sem o conteúdo programático de um cargo inteiro. Os dois documentos agora
  **referenciam** o schema em vez de descrever cada um o seu.
- **`scripts/materia_id.py` — fonte de verdade da identidade de matéria.** Resolve o
  `materia_id` **reusando o que já está declarado no `.meta.json`** em vez de
  re-derivar; id novo é proposta e sai com código 2, exigindo confirmação. Contra os 20
  títulos reais do SEDES: 6 resolvidos (2 deles por similaridade — o parser de hoje
  escreveu "Conhecimentos do **Distrito Federal**…" onde o de 15/07 tinha "do **DF**…",
  e o id sobreviveu com os 58 assuntos que pendem dele), 14 pedindo confirmação.
  Decisão em `identidade-da-materia-declarada-e-persistida`.
- **`scripts/validate_parsed.py`** — valida a saída da Etapa 2 contra o schema e **para
  o fluxo**. Era o executor que faltava: regra sem executor é regra que cada execução
  interpreta do seu jeito. Contra as saídas reais acusa 15 violações na do parser e 11
  no `.meta.json` do BB. Checador em stdlib, com uma inversão deliberada: **toda
  palavra-chave usada no schema tem de estar implementada, senão o script falha alto** —
  checador parcial silencioso é a doença que esta versão conserta.
- Checagens de coerência que o JSON Schema não expressa: cargo validado sem nenhuma
  matéria, `cargos_ids` apontando para cargo inexistente, `materia_id` repetido, modo
  oficial sem `prova_data`.

### Corrigido
- **`check_soma_questoes` passava por vacuidade — e o SEDES era o caso.** O regex só
  casava inteiro único, mas a estimativa honesta é uma **faixa** (o edital não distribui
  questões por matéria), e era assim que os 9 mapas do SEDES escreviam: `~14 a 16
  questões`. Nenhum casava, o check abortava com `INFO` e reportava OK. O concurso onde
  a soma "passava" era o único onde ela nunca tinha sido calculada. Agora o regex aceita
  faixa, a soma compara o total com um **intervalo**, e mapa sem estimativa é
  **problema**, não `INFO`. Com isso o SEDES revela uma divergência real que estava
  invisível: os mapas do ASSISTENTE-SOCIAL estimam 76-90 questões numa prova de 60.
- **`check_wikilinks` não conhecia a raiz do vault**: os 19 "links quebrados" do SEDES
  apontavam para três PDFs que **existem** em `40_RECURSOS/LIVROS/`, fora da pasta do
  concurso. O concurso fechava em exit 1 por problema nenhum — e validador que dá alarme
  falso deixa de ser lido. Ganhou `--vault-root`, com auto-detecção via `.obsidian/`.
  SEDES caiu de 19 problemas para 1 (o real, acima).
- **Mapa órfão deixou de ser `INFO`**: mapa que não corresponde a nenhuma matéria do
  `.meta.json` é conteúdo programático perdido. Foi assim que as três matérias do
  AGENTE-COMERCIAL do BB ficaram fora do meta, avisadas só por uma linha que não contava
  como problema. O BB passa de 2 problemas para 7, todos legítimos.
- **A Etapa 5 roteava pelo campo errado**: `cargos[]` traz o nome legível ("EDAS Serviço
  Social") e `cargos_ids[]` traz o slug. Seguida à risca, a regra criava a pasta
  `EDAS Serviço Social/03-MAPAS-MATERIAS/`, com espaço e acento, contra a convenção
  UPPERCASE que o próprio validador checa.
- **`check_structure` não exigia o que a Etapa 10.1 promete**: `00-INDICE.md` por pasta
  (o SEDES gerava, o BB não, e nada acusava) nem `_COMUM/03-MAPAS-COMUNS` em concurso
  multi-cargo.
- **`estrutura_prova` não era por cargo**, e o meta afirmava o falso: o edital do SEDES
  dá títulos exclusivamente ao EDAS, e o `.meta.json` grava `titulos.presente: false`
  com uma observação em prosa — errado para um dos três cargos, num campo que alimenta o
  diff estrutural da retificação. Documentado `estrutura_prova_por_cargo`.
- **O nome da pasta do cargo vinha do texto digitado em `--cargo`**, então dependia de
  como a pessoa escrevia (`"TDAS Agente Social"` → `TDAS-AGENTE-SOCIAL`, enquanto o vault
  usa `AGENTE-SOCIAL`). Passa a vir de `cargos_validados[].sigla`.
- **A Etapa 5 mandava passar os tópicos ao `materia-mapper` sem dizer que tem de ser
  inline.** O agent declara `tools: WebSearch, Write` — ele **não lê arquivo**, e o modo
  de falha observado é ir à web reconstruir os tópicos do edital a partir de blog de
  cursinho.
- **Fixture que inventava o que o gerador não produz**: o fixture base criava dois mapas
  sem matéria correspondente — coisa que a skill nunca gera — e era isso que fazia o
  teste de cobertura conviver com mapa órfão sem reclamar.

### Notas
- 12 testes novos, um por defeito, com a saída real do run de 01/08 como fixture.
- O `materia-mapper` continua sem `Read` e o `fetch_lei.py` continua gravando `.md` de
  casca com `rc=0`; o `diff_editais.py` continua cego a `materias_por_cargo`. Ficaram
  para a 1.7.0.

## [1.5.0] - 2026-07-30

### Modificado
- **Levantamento de material com piso, e por tópico.** O `material-collector` pedia "1-3 livros" e nada para o resto; passa a exigir, por matéria, livro com autor/editora, fonte gratuita, plataforma com filtro da banca e — em matéria de legislação — a **norma oficial**, além de registrar o que **não** achou. O `materia-mapper` pedia uma tripla fixa Livro/YouTube/Questões por tópico; passa a pedir o material **daquele tópico**, reaproveitando a bibliografia da matéria em vez de reinventá-la, com a norma como fonte primária quando o tópico for jurídico.

## [1.4.0] - 2026-07-30

### Corrigido
- **Matéria comum a vários cargos era mapeada uma vez POR CARGO.** A Etapa 5 tinha destino único (`{CARGO}/03-MAPAS-MATERIAS/`), então num concurso multi-cargo a mesma matéria virava N arquivos quase idênticos — no BB, 5 matérias × 2 cargos = 10 onde deviam existir 5 — e editar um exigia lembrar do gêmeo. Pior: o `_COMUM/03-MAPAS-COMUNS/` que o README, o `SETUP-VAULT.md` e o `site_collector.py` leem **nunca era escrito pela skill**. O consumidor lia o que o produtor não produzia, e o sintoma visível era matéria aprofundada aparecendo no site sem aba Plano. Agora a Etapa 5 roteia por `cargos[]`: mais de um cargo vai para `_COMUM`, um cargo só fica no cargo.
- **O validador não checava se toda matéria tem mapa** — nunca lia `materias[]`. E `check_soma_questoes` era estruturalmente cego ao buraco: soma os mapas que existem e aborta com `INFO` quando não acha nenhum, de modo que **zero mapas gerados passava como OK**. Novo check `cobertura_mapas`, que lê `materias[]` **e** `materias_por_cargo` (nenhum dos dois é completo sozinho: no SEDES o primeiro só traz um cargo; no BB o segundo não existe e faltam 3 matérias).

### Adicionado
- **`materia_id`** no contrato do `edital-parser` e no frontmatter do mapa: slug estável e curto, derivado do núcleo do nome ("Fundamentos, Organização, Gestão e Marcos Operacionais do SUAS" → `fundamentos-suas`). É o identificador que liga mapa, aprofundamento e site — sem ele o join volta a ser por nome de pasta, que falhava em 5 das 9 matérias do vault real.
- **`cargos[]`** por matéria, que é o que decide o escopo do mapa. O vocabulário existia (`tipo: especificos_comuns`) e não era consumido por nada.
- `scripts/aplicar_materia_id.py` e `scripts/aplicar_materia_id_meta.py`: gravam o `materia_id` no frontmatter dos mapas e nas matérias do `.meta.json`. São as outras duas pernas do vínculo — com o id só no assunto, mapa e aprofundamento continuam sem se encontrar, e o validador segue derivando o id do nome completo do edital, que nunca casa com o slug curto do arquivo. Dry-run por padrão; ambiguidade vira pendência em vez de escolha no palpite.
- `scripts/consolidar_mapas_comuns.py`: junta em `_COMUM/03-MAPAS-COMUNS/` os mapas já duplicados, reescrevendo os wikilinks (os índices apontam pelo caminho completo). Dry-run por padrão; gêmeos que divergem viram pendência em vez de escolha no palpite.

## [1.3.1] - 2026-07-29

### Adicionado
- `diff_editais.py` aceita a **pasta do concurso** além do arquivo de metadata. Passar a pasta é o uso natural — é o que a skill tem em mãos — e antes estourava `IsADirectoryError`.

### Corrigido
Quatro defeitos no `validate_output.py`, todos encontrados ao rodá-lo contra os concursos reais do vault — onde acusava **220 e 317 "problemas"** que não existiam:

- **Crash com `.meta.yml`**: o YAML converte `prova_data` para `datetime.date`, e o `strptime` só aceita `str` — o validador morria com `TypeError` antes de terminar. Agora aceita `date`, `datetime` e `str`.
- **Soma de questões contava metas de estudo**: o regex casava `Meta\n- [ ] 20 questões de treino` do checklist, somando **3769** questões numa prova de 70. Agora só o campo `Estimativa` conta.
- **Soma não considerava multi-cargo**: as matérias de `_COMUM` valem para todos os cargos, mas os mapas de todos eram somados juntos — qualquer concurso multi-cargo acusava divergência. Agora soma **por cargo** (`_COMUM` + específicas) e reporta o cargo no diagnóstico.
- **Wikilinks davam falso positivo**: (a) só arquivos `.md` eram indexados, então todo link para mídia (`.m4a`, `.png`, `.pdf`) aparecia como quebrado; (b) o regex não tratava o pipe **escapado** (`\|`) usado em tabelas, e o alvo capturado saía com a barra — 74 falsos positivos num concurso. Backups `.bak.md` também deixaram de ser varridos, e mídia ainda não baixada do NotebookLM passou a ser tratada como pendência esperada, não defeito.

Com as correções, `SEDES_2026` fecha em **0 problemas** e `BB_2027_PREVISTO` em **2** — estes reais: os mapas estimam 80 e 90 questões para provas de 70.

Cada correção tem teste de regressão.

## [1.3.0] - 2026-07-15

### Adicionado
- **Leis em Markdown E PDF** (`scripts/fetch_lei.py`): baixa a lei da fonte oficial (HTML) e gera os dois formatos — `.md` (com frontmatter Obsidian, capítulos/artigos realçados, link para a fonte) e `.pdf` (via weasyprint, com fallback para reportlab a partir do texto). Resolve o problema de o Planalto/SINJ-DF servirem HTML e não PDF. Parâmetro `--formatos-lei md,pdf` e `defaults.formatos_lei` no config.
- **Suporte a RETIFICAÇÃO de edital** (item 4): `--reconciliar` agora cobre dois casos, detectados automaticamente pelo estado da pasta — (A) previsto → oficial e (B) oficial → oficial retificado (gera `V3-RETIFICADO`, incrementando Vn em retificações sucessivas). Nenhuma versão anterior é sobrescrita.
- **Detecção automática de edital alterado** (item 21): `edital_hash` (SHA-256 do texto do edital) gravado no `.meta.json` permite reconhecer, numa reconciliação, se o edital fornecido é idêntico ou uma versão diferente/retificada.
- **Diff estrutural** (item 16): o `diff_editais.py` passa a comparar também vagas, salário, nº de questões, presença de discursiva e datas — não só o conteúdo programático.
- **Parâmetro `--ano-esperado`** (item 6) para controlar o ano da pasta no modo previsto.
- **Whitelist de domínios** (item 12) para provas/editais em `fontes_provas_editais` (com política `alertar`/`bloquear`), além de `--whitelist` no `fetch_lei.py`.
- **Suíte de smoke tests** (item 18) em `scripts/tests/test_smoke.py` (roda com pytest ou standalone; cobre slugify, diff e validate).
- **`requirements.txt`** (item 19) com dependências opcionais documentadas.
- **`.meta.json` de exemplo** (item 20) em `examples/previsto-reconciliacao/meta-exemplo/`.
- Comando `download-suspeito` e flag `--concurso` no `log_helper.py`.

### Modificado
- **Validador reescrito** (`validate_output.py`): corrigido para a convenção **UPPERCASE** (`_COMUM/01-EDITAL`), que quebrava 100% das validações (item 1); passou a checar soma de questões vs. total da prova, banner PROVISÓRIO no modo previsto e cronograma vs. data da prova (item 2); resolve wikilinks entre **pastas-irmãs** de versões (item 13).
- **Metadata em `.meta.json`** em vez de `.meta.yml` (item 11) — elimina a dependência de PyYAML no caminho principal (fallback legado mantido). O `.meta.json` passa a gravar o **conteúdo programático integral** (item 7), exigido pelo diff.
- **Matching do diff** aprimorado com contenção de tokens: temas expandidos (ex.: "SWOT e BSC" → "SWOT, BSC e mapa estratégico") são classificados como *alterados* em vez de removido+novo.
- **Reconciliação multi-cargo** (item 8) especificada: diff e migração de progresso por cargo; `_COMUM/` reconciliado uma vez.
- **Regra de migração de progresso** (item 17) definida por arquivo de matéria.
- **Logs por concurso** (item 15): `.logs/{ORGAO}_{ANO}/` em vez de `.logs/` global.
- **`install.sh`** passa a copiar `CHANGELOG.md` e `requirements.txt` (item 14) e alerta se `reportlab` faltar.
- **`description` da skill** ampliada com triggers de modo previsto e reconciliação/retificação (item 3).
- **Busca da pasta na reconciliação** por prefixo `{ORGAO}_*` + `.meta.json` (item 5), tolerando ano previsto ≠ ano oficial.
- Tratamento de `YAMLError` no `diff_editais.py` (item 10).

### Nota de proveniência
Esta versão consolida, sobre a base **1.1.0**, tanto os 13 ajustes planejados para a 1.2.0 (P0+P1+P2 baratos) quanto os 8 itens restantes (item 9 e P3). A 1.2.0 chegou a ser construída antes, mas seu pacote se perdeu num reset de ambiente; os ajustes foram reaplicados a partir do histórico de revisão e reunidos diretamente na 1.3.0.

## [1.2.0] - 2026-06-30 (consolidada na 1.3.0)

### Adicionado / Modificado
- P0 (1-3): validador UPPERCASE, checks de soma/banner/cronograma, description com triggers de previsto.
- P1 (4-8): retificação de edital, busca de pasta por prefixo, `--ano-esperado`, `.meta` com conteúdo integral, multi-cargo na reconciliação.
- P2 baratos (10, 11, 13, 14, 15): exceção YAML, `.meta.json`, wikilink entre pastas-irmãs, install copiando CHANGELOG, logs por concurso.

> Pacote não distribuído isoladamente; conteúdo incorporado à 1.3.0.

## [1.1.0] - 2026-06-05

### Adicionado
- **Modo `previsto`** (`--modo previsto`): permite iniciar a preparação para concursos esperados mas ainda sem edital publicado, usando o edital anterior como proxy de conteúdo.
  - Cronograma **relativo** (Semana 1, 2... sem datas), no template `cronograma-relativo.md.tpl`.
  - Pasta com sufixo `_PREVISTO` (ex: `TJDFT_2026_PREVISTO`).
  - Banner `⚠️ CONTEÚDO PROVISÓRIO` em todos os arquivos gerados.
  - `edital-proxy.pdf` em vez de `edital-original.pdf` no `_COMUM/01-EDITAL/`.
- **Reconciliação** (`--reconciliar`): quando o edital oficial é publicado, gera versão lado a lado preservando a prevista.
  - Renomeia a versão prevista para `_V1-PREVISTO` (intacta, progresso preservado).
  - Gera `_V2-OFICIAL` com datas reais.
  - Produz `00-DIFF-PREVISTO-VS-OFICIAL.md` com categorias 🟢 mantidos / 🔴 removidos / 🆕 novos / 🔀 alterados / 📅 datas.
  - Migração assistida de progresso (copia "Meu resumo" e checkboxes de tópicos idênticos para a V2).
- `scripts/diff_editais.py`: compara conteúdo programático de duas versões com matching por similaridade (limiar configurável, default 0.72).
- `assets/templates/diff-reconciliacao.md.tpl`: relatório de diff da reconciliação.
- `assets/templates/cronograma-relativo.md.tpl`: cronograma sem datas para o modo previsto.
- `examples/previsto-reconciliacao/`: caso de teste do ciclo previsto → reconciliação.
- Seções `previsto` e `reconciliacao` no `assets/config.yml`.
- Parâmetros `--modo` e `--reconciliar` documentados no SKILL.md e README.md.

### Modificado
- **Etapa 1 (Bootstrap)**: agora determina o modo de operação e define o sufixo de pasta conforme `oficial`/`previsto`/reconciliação.
- **Etapa 4 (Cronograma)**: ramifica entre cronograma com datas (oficial) e cronograma relativo por blocos (previsto).
- **Etapa 10 (Validação)**: passou a aceitar cronograma relativo e a checar presença do banner provisório no modo previsto.
- `agents/edital-parser.md`: recebe `modo`; no modo previsto, não propaga datas do edital antigo e registra `edital_proxy_ano`.
- README.md: nova seção "Modos de operação" e estrutura de projeto atualizada.
- SKILL.md: nova seção "Modos de operação", fluxo de reconciliação dedicado e variações de nome de pasta por estado.

### Notas
- A escolha de **versão lado a lado** (em vez de merge destrutivo) garante que nenhum progresso se perca caso o matching por similaridade do diff erre. A V1 fica como referência consultável.
- A qualidade do diff depende de o `edital-parser` extrair o conteúdo programático com granularidade consistente entre as duas versões. Editais antigos com formatação muito diferente podem gerar falsos "alterados" — ajustável via `limiar_similaridade` no config.

## [1.0.0] - 2026-05-29

### Adicionado
- Versão inicial da skill `concurso-prep`.
- Orquestrador `SKILL.md` com fluxo de 10 etapas:
  1. Bootstrap e validação
  2. Parse do edital (subagent `edital-parser`)
  3. Análise da banca (WebSearch)
  4. Cronograma macro adaptativo
  5. Mapas por matéria (subagents `materia-mapper` em paralelo)
  6. Coleta de materiais (subagent `material-collector`)
  7. Histórico do órgão (subagent `historico-researcher`)
  8. Sinergias (subagent `sinergia-finder`)
  9. Discursiva (condicional)
  10. Índices, validação e finalização
- 5 subagents especializados em `agents/`.
- 11 templates Markdown em `assets/templates/`.
- 4 scripts utilitários: `extract_edital.py`, `fetch_pdf.py`, `validate_output.py`, `log_helper.py`.
- `scripts/slugify.py`: nomes de pasta em UPPERCASE (slug sem acento).
- Suporte multi-cargo (pasta única com `_COMUM` + subpastas por cargo).
- Cronograma adaptativo por dias restantes (4 perfis: >180, 90-180, 30-90, <30 dias).
- Política de download: baixa leis (Planalto/SINJ-DF) e provas anteriores; nunca baixa livros (copyright).
- Idempotência com preservação de arquivos editados manualmente (hashes em `.meta.yml`).
- Logs simples (tempo, falhas, pendências, downloads falhos).
- Validação automática pós-geração (placeholders, wikilinks, aritmética de questões, datas, PDFs).
- `install.sh` (instalação global/local/uninstall).
- `examples/sedes-2026-mock/`: caso de teste do modo oficial.

[1.1.0]: #110---2026-06-05
[1.0.0]: #100---2026-05-29

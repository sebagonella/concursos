# Changelog — concurso-simula

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

## [0.4.1] - 2026-12-11

### Corrigido
- **A conferência não perguntava se o gabarito é o de depois dos recursos** (`SKILL.md`, passo
  3). A banca altera o gabarito semanas depois da prova, e o script só vê o PDF da pasta: no
  BB, quatro questões anuladas em três provas de 2023 entraram no banco com resposta. Agora é
  a primeira das quatro conferências, e o dono é avisado. Nenhum script mudou.

## [0.4.0] - 2026-12-08

### Adicionado
- `caderno_pdf.py`: o caderno do simulado em PDF, para mandar por mensagem ou imprimir —
  quem não usa o Obsidian só via o caderno pelo site, que abre só na rede de casa. O PDF
  leva a capa, as matérias, os textos-base, os enunciados, as alternativas e os recortes no
  tamanho em que estão impressos na prova original. O texto-base vem do leitor linha a
  linha, na coluna estreita da prova; no PDF ele vai por parágrafo, na largura da página,
  com o número que a questão cita ("parágrafo 3") marcado, o título e a fonte à parte e a
  palavra cortada no fim da linha emendada (o hífen do pronome e o de palavra composta que
  o texto escreve inteira em outro lugar ficam). Se uma questão cita a linha, ou o texto
  não tem parágrafos numerados, as linhas ficam como estão, com aviso. Na
  última página, a folha de respostas para marcar e o formato da mensagem de volta
  ("1A 2C 3- 4E"), que o `corrigir_simulado.py transcrever` entende. Grava
  `SIM-NN/caderno.pdf`, ao lado do caderno; lê só o caderno e os recortes, nunca o banco
  (o teste tira o banco e o PDF sai igual).
- O hash do que gerou o PDF vai nos metadados dele: o mesmo caderno é `IGUAL`; outro é
  `DESATUALIZADO` e o PDF fica como está; `--forcar` refaz, com backup fora do vault.
- `reportlab` é opcional: sem ele, recusa `sem_reportlab` sem gravar. Fonte DejaVu Sans
  quando a máquina tem; sem ela, Helvetica e `caracteres_sem_fonte` no JSON.
- `tests/test_caderno_pdf.py` (7 testes; os que geram o PDF pedem o reportlab, que o CI
  instala).

## [0.3.2] - 2026-12-08

### Alterado
- O simulado exige a pessoa inscrita no cargo pelo `perfil-do-cargo.md` (o formato da
  `concurso-planeja` 0.10.0), e as questões já vistas nos planos vêm da pasta da pessoa,
  `_PESSOAS/{PESSOA}/`. O simulado, a folha e o resultado continuam na inscrição,
  `{CARGO}/10-ESTUDO/{PESSOA}/simulados/`.

## [0.3.1] - 2026-12-07

### Corrigido
- **Link com rótulo dentro de tabela quebrava a tabela no Obsidian.** A barra do
  `[[alvo|rótulo]]` crua, dentro de uma linha `| … |`, é lida como divisória de coluna: a
  linha sai com uma coluna a mais e o link se parte. Acontecia na tabela de provas do
  `00-BANCO.md` (as 5 linhas do banco do BB já gravado) e na de tópicos a rever do
  `resultado.md`. Agora a barra sai escapada (`\|`), que o Obsidian e o site leem. Fora de
  tabela (a lista "Para conferir", os erros e brancos) a barra continua crua. Para corrigir
  um resumo já gravado: `resumo_banco.py --concurso-dir … --aplicar`.

## [0.3.0] - 2026-12-07

### Adicionado
- **`corrigir_simulado.py corrigir`: o resultado do simulado, pela regra da banca.** A
  resposta de cada questão vem da folha; a certa, do banco, pelo id do `simulado.json`; a
  regra (penalidade por erro e mínimos), do `.meta.json` do cargo, gravada pelo
  `correcao_prova.py` da concurso-prep. Sem a regra, recusa (`sem_regra`). Linha da folha
  que não é letra nem branco, ou que sumiu, é pendência e nada é gravado. Grava
  `resultado.md` (nota por bloco e matéria, cada mínimo com o exigido e o obtido, se
  passaria — indicativo no simulado parcial ou incompleto —, os tópicos a rever com o link
  para o mapa, e uma linha `causa-NN::` por erro ou branco) e `resultado.json`. Resultado
  existente é `JA-CORRIGIDO`; `--forcar` refaz com backup fora do vault e leva as causas
  como a pessoa as escreveu. Questão anulada depois da montagem sai da conta, com aviso.
- **`corrigir_simulado.py transcrever`: as letras que vieram por mensagem vão para a
  folha.** Pares ("1A 2b, 3) c", uma por linha) ou a sequência na ordem ("ABDC-E…"). O que
  não é letra do simulado nem branco declarado recusa a transcrição inteira, com o trecho;
  resposta já escrita e diferente é `CONFLITO` (`--forcar` troca, com backup). Diz que
  números a mensagem não citou.

### Corrigido
- O montador deixa de fora a questão sem resposta no banco (não anulada, mas sem letra na
  tabela do gabarito): o corretor não teria como corrigi-la. Nenhuma no banco do BB hoje;
  há teste.

### Medido
- No ensaio do Agente Comercial do BB (70 questões, 58 acertos e 9 erros): 83 pontos pela
  regra da Cesgranrio, que não desconta; 70 se o erro anulasse um acerto e 79,75 se
  descontasse um quarto — por isso a penalidade vem do edital, nunca presumida.
- A primeira versão do `--forcar` levava só as causas que eram uma das quatro, e já
  reescritas: das três escritas no ensaio, uma ("preguiça") sumiu sem aviso e as outras
  perderam o acento. Agora vai o texto como foi escrito, e o que não é uma das quatro é
  pendência na leitura.

### Testes
- `test_correcao.py` (11): nota e tópico do erro; penalidade e mínimo por matéria que
  reprova; folha com pendência não grava; sem regra e folha vazia recusam; anulada sai da
  conta; refazer leva as causas e diz as descartadas; backup dentro do vault recusado;
  formatos da mensagem e recusas; transcrição não atropela a folha; recusas; montador sem a
  questão sem resposta. Cada regra desligada (nove) derruba o teste dela.

## [0.2.0] - 2026-12-07

### Adicionado
- **`montar_simulado.py`: o simulado de uma pessoa, montado do banco.** A quantidade de
  cada matéria vem da matriz da prova do cargo, na ordem dela (`--materia` e `--questoes`
  montam um parcial, com o tempo proporcional). Entram só questões `uso: treino`, nunca a
  anulada nem a que ficou sem matéria, e nenhuma que a pessoa já viu: as dos simulados
  dela (pelo id e pela impressão digital do texto, nesta versão do concurso e nas
  anteriores) e as das provas anteriores que ela fez inteiras pelo plano de estudo. As
  questões de um mesmo texto-base entram juntas até onde a conta deixa. Falta de questão
  não se completa: a matéria sai com menos, e o JSON e o caderno avisam (`incompleto`).
  A mesma entrada dá o mesmo simulado. Grava `10-ESTUDO/{PESSOA}/simulados/SIM-NN/` de
  uma vez (pasta temporária e rename): `caderno.md`, `folha-de-respostas.md` (`NN::` em
  branco), `simulado.json` e `recortes/` — nenhum deles com gabarito, que fica no banco.
- **`recorte.py`: a questão que o leitor não garante entra como a prova original.** A
  região da página (as `regioes` do banco) vira PNG pelo poppler (`pdfinfo` +
  `pdftoppm`, 150 dpi, sem PIL). Sem o poppler, ou com o PDF da prova trocado desde a
  extração (o hash não bate), a questão entra em texto com o aviso e a página da prova.

### Medido
- No treino do Agente Comercial do BB (A, B e C de 2023, 210 questões): 3 simulados
  completos por pessoa, 210 questões distintas, e o quarto recusado (`sem_questoes`); 14
  recortes (6, 3 e 5), as 14 questões de treino marcadas para conferência.

### Testes
- `test_simulado.py` (14): matriz, treino, anulada e medição de fora; não repete (simulado
  anterior, versão anterior do concurso, prova feita pelo plano, a mesma questão em duas
  provas); texto-base junto em 20 sementes; mesma entrada, mesmo simulado; sem gabarito na
  pasta da pessoa; recorte num PDF real; sem poppler e PDF trocado; recusas; falha no meio
  não deixa pasta. Cada regra do montador desligada derruba o teste dela.

## [0.1.0] - 2026-12-07

### Adicionado
- **`leitor_cesgranrio.py`: o caderno da Cesgranrio lido pela geometria.** Lê o XML
  posicional do `pdftohtml -xml` e devolve cada questão com enunciado, alternativas, páginas e
  regiões (em fração da página), e os textos-base. Cinco regras, cada uma medida nas cinco
  provas do BB do vault (350 questões): leitura por faixas e colunas (o recorte de texto
  corrido errava 39 de 70 na prova A); marca é o número em negrito sozinho no começo da
  coluna (número de parágrafo não é marca; o tamanho da fonte não entra); alternativas na
  mesma linha; o que vem depois da (E) é dela, salvo cabeçalho de seção, salto vertical ou
  recuo que não é o de continuação; mobília (cabeçalho e rodapé repetidos, marca d'água,
  página de rascunho) sai antes. Cabeçalho de seção exige as palavras dos nomes da capa:
  código SQL em maiúsculas não corta a (E).
- **O que o leitor não garante vai para conferência**, com o motivo: figura, tabela,
  alternativas fora do padrão, alternativas com o mesmo texto (a fórmula que o PDF achatou:
  "G²/H" e "H²/G" viraram as duas "G H 2" na questão 17 da prova B), bloco depois da (E) e
  a vizinha de uma marca que não foi achada (sem a marca da 3, o conteúdo dela virava o
  texto-base da 4, e a 4 saía confiável). Medido: 33 de 350.
- **`extrair_banco.py`: uma prova vira banco** em `_COMUM/11-BANCO-QUESTOES/<prova>.json`. O
  par prova × gabarito, a capa, a tabela do caderno e as anuladas vêm da concurso-afere; a
  matéria, da faixa da capa casada pelo nome com a matriz da prova (`estrutura_prova_por_cargo`);
  o texto-base, o último antes da questão na mesma faixa. Cada prova tem um `uso`
  obrigatório (`treino`, `medicao`, `excluida`). Recusa com código estável o que não pode
  ler (Quadrix e Cebraspe, par divergente, caderno sem número, capa ou gabarito ilegível).
  A mesma questão em outra prova fica marcada (`duplicada_de`). Banco existente é `PULADO`;
  `--forcar` reextrai com backup fora do vault e leva o vínculo das questões cujo texto não
  mudou. A simulação devolve uma amostra por matéria, com o gabarito, para o agente
  conferir antes de gravar.
- **`vincular.py`: o vínculo de cada questão a um tópico do mapa.** `preparar` lista as
  questões sem tópico (a anulada fica de fora) e os tópicos de cada mapa, com o mesmo id do
  planejador e do aprofundamento; `aplicar` valida o JSON do agente e recusa o lote inteiro
  se um tópico não for do mapa daquela matéria, se faltar a confiança ou se a questão sem
  tópico vier sem motivo.
- **`resumo_banco.py`: o resumo `00-BANCO.md`**, derivado e refeito a cada extração e a cada
  vínculo: provas e uso, questões por matéria, e o que conferir com a página da prova.
  Editado à mão é `CONFLITO`; `--forcar` refaz com backup.

### Medido
- As cinco provas do BB: 350 de 350 marcas achadas, 38 de 38 faixas casadas com a matriz,
  317 questões confiáveis e 33 para conferir. A conferência da amostra achou o defeito do
  gabarito do caderno 4 corrigido na concurso-afere 0.7.0 (0 de 6 respostas conferíveis
  batiam na prova A).

### Testes
- `test_leitor.py` (17): uma regra por teste, num caderno sintético que reproduz o XML do
  poppler para a prova A (medidas, a coluna da direita primeiro, mobília). Desligada a
  regra, o teste dela falha.
- `test_banco.py` (14): extração, recusas, tabela do caderno certo, anulada, matéria e
  texto-base por faixa, duplicada, reextração com backup e vínculo levado, vínculo
  validado contra o mapa, resumo editado à mão.

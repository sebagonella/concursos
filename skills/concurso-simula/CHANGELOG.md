# Changelog — concurso-simula

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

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

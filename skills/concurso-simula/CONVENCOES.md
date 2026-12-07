# Convenções invioláveis — `concurso-simula`

Regras que vieram de **fatos medidos** nas provas do vault e de bugs reais neste
repositório. Cada uma traz o número que a originou, e é o número que impede a regressão:
sem ele a regra vira opinião, e opinião se "melhora" de volta ao defeito.

Moram aqui, e não no `CLAUDE.md` da raiz, porque só valem para esta skill. O índice de
todas está em [`CLAUDE.md`](../../CLAUDE.md#por-skill).

> Se uma destas regras conflitar com o código, **o código venceu** e a regra virou
> defeito de documentação. Corrija os dois na mesma PR.

---

- **O caderno se lê pela geometria, não pelo texto corrido**: em duas colunas, o texto de uma questão não é contíguo. Recortar o texto do `pdftotext` "até a próxima marca" errou **39 das 70** questões da prova A do Agente Comercial 2023; cortar cada página ao meio, sem tratar o que atravessa as duas colunas, ainda errava **13 de 70**. O leitor usa a posição de cada fragmento (`pdftohtml -xml`): a página se lê por faixas — o que atravessa as colunas é uma faixa, e entre duas faixas vem a coluna da esquerda e depois a da direita. A ordem do XML não é a de leitura (o poppler escreve a coluna da direita primeiro), e o fixture dos testes reproduz isso.

- **A marca da questão é o número sozinho no começo da coluna**: o texto de Português numera os parágrafos com o mesmo número em negrito, na mesma origem. Sem exigir que a marca esteja sozinha na linha, "parágrafos 1–7 + questões 8–70" empatava com "questões 1–70", e as sete primeiras sumiam. "Sozinha" é medido com a metade da altura do número: o "th" sobrescrito de "5th", logo abaixo da marca 14 da prova A, encosta **9 px** nela, e a régua de 30% derrubava a marca. O tamanho da fonte não entra: no Agente de Tecnologia 2023, as marcas 60 e 62 vêm em outro tamanho.

- **Questão que o leitor não garante vai para conferência**: nas cinco provas do BB, **33 de 350** questões saem com `conferencia: revisar`, cada uma com o motivo e a página — figura, tabela, alternativas fora do padrão ou com o mesmo texto, bloco depois da (E), vizinha de uma marca que não foi achada. O caso que pediu a regra das alternativas iguais: na questão 17 da prova B de 2023, "G²/H" e "H²/G" viraram as duas "G H 2" no texto do PDF, e o leitor as dava como confiáveis (na 29 do Agente de Tecnologia 2021, 3/300 e 300/3 viraram "3 300"). O leitor não vê a fórmula; vê o sintoma, e não finge que a questão saiu inteira.

- **A resposta é a da tabela do caderno do exemplar, e a amostra se confere antes de gravar**: o gabarito da Cesgranrio traz uma tabela por caderno, e o caderno é o "GABARITO n" da capa do exemplar. Até a concurso-afere 0.7.0, a tabela 4 era lida até o fim do arquivo e a 5 sobrescrevia as respostas — as três provas do Agente Comercial são do caderno 4. Na prova A, das 6 respostas que se conferem pelo próprio texto, **0** batiam; com a correção, **6**. Nada no par prova × gabarito acusava: foi a amostra, resolvida à mão, que achou. Por isso a simulação devolve uma questão de cada matéria com o gabarito, e o agente resolve as que têm resposta evidente (cálculo, lógica, gramática) antes de pedir o ok para gravar.

- **O uso da prova é declarado, nunca presumido**: `treino` entra nos simulados; `medicao` fica reservada para medir sem que a questão tenha sido vista; `excluida` fica fora dos dois. A prova que entra no treino deixa de medir — quem já viu a questão a acerta de memória —, e a escolha tem custo: o Agente Comercial do BB tem **3** provas anteriores do cargo (A, B e C de 2023), e reservar uma para medição deixa duas para treinar. Quem decide é o dono, na extração; o script recusa extrair sem `--uso`.

- **Matéria pelo nome da matriz, nunca pelo parecido**: a matéria da questão vem da faixa da capa ("Língua Portuguesa … 1 a 10"), casada pelo nome normalizado com `estrutura_prova_por_cargo[*].objetiva.materias[].nome` do `.meta.json`. Nas cinco provas do BB, as **38 de 38** faixas casaram. Nome que não casa deixa a questão sem `materia_id` e com o motivo `materia`; nome que dois cargos ligam a ids diferentes também não casa. Casar pelo parecido poria questão de Atualidades no mapa de Conhecimentos Bancários, e o vínculo e o simulado herdariam o erro.

- **O simulado nunca repete questão que a pessoa já viu**: quem já viu a questão a acerta de memória, e o simulado passa a medir a memória. O treino do Agente Comercial do BB tem **210** questões — exatamente a matriz três vezes —, então dá **3** simulados completos por pessoa, e o quarto é recusado com o motivo em vez de repetir. "Já viu" é: a questão de um simulado dela (pelo id e pela impressão digital do texto, que pega a mesma questão em outra prova), nesta versão do concurso e nas anteriores (`reconciliado_de`), e a prova anterior que ela fez inteira pelo plano de estudo. Quando acaba, o caminho é trazer prova nova, com o ok do dono — nunca repetir sem avisar, nunca escrever questão.

- **Questão que o leitor não garante entra como recorte da prova original**: o texto dela saiu incompleto do PDF (figura, tabela, fórmula achatada), e é o texto que a pessoa leria. Nas três provas de treino do Agente Comercial são **14 de 210**; tirá-las deixaria os três simulados completos sem 3 a 6 questões cada. A região da página (`regioes` do banco) vira imagem pelo poppler, com o número que a questão tem na prova. Se o PDF mudou desde a extração (o hash não bate), as regiões podem não ser mais as da questão: não se recorta, e a questão entra em texto com o aviso e a página.

- **O gabarito não fica na pasta da pessoa**: o caderno, a folha e o `simulado.json` dizem só que questão do banco é cada número; a resposta o corretor lê no banco. Quem usa o Obsidian abre a pasta inteira, e um gabarito ao lado do caderno é um simulado que já vem resolvido.

- **A correção segue a regra gravada da banca, nunca uma presumida**: a Cesgranrio não desconta o erro; no Cebraspe, um erro anula um acerto. No ensaio do Agente Comercial (70 questões, 58 acertos, 9 erros), a mesma folha dá **83** pontos pela regra certa, **70** se o erro anulasse um acerto e **79,75** se descontasse um quarto — a diferença entre passar folgado e passar raspando. A regra mora no `.meta.json` do cargo (`correcao`, do `correcao_prova.py`), escrita a partir dos critérios do edital; sem ela, o corretor recusa.

- **Resposta que não é letra nem branco é pendência, nunca palpite**: "AB", "talvez" ou "F" numa folha de A a E não viram a letra mais parecida. Na transcrição, a mensagem inteira é recusada com o trecho e a pergunta volta para a pessoa; na folha, a correção não grava enquanto houver pendência. Uma resposta escolhida pelo agente é uma nota que a pessoa não tirou.

- **A causa do erro é da pessoa e sobrevive à recorreção**: a linha `causa-NN::` é o que ela escreveu sobre o próprio erro, e é o que diz se o remédio é estudar, ler melhor ou treinar prova. A primeira versão do `--forcar` só levava as causas que eram uma das quatro, já reescritas: das **três** escritas no ensaio, **uma** sumiu sem aviso e as outras perderam o acento. Refazer leva o texto como foi escrito; o que não é uma das quatro é pendência na leitura; a causa de questão que passou a estar certa sai no JSON e fica no backup.


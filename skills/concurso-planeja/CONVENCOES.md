# Convenções invioláveis — `concurso-planeja`

Regras que vieram de **fatos medidos** no vault e de bugs reais neste repositório. Cada
uma traz o número que a originou, e é o número que impede a regressão: sem ele a regra
vira opinião, e opinião se "melhora" de volta ao defeito.

Moram aqui, e não no `CLAUDE.md` da raiz, porque só valem para esta skill. O índice de
todas está em [`CLAUDE.md`](../../CLAUDE.md#por-skill).

> Se uma destas regras conflitar com o código, **o código venceu** e a regra virou
> defeito de documentação. Corrija os dois na mesma PR.

---

- **O progresso é da pessoa, não da nota de conteúdo**: as caixas de marcar do vault são de uma pessoa só, e o BB_2027_PREVISTO tem **duas** pessoas estudando o mesmo cargo. Em 06/12/2026 havia **5 caixas marcadas de 1.357** no BB, sem nada que dissesse de quem. Tudo o que é de uma pessoa — perfil, planos, simulados — mora em `{CARGO}/10-ESTUDO/{PESSOA}/`, e o progresso dela são as caixas **dos planos dela**. A skill nunca lê nem marca as tarefas das notas de assunto, os itens dos mapas ou o `99-Status.md`. Fora dela, quem precisa do progresso da pessoa (o site) lê o `00-PAINEL.json` que o `painel.py` grava, nunca as caixas: o feito é uma união (caixa, `feitos::` do check-in, simulado corrigido) que só esta skill calcula. O baralho de flashcards sofre do mesmo mal (o Spaced Repetition grava o histórico dentro do `.md`), por isso o perfil pergunta pelo Anki de cada pessoa.

- **A pergunta mora num lugar só**: o questionário tem três formas — a nota do vault, o texto para mensagem e a leitura — e as três saem de `CAMPOS`, no `perfil.py`. A resposta que volta por mensagem chega como "3: de 10 a 15 h", então a numeração do texto **tem de ser** a da nota e a do roteiro em JSON; um teste compara as três. A numeração muda com o cargo: sem discursiva, são **2 perguntas a menos** (19 → 17 no BB), e transcrever pelo número de outro cargo grava a resposta no campo errado.

- **Resposta fora das opções é pendência, nunca chute**: "muitas" não é uma faixa de horas e "semana que vem" não é data. O valor não casado volta em `pendencias` e a data boa do mesmo campo também não é aproveitada pela metade — o planejador com metade das férias da pessoa planejaria estudo no meio delas. E a nota guarda **o que a pessoa escreveu** (`horas_semana:: de 5 a 10 horas`); quem normaliza é a leitura, para que corrigir a regra de normalização nunca exija reescrever respostas.

- **Nome de pessoa só no vault**: a pasta usa um apelido em UPPERCASE e o nome derivado é sempre ecoado no JSON. Repositório, PR, commit, log, fixture e prompt de subagente usam `PESSOA-A`, `PESSOA-B`. As respostas do perfil são dado pessoal (rotina, sono, ansiedade): o JSON de transcrição fica fora do vault e do repositório e é apagado depois — a mesma regra que já vale para as contas do NotebookLM. O site da casa é derivado do vault e, com o `publicar_no_site:: sim` da pessoa, mostra o apelido da pasta na URL e o `nome_no_plano` na página. O perfil e os check-ins não vão para lá nem com o sim.

- **O perfil nasce na versão viva e com pasta de cargo**: pasta substituída (`reconciliado_de` de uma irmã) é recusada com o nome da que vale, porque um perfil gravado na prevista depois do edital ficaria preso numa pasta que o radar e o site já tratam como registro. A versão leve não tem pasta de cargo (`gerado_sem` da ANPD_2027_PREVISTO) e também é recusada, com a explicação — o perfil vem depois, trazido com `--copiar-respostas-de`, que leva só as matérias que existem nas duas versões.

- **Sem matriz da prova, sem plano**: o peso de cada matéria é contrato do `.meta.json` (`estrutura_prova_por_cargo[CARGO].objetiva`, gravado pela concurso-prep), nunca prosa nem suposição. No BB, `materias[].questoes` dizia que Conhecimentos Bancários vale 5 questões — é o número do Agente de **Tecnologia**; no Comercial são 10. Planejar com o número errado dava metade do tempo à matéria. Sem a matriz o planejador recusa e diz o comando; o nível que falta no perfil também é recusa, não nível zero.

- **O progresso é lido pelo id, nunca pela prosa**: cada item do plano leva `<!-- plano:AAAA-MM-DD.N -->`, e o `.json` ao lado diz o que ele é. A pessoa pode reescrever a linha, acrescentar comentário, e o plugin Tasks escreve `✅ data` no fim — nada disso muda o que foi feito. Quem responde por mensagem diz os **números** da lista do check-in, e cada número traz o id na nota (`<!-- item:… -->`). Caixa marcada e número no check-in valem os dois; `[-]` (cancelado) não conta.

- **Plano com caixa marcada não se regera**: o plano é congelado — o seguinte nasce ao lado e leva o que ficou pendente pelo próprio ciclo. `--forcar` regera com backup fora do vault, mas é **recusado** se uma caixa já foi marcada: regerar apagaria o progresso e deixaria o arquivo com cara de intacto — o mesmo defeito do baralho de flashcards regerado por cima do histórico de revisão.

- **Revisão atrasada é absorvida, nunca acumula**: três revisões de 15 min (+1, +7, +30) por sessão de estudo de 50 min são 45 min — mais que o teto de 1/3 do dia. No ensaio, numa semana de 1 h por dia, sobravam **11** revisões, e a fila cresceria sem limite. Por isso há no máximo uma revisão pendente por unidade, a atrasada vira a etapa seguinte quando esta vence no período, e 60 dias depois do estudo a unidade sai das revisões (dali em diante, questões e simulados a cobram). O que não coube é pendência no plano, não dívida escondida.

- **Tema de discursiva sem base não entra**: "provável" sem o porquê é palpite, e palpite treinado toda semana vira hábito na prova. A nota de discursiva do Agente Comercial listava **10 temas prováveis sem nenhuma base**, enquanto as **5 provas anteriores** do BB no vault traziam os temas que a Cesgranrio de fato cobrou — e a mesma nota dizia 20 a 30 linhas onde as cinco pedem 25 a 30. Todo tema do `temas-provaveis.md` traz pelo menos uma base com fonte num arquivo da pasta do concurso que existe (endereço externo só para atualidade; radar só de `09-RADAR/`); o `temas.py` recusa o JSON inteiro se uma faltar. O tema é lido pelo id (`<!-- tema:… -->`), então a pessoa reescreve título e recorte à vontade, e o plano não repete tema treinado enquanto houver um não treinado.

- **A fase conta do primeiro plano e só existe com data de prova**: o horizonte que escolhe a faixa do `config.yml` vai do **primeiro plano da pessoa** até a prova, não de hoje — contando de hoje, quem começou 240 dias antes da prova voltaria à Fundação quando faltassem 100 dias. Sem `datas_chave.prova_data` (o BB_2027_PREVISTO não tem), não há fase, e o plano diz isso em vez de deduzir uma dos blocos relativos. As faixas são lidas do `config.yml` da concurso-prep, nunca copiadas: um teste compara as duas listas.

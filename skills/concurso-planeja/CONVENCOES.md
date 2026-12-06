# Convenções invioláveis — `concurso-planeja`

Regras que vieram de **fatos medidos** no vault e de bugs reais neste repositório. Cada
uma traz o número que a originou, e é o número que impede a regressão: sem ele a regra
vira opinião, e opinião se "melhora" de volta ao defeito.

Moram aqui, e não no `CLAUDE.md` da raiz, porque só valem para esta skill. O índice de
todas está em [`CLAUDE.md`](../../CLAUDE.md#por-skill).

> Se uma destas regras conflitar com o código, **o código venceu** e a regra virou
> defeito de documentação. Corrija os dois na mesma PR.

---

- **O progresso é da pessoa, não da nota de conteúdo**: as caixas de marcar do vault são de uma pessoa só, e o BB_2027_PREVISTO tem **duas** pessoas estudando o mesmo cargo. Em 06/12/2026 havia **5 caixas marcadas de 1.357** no BB, sem nada que dissesse de quem. Tudo o que é de uma pessoa — perfil, planos, simulados — mora em `{CARGO}/10-ESTUDO/{PESSOA}/`, e o progresso dela são as caixas **dos planos dela**. A skill nunca lê nem marca as tarefas das notas de assunto, os itens dos mapas ou o `99-Status.md`. O baralho de flashcards sofre do mesmo mal (o Spaced Repetition grava o histórico dentro do `.md`), por isso o perfil pergunta pelo Anki de cada pessoa.

- **A pergunta mora num lugar só**: o questionário tem três formas — a nota do vault, o texto para mensagem e a leitura — e as três saem de `CAMPOS`, no `perfil.py`. A resposta que volta por mensagem chega como "3: de 10 a 15 h", então a numeração do texto **tem de ser** a da nota e a do roteiro em JSON; um teste compara as três. A numeração muda com o cargo: sem discursiva, são **2 perguntas a menos** (19 → 17 no BB), e transcrever pelo número de outro cargo grava a resposta no campo errado.

- **Resposta fora das opções é pendência, nunca chute**: "muitas" não é uma faixa de horas e "semana que vem" não é data. O valor não casado volta em `pendencias` e a data boa do mesmo campo também não é aproveitada pela metade — o planejador com metade das férias da pessoa planejaria estudo no meio delas. E a nota guarda **o que a pessoa escreveu** (`horas_semana:: de 5 a 10 horas`); quem normaliza é a leitura, para que corrigir a regra de normalização nunca exija reescrever respostas.

- **Nome de pessoa só no vault**: a pasta usa um apelido em UPPERCASE e o nome derivado é sempre ecoado no JSON. Repositório, PR, commit, log, fixture e prompt de subagente usam `PESSOA-A`, `PESSOA-B`. As respostas do perfil são dado pessoal (rotina, sono, ansiedade): o JSON de transcrição fica fora do vault e do repositório e é apagado depois — a mesma regra que já vale para as contas do NotebookLM.

- **O perfil nasce na versão viva e com pasta de cargo**: pasta substituída (`reconciliado_de` de uma irmã) é recusada com o nome da que vale, porque um perfil gravado na prevista depois do edital ficaria preso numa pasta que o radar e o site já tratam como registro. A versão leve não tem pasta de cargo (`gerado_sem` da ANPD_2027_PREVISTO) e também é recusada, com a explicação — o perfil vem depois, trazido com `--copiar-respostas-de`, que leva só as matérias que existem nas duas versões.

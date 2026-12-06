# Changelog — concurso-planeja

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

## [0.2.0] - 2026-12-06

### Adicionado
- **`planejar.py`: o plano do período, calculado por script.** A mesma entrada dá o mesmo
  plano. Ciclo, não grade: cada matéria recebe uma fatia das sessões proporcional a
  `pontos na prova × (1 − domínio)` — os pontos vêm da matriz da prova do cargo
  (concurso-prep 1.20.0) e o domínio do nível declarado no perfil —, e a próxima sessão vai
  para a matéria mais atrasada em relação à sua fatia, contando o que foi FEITO. Unidade de
  estudo é um assunto aprofundado do tópico (pelo `topico_id` que ele declara; `detalhado`
  antes de `padrão`) ou o tópico do mapa quando não há assunto. Revisões de 15 min a +1,
  +7 e +30 dias, até 1/3 do dia; simulado completo (uma prova anterior do cargo ainda não
  feita) no dia com mais tempo quando vence, com a correção no dia seguinte; discursiva a
  cada 7 dias; a revisão pedida no check-in. Saem `planos/<período>.md` e o `.json` que diz
  o que é cada item. Plano existente é `PULADO`; `--forcar` regera com backup fora do vault
  e é recusado se já há caixa marcada.
- **`checkin.py`: o check-in curto de cada período** — o tempo de cada dia, o que foi feito
  do plano anterior (a lista vem numerada, com o id de cada item), o que rever e o que
  mudou. Nota no vault, texto para mensagem, leitura e preenchimento com o mesmo padrão do
  perfil. Período que cruza outro é recusado.
- **`progresso.py`**: o que a pessoa fez, pelas caixas dos planos dela (com a data do `✅`
  do plugin Tasks) e pelos números de `feitos::` do check-in, lidos pelo id e nunca pela
  prosa. Segue a cadeia `reconciliado_de`: o que foi estudado na versão prevista não volta
  ao plano da oficial.
- **`conteudo.py`**: o que o plano lê do concurso. Os ids de tópico são os da
  concurso-aprofunda (teste compara as duas implementações nos mesmos mapas).
- `nome_do_cargo` passou para o `planeja_comum.py` (o plano e o perfil usam).
- Quatro regras novas no `CONVENCOES.md`, indexadas no `CLAUDE.md` da raiz.

### Medido
- Ensaio numa cópia do BB fora do vault, com uma pessoa fictícia e três semanas: o ciclo
  distribuiu as sessões pelas 8 matérias do Agente Comercial; o que foi marcado no
  Obsidian e o que foi informado por mensagem contaram; o não feito voltou de onde parou;
  o simulado caiu no sábado de 6 h com a prova A do Agente Comercial 2023.
- A primeira versão das revisões acumulava: três revisões de 15 min por sessão de estudo de
  50 min (45 min) não cabem em 1/3 do dia, e numa semana de 1 h por dia sobravam 11. Daí a
  regra de absorção e o horizonte de 60 dias.

### Ainda não
- Painel da pessoa (`00-PAINEL.md`), temas prováveis de discursiva, fases pela data da
  prova (`config.yml`) e o simulado montado do banco de questões (`concurso-simula`).

## [0.1.0] - 2026-12-06

### Adicionado
- **Skill nova.** Plano de estudo por pessoa, começando pelo cadastro e pelo questionário
  de perfil. O plano do período (`planejar.py`) fica para a 0.2.0.
- **`10-ESTUDO/{PESSOA}/` por cargo.** Tudo o que é de uma pessoa mora na pasta dela: no
  BB_2027_PREVISTO duas pessoas estudam o mesmo cargo, e as caixas de marcar das notas de
  conteúdo (5 marcadas de 1.357) não dizem de quem é o progresso.
- **`perfil.py`**: as perguntas num lugar só (`CAMPOS`), de onde saem a nota do vault
  (`campo:: valor` e tabela de matérias com o id em comentário), o texto para mandar por
  mensagem e o roteiro em JSON (`questionario --json`: número da pergunta → campo, porque a
  numeração muda com o cargo). `ler` normaliza as respostas e devolve as pendências;
  `preencher` grava um JSON de respostas, com simulação por padrão, tudo-ou-nada quando há
  resposta inválida, `CONFLITO` para resposta já dada e `--forcar` com backup fora do
  vault. O `status` do perfil passa de `pendente` a `ativo` quando nada mais falta.
- **`iniciar_pessoa.py`**: cria a pasta e o perfil em branco com as matérias do cargo
  (`materias[].cargos_ids`) e as perguntas da discursiva só quando o cargo tem discursiva.
  Recusa a versão substituída (com o nome da viva) e a versão leve sem pasta de cargo;
  ecoa sempre o apelido derivado; nunca toca perfil existente. `--copiar-respostas-de`
  leva as respostas de outra versão do concurso (só as matérias que existem nas duas).
- `CONVENCOES.md` com as cinco regras da skill, indexadas no `CLAUDE.md` da raiz.

### Medido
- No BB (Agente Comercial): 8 matérias na tabela (as 4 básicas comuns, Conhecimentos
  Bancários e as 3 específicas do cargo; nenhuma do Agente de Tecnologia) e 19 perguntas
  (17 sem discursiva).

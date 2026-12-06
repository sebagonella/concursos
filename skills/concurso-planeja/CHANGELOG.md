# Changelog — concurso-planeja

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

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

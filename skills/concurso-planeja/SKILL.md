---
name: concurso-planeja
version: 0.1.0
description: >
  Use quando o usuário quiser montar o PLANO DE ESTUDO de uma pessoa para um concurso que
  já tem pasta no vault — começando pelo cadastro de quem vai estudar e pelo questionário
  de perfil (rotina, horas por semana, nível em cada matéria do cargo, como aprende,
  simulados, discursiva, meta). Cada pessoa tem a própria pasta em
  `{CARGO}/10-ESTUDO/{PESSOA}/`, porque o progresso é de cada uma: duas pessoas podem
  estudar o mesmo cargo. O questionário sai como nota no vault e como texto para mandar
  por mensagem a quem não usa o Obsidian; a resposta colada na conversa é transcrita e
  gravada com simulação antes. Nada é planejado sem o perfil respondido, e nada é gerado
  sem pedido. Nesta versão (0.1.0) a skill cadastra a pessoa e cuida do questionário; o
  plano do período chega na 0.2.0. Triggers - "montar o plano de estudo da X", "cadastrar
  quem vai estudar o concurso", "questionário de estudo", "perfil de estudo", "mandar o
  questionário para a X", "registrar as respostas da X", "rotina de estudo da X", "o
  perfil da X está completo?".
---

# concurso-planeja

Planeja o estudo **de uma pessoa** para um concurso que já existe no vault. O plano nunca
nasce do nada: nasce do perfil que a própria pessoa respondeu e, depois, do que ela fez
nos planos anteriores e nos simulados.

> **Estado desta versão (0.1.0):** cadastra a pessoa, gera o questionário e grava as
> respostas. **O plano do período ainda não é gerado** — chega na 0.2.0 (`planejar.py`,
> com o check-in curto de cada período). Se pedirem o plano agora, diga isso e ofereça o
> perfil, que é o que ele vai ler.

## Pré-condições

1. A pasta do concurso existe (`30_AREAS/CARREIRA/CONCURSOS/{CONCURSO}/`) e é a **versão
   viva** — nenhuma irmã declara `reconciliado_de` apontando para ela.
2. A pasta do cargo existe (`{CONCURSO}/{CARGO}/`). A versão leve de um concurso sem edital
   (`gerado_sem: ["pasta do cargo", …]`, como a ANPD prevista) não tem: o perfil nasce
   depois da reconciliação com o edital. O questionário em texto pode ser respondido antes.

Os scripts ficam em `scripts/`, relativos a esta pasta. Todos simulam por padrão, gravam
só com `--aplicar` e devolvem um JSON no stdout (código 0 = feito ou nada a fazer; 1 = o
resultado não é o que a simulação previu; 2 = recusado, nada gravado).

## Privacidade — antes de tudo

O nome real das pessoas e as respostas delas (rotina, cansaço, ansiedade…) **ficam só no
vault**. Não vão para o repositório, PR, log, commit nem prompt de subagente. A pasta da
pessoa usa um **apelido** combinado com o dono. O JSON de respostas que você monta para
`perfil.py preencher` vai para um arquivo temporário fora do vault e do repositório (a
pasta de rascunho da sessão) e é apagado depois.

## Fluxo

### 1. Cadastrar a pessoa

Confirme com o dono o concurso, o cargo e o apelido. Depois simule:

```bash
python3 scripts/iniciar_pessoa.py --concurso-dir <CONCURSO> --cargo <CARGO> --pessoa <APELIDO>
```

Mostre ao dono o que o JSON diz: o nome da pasta (`pessoa` — o apelido derivado é sempre
ecoado, e vira aviso se difere do informado), as matérias que entraram na tabela, se há
perguntas de discursiva, as tags e quem mais já estuda o cargo (`pessoas_no_cargo`). Com o
ok, rode de novo com `--aplicar`. Perfil que já existe é `PULADO` e nunca é regerado.

### 2. Mandar o questionário

```bash
python3 scripts/perfil.py questionario --concurso-dir <CONCURSO> --cargo <CARGO>
```

Entregue o texto ao dono, que manda à pessoa. Quem usa o Obsidian pode responder direto no
`perfil.md` (a resposta vai depois do `::`, na mesma linha).

### 3. Registrar as respostas que chegaram por mensagem

1. Pegue o roteiro da numeração — ela muda com o cargo:
   `perfil.py questionario --concurso-dir <CONCURSO> --cargo <CARGO> --json`.
2. Transcreva a resposta colada num JSON, **com as palavras da pessoa**:
   `{"campos": {"horas_semana": "de 5 a 10 h", …}, "materias": {"<materia_id>": {"nivel": 2, "gosta": "sim"}}}`.
   A nota guarda o que a pessoa escreveu; quem normaliza é a leitura.
3. **Não adivinhe.** Resposta ambígua, ausente ou fora das opções fica fora do JSON e vira
   pergunta de volta ao dono. Nível de matéria só de 0 a 3.
4. Simule: `perfil.py preencher <perfil.md> --respostas <arquivo.json>`. O JSON lista cada
   operação (`A-FAZER`, `IGUAL`, `CONFLITO`) e as pendências que sobram. Resposta inválida
   recusa tudo, sem gravar nada — corrija e simule de novo.
5. Com o ok do dono, `--aplicar`. Resposta já dada e diferente é `CONFLITO` e fica; trocar
   exige `--forcar`, que guarda a versão anterior **fora do vault**
   (`~/.local/share/concursos/backup/<data>-perfil-de-estudo/`).

Quando nada mais falta, o `status` do perfil passa de `pendente` a `ativo`.

### 4. Conferir

```bash
python3 scripts/perfil.py ler <perfil.md>
```

Devolve as respostas normalizadas, a tabela de matérias e as `pendencias`. `completo: true`
quer dizer que o planejador tem tudo o que precisa.

## Quando o edital sai (reconciliação)

A pasta da pessoa fica na versão anterior. Na versão nova, o perfil nasce trazendo as
respostas:

```bash
python3 scripts/iniciar_pessoa.py --concurso-dir <NOVA> --cargo <CARGO> --pessoa <APELIDO> \
  --copiar-respostas-de <ANTERIOR>/<CARGO>/10-ESTUDO/<APELIDO>/perfil.md
```

Vai o texto das respostas; da tabela, só as matérias que existem nas duas versões. Matéria
nova fica como pendência — o nível dela é pergunta para a pessoa. O relatório do
`reconciliar.py` (concurso-prep) lista as pessoas e traz este comando.

## O que esta skill não faz

- Não lê nem marca as caixas das notas de conteúdo (assuntos, mapas, `99-Status.md`): elas
  são de uma pessoa só, e o progresso de cada pessoa é dela (ver `CONVENCOES.md`).
- Não cria evento em agenda externa: o plano fica no vault (e no site, quando publicado).
- Não gera plano nesta versão.

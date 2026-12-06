# concurso-planeja

Plano de estudo **por pessoa** para um concurso que já está no vault — a partir de um
questionário de perfil que a própria pessoa responde.

Versão atual: **0.1.0** — cadastra quem vai estudar (`10-ESTUDO/{PESSOA}/`) e cuida do questionário de perfil: nota no vault, texto para mensagem, transcrição com simulação e leitura com pendências. O plano do período chega na 0.2.0.

## Por que existe

O cronograma que a `concurso-prep` gera é um só por cargo, escrito pelo modelo com uma
rotina suposta (4 h por dia, 6 dias por semana), e as caixas de marcar do vault são de uma
pessoa só. Quando duas pessoas estudam o mesmo cargo com rotinas que mudam toda semana,
nenhum dos dois serve: é preciso saber quem é cada pessoa, quanto tempo ela tem e o que já
fez — e guardar isso separado.

## Como funciona

```
.meta.json (matérias do cargo) ──> iniciar_pessoa.py ──> 10-ESTUDO/{PESSOA}/perfil.md (em branco)
                                   perfil.py questionario ──> texto para mandar por mensagem
resposta colada ──> agente transcreve (JSON) ──> perfil.py preencher ──> perfil.md respondido
                                                 perfil.py ler ──> respostas + pendências
```

| Peça | O que é |
|---|---|
| `scripts/perfil.py` | As perguntas (`CAMPOS`, fonte única), o texto para mensagem, o roteiro em JSON (`--json`), a leitura e o preenchimento |
| `scripts/iniciar_pessoa.py` | Cria a pasta da pessoa e o perfil em branco; com `--copiar-respostas-de`, traz as respostas de outra versão do concurso |
| `scripts/planeja_comum.py` | Leitura do `.meta.json`, matérias do cargo, versão viva, apelido → pasta, escrita atômica e backup fora do vault |
| `assets/templates/perfil.md.tpl` | A moldura da nota (frontmatter e instruções); as perguntas vêm do `perfil.py` |

O que vai para o vault:

```
{CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/
    perfil.md        questionário respondido: uma resposta por linha `campo:: valor`
                     e a tabela de matérias com o nível (0 a 3) e se gosta
```

Os planos (`planos/`), o painel e os simulados da pessoa entram na mesma pasta nas
próximas versões.

## Uso

```bash
python3 scripts/iniciar_pessoa.py --concurso-dir <CONCURSO> --cargo AGENTE-COMERCIAL --pessoa <APELIDO> [--aplicar]
python3 scripts/perfil.py questionario --concurso-dir <CONCURSO> --cargo AGENTE-COMERCIAL [--json]
python3 scripts/perfil.py preencher <perfil.md> --respostas respostas.json [--aplicar] [--forcar]
python3 scripts/perfil.py ler <perfil.md>
```

O formato do JSON de respostas está em [`examples/respostas-exemplo.json`](examples/respostas-exemplo.json).
O fluxo completo, com o que o agente confere em cada passo, está no [`SKILL.md`](SKILL.md);
as regras, no [`CONVENCOES.md`](CONVENCOES.md).

## Testes

```bash
python3 scripts/tests/test_smoke.py
```

Sem rede e sem pytest. As fixtures espelham o `.meta.json` real do BB_2027_PREVISTO e o da
versão leve da ANPD.

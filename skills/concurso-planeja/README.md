# concurso-planeja

Plano de estudo **por pessoa** para um concurso que já está no vault — a partir de um
questionário de perfil que a própria pessoa responde.

Versão atual: **0.11.1** — quem estuda mais de um cargo tem um check-in e um plano só: o tempo é repartido entre as provas (automático, pelo que falta estudar e pela data de cada prova, ou como a pessoa disser no check-in), a matéria do `_COMUM` é estudada uma vez para os dois cargos do mesmo concurso, e o painel junta o tempo e separa o resto por cargo.

## Por que existe

O cronograma que a `concurso-prep` gera é um só por cargo, escrito pelo modelo com uma
rotina suposta (4 h por dia, 6 dias por semana), e as caixas de marcar do vault são de uma
pessoa só. Quando duas pessoas estudam o mesmo cargo com rotinas que mudam toda semana,
nenhum dos dois serve: é preciso saber quem é cada pessoa, quanto tempo ela tem e o que já
fez — e guardar isso separado.

## Como funciona

```
.meta.json (matérias do cargo) ──> iniciar_pessoa.py ──> _PESSOAS/{PESSOA}/perfil.md (em branco)
                                                       + {CARGO}/10-ESTUDO/{PESSOA}/perfil-do-cargo.md
                                   perfil.py questionario ──> texto para mandar por mensagem
resposta colada ──> agente transcreve (JSON) ──> perfil.py preencher ──> cada resposta na nota dona dela
                                                 perfil.py ler ──> respostas + pendências

a cada período:
checkin.py novo ──> checkins/<período>.md ──> (resposta: nota ou mensagem) ──> checkin.py preencher
perfil + check-in + matriz da prova (.meta.json) + mapas + assuntos + planos anteriores
  + temas da discursiva + data da prova (fase) [+ orientações do agente]
    ──> planejar.py ──> planos/<período>.md (a pessoa marca) + planos/<período>.json (o que é cada item)
planos + check-ins ──> painel.py ──> 00-PAINEL.md (derivado)

uma vez por cargo:
edital + provas anteriores + mapas + radar ──> agente propõe (JSON, cada tema com base)
    ──> temas.py gravar ──> {CARGO}/07-DISCURSIVA/temas-provaveis.md
```

| Peça | O que é |
|---|---|
| `scripts/perfil.py` | As perguntas (`CAMPOS`, fonte única), o texto para mensagem, o roteiro em JSON (`--json`), a leitura e o preenchimento |
| `scripts/iniciar_pessoa.py` | Cria as notas que faltam: o perfil da pessoa e o do cargo (a inscrição); com `--copiar-respostas-de`, traz as respostas do cargo de outra versão do concurso |
| `scripts/migrar_pessoa.py` | Leva a pasta de antes da 0.10.0 (tudo no cargo) para `_PESSOAS/`: divide o perfil pelo dono de cada resposta e move check-ins, planos e painel, com backup e conferência por hash |
| `scripts/checkin.py` | O check-in do período: a nota (tempo de cada dia, o que foi feito do plano anterior, o que rever, o que mudou), o texto para mensagem, a leitura e o preenchimento |
| `scripts/planejar.py` | O planejador: ciclo por matéria, revisões, simulado, discursiva com tema, fase, orientações; simula por padrão |
| `scripts/temas.py` | Os temas prováveis da discursiva: valida o JSON do agente (toda base com fonte que existe), escreve a nota e a lê pelo id |
| `scripts/painel.py` | O painel da pessoa, derivado dos planos, dos check-ins e dos simulados; editado à mão é `CONFLITO` |
| `scripts/simulados.py` | Lê os simulados da pessoa (`simulados/SIM-NN/`, gravados pela `concurso-simula`): o montado e não corrigido, o resultado e as causas anotadas; contrato de arquivo, sem import |
| `scripts/continuidade.py` | Depois do edital: casa os tópicos de cada versão anterior com os da viva, pelo literal do edital do mapa (`certo`, `provavel` esperando decisão, `sem_par`), e grava `10-ESTUDO/equivalencias.json` do cargo; o histórico da prevista é lido traduzido por ele |
| `scripts/fase.py` | A fase do estudo: data da prova × faixas do `config.yml` da concurso-prep, a partir do primeiro plano |
| `scripts/conteudo.py` | O que o plano lê do concurso: matriz da prova, tópicos dos mapas (com o id da concurso-aprofunda), assuntos pelo `topico_id`, provas anteriores |
| `scripts/progresso.py` | O que a pessoa fez: caixas dos planos dela e `feitos::` dos check-ins, seguindo a cadeia de versões do concurso |
| `scripts/planeja_comum.py` | Leitura do `.meta.json`, matérias do cargo, versão viva, apelido → pasta, escrita atômica e backup fora do vault |
| `assets/templates/perfil.md.tpl` · `perfil-do-cargo.md.tpl` | As molduras das duas notas (frontmatter e instruções); as perguntas vêm do `perfil.py` |

O que vai para o vault:

```
_PESSOAS/{PESSOA}/
    perfil.md        o que é da pessoa: rotina, tempo, como estuda, simulados, site
                     (uma resposta por linha `campo:: valor`)
    checkins/AAAA-MM-DD--AAAA-MM-DD.md   o check-in de cada período
    planos/AAAA-MM-DD--AAAA-MM-DD.md     o plano: um item por linha, com caixa e id
    planos/AAAA-MM-DD--AAAA-MM-DD.json   o que é cada item (tipo, matéria, unidade, etapa, tema…)
    00-PAINEL.md     o painel: tempo, matérias, simulados, discursivas e lacunas (derivado)
{CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/
    perfil-do-cargo.md   a inscrição: o nível (0 a 3) e se gosta de cada matéria, a banca, a meta
{CONCURSO}/{CARGO}/07-DISCURSIVA/
    temas-provaveis.md   os temas do cargo, cada um com o id e a base (publicado no site)
```

Os simulados da pessoa (`simulados/SIM-NN/`) entram na inscrição com a `concurso-simula`; esta skill só os lê.

## Uso

```bash
python3 scripts/iniciar_pessoa.py --concurso-dir <CONCURSO> --cargo AGENTE-COMERCIAL --pessoa <APELIDO> [--aplicar]
python3 scripts/perfil.py questionario --concurso-dir <CONCURSO> --cargo AGENTE-COMERCIAL [--so pessoa|cargo] [--json]
python3 scripts/perfil.py preencher <…/_PESSOAS/APELIDO> --respostas respostas.json [--aplicar] [--forcar]
python3 scripts/perfil.py ler <…/_PESSOAS/APELIDO>
python3 scripts/checkin.py novo --pessoa-dir <…/_PESSOAS/APELIDO> --inicio AAAA-MM-DD --fim AAAA-MM-DD [--aplicar]
python3 scripts/checkin.py mensagem <checkin.md>
python3 scripts/checkin.py preencher <checkin.md> --respostas checkin.json [--aplicar] [--forcar]
python3 scripts/planejar.py <checkin.md> [--aplicar] [--forcar] [--orientacoes recado.md]
python3 scripts/painel.py <…/_PESSOAS/APELIDO> [--aplicar] [--forcar]
python3 scripts/migrar_pessoa.py --concursos-dir <…/CONCURSOS> --pessoa APELIDO [--aplicar]
python3 scripts/temas.py gravar --concurso-dir <CONCURSO> --cargo AGENTE-COMERCIAL --de temas.json [--aplicar] [--forcar]
python3 scripts/temas.py ler <temas-provaveis.md>
python3 scripts/continuidade.py --concurso-dir <VERSÃO VIVA> --cargo AGENTE-COMERCIAL [--decisoes decisoes.json] [--aplicar]
```

O formato do JSON de respostas está em [`examples/respostas-exemplo.json`](examples/respostas-exemplo.json).
O fluxo completo, com o que o agente confere em cada passo, está no [`SKILL.md`](SKILL.md);
as regras, no [`CONVENCOES.md`](CONVENCOES.md).

## Testes

```bash
python3 scripts/tests/test_smoke.py      # cadastro e questionário
python3 scripts/tests/test_planejar.py   # check-in, plano e progresso
python3 scripts/tests/test_painel_temas.py   # temas da discursiva, fase, orientações e painel
python3 scripts/tests/test_continuidade.py   # o par de cada tópico entre versões do concurso
```

Sem rede e sem pytest. As fixtures espelham o `.meta.json` real do BB_2027_PREVISTO e o da
versão leve da ANPD.

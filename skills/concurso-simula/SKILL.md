---
name: concurso-simula
version: 0.2.0
description: >
  Use quando o usuário quiser transformar as PROVAS ANTERIORES de um concurso que já tem
  pasta no vault (caderno em PDF + gabarito oficial, em `05-HISTORICO-CONCURSO/provas-anteriores/`)
  num BANCO DE QUESTÕES: cada questão com enunciado, alternativas, texto-base, a resposta do
  gabarito do caderno certo, se foi anulada, a matéria (pela capa, casada com a matriz da
  prova) e a página de onde saiu, e depois ligada pelo agente a um tópico do mapa da
  matéria. O banco é do concurso (`_COMUM/11-BANCO-QUESTOES/`, um JSON por prova e um
  resumo no vault) e é a base dos simulados. O que o leitor não garante vai para
  conferência com o motivo e a página, e cada prova tem um uso declarado (treino, medição
  ou excluída). Monta o SIMULADO de uma pessoa a partir do banco: a matriz da prova do
  cargo, só questões de treino que ela ainda não viu, texto-base junto, a questão com
  figura ou tabela como recorte da prova original, caderno e folha de respostas na pasta
  dela, sem gabarito. Lê caderno da CESGRANRIO; Quadrix e Cebraspe são recusados com o
  motivo.
  Triggers - "montar o banco de questões", "extrair as questões das provas anteriores",
  "banco de questões do concurso", "passar a prova anterior para o banco", "vincular as
  questões aos tópicos", "quantas questões de X tem o banco", "quais questões precisam de
  conferência", "montar um simulado para a X", "simulado de português da X", "quantos
  simulados a X ainda pode fazer".
---

# concurso-simula

O banco de questões de um concurso, a partir das provas anteriores que já estão no vault,
e os simulados de cada pessoa montados dele.

> **Estado desta versão (0.2.0):** extrai o banco de uma prova da Cesgranrio, com a
> resposta do caderno certo e o que precisa de conferência; prepara e grava o vínculo de
> cada questão a um tópico do mapa (quem julga é o agente); escreve o resumo do banco;
> monta o simulado de uma pessoa (caderno, folha de respostas, recortes).
> **Ainda não:** a correção da folha pela regra da banca e o resultado por matéria e
> tópico (0.3.0); o caderno em PDF; a página do simulado no site; prova da Quadrix e do
> Cebraspe.

## Pré-condições

1. A pasta do concurso existe e tem o `.meta.json` com a **matriz da prova**
   (`estrutura_prova_por_cargo[CARGO].objetiva.materias[]`, gravada pelo `matriz_prova.py`
   da concurso-prep). É por ela que a faixa da capa vira `materia_id`.
2. O caderno e o gabarito estão **dentro da pasta do concurso** — o banco aponta para eles:
   `<prova>.pdf` e `<prova>-gabarito.pdf` (o nome que a concurso-prep usa em
   `_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/`). Gabarito com outro nome vai em
   `--gabarito`.
3. `pdftohtml` e `pdftotext` (pacote `poppler-utils`).
4. A **concurso-afere** e a **concurso-planeja** instaladas ao lado desta (`skills/` ou
   `.claude/skills/`): a capa, o par prova × gabarito e a tabela do caderno vêm da afere;
   o mapa da matéria e os ids de tópico, do `conteudo.py` da planeja. Sem uma delas, o
   script para dizendo qual instalar.

Os scripts ficam em `scripts/`, relativos a esta pasta. Todos simulam por padrão, gravam só
com `--aplicar` e devolvem um JSON no stdout (código 0 = feito ou nada a fazer; 1 = o
resultado não é o que a simulação previu; 2 = recusado, nada gravado). Gravar no vault é
com o ok do dono.

## Fluxo

### 1. Decidir o uso de cada prova

Antes de extrair, combine com o dono o uso de cada prova (`--uso`, obrigatório):

| Uso | O que quer dizer |
|---|---|
| `treino` | entra nos simulados |
| `medicao` | fica fora dos simulados, reservada para medir sem que a questão tenha sido vista |
| `excluida` | fora dos dois (prova de outro cargo que só interessa em parte, por exemplo) |

A prova que entra no treino deixa de medir, e as provas do cargo costumam ser poucas (três
no Agente Comercial do BB). Ver `CONVENCOES.md`.

### 2. Simular a extração

```bash
python3 scripts/extrair_banco.py --concurso-dir <CONCURSO> \
  --prova <CONCURSO>/_COMUM/05-HISTORICO-CONCURSO/provas-anteriores/<prova>.pdf --uso treino
```

O JSON traz: `status` (`CRIAR`, `PULADO` se o banco da prova já existe, `REEXTRAIR` com
`--forcar`), `questoes`, `conferencia` (quantas `ok` e quantas `revisar`), `motivos`,
`anuladas`, `revisar` (número, motivos e página de cada uma), `materias` (as faixas da capa
e o `materia_id` de cada uma), `textos`, `duplicadas`, `avisos` e `amostra` (uma questão
de cada matéria, com o gabarito).

Recusas (código 2, nada gravado): sem `.meta.json`, uso inválido, prova ou gabarito
ausente ou fora da pasta do concurso, banca que não é a Cesgranrio, par prova × gabarito
divergente (versão, cargo, caderno sem número na capa, tabela que o gabarito não tem),
capa ou gabarito ilegível.

### 3. Conferir antes de gravar

Três coisas, nesta ordem:

1. **A amostra.** Resolva as questões da `amostra` que têm resposta evidente (cálculo,
   lógica, regra de gramática) e compare com o `gabarito`. Uma divergência pode ser
   questão difícil; **duas ou mais é o gabarito de outro caderno**: pare e mostre ao dono.
   Foi assim que se achou o defeito da afere 0.6.1 (0 de 6 batiam).
2. **As matérias.** Toda faixa com `materia_id`. Faixa sem matéria é nome que não casou com
   a matriz: as questões dela ficam sem matéria e sem vínculo. Corrija a matriz (concurso-prep)
   ou aceite com o dono.
3. **Os avisos** e o número de questões para conferir. Nas provas do BB, de 3 a 11 por
   prova; muito mais que isso é sinal de layout que o leitor não conhece.

Mostre ao dono: prova, uso, questões, quantas para conferir e a amostra conferida. Com o
ok, rode de novo com `--aplicar`. O banco vai para `_COMUM/11-BANCO-QUESTOES/<prova>.json`
e o resumo (`00-BANCO.md`) é refeito.

### 4. Vincular as questões aos tópicos

```bash
python3 scripts/vincular.py preparar --concurso-dir <CONCURSO> [--prova <prova>] [--materia <id>] \
  --saida <rascunho>/pendentes.json
```

`preparar` lista as questões sem tópico (a anulada fica de fora) e, por matéria, os tópicos
do mapa (`## N. Título` → `topico_id`, o mesmo id do planejador e do aprofundamento). Para
cada questão, escolha o tópico que ela cobra **na lista daquela matéria**, com a confiança
(`alta`, `media`, `baixa`); questão que não cabe em tópico nenhum leva `topico_id: null` e o
motivo. Trabalhe por matéria, e grave o JSON na pasta de rascunho da sessão (fora do vault e
do repositório):

```json
{"vinculos": [
  {"id": "prova-bb-2023-agente-comercial-a#16", "topico_id": "logica-proposicional", "confianca": "alta"},
  {"id": "prova-bb-2023-agente-comercial-a#9", "topico_id": null, "motivo": "cobra vocabulário, fora dos tópicos do mapa"}]}
```

```bash
python3 scripts/vincular.py aplicar --concurso-dir <CONCURSO> --de <rascunho>/vinculos.json [--aplicar]
```

O lote inteiro é recusado se um id não existir, se um tópico não for do mapa **daquela**
matéria, se faltar a confiança ou se `null` vier sem motivo — o vínculo bom que veio junto
também não é gravado: corrija e mande de novo. Questão que já tem tópico é pulada (listada
em `pulados`); `--forcar` revincula, com backup fora do vault.

### 5. As questões para conferir

O resumo (`00-BANCO.md`) lista cada uma com a prova, o número, a página e o motivo. Quem
confere é uma pessoa, com o PDF aberto. Nesta versão não há comando para marcar uma
questão como conferida; o que fazer com elas no simulado é decisão da 0.2.0.

### 6. Montar um simulado

```bash
python3 scripts/montar_simulado.py --concurso-dir <CONCURSO> --cargo <CARGO> --pessoa <PESSOA> \
  [--materia <id> ...] [--questoes N] [--semente N]
```

Pré-condições: a pessoa cadastrada (`10-ESTUDO/{PESSOA}/perfil.md`, da concurso-planeja),
a matriz da prova do cargo no `.meta.json` e questões de treino no banco. Sem `--materia`,
o simulado segue a matriz inteira (`escopo: completo`) com o tempo da prova; com ela, só
as matérias pedidas, com o tempo proporcional.

O JSON traz: `simulado` (o próximo `SIM-NN` da pessoa), `materias` (pedidas, montadas e
disponíveis de cada uma), `incompleto` e os `avisos` (matéria com menos questões do que a
matriz pede), `recortes` (quantos e, se algum for impedido, o motivo), `conferir` (as
questões que vão como recorte, com a página), `ja_feitos` e `restam_completos` (quantos
simulados completos o banco ainda dá para essa pessoa sem repetir questão).

Mostre ao dono e, com o ok, rode de novo com `--aplicar`: a pasta
`10-ESTUDO/{PESSOA}/simulados/SIM-NN/` nasce de uma vez, com `caderno.md`,
`folha-de-respostas.md`, `simulado.json` e `recortes/`. A mesma entrada dá o mesmo
simulado (a semente sai do concurso, do cargo, da pessoa e do número).

Quem não usa o Obsidian recebe o caderno (o PDF vem na 0.3.0) e manda as letras por
mensagem. Quando o banco não tem mais questão inédita para a pessoa (`sem_questoes`, ou
`restam_completos: 0`), o caminho é trazer mais provas (concurso-prep, com o ok do dono) —
nunca repetir sem avisar, nunca inventar questão.

### Reextrair

Banco que já existe não é refeito (`PULADO`). Com `--forcar`, a prova é lida de novo, o
banco anterior vai para o backup fora do vault (`--backup-dir`; padrão
`~/.local/share/concursos/backup/<data>-banco-de-questoes/`) e o vínculo de tópico é levado
para as questões cujo texto não mudou (`vinculos_levados`); o das que mudaram vem em
`vinculos_perdidos`. Use quando o leitor melhorar (`extrator_versao`) ou a prova for
trocada.

## Quando o edital sai (reconciliação)

O banco fica na versão anterior. As provas anteriores são copiadas para a nova pela
concurso-prep, e o relatório da reconciliação traz um `extrair_banco.py` por prova, com o
uso que cada uma tinha. Depois, refaça o vínculo sobre os mapas oficiais: o id de um tópico
muda quando o título dele muda no edital.

## O que vai para o vault

```
{CONCURSO}/_COMUM/11-BANCO-QUESTOES/
    <prova>.json     uma prova: questões, textos-base, matérias, uso, vínculos
    00-BANCO.md      o resumo (derivado; editado à mão é CONFLITO)
{CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/simulados/SIM-NN/
    caderno.md               as questões, sem gabarito
    folha-de-respostas.md    `NN::` por questão, para a pessoa preencher
    simulado.json            que questão do banco é cada número (sem gabarito)
    recortes/*.png           a prova original das questões que o leitor não garante
```

O formato está em [`docs/CONTRATO-DE-DADOS.md`](../../docs/CONTRATO-DE-DADOS.md#banco-de-questões-11-banco-questoes).
O site conhece a pasta e não a publica.

## O que esta skill não faz

- Não corrige o simulado nem dá o resultado (0.3.0); o item de simulado do plano de estudo
  ainda aponta para uma prova anterior em PDF até lá.
- Não lê prova da Quadrix nem do Cebraspe: recusa com o motivo (o Cebraspe, para a ANPD,
  vem depois do edital).
- Não baixa prova da internet: a prova tem de estar no vault. Trazer prova nova é da
  concurso-prep (histórico e sinergia), com o ok do dono.
- Não escreve questão inédita.
- Não põe nada de pessoa no banco: o banco é do concurso; o simulado e, na 0.3.0, o
  resultado de cada pessoa ficam na pasta dela (`10-ESTUDO/{PESSOA}/`).

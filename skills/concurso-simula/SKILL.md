---
name: concurso-simula
version: 0.4.1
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
  dela, sem gabarito. CORRIGE o simulado pela regra da banca (penalidade e mínimos do
  edital, gravados por cargo): as letras vêm da folha no Obsidian ou da mensagem da pessoa,
  transcritas com simulação; o resultado diz a nota por bloco e matéria, se ela passaria e
  os tópicos a rever, com uma linha para a causa de cada erro. Lê caderno da CESGRANRIO;
  Quadrix e Cebraspe são recusados com o motivo.
  Triggers - "montar o banco de questões", "extrair as questões das provas anteriores",
  "banco de questões do concurso", "passar a prova anterior para o banco", "vincular as
  questões aos tópicos", "quantas questões de X tem o banco", "quais questões precisam de
  conferência", "montar um simulado para a X", "simulado de português da X", "quantos
  simulados a X ainda pode fazer", "corrigir o simulado da X", "as respostas da X do
  simulado", "a X mandou as respostas", "quanto a X tirou no simulado", "a X passaria?".
---

# concurso-simula

O banco de questões de um concurso, a partir das provas anteriores que já estão no vault,
e os simulados de cada pessoa montados dele.

> **Estado desta versão (0.3.0):** extrai o banco de uma prova da Cesgranrio, com a
> resposta do caderno certo e o que precisa de conferência; prepara e grava o vínculo de
> cada questão a um tópico do mapa (quem julga é o agente); escreve o resumo do banco;
> monta o simulado de uma pessoa (caderno, folha de respostas, recortes); transcreve as
> respostas que vieram por mensagem e corrige pela regra da banca.
> **Ainda não:** o resultado no plano e no painel da pessoa (concurso-planeja); o caderno
> em PDF; a página do simulado no site; prova da Quadrix e do Cebraspe.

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

Quatro coisas, nesta ordem:

1. **O gabarito é o de depois dos recursos.** O script lê o PDF que está na pasta e não tem
   como saber se a banca o alterou depois. Confira na página do concurso, no site da banca, o
   gabarito definitivo (ou alterado) e a resposta aos recursos. Foi assim que o banco do BB
   ficou com quatro questões anuladas ainda com resposta. Se o da pasta é o do dia da prova,
   mostre ao dono e troque o PDF antes de extrair; com o banco já gravado, troque e rode com
   `--forcar`, que guarda a versão anterior e mantém os vínculos das questões cujo texto não
   mudou. Se não der para saber, diga.
2. **A amostra.** Resolva as questões da `amostra` que têm resposta evidente (cálculo,
   lógica, regra de gramática) e compare com o `gabarito`. Uma divergência pode ser
   questão difícil; **duas ou mais é o gabarito de outro caderno**: pare e mostre ao dono.
   Foi assim que se achou o defeito da afere 0.6.1 (0 de 6 batiam).
3. **As matérias.** Toda faixa com `materia_id`. Faixa sem matéria é nome que não casou com
   a matriz: as questões dela ficam sem matéria e sem vínculo. Corrija a matriz (concurso-prep)
   ou aceite com o dono.
4. **Os avisos** e o número de questões para conferir. Nas provas do BB, de 3 a 11 por
   prova; muito mais que isso é sinal de layout que o leitor não conhece.

Mostre ao dono: prova, uso, questões, quantas para conferir, a amostra conferida e se o
gabarito é o definitivo. Com o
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

Pré-condições: a pessoa inscrita no cargo (`10-ESTUDO/{PESSOA}/perfil-do-cargo.md`, da concurso-planeja),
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

Quem não usa o Obsidian recebe o caderno **em PDF** e manda as letras por mensagem (passo 7):

```bash
python3 scripts/caderno_pdf.py --concurso-dir <CONCURSO> --cargo <CARGO> --pessoa <PESSOA> \
  --simulado SIM-NN [--aplicar]
```

O PDF é o caderno como está no vault — os recortes no tamanho da prova original, o
texto-base por parágrafo, na largura da página, com o número que a questão cita
("parágrafo 3"), o título e a fonte à parte, as palavras cortadas no fim da linha
emendadas (o hífen do pronome, "escapou-lhe", fica) — e, na última página, a folha de respostas para imprimir e o
jeito de mandar as letras ("1A 2C 3- 4E"). Nasce ao lado do caderno, como `caderno.pdf`, e
lê só o caderno e os recortes: nunca o banco, onde está o gabarito. Precisa do `reportlab`
(dependência opcional; sem ele, `sem_reportlab` e nada é gravado). O JSON diz a `fonte`: sem
a DejaVu, a Helvetica, e `caracteres_sem_fonte` lista o que ela não desenha — se a lista
não estiver vazia, mande o caderno pelo site. Texto sem parágrafos numerados, ou de prova
cuja questão cita a linha, vai com as linhas da prova, e o JSON avisa. PDF já gravado e do mesmo caderno é `IGUAL`;
de outro (o caderno foi remontado), `DESATUALIZADO` e fica como está: `--forcar` refaz, com
backup fora do vault. Mande o arquivo à pessoa você mesmo: a skill não envia mensagem. Quando o banco não tem mais questão inédita para a pessoa (`sem_questoes`, ou
`restam_completos: 0`), o caminho é trazer mais provas (concurso-prep, com o ok do dono) —
nunca repetir sem avisar, nunca inventar questão.

### 7. Transcrever as respostas que vieram por mensagem

Quem marcou na folha pelo Obsidian pula este passo. Quem mandou as letras por mensagem:

```bash
python3 scripts/corrigir_simulado.py transcrever --concurso-dir <CONCURSO> --cargo <CARGO> \
  --pessoa <PESSOA> --simulado SIM-NN --respostas "<texto da mensagem>" \
  [--feito-em AAAA-MM-DD] [--tempo 4h10]
```

Entende "1A 2B 3C", "1-a, 2) b", uma por linha ("01. C") e a sequência na ordem
("ABDC-E…", `-` para branco). Passe a mensagem como veio; a data e o tempo, se ela disse,
vão em `--feito-em` e `--tempo`. O JSON traz `nao_informadas` (os números que a mensagem não
cita: pergunte se ficaram em branco antes de corrigir), as `operacoes` e os `conflitos`
(folha já preenchida com outra letra; `--forcar` troca, com backup fora do vault).

`respostas_ilegiveis` traz o trecho que não é resposta ("talvez", "F", número repetido com
duas letras): **pergunte à pessoa; não escolha por ela.** Mostre a simulação e, com o ok,
`--aplicar`.

### 8. Corrigir

```bash
python3 scripts/corrigir_simulado.py corrigir --concurso-dir <CONCURSO> --cargo <CARGO> \
  --pessoa <PESSOA> --simulado SIM-NN
```

Pré-condição: a regra de correção do cargo no `.meta.json` (concurso-prep:
`correcao_prova.py`). Sem ela, `sem_regra` — não invente a penalidade nem os mínimos.

- `folha_pendente`: as linhas que não são letra nem branco, ou que sumiram da folha, com o
  número. Corrija a folha (ou pergunte à pessoa) e rode de novo; nada é gravado antes.
- `folha_vazia`: nenhuma resposta — o simulado não foi feito ou não foi transcrito.

O JSON traz a nota (`pontos` de `maximo`), acertos, erros e brancos, cada matéria, cada
mínimo com o exigido e o obtido, `passaria` (com `indicativo: true` no simulado parcial ou
incompleto: só vale para o que ele cobre) e os tópicos com mais erros. Mostre ao dono e,
com o ok, `--aplicar`: `resultado.md` e `resultado.json` na pasta do simulado.

O `resultado.md` tem, para cada erro ou branco, a resposta certa, o link para o tópico do
mapa e uma linha `causa-NN::` para a pessoa escrever **conteudo**, **interpretacao**,
**distracao** ou **tempo** — ou para você transcrever o que ela disse por mensagem.
Resultado já gravado é `JA-CORRIGIDO`; para refazer (a folha mudou), `--forcar`: faz
backup fora do vault e leva as causas já escritas, como foram escritas; as das questões
que passaram a estar certas vêm em `causas_descartadas`.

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
    caderno.pdf              o mesmo caderno e a folha para imprimir, para mandar por mensagem
    folha-de-respostas.md    `NN::` por questão, para a pessoa preencher
    simulado.json            que questão do banco é cada número (sem gabarito)
    recortes/*.png           a prova original das questões que o leitor não garante
    resultado.md             a nota, os mínimos, os tópicos a rever e `causa-NN::` por erro
    resultado.json           o mesmo, para o painel da pessoa (com a resposta certa)
```

O formato está em [`docs/CONTRATO-DE-DADOS.md`](../../docs/CONTRATO-DE-DADOS.md#banco-de-questões-11-banco-questoes).
O site conhece a pasta e não a publica.

## O que esta skill não faz

- Não leva o resultado ao plano de estudo nem ao painel da pessoa: isso é da
  concurso-planeja, na versão seguinte. Até lá, o item de simulado do plano aponta para uma
  prova anterior em PDF.
- Não escolhe a resposta que a pessoa não deu com clareza, nem a causa de um erro: as duas
  são dela.
- Não lê prova da Quadrix nem do Cebraspe: recusa com o motivo (o Cebraspe, para a ANPD,
  vem depois do edital).
- Não baixa prova da internet: a prova tem de estar no vault. Trazer prova nova é da
  concurso-prep (histórico e sinergia), com o ok do dono.
- Não escreve questão inédita.
- Não põe nada de pessoa no banco: o banco é do concurso; o simulado e o resultado de cada
  pessoa ficam na inscrição dela no cargo (`10-ESTUDO/{PESSOA}/`).

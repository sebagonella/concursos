# concurso-radar

Acompanha as notícias e os atos oficiais de um concurso e registra no vault o que
aparecer de novo — com a fonte, a data e o grau de certeza declarado.

Versão atual: **0.2.0** — o radar acompanha a reconciliação: segue na pasta anterior até o `radar_transportar.py` levá-lo para a versão nova (cópia com troca do identificador, simulação por padrão, anterior intacta), e daí em diante o concurso substituído é pulado pelo job diário e recusado por coletor e gravador.

## Por que existe

Entre o concurso "previsto" e o edital na rua passam meses de notícia miúda — banca
contratada, portaria, previsão de data que muda três vezes. Acompanhar isso à mão custa
atenção todo dia e falha justamente no dia em que importa. A skill faz a ronda uma vez
por dia e só gasta IA quando há algo novo para ler.

## Como funciona

```
radar.json ──> radar_coletar.py ──> lote de itens novos ──> agente ──> radar_gravar.py ──> 09-RADAR/
               (sem IA; rede)       (vazio? acabou aqui)    (julga)    (única escrita)
```

| Peça | O que é | Usa IA? |
|---|---|---|
| `scripts/radar_coletar.py` | Consulta as fontes, casa termos, descarta o já visto, guarda o lote pendente | não |
| `SKILL.md` | O agente: classe, relevância, confirmação em fonte oficial, resumo de até duas frases | sim |
| `scripts/radar_gravar.py` | Valida o lote classificado, cria a nota, acrescenta a linha, marca como visto | não |
| `scripts/radar-headless.sh` | Job diário: coletor para cada concurso configurado; chama o runner do vault só se houver item novo | — |
| `scripts/radar_transportar.py` | Depois da reconciliação: leva notas, linha do tempo, estado e configuração para a versão nova do concurso, trocando o identificador | não |

Tudo vai para `{CONCURSO}/_COMUM/09-RADAR/`: a `00-LINHA-DO-TEMPO.md` (uma linha por
item relevante, só acrescentada) e `itens/AAAA-MM-DD-<slug>.md` (uma nota por item de
relevância alta ou média). Item de relevância baixa não vira nota nem linha: fica só
marcado como visto e contado.

## Uso

Na conversa:

```
/concurso-radar ANPD_2027_PREVISTO --configurar   # cria o radar.json, com ensaio e confirmação
/concurso-radar ANPD_2027_PREVISTO                # coleta, classifica, mostra e grava
/concurso-radar ANPD_2027_PREVISTO --dry-run      # o mesmo, sem escrever nada
```

Os scripts, direto (`S` = a pasta `scripts/` desta skill; `C` = a pasta do concurso):

```bash
python3 $S/radar_coletar.py --concurso-dir $C --dry-run     # o que as fontes trazem hoje
python3 $S/radar_coletar.py --concurso-dir $C               # coleta e guarda o lote pendente
python3 $S/radar_coletar.py --concurso-dir $C --pendentes   # relê o lote, sem rede
python3 $S/radar_gravar.py  --concurso-dir $C --lote classificado.json [--dry-run]
python3 $S/radar_coletar.py --concurso-dir $C --confirmar lote.json   # marca como visto sem gravar
python3 $S/radar_transportar.py --anterior $C --nova $NOVA [--aplicar]  # depois da reconciliação
```

O `--confirmar` serve para dispensar um lote sem classificá-lo — por exemplo, o primeiro,
quando o `desde` ficou largo demais.

## Configuração

Um `radar.json` por concurso, em `{CONCURSO}/_COMUM/09-RADAR/`. Exemplo completo e
comentado: [examples/radar-ANPD_2027_PREVISTO.json](examples/radar-ANPD_2027_PREVISTO.json).
A referência de cada campo está no [SKILL.md](SKILL.md#referência-do-radarjson).

Tipos de fonte:

| `tipo` | Consulta | Exemplo |
|---|---|---|
| `rss` | Feed RSS 2.0 ou Atom | o feed de um blog de concursos, ou a busca dele por um termo |
| `govbr_busca` | Página de busca (`@@search`) de um portal gov.br | busca por "concurso" no portal do órgão |
| `pncp_contrato` | JSON de um contrato na API pública do PNCP | o contrato do órgão com a banca |
| `url_existe` | Um endereço que ainda não responde | o PDF do edital de abertura no site da banca |

## Execução diária, sem interação

`scripts/radar-headless.sh` percorre os concursos que têm `09-RADAR/radar.json` e, para
cada um, roda o coletor. **Sem item novo, termina ali: a IA não é chamada.** Com item
novo, chama o runner headless do vault (`$VAULT_IA_REPO/bin/vault-run.sh`) com perfil de
escrita no vault e teto de US$ 0,50 por concurso.

```bash
skills/concurso-radar/scripts/radar-headless.sh --dry-run                 # mostra o que faria
skills/concurso-radar/scripts/radar-headless.sh --concurso ANPD_2027_PREVISTO
```

A instalação no servidor (timer do systemd de usuário) está em
[deploy/radar/README.md](../../deploy/radar/README.md).

## Garantias

- **Fonte que falha não derruba as outras** e não some: entra em `fontes_com_erro` no JSON
  e no estado, com a contagem de falhas seguidas.
- **Página de erro não é lista vazia.** HTML onde devia vir XML ou JSON é
  `conteudo_inesperado`. A busca do gov.br respondeu "Estamos em manutenção" com HTTP 200
  no dia em que o fixture foi coletado; lida como "sem resultado", a fonte oficial ficaria
  muda sem ninguém notar.
- **Nada se perde num job interrompido.** O item coletado fica *pendente* e só vira
  *visto* depois que o gravador escreveu a nota e a linha.
- **Nada do usuário é sobrescrito.** Nota existente é pulada e reportada; a linha do tempo
  só cresce pelo fim, e o que foi anotado nela fica como está.
- **Um radar por concurso, mesmo com duas pastas.** Na reconciliação a pasta prevista não
  é renomeada e a oficial nasce ao lado. O radar segue na anterior até o
  `radar_transportar.py` levá-lo (parar antes seria ficar cego na hora do edital); levado,
  a anterior é pulada pelo job e recusada por coletor e gravador. O transporte não escreve
  na pasta anterior (confere por hash), simula por padrão, e o que já existe e difere na
  pasta nova fica como está — `--forcar` troca, com backup fora do vault.
- **Esquema inválido falha alto.** Classe ou relevância fora da lista recusa o lote
  inteiro, sem gravar nada.
- **Nenhum texto integral.** Da imprensa ficam o título, o endereço e um trecho de até
  300 caracteres que a própria fonte oferece no feed; o campo com a matéria inteira nunca
  é lido. A nota traz o resumo do agente, não o trecho.

## Limites conhecidos

- **`govbr_busca` ainda não foi conferido contra uma página de resultados real.** O
  leitor foi escrito contra a marcação padrão do Plone, porque a única consulta feita ao
  portal devolveu a página de manutenção. Se o gov.br usar marcação própria, a fonte
  aparece em `fontes_com_erro` como `conteudo_inesperado` — não falha calada.
- **Aditivo de contrato no PNCP** é percebido pela mudança de data, valor, vigência ou
  número de retificação do contrato. A lista de termos aditivos fica em outro endereço da
  API, que esta versão não consulta.
- **O filtro por termo corta custo, não julga.** "Concurso de infrações" numa matéria
  sobre a ANPD casa a palavra "concurso". Quem separa é o agente; `exigir_tambem` com
  expressão mais específica ("concurso público") reduz as chamadas.
- **O `tipo: noticia-concurso`** das notas ainda não consta da taxonomia de tipos do vault.

## Testes

```bash
python3 skills/concurso-radar/scripts/tests/test_smoke.py
```

Sem rede. Os leitores rodam contra recortes da resposta real de cada fonte; a procedência
de cada fixture — e quais não puderam ser reais — está em
[scripts/tests/fixtures/README.md](scripts/tests/fixtures/README.md).

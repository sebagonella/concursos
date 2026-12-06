# Radar de concursos no servidor — uma execução por dia

Instala o job da skill [`concurso-radar`](../../skills/concurso-radar/README.md) como
timer do **systemd de usuário**. Não tem relação com o site de estudo
([deploy/README.md](../README.md)): são duas coisas que por acaso moram no mesmo servidor.

## O que roda

```
concurso-radar.timer ──(1x ao dia)──> concurso-radar.service
                                        └─> ~/.local/bin/concurso-radar-headless
                                              (= skills/concurso-radar/scripts/radar-headless.sh)

para cada concurso com _COMUM/09-RADAR/radar.json:
  radar_coletar.py ── sem item novo ──> fim. Nenhuma IA, custo zero.
                   └─ com item novo ──> vault-run.sh --skill … --profile vault-write --max-budget 0.50
                                          └─> agente classifica ──> radar_gravar.py ──> 09-RADAR/
                                        evento crítico? ──> vault-run.sh --cmd … --log-acao "…"
```

O job não instala a skill em lugar nenhum: roda os scripts direto do clone deste
repositório e entrega ao agente o caminho do `SKILL.md`.

## Pré-requisitos no servidor

| O quê | Como conferir |
|---|---|
| Vault presente e sincronizando | `ls "$VAULT_ROOT/30_AREAS/CARREIRA/CONCURSOS"` |
| `VAULT_ROOT` e `VAULT_IA_REPO` no ambiente do usuário | `systemctl --user show-environment \| grep VAULT_` |
| Runner headless do vault funcionando | `"$VAULT_IA_REPO/bin/vault-run.sh" --contexto vault --slug teste --cmd true --dry-run` |
| CLI do agente autenticada (a mesma que os outros jobs do vault usam) | um job headless do vault já ter rodado com sucesso |
| Python 3 e `flock` | `python3 --version; command -v flock` |
| Este repositório clonado | — |

O radar não tem dependência Python: os scripts usam só a biblioteca padrão.

## Instalação (uma vez)

**1. Atualize o clone e rode a suíte.** Ela não usa rede.

```bash
cd ~/caminho/do/clone/14_concursos
git pull
python3 skills/concurso-radar/scripts/tests/test_smoke.py
```

**2. Garanta que há ao menos um concurso configurado.** O `radar.json` é criado na
conversa (`/concurso-radar ANPD_2027_PREVISTO --configurar`) ou copiado do
[exemplo](../../skills/concurso-radar/examples/radar-ANPD_2027_PREVISTO.json), e tem de
estar **no vault do servidor**:

```bash
ls "$VAULT_ROOT"/30_AREAS/CARREIRA/CONCURSOS/*/_COMUM/09-RADAR/radar.json
```

Se você criou o arquivo em outra máquina e ele não apareceu aqui, confira se a
sincronização do vault leva arquivos `.json`; na dúvida, crie-o direto no servidor.

**3. Aponte o comando para o script.**

```bash
mkdir -p ~/.local/bin
ln -sfn "$PWD/skills/concurso-radar/scripts/radar-headless.sh" ~/.local/bin/concurso-radar-headless
```

**4. Ensaie.** Consulta as fontes de verdade, não grava nada e não chama a IA.

```bash
concurso-radar-headless --dry-run
```

Leia a saída: quantos itens novos por concurso, quais fontes deram erro e com que nome.
**Fonte oficial com erro aqui é para resolver antes de ligar o timer** — é ela que avisa
do edital.

**5. Faça a primeira execução à mão**, um concurso por vez, e olhe o resultado no vault.

```bash
concurso-radar-headless --concurso ANPD_2027_PREVISTO
```

A primeira execução é a mais cara: traz tudo o que os feeds guardam desde a data `desde`
do `radar.json`. Se o ensaio do passo 4 mostrou dezenas de itens, aperte o `desde` antes.

**6. Instale e ligue o timer.**

```bash
mkdir -p ~/.config/systemd/user
cp deploy/radar/concurso-radar.service ~/.config/systemd/user/
cp deploy/radar/concurso-radar.timer   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now concurso-radar.timer
loginctl enable-linger "$USER"     # o timer roda sem ninguém logado
```

**7. Confira.**

```bash
systemctl --user list-timers concurso-radar.timer     # próxima execução
systemctl --user start concurso-radar.service         # dispara agora
journalctl --user -u concurso-radar.service -n 50     # o que aconteceu
```

## Ajustes (opcional)

Crie `~/.config/concurso-radar.env` — o service o lê se existir. Comentário só em linha
própria: o systemd não aceita comentário depois do valor.

```bash
# teto de custo da IA por concurso e por execução, em dólar
RADAR_MAX_BUDGET=0.50
# timeout do agente, em segundos
RADAR_TIMEOUT=600
# projeto do vault dono do job; vazio = roda como manutenção do vault
RADAR_PROJETO=14_concursos
```

Para mudar o horário, edite `OnCalendar` em `~/.config/systemd/user/concurso-radar.timer`
e rode `systemctl --user daemon-reload`. O padrão (06:40, mais até 15 minutos sorteados)
foi escolhido para vir **depois** dos outros jobs matinais do vault: o coletor lê o
`radar.json` da cópia local, antes de qualquer sincronização.

## Como ler o journal

| Linha | Significa |
|---|---|
| `sem item novo (N já vistos) — IA não chamada` | Dia normal. Custo zero |
| `X: substituído por Y, que já tem radar — pulado` | O concurso foi reconciliado e o radar já foi levado para a versão nova (`radar_transportar.py`). Esperado; a pasta `X` fica como registro |
| `N item(ns) novo(s), M adiado(s)` | O agente vai ser chamado; `M` ficou para amanhã por causa do `max_por_execucao` |
| `lote gravado — …` | O gravador rodou; seguem as contagens |
| `EVENTO CRÍTICO: …` | Edital, retificação ou irregularidade de relevância alta. Foi também para o Log do Dia |
| `ERRO: fonte(s) com erro — id: nome (Nx seguidas)` | A fonte falhou e as outras seguiram. Vários dias seguidos numa fonte oficial pede atenção |
| `ERRO: nenhuma fonte respondeu` | Sem rede ou bloqueado. O job termina em falha |
| `ERRO: o agente terminou sem gravar` | O runner voltou sem erro, mas o gravador não rodou. Os itens continuam pendentes e voltam amanhã |
| `ERRO: o agente deixou item(ns) sem classificar` | Parte do lote ficou de fora; volta amanhã |

O job sai com código 1 quando algum concurso falhou — `systemctl --user status
concurso-radar.service` mostra `failed`. **Nenhuma falha perde notícia:** o item só deixa
de ser pendente depois que a nota e a linha estão no disco.

## O que este job não resolve sozinho

- **O estado mora no servidor.** `.radar-estado.json` é arquivo oculto e, em geral, não
  acompanha a sincronização do vault. O que já foi gravado é reconhecido em qualquer
  máquina pela própria linha do tempo, mas o que foi descartado por relevância baixa só o
  servidor lembra: rodar `/concurso-radar` em outra máquina pode reapresentar esses itens.
- **A linha no Log do Dia do lote comum é fixa** ("N item(ns) novo(s) no lote"): o runner
  recebe o texto antes de o agente rodar. O detalhe está na linha do tempo; só o evento
  crítico ganha linha própria, numa segunda chamada ao runner.
- **Levar o radar para a versão oficial do concurso.** Depois da reconciliação o radar continua
  rodando na pasta prevista até alguém rodar o `radar_transportar.py` — **nesta máquina**, porque é
  aqui que o estado mora. O job não faz isso sozinho: é escrita no vault, com simulação e confirmação.
- **Dois jobs do vault ao mesmo tempo.** O runner tem trava por projeto. Se ela estiver
  ocupada, a chamada falha, o job registra o erro e os itens voltam no dia seguinte.

## Desinstalar

```bash
systemctl --user disable --now concurso-radar.timer
rm ~/.config/systemd/user/concurso-radar.service ~/.config/systemd/user/concurso-radar.timer
rm ~/.local/bin/concurso-radar-headless
systemctl --user daemon-reload
```

Nada no vault é apagado.

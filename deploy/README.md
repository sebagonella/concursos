# Deploy — site de estudo em `concursos.casa:8099`

Serve o site estático num container Docker isolado, com limites de recurso.

## Como funciona (e por que é simples)

O container usa **bind mount**: o site vive numa pasta do servidor (`/opt/concursos/site`) montada dentro do nginx. Consequência prática — **atualizar o site é só sincronizar arquivos**. Não há rebuild de imagem, não há restart de container, não há downtime.

O container responde **diretamente** em `concursos.casa:8099`, servindo o site na **raiz** (`/`). Não é preciso proxy reverso na frente.

```
Sua máquina (vault)                    Servidor (Linux)
  ├── gera o site                        ├── /opt/concursos/
  └── rsync ──────────────────────────▶  │   ├── docker-compose.yml
                                          │   ├── nginx.conf
                                          │   └── site/          ← bind mount
                                          └── container nginx:alpine
                                              host 8099 → container 80
                                                      ▲
                                            http://concursos.casa:8099/
```

> O caminho antigo `/concursos` continua respondendo — redireciona para a raiz, para não quebrar links já salvos.

## Instalação (uma vez)

Na sua máquina, a partir da raiz do repositório:

```bash
# 1. configure o destino (opcional — o default já é concursos.casa)
cat > deploy/deploy.env <<'CFG'
CONCURSOS_HOST=concursos.casa
CONCURSOS_USER=seu-usuario
CONCURSOS_DIR=/opt/concursos
CONCURSOS_PORTA=8099
CFG

# 2. prepara o servidor e sobe o container
./deploy/deploy.sh --setup
```

O `--setup` cria `/opt/concursos/`, copia `docker-compose.yml` e `nginx.conf`, e sobe o container. Enquanto não houver conteúdo, deixa em `site/` uma página de espera ("Site ainda não publicado").

> As variáveis antigas `BEELINK_HOST/USER/DIR` continuam aceitas como fallback,
> para não quebrar um `deploy.env` já existente de quando o servidor era o beelink.

> Se `/opt` exigir root, use um caminho do seu usuário (ex.: `CONCURSOS_DIR=$HOME/concursos`).

### Repetir o `--setup` (compose ou `nginx.conf` novos)

O `--setup` é o único caminho que leva `docker-compose.yml` e `nginx.conf` para o servidor, então mudou um deles, rode de novo. Ele pode ser repetido com o site no ar:

- **não toca no site publicado** — a página de espera só é gravada quando `site/` ainda não tem `index.html`;
- **aceita a porta ocupada pelo próprio container** (pergunta ao `docker compose` quem a publica); porta tomada por outro processo continua abortando;
- **não recria o container por conta própria**: o `docker compose up -d` só o recria quando o **compose** mudou. O `nginx.conf` entra por bind mount e o nginx o lê uma vez, ao subir — arquivo novo no disco, configuração antiga valendo, sem erro nenhum. Para ele valer, reinicie (o site sai do ar por um instante); o próprio `--setup` imprime o comando quando encontra o container no ar:

```bash
./deploy/deploy.sh --setup
ssh <user>@<host> "cd /opt/concursos && docker compose restart"
```

### Resolver o nome `concursos.casa`

O container atende qualquer nome que chegue nele; falta apenas o nome resolver para o IP do servidor:

- **DNS local** (roteador, Pi-hole, AdGuard, Unbound): crie um registro A `concursos.casa` → IP do servidor. É o caminho recomendado — vale para todos os dispositivos da casa de uma vez.
- **Alternativa rápida**: adicionar em `/etc/hosts` (Linux/macOS) ou `C:\Windows\System32\drivers\etc\hosts` de cada máquina:
  ```
  192.168.0.10   concursos.casa
  ```

Se o servidor já usa outro domínio local, os dois podem coexistir: o `server_name` aceita `concursos.casa` e qualquer outro nome que chegue na porta 8099.

## Uso no dia a dia

Toda vez que você atualizar o concurso no vault:

```bash
./deploy/deploy.sh --concurso-dir ~/vault/30_AREAS/CARREIRA/CONCURSOS/SEDES_2026
```

| Flag | O que faz |
|---|---|
| `--dry-run` | mostra exatamente o que mudaria no servidor, sem enviar (o build local é refeito) |
| `--so-build` | gera o site local e para (bom para conferir antes) |
| `--so-este` | constrói só o concurso pedido; avisa quais vão como estão |
| `--todos` | constrói **todos os concursos do vault** (`CONCURSOS_VAULT`, ou `$VAULT_ROOT/30_AREAS/CARREIRA/CONCURSOS`), não só os do build desta máquina |
| `--se-mudou` | não faz nada se o vault, o código e o dia são os do último envio (é o que o timer usa) |
| `--setup` | primeira instalação; repetível para reenviar compose e `nginx.conf`, sem tocar no site publicado ([detalhe](#repetir-o---setup-compose-ou-nginxconf-novos)) |

Um comando basta, mesmo com vários concursos publicados: o deploy **reconstrói todos os
concursos presentes no build** antes de enviar — [por quê](#por-que-o-deploy-reconstrói-todos-os-concursos-e-não-só-o-que-você-pediu).

O rsync usa `--delete`: o que sai do vault sai do site, mantendo os dois em sincronia. Publicar um concurso **não remove os demais** — o índice raiz é reconstruído a partir dos manifestos de todos os concursos já publicados.

Configuração vem, nesta ordem: **variável de ambiente** > `deploy/deploy.env` > padrões do script.

**De hora em hora, no próprio servidor:** o timer em [`agendado/`](agendado/README.md) roda
`deploy.sh --todos --se-mudou` com `CONCURSOS_LOCAL=1`, sem ssh. O deploy manual daqui
continua valendo, e os dois se esperam pela trava no servidor.

## Dimensionamento (3 usuários simultâneos)

| Recurso | Limite | Consumo real esperado |
|---|---|---|
| CPU | 0.50 core | quase zero em repouso; picos curtos ao servir arquivos |
| RAM | 128 MB | ~10-20 MB em repouso, ~40-60 MB em pico |

**Por que tão pouco:** servir estáticos é trabalho de I/O, não de CPU. O nginx usa `sendfile`, que entrega o arquivo direto pelo kernel — mesmo streaming de vídeo quase não consome processador. Os limites são cerca de 2x o pico esperado, de propósito.

Logs têm rotação (`max-size: 5m`, 3 arquivos) e o `access_log` está desligado, para não encher o disco.

## Verificação

```bash
# no servidor
docker compose -f /opt/concursos/docker-compose.yml ps
docker stats concursos-site --no-stream       # consumo real de CPU/RAM

# de qualquer máquina da rede
curl -I http://concursos.casa:8099/healthz    # deve responder 200
curl -I http://concursos.casa:8099/           # o site
```

## Solução de problemas

### O envio recusa despublicar concurso

Se o build tiver **menos** concursos que o servidor, o `deploy.sh` **aborta antes do
`rsync`**, listando o que sumiria:

```
❌ ABORTADO: o envio removeria 1 concurso(s) do servidor.
     · bb_2027_previsto
```

A causa quase sempre é a mesma: alguém apagou o `out/site/` "para forçar um build
limpo". Ele é **espelho do que está publicado**, não cache — o plano de builds
descobre zero manifestos, constrói só o alvo, e o `--delete` leva o resto junto.

O conserto é reconstruir os concursos que faltam, não esvaziar o diretório. Quando a
remoção é mesmo intencional (um concurso encerrado, por exemplo):

```bash
./deploy/deploy.sh --concurso-dir <...> --permitir-remocao
```

que segue em frente **listando** o que será removido. Coberto em
`scripts/tests/test_deploy.sh`.

A guarda depende de **conseguir perguntar ao servidor** o que está publicado. Se a
listagem falha — ssh fora do ar, `site/` inexistente, `find` do servidor sem `-printf` —
o deploy **aborta antes do `rsync`** em vez de tratar "não sei" como "servidor vazio":

```
❌ ABORTADO: não consegui listar os concursos publicados em
   <user>@<host>:/opt/concursos/site — e sem essa lista não dá para saber o que o
   'rsync --delete' removeria. Nada foi enviado.
```

Vale também com `--permitir-remocao`, que autoriza remover o que a lista **mostrou**,
não enviar às cegas. Se a pasta ainda não existe, falta o `--setup`.

### Por que o deploy reconstrói todos os concursos, e não só o que você pediu

> **Convenção inviolável.** Esta regra veio de um incidente real e está
> indexada no [`CLAUDE.md`](../CLAUDE.md#por-skill) da raiz.
>
> - **Deploy é sincronização, e por isso reconstrói o build inteiro**: o container usa bind mount; atualizar o site é rsync, sem rebuild de imagem nem restart — isso não muda. O que mudou é que **o escopo do build tem de alcançar o do envio**: o `--concurso-dir` nomeia um concurso, mas o envio é `rsync --delete` do `out/site/` inteiro, e esse diretório acumula. Construir só o concurso pedido republicava os demais com o conteúdo da sessão em que foram gerados, **sem aviso** — aconteceu com o `BB_2027_PREVISTO` enquanto se publicava o `SEDES_2026`. Hoje o deploy reconstrói **todos** os concursos do build antes de enviar, achando a origem de cada um no campo `origem` do `.concurso.json`; manifesto antigo sem o campo cai na pasta irmã, **com o palpite ecoado**. Concurso cuja origem sumiu é republicado como está e **avisado duas vezes** (no começo e no fim, porque aviso no meio de saída longa não se lê) — o script nunca escolhe sozinho entre publicar velho e despublicar bom. `--so-este` pula a reconstrução dos outros, avisando. E **não** apague o `out/site/` para forçar um só: o envio é `--delete` do build inteiro, então um build com um concurso **remove os outros do servidor** — o diretório é espelho do que está publicado, não cache descartável. Coberto por `scripts/tests/test_deploy.sh`; detalhe em `deploy/README.md`.

Não é desperdício: é o que impede o site de publicar conteúdo velho sem avisar.

O `deploy.sh` tem duas operações com escopos que **não coincidem**:

1. o `--concurso-dir` nomeia **um** concurso;
2. o envio é `rsync --delete` do `out/site/` **inteiro**.

E o `out/site/` **acumula** — o `site_builder.py` limpa só a pasta do concurso que está
gerando, de propósito (apagar o resto mataria os concursos irmãos e o `assets/`
compartilhado). Construir apenas o concurso pedido, portanto, mandava os outros para o
servidor com o conteúdo da sessão em que foram gerados.

Por isso o deploy, antes de enviar, **reconstrói todo concurso presente no build**. Ele
descobre de onde cada um veio pelo campo `origem` do manifesto
(`out/site/{slug}/.concurso.json`), que o gerador grava desde a `concurso-publica` 0.14.0:

```
🏗️  Gerando o site — 2 concursos no build:
   [1/2] SEDES_2026
         ✓ <n> páginas
   [2/2] BB_2027_PREVISTO
         ✓ <n> páginas
🚀 Enviando para ...
```

**Manifesto antigo, sem o campo `origem`?** O deploy procura a pasta irmã de
`--concurso-dir` (os concursos moram todos lado a lado no vault) e **ecoa o palpite** —
`(origem deduzida da pasta irmã: …)`. Palpite que não aparece na tela é palpite que ninguém
confere.

**E se a pasta de origem sumiu** (renomeada, vault não montado)? O concurso é republicado
**como está** e o deploy avisa — nomeando o concurso e a data daquele build, no começo e de
novo no fim da saída. Ele não decide sozinho entre publicar conteúdo velho e despublicar
conteúdo bom.

**Para pular a reconstrução dos demais:** `--so-este`. Constrói só o de `--concurso-dir` e
avisa, nomeando os que vão como estão e de quando são.

```bash
./deploy/deploy.sh --concurso-dir <.../SEDES_2026> --so-este
```

> ⚠️ **Não apague o `out/site/` para "forçar" a reconstrução de um só.** O envio é
> `rsync --delete` do diretório inteiro: com apenas um concurso no build, o rsync **remove
> do servidor** todos os outros. Esvaziar o build só é correto quando você realmente quer um
> site de um concurso só — e aí a remoção é o efeito desejado, não um acidente.

O `out/site/` funciona, na prática, como **espelho do que está publicado** — não é cache
descartável.

> **De onde veio esta regra.** O `BB_2027_PREVISTO` foi republicado com um build de véspera
> enquanto se publicava o `SEDES_2026`: sem a ficha das duas fontes, sem o conteúdo do
> Rosenthal, e sem uma linha de erro na saída do comando. Nada quebrou, e é exatamente esse o
> problema — **falha silenciosa**, a classe que este repositório trata como a pior. O
> contorno documentado na ocasião (`rm -rf out/site`) era pior que o defeito: trocava
> publicar conteúdo velho por **despublicar** conteúdo bom. Hoje há suíte
> (`scripts/tests/test_deploy.sh`) que reproduz o caso original.

### Uma mídia dá 403 e as outras abrem

O `rsync -a` preserva a permissão da origem. Arquivo que está `0600` no vault chega
`0600` no servidor, e o nginx do container — que roda com outro usuário — devolve
**403** só naquele arquivo. Aconteceu com um podcast de 41 MB do SEDES enquanto as
outras 85 mídias abriam normalmente.

Desde a correção o deploy sincroniza com `--chmod=D755,F644`, normalizando a
permissão **no destino**: o site é artefato derivado e não deve herdar como o arquivo
acabou salvo no vault. Para conferir que não há resíduo antigo no servidor:

```bash
ssh <user>@<host> "find ${CONCURSOS_DIR:-/opt/concursos}/site -type f ! -perm -o=r | wc -l"
# 0 = nenhum arquivo ilegível para o nginx
```


**"Não resolve o nome"** — falta o registro DNS local (ou a entrada no `hosts`). Teste primeiro pelo IP: `http://IP-DO-SERVIDOR:8099/`.

**Porta ocupada** — o `--setup` confere antes de subir e diz quem está usando. Ocupada pelo **próprio** container do site não conta: é o `--setup` sendo [repetido](#repetir-o---setup-compose-ou-nginxconf-novos), e ele segue. Para trocar, basta a variável; o mapeamento do compose a segue:

```bash
CONCURSOS_PORTA=8100 ./deploy/deploy.sh --setup   # ou fixe em deploy/deploy.env
```

A porta interna do nginx é sempre 80 e não muda. Para ver o que ocupa uma porta no servidor: `ss -ltnp | grep 8099`.

**403 Forbidden** — `site/` está vazio: sem `index.html` e com o autoindex desligado, o nginx recusa a listagem. **Não** é o estado normal depois do `--setup`: ele escreve um `index.html` de espera justamente para você ver uma página em vez deste erro (`deploy.sh`, bloco `PLACEHOLDER`) — e só quando ainda não há `index.html`, nunca por cima de um site publicado. Um 403 na raiz significa que o `--setup` não rodou, ou que algo esvaziou o diretório — um `rsync --delete` a partir de um build vazio, por exemplo. O container está bom — confirme com `curl -s http://concursos.casa:8099/healthz`, que responde `ok` mesmo com o site vazio. A correção é publicar:

```bash
./deploy/deploy.sh --concurso-dir <vault>/30_AREAS/CARREIRA/CONCURSOS/SEDES_2026
```

**403 num endereço com ponto na frente** (`…/sedes_2026/.concurso.json`) — é de propósito. O manifesto que o gerador grava em cada concurso vai junto no `rsync` e traz o caminho absoluto do vault na máquina de quem publicou; o `nginx.conf` nega todo arquivo oculto (`location ~ /\.`). Nenhuma página do site aponta para um.

**Acento virando lixo num `.md` aberto direto no navegador** — o `nginx.conf` declara `charset utf-8` também para markdown; se acontece, o mais provável é o servidor ainda estar com o `nginx.conf` antigo em uso: [repita o `--setup` e reinicie o container](#repetir-o---setup-compose-ou-nginxconf-novos).

**Container reiniciando** — `docker compose logs` no servidor. Se for OOM, aumente `mem_limit` (improvável nesse porte).

**Quer colocar atrás de um proxy depois?** Aponte o proxy para a porta 8099 sem reescrever o caminho, ou mude o mapeamento para `127.0.0.1:8099:80` para o container deixar de ser acessível direto pela rede.

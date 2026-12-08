# Deploy agendado — o site acompanha o vault de hora em hora

O timer roda **no servidor** (o Beelink, onde o vault chega pelo Obsidian Sync e o nginx
serve o site). A cada hora, `deploy.sh --todos --se-mudou`:

1. calcula a impressão do que o site depende: os arquivos dos concursos do vault (caminho,
   tamanho e data), o código (commit e o que não foi commitado) e o dia;
2. se for igual à do último envio, sai sem fazer nada — é o caso da maioria das horas;
3. se mudou, reconstrói **todos os concursos do vault** e copia para a pasta do site, sem
   ssh (`CONCURSOS_LOCAL=1`).

O dia entra na impressão porque "plano em curso" e "faltam N dias" mudam com a data sem o
vault mudar: na virada do dia o site é refeito uma vez.

O deploy manual, de outra máquina, continua igual. Os dois se esperam: o envio roda sob
`flock` em `CONCURSOS_DIR/.deploy.lock`, no servidor, e o build sob `flock` ao lado do
`BUILD_DIR`. Cada máquina tem o próprio build, e o `--todos` é o que impede uma delas de
despublicar o que só a outra tinha construído.

Nada aqui escreve no vault: o build só lê. Por isso não precisa do MCP do Obsidian.

## Instalação (uma vez, no servidor)

```bash
# 1. o clone do repositório
git clone git@github.com:sebagonella/concursos.git ~/concursos

# 2. o destino: este é o servidor
cat > ~/concursos/deploy/deploy.env <<'ENV'
CONCURSOS_LOCAL=1
CONCURSOS_DIR=/opt/docker/concursos
CONCURSOS_HOST=<IP-do-servidor>
CONCURSOS_PORTA=8099
CONCURSOS_VAULT=/caminho/do/vault/30_AREAS/CARREIRA/CONCURSOS
ENV

# 3. o teste, antes do timer: mostra o que mudaria e não copia nada
~/concursos/deploy/deploy.sh --todos --dry-run

# 4. o timer
printf 'CONCURSOS_REPO=%s\n' ~/concursos > ~/.config/concursos-deploy.env
mkdir -p ~/.config/systemd/user
cp ~/concursos/deploy/agendado/concursos-deploy.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now concursos-deploy.timer
```

Para o timer rodar sem sessão aberta no servidor: `loginctl enable-linger $USER` (uma vez).
O usuário precisa estar no grupo `docker`, porque o deploy confere se o container está no
ar.

## Conferir

```bash
systemctl --user list-timers concursos-deploy.timer   # próxima e última execução
journalctl --user -u concursos-deploy -n 40           # a saída do último deploy
```

"Nada mudou desde o último envio" no journal é o caso normal.

## Atualizar o código

O timer **não** atualiza o clone: código novo só roda depois de você decidir. Depois de
um merge, no servidor:

```bash
git -C ~/concursos pull --ff-only
```

O commit novo muda a impressão, e o próximo disparo reconstrói o site com ele.

## Desligar

```bash
systemctl --user disable --now concursos-deploy.timer
```

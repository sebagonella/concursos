#!/usr/bin/env bash
# deploy.sh - Publica o site de estudo no servidor (concursos.casa:8099).
#
# Roda na SUA máquina (onde está o vault). Faz:
#   1. reconstrói TODOS os concursos presentes no build, a partir do vault
#   2. sincroniza os arquivos para o servidor via rsync sobre SSH
#   3. (opcional) sobe/reinicia o container, se ainda não estiver rodando
#
# Deploy é só sincronização de arquivos: o container usa bind mount, então
# NÃO há rebuild de imagem nem restart a cada atualização. O nginx passa a
# servir o conteúdo novo imediatamente.
#
# Por que reconstrói todos: o envio é `rsync --delete` do build INTEIRO, mas o
# `--concurso-dir` nomeia um só. Construir apenas ele republicava os demais com
# o conteúdo da sessão em que foram gerados — sem erro nenhum na saída. Cada
# concurso do build guarda no seu `.concurso.json` a pasta de origem no vault,
# que é o que torna a reconstrução possível.
#
# Uso:
#   ./deploy.sh --concurso-dir "~/vault/30_AREAS/CARREIRA/CONCURSOS/SEDES_2026"
#   ./deploy.sh --concurso-dir <...> --dry-run      # mostra o que mudaria
#   ./deploy.sh --concurso-dir <...> --so-build     # gera local, não envia
#   ./deploy.sh --concurso-dir <...> --so-este      # constrói SÓ este (avisa)
#   ./deploy.sh --concurso-dir <...> --permitir-remocao  # aceita despublicar concurso
#   ./deploy.sh --todos                             # todos os concursos do vault
#                                                   # (CONCURSOS_VAULT ou $VAULT_ROOT)
#   ./deploy.sh --todos --se-mudou                  # só se o vault, o código ou o dia
#                                                   # mudou desde o último envio (timer)
#   ./deploy.sh --setup                             # 1ª vez: sobe o container. Pode ser
#                                                   # repetido para reenviar compose e
#                                                   # nginx.conf: não toca no site publicado
#
# Configuração: precedência ambiente > deploy.env > padrões deste arquivo.
# CONCURSOS_LOCAL=1: roda NO servidor (o Beelink), sem ssh: copia para CONCURSOS_DIR.
#
# Dois deploys ao mesmo tempo (o timer no servidor e um manual noutra máquina) se
# esperam: o envio roda sob `flock` em CONCURSOS_DIR/.deploy.lock, no servidor, e o
# build sob `flock` ao lado do BUILD_DIR.

# shellcheck disable=SC2029
# As variáveis de config (CONCURSOS_DIR, CONCURSOS_PORTA) EXPANDEM no cliente de
# propósito: elas vêm do `deploy.env` local e o servidor não as conhece. Trocar por
# aspas simples quebraria todos os comandos remotos.
set -euo pipefail

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$AQUI/.." && pwd)"
SKILL_DIR="$REPO_ROOT/skills/concurso-publica"

# --- Configuração ------------------------------------------------------------
# Precedência: ambiente > deploy.env > padrões abaixo.
#
# O `deploy.env` era lido com `source` DEPOIS dos padrões, então
# `CONCURSOS_HOST=x ./deploy.sh` era silenciosamente ignorado sempre que a mesma
# chave estivesse no arquivo — o contrário do que o cabeçalho promete, e sem
# nenhum sinal de que a variável fora descartada. Lendo CHAVE=VALOR e definindo
# só o que ainda não veio do ambiente, a promessa passa a valer; de quebra, o
# arquivo de configuração deixa de poder executar shell.
if [[ -f "${DEPLOY_ENV:-$AQUI/deploy.env}" ]]; then
  while IFS= read -r linha || [[ -n "$linha" ]]; do
    linha="${linha%%#*}"
    linha="${linha#"${linha%%[![:space:]]*}"}"
    [[ "$linha" == *=* ]] || continue
    chave="${linha%%=*}"
    chave="${chave%"${chave##*[![:space:]]}"}"
    [[ "$chave" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    if [[ -z "${!chave-}" ]]; then
      valor="${linha#*=}"
      valor="${valor#"${valor%%[![:space:]]*}"}"
      valor="${valor%"${valor##*[![:space:]]}"}"
      if [[ ${#valor} -ge 2 && ( "$valor" == \"*\" || "$valor" == \'*\' ) ]]; then
        valor="${valor:1:${#valor}-2}"
      fi
      printf -v "$chave" '%s' "$valor"
    fi
  done < "${DEPLOY_ENV:-$AQUI/deploy.env}"
fi

# CONCURSOS_* são os nomes atuais; BEELINK_* continuam aceitos por compatibilidade
# com instalações antigas (o servidor mudou de beelink.casa para concursos.casa).
CONCURSOS_HOST="${CONCURSOS_HOST:-${BEELINK_HOST:-concursos.casa}}"
CONCURSOS_USER="${CONCURSOS_USER:-${BEELINK_USER:-${USER:-${LOGNAME:-$(id -un 2>/dev/null || echo root)}}}}"
CONCURSOS_DIR="${CONCURSOS_DIR:-${BEELINK_DIR:-/opt/concursos}}"   # onde vive o compose no servidor
CONCURSOS_PORTA="${CONCURSOS_PORTA:-8099}"                          # porta publicada no host
BUILD_DIR="${BUILD_DIR:-$REPO_ROOT/out/site}"        # saída local do gerador
# onde moram os concursos no vault, para o --todos
CONCURSOS_VAULT="${CONCURSOS_VAULT:-${VAULT_ROOT:+$VAULT_ROOT/30_AREAS/CARREIRA/CONCURSOS}}"
CONCURSOS_LOCAL="${CONCURSOS_LOCAL:-0}"               # 1 = este é o servidor
ESPERA_TRAVA="${ESPERA_TRAVA:-1800}"                  # segundos esperando o outro deploy

CONCURSO_DIR=""
DRY_RUN=0
SO_BUILD=0
SO_ESTE=0
PERMITIR_REMOCAO=0
SETUP=0
TODOS=0
SE_MUDOU=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --concurso-dir) CONCURSO_DIR="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --so-build) SO_BUILD=1; shift ;;
    --so-este) SO_ESTE=1; shift ;;
    --permitir-remocao) PERMITIR_REMOCAO=1; shift ;;
    --setup) SETUP=1; shift ;;
    --todos) TODOS=1; shift ;;
    --se-mudou) SE_MUDOU=1; shift ;;
    # o bloco de ajuda é o cabeçalho até a primeira linha que não é comentário,
    # para não quebrar toda vez que o cabeçalho crescer
    --help|-h) awk 'NR>1 && /^#/{sub(/^# ?/,""); print; next} NR>1{exit}' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "Opção desconhecida: $1"; exit 1 ;;
  esac
done

alvo="$CONCURSOS_USER@$CONCURSOS_HOST"

# Um comando no servidor: por ssh, ou aqui mesmo quando este é o servidor.
no_servidor() {
  if [[ "$CONCURSOS_LOCAL" == "1" ]]; then bash -c "$1"; else ssh "$alvo" "$1"; fi
}

# ---------------------------------------------------------------------------
# --setup: instalação no servidor (copia compose+nginx.conf e sobe)
#
# Feito para a primeira vez, mas tem de aguentar ser REPETIDO — é o único caminho
# que leva um nginx.conf ou um docker-compose.yml novo para o servidor. Antes não
# aguentava, por dois defeitos que se escondiam um atrás do outro:
#   1. a conferência de porta barrava a porta ocupada pelo PRÓPRIO container, então
#      com o site no ar o --setup sempre abortava;
#   2. passando dela (container parado), o placeholder "Site ainda não publicado"
#      era gravado por cima do index.html do site, sem olhar se já havia um.
# ---------------------------------------------------------------------------
if [[ $SETUP -eq 1 ]]; then
  echo "🔧 Preparando o servidor ($alvo:$CONCURSOS_DIR)..."

  # O container do site já está no ar? Em que porta do host? `docker compose port`
  # devolve "IP:porta" do container em execução; sem container, sem compose ou sem
  # a pasta (1ª vez) ele sai com erro e a resposta fica vazia. `concursos` é o nome
  # do serviço no docker-compose.yml ao lado deste script.
  propria=$(ssh "$alvo" "cd '$CONCURSOS_DIR' 2>/dev/null \
    && docker compose port concursos 80 2>/dev/null || true")
  porta_propria="${propria##*:}"                    # "0.0.0.0:8099" -> "8099"
  porta_propria="${porta_propria//[^0-9]/}"
  JA_NO_AR=0
  [[ -n "$porta_propria" && "$porta_propria" != "0" ]] && JA_NO_AR=1

  # A porta é conferida ANTES de subir o container: o `docker compose up` falha com
  # "address already in use", mensagem que não diz quem está ocupando nem o que
  # fazer. Descobrir isso depois custa uma ida ao servidor.
  ocupada=$(ssh "$alvo" "(ss -ltnp 2>/dev/null || netstat -ltnp 2>/dev/null) \
    | grep -E '[:.]${CONCURSOS_PORTA}[[:space:]]' || true")
  if [[ -n "$ocupada" && "$porta_propria" == "$CONCURSOS_PORTA" ]]; then
    # Ocupada por nós mesmos não é conflito: é o --setup sendo repetido.
    echo "   ✓ porta $CONCURSOS_PORTA em uso pelo próprio container do site — seguindo"
  elif [[ -n "$ocupada" ]]; then
    echo "❌ A porta $CONCURSOS_PORTA já está em uso em $CONCURSOS_HOST:" >&2
    # shellcheck disable=SC2001  # prefixar TODA linha da saída
    echo "$ocupada" | sed 's/^/     /' >&2
    echo "" >&2
    echo "   Escolha outra porta e rode de novo:" >&2
    echo "     CONCURSOS_PORTA=8100 ./deploy/deploy.sh --setup" >&2
    echo "   (ou fixe em deploy/deploy.env). O mapeamento do docker-compose.yml" >&2
    echo "   acompanha a variável; a porta interna do nginx (80) não muda." >&2
    exit 1
  fi

  ssh "$alvo" "mkdir -p '$CONCURSOS_DIR/site'"
  scp "$AQUI/docker-compose.yml" "$AQUI/nginx.conf" "$alvo:$CONCURSOS_DIR/"

  # Placeholder enquanto não houver conteúdo. Sem ele, quem abre o navegador entre o
  # --setup e o primeiro deploy leva um "403 Forbidden" cru do nginx: `site/` está
  # vazio, não há index.html e o autoindex é desligado. O 403 não diz nada sobre o
  # que fazer, e parece container quebrado quando o container está perfeito.
  # O `rsync --delete` do deploy remove este arquivo sozinho — ele não existe na
  # origem, e o gerador escreve seu próprio index.html na raiz.
  #
  # SÓ quando não há index.html: gravado sem olhar, ele trocava a página inicial de
  # um site já publicado por "falta publicar" até o deploy seguinte. O `test -e`
  # responde 0 (existe) ou 1 (não existe); qualquer outra coisa é o ssh ou o
  # servidor falhando, e "não sei" não pode ser lido como "não existe".
  rc_index=0
  ssh "$alvo" "test -e '$CONCURSOS_DIR/site/index.html'" || rc_index=$?
  if [[ $rc_index -gt 1 ]]; then
    echo "❌ Não consegui verificar se já há site em $alvo:$CONCURSOS_DIR/site (ssh saiu com $rc_index)." >&2
    echo "   Nada foi gravado em site/. Rode o --setup de novo quando o servidor responder." >&2
    exit 1
  fi
  SITE_PRESERVADO=0
  if [[ $rc_index -eq 0 ]]; then
    SITE_PRESERVADO=1
    echo "   ✓ já há site publicado em $CONCURSOS_DIR/site — index.html preservado"
  else
    ssh "$alvo" "cat > '$CONCURSOS_DIR/site/index.html'" <<'PLACEHOLDER'
<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Site ainda não publicado</title>
<style>
  body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
       background:#EDEDE8;color:#23262E;line-height:1.65;margin:0;
       display:grid;place-items:center;min-height:100vh;padding:1.5rem}
  main{background:#F7F7F4;border:1px solid #DFDFD8;border-radius:3px;
       padding:2rem 2.25rem;max-width:34rem}
  h1{font-family:Palatino,Georgia,serif;font-size:1.6rem;margin:0 0 .5rem}
  code{background:#E8ECF8;padding:.15em .4em;border-radius:2px;font-size:.9em}
  pre{background:#101425;color:#E7ECFA;padding:1rem;border-radius:3px;
      overflow-x:auto;font-size:.82rem}
  p{margin:0 0 1rem}
  @media (prefers-color-scheme: dark){
    body{background:#14161C;color:#E4E7EE}
    main{background:#1B1E26;border-color:#2E323D}
    code{background:#232838}
  }
</style></head><body><main>
<h1>Site ainda não publicado</h1>
<p>O container está no ar — este arquivo é a prova. Só falta o conteúdo:
o <code>--setup</code> cria a pasta vazia, e o material vem do deploy.</p>
<pre>./deploy/deploy.sh --concurso-dir &lt;vault&gt;/30_AREAS/CARREIRA/CONCURSOS/SEDES_2026</pre>
<p>Rode na máquina que tem o vault. Esta página desaparece no primeiro deploy.</p>
</main></body></html>
PLACEHOLDER
  fi
  # o compose lê este .env sozinho; é o que faz CONCURSOS_PORTA valer de fato
  ssh "$alvo" "printf 'CONCURSOS_PORTA=%s\n' '$CONCURSOS_PORTA' > '$CONCURSOS_DIR/.env'"
  echo "🐳 Subindo o container na porta $CONCURSOS_PORTA..."
  ssh "$alvo" "cd '$CONCURSOS_DIR' && docker compose up -d"
  echo ""
  ssh "$alvo" "cd '$CONCURSOS_DIR' && docker compose ps"
  echo ""
  echo "✅ Container no ar em http://$CONCURSOS_HOST:$CONCURSOS_PORTA/"
  echo "   Teste:  curl -I http://$CONCURSOS_HOST:$CONCURSOS_PORTA/healthz"
  echo ""
  if [[ $SITE_PRESERVADO -eq 1 ]]; then
    echo "👉 O site já publicado foi preservado: o --setup não mexe em site/ quando há"
    echo "   index.html. Para atualizar o conteúdo, o caminho continua sendo o deploy."
  else
    echo "👉 Falta publicar o conteúdo — o setup criou a pasta vazia:"
    echo "     ./deploy/deploy.sh --concurso-dir <vault>/30_AREAS/CARREIRA/CONCURSOS/SEDES_2026"
  fi
  if [[ $JA_NO_AR -eq 1 ]]; then
    # `up -d` só recria o container quando o COMPOSE muda. O nginx.conf entra por
    # bind mount e o nginx o lê uma vez, ao subir: reenviado e não recarregado, o
    # arquivo novo fica no disco e o antigo segue valendo — sem erro nenhum.
    echo ""
    echo "⚠️  O container já estava no ar. O 'docker compose up -d' só o recria se o"
    echo "   docker-compose.yml mudou; um nginx.conf novo foi copiado, mas só passa a"
    echo "   valer quando o container reiniciar (o site sai do ar por um instante):"
    echo "     ssh $alvo \"cd '$CONCURSOS_DIR' && docker compose restart\""
  fi
  echo ""
  echo "   Se ainda não resolver o nome, aponte concursos.casa para o IP do"
  echo "   servidor no seu DNS local (ou no /etc/hosts das máquinas da casa)."
  exit 0
fi

# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
# --todos: o alvo é cada concurso do vault (pasta com .meta.json), não só o do build.
# É o que deixa o deploy rodar de duas máquinas: o build de cada uma só conhece o que
# ela já construiu, e o `rsync --delete` despublicaria o resto (a guarda abaixo barra).
TODOS_DO_VAULT=()
if [[ $TODOS -eq 1 ]]; then
  if [[ -n "$CONCURSO_DIR" || $SO_ESTE -eq 1 ]]; then
    echo "❌ --todos não combina com --concurso-dir nem com --so-este." >&2
    exit 1
  fi
  CONCURSOS_VAULT="${CONCURSOS_VAULT/#\~/$HOME}"
  if [[ -z "$CONCURSOS_VAULT" || ! -d "$CONCURSOS_VAULT" ]]; then
    echo "❌ --todos: pasta dos concursos não encontrada (${CONCURSOS_VAULT:-vazia})." >&2
    echo "   Defina CONCURSOS_VAULT (ou VAULT_ROOT) no ambiente ou no deploy.env." >&2
    exit 1
  fi
  for d in "$CONCURSOS_VAULT"/*/; do
    d="${d%/}"
    [[ -f "$d/.meta.json" ]] || continue
    case "$(basename "$d")" in _*|.*) continue ;; esac
    TODOS_DO_VAULT+=("$(cd "$d" && pwd)")
  done
  if ! ((${#TODOS_DO_VAULT[@]})); then
    echo "❌ --todos: nenhum concurso (pasta com .meta.json) em $CONCURSOS_VAULT." >&2
    exit 1
  fi
  CONCURSO_DIR="${TODOS_DO_VAULT[0]}"
fi

if [[ -z "$CONCURSO_DIR" ]]; then
  echo "❌ Faltou --concurso-dir (a pasta do concurso no vault)."
  echo "   Ex: ./deploy.sh --concurso-dir ~/vault/30_AREAS/CARREIRA/CONCURSOS/SEDES_2026"
  exit 1
fi

CONCURSO_DIR="${CONCURSO_DIR/#\~/$HOME}"
if [[ ! -d "$CONCURSO_DIR" ]]; then
  echo "❌ Pasta do concurso não encontrada: $CONCURSO_DIR"
  exit 1
fi

# path absoluto: a origem vai gravada no manifesto e será relida noutro momento,
# possivelmente de outro diretório de trabalho
CONCURSO_DIR="$(cd "$CONCURSO_DIR" && pwd)"
CONCURSO_NOME="$(basename "$CONCURSO_DIR")"
CONCURSOS_PAI="$(dirname "$CONCURSO_DIR")"
echo "📚 Concurso: $CONCURSO_NOME"

if ! command -v python3 &> /dev/null; then
  echo "❌ python3 não encontrado."; exit 1
fi

mkdir -p "$BUILD_DIR"

# Um build por vez neste BUILD_DIR (o timer e um manual na mesma máquina). A trava fica
# ao lado, não dentro: o conteúdo do BUILD_DIR vai inteiro para o servidor.
exec 9>"${BUILD_DIR%/}.lock"
if ! flock -w "$ESPERA_TRAVA" 9; then
  echo "❌ Outro deploy está usando $BUILD_DIR há mais de ${ESPERA_TRAVA}s. Nada foi feito." >&2
  exit 1
fi

if [[ ! -f "$SKILL_DIR/scripts/site_builder.py" ]]; then
  echo "❌ site_builder.py não encontrado em $SKILL_DIR/scripts/."
  echo "   O repositório parece incompleto — confira a instalação das skills."
  exit 1
fi

# ---------------------------------------------------------------------------
# Plano de builds
#
# O envio é `rsync --delete` do BUILD INTEIRO, então tudo que está em
# $BUILD_DIR vai para o servidor — inclusive concurso construído semanas atrás.
# Aqui se descobre o que existe no build e de onde cada um veio, para
# reconstruir todos antes de enviar.
# ---------------------------------------------------------------------------
NOMES=("$CONCURSO_NOME")          # o alvo primeiro: falha rápido no que se veio fazer
ORIGENS=("$CONCURSO_DIR")
DEDUZIDAS=("")
DATAS=("")                         # data do build anterior, para o aviso do --so-este
for d in "${TODOS_DO_VAULT[@]:1}"; do
  [[ -n "$d" ]] || continue
  NOMES+=("$(basename "$d")"); ORIGENS+=("$d"); DEDUZIDAS+=(""); DATAS+=("")
done
ORFAOS=()                          # "nome<TAB>data do build" — republicados como estão

while IFS=$'\t' read -r m_nome m_origem m_data; do
  [[ -n "$m_nome" ]] || continue
  [[ " ${NOMES[*]} " == *" $m_nome "* ]] && continue

  origem="$m_origem"
  deduzida=""
  if [[ -z "$origem" || ! -d "$origem" ]]; then
    # Manifesto antigo (gerado antes de o campo existir) ou pasta que mudou de
    # lugar. Os concursos moram todos lado a lado, então a irmã é um palpite
    # bom — mas palpite ECOADO, nunca silencioso: é a mesma razão pela qual o
    # repo ecoa slug derivado sempre, e não só quando parece suspeito.
    if [[ -d "$CONCURSOS_PAI/$m_nome" ]]; then
      origem="$CONCURSOS_PAI/$m_nome"
      deduzida="sim"
    else
      origem=""
    fi
  fi

  if [[ -n "$origem" ]]; then
    NOMES+=("$m_nome"); ORIGENS+=("$origem"); DEDUZIDAS+=("$deduzida")
    DATAS+=("${m_data:-?}")
  else
    ORFAOS+=("$m_nome"$'\t'"${m_data:-?}")
  fi
done < <(python3 - "$BUILD_DIR" <<'PY'
import json, sys
from pathlib import Path

for man in sorted(Path(sys.argv[1]).glob("*/.concurso.json")):
    try:
        d = json.loads(man.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        continue
    print("\t".join(str(d.get(c) or "") for c in ("concurso", "origem", "gerado_em")))
PY
)

# O aviso dos órfãos é montado uma vez e impresso DUAS: aqui e no bloco final.
# Órfão não bloqueia o deploy (é republicado como está), e aviso que aparece só
# no meio de uma saída longa é aviso que não se lê.
AVISO_ORFAOS=""
if [[ ${#ORFAOS[@]} -gt 0 ]]; then
  AVISO_ORFAOS="⚠️  ${#ORFAOS[@]} concurso(s) do build não puderam ser reconstruídos e vão"$'\n'
  AVISO_ORFAOS+="   para o servidor COMO ESTÃO — a pasta de origem no vault não foi encontrada:"$'\n'
  for o in "${ORFAOS[@]}"; do
    IFS=$'\t' read -r o_nome o_data <<< "$o"
    AVISO_ORFAOS+="     • $o_nome — build de $o_data"$'\n'
  done
  AVISO_ORFAOS+="   Procurei em $CONCURSOS_PAI/<nome>. Se a pasta foi renomeada, publique-a"$'\n'
  AVISO_ORFAOS+="   com --concurso-dir para o build voltar a acompanhar o vault."
  echo ""
  echo "$AVISO_ORFAOS"
fi

if [[ $SO_ESTE -eq 1 && ${#NOMES[@]} -gt 1 ]]; then
  echo ""
  echo "⚠️  --so-este: construindo apenas $CONCURSO_NOME. Os demais serão enviados"
  echo "   com o conteúdo que já está no build:"
  for i in "${!NOMES[@]}"; do
    [[ $i -eq 0 ]] && continue
    echo "     • ${NOMES[$i]} — build de ${DATAS[$i]}"
  done
  NOMES=("${NOMES[0]}"); ORIGENS=("${ORIGENS[0]}"); DEDUZIDAS=("${DEDUZIDAS[0]}")
fi

# ---------------------------------------------------------------------------
# --se-mudou: a impressão do que o site depende. Os arquivos dos concursos (caminho,
# tamanho, data), o código (commit e o que não foi commitado) e o DIA, porque o "plano
# em curso" e o "faltam N dias" mudam com a data sem o vault mudar. Igual à do último
# envio: nada a fazer. Fica ao lado do BUILD_DIR, que vai inteiro para o servidor.
# ---------------------------------------------------------------------------
IMPRESSAO_ARQ="${BUILD_DIR%/}.impressao"
IMPRESSAO=""
if [[ $SE_MUDOU -eq 1 ]]; then
  IMPRESSAO="$(python3 - "$REPO_ROOT" "$CONCURSOS_HOST" "$CONCURSOS_DIR" "${ORIGENS[@]}" <<'PY'
import hashlib, os, subprocess, sys
from datetime import date
repo, host, dest, origens = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
h = hashlib.sha256()
h.update(f"{date.today().isoformat()}|{host}|{dest}\n".encode())
for cmd in (["git", "rev-parse", "HEAD"], ["git", "status", "--porcelain"]):
    r = subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    h.update((r.stdout if r.returncode == 0 else "sem-git").encode())
for o in sorted(origens):
    for raiz, dirs, arqs in os.walk(o):
        dirs.sort()
        for a in sorted(arqs):
            p = os.path.join(raiz, a)
            try:
                st = os.stat(p)
            except OSError:
                continue
            h.update(f"{os.path.relpath(p, os.path.dirname(o))}|{st.st_size}|{st.st_mtime_ns}\n".encode())
print(h.hexdigest())
PY
)"
  if [[ -f "$IMPRESSAO_ARQ" && "$(cat "$IMPRESSAO_ARQ")" == "$IMPRESSAO" ]]; then
    echo "✅ Nada mudou desde o último envio (vault, código e dia iguais). Nada foi feito."
    exit 0
  fi
fi

# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
echo ""
if [[ ${#NOMES[@]} -gt 1 ]]; then
  echo "🏗️  Gerando o site — ${#NOMES[@]} concursos no build:"
else
  echo "🏗️  Gerando o site..."
fi

for i in "${!NOMES[@]}"; do
  nome="${NOMES[$i]}"
  origem="${ORIGENS[$i]}"
  rotulo="   [$((i + 1))/${#NOMES[@]}] $nome"
  [[ -n "${DEDUZIDAS[$i]}" ]] && rotulo+=" (origem deduzida da pasta irmã: $origem)"
  echo "$rotulo"

  # stdout capturado (é o JSON do gerador); stderr segue para o terminal, porque
  # é por ali que saem os avisos de rótulo fora do template — que não podem se
  # perder em silêncio
  if ! saida="$(python3 "$SKILL_DIR/scripts/site_builder.py" \
        --concurso-dir "$origem" --out "$BUILD_DIR")"; then
    echo "❌ Falhou ao construir $nome (origem: $origem)." >&2
    exit 1
  fi
  paginas="$(printf '%s' "$saida" | grep -o '"paginas": *[0-9]*' | grep -o '[0-9]*' || true)"
  echo "         ✓ ${paginas:-?} páginas"
done

TAM="$(du -sh "$BUILD_DIR" 2>/dev/null | cut -f1)"
echo "   ✓ site em $BUILD_DIR ($TAM)"

if [[ $SO_BUILD -eq 1 ]]; then
  echo "✅ Build local concluído (--so-build: nada foi enviado)."
  [[ -n "$AVISO_ORFAOS" ]] && { echo ""; echo "$AVISO_ORFAOS"; }
  exit 0
fi

# ---------------------------------------------------------------------------
# Deploy (rsync)
# ---------------------------------------------------------------------------
if ! command -v rsync &> /dev/null; then
  echo "❌ rsync não encontrado. Instale: sudo apt install rsync"
  exit 1
fi

# --chmod normaliza a permissao NO DESTINO. Sem ele, o `-a` preserva a permissao
# da origem, e arquivo que esta 0600 no vault chega 0600 no servidor — o nginx do
# container roda com outro usuario e devolve 403. Aconteceu de verdade: um podcast
# de 41 MB do SEDES ficou inacessivel no site enquanto as outras 85 midias abriam,
# porque so aquele arquivo estava 0600 na origem.
# O site e artefato DERIVADO: a permissao dele nao deve depender de como o arquivo
# acabou salvo no vault.
RSYNC_OPTS=(-az --delete "--chmod=D755,F644" --human-readable --info=stats1)
[[ $DRY_RUN -eq 1 ]] && RSYNC_OPTS+=(--dry-run --itemize-changes)

# ---------------------------------------------------------------------------
# Guarda: o envio é `rsync --delete`, então build menor DESPUBLICA concurso
#
# Até aqui isto era só um comentário — e a regra mais cara do projeto existia
# apenas como prosa. O caminho para o acidente é curto e plausível: apagar o
# `out/site/` "para forçar um build limpo" faz o plano de builds descobrir zero
# manifestos, construir só o alvo, e o `--delete` remover TODOS os outros
# concursos do servidor. Sem erro, sem pergunta.
#
# A verificação é barata: contar as pastas de concurso dos dois lados. O script
# nunca escolhe sozinho entre publicar velho e despublicar bom.
# ---------------------------------------------------------------------------
mapfile -t NO_BUILD < <(find "$BUILD_DIR" -mindepth 1 -maxdepth 1 -type d \
                          -not -name assets -printf '%f\n' 2>/dev/null | sort)

# A listagem do servidor é capturada ANTES do mapfile, e o status do ssh conferido.
# Ela vinha de `mapfile < <(ssh … 2>/dev/null | sort)`: substituição de processo
# não propaga status (e o `| sort` o esconderia de qualquer jeito), então ssh fora
# do ar, pasta inexistente ou `find` sem `-printf` davam todos a mesma lista VAZIA.
# Com o servidor "sem nada", nada sumiria — e o `rsync --delete` seguia sem guarda,
# justamente no caso em que ela não tinha como saber. Sem resposta, não há envio:
# nem com --permitir-remocao, que autoriza remover o que a lista MOSTROU.
# O `2>/dev/null` remoto também saiu: o motivo da falha tem de chegar à tela.
if ! listagem="$(no_servidor \
     "find '$CONCURSOS_DIR/site' -mindepth 1 -maxdepth 1 -type d -not -name assets -printf '%f\n'")"; then
  echo "" >&2
  echo "❌ ABORTADO: não consegui listar os concursos publicados em" >&2
  echo "   $alvo:$CONCURSOS_DIR/site — e sem essa lista não dá para saber o que o" >&2
  echo "   'rsync --delete' removeria. Nada foi enviado." >&2
  echo "" >&2
  echo "   Confira o acesso:   ssh $alvo \"ls '$CONCURSOS_DIR/site'\"" >&2
  echo "   Se a pasta ainda não existe, é a primeira vez: ./deploy/deploy.sh --setup" >&2
  exit 1
fi
NO_SERVIDOR=()
# `printf '%s\n' ""` emite uma linha em branco: sem o teste, servidor vazio viraria
# NO_SERVIDOR=("") — comprimento 1, a mesma armadilha do install.sh
if [[ -n "$listagem" ]]; then
  mapfile -t NO_SERVIDOR < <(printf '%s\n' "$listagem" | sort)
fi

SUMIRIAM=()
for c in "${NO_SERVIDOR[@]}"; do
  [[ -n "$c" ]] || continue
  achou=0
  for b in "${NO_BUILD[@]}"; do [[ "$b" == "$c" ]] && { achou=1; break; }; done
  [[ $achou -eq 0 ]] && SUMIRIAM+=("$c")
done

if ((${#SUMIRIAM[@]})) && [[ $PERMITIR_REMOCAO -eq 0 ]]; then
  echo "" >&2
  echo "❌ ABORTADO: o envio removeria ${#SUMIRIAM[@]} concurso(s) do servidor." >&2
  for c in "${SUMIRIAM[@]}"; do echo "     · $c" >&2; done
  echo "" >&2
  echo "   O envio é 'rsync --delete' do build inteiro, e estes estão no servidor" >&2
  echo "   mas NÃO no build ($BUILD_DIR)." >&2
  echo "" >&2
  echo "   Provável causa: o out/site/ foi apagado. Ele é espelho do que está" >&2
  echo "   publicado, não cache descartável — reconstrua os concursos que faltam" >&2
  echo "   em vez de esvaziá-lo." >&2
  echo "" >&2
  echo "   Se a remoção é mesmo intencional: --permitir-remocao" >&2
  exit 1
fi
if ((${#SUMIRIAM[@]})); then
  echo "⚠️  --permitir-remocao: ${#SUMIRIAM[@]} concurso(s) serão REMOVIDOS do servidor:"
  for c in "${SUMIRIAM[@]}"; do echo "     · $c"; done
fi

# O envio roda sob a trava do servidor: o rsync do outro lado é chamado por `flock`
# (`--rsync-path`), e aqui, quando este é o servidor, o próprio rsync.
TRAVA="$CONCURSOS_DIR/.deploy.lock"
# a barra final em "$BUILD_DIR/" é essencial: envia o CONTEÚDO, não a pasta
if [[ "$CONCURSOS_LOCAL" == "1" ]]; then
  echo "🚀 Copiando para $CONCURSOS_DIR/site/ (este é o servidor) ..."
  flock -w "$ESPERA_TRAVA" "$TRAVA" rsync "${RSYNC_OPTS[@]}" "$BUILD_DIR/" "$CONCURSOS_DIR/site/"
else
  echo "🚀 Enviando para $alvo:$CONCURSOS_DIR/site/ ..."
  rsync "${RSYNC_OPTS[@]}" --rsync-path="flock -w $ESPERA_TRAVA '$TRAVA' rsync" \
    "$BUILD_DIR/" "$alvo:$CONCURSOS_DIR/site/"
fi

if [[ $DRY_RUN -eq 1 ]]; then
  echo ""
  echo "✅ Dry-run concluído — nada foi alterado no servidor."
  [[ -n "$AVISO_ORFAOS" ]] && { echo ""; echo "$AVISO_ORFAOS"; }
  exit 0
fi

# Container roda? (bind mount: não precisa restart, mas avisa se estiver parado)
if no_servidor "cd '$CONCURSOS_DIR' && docker compose ps --status running -q" | grep -q .; then
  echo "   ✓ container rodando — conteúdo novo já está sendo servido"
else
  echo "   ⚠️  container parado. Subindo..."
  no_servidor "cd '$CONCURSOS_DIR' && docker compose up -d"
fi
# só depois do envio: um envio que falhou não pode valer como "nada mudou"
[[ -n "$IMPRESSAO" ]] && printf '%s\n' "$IMPRESSAO" > "$IMPRESSAO_ARQ"

echo ""
echo "✅ Deploy concluído — ${#NOMES[@]} concurso(s) reconstruído(s) e publicado(s):"
for nome in "${NOMES[@]}"; do
  echo "     • $nome"
done
echo "   http://$CONCURSOS_HOST:$CONCURSOS_PORTA/"

# repetido de propósito: no meio de uma saída longa, o aviso do começo já rolou
# para fora da tela quando o deploy termina
[[ -n "$AVISO_ORFAOS" ]] && { echo ""; echo "$AVISO_ORFAOS"; }
exit 0

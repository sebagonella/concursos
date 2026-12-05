#!/usr/bin/env bash
# install.sh - Instalador único do projeto concursos-vault-skills
#
# Descobre automaticamente todas as skills em skills/ e as instala no Claude Code.
# Skills novas não exigem edição deste script.
#
# O destino padrão é LOCAL ao projeto: <raiz do repositório>/.claude/. A raiz é
# deduzida da posição deste script, não do diretório de onde ele é chamado.
# Instalar em ~/.claude/ (que é dividido com todos os outros projetos) só com
# --global explícito.
#
# Uso:
#   bash scripts/install.sh                        # todas, em <repo>/.claude/ (padrão)
#   bash scripts/install.sh --only concurso-prep   # apenas uma skill
#   bash scripts/install.sh --uninstall            # remove as skills E os subagents
#   bash scripts/install.sh --uninstall --only X   # remove só a X e os subagents dela
#   bash scripts/install.sh --list                 # lista as skills disponíveis
#   bash scripts/install.sh --global               # em ~/.claude/, para todos os projetos
#   bash scripts/install.sh --local                # aceito por compatibilidade: já é o padrão
#
# --global vale também para --uninstall: é como se remove uma instalação antiga
# feita em ~/.claude/ (`--global --uninstall`).

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_DIR="$REPO_ROOT/skills"

# O padrão já foi "global", e `--local` gravava em `.claude` relativo ao diretório
# CORRENTE. Somadas, as duas coisas davam três destinos possíveis para o mesmo
# comando — `~/.claude/`, a raiz do repo ou a subpasta de onde se chamou —, e já
# apareceu um `deploy/.claude/` de 1,3 MB com as skills carregadas em duplicata.
# Hoje são dois, ambos absolutos, e o que escreve fora do projeto exige a flag.
MODE="local"
PEDIU_LOCAL=0
ACTION="install"
ONLY=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --local) PEDIU_LOCAL=1; shift ;;
    --global) MODE="global"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --list) ACTION="list"; shift ;;
    --only)
      # Vazio aqui não pode virar "todas": `--uninstall --only "$var"` com a
      # variável vazia desinstalava tudo — a mesma família do array vazio que
      # levou `skills/` inteiro para o `rm -rf`.
      if [[ -z "${2:-}" ]]; then
        echo "❌ --only exige o nome da skill (use --list para ver as disponíveis)" >&2
        exit 1
      fi
      ONLY="$2"; shift 2
      ;;
    --help|-h)
      # o bloco de ajuda é o cabeçalho até a primeira linha que não é comentário:
      # com intervalo fixo de linhas, o `set -euo pipefail` já saía junto
      awk 'NR>1 && /^#/{sub(/^# ?/,""); print; next} NR>1{exit}' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *) echo "Opção desconhecida: $1 (use --help)"; exit 1 ;;
  esac
done

# Contradição não se resolve em silêncio — muito menos a favor do `~/.claude`.
if [[ "$MODE" == "global" && $PEDIU_LOCAL -eq 1 ]]; then
  echo "❌ --local e --global são excludentes: escolha um destino." >&2
  exit 1
fi

# Descobrir skills: toda subpasta de skills/ que tenha SKILL.md
#
# O `((${#encontradas[@]}))` não é zelo: `printf '%s\n' "${vazio[@]}"` imprime UMA
# LINHA EM BRANCO, porque o formato é aplicado uma vez mesmo sem argumento. O
# mapfile then devolvia `SKILLS=("")` — comprimento 1 —, o guarda de `-eq 0` logo
# abaixo nunca disparava, e o laço de instalação montava
# `destino="$CLAUDE_DIR/skills/"` e executava `rm -rf` NELE: o diretório inteiro,
# incluindo skills de outros projetos que dividem o mesmo `~/.claude/`.
descobrir_skills() {
  local encontradas=()
  for d in "$SKILLS_DIR"/*/; do
    [[ -f "${d}SKILL.md" ]] || continue
    encontradas+=("$(basename "$d")")
  done
  ((${#encontradas[@]})) && printf '%s\n' "${encontradas[@]}"
}

mapfile -t SKILLS < <(descobrir_skills)

if [[ ${#SKILLS[@]} -eq 0 ]]; then
  echo "❌ Nenhuma skill encontrada em $SKILLS_DIR"
  exit 1
fi

if [[ -n "$ONLY" ]]; then
  # `==` com glob, não `=~`: o comportamento é o mesmo (trecho quotado no RHS de
  # `=~` já casa literal desde o bash 3.2), mas aqui a intenção fica explícita em
  # vez de depender dessa sutileza — e o shellcheck para de avisar sobre ela.
  if [[ " ${SKILLS[*]} " != *" $ONLY "* ]]; then
    echo "❌ Skill '$ONLY' não encontrada. Disponíveis: ${SKILLS[*]}"
    exit 1
  fi
  SKILLS=("$ONLY")
fi

# --list
if [[ "$ACTION" == "list" ]]; then
  echo "Skills disponíveis neste repositório:"
  for s in "${SKILLS[@]}"; do
    ver=$(grep -m1 '^version:' "$SKILLS_DIR/$s/SKILL.md" 2>/dev/null | sed 's/version: *//' || echo "?")
    echo "  - $s (v$ver)"
  done
  exit 0
fi

# Destino — sempre absoluto. O local ancora na raiz do repositório (ver MODE).
if [[ "$MODE" == "global" ]]; then
  CLAUDE_DIR="$HOME/.claude"
else
  CLAUDE_DIR="$REPO_ROOT/.claude"
fi

# --uninstall
if [[ "$ACTION" == "uninstall" ]]; then
  for s in "${SKILLS[@]}"; do
    [[ -n "$s" ]] || continue   # nome vazio => alvo é o diretório pai; ver descobrir_skills
    alvo="$CLAUDE_DIR/skills/$s"
    if [[ -d "$alvo" ]]; then
      rm -rf "$alvo"
      echo "🗑️  Removida: $s"
    fi
  done

  # Os subagents são instalados em $CLAUDE_DIR/agents/ (fora de skills/), e o
  # uninstall não os removia: sobravam 5 arquivos apontando para skills que não
  # existiam mais. Remove APENAS os que este repositório instala — comparando
  # pelo nome com skills/*/agents/ — para nunca apagar agent de outro projeto
  # que divida o mesmo diretório.
  #
  # E só os das skills SENDO desinstaladas: o laço varria `skills/*/agents/*.md`
  # sem olhar o `--only`, então `--uninstall --only <skill sem subagent>` levava
  # embora os cinco da concurso-prep, que seguia instalada e sem ter a quem delegar.
  n_agents=0
  for s in "${SKILLS[@]}"; do
    [[ -n "$s" ]] || continue   # nome vazio => o glob vira skills//agents; ver descobrir_skills
    for origem_agent in "$SKILLS_DIR/$s"/agents/*.md; do
      [[ -f "$origem_agent" ]] || continue
      alvo_agent="$CLAUDE_DIR/agents/$(basename "$origem_agent")"
      if [[ -f "$alvo_agent" ]]; then
        rm -f "$alvo_agent"
        n_agents=$((n_agents + 1))
      fi
    done
  done
  [[ $n_agents -gt 0 ]] && echo "🗑️  $n_agents subagent(s) removido(s) de $CLAUDE_DIR/agents/"

  echo "✅ Desinstalação concluída ($MODE: $CLAUDE_DIR)."
  exit 0
fi

# ---------------------------------------------------------------------------
# Instalação
# ---------------------------------------------------------------------------
echo "📦 Instalando skills do projeto ($MODE: $CLAUDE_DIR)..."
echo ""

# Pré-requisitos comuns
echo "🔍 Verificando pré-requisitos..."
if ! command -v python3 &> /dev/null; then
  echo "❌ python3 não encontrado. Instale Python 3.10+."
  exit 1
fi
PYV=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "   python3 $PYV ✓"

if ! command -v pdftotext &> /dev/null; then
  echo "   ⚠️  pdftotext ausente (necessário para ler editais e livros em PDF)"
  echo "      Linux: sudo apt install poppler-utils | macOS: brew install poppler"
else
  echo "   pdftotext ✓"
fi

if ! python3 -c "import reportlab" &> /dev/null; then
  echo "   ℹ️  reportlab ausente (usado para gerar leis em PDF; o .md continua funcionando)"
  echo "      Instale com: pip install -r skills/concurso-prep/requirements.txt"
else
  echo "   reportlab ✓"
fi

if ! command -v tesseract &> /dev/null; then
  echo "   ℹ️  tesseract ausente (opcional — só para livros em PDF escaneado)"
fi
echo ""

mkdir -p "$CLAUDE_DIR/skills"

for s in "${SKILLS[@]}"; do
  [[ -n "$s" ]] || continue   # nome vazio => destino é o diretório pai; ver descobrir_skills
  origem="$SKILLS_DIR/$s"
  destino="$CLAUDE_DIR/skills/$s"
  ver=$(grep -m1 '^version:' "$origem/SKILL.md" 2>/dev/null | sed 's/version: *//' || echo "?")

  echo "📋 $s (v$ver)"
  rm -rf "$destino"
  mkdir -p "$destino"

  cp "$origem/SKILL.md" "$destino/"
  [[ -f "$origem/README.md" ]] && cp "$origem/README.md" "$destino/"
  [[ -f "$origem/CHANGELOG.md" ]] && cp "$origem/CHANGELOG.md" "$destino/"
  # CONVENCOES.md é o motivo de as regras terem saído do CLAUDE.md da raiz: elas
  # carregam JUNTO com a skill, quando são relevantes. Sem esta linha o arquivo
  # ficaria só no repositório e a mudança teria sido pura perda.
  [[ -f "$origem/CONVENCOES.md" ]] && cp "$origem/CONVENCOES.md" "$destino/"
  [[ -f "$origem/requirements.txt" ]] && cp "$origem/requirements.txt" "$destino/"
  [[ -d "$origem/assets" ]] && cp -r "$origem/assets" "$destino/"
  [[ -d "$origem/scripts" ]] && cp -r "$origem/scripts" "$destino/"
  [[ -d "$origem/examples" ]] && cp -r "$origem/examples" "$destino/"

  # Subagents (a concurso-prep tem 5) vão para o diretório de agents do Claude Code
  if [[ -d "$origem/agents" ]]; then
    mkdir -p "$CLAUDE_DIR/agents"
    cp "$origem/agents"/*.md "$CLAUDE_DIR/agents/" 2>/dev/null || true
    agentes=("$origem/agents"/*.md)
    n_agents=${#agentes[@]}
    echo "   ↳ $n_agents subagent(s) instalado(s) em $CLAUDE_DIR/agents/"
  fi

  chmod +x "$destino/scripts/"*.py 2>/dev/null || true
  chmod +x "$destino/scripts/tests/"*.py 2>/dev/null || true

  # Smoke test da skill recém-instalada
  if [[ -f "$destino/scripts/tests/test_smoke.py" ]]; then
    if python3 "$destino/scripts/tests/test_smoke.py" > /dev/null 2>&1; then
      echo "   ↳ smoke tests ✓"
    else
      echo "   ↳ ⚠️  smoke tests falharam — verifique o Python e a cópia dos arquivos"
    fi
  fi

  # Limpar caches gerados pelos testes
  find "$destino" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
  echo ""
done

echo "✅ Instalação concluída em $CLAUDE_DIR/skills/"
echo ""
echo "⚠️  Reinicie a sessão do Claude Code para carregar as versões novas."
echo "   (As skills são lidas no início da sessão; uma sessão aberta pode manter cache.)"
echo ""
echo "Skills instaladas: ${SKILLS[*]}"

#!/usr/bin/env bash
# test-all.sh - Roda os smoke tests de todas as skills do repositório.
#
# Uso:
#   bash scripts/test-all.sh
#   bash scripts/test-all.sh --only concurso-prep   # só as suítes Python dessa skill
#                                                   # (as de shell rodam sempre)

set -uo pipefail   # sem -e: queremos rodar TODAS as suítes mesmo se uma falhar

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_DIR="$REPO_ROOT/skills"
# `ONLY` só é preenchido pela flag. Antes ele lia `$2` incondicionalmente, então
# `test-all.sh foo bar` filtrava por "bar" em silêncio — argumento errado virando
# filtro é a forma mais fácil de rodar menos teste do que se pensa ter rodado.
ONLY=""
if [[ "${1:-}" == "--only" ]]; then
  ONLY="${2:-}"
  [[ -n "$ONLY" ]] || { echo "❌ --only exige o nome da skill" >&2; exit 1; }
  # `--only a b` rodava a `a` e descartava a `b` calado — a mesma armadilha acima
  if [[ $# -gt 2 ]]; then
    echo "❌ argumento sobrando depois de '--only $ONLY': $3 (uma skill por vez)" >&2
    exit 1
  fi
elif [[ $# -gt 0 ]]; then
  echo "❌ argumento desconhecido: $1 (use --only <skill>)" >&2
  exit 1
fi

# Skill = subpasta de skills/ com SKILL.md (a mesma regra do install.sh).
VALIDAS=()
for d in "$SKILLS_DIR"/*/; do
  [[ -f "${d}SKILL.md" ]] || continue
  VALIDAS+=("$(basename "$d")")
done

# `--only <nome que não existe>` saía com 0: o laço das skills pulava todas, as
# suítes de shell rodavam assim mesmo e o rodapé dizia "✅ Todas as 2 suíte(s)
# passaram". Um erro de digitação no nome virava aprovação — conferido ANTES de
# rodar qualquer coisa, para a recusa não vir enterrada sob a saída das suítes.
if [[ -n "$ONLY" ]]; then
  existe=0
  if ((${#VALIDAS[@]})); then
    for v in "${VALIDAS[@]}"; do
      [[ "$v" == "$ONLY" ]] && existe=1
    done
  fi
  if [[ $existe -eq 0 ]]; then
    echo "❌ --only: não há skill chamada '$ONLY' em $SKILLS_DIR" >&2
    if ((${#VALIDAS[@]})); then
      echo "   Válidas:" >&2
      for v in "${VALIDAS[@]}"; do echo "     - $v" >&2; done
    else
      echo "   (nenhuma subpasta de skills/ tem SKILL.md)" >&2
    fi
    exit 1
  fi
fi

falhas=0
total=0

echo "🧪 Rodando testes das skills"
echo ""

for d in "$SKILLS_DIR"/*/; do
  skill="$(basename "$d")"
  [[ -f "${d}SKILL.md" ]] || continue
  [[ -n "$ONLY" && "$skill" != "$ONLY" ]] && continue

  # Toda suíte da skill, não só a `test_smoke.py`: quando a convenção de
  # material ganhou arquivo próprio (`test_material_id.py`), 65 testes ficaram
  # invisíveis para o CI porque o runner procurava um nome fixo.
  achou=0
  for suite in "${d}scripts/tests/"test_*.py; do
    [[ -f "$suite" ]] || continue
    achou=1
    nome="$(basename "$suite" .py)"
    total=$((total + 1))
    if [[ "$nome" == "test_smoke" ]]; then
      echo "▶️  $skill"
    else
      echo "▶️  $skill · $nome"
    fi
    if saida=$(python3 "$suite" 2>&1); then
      # shellcheck disable=SC2001  # prefixar TODA linha da saída
      echo "$saida" | tail -1 | sed 's/^/   /'
    else
      # shellcheck disable=SC2001  # prefixar TODA linha; ${//} não faz isso legível
      # shellcheck disable=SC2001  # idem
    echo "$saida" | sed 's/^/   /'
      falhas=$((falhas + 1))
    fi
    echo ""
  done
  [[ $achou -eq 0 ]] && echo "⏭️  $skill — sem suíte de testes"
done

# Suites de shell: os scripts que mexem no ambiente do usuario (install/deploy)
# nao eram cobertos por nada, e foi ai que passou o defeito do --uninstall
# deixando subagents orfaos.
for suite_sh in "$REPO_ROOT"/scripts/tests/test_*.sh; do
  [[ -f "$suite_sh" ]] || continue
  nome_sh="$(basename "$suite_sh" .sh)"
  echo "▶️  $nome_sh"
  total=$((total + 1))
  if saida=$(bash "$suite_sh" 2>&1); then
    # shellcheck disable=SC2001  # prefixar TODA linha da saída
    echo "$saida" | tail -1 | sed 's/^/   /'
  else
    # shellcheck disable=SC2001  # idem
    echo "$saida" | sed 's/^/   /'
    falhas=$((falhas + 1))
  fi
  echo ""
done

# Limpar caches gerados pelos testes (inclui a cópia instalada em .claude/skills:
# ela também roda smoke test no install, e o cache sobrava lá)
find "$SKILLS_DIR" "$REPO_ROOT/.claude/skills" -type d -name "__pycache__" \
     -exec rm -rf {} + 2>/dev/null || true

if [[ $total -eq 0 ]]; then
  # zero suítes não é "todas passaram": é não ter conferido nada
  echo "❌ Nenhuma suíte encontrada em $SKILLS_DIR nem em $REPO_ROOT/scripts/tests." >&2
  exit 1
elif [[ $falhas -eq 0 ]]; then
  echo "✅ Todas as $total suíte(s) passaram."
  exit 0
else
  echo "❌ $falhas de $total suíte(s) falharam."
  exit 1
fi

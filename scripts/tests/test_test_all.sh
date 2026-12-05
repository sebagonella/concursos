#!/usr/bin/env bash
# test_test_all.sh - Testes do próprio runner (`scripts/test-all.sh`) e do guarda de
# cache do CI, que só faz sentido junto dele. Roda standalone:
#     bash scripts/tests/test_test_all.sh
#
# Existe por dois defeitos da mesma família — verde sem ter conferido nada:
#
#   1. `test-all.sh --only <nome que não existe>` saía com 0. Nenhuma suíte Python
#      rodava, as de shell rodavam assim mesmo, e o rodapé dizia "✅ Todas as 2
#      suíte(s) passaram". Um erro de digitação no nome da skill virava aprovação.
#   2. O guarda de `__pycache__` do CI nunca disparou: ele procurava a pasta NO
#      DISCO, e roda depois do test-all.sh, que termina apagando todo `__pycache__`
#      — inclusive um que estivesse versionado.
#
# O runner executa toda `scripts/tests/test_*.sh`, e este arquivo é uma delas. Por
# isso nada aqui chama o `test-all.sh` do repositório: roda uma CÓPIA dele dentro de
# um repositório de mentira (a raiz é deduzida da posição do script), com skills e
# suítes de brinquedo. Sem isso o teste do runner chamaria o runner, que chamaria o
# teste — e contra o código antigo, que não validava o nome, sem fim.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKFLOW="$REPO_ROOT/.github/workflows/tests.yml"
FALHAS=0
PASSES=0

ok()   { echo "  PASS  $1"; PASSES=$((PASSES + 1)); }
fail() { echo "  FAIL  $1: $2"; FALHAS=$((FALHAS + 1)); }

TMP="$(mktemp -d)"
[[ -n "$TMP" && -d "$TMP" ]] || { echo "  FAIL  preparar_suite: mktemp falhou"; exit 1; }
trap 'rm -rf "$TMP"' EXIT
TMP="$(cd "$TMP" && pwd -P)"   # caminho físico: é o que o git compara com o teto abaixo

# Rodando de dentro de um hook do git, GIT_DIR/GIT_INDEX_FILE vêm no ambiente e o
# `git add` lá embaixo iria parar no índice do repositório DE VERDADE.
# shellcheck disable=SC2046  # a lista de nomes é para ser separada em palavras
unset $(git rev-parse --local-env-vars 2>/dev/null)
export GIT_CEILING_DIRECTORIES="$TMP"   # e nenhum `git` daqui sobe além do $TMP

# --- repositório de mentira ---------------------------------------------------
# Cada suíte de brinquedo grava o próprio nome em $MARCAS: é assim que se sabe o
# que rodou de fato, em vez de confiar no que o runner imprime.
export MARCAS="$TMP/marcas.log"

montar_repo() { # $1 = raiz ; resto = nomes das skills
  local raiz="$1"; shift
  mkdir -p "$raiz/scripts/tests"
  cp "$REPO_ROOT/scripts/test-all.sh" "$raiz/scripts/test-all.sh"
  local s
  for s in "$@"; do
    mkdir -p "$raiz/skills/$s/scripts/tests"
    printf -- '---\nname: %s\nversion: 0.0.1\n---\n' "$s" > "$raiz/skills/$s/SKILL.md"
    cat > "$raiz/skills/$s/scripts/tests/test_smoke.py" <<PY
import os, sys
with open(os.environ["MARCAS"], "a", encoding="utf-8") as f:
    f.write("$s\n")
if os.environ.get("QUEBRAR") == "$s":
    print("0/1 testes passaram — 1 falha(s).")
    sys.exit(1)
print("1/1 testes passaram.")
PY
  done
}

R="$TMP/repo"
montar_repo "$R" skill-a skill-b
mkdir -p "$R/skills/pasta-que-nao-e-skill"          # sem SKILL.md: não conta
cat > "$R/scripts/tests/test_de_shell.sh" <<'SH'
#!/usr/bin/env bash
echo "suite-de-shell" >> "$MARCAS"
echo "1/1 testes passaram."
SH

rodar() { # roda o runner de mentira; saída em $TMP/saida.log, marcas zeradas antes
  : > "$MARCAS"
  bash "$R/scripts/test-all.sh" "$@" > "$TMP/saida.log" 2>&1
}
rodou() { grep -qx "$1" "$MARCAS"; }

# ===========================================================================
# --only com nome que não existe: falha alto, lista as válidas, não roda nada
# ===========================================================================
if rodar --only skill-que-nao-existe; then
  fail "only_inexistente_falha" "saiu com 0: $(tail -1 "$TMP/saida.log")"
else
  ok "only_inexistente_falha"
fi

if grep -q "skill-que-nao-existe" "$TMP/saida.log" \
   && grep -q "skill-a" "$TMP/saida.log" && grep -q "skill-b" "$TMP/saida.log" \
   && ! grep -q "pasta-que-nao-e-skill" "$TMP/saida.log"; then
  ok "only_inexistente_lista_as_skills_validas"
else
  fail "only_inexistente_lista_as_skills_validas" "$(cat "$TMP/saida.log")"
fi

if [[ ! -s "$MARCAS" ]]; then
  ok "only_inexistente_nao_roda_suite_nenhuma"
else
  fail "only_inexistente_nao_roda_suite_nenhuma" "rodou: $(tr '\n' ' ' < "$MARCAS")"
fi

# pasta que existe em skills/ mas não é skill (sem SKILL.md) é o mesmo erro
if rodar --only pasta-que-nao-e-skill; then
  fail "only_pasta_sem_skill_md_falha" "saiu com 0: $(tail -1 "$TMP/saida.log")"
else
  ok "only_pasta_sem_skill_md_falha"
fi

# `--only a b` rodava só a `a` e descartava o `b` calado: quem pediu duas saía
# achando que as duas tinham passado
if rodar --only skill-a skill-b; then
  fail "only_com_argumento_sobrando_falha" "saiu com 0, rodou: $(tr '\n' ' ' < "$MARCAS")"
else
  ok "only_com_argumento_sobrando_falha"
fi

# ===========================================================================
# os caminhos que já funcionavam continuam funcionando
# ===========================================================================
if rodar --only skill-a && rodou skill-a && ! rodou skill-b; then
  ok "only_valido_roda_so_a_skill_pedida"
else
  fail "only_valido_roda_so_a_skill_pedida" "rodou: $(tr '\n' ' ' < "$MARCAS")"
fi

if rodar && rodou skill-a && rodou skill-b && rodou suite-de-shell; then
  ok "sem_filtro_roda_as_skills_e_as_suites_de_shell"
else
  fail "sem_filtro_roda_as_skills_e_as_suites_de_shell" "rodou: $(tr '\n' ' ' < "$MARCAS")"
fi

if QUEBRAR=skill-b rodar; then
  fail "suite_falhando_reprova_o_runner" "saiu com 0 com a skill-b quebrada"
else
  ok "suite_falhando_reprova_o_runner"
fi

# repositório sem skill e sem suíte de shell: "✅ Todas as 0 suíte(s) passaram" é
# o mesmo verde-sem-conferir, só que sem precisar errar o nome
RVAZIO="$TMP/repo-vazio"
montar_repo "$RVAZIO"
mkdir -p "$RVAZIO/skills"
if bash "$RVAZIO/scripts/test-all.sh" > "$TMP/vazio.log" 2>&1; then
  fail "zero_suites_nao_e_sucesso" "saiu com 0: $(tail -1 "$TMP/vazio.log")"
else
  ok "zero_suites_nao_e_sucesso"
fi

# ===========================================================================
# guarda de cache do CI: vale o que está VERSIONADO, não o que está no disco
# ===========================================================================
# A etapa é extraída do próprio workflow e executada como o GitHub a executa
# (`bash -e`). Testar uma cópia do comando aqui seria testar a cópia.
PASSO="$TMP/passo-higiene.sh"
if ! python3 - "$WORKFLOW" "Higiene do pacote" > "$PASSO" 2> "$TMP/passo.err" <<'PY'
import sys

linhas = open(sys.argv[1], encoding="utf-8").read().split("\n")
recuo = lambda l: len(l) - len(l.lstrip())
ini = next((i for i, l in enumerate(linhas)
            if l.lstrip().startswith("- name:") and sys.argv[2] in l), None)
if ini is None:
    sys.exit(f"etapa {sys.argv[2]!r} não encontrada em {sys.argv[1]}")
run = next((i for i in range(ini + 1, len(linhas))
            if linhas[i].lstrip().startswith(("run:", "- name:"))), None)
if run is None or not linhas[run].lstrip().startswith("run:"):
    sys.exit(f"etapa {sys.argv[2]!r} sem `run:`")
resto = linhas[run].split("run:", 1)[1].strip()
if resto not in ("|", "|-", "|+"):
    print(resto)                      # `run: comando` numa linha só
    sys.exit(0)
corpo = []
for l in linhas[run + 1:]:
    if l.strip() and recuo(l) <= recuo(linhas[run]):
        break
    corpo.append(l)
base = min(recuo(l) for l in corpo if l.strip())
print("\n".join(l[base:] for l in corpo))
PY
then
  fail "ci_etapa_de_higiene_localizada" "$(cat "$TMP/passo.err")"
elif [[ ! -s "$PASSO" ]]; then
  fail "ci_etapa_de_higiene_localizada" "etapa vazia"
else
  ok "ci_etapa_de_higiene_localizada"
fi
passo_higiene() { ( cd "$1" && bash -e "$PASSO" ) > "$TMP/higiene.log" 2>&1; }

git -C "$R" init -q > /dev/null 2>&1
topo="$(git -C "$R" rev-parse --show-toplevel 2>/dev/null)"
if [[ -z "$topo" || "$(cd "$topo" && pwd -P)" != "$(cd "$R" && pwd -P)" ]]; then
  # sem este freio, um `git add` que não caísse no repositório de mentira cairia
  # no de verdade
  fail "ci_preparar_repositorio_git" "git init não criou o repo em $R (topo='$topo')"
else
  CACHE="skills/skill-a/scripts/__pycache__"
  mkdir -p "$R/$CACHE"
  echo "bytecode" > "$R/$CACHE/modulo.cpython-311.pyc"
  git -C "$R" add -f "$CACHE/modulo.cpython-311.pyc"

  # A sequência do CI: primeiro o runner (que limpa o disco), depois o guarda.
  rodar
  if [[ -e "$R/$CACHE" ]]; then
    fail "ci_reprova_pycache_versionado" \
         "premissa quebrada: o runner não apagou o cache do disco, o caso não reproduz o defeito"
  elif passo_higiene "$R"; then
    fail "ci_reprova_pycache_versionado" \
         "o guarda passou com $CACHE no índice do git (apagado do disco pelo runner)"
  else
    ok "ci_reprova_pycache_versionado"
  fi

  # O inverso: cache que a execução gerou, e que NÃO está versionado, não reprova.
  git -C "$R" rm -q --cached "$CACHE/modulo.cpython-311.pyc"
  mkdir -p "$R/$CACHE"
  echo "bytecode" > "$R/$CACHE/gerado-pelo-teste.cpython-311.pyc"
  if passo_higiene "$R"; then
    ok "ci_nao_reprova_cache_gerado_pela_execucao"
  else
    fail "ci_nao_reprova_cache_gerado_pela_execucao" "$(cat "$TMP/higiene.log")"
  fi
fi

# Fora de um repositório o `git ls-files` falha — e guarda que não consegue
# perguntar não pode responder "está limpo".
mkdir -p "$TMP/sem-git/skills"
if passo_higiene "$TMP/sem-git"; then
  fail "ci_higiene_nao_passa_quando_o_git_falha" "saiu com 0 fora de um repositório git"
else
  ok "ci_higiene_nao_passa_quando_o_git_falha"
fi

echo ""
TOTAL=$((PASSES + FALHAS))
if [[ "$FALHAS" -eq 0 ]]; then
  echo "$PASSES/$TOTAL testes passaram."
else
  echo "$PASSES/$TOTAL testes passaram — $FALHAS falha(s)."
fi
exit $((FALHAS > 0 ? 1 : 0))

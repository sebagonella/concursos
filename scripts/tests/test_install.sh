#!/usr/bin/env bash
# test_install.sh - Testes do instalador. Roda standalone:
#     bash scripts/tests/test_install.sh
#
# Existe porque o `--uninstall` removia as skills e DEIXAVA os subagents para
# trás: sobravam 5 arquivos em ~/.claude/agents/ apontando para skills que não
# existiam mais. O defeito passou despercebido porque o test-all.sh só roda as
# suítes Python — nada cobria os scripts de shell, que são justamente os que
# mexem no ambiente do usuário.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FALHAS=0
PASSES=0

# O contador do rodape TEM de bater com a lista exibida: contradicao entre os dois
# foi o que denunciou um defeito real no gerador do site ("1 item listado sob 0/22").
ok()   { echo "  PASS  $1"; PASSES=$((PASSES + 1)); }
fail() { echo "  FAIL  $1: $2"; FALHAS=$((FALHAS + 1)); }

TMP="$(mktemp -d)"
# sem isto, um mktemp que falhasse deixaria TMP vazio e todo `rm -rf "$TMP/..."`
# abaixo passaria a mirar a raiz do sistema
[[ -n "$TMP" && -d "$TMP" ]] || { echo "  FAIL  preparar_suite: mktemp falhou"; exit 1; }
trap 'rm -rf "$TMP"' EXIT

# --- isolamento ---------------------------------------------------------------
#
# O instalador só tem dois destinos possíveis — `<raiz do repo>/.claude` (o padrão)
# e `$HOME/.claude` (`--global`) — e NENHUM dos dois pode ser o de verdade aqui:
#
#   - a raiz do repositório é deduzida da POSIÇÃO do script, então o teste roda uma
#     cópia do instalador dentro de um repositório de mentira (`$RFALSO`). Rodar o
#     `scripts/install.sh` do próprio repo instalaria no `.claude/` real;
#   - `HOME` é trocado em TODA chamada, inclusive nas que não pedem `--global`. É o
#     que segura o `~/.claude` de quem roda a suíte contra um instalador com defeito
#     — e o padrão já foi global;
#   - o diretório corrente é uma pasta vazia à parte (`$FORA`): o `--local` antigo
#     gravava em `./.claude`, e é assim que se vê se ele voltou a fazer isso.
RFALSO="$TMP/repo"
CASA="$TMP/casa"
FORA="$TMP/fora"
mkdir -p "$RFALSO/scripts" "$CASA" "$FORA"
cp "$REPO_ROOT/scripts/install.sh" "$RFALSO/scripts/install.sh"
cp -r "$REPO_ROOT/skills" "$RFALSO/skills"
find "$RFALSO/skills" -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null

instalar_em() { # $1 = repositório de mentira ; resto = argumentos do instalador
  local repo="$1"; shift
  ( cd "$FORA" && HOME="$CASA" bash "$repo/scripts/install.sh" "$@" )
}
instalar() { instalar_em "$RFALSO" "$@"; }
conteudo() { find "$@" -mindepth 1 -maxdepth 1 -printf '%f ' 2>&1; }   # para as mensagens de falha

LOCAL="$RFALSO/.claude"      # onde o padrão tem de gravar
GLOBAL="$CASA/.claude"       # onde só o --global pode gravar

# Uma skill COM subagents e uma SEM, tiradas do repositório real: os casos do
# `--uninstall --only` precisam das duas, e nome fixo aqui passaria a testar nada
# no dia em que a skill ganhasse (ou perdesse) a pasta agents/.
COM_AGENTS=""
SEM_AGENTS=""
for d in "$REPO_ROOT"/skills/*/; do
  [[ -f "${d}SKILL.md" ]] || continue
  if compgen -G "${d}agents/*.md" > /dev/null; then
    [[ -n "$COM_AGENTS" ]] || COM_AGENTS="$(basename "$d")"
  else
    [[ -n "$SEM_AGENTS" ]] || SEM_AGENTS="$(basename "$d")"
  fi
done
if [[ -z "$COM_AGENTS" || -z "$SEM_AGENTS" ]]; then
  echo "  FAIL  preparar_suite: preciso de uma skill com agents/ e uma sem" \
       "(com='$COM_AGENTS' sem='$SEM_AGENTS')"
  exit 1
fi

# ===========================================================================
# instalação padrão: local à raiz do repositório, nunca em ~/.claude
# ===========================================================================
if instalar > "$TMP/install.log" 2>&1; then
  ok "install_padrao_roda_sem_erro"
else
  fail "install_padrao_roda_sem_erro" "saiu com erro: $(tail -3 "$TMP/install.log")"
fi

# O dono do projeto decidiu: skills deste repo vivem no `.claude/` do projeto. O
# padrão era `~/.claude`, que é compartilhado com todos os outros projetos.
n_skills=$(find "$LOCAL/skills" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | wc -l)
esperado_skills=$(find "$REPO_ROOT/skills" -maxdepth 1 -mindepth 1 -type d | wc -l)
if [[ "$n_skills" -eq "$esperado_skills" && "$n_skills" -gt 0 ]]; then
  ok "install_padrao_grava_no_claude_do_repositorio ($n_skills)"
else
  fail "install_padrao_grava_no_claude_do_repositorio" \
       "achei $n_skills skill(s) em <repo>/.claude/skills, esperado $esperado_skills"
fi

if [[ ! -e "$GLOBAL" ]]; then
  ok "install_padrao_nao_toca_no_home"
else
  fail "install_padrao_nao_toca_no_home" "sem --global, gravou em \$HOME/.claude"
fi

# A raiz vem da posição do script, não de onde ele é chamado: um `--local` rodado
# de dentro de `deploy/` já deixou um `deploy/.claude/` de 1,3 MB, e o Claude Code
# passou a carregar as skills em duplicata.
if [[ ! -e "$FORA/.claude" ]]; then
  ok "install_padrao_nao_grava_no_diretorio_corrente"
else
  fail "install_padrao_nao_grava_no_diretorio_corrente" "criou .claude/ no CWD"
fi

n_agents=$(find "$LOCAL/agents" -name "*.md" 2>/dev/null | wc -l)
esperado_agents=$(find "$REPO_ROOT/skills" -path "*/agents/*.md" | wc -l)
if [[ "$n_agents" -eq "$esperado_agents" && "$n_agents" -gt 0 ]]; then
  ok "install_instala_os_subagents ($n_agents)"
else
  fail "install_instala_os_subagents" "instalou $n_agents, esperado $esperado_agents"
fi

# --- CONVENCOES.md acompanha a skill -----------------------------------------
# As regras de uma skill sairam do CLAUDE.md da raiz para o CONVENCOES.md dela,
# justamente para carregarem junto com a skill em vez de em todo turno. Se o
# instalador nao copiar o arquivo, a mudanca vira perda liquida: a regra some do
# raiz e nao chega ao destino.
esperado_conv=$(find "$REPO_ROOT/skills" -maxdepth 2 -name CONVENCOES.md | wc -l)
instalado_conv=$(find "$LOCAL/skills" -maxdepth 2 -name CONVENCOES.md 2>/dev/null | wc -l)
if [[ "$instalado_conv" -eq "$esperado_conv" && "$esperado_conv" -gt 0 ]]; then
  ok "install_leva_o_convencoes_de_cada_skill ($instalado_conv)"
else
  fail "install_leva_o_convencoes_de_cada_skill" \
       "instalou $instalado_conv, esperado $esperado_conv"
fi

# ===========================================================================
# --local continua aceito (é o padrão) e também ancora na raiz do repositório
# ===========================================================================
rm -rf "$LOCAL/skills/$SEM_AGENTS"
if instalar --local --only "$SEM_AGENTS" > "$TMP/local.log" 2>&1 \
   && [[ -f "$LOCAL/skills/$SEM_AGENTS/SKILL.md" ]]; then
  ok "local_explicito_grava_na_raiz_do_repositorio"
else
  fail "local_explicito_grava_na_raiz_do_repositorio" "$(tail -3 "$TMP/local.log")"
fi
if [[ ! -e "$FORA/.claude" ]]; then
  ok "local_explicito_nao_grava_no_diretorio_corrente"
else
  fail "local_explicito_nao_grava_no_diretorio_corrente" \
       "criou .claude/ no CWD em vez de usar a raiz do repositório"
fi

# ===========================================================================
# --global: só com a flag explícita, e aí sim em $HOME/.claude
# ===========================================================================
if instalar --global --only "$SEM_AGENTS" > "$TMP/global.log" 2>&1 \
   && [[ -f "$GLOBAL/skills/$SEM_AGENTS/SKILL.md" ]]; then
  ok "global_explicito_instala_no_home"
else
  fail "global_explicito_instala_no_home" "$(tail -3 "$TMP/global.log")"
fi

instalar --global --uninstall > "$TMP/global-un.log" 2>&1
if [[ ! -e "$GLOBAL/skills/$SEM_AGENTS" && -f "$LOCAL/skills/$SEM_AGENTS/SKILL.md" ]]; then
  ok "global_uninstall_remove_do_home_e_so_de_la"
else
  fail "global_uninstall_remove_do_home_e_so_de_la" "$(tail -3 "$TMP/global-un.log")"
fi
rm -rf "$GLOBAL"

# pedir os dois destinos é contradição, e contradição não se resolve em silêncio
# a favor do `~/.claude`
if instalar --local --global --only "$SEM_AGENTS" > "$TMP/ambos.log" 2>&1; then
  fail "local_e_global_juntos_e_erro" "saiu com 0"
elif [[ -e "$GLOBAL" ]]; then
  fail "local_e_global_juntos_e_erro" "recusou, mas gravou em \$HOME/.claude antes"
else
  ok "local_e_global_juntos_e_erro"
fi

if instalar --help > "$TMP/ajuda.log" 2>&1 \
   && grep -q -- "--global" "$TMP/ajuda.log" \
   && ! grep -q "set -euo pipefail" "$TMP/ajuda.log"; then
  ok "ajuda_documenta_o_global_e_nao_vaza_codigo"
else
  fail "ajuda_documenta_o_global_e_nao_vaza_codigo" "$(cat "$TMP/ajuda.log")"
fi

# `--only ""` deixava ONLY vazio e o script seguia com TODAS as skills: num
# `--uninstall --only "$variavel_vazia"`, removia tudo. Vazio que vira "todos" é a
# mesma família do array vazio que apagou `skills/` inteiro.
if instalar --uninstall --only "" > "$TMP/only-vazio.log" 2>&1; then
  fail "only_vazio_e_erro" "saiu com 0"
elif [[ "$(find "$LOCAL/skills" -maxdepth 1 -mindepth 1 -type d | wc -l)" -ne "$esperado_skills" ]]; then
  fail "only_vazio_e_erro" "recusou, mas desinstalou skill antes"
else
  ok "only_vazio_e_erro"
fi

# ===========================================================================
# --uninstall --only X: mexe só na X
# ===========================================================================
# agent de terceiro: o uninstall NÃO pode encostar
mkdir -p "$LOCAL/agents"
echo "# agent de outro projeto" > "$LOCAL/agents/zz-agent-de-terceiro.md"

# O laço de remoção de subagents varria `skills/*/agents/*.md` — todas as skills —
# sem olhar o `--only`: desinstalar UMA skill sem subagent nenhum levava embora os
# cinco da concurso-prep, que continuava instalada e passava a falhar ao delegar.
instalar --uninstall --only "$SEM_AGENTS" > "$TMP/un-only.log" 2>&1
restam=0
for origem in "$REPO_ROOT/skills/$COM_AGENTS"/agents/*.md; do
  [[ -f "$origem" ]] || continue
  [[ -f "$LOCAL/agents/$(basename "$origem")" ]] && restam=$((restam + 1))
done
esperado_restam=$(find "$REPO_ROOT/skills/$COM_AGENTS/agents" -name "*.md" | wc -l)
if [[ "$restam" -eq "$esperado_restam" && "$restam" -gt 0 ]]; then
  ok "uninstall_only_nao_remove_subagents_de_outra_skill ($restam)"
else
  fail "uninstall_only_nao_remove_subagents_de_outra_skill" \
       "--only $SEM_AGENTS deixou $restam de $esperado_restam subagent(s) da $COM_AGENTS"
fi

if [[ ! -e "$LOCAL/skills/$SEM_AGENTS" && -f "$LOCAL/skills/$COM_AGENTS/SKILL.md" ]]; then
  ok "uninstall_only_remove_so_a_skill_pedida"
else
  fail "uninstall_only_remove_so_a_skill_pedida" "ficaram: $(conteudo "$LOCAL/skills")"
fi

# ===========================================================================
# desinstalação completa
# ===========================================================================
if instalar --uninstall > "$TMP/uninstall.log" 2>&1; then
  ok "uninstall_roda_sem_erro"
else
  fail "uninstall_roda_sem_erro" "saiu com erro: $(tail -3 "$TMP/uninstall.log")"
fi

restantes_skills=$(find "$LOCAL/skills" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | wc -l)
if [[ "$restantes_skills" -eq 0 ]]; then
  ok "uninstall_remove_as_skills"
else
  fail "uninstall_remove_as_skills" "sobraram $restantes_skills"
fi

# O defeito que este arquivo existe para travar. Só vale porque o caso anterior
# garantiu que os subagents AINDA estavam lá quando esta desinstalação começou.
orfaos=0
for origem in "$REPO_ROOT"/skills/*/agents/*.md; do
  [[ -f "$origem" ]] || continue
  [[ -f "$LOCAL/agents/$(basename "$origem")" ]] && orfaos=$((orfaos + 1))
done
if [[ "$orfaos" -eq 0 ]]; then
  ok "uninstall_remove_tambem_os_subagents"
else
  fail "uninstall_remove_tambem_os_subagents" "$orfaos subagent(s) orfao(s)"
fi

if [[ -f "$LOCAL/agents/zz-agent-de-terceiro.md" ]]; then
  ok "uninstall_preserva_agent_de_outro_projeto"
else
  fail "uninstall_preserva_agent_de_outro_projeto" "apagou agent que nao e deste repo"
fi

# --- duas skills com subagents: o --only tira os de uma e deixa os da outra ---
#
# No repositório real só uma skill tem agents/, então o caso acima cobre "não
# remover os de outra" mas não o par completo. Aqui as duas têm.
RDOIS="$TMP/repo-dois"
mkdir -p "$RDOIS/scripts"
cp "$REPO_ROOT/scripts/install.sh" "$RDOIS/scripts/install.sh"
for s in skill-um skill-dois; do
  mkdir -p "$RDOIS/skills/$s/agents"
  printf -- '---\nname: %s\nversion: 0.0.1\n---\n' "$s" > "$RDOIS/skills/$s/SKILL.md"
  echo "# agente da $s" > "$RDOIS/skills/$s/agents/agente-da-$s.md"
done
instalar_em "$RDOIS" > "$TMP/dois.log" 2>&1
instalar_em "$RDOIS" --uninstall --only skill-um > "$TMP/dois-un.log" 2>&1
if [[ ! -e "$RDOIS/.claude/agents/agente-da-skill-um.md" \
      && ! -e "$RDOIS/.claude/skills/skill-um" ]]; then
  ok "uninstall_only_remove_os_subagents_da_propria_skill"
else
  fail "uninstall_only_remove_os_subagents_da_propria_skill" "$(cat "$TMP/dois-un.log")"
fi
if [[ -f "$RDOIS/.claude/agents/agente-da-skill-dois.md" \
      && -f "$RDOIS/.claude/skills/skill-dois/SKILL.md" ]]; then
  ok "uninstall_only_preserva_a_outra_skill_e_os_subagents_dela"
else
  fail "uninstall_only_preserva_a_outra_skill_e_os_subagents_dela" \
       "ficaram: $(conteudo "$RDOIS/.claude/agents" "$RDOIS/.claude/skills")"
fi

# --- skills/ sem nenhum SKILL.md: o guarda tem de segurar --------------------
#
# `printf '%s\n' "${vazio[@]}"` imprime uma linha em branco, então o mapfile
# devolvia SKILLS=("") — comprimento 1 — e o teste `-eq 0` não disparava. O laço
# seguia com s="" e montava `destino="$CLAUDE_DIR/skills/"`, que ia inteiro para
# o `rm -rf`: skills de OUTROS projetos que dividem o mesmo ~/.claude/ sumiam.
# Estes casos falham contra o código anterior. Valem para os dois destinos: o
# defeito nasceu no global, e o local é o que se usa hoje.
VAZIO="$TMP/repo-sem-skills"
mkdir -p "$VAZIO/scripts" "$VAZIO/skills/pasta-que-nao-e-skill"
cp "$REPO_ROOT/scripts/install.sh" "$VAZIO/scripts/install.sh"

semear() { # $1 = diretório .claude onde mora a skill de outro projeto
  rm -rf "$1"
  mkdir -p "$1/skills/skill-de-outro-projeto"
  echo "# skill de outro projeto" > "$1/skills/skill-de-outro-projeto/SKILL.md"
}
sobreviveu() { [[ -f "$1/skills/skill-de-outro-projeto/SKILL.md" ]]; }

semear "$VAZIO/.claude"
if instalar_em "$VAZIO" > "$TMP/vazio.log" 2>&1; then
  fail "install_sem_skills_falha" "saiu com 0 tendo skills/ sem SKILL.md"
else
  ok "install_sem_skills_falha"
fi

if grep -q "Nenhuma skill encontrada" "$TMP/vazio.log"; then
  ok "install_sem_skills_diz_o_motivo"
else
  fail "install_sem_skills_diz_o_motivo" "mensagem ausente: $(cat "$TMP/vazio.log")"
fi

if sobreviveu "$VAZIO/.claude"; then
  ok "install_sem_skills_nao_apaga_skill_de_outro_projeto"
else
  fail "install_sem_skills_nao_apaga_skill_de_outro_projeto" \
       "o rm -rf alcancou \$CLAUDE_DIR/skills/ inteiro"
fi

semear "$VAZIO/.claude"
instalar_em "$VAZIO" --uninstall > "$TMP/vazio-un.log" 2>&1
if sobreviveu "$VAZIO/.claude"; then
  ok "uninstall_sem_skills_nao_apaga_skill_de_outro_projeto"
else
  fail "uninstall_sem_skills_nao_apaga_skill_de_outro_projeto" \
       "o rm -rf alcancou \$CLAUDE_DIR/skills/ inteiro"
fi

semear "$GLOBAL"
instalar_em "$VAZIO" --global > "$TMP/vazio-global.log" 2>&1
instalar_em "$VAZIO" --global --uninstall >> "$TMP/vazio-global.log" 2>&1
if sobreviveu "$GLOBAL"; then
  ok "global_sem_skills_nao_apaga_skill_de_outro_projeto"
else
  fail "global_sem_skills_nao_apaga_skill_de_outro_projeto" \
       "o rm -rf alcancou \$HOME/.claude/skills/ inteiro"
fi

echo ""
TOTAL=$((PASSES + FALHAS))
if [[ "$FALHAS" -eq 0 ]]; then
  echo "$PASSES/$TOTAL testes passaram."
else
  echo "$PASSES/$TOTAL testes passaram — $FALHAS falha(s)."
fi
exit $((FALHAS > 0 ? 1 : 0))

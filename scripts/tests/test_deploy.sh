#!/usr/bin/env bash
# test_deploy.sh - Testes do deploy. Roda standalone:
#     bash scripts/tests/test_deploy.sh
#
# Existe porque o `deploy.sh` publicava conteúdo velho sem avisar: ele CONSTRÓI
# só o concurso de `--concurso-dir`, mas ENVIA o `out/site/` inteiro com
# `rsync --delete` — e esse diretório acumula. Publicando o SEDES_2026, o
# BB_2027_PREVISTO foi para o servidor com um build de véspera, sem erro nenhum
# na saída. Falha silenciosa, a classe que este repositório trata como a pior.
#
# Nada aqui toca a rede: `ssh`, `scp`, `rsync` e `docker` são substituídos por
# stubs no início do PATH, que registram o argv num log (nos casos do `--setup` o
# `ssh` vira um servidor de mentira dentro de $TMP — ver os stubs). O vault de
# teste sai da fixture da `concurso-publica` — a mesma que a suíte dela usa, para
# o deploy não testar contra um concurso que o gerador nunca produz.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEPLOY="$REPO_ROOT/deploy/deploy.sh"
FIXTURE="$REPO_ROOT/skills/concurso-publica/scripts/tests"
FALHAS=0
PASSES=0

ok()   { echo "  PASS  $1"; PASSES=$((PASSES + 1)); }
fail() { echo "  FAIL  $1: $2"; FALHAS=$((FALHAS + 1)); }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# --- stubs ------------------------------------------------------------------
# Cada um grava a linha de comando no seu log e sai com STUB_RC.
mkdir -p "$TMP/bin" "$TMP/log"
for prog in scp rsync; do
  cat > "$TMP/bin/$prog" <<STUB
#!/usr/bin/env bash
printf '%s\n' "\$*" >> "\$STUB_LOG/$prog.log"
printf '%s\n' "$prog \$*" >> "\$STUB_LOG/ordem.log"
exit \${STUB_RC:-0}
STUB
done

# O `ssh` tem dois modos:
#
#   - simples (padrão): imprime STUB_SSH_SAIDA e sai com STUB_SSH_RC. Basta para o
#     deploy, que só faz UMA pergunta ao servidor antes do rsync (a listagem dos
#     concursos publicados). STUB_SSH_RC é só dele: é o que simula "o ssh falhou e
#     o rsync teria funcionado", que é exatamente o caso em que a guarda importa.
#
#   - servidor de mentira (STUB_SERVIDOR=<pasta>): o comando "remoto" roda AQUI, de
#     verdade, com o CONCURSOS_DIR apontando para dentro de $TMP. O `--setup` faz
#     várias perguntas e escritas encadeadas (porta, mkdir, index.html, .env), e
#     uma resposta única para todas não distingue "há site publicado" de "não há".
#     Assim o teste confere o ESTADO FINAL do disco, não a grafia do comando. Nada
#     sai de $TMP, e `docker`, `ss` e `netstat` seguem stubs: ninguém é consultado
#     de verdade.
cat > "$TMP/bin/ssh" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG/ssh.log"
printf '%s\n' "ssh $*" >> "$STUB_LOG/ordem.log"
if [[ -n "${STUB_SERVIDOR:-}" ]]; then
  cd "$STUB_SERVIDOR" || exit 255
  shift                               # $1 é usuario@host
  exec bash -c "$*"
fi
printf '%s' "${STUB_SSH_SAIDA:-}"
exit "${STUB_SSH_RC:-${STUB_RC:-0}}"
STUB

# `docker compose port <serviço> 80` responde com a porta que o container do site
# publica. STUB_CONTAINER_PORTA vazio = container fora do ar, e aí o docker de
# verdade sai com erro e sem saída.
cat > "$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG/docker.log"
printf '%s\n' "docker $*" >> "$STUB_LOG/ordem.log"
if [[ " $* " == *" compose port "* ]]; then
  [[ -n "${STUB_CONTAINER_PORTA:-}" ]] || exit 1
  printf '0.0.0.0:%s\n' "$STUB_CONTAINER_PORTA"
fi
exit "${STUB_RC:-0}"
STUB

# quem escuta em cada porta do "servidor": STUB_SS_SAIDA, no formato do `ss -ltnp`
for prog in ss netstat; do
  cat > "$TMP/bin/$prog" <<'STUB'
#!/usr/bin/env bash
printf '%s' "${STUB_SS_SAIDA:-}"
STUB
done
chmod +x "$TMP/bin"/*
export STUB_LOG="$TMP/log"
export PATH="$TMP/bin:$PATH"

# --- vault de teste ---------------------------------------------------------
VAULT="$TMP/vault/CONCURSOS"
mkdir -p "$VAULT"
if ! python3 - "$FIXTURE" "$VAULT" <<'PY' > "$TMP/fixture.log" 2>&1
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from fixture_concurso import montar_concurso
for nome in ("ALFA_2026", "BETA_2027_PREVISTO"):
    montar_concurso(Path(sys.argv[2]) / nome)
PY
then
  echo "  FAIL  montar_vault_de_teste: veja $TMP/fixture.log"
  cat "$TMP/fixture.log"
  exit 1
fi
ALFA="$VAULT/ALFA_2026"
BETA="$VAULT/BETA_2027_PREVISTO"

# --- helpers ----------------------------------------------------------------
# O deploy roda sempre com destino falso e build próprio. `DEPLOY_ENV=/dev/null`
# neutraliza o deploy.env real da máquina de quem roda os testes.
BUILD="$TMP/out"
rodar_deploy() {
  rm -f "$STUB_LOG"/*.log
  env DEPLOY_ENV=/dev/null \
      CONCURSOS_HOST="host-de-teste" CONCURSOS_USER="u" \
      CONCURSOS_DIR="/destino" CONCURSOS_PORTA="9999" \
      BUILD_DIR="$BUILD" \
      bash "$DEPLOY" "$@" > "$TMP/saida.log" 2>&1
}
# Lê um campo do manifesto. Falha alto: um helper que devolve "" quando não
# consegue ler faz o teste passar por acidente — foi o que aconteceu aqui
# enquanto ele engolia o próprio IndexError em 2>/dev/null.
manifesto() { # $1 = slug ; $2 = campo
  python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")' \
    "$BUILD/$1/.concurso.json" "$2"
}
log_de()   { cat "$STUB_LOG/$1.log" 2>/dev/null; }
chamou()   { [[ -s "$STUB_LOG/$1.log" ]]; }

# ===========================================================================
# O DEFEITO: reconstruir todos os concursos do build antes de enviar
# ===========================================================================
rodar_deploy --concurso-dir "$ALFA" --so-build
rodar_deploy --concurso-dir "$BETA" --so-build     # agora o build tem os dois

# Envelhece o manifesto do BETA, como se tivesse sido construído noutro dia.
python3 - "$BUILD/beta_2027_previsto/.concurso.json" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d["gerado_em"] = "2020-01-01T00:00:00"
json.dump(d, open(p, "w"), indent=2, ensure_ascii=False)
PY

rodar_deploy --concurso-dir "$ALFA"
beta_depois="$(manifesto beta_2027_previsto gerado_em)"
if [[ -n "$beta_depois" && "$beta_depois" != "2020-01-01T00:00:00" ]]; then
  ok "reconstroi_todos_os_concursos_do_build"
else
  fail "reconstroi_todos_os_concursos_do_build" \
       "o BETA foi enviado com o build velho — o defeito original"
fi

n_rsync=$(log_de rsync | grep -c . || true)
if [[ "$n_rsync" -eq 1 ]]; then
  ok "rsync_roda_uma_vez_so"
else
  fail "rsync_roda_uma_vez_so" "rsync chamado $n_rsync vez(es)"
fi

# o envio tem de ser a ÚLTIMA coisa: enviar no meio publicaria build parcial
if [[ "$(grep -c . "$STUB_LOG/ordem.log")" -gt 0 ]] \
   && grep -q '^rsync' <<< "$(grep -m1 rsync "$STUB_LOG/ordem.log")"; then
  primeira_rsync=$(grep -n '^rsync' "$STUB_LOG/ordem.log" | head -1 | cut -d: -f1)
  ultima_ssh=$(grep -n '^ssh' "$STUB_LOG/ordem.log" | tail -1 | cut -d: -f1 || echo 0)
  if [[ "$primeira_rsync" -lt "${ultima_ssh:-999}" || "${ultima_ssh:-0}" -eq 0 ]]; then
    ok "rsync_vem_depois_dos_builds"
  else
    fail "rsync_vem_depois_dos_builds" "ordem inesperada em ordem.log"
  fi
fi

if log_de rsync | grep -q -- "--delete" && log_de rsync | grep -q "u@host-de-teste:/destino/site/"; then
  ok "rsync_leva_delete_e_o_destino_certo"
else
  fail "rsync_leva_delete_e_o_destino_certo" "$(log_de rsync)"
fi

if grep -q "ALFA_2026" "$TMP/saida.log" && grep -q "BETA_2027_PREVISTO" "$TMP/saida.log"; then
  ok "resumo_final_nomeia_os_concursos_publicados"
else
  fail "resumo_final_nomeia_os_concursos_publicados" "$(tail -5 "$TMP/saida.log")"
fi

# ===========================================================================
# --so-este: o escape hatch não pode ser silencioso
# ===========================================================================
rodar_deploy --concurso-dir "$ALFA" --so-este
if grep -q -- "--so-este" "$TMP/saida.log" \
   && grep -q "BETA_2027_PREVISTO" "$TMP/saida.log" \
   && chamou rsync; then
  ok "so_este_avisa_nomeando_os_que_vao_como_estao"
else
  fail "so_este_avisa_nomeando_os_que_vao_como_estao" "$(cat "$TMP/saida.log")"
fi

# ===========================================================================
# origem: campo ausente (manifesto legado) → dedução pela pasta irmã, ECOADA
# ===========================================================================
python3 - "$BUILD/beta_2027_previsto/.concurso.json" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d.pop("origem", None)
d["gerado_em"] = "2020-01-01T00:00:00"
json.dump(d, open(p, "w"), indent=2, ensure_ascii=False)
PY
rodar_deploy --concurso-dir "$ALFA" --so-build
if grep -q "origem deduzida da pasta irmã" "$TMP/saida.log" \
   && grep -q "$BETA" "$TMP/saida.log"; then
  ok "origem_deduzida_de_manifesto_legado_e_ecoada"
else
  fail "origem_deduzida_de_manifesto_legado_e_ecoada" "$(cat "$TMP/saida.log")"
fi
beta_depois="$(manifesto beta_2027_previsto gerado_em)"
if [[ -n "$beta_depois" && "$beta_depois" != "2020-01-01T00:00:00" ]]; then
  ok "manifesto_legado_e_reconstruido_apos_a_deducao"
else
  fail "manifesto_legado_e_reconstruido_apos_a_deducao" "seguiu com a data velha"
fi
if [[ "$(manifesto beta_2027_previsto origem)" == "$BETA" ]]; then
  ok "reconstrucao_grava_a_origem_no_manifesto"
else
  fail "reconstrucao_grava_a_origem_no_manifesto" "origem=$(manifesto beta_2027_previsto origem)"
fi

# ===========================================================================
# órfão: origem sumiu e não há irmã → avisa DUAS vezes e não bloqueia
# ===========================================================================
GAMA_BUILD="$BUILD/gama_2028"
mkdir -p "$GAMA_BUILD"
cat > "$GAMA_BUILD/.concurso.json" <<JSON
{"concurso": "GAMA_2028", "slug": "gama_2028",
 "origem": "$TMP/vault/CONCURSOS-QUE-SUMIU/GAMA_2028",
 "gerado_em": "2019-05-05T00:00:00"}
JSON
rodar_deploy --concurso-dir "$ALFA"
rc=$?
n_avisos=$(grep -c "não puderam ser reconstruídos" "$TMP/saida.log" || true)
if [[ "$rc" -eq 0 ]] && chamou rsync; then
  ok "orfao_nao_bloqueia_o_deploy"
else
  fail "orfao_nao_bloqueia_o_deploy" "rc=$rc, rsync=$(chamou rsync && echo sim || echo nao)"
fi
if [[ "$n_avisos" -eq 2 ]]; then
  ok "orfao_avisa_duas_vezes"
else
  fail "orfao_avisa_duas_vezes" "aviso apareceu $n_avisos vez(es), esperado 2"
fi
if grep -q "GAMA_2028" "$TMP/saida.log" && grep -q "2019-05-05" "$TMP/saida.log"; then
  ok "aviso_de_orfao_nomeia_o_concurso_e_a_data"
else
  fail "aviso_de_orfao_nomeia_o_concurso_e_a_data" "$(cat "$TMP/saida.log")"
fi
rm -rf "$GAMA_BUILD"

# ===========================================================================
# flags
# ===========================================================================
alfa_antes="$(manifesto alfa_2026 gerado_em)"
sleep 1                     # o carimbo do manifesto tem resolução de segundo
rodar_deploy --concurso-dir "$ALFA" --dry-run
if log_de rsync | grep -q -- "--dry-run" && ! log_de docker | grep -q "up -d"; then
  ok "dry_run_envia_com_dry_run_e_nao_sobe_container"
else
  fail "dry_run_envia_com_dry_run_e_nao_sobe_container" "$(log_de rsync)"
fi
if [[ "$(manifesto alfa_2026 gerado_em)" != "$alfa_antes" ]]; then
  ok "dry_run_reconstroi_o_build"
else
  fail "dry_run_reconstroi_o_build" "não reconstruiu — o diff mostrado seria mentira"
fi

rodar_deploy --concurso-dir "$ALFA" --so-build
if ! chamou rsync && ! chamou ssh; then
  ok "so_build_nao_chama_ssh_nem_rsync"
else
  fail "so_build_nao_chama_ssh_nem_rsync" "rsync=$(log_de rsync) ssh=$(log_de ssh)"
fi

if ! rodar_deploy && grep -q -- "--concurso-dir" "$TMP/saida.log"; then
  ok "sem_concurso_dir_falha_claro"
else
  fail "sem_concurso_dir_falha_claro" "$(cat "$TMP/saida.log")"
fi

if ! rodar_deploy --concurso-dir "$TMP/nao-existe" \
     && grep -q "não encontrada" "$TMP/saida.log"; then
  ok "concurso_dir_inexistente_falha_claro"
else
  fail "concurso_dir_inexistente_falha_claro" "$(cat "$TMP/saida.log")"
fi

# ===========================================================================
# configuração: ambiente vence o deploy.env
# ===========================================================================
cat > "$TMP/deploy.env" <<'ENV'
# comentário no arquivo de config
CONCURSOS_HOST=host-do-arquivo
CONCURSOS_USER="usuario-do-arquivo"
ENV
rm -f "$STUB_LOG"/*.log
env DEPLOY_ENV="$TMP/deploy.env" \
    CONCURSOS_HOST="host-do-ambiente" CONCURSOS_DIR="/destino" \
    BUILD_DIR="$BUILD" \
    bash "$DEPLOY" --concurso-dir "$ALFA" > "$TMP/saida.log" 2>&1
if log_de rsync | grep -q "host-do-ambiente"; then
  ok "ambiente_vence_o_deploy_env"
else
  fail "ambiente_vence_o_deploy_env" "$(log_de rsync)"
fi
if log_de rsync | grep -q "usuario-do-arquivo@"; then
  ok "deploy_env_vale_quando_o_ambiente_cala"
else
  fail "deploy_env_vale_quando_o_ambiente_cala" "$(log_de rsync)"
fi

# ===========================================================================
# --setup
# ===========================================================================
# Roda contra o servidor de mentira (ver o stub do ssh): $SERVIDOR faz as vezes do
# disco de lá, e o CONCURSOS_DIR mora dentro dele.
SERVIDOR="$TMP/servidor"
DESTINO="$SERVIDOR/opt/concursos"
servidor_novo() { rm -rf "$SERVIDOR"; mkdir -p "$SERVIDOR"; }
publicar_no_servidor() { # um site já no ar, como o deploy o deixa
  mkdir -p "$DESTINO/site/alfa_2026"
  echo '<h1>SITE PUBLICADO DE VERDADE</h1>' > "$DESTINO/site/index.html"
  cp "$DESTINO/site/index.html" "$TMP/index-publicado.html"
}
rodar_setup() { # as variáveis STUB_* vêm do chamador, por prefixo
  rm -f "$STUB_LOG"/*.log
  env DEPLOY_ENV=/dev/null CONCURSOS_HOST="h" CONCURSOS_USER="u" \
      CONCURSOS_DIR="$DESTINO" CONCURSOS_PORTA="9999" BUILD_DIR="$BUILD" \
      STUB_SERVIDOR="$SERVIDOR" \
      bash "$DEPLOY" --setup > "$TMP/saida.log" 2>&1
}
PORTA_DE_OUTRO=$'LISTEN 0 4096 *:9999 *:* users:(("nginx",pid=1))\n'
PORTA_DO_DOCKER=$'LISTEN 0 4096 0.0.0.0:9999 0.0.0.0:* users:(("docker-proxy",pid=7))\n'

servidor_novo
STUB_SS_SAIDA="$PORTA_DE_OUTRO" rodar_setup
rc=$?
if [[ "$rc" -ne 0 ]] && ! chamou scp; then
  ok "setup_aborta_quando_a_porta_esta_ocupada"
else
  fail "setup_aborta_quando_a_porta_esta_ocupada" "rc=$rc, scp=$(log_de scp)"
fi

servidor_novo
rodar_setup
if log_de scp | grep -q "docker-compose.yml" && log_de scp | grep -q "nginx.conf"; then
  ok "setup_copia_compose_e_nginx"
else
  fail "setup_copia_compose_e_nginx" "$(log_de scp)"
fi
if log_de docker | grep -q "compose up -d" \
   && grep -qx "CONCURSOS_PORTA=9999" "$DESTINO/.env" 2>/dev/null; then
  ok "setup_sobe_o_container_e_grava_a_porta"
else
  fail "setup_sobe_o_container_e_grava_a_porta" \
       "docker: $(log_de docker) | .env: $(cat "$DESTINO/.env" 2>&1)"
fi
# o placeholder é o que troca o "403 Forbidden" cru por uma página que diz o que
# fazer — a correção abaixo não pode levá-lo junto
if grep -q "Site ainda não publicado" "$DESTINO/site/index.html" 2>/dev/null; then
  ok "setup_em_servidor_sem_site_grava_o_placeholder"
else
  fail "setup_em_servidor_sem_site_grava_o_placeholder" \
       "site/ ficou com: $(find "$DESTINO/site" -mindepth 1 -printf '%P ' 2>&1)"
fi

# --- --setup sobre site já publicado -------------------------------------------
#
# O `--setup` gravava o placeholder "Site ainda não publicado" em `site/index.html`
# SEM olhar se já havia site: reexecutá-lo (para reenviar um nginx.conf, por
# exemplo) trocava a página inicial do site no ar por "falta publicar", até o
# deploy seguinte. Só não acontecia toda vez porque um segundo defeito abortava
# antes — a conferência de porta barrava a porta ocupada pelo PRÓPRIO container.
servidor_novo
publicar_no_servidor
rodar_setup
rc=$?
if [[ "$rc" -eq 0 ]] && cmp -s "$TMP/index-publicado.html" "$DESTINO/site/index.html"; then
  ok "setup_nao_sobrescreve_site_ja_publicado"
else
  fail "setup_nao_sobrescreve_site_ja_publicado" \
       "rc=$rc, index.html agora: $(head -c 120 "$DESTINO/site/index.html" 2>&1)"
fi
if grep -q "preservado" "$TMP/saida.log" && ! grep -q "Falta publicar" "$TMP/saida.log"; then
  ok "setup_sobre_site_existente_diz_que_preservou"
else
  fail "setup_sobre_site_existente_diz_que_preservou" "$(tail -8 "$TMP/saida.log")"
fi

servidor_novo
publicar_no_servidor
STUB_SS_SAIDA="$PORTA_DO_DOCKER" STUB_CONTAINER_PORTA=9999 rodar_setup
rc=$?
if [[ "$rc" -eq 0 ]] && chamou scp && log_de docker | grep -q "compose up -d"; then
  ok "setup_tolera_porta_ocupada_pelo_proprio_container"
else
  fail "setup_tolera_porta_ocupada_pelo_proprio_container" \
       "rc=$rc: $(tail -4 "$TMP/saida.log")"
fi
if cmp -s "$TMP/index-publicado.html" "$DESTINO/site/index.html"; then
  ok "setup_reexecutado_com_container_no_ar_preserva_o_site"
else
  fail "setup_reexecutado_com_container_no_ar_preserva_o_site" \
       "index.html agora: $(head -c 120 "$DESTINO/site/index.html" 2>&1)"
fi
# `docker compose up -d` não recria container cujo compose não mudou: nginx.conf
# reenviado e não recarregado seria a falha silenciosa da vez
if grep -q "docker compose restart" "$TMP/saida.log"; then
  ok "setup_reexecutado_avisa_que_o_nginx_conf_pede_restart"
else
  fail "setup_reexecutado_avisa_que_o_nginx_conf_pede_restart" "$(tail -8 "$TMP/saida.log")"
fi

# a tolerância é com o PRÓPRIO container NAQUELA porta: container no ar em outra
# porta não autoriza tomar uma que é de terceiro
servidor_novo
publicar_no_servidor
STUB_SS_SAIDA="$PORTA_DE_OUTRO" STUB_CONTAINER_PORTA=8099 rodar_setup
rc=$?
if [[ "$rc" -ne 0 ]] && ! chamou scp; then
  ok "setup_com_container_em_outra_porta_ainda_barra_porta_de_terceiro"
else
  fail "setup_com_container_em_outra_porta_ainda_barra_porta_de_terceiro" \
       "rc=$rc, scp=$(log_de scp)"
fi

# --- guarda: build menor que o servidor DESPUBLICA -----------------------------
#
# O envio é `rsync --delete` do build inteiro. Apagar o `out/site/` "para forçar um
# build limpo" faz o plano descobrir zero manifestos, construir só o alvo e o
# `--delete` remover TODOS os outros concursos do servidor — sem erro e sem
# pergunta. Até aqui a regra existia só como comentário no script.
#
# O stub de `ssh` devolve `$STUB_SSH_SAIDA`, que é como se simula o que há lá.
if STUB_SSH_SAIDA=$'alfa_2026\nbeta_2027_previsto\ngama_2028' \
     rodar_deploy --concurso-dir "$ALFA"; then
  fail "aborta_quando_o_envio_removeria_concurso" "saiu com 0 — o gama sumiria"
else
  if grep -q "ABORTADO" "$TMP/saida.log" && grep -q "gama_2028" "$TMP/saida.log"; then
    ok "aborta_quando_o_envio_removeria_concurso"
  else
    fail "aborta_quando_o_envio_removeria_concurso" "$(cat "$TMP/saida.log")"
  fi
fi

if ! chamou rsync; then
  ok "guarda_aborta_antes_do_rsync"
else
  fail "guarda_aborta_antes_do_rsync" "o envio rodou mesmo assim: $(log_de rsync)"
fi

# a recusa só é útil com saída: `--permitir-remocao` é a decisão explícita
if STUB_SSH_SAIDA=$'alfa_2026\nbeta_2027_previsto\ngama_2028' \
     rodar_deploy --concurso-dir "$ALFA" --permitir-remocao; then
  if chamou rsync && grep -q "serão REMOVIDOS" "$TMP/saida.log"; then
    ok "permitir_remocao_segue_avisando"
  else
    fail "permitir_remocao_segue_avisando" "$(cat "$TMP/saida.log")"
  fi
else
  fail "permitir_remocao_segue_avisando" "abortou mesmo com a flag"
fi

# e o caminho normal — servidor com o mesmo conjunto do build — não é barrado
if STUB_SSH_SAIDA=$'alfa_2026\nbeta_2027_previsto' rodar_deploy --concurso-dir "$ALFA"; then
  if chamou rsync && ! grep -q "ABORTADO" "$TMP/saida.log"; then
    ok "build_completo_nao_dispara_a_guarda"
  else
    fail "build_completo_nao_dispara_a_guarda" "$(cat "$TMP/saida.log")"
  fi
else
  fail "build_completo_nao_dispara_a_guarda" "$(cat "$TMP/saida.log")"
fi

# --- guarda: sem conseguir listar o servidor, não há guarda ----------------------
#
# A listagem vinha de `mapfile < <(ssh … | sort)`. Substituição de processo não
# propaga o status: com o ssh falhando, a lista do servidor ficava VAZIA, nada
# "sumiria", e o `rsync --delete` seguia como se tivesse sido conferido. A guarda
# falhava aberta justamente quando não tinha como saber.
#
# STUB_SSH_RC derruba só o ssh — o rsync do stub continua "funcionando", que é o
# caso que importa: se os dois caíssem juntos, o rsync falharia sozinho.
if STUB_SSH_RC=255 rodar_deploy --concurso-dir "$ALFA"; then
  fail "guarda_aborta_quando_nao_consegue_listar_o_servidor" "saiu com 0"
elif grep -q "ABORTADO" "$TMP/saida.log" && grep -qi "listar" "$TMP/saida.log"; then
  ok "guarda_aborta_quando_nao_consegue_listar_o_servidor"
else
  fail "guarda_aborta_quando_nao_consegue_listar_o_servidor" \
       "falhou, mas sem dizer o motivo: $(tail -5 "$TMP/saida.log")"
fi
if ! chamou rsync; then
  ok "guarda_sem_listagem_nao_chega_ao_rsync"
else
  fail "guarda_sem_listagem_nao_chega_ao_rsync" \
       "o rsync --delete rodou sem a lista do servidor: $(log_de rsync)"
fi

# listagem que veio pela metade (saída + erro) é tão inútil quanto nenhuma: aqui o
# servidor "tem" só o alfa, e o gama que sumiria nunca chegou a ser lido
STUB_SSH_SAIDA=$'alfa_2026\n' STUB_SSH_RC=1 rodar_deploy --concurso-dir "$ALFA"
if ! chamou rsync; then
  ok "guarda_desconfia_de_listagem_que_terminou_em_erro"
else
  fail "guarda_desconfia_de_listagem_que_terminou_em_erro" \
       "aceitou a listagem parcial e enviou: $(log_de rsync)"
fi

# `--permitir-remocao` autoriza remover o que a listagem MOSTROU; não autoriza
# enviar às cegas
STUB_SSH_RC=255 rodar_deploy --concurso-dir "$ALFA" --permitir-remocao
if ! chamou rsync; then
  ok "permitir_remocao_nao_dispensa_a_listagem"
else
  fail "permitir_remocao_nao_dispensa_a_listagem" "enviou sem listar: $(log_de rsync)"
fi

# ===========================================================================
# nginx.conf: arquivo oculto não é servido, e todo texto sai declarado UTF-8
# ===========================================================================
# Não há nginx aqui para subir, então o que se confere é a configuração e — mais
# importante — a premissa dela: o site não pode DEPENDER de nada que comece com
# ponto, senão a regra que protege o manifesto quebra uma página.
NGINX="$REPO_ROOT/deploy/nginx.conf"
diretivas() { grep -nvE '^[[:space:]]*#' "$NGINX"; }      # sem os comentários

# O gerador publica um `.concurso.json` por concurso (é o que o próprio deploy lê
# para reconstruir o build), e nele vai o caminho ABSOLUTO do vault na máquina de
# quem publicou. O rsync leva tudo; sem a regra, qualquer um na rede o baixava.
linha_oculto=$(diretivas | grep -E 'location[[:space:]]+~[[:space:]]+/\\\.[[:space:]]*\{' \
               | head -1 | cut -d: -f1)
if [[ -n "$linha_oculto" ]] \
   && sed -n "${linha_oculto},$((linha_oculto + 3))p" "$NGINX" | grep -q "deny all;"; then
  ok "nginx_nega_arquivo_oculto"
else
  fail "nginx_nega_arquivo_oculto" "sem 'location ~ /\\. { deny all; }' em deploy/nginx.conf"
fi

# Entre `location` de regex vale a PRIMEIRA que casa, na ordem do arquivo: depois
# da regra de `.html`, um `/.qualquer.html` seria servido por ela.
linha_html=$(diretivas | grep -E 'location[[:space:]]+~\*?[[:space:]]+\\\.html\$' \
             | head -1 | cut -d: -f1)
if [[ -n "$linha_oculto" && -n "$linha_html" && "$linha_oculto" -lt "$linha_html" ]]; then
  ok "nginx_regra_de_oculto_vem_antes_da_de_html"
else
  fail "nginx_regra_de_oculto_vem_antes_da_de_html" \
       "oculto na linha '${linha_oculto:-ausente}', html na linha '${linha_html:-ausente}'"
fi

if diretivas | grep -qE ':[[:space:]]*charset[[:space:]]+utf-8;'; then
  ok "nginx_declara_charset_utf8"
else
  fail "nginx_declara_charset_utf8" "sem 'charset utf-8;' em deploy/nginx.conf"
fi

# `charset` só alcança os tipos de `charset_types`, e o padrão do nginx não inclui
# markdown — justamente o tipo que este arquivo declara para as leis baixadas
if diretivas | grep -E ':[[:space:]]*charset_types[[:space:]]' | grep -q "text/markdown"; then
  ok "nginx_charset_alcanca_o_markdown"
else
  fail "nginx_charset_alcanca_o_markdown" "charset_types sem text/markdown"
fi

# A premissa. O build de teste é o da fixture da concurso-publica, o mesmo de todo
# o resto desta suíte.
if python3 - "$BUILD" > "$TMP/ocultos.log" 2>&1 <<'PY'
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

raiz = Path(sys.argv[1])
problemas = []

# 1. o que o build tem de oculto é só o manifesto — se o gerador passar a publicar
#    outro arquivo com ponto, alguém tem de decidir se o site precisa dele
ocultos = sorted(str(p.relative_to(raiz)) for p in raiz.rglob(".*"))
if not ocultos:
    problemas.append("o build não tem .concurso.json — a fixture mudou e este caso ficou sem objeto")
problemas += [f"arquivo oculto inesperado no build: {o}"
              for o in ocultos if Path(o).name != ".concurso.json"]

# 2. nenhuma página aponta para caminho oculto
paginas = list(raiz.rglob("*.html"))
if not paginas:
    problemas.append("o build não tem página nenhuma")
for p in paginas:
    for attr, url in re.findall(r'\b(href|src|poster|data-[\w-]+)="([^"]*)"',
                                p.read_text(encoding="utf-8")):
        s = urlsplit(url)
        if s.scheme or s.netloc:
            continue
        if any(seg.startswith(".") and seg not in (".", "..")
               for seg in unquote(s.path).split("/")):
            problemas.append(f"{p.relative_to(raiz)}: {attr}={url}")

# 3. nem o JavaScript busca o manifesto
for js in raiz.rglob("*.js"):
    if ".concurso.json" in js.read_text(encoding="utf-8"):
        problemas.append(f"{js.relative_to(raiz)} cita .concurso.json")

print("\n".join(problemas[:15]))
sys.exit(1 if problemas else 0)
PY
then
  ok "site_publicado_nao_depende_de_arquivo_oculto"
else
  fail "site_publicado_nao_depende_de_arquivo_oculto" "$(cat "$TMP/ocultos.log")"
fi

# ===========================================================================
# A página de estudo de uma pessoa vai junto quando OUTRO concurso é publicado
# ===========================================================================
# O deploy reconstrói o build inteiro a partir dos manifestos. A página de estudo é
# lida do vault a cada build (o plano do período, o painel), e um concurso construído
# noutro dia não pode ir com a página daquele dia, nem perdê-la. O concurso com estudo
# sai dos geradores reais da planeja e da simula (o mesmo fixture da suíte da publica).
GAMA="$VAULT/BB_2027_PREVISTO"
if python3 - "$FIXTURE" "$GAMA" <<'PY' > "$TMP/estudo.log" 2>&1
import shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from fixture_concurso import concurso_com_estudo, falta_para_o_estudo
if falta_para_o_estudo():
    print(falta_para_o_estudo()); sys.exit(3)
with concurso_com_estudo() as e:
    shutil.copytree(e.c, sys.argv[2])
    # a pasta da pessoa (perfil, planos, painel) mora fora do concurso, em _PESSOAS/
    shutil.copytree(e.pessoa, Path(sys.argv[2]).parent / "_PESSOAS" / e.pessoa.name)
PY
then
  rodar_deploy --concurso-dir "$GAMA" --so-build
  rm -rf "$BUILD/bb_2027_previsto/agente-comercial/estudo"   # como se fosse build velho
  rodar_deploy --concurso-dir "$ALFA"
  pagina="$BUILD/bb_2027_previsto/agente-comercial/estudo/pessoa-a/index.html"
  if [[ -f "$pagina" ]] && grep -q 'id="plano"' "$pagina" \
     && [[ -f "$BUILD/bb_2027_previsto/agente-comercial/estudo/pessoa-a/sim-01/caderno/index.html" ]]; then
    ok "deploy_de_outro_concurso_reconstroi_a_pagina_de_estudo"
  else
    fail "deploy_de_outro_concurso_reconstroi_a_pagina_de_estudo" "$(tail -20 "$TMP/saida.log")"
  fi
  rm -rf "$GAMA" "$VAULT/_PESSOAS" "$BUILD/bb_2027_previsto"
elif [[ $? -eq 3 ]]; then
  echo "  PULADO deploy_de_outro_concurso_reconstroi_a_pagina_de_estudo: $(cat "$TMP/estudo.log")"
else
  fail "deploy_de_outro_concurso_reconstroi_a_pagina_de_estudo" "$(cat "$TMP/estudo.log")"
fi

# ===========================================================================
# Deploy agendado: --todos, --se-mudou, servidor local e as travas
# ===========================================================================
PUBLICADOS=$'alfa_2026\nbeta_2027_previsto\n'

# --todos: o build vazio de uma máquina nova reconstrói o vault inteiro, e a guarda do
# --delete não vê nada a remover
rm -rf "$BUILD" "$BUILD.impressao"
STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" rodar_deploy --todos
if [[ -f "$BUILD/alfa_2026/index.html" && -f "$BUILD/beta_2027_previsto/index.html" ]] \
   && chamou rsync; then
  ok "todos_constroi_cada_concurso_do_vault_num_build_vazio"
else
  fail "todos_constroi_cada_concurso_do_vault_num_build_vazio" "$(tail -15 "$TMP/saida.log")"
fi
rsync_do_todos="$(log_de rsync)"

if CONCURSOS_VAULT="$VAULT" rodar_deploy --todos --concurso-dir "$ALFA"; then
  fail "todos_nao_combina_com_concurso_dir" "aceitou"
elif grep -q "não combina" "$TMP/saida.log" && ! chamou rsync; then
  ok "todos_nao_combina_com_concurso_dir"
else
  fail "todos_nao_combina_com_concurso_dir" "$(tail -5 "$TMP/saida.log")"
fi

if CONCURSOS_VAULT="$TMP/nao-existe" VAULT_ROOT="" rodar_deploy --todos; then
  fail "todos_sem_pasta_do_vault_falha" "aceitou"
elif grep -q "CONCURSOS_VAULT" "$TMP/saida.log" && ! chamou rsync; then
  ok "todos_sem_pasta_do_vault_falha"
else
  fail "todos_sem_pasta_do_vault_falha" "$(tail -5 "$TMP/saida.log")"
fi

# o envio remoto roda sob a trava do servidor
if grep -q -- "--rsync-path=flock -w [0-9]* '/destino/.deploy.lock' rsync" <<< "$rsync_do_todos"; then
  ok "envio_remoto_roda_sob_a_trava_do_servidor"
else
  fail "envio_remoto_roda_sob_a_trava_do_servidor" "$rsync_do_todos"
fi

# --se-mudou: o segundo envio sem mudança não faz nada; mudou o vault, envia de novo; e
# um envio que falhou não vale como "nada mudou"
rm -f "$BUILD.impressao"
STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" rodar_deploy --todos --se-mudou
primeiro=$(chamou rsync && echo sim || echo nao)
STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" rodar_deploy --todos --se-mudou
segundo=$(chamou rsync && echo sim || echo nao)
grep -q "Nada mudou" "$TMP/saida.log" && pulou=sim || pulou=nao
sleep 0.01; printf '\nnota nova\n' >> "$(find "$ALFA" -name '*.md' | head -1)"
STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" rodar_deploy --todos --se-mudou
terceiro=$(chamou rsync && echo sim || echo nao)
if [[ "$primeiro/$segundo/$pulou/$terceiro" == "sim/nao/sim/sim" ]]; then
  ok "se_mudou_so_envia_quando_o_vault_muda"
else
  fail "se_mudou_so_envia_quando_o_vault_muda" "1º=$primeiro 2º=$segundo pulou=$pulou 3º=$terceiro"
fi
rm -f "$BUILD.impressao"
STUB_RC=1 STUB_SSH_RC=0 STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" \
  rodar_deploy --todos --se-mudou
STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" rodar_deploy --todos --se-mudou
if chamou rsync && ! grep -q "Nada mudou" "$TMP/saida.log"; then
  ok "se_mudou_nao_grava_a_impressao_de_envio_que_falhou"
else
  fail "se_mudou_nao_grava_a_impressao_de_envio_que_falhou" "$(tail -5 "$TMP/saida.log")"
fi

# CONCURSOS_LOCAL=1: este é o servidor. Nenhum ssh; o rsync vai para a pasta local, sob
# a trava; o docker é chamado aqui
SRV="$TMP/srv"; rm -rf "$SRV"; mkdir -p "$SRV/site/alfa_2026" "$SRV/site/beta_2027_previsto"
rm -f "$STUB_LOG"/*.log
env DEPLOY_ENV=/dev/null CONCURSOS_HOST="host-de-teste" CONCURSOS_USER="u" \
    CONCURSOS_DIR="$SRV" CONCURSOS_PORTA="9999" BUILD_DIR="$BUILD" \
    CONCURSOS_LOCAL=1 CONCURSOS_VAULT="$VAULT" \
    bash "$DEPLOY" --todos > "$TMP/saida.log" 2>&1
rc_local=$?
if [[ $rc_local -eq 0 ]] && ! chamou ssh && log_de rsync | grep -q -- " $SRV/site/\$" \
   && ! log_de rsync | grep -q -- "--rsync-path" && [[ -e "$SRV/.deploy.lock" ]] && chamou docker; then
  ok "servidor_local_copia_sem_ssh_e_sob_a_trava"
else
  fail "servidor_local_copia_sem_ssh_e_sob_a_trava" "rc=$rc_local ssh=$(log_de ssh) rsync=$(log_de rsync) $(tail -5 "$TMP/saida.log")"
fi

# a trava do build: com outro deploy segurando, este desiste no prazo sem enviar nada
flock "$BUILD.lock" sleep 5 &
segurando=$!
sleep 0.3
if ESPERA_TRAVA=1 STUB_SSH_SAIDA="$PUBLICADOS" CONCURSOS_VAULT="$VAULT" rodar_deploy --todos; then
  fail "dois_deploys_no_mesmo_build_se_esperam" "não esperou"
elif grep -q "Outro deploy" "$TMP/saida.log" && ! chamou rsync; then
  ok "dois_deploys_no_mesmo_build_se_esperam"
else
  fail "dois_deploys_no_mesmo_build_se_esperam" "$(tail -5 "$TMP/saida.log")"
fi
kill "$segurando" 2>/dev/null; wait "$segurando" 2>/dev/null

echo ""
TOTAL=$((PASSES + FALHAS))
if [[ "$FALHAS" -eq 0 ]]; then
  echo "$PASSES/$TOTAL testes passaram."
else
  echo "$PASSES/$TOTAL testes passaram — $FALHAS falha(s)."
fi
exit $((FALHAS > 0 ? 1 : 0))

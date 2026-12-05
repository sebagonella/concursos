# 14_concursos — Contexto de Projeto (Claude Code + Antigravity)

> Regras de dominio e convencoes (fonte unica — nunca duplicar aqui): [`CLAUDE.md`](../CLAUDE.md) · [`Por skill`](../CLAUDE.md#por-skill) · [`Ao evoluir uma skill`](../CLAUDE.md#ao-evoluir-uma-skill).

<!-- vault-gerenciado:inicio -->
## Vault Obsidian (Memoria Compartilhada — 3 Camadas)
- **Vault:** `$VAULT_ROOT`
- **Pasta do projeto:** `20_PROJETOS/PROFISSIONAL/14_concursos/`
- **Hub:** `_PROJETO.md` · **Handoff:** `_HANDOFF.md` *(se existir)* · **Armadilhas:** `ARMADILHAS.md` *(sob demanda)*
- **Subpastas (sob demanda):** `SESSOES/`, `DECISOES/`, `PESQUISAS/`, `TAREFAS/`, `DOCUMENTACOES/`

### Ao iniciar uma sessao (`/session-start`)
1. Execute `python3 "$VAULT_ROOT/00_SISTEMA/02_SCRIPTS/contexto_projeto.py" --projeto "14_concursos"` (briefing compacto com estado vivo, handoff, ADRs vigentes, tarefas e ultimas sessoes — funciona igual no Claude Code e no `agy`, sem depender de MCP).
2. Abra `_HANDOFF.md`, `ARMADILHAS.md` ou a ultima sessao completa apenas se precisar de detalhe.
3. Registre a sessao ativa com `session_state.py --abrir --contexto "20_PROJETOS/PROFISSIONAL/14_concursos"` e confirme o objetivo com o usuario.

### Ao finalizar uma sessao (`/session-end <slug>`)
1. Crie a nota em `SESSOES/` com `project_session.py` (atualize `--estado` / `--proximo-marco` com confirmacao).
2. Rode `status_check.py --contexto "20_PROJETOS/PROFISSIONAL/14_concursos" --brief` e atualize no mesmo ato o `status:` de qualquer tarefa-nota, ADR, pesquisa ou doc concluido/superado (matriz canonica no vault).
3. Registre ADRs em `DECISOES/` (`/decidir`), atualize `## Arquitetura` (diagrama Mermaid) no `_PROJETO.md` se a arquitetura evoluiu, e promova armadilhas duraveis para `ARMADILHAS.md` do projeto no vault (nao deixe conhecimento duravel preso apenas no auto-memory local do Claude Code).
4. Atualize a daily note (`update_daily_note.py` + `vault_log.py --autor ia`) e encerre o `session_state.py`.

### Metadado `projeto` (obrigatorio)
Toda nota e tarefa em `20_PROJETOS/PROFISSIONAL/14_concursos/` deve carregar `projeto: 14_concursos` no frontmatter e a tag `projeto/14_concursos` (ou `#projeto/14_concursos` em checkboxes inline). Regras completas em `$VAULT_ROOT/.claude/CLAUDE.md`.
<!-- vault-gerenciado:fim -->

## Comandos rapidos
- `bash scripts/install.sh` (instala no `.claude/` deste repo; nunca em `~/.claude` sem `--global`) · `bash scripts/test-all.sh` · `./deploy/deploy.sh --concurso-dir <dir> --dry-run`

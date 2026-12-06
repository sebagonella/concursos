# concurso-notebooklm

Executa automaticamente os pacotes NotebookLM que a `concurso-aprofunda` deixou
prontos no vault: cria o notebook, sobe as fontes, gera os recursos **pedidos** e
registra no pacote o **link** de cada um — que é o que a `concurso-publica` mostra no
site. Nada é baixado para o vault.

Versão atual: **0.7.1** — a faixa verificada da `notebooklm-py` sobe para 0.8.7 (ciclo de relatório e conferência executados contra a conta); os três comandos devolvem JSON também quando a rede ou a sessão cai, com `interrompido`. O histórico completo está no [CHANGELOG.md](CHANGELOG.md).

**O que foi executado contra a conta, com a `notebooklm-py` 0.8.7 (a faixa que o
`requirements.txt` pina), em 2026-12-06:** criar o notebook, compartilhá-lo com as
contas do concurso, subir as fontes, pedir um **relatório**, acompanhar até ficar pronto
e gravar o link; e o `nlm_conferir.py` em 16 notebooks que já existiam (listagem por
`type_id`, link por recurso, `share status`, `share add`). O endereço por recurso
(`?artifactId=`) abre direto o recurso.

**O que não foi:** gerar áudio, vídeo, cartões e teste na 0.8.7, e a recusa por quota.
Para esses, cada opção que a skill manda foi comparada com o `--help` da 0.8.7 e
exercitada contra um executável falso que recusa o que a CLI real recusa. O ciclo de
áudio tinha sido verificado na 0.7.3, em 2026-07-31. Confira no primeiro uso real.

## O problema que ela resolve

O vault tem **158 pacotes prontos** e um punhado de recursos gerados. O gargalo nunca
foi ter o roteiro: é executá-lo 158 vezes, à mão, no Estúdio.

## Como usar

```bash
# ver como está cada recurso — não gera nada, não toca a rede
python3 scripts/nlm_run.py --assuntos-dir <.../materia/assuntos>

# pedir recursos (não espera: a geração leva minutos)
python3 scripts/nlm_run.py --assuntos-dir <.../materia/assuntos> \
    --leis-dir <.../04-MATERIAIS/leis-baixadas> --recursos audio,relatorio

# minutos depois, registra no pacote o link do que ficou pronto
python3 scripts/nlm_coleta.py --assuntos-dir <...>

# notebook que já existe: preenche os links que faltam, sem gerar nada
python3 scripts/nlm_conferir.py --assuntos-dir <...> --dry-run
```

**Nada é gerado sem `--recursos`.** `--dry-run` mostra o plano sem tocar em nada — e
funciona **sem** a biblioteca instalada, porque é o relatório honesto do backlog.

Parou na quota (saída **4**)? Repita o **mesmo comando** no dia seguinte: o que já
está feito é pulado, e o que já foi pedido e ainda não foi coletado também. Para
recortar a matéria: `--assunto <slug>`, `--nivel padrao` e `--limite <n>`, que conta
pacotes com trabalho. A lista completa de flags está no [SKILL.md](SKILL.md#todas-as-flags).

### Vindo da 0.6.0

| Antes | Agora |
|---|---|
| sem flag, gerava `podcast:deep-dive` | sem flag, só mostra a situação — peça com `--recursos` |
| `--midias podcast,report` | `--recursos audio,relatorio` (as chaves do `notebooklm_link_*`) |
| `report:briefing` · `report:blog` | `relatorio:briefing-doc` · `relatorio:blog-post` (os nomes que a CLI aceita) |
| `--publicar` (link público) | não existe: compartilha-se com pessoas, pelo `.notebooklm.json` do concurso |
| a coleta baixava o arquivo | a coleta grava o link; a mídia já baixada conta como "feito" e o `nlm_conferir.py` registra o link dela |
| estado `completo` / `parcial` | `criado` / `gerando` / `conferir`; os antigos são lidos e não traduzidos |

## O que funciona

- Ler o pacote e extrair o nome do notebook, o link de cada recurso, um prompt por
  recurso e as fontes a subir — com ou sem os `arquivo_*` no frontmatter.
- Resolver cada fonte num arquivo real do disco, reportando **por nome** o que faltar.
- Criar o notebook só se ainda não houver um (o criado à mão, de que o pacote só tem
  o endereço, conta), e subir só a fonte que ainda não está lá.
- Disparar as gerações pedidas, guardando os `task_id` num sidecar, e coletar depois:
  o que ficou pronto vira `notebooklm_link_<recurso>` no pacote.
- Não regerar o que já está feito: link registrado, mídia antiga na pasta ou recurso
  listado em `notebooklm_midias_migradas`. Nem o que está em voo.
- Conferir um notebook que já existe e preencher os links que faltam — sem escolher
  entre dois recursos do mesmo tipo e sem trocar um link por outro: os dois casos
  viram pendência nomeada no JSON.
- Compartilhar o notebook, como leitor, com as contas do `.notebooklm.json` do
  concurso — sem que nenhuma conta apareça em saída, log ou arquivo.
- Gravar no vault o id, o endereço, o estado, a data e os links — de forma atômica,
  mudando só as linhas tocadas.
- Parar na quota **por tipo** (áudio esgotado não impede relatório) e sair com **4**,
  que é o código de "rode de novo amanhã" — só para quota: falha de rede, de
  autenticação ou de flag no `generate` sai **2** e não interrompe a matéria.
- Avisar quando o `notebooklm` encontrado está fora da faixa verificada, antes de
  tocar a rede.
- Parar quando a rede ou a sessão cai (saída **1**) **sem esvaziar a saída**: o JSON
  traz o que já foi feito e `interrompido`, com o `code` da CLI.

## Recursos

| `--recursos` | Variantes | Padrão |
|---|---|---|
| `audio` | `deep-dive` · `brief` · `critique` · `debate` | `deep-dive` |
| `video` | `explainer` · `brief` | `explainer` |
| `relatorio` | `custom` · `study-guide` · `briefing-doc` · `blog-post` | `custom` |
| `cartoes` | — (quantidade e dificuldade seguem o nível) | — |
| `teste` | — (quantidade e dificuldade seguem o nível) | — |

Não há recurso padrão. Tokens especiais: `tudo` (os cinco) e `nada` (só o notebook e
as fontes).

**Mapa mental continua manual**: o `generate mind-map` não recebe o prompt do pacote
como os outros (não tem argumento, só `--instructions`), é síncrono e muda de tipo
padrão na 0.8.0. Pedi-lo é recusado com a razão. Gere-o à mão com o prompt do pacote
e registre o link com o `registrar_recurso.py` da `concurso-aprofunda` — ou rode o
`nlm_conferir.py`, que o acha no notebook.

## Compartilhar com pessoas

Crie `<CONCURSO>/.notebooklm.json` na raiz da pasta do concurso, **no vault** (nunca
neste repositório):

```json
{"compartilhar_com": ["pessoa@example.com"]}
```

O `nlm_run.py` compartilha o notebook que cria e o `nlm_conferir.py` o que confere —
como leitor, sem link público e sem e-mail de aviso; `--sem-compartilhar` pula. As
contas não aparecem em saída nenhuma: só a contagem. Sem o arquivo, nada é
compartilhado, e o comando diz isso.

## Dependência

`notebooklm-py` é **opcional** e **não-oficial**: roda sobre endpoints internos do
Google e quebra sem aviso. Sem ela, esta skill degrada e o modo manual do pacote
continua completo. A credencial de sessão dá acesso à conta Google inteira — use uma
**conta dedicada**, e nunca guarde o arquivo de sessão no repo nem no vault (que
sincroniza com o Drive).

```bash
pip install -r skills/concurso-notebooklm/requirements.txt
```

## Login

A sessão fica em `~/.notebooklm/profiles/<perfil>/`. A skill não escolhe conta: usa o
**perfil padrão** da biblioteca (`notebooklm profile list`, `notebooklm profile switch
<nome>`).

**Caminho verificado em 2026-12-06 (0.8.7) — lê a sessão já aberta no navegador, sem
janela e sem senha; serve a máquina acessada por ssh:**

```bash
pip install 'notebooklm-py[cookies]'                # traz o rookie-cookies
notebooklm auth inspect --browser chrome            # quais contas o navegador tem
notebooklm login --browser-cookies 'chrome::<perfil do Chrome>' \
    --account <conta> --profile-name <perfil>
notebooklm auth check                               # "Authentication is valid"
```

- A leitura reclama de sessão velha? Abra o NotebookLM nesse perfil do navegador uma
  vez e repita o `login`.
- O `rookiepy`, que a 0.7.x usava para isso, não serve à 0.8.x.
- **Não** use `--master-token` em conta pessoal: gera credencial permanente da conta
  Google inteira.
- Sessão vencida aparece nos comandos da skill como saída **1** e
  `interrompido.codigo: "AUTH_REQUIRED"`.

### O `notebooklm login` pelo Playwright travava na 0.7.3

**Sintoma:** o navegador abre, você faz o login com sucesso, mas o terminal fica em
`Waiting for login (up to 5 minutes)...` até estourar o tempo e desistir.

**Causa, verificada no código da 0.7.3:** ela espera que, depois do login, a página
fique no host antigo — `page.wait_for_url(f"{get_base_url()}/**")`, em
`cli/services/playwright_login.py`. Desde o rebrand **"Gemini Notebook"**, o Google
leva a sessão para **`notebook.google.com`**, e a URL nunca casa. **Na 0.8.7 esse
caminho não foi testado** — o login usado foi o de cima.

**Se você fez o login pelo Playwright e ele expirou esperando**, os cookies estão no
perfil persistente (`~/.notebooklm/profiles/<perfil>/browser_profile`) — só faltou
gravar o `storage_state.json`. Feche o navegador e rode `scripts/salvar_sessao.py`,
que faz exatamente esse último passo e **não escreve nada** se a sessão não estiver
de pé.

## Testes

```bash
python3 scripts/tests/test_smoke.py
```

Passam **sem** a biblioteca instalada, e os pacotes usados como fixture são gerados
pelo `notebooklm_pack.py` de verdade — fixture que inventa o que o gerador não produz
é teste que se autoconfirma.

Os três comandos e a `PortaCLI` são exercitados contra `scripts/tests/cli_falsa.py`,
um `notebooklm` de mentira que os testes passam em `--executavel`: sem rede e sem a
biblioteca. Ele **recusa o que a CLI real recusa** — opção, valor de escolha fechada
e argumento a mais, por subcomando, como o Click (exit 2). A lista de cada subcomando
foi transcrita do `--help` da `notebooklm-py` 0.8.7 e as formas de JSON, lidas no
código-fonte dela; onde a biblioteca está instalada na faixa verificada, um teste
compara a lista com o `--help` do executável real (só `--help`, sem rede). Ao subir a
faixa, é esse teste que diz o que mudou.

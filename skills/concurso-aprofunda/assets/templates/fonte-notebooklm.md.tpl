---
title: "Fonte NotebookLM — {ASSUNTO}"
tipo: fonte-notebooklm
materia: "{MATERIA}"
concurso: "{CONCURSO}"
assunto: "{ASSUNTO}"
tags: [notebooklm, concurso/aprofundamento, {TAG_ASSUNTO}]
# Estado do notebook: nao-criado | criado | gerando | conferir.
notebooklm_status: {NOTEBOOKLM_STATUS}
# Link do NOTEBOOK (não de um recurso): é o que faz o botão "Abrir no NotebookLM"
# aparecer no site gerado pela concurso-publica.
notebooklm_url: "{NOTEBOOKLM_URL}"
# Link de cada RECURSO gerado no notebook. Nada é baixado para o vault: o que fica é
# o endereço, e é ele que vira o botão "Abrir" no site. Vazio = ainda não gerado.
# Grave com `registrar_recurso.py`, que valida o endereço e não troca um link por
# outro sem `--forcar` — o passo a passo está na última seção deste pacote.
{NOTEBOOKLM_LINKS}
# Demais campos `notebooklm_*` escritos por fora (pelo usuário ou pela automação).
# São herdados por prefixo ao regerar este pacote — ver `herdar_campos()`.
{NOTEBOOKLM_EXTRA}
# Identificadores que a concurso-publica publica e que a automação consome.
# Ficam aqui, e não só na prosa, porque extrair identificador por regex de texto
# corrido já falhou: o roteiro do mapa mental e o do relatório chegavam vazios ao
# site. Chaves PLANAS de propósito — o leitor de frontmatter é `k: v` por linha,
# sem YAML aninhado.
nome_notebook: "{CONCURSO} — {ASSUNTO}"
# Nomes de arquivo de mídia do modelo anterior, em que a mídia era baixada. O site
# não os lê mais; ficam só enquanto a concurso-notebooklm ainda os consome.
arquivo_podcast: "podcast-{SLUG_ASSUNTO}.m4a"
arquivo_mapa_mental: "mapa-mental-{SLUG_ASSUNTO}.png"
arquivo_video: "video-{SLUG_ASSUNTO}.mp4"
arquivo_report: "report-{SLUG_ASSUNTO}.md"
---

# 🎙️ Pacote NotebookLM — {ASSUNTO}

> Roteiro para gerar, no NotebookLM (Gemini Notebook), os recursos de estudo deste
> assunto: {RECURSOS_POR_EXTENSO}.
> Um notebook **por assunto** — mantém o material focado e a qualidade alta.
> **Nada é baixado:** cada recurso fica no notebook, e o que se guarda aqui é o
> link dele (seção 9). Os prompts assumem um plano em que o Estúdio aceita prompt
> customizado em todos os recursos.
> Os nomes de botão abaixo são os do Estúdio e mudam com o produto; se algum não
> aparecer, procure o equivalente.

## 1. Fontes para subir no notebook

Crie um notebook novo chamado **"{CONCURSO} — {ASSUNTO}"** e adicione estas fontes (painel esquerdo → *Add source*):

{LISTA_FONTES}

> 💡 O `.md` do assunto já é um resumo curado — é a fonte principal. As leis/PDFs
> relacionados dão profundidade. As páginas do livro indicadas no `.md` bastam como
> referência (suba só o recorte daquelas páginas, se quiser).

## 2. {TITULO_AUDIO}

Studio → **Audio Overview** → clique em **Customize**.
- **Formato:** Deep Dive (completo) · alternativas: Brief (revisão rápida), Critique, Debate.
- **Duração:** Default para revisão · Longer no nível detalhado.
- **Idioma:** Português (Brasil).
- **Prompt "no que focar":**

```
{PROMPT_AUDIO}
```

Generate → o áudio fica no Estúdio do notebook e toca por lá.
Não baixe: registre o link do áudio (seção 9).

## 3. {TITULO_MAPA_MENTAL}

Studio → **Mind Map** → **Customize** — o prompt é lido como *especificação de estrutura*.
- **Prompt de estrutura:**

```
{PROMPT_MAPA_MENTAL}
```

Generate → explore os nós no próprio notebook (cada nó abre um chat).
Não baixe a imagem: registre o link do mapa (seção 9).

## 4. {TITULO_VIDEO}

Studio → **Video Overview** → **Customize**.
- **Formato:** Explainer (aula) · alternativa: Brief.
- **Estilo visual:** escolha um limpo/didático (ex.: "Whiteboard" ou "Clean").
- **Prompt "no que enfatizar":**

```
{PROMPT_VIDEO}
```

Generate (leva alguns minutos) → o vídeo fica no Estúdio do notebook.
Não baixe: registre o link do vídeo (seção 9).

## 5. {TITULO_CARTOES}

Studio → **Flashcards** → **Customize**.
- **Quantidade:** Standard para revisão · More no nível detalhado.
- **Dificuldade:** Medium para revisão · Hard no nível detalhado.
- **Prompt "qual deve ser o tema":**

```
{PROMPT_CARTOES}
```

Generate → os cartões ficam no Estúdio; estude por lá.
Registre o link dos cartões (seção 9).

> Estes são os cartões do NotebookLM. O baralho do vault (`flashcards-*.md`, revisado
> pelo Spaced Repetition) é outro, gerado pela skill, e continua valendo.

## 6. {TITULO_TESTE}

Studio → **Quiz** → **Customize**.
- **Quantidade:** Standard para revisão · More no nível detalhado.
- **Dificuldade:** Medium para revisão · Hard no nível detalhado.
- **Prompt "qual deve ser o tema":**

```
{PROMPT_TESTE}
```

Generate → responda no próprio notebook, que corrige e explica cada questão.
Registre o link do teste (seção 9).

## 7. {TITULO_RELATORIO}

Studio → **Reports** → **Create your own** (ou escolha o modelo *Study guide*).
- **Prompt do relatório:**

```
{PROMPT_RELATORIO}
```

Generate → o relatório fica salvo no Estúdio do notebook.
Não copie o texto para o vault: registre o link do relatório (seção 9).

## 8. 💬 Perguntas úteis no chat do notebook

{PERGUNTAS_CHAT}

## 9. 🔗 Como registrar um recurso gerado

Nada é baixado para o vault. Depois de gerar um recurso, guarde o **link** dele:

1. Abra o recurso no notebook e copie o endereço dele (a barra de endereços do
   navegador, ou o botão de compartilhar do próprio recurso, se houver). Se o
   recurso não tiver endereço próprio, use o do notebook.
2. Grave o link na chave do recurso, no frontmatter deste pacote. O script confere
   o endereço e não troca um link já registrado por outro diferente sem `--forcar`:
   `python3 scripts/registrar_recurso.py --pasta "<pasta deste pacote>" --recurso <recurso> --link "<endereço>"`
3. Publique de novo o site: o recurso passa a ter o botão **Abrir**.

{TABELA_RECURSOS}

> Só é aceito endereço `https://` de `notebook.google.com` ou `notebooklm.google.com`.
> Para tirar um link: `--limpar` no lugar de `--link`. Colar o link à mão no
> frontmatter também funciona — o site confere o endereço ao publicar e avisa do
> que recusar.
> O limite de geração do NotebookLM é por consumo e depende do plano; não há um
> número fixo por dia. Se o Estúdio recusar por limite, gere primeiro os recursos
> dos assuntos mais difíceis e volte depois.

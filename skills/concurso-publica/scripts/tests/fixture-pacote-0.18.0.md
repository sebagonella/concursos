---
title: "Fonte NotebookLM — Crase — padrao--pestana"
tipo: fonte-notebooklm
materia: "Português"
concurso: "TESTE_2026"
assunto: "Crase — padrao--pestana"
tags: [notebooklm, concurso/aprofundamento, crase]
notebooklm_status: nao-criado
# Cole aqui o link do notebook depois de criá-lo: é o que faz o botão
# "Abrir no NotebookLM" aparecer no site gerado pela concurso-publica.
notebooklm_url: ""
# Demais campos `notebooklm_*` escritos por fora (pelo usuário ou pela automação).
# São herdados por prefixo ao regerar este pacote — ver `herdar_campos()`.
# Identificadores que a concurso-publica publica e que a automação vai consumir.
# Ficam aqui, e não só na prosa, porque extrair nome de arquivo por regex de texto
# corrido já falhou: o roteiro do mapa mental e o do report chegavam vazios ao site.
# Chaves PLANAS de propósito — o leitor de frontmatter é `k: v` por linha, sem YAML
# aninhado.
nome_notebook: "TESTE_2026 — Crase — padrao--pestana"
arquivo_podcast: "podcast-crase--padrao--pestana--TESTE_2026.m4a"
arquivo_mapa_mental: "mapa-mental-crase--padrao--pestana--TESTE_2026.png"
arquivo_video: "video-crase--padrao--pestana--TESTE_2026.mp4"
arquivo_report: "report-crase--padrao--pestana--TESTE_2026.md"
---

# 🎙️ Pacote NotebookLM — Crase — padrao--pestana

> Roteiro para gerar podcast, mapa mental, vídeo e report deste assunto no NotebookLM.
> Um notebook **por assunto** — mantém o material focado e a qualidade alta.
> Prompts finos abaixo assumem **NotebookLM Plus** (Google AI Pro), onde todos os
> geráveis aceitam prompt customizado.

## 1. Fontes para subir no notebook

Crie um notebook novo chamado **"TESTE_2026 — Crase — padrao--pestana"** e adicione estas fontes (painel esquerdo → *Add source*):

1. **`crase--padrao--pestana--TESTE_2026.md`** — o resumo curado deste assunto (fonte principal).
2. *(Referência)* trecho do livro: Livro.pdf — págs. 10–20 — opcional, suba o recorte dessas páginas se quiser mais profundidade.

> 💡 O `.md` do assunto já é um resumo curado — é a fonte principal. As leis/PDFs
> relacionados dão profundidade. As páginas do livro indicadas no `.md` bastam como
> referência (suba só o recorte daquelas páginas, se quiser).

## 2. 🎧 Podcast (Audio Overview)

Studio → **Audio Overview** → clique em **Customize**.
- **Formato:** Deep Dive (completo) · alternativas: Brief (revisão rápida), Critique, Debate.
- **Duração:** Longer (mais completo) · ou Default/Shorter para revisão.
- **Idioma:** Português (Brasil).
- **Prompt "no que focar":**

```
Foque em Crase para um concurso público. Baseie-se na nota "crase--padrao--pestana--TESTE_2026.md" deste notebook. Explique as regras principais de forma didática, com exemplos práticos, e destaque as pegadinhas e os erros mais comuns que bancas exploram. Priorize o que mais cai em prova objetiva. Use linguagem clara, como uma aula de revisao para quem ja estudou o basico. Evite enrolacao e frases de efeito; va direto ao ponto.
```

Generate → ao terminar, ⋮ → Download. O NotebookLM gera **`.m4a`**.
Salve nesta pasta como **`podcast-crase--padrao--pestana--TESTE_2026.m4a`**.

## 3. 🧠 Mapa Mental (Mind Map)

Studio → **Mind Map** → **Customize** (disponível no Plus desde mai/2026 — o prompt é lido como *especificação de estrutura*).
- **Prompt de estrutura:**

```
Baseie-se na nota "crase--padrao--pestana--TESTE_2026.md" deste notebook. Construa o mapa mental de Crase com estes ramos centrais: (1) CONCEITO/definicao; (2) REGRAS gerais; (3) CASOS ESPECIAIS e excecoes; (4) PEGADINHAS de prova; (5) CONEXOES com outros assuntos. Sob cada ramo, agrupe os subtopicos como nos-filhos, do mais cobrado ao menos. Priorize o que cai em concurso e mantenha os rotulos curtos.
```

Generate → explore os nós (cada nó abre um chat). Download (⋮ → Download) como imagem.
Salve como **`mapa-mental-crase--padrao--pestana--TESTE_2026.png`**.

## 4. 🎬 Vídeo (Video Overview)

Studio → **Video Overview** → **Customize**.
- **Formato:** Explainer (aula) · alternativa: Brief.
- **Estilo visual:** escolha um limpo/didático (ex.: "Whiteboard" ou "Clean").
- **Prompt "no que enfatizar":**

```
Faca um video-aula explicativo sobre Crase para quem estuda para concurso. Baseie-se na nota "crase--padrao--pestana--TESTE_2026.md" deste notebook. Enfatize as regras que mais caem e mostre 2-3 exemplos resolvidos passo a passo. Dedique um trecho as pegadinhas classicas da banca. Publico: candidato que ja viu o basico e quer fixar e evitar erros.
```

Generate (leva ~10–15 min). Download.
Salve como **`video-crase--padrao--pestana--TESTE_2026.mp4`**.

## 5. 📄 Report (Relatório / Guia de estudos)

Studio → **Reports** → **Create your own** (ou escolha o template *Study guide*).
- **Prompt do report:**

```
Gere um guia de estudos de Crase para concurso. Baseie-se na nota "crase--padrao--pestana--TESTE_2026.md" deste notebook. Use esta estrutura: 1) Resumo das regras essenciais; 2) Quadro de casos (obrigatorio/proibido/facultativo, quando aplicavel); 3) Lista de pegadinhas com exemplo de cada; 4) 5 dicas rapidas de memorizacao. Seja objetivo e use exemplos curtos.
```

Generate → o report é salvo como nota no notebook. Copie o conteúdo e salve nesta pasta como **`report-crase--padrao--pestana--TESTE_2026.md`**.

## 6. 🔗 Arquivos gerados (preencha os links conforme for salvando)

> Salve cada arquivo NESTA pasta do assunto e os wikilinks abaixo passam a funcionar.
> Se você não gerar ou não baixar algum, tudo bem — deixe o item desmarcado.

- 🎧 Podcast: [[podcast-crase--padrao--pestana--TESTE_2026.m4a]]
- 🧠 Mapa mental: [[mapa-mental-crase--padrao--pestana--TESTE_2026.png]]
- 🎬 Vídeo: [[video-crase--padrao--pestana--TESTE_2026.mp4]]
- 📄 Report: [[report-crase--padrao--pestana--TESTE_2026.md]]

## 7. 💬 Perguntas úteis no chat do notebook

- Quais são as 5 regras mais importantes de Crase para concurso?
- Quais as pegadinhas mais comuns de Crase em provas?
- Me dê 10 exemplos comentados sobre Crase.
- Qual a diferença entre os casos que mais confundem em Crase?

## ✅ Checklist

- [ ] Notebook criado com as fontes
- [ ] 🎧 Podcast gerado e salvo
- [ ] 🧠 Mapa mental gerado e salvo
- [ ] 🎬 Vídeo gerado e salvo (opcional)
- [ ] 📄 Report gerado e salvo (opcional)
- [ ] Atualizar `notebooklm_status: criado` no topo deste arquivo

> No **Plus** não há gargalo de quantidade de podcasts/dia — gere à vontade.
> (No gratuito são 3/dia; priorize os assuntos mais difíceis.) Cada membro do
> plano familiar tem os limites Plus na própria conta, se ativou o benefício do AI Pro.

---
<!-- Quando a automação (notebooklm-py) estiver disponível, este mesmo pacote
     alimenta o script que cria o notebook e sobe as fontes automaticamente. -->

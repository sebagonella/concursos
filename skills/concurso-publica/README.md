# concurso-publica

Etapa 3: transforma a estrutura de um concurso no vault em **site estático**
navegável. Publica todo o conteúdo abaixo da pasta do concurso — edital, análise da
banca, cronograma, mapas de matéria, materiais e leis, histórico, sinergia,
discursiva, títulos, o radar de notícias e o aprofundamento — com os seis recursos do NotebookLM **por
link** (resumo em áudio, resumo em vídeo, mapa mental, cartões de estudo, teste e
relatório; nenhuma mídia é copiada), quiz de flashcards e os prompts do pacote do
NotebookLM prontos para copiar. Uso local/rede doméstica; site só leitura (o vault é
a fonte de verdade).

```bash
# coletar o modelo do site a partir de um concurso
python scripts/site_collector.py --concurso-dir <.../CONCURSOS/SEDES_2026> --out site-model.json
```

```bash
# gerar o site completo
python scripts/site_builder.py --concurso-dir <.../CONCURSOS/SEDES_2026> --out out/site
python -m http.server -d out/site 8000     # conferir localmente
```

A saída espelha o vault: `{concurso}/{comum|cargo}/`, com as seções numeradas e
`materias/{materia}/{assunto}/`. Cada matéria tem duas visões — **Plano** (o mapa do
edital) e **Estudo** (os assuntos aprofundados). No Plano, cada tópico traz o literal
do edital e o checklist derivado à vista, e a um clique o material recomendado, as
pegadinhas da banca, a meta de questões e o que mais o mapa tiver escrito.

Versão atual: **0.29.0** — a versão do concurso (prevista, oficial, retificada, substituída) passa a vir do `.meta.json`, não do sufixo do nome da pasta: o índice ganha as etiquetas `oficial` e `substituído` e a capa avisa qual versão está em vigor; na 0.28.1, assunto com nome de mídia voltou a ter página de estudo.
que é o que permite ao `deploy.sh` reconstruir todo o build antes de enviar — sem isso,
concurso construído numa sessão anterior era republicado com o conteúdo daquela data).
Na 0.13.0: a ficha do aprofundamento mostra onde **cada** fonte foi
localizada, e o ponteiro vai inteiro — metade dos valores do vault é prosa livre que a
regex de página não casa. Na 0.12.0: correção de documentação, com o `SKILL.md`
acumulando "novidades da versão X" que pararam na 0.7.0. Na 0.11.2:
quatro defeitos de renderização — lista aninhada deixa de achatar, item de lista não
perde a linha de continuação, negrito contendo itálico converte, e o pipe cru de
wikilink não quebra mais a tabela.

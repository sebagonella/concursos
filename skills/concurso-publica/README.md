# concurso-publica

Etapa 3: transforma a estrutura de um concurso no vault em **site estático**
navegável. Publica todo o conteúdo abaixo da pasta do concurso — edital, análise da
banca, cronograma, mapas de matéria, materiais e leis, histórico, sinergia,
discursiva, títulos e o aprofundamento — com mídias embutidas (podcast, mapa mental,
vídeo, report), quiz de flashcards e os pacotes do NotebookLM. Uso local/rede
doméstica; site só leitura (o vault é a fonte de verdade).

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

Versão atual: **0.26.0** — o quiz lê os flashcards como o plugin Spaced Repetition lê: aceita o separador `?` (a `concurso-aprofunda` 0.17 deixa de emitir `??`), frente e verso de várias linhas e `:::`; contador e quiz usam o mesmo leitor, e baralho sem cartão legível sai em aviso e em `baralhos_sem_cartao`. Na 0.25.0: documento e mapa descartados por marcador de template deixam de sumir em silêncio: saem no aviso, nomeando arquivo e marcador, e na lista `descartados_placeholder` do modelo. O histórico completo está no [CHANGELOG.md](CHANGELOG.md).
que é o que permite ao `deploy.sh` reconstruir todo o build antes de enviar — sem isso,
concurso construído numa sessão anterior era republicado com o conteúdo daquela data).
Na 0.13.0: a ficha do aprofundamento mostra onde **cada** fonte foi
localizada, e o ponteiro vai inteiro — metade dos valores do vault é prosa livre que a
regex de página não casa. Na 0.12.0: correção de documentação, com o `SKILL.md`
acumulando "novidades da versão X" que pararam na 0.7.0. Na 0.11.2:
quatro defeitos de renderização — lista aninhada deixa de achatar, item de lista não
perde a linha de continuação, negrito contendo itálico converte, e o pipe cru de
wikilink não quebra mais a tabela.

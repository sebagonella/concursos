# Fixtures da concurso-radar

A regra do repositório é que **fixture espelha a saída real** — fixture inventado é
teste que se autoconfirma. Por isso este arquivo diz, um a um, o que é resposta real e o
que não pôde ser.

Coleta feita em **05/12/2026**, uma requisição de leitura por URL, com User-Agent
genérico de navegador.

## Respostas reais (recortadas)

| Arquivo | URL consultada | O que veio | O que o recorte tirou |
|---|---|---|---|
| `rss-gran-busca-anpd.xml` | `https://blog.grancursosonline.com.br/?s=anpd&feed=rss2` | 200, RSS 2.0, 829 kB, 30 itens | ficaram 3 itens (índices 0, 1 e 4) |
| `rss-estrategia.xml` | `https://www.estrategiaconcursos.com.br/blog/feed/` | 200 após redirecionar para `https://concursos.estrategia.com/portal/feed/`; RSS 2.0, 256 kB, 10 itens | ficaram 2 itens |
| `rss-concursosnobrasil.xml` | `https://concursosnobrasil.com/feed/` | 200, RSS 2.0, 17 kB, 15 itens | ficaram 2 itens |
| `rss-teletime.xml` | `https://teletime.com.br/feed/` | 200, RSS 2.0, 64 kB, 30 itens | ficaram 2 itens |
| `rss-convergencia.xml` | `https://convergenciadigital.com.br/feed/` | 200, RSS 2.0, 38 kB, 10 itens | ficaram 3 itens |
| `pncp-contrato.json` | `https://pncp.gov.br/api/pncp/v1/orgaos/44365866000171/contratos/2026/29` | 200, JSON, 2,4 kB | nada — bytes como vieram |
| `govbr-manutencao.html` | `https://www.gov.br/anpd/pt-br/@@search?SearchableText=concurso&sort_on=Date&sort_order=reverse` | **200 com a página "Estamos em manutenção"**, 168 kB | script de monitoramento, CSS e as imagens em base64 |
| `cebraspe-head-404.txt` | `https://cdn.cebraspe.org.br/concursos/ANPD_26/arquivos/ED_1_2026_ANPD_ABERTURA.pdf` (HEAD) | 404, `text/html` — o arquivo ainda não existia | o id da requisição |

Em todos os RSS o recorte fez duas coisas além de escolher os itens: **esvaziou o
`content:encoded`** (é a matéria inteira; não entra no repositório, e o coletor nunca lê
esse campo) e **removeu o `dc:creator`** (nome do autor, que o coletor também não lê). O
`description`, que é o trecho que a própria fonte oferece, ficou como veio.

Os itens foram escolhidos pelo que ensinam:

- no Gran, o primeiro tem o título com **"ANDP"** (erro de digitação da fonte) e só casa o
  termo pelo resumo; o segundo saiu na busca por "anpd" mas não cita o órgão nem no título
  nem no resumo; o `description` do primeiro e do terceiro começa por uma imagem com
  `alt="Concurso ANPD…"`, texto de atributo que **não** entra no resumo nem conta como
  casamento;
- no Teletime e na Convergência Digital há matéria que cita a ANPD e **não é sobre o
  concurso** (multa, decisão judicial, vazamento de dados) — é o caso que o
  `exigir_tambem` existe para filtrar antes de gastar IA. A do Teletime ainda fala em
  "regra de **concurso de infrações**": a palavra solta `concurso` a deixaria passar, e é
  por isso que o exemplo da ANPD exige `concurso público`.

## Escritos a partir da especificação (NÃO são resposta real)

| Arquivo | De onde saiu | Por quê |
|---|---|---|
| `govbr-busca-plone.html` | marcação do template de busca padrão do Plone (`search.pt`: `ol.searchResults`, `span.result-title`, `documentPublished`, `documentModified`, `croppedDescription`, `documentLocation`) | a única requisição permitida ao gov.br devolveu a página de manutenção; não há resposta real de busca para recortar |
| `govbr-busca-vazia.html` | o ramo "sem resultado" do mesmo template | idem |
| `atom-rfc4287.xml` | o exemplo da seção 1.1 da RFC 4287, sem alteração | nenhuma das fontes de exemplo publica Atom |

**Pendência aberta:** o leitor `govbr_busca` ainda não foi conferido contra uma página de
resultados real do gov.br. O portal pode ter personalizado a marcação do Plone; se tiver,
o leitor devolve `conteudo_inesperado` (erro nomeado, não lista vazia) e este fixture
precisa ser trocado por um recorte real. Os títulos e endereços dentro dele são
ilustrativos de propósito ("Resultado de exemplo 1").

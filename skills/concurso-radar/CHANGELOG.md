# Changelog — concurso-radar

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

## [0.2.0] - 2026-12-06

### Adicionado
- **`radar_transportar.py`**: leva o radar para a versão do concurso que substitui a
  atual. Desde a `concurso-prep` 1.19.0 a reconciliação não renomeia a pasta — a oficial
  nasce ao lado e declara `reconciliado_de` —, e o nome do concurso está dentro do radar
  (`concurso:` das notas, links da linha do tempo, `radar.json`, estado): levar é copiar
  trocando o identificador. Vão as notas, a linha do tempo, o estado e, por último, o
  `radar.json`, que é o que liga o radar na pasta nova. As tags do concurso passam a ser as
  que as notas da pasta nova já usam, com a escolha ecoada (`--tags` manda). Simulação por
  padrão; não escreve na pasta anterior (hash antes e depois); o que já existe e difere na
  nova é `CONFLITO` e fica (`--forcar` troca, com backup fora do vault); linha do tempo e
  estado que cresceram depois do transporte contam como feitos; segunda passada sem
  mudança; saída 0/1/2.
- **Concurso substituído é pulado.** `radar-headless.sh` deixa de rodar o concurso cuja
  versão mais nova já tem `radar.json` e registra `substituído por … — pulado`; pedido
  pelo nome (`--concurso`), é erro que diz qual pedir. Coletor (coleta e `--confirmar`) e
  gravador devolvem `concurso_substituido`. Enquanto a versão nova **não** tem radar, o da
  anterior continua rodando: é ele que avisa do edital.

### Corrigido
- Sem a regra acima, depois de configurar o radar na pasta oficial os dois rodariam todo
  dia, cada um com seu estado: a mesma notícia gravada duas vezes, em duas pastas, com o
  custo do agente em dobro. Reproduzido em teste no código antigo.

### Medido
Ensaio fora do vault com o radar real da ANPD (9 notas, 12 itens vistos): 12 operações,
39 ocorrências do nome antigo trocadas, nenhuma restante; anterior idêntica por hash;
segunda passada com 12 `JA-OK`; o coletor recusa a anterior e, na nova, não reapresenta
nenhum item.

## [0.1.1] - 2026-12-06

### Corrigido
- **Documentação:** o `SKILL.md` dizia que a `concurso-publica` não lê `09-RADAR/`. Desde a
  0.28.0 dela, a linha do tempo e os itens viram a seção Radar do site; configuração e
  estado continuam fora. Nenhum script mudou.

## [0.1.0] - 2026-12-05

### Adicionado
- **Coletor determinístico** (`radar_coletar.py`, só stdlib, sem IA) para quatro tipos de
  fonte: `rss` (RSS 2.0 e Atom), `govbr_busca` (página `@@search` do portal gov.br),
  `pncp_contrato` (JSON da API pública do PNCP; o item volta quando data, valor, vigência
  ou retificação mudam) e `url_existe` (arquivo que passa a responder). Casa termos sem
  acento, sem caixa e por palavra inteira; identifica o item pelo endereço sem parâmetros
  de rastreamento; guarda o lote como *pendente*.
- **Gravador determinístico** (`radar_gravar.py`): valida o lote classificado, cria uma
  nota por item de relevância alta ou média, acrescenta a linha na
  `00-LINHA-DO-TEMPO.md` e só então marca o item como visto. Não sobrescreve nota nem
  linha; relevância baixa é descartada e contada.
- **Agente** (`SKILL.md`): classe, relevância, confirmação em fonte oficial, resumo
  próprio de até duas frases e ação sugerida. Modo interativo, `--configurar` (com ensaio
  em pasta temporária e confirmação antes de gravar) e modo headless.
- **Job diário** (`radar-headless.sh`): roda o coletor para cada concurso com
  `09-RADAR/radar.json`; sem item novo não chama a IA; com item novo chama o runner
  headless do vault com teto de US$ 0,50; confere que o gravador realmente rodou; evento
  crítico (`edital`, `retificacao` ou `irregularidade` com relevância alta) ganha linha
  própria no Log do Dia. Units do systemd em `deploy/radar/`.
- Exemplo de configuração para o concurso da ANPD (`examples/`).

### Limites desta versão
- O leitor `govbr_busca` foi escrito contra a marcação padrão do Plone e ainda não foi
  conferido com uma página de resultados real: a consulta feita ao portal devolveu
  "Estamos em manutenção". A resposta real virou o fixture do caso de erro.
- O PNCP é consultado pelo contrato; a lista de termos aditivos (outro endereço da API)
  não é lida.

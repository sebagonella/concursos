# Changelog — concurso-radar

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · [SemVer](https://semver.org/lang/pt-BR/).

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

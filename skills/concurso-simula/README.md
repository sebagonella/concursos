# concurso-simula

O **banco de questões** de um concurso, feito das provas anteriores que já estão no vault,
e os **simulados** de cada pessoa, montados dele e corrigidos pela regra da banca.

Versão atual: **0.4.1** — antes de gravar o banco, confere-se se o gabarito é o de depois dos recursos. Na 0.4.0, `caderno_pdf.py`: o caderno do simulado em PDF, com a folha de respostas para imprimir na última página, para quem recebe por mensagem e não usa o Obsidian nem o site.

## Por que existe

O plano de estudo (`concurso-planeja`) marca simulado, mas o simulado era a prova anterior
inteira, em PDF: sem saber de que tópico é cada questão, um erro não diz o que estudar, e
cada prova só serve uma vez. As provas do BB já estavam no vault (cinco, 350 questões); o
que faltava era tirá-las do PDF com a resposta certa e ligar cada questão ao mapa da
matéria.

## Como funciona

```
caderno.pdf ──> pdftohtml -xml ──> leitor_cesgranrio.py ──> questões, textos-base, páginas,
                                   (geometria: colunas,      o que precisa de conferência
                                    marcas, mobília)
caderno.pdf + gabarito.pdf ──> concurso-afere (capa, par, tabela do caderno, anuladas)
.meta.json (matriz da prova) ──> materia_id de cada faixa da capa
    ──> extrair_banco.py ──> _COMUM/11-BANCO-QUESTOES/<prova>.json
                         └─> resumo_banco.py ──> 00-BANCO.md

banco + mapas (`## N. Título`) ──> vincular.py preparar ──> agente escolhe o tópico (JSON)
    ──> vincular.py aplicar ──> topico em cada questão + 00-BANCO.md refeito

banco (treino) + matriz do cargo + o que a pessoa já viu ──> montar_simulado.py
    ──> 10-ESTUDO/{PESSOA}/simulados/SIM-NN/ (caderno, folha, simulado.json, recortes/)
                                  └─ recorte.py (pdfinfo + pdftoppm) ──> recortes/*.png
caderno.md + recortes/ ──> caderno_pdf.py (reportlab) ──> caderno.pdf (+ a folha para imprimir)

mensagem da pessoa ──> corrigir_simulado.py transcrever ──> folha-de-respostas.md
folha + banco (a resposta certa) + regra do cargo (.meta.json) ──> corrigir_simulado.py corrigir
    ──> resultado.md (nota, mínimos, tópicos a rever, causa-NN::) + resultado.json
```

| Peça | O que é |
|---|---|
| `scripts/leitor_cesgranrio.py` | O leitor do caderno: lê o XML posicional do `pdftohtml`, remove a mobília, acha as marcas, lê por faixas e colunas, separa enunciado, alternativas e texto-base, e diz o que não garante |
| `scripts/extrair_banco.py` | Uma prova vira banco: confere o par com a afere, lê a resposta do caderno certo, casa a matéria com a matriz, marca duplicadas, grava (simula por padrão) |
| `scripts/vincular.py` | `preparar` lista as questões sem tópico e os tópicos de cada mapa; `aplicar` valida o JSON do agente e grava |
| `scripts/montar_simulado.py` | O simulado de uma pessoa: escolhe as questões (matriz, treino, inéditas para ela, texto-base junto), escreve o caderno, a folha e o `simulado.json` de uma vez |
| `scripts/caderno_pdf.py` | O caderno em PDF, para mandar por mensagem: lê só o `caderno.md` e os recortes (nunca o banco), põe a folha para imprimir na última página e guarda o hash do que o gerou nos metadados |
| `scripts/corrigir_simulado.py` | `transcrever`: a mensagem da pessoa vira a folha (o que não entende recusa, com o trecho); `corrigir`: a folha vira o resultado, pela regra da banca do `.meta.json` |
| `scripts/recorte.py` | A região da página da prova original como PNG, pelo poppler, para a questão que o leitor não garante |
| `scripts/resumo_banco.py` | O resumo `00-BANCO.md`: provas e uso, questões por matéria, o que conferir com a página |
| `scripts/simula_comum.py` | Caminhos, leitura do banco e o que a simula usa da afere e da planeja |

## Uso

```bash
python3 scripts/extrair_banco.py --concurso-dir <CONCURSO> --prova <…/provas-anteriores/prova.pdf> --uso treino [--gabarito G] [--aplicar] [--forcar] [--backup-dir D]
python3 scripts/vincular.py preparar --concurso-dir <CONCURSO> [--prova <prova>] [--materia <id>] [--todas] [--saida pendentes.json]
python3 scripts/vincular.py aplicar --concurso-dir <CONCURSO> --de vinculos.json [--aplicar] [--forcar] [--backup-dir D]
python3 scripts/resumo_banco.py --concurso-dir <CONCURSO> [--aplicar] [--forcar] [--backup-dir D]
python3 scripts/montar_simulado.py --concurso-dir <CONCURSO> --cargo <CARGO> --pessoa <PESSOA> [--materia ID ...] [--questoes N] [--semente N] [--aplicar]
python3 scripts/corrigir_simulado.py transcrever --concurso-dir <C> --cargo <CARGO> --pessoa <P> --simulado SIM-NN --respostas "<texto>" [--feito-em D] [--tempo T] [--aplicar] [--forcar]
python3 scripts/corrigir_simulado.py corrigir --concurso-dir <C> --cargo <CARGO> --pessoa <P> --simulado SIM-NN [--aplicar] [--forcar]
```

O fluxo completo, com o que o agente confere antes de gravar, está no [`SKILL.md`](SKILL.md);
as regras, no [`CONVENCOES.md`](CONVENCOES.md); o formato do banco, no
[`docs/CONTRATO-DE-DADOS.md`](../../docs/CONTRATO-DE-DADOS.md#banco-de-questões-11-banco-questoes).

## Medido nas provas do BB

| Prova | Questões | Para conferir | Anuladas |
|---|---:|---:|---:|
| Agente de Tecnologia 2021 | 70 | 11 | 1 |
| Agente Comercial 2023, prova A | 70 | 5 | 0 |
| Agente Comercial 2023, prova B | 70 | 3 | 0 |
| Agente Comercial 2023, prova C | 70 | 6 | 0 |
| Agente de Tecnologia 2023 | 70 | 8 | 0 |

As 350 marcas foram achadas e as 38 faixas das capas casaram com a matriz. Para conferir:
figura, tabela, alternativas fora do padrão ou iguais (fórmula achatada) e bloco depois da (E).

No treino do Agente Comercial (as três provas de 2023, 210 questões), o montador faz
**3 simulados completos** por pessoa sem repetir questão (210 distintas), e recusa o
quarto com o motivo; as 14 questões para conferir saem como recorte da prova (6, 3 e 5).

## Testes

```bash
python3 scripts/tests/test_leitor.py   # o leitor, regra a regra, num caderno sintético
python3 scripts/tests/test_banco.py    # extração, vínculo e resumo num vault de teste
python3 scripts/tests/test_simulado.py # montador e recorte (o recorte roda o poppler num PDF real)
python3 scripts/tests/test_correcao.py # transcrição e correção, com a regra gravada pelo correcao_prova.py
```

Sem rede e sem pytest. O caderno sintético (`scripts/tests/caderno.py`) reproduz o XML que o
poppler dá para a prova A de 2023 (medidas, ordem das colunas, mobília); o `.meta.json` da
fixture passa pelo `matriz_prova.py` da concurso-prep.

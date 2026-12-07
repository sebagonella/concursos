# concurso-simula

O **banco de questões** de um concurso, feito das provas anteriores que já estão no vault —
e, na versão seguinte, os simulados montados dele.

Versão atual: **0.1.0** — extrai o banco de uma prova da Cesgranrio (enunciado, alternativas, texto-base, resposta do caderno certo, anulada, matéria, página) com o que precisa de conferência; vínculo de cada questão a um tópico do mapa, julgado pelo agente; resumo do banco no vault.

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
```

| Peça | O que é |
|---|---|
| `scripts/leitor_cesgranrio.py` | O leitor do caderno: lê o XML posicional do `pdftohtml`, remove a mobília, acha as marcas, lê por faixas e colunas, separa enunciado, alternativas e texto-base, e diz o que não garante |
| `scripts/extrair_banco.py` | Uma prova vira banco: confere o par com a afere, lê a resposta do caderno certo, casa a matéria com a matriz, marca duplicadas, grava (simula por padrão) |
| `scripts/vincular.py` | `preparar` lista as questões sem tópico e os tópicos de cada mapa; `aplicar` valida o JSON do agente e grava |
| `scripts/resumo_banco.py` | O resumo `00-BANCO.md`: provas e uso, questões por matéria, o que conferir com a página |
| `scripts/simula_comum.py` | Caminhos, leitura do banco e o que a simula usa da afere e da planeja |

## Uso

```bash
python3 scripts/extrair_banco.py --concurso-dir <CONCURSO> --prova <…/provas-anteriores/prova.pdf> --uso treino [--gabarito G] [--aplicar] [--forcar] [--backup-dir D]
python3 scripts/vincular.py preparar --concurso-dir <CONCURSO> [--prova <prova>] [--materia <id>] [--todas] [--saida pendentes.json]
python3 scripts/vincular.py aplicar --concurso-dir <CONCURSO> --de vinculos.json [--aplicar] [--forcar] [--backup-dir D]
python3 scripts/resumo_banco.py --concurso-dir <CONCURSO> [--aplicar] [--forcar] [--backup-dir D]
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

## Testes

```bash
python3 scripts/tests/test_leitor.py   # o leitor, regra a regra, num caderno sintético
python3 scripts/tests/test_banco.py    # extração, vínculo e resumo num vault de teste
```

Sem rede e sem pytest. O caderno sintético (`scripts/tests/caderno.py`) reproduz o XML que o
poppler dá para a prova A de 2023 (medidas, ordem das colunas, mobília); o `.meta.json` da
fixture passa pelo `matriz_prova.py` da concurso-prep.

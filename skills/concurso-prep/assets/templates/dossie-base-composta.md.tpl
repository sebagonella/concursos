---
data: {{DATA_GERACAO}}
data_atualizacao: {{DATA_GERACAO}}
tipo: documentacao
status: PREVISTO
base_previsao: composta
tags:
  - concurso/{{ORGAO_SLUG}}/{{ANO}}
  - edital
data_geracao: {{DATA_GERACAO}}
---

# 🧭 Dossiê de evidências — {{ORGAO}} {{ANO}} (concurso inaugural)

> ⚠️ **CONTEÚDO PROVISÓRIO — base composta.** Este concurso não tem edital anterior do
> próprio órgão. O que está aqui vem de documentos oficiais do concurso e de editais
> de **referência** (mesma banca, órgãos análogos). Tudo será refeito com
> `--reconciliar` quando o edital sair.

## Como ler

| Nível | O que significa | O que fazer |
|---|---|---|
| **Certo** | Tem documento oficial do próprio concurso ou lei por trás | Estudar e aprofundar já |
| **Provável** | Cobrada de todos os cargos em pelo menos {{LIMIAR_PCT}}% dos editais de referência (e nunca em um só) | Estudar; aprofundar os de maior frequência |
| **Especulativo** | Aparece em poucos editais de referência, ou só como específica de uma especialidade | **Não** estudar ainda — esperar o edital |

## 1. O que o concurso já publicou

Cada linha traz a fonte e a data. `OFICIAL` = gov.br, DOU, banca; `IMPRENSA` = portal de
concursos — vale como previsão, não como fato.

{{TABELA_FATOS_OFICIAIS}}

## 2. Certo

{{TABELA_CERTO}}

## 3. Provável

Frequência = em quantos dos {{N_REFERENCIAS}} editais de referência a matéria é cobrada de todos
os cargos. Os tópicos são a **redação dos editais de referência**, não a do edital
deste concurso.

{{TABELA_PROVAVEL}}

## 4. Especulativo (fora do plano de estudo)

### 4.1 Depende da especialidade

Repete-se entre as referências, mas sempre no cargo de uma especialidade. Só vale se o
edital trouxer essa especialidade.

{{TABELA_POR_ESPECIALIDADE}}

### 4.2 Demais

{{TABELA_ESPECULATIVO}}

## 5. Estrutura provável da prova

> Estimativa das referências — **não** é regra deste concurso.

{{ESTRUTURA_ESTIMADA}}

## 6. Editais de referência usados

{{TABELA_REFERENCIAS}}

## 7. O que NÃO se sabe

{{O_QUE_NAO_SE_SABE}}

## 8. Quando o edital sair

1. Baixar o PDF oficial para `01-EDITAL/`.
2. Rodar a `concurso-prep` com `--reconciliar --edital <pdf> --modo oficial`: a versão
   prevista é preservada lado a lado e o relatório de diff mostra o que a previsão
   acertou, o que caiu e o que é novo.
3. Só então aprofundar o que era especulativo e entrou.

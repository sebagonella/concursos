#!/usr/bin/env python3
"""iniciar_pessoa.py — cria a pasta de estudo de uma pessoa e o perfil dela, em branco.

    {CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/perfil.md

O perfil é o questionário que a pessoa responde uma vez e que alimenta o planejador. As
matérias da tabela são as que o `.meta.json` atribui ao cargo (`materias[].cargos_ids`);
as perguntas da discursiva só entram se o cargo tem discursiva. Tudo isso é decidido por
`perfil.py`, que é onde as perguntas moram.

Regras:
- **Uma pasta por pessoa.** O nome é um apelido em UPPERCASE, sem acento. O nome
  derivado é sempre ecoado no JSON, mesmo quando igual ao informado.
- **Perfil que já existe nunca é tocado** (`PULADO`, no JSON). Para mudar respostas, use
  `perfil.py preencher`.
- **Só na versão viva do concurso.** Pasta substituída por outra (`reconciliado_de` de
  uma irmã) é recusada, com o nome da que vale.
- `--copiar-respostas-de <perfil.md>` traz as respostas de outro perfil — o da versão
  anterior do concurso, depois da reconciliação. Vai o texto como a pessoa escreveu; da
  tabela, só as matérias que existem nas duas. O que não veio fica como pendência.

Simulação por padrão; `--aplicar` grava. Saída: um JSON no stdout. Código 0 = feito (ou
nada a fazer); 1 = o resultado não é o que a simulação previu; 2 = recusado, nada gravado.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import perfil                                               # noqa: E402
from planeja_comum import (                                 # noqa: E402
    ARQ_PERFIL, PASTA_ESTUDO, RE_SLUG, ErroPlaneja, caminho_legivel, cargos_do_concurso,
    discursiva_presente, gravar_atomico, ler_meta, materias_do_cargo, pasta_da_pessoa,
    slug_pessoa, substituido_por, tags_da_vizinhanca,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
TEMPLATE = AQUI.parent / "assets" / "templates" / "perfil.md.tpl"
RE_MARCADOR = re.compile(r"\{[A-Z_]+\}")
TAG_AREA, TAG_ESTUDO = "area/carreira", "concurso/estudo"


def nome_do_cargo(meta: dict, cargo: str) -> str:
    for c in meta.get("cargos_gerados") or []:
        if isinstance(c, dict) and c.get("slug") == cargo and c.get("nome_completo"):
            return str(c["nome_completo"])
    for c in meta.get("cargos_validados") or []:
        if isinstance(c, dict) and cargo in (c.get("slug"), c.get("sigla")) and c.get("nome"):
            return str(c["nome"])
    if meta.get("cargo_slug") == cargo and isinstance(meta.get("cargo"), str):
        return meta["cargo"]
    return cargo


def renderizar(meta: dict, concurso: str, cargo: str, pessoa: str, tags: list[str],
               dia: date) -> str:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    valores = {
        "PESSOA": pessoa, "CONCURSO": concurso, "CARGO": cargo,
        "QUESTIONARIO_VERSAO": str(perfil.QUESTIONARIO_VERSAO),
        "DATA": dia.isoformat(), "DATA_ATUALIZACAO": f"{dia.isoformat()} 00:00",
        "TAGS": "\n".join(f"  - {t}" for t in tags),
        "ORGAO": str(meta.get("orgao") or meta.get("orgao_sigla") or concurso),
        "CARGO_NOME": nome_do_cargo(meta, cargo),
    }
    texto = tpl
    for k, v in valores.items():
        texto = texto.replace("{" + k + "}", v)
    # as perguntas por último: o texto delas pode ter chaves que não são marcador
    texto = texto.replace("{PERGUNTAS}", perfil.corpo_md(meta, cargo).rstrip("\n"))
    frente_e_cabeca = texto.split("\n## ", 1)[0]
    sobra = RE_MARCADOR.findall(frente_e_cabeca)
    if sobra:
        raise ErroPlaneja("template_incompleto", f"marcador sem valor no perfil: {sorted(set(sobra))}")
    return texto


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--concurso-dir", required=True)
    ap.add_argument("--cargo", required=True, help="a pasta do cargo, em UPPERCASE")
    ap.add_argument("--pessoa", required=True, help="apelido; vira o nome da pasta")
    ap.add_argument("--copiar-respostas-de", help="perfil.md de onde trazer as respostas")
    ap.add_argument("--data", help="AAAA-MM-DD do perfil (padrão: hoje)")
    ap.add_argument("--aplicar", action="store_true", help="grava (sem ela, só simula)")
    a = ap.parse_args(argv)

    concurso = Path(a.concurso_dir).expanduser().resolve()
    saida: dict = {"concurso": concurso.name, "cargo": a.cargo, "aplicado": False, "avisos": []}
    try:
        meta = ler_meta(concurso)
        if not meta:
            raise ErroPlaneja("concurso_sem_meta", f"{caminho_legivel(concurso)} não tem .meta.json legível")
        viva = substituido_por(concurso)
        if viva:
            raise ErroPlaneja("concurso_substituido",
                              f"{concurso.name} foi substituído por {viva}: crie a pasta da pessoa lá "
                              f"(--concurso-dir {caminho_legivel(concurso.parent / viva)})")
        if not RE_SLUG.match(a.cargo):
            raise ErroPlaneja("cargo_invalido", f"cargo {a.cargo!r} não é uma pasta UPPERCASE")
        cargos = cargos_do_concurso(meta)
        materias = materias_do_cargo(meta, a.cargo)
        if not materias:
            raise ErroPlaneja("cargo_sem_materias",
                              f"nenhuma matéria do .meta.json tem {a.cargo!r} em cargos_ids "
                              f"(cargos do concurso: {', '.join(cargos) or 'nenhum'})")
        cargo_dir = concurso / a.cargo
        if not cargo_dir.is_dir():
            leve = "pasta do cargo" in (meta.get("gerado_sem") or [])
            raise ErroPlaneja("cargo_sem_pasta",
                              f"{concurso.name}/{a.cargo}/ não existe"
                              + (": é a versão leve, sem pasta de cargo (gerado_sem) — o perfil "
                                 "nasce depois da reconciliação com o edital" if leve else ""))
        pessoa = slug_pessoa(a.pessoa)
        if not pessoa or not RE_SLUG.match(pessoa):
            raise ErroPlaneja("pessoa_invalida", f"apelido {a.pessoa!r} não dá nome de pasta")
        saida["pessoa"] = pessoa
        saida["pessoa_informada"] = a.pessoa
        if pessoa != a.pessoa:
            saida["avisos"].append(f"a pasta da pessoa será {pessoa} (informado: {a.pessoa!r})")
        dia = date.fromisoformat(a.data) if a.data else date.today()

        destino = pasta_da_pessoa(concurso, a.cargo, pessoa) / ARQ_PERFIL
        rel = destino.relative_to(concurso)
        saida["perfil"] = str(rel)
        saida["materias"] = [m["materia_id"] for m in materias]
        saida["discursiva"] = discursiva_presente(meta, a.cargo)
        irmas = sorted(p.name for p in (cargo_dir / PASTA_ESTUDO).iterdir()
                       if p.is_dir() and not p.name.startswith(".")) \
            if (cargo_dir / PASTA_ESTUDO).is_dir() else []
        saida["pessoas_no_cargo"] = irmas

        if destino.exists():
            saida["status"] = "PULADO"
            saida["motivo"] = "o perfil já existe e nunca é regerado; para mudar respostas use perfil.py preencher"
            print(json.dumps(saida, ensure_ascii=False, indent=2))
            return SAIDA_OK

        vizinhanca = tags_da_vizinhanca(cargo_dir)
        if not any(t.startswith("concurso/") for t in vizinhanca):
            saida["avisos"].append("nenhuma nota do cargo tem tag `concurso/…`: o perfil fica só com "
                                   f"{TAG_AREA} e {TAG_ESTUDO}")
        tags = [TAG_AREA, *vizinhanca, TAG_ESTUDO]
        saida["tags"] = tags
        conteudo = renderizar(meta, concurso.name, a.cargo, pessoa, tags, dia)

        if a.copiar_respostas_de:
            origem = Path(a.copiar_respostas_de).expanduser().resolve()
            try:
                brutas = perfil.respostas_brutas(origem.read_text(encoding="utf-8"))
            except OSError as e:
                raise ErroPlaneja("origem_ilegivel", str(e)) from e
            ids_novos = {m["materia_id"] for m in materias}
            com_disc = saida["discursiva"]
            campos_novos = {c.id for c in perfil.campos(com_disc)}
            levar = {"campos": {k: v for k, v in brutas["campos"].items() if k in campos_novos},
                     "materias": {k: v for k, v in brutas["materias"].items() if k in ids_novos}}
            conteudo, ops = perfil.planejar_preenchimento(conteudo, levar, forcar=False)
            saida["copiado_de"] = caminho_legivel(origem)
            saida["respostas_copiadas"] = sum(1 for op in ops if op["status"] == "A-FAZER")
            ficaram = sorted(set(brutas["materias"]) - ids_novos)
            if ficaram:
                saida["avisos"].append("matérias do perfil de origem que este cargo não tem "
                                       f"(ficaram de fora): {', '.join(ficaram)}")
            fora = sorted(set(brutas["campos"]) - campos_novos)
            if fora:
                saida["avisos"].append(f"respostas sem pergunta neste perfil: {', '.join(fora)}")

        leitura = perfil.ler(conteudo)
        saida["pendencias"] = len(leitura["pendencias"])
        saida["completo"] = leitura["completo"]
        saida["status"] = "A-FAZER"
        if a.aplicar:
            gravar_atomico(destino, conteudo)
            saida["aplicado"] = True
            saida["status"] = "FEITO"
        saida["proximo_passo"] = (
            f"mandar o questionário: python3 {caminho_legivel(AQUI / 'perfil.py')} questionario "
            f"--concurso-dir {caminho_legivel(concurso)} --cargo {a.cargo}")
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO

    divergiu = []
    if saida["aplicado"] and destino.read_text(encoding="utf-8") != conteudo:
        divergiu.append("o perfil gravado não é o que a simulação previu")
    if divergiu:
        saida["divergiu"] = divergiu
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_DIVERGIU if divergiu else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

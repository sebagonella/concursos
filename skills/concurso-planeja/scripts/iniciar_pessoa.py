#!/usr/bin/env python3
"""iniciar_pessoa.py — cadastra uma pessoa num cargo: a pasta dela e a inscrição, em branco.

    _PESSOAS/{PESSOA}/perfil.md                          o que é da pessoa (rotina, tempo,
                                                         como estuda) — vale para todo
                                                         concurso que ela estudar
    {CONCURSO}/{CARGO}/10-ESTUDO/{PESSOA}/perfil-do-cargo.md
                                                         o que é do cargo (o nível nas
                                                         matérias, a banca, a meta)

Os dois são o questionário que a pessoa responde e que alimenta o planejador. As matérias
da tabela são as que o `.meta.json` atribui ao cargo (`materias[].cargos_ids`); as
perguntas da discursiva só entram se o cargo tem discursiva. Tudo isso é decidido por
`perfil.py`, que é onde as perguntas moram (e de quem cada uma é).

Regras:
- **Uma pasta por pessoa**, a mesma em todos os concursos. O nome é um apelido em
  UPPERCASE, sem acento. O nome derivado é sempre ecoado no JSON, mesmo quando igual ao
  informado.
- **Nota que já existe nunca é tocada** (`PULADO`, no JSON): a pessoa que já tem o perfil
  dela, de outro concurso, ganha só o perfil do cargo novo. Para mudar respostas, use
  `perfil.py preencher`.
- **Só na versão viva do concurso.** Pasta substituída por outra (`reconciliado_de` de
  uma irmã) é recusada, com o nome da que vale.
- `--copiar-respostas-de <perfil>` traz as respostas de outro perfil do cargo — o da
  versão anterior do concurso, depois da reconciliação. Vai o texto como a pessoa
  escreveu; da tabela, só as matérias que existem nas duas. O que não veio fica como
  pendência. O perfil da pessoa não é copiado: ele é um só.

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
    ARQ_PERFIL, ARQ_PERFIL_CARGO, PASTA_ESTUDO, RE_SLUG, ErroPlaneja, caminho_legivel,
    cargos_do_concurso, discursiva_presente, gravar_atomico, inscricoes, ler_meta,
    materias_do_cargo, nome_do_cargo, pasta_da_inscricao, pasta_da_pessoa, slug_pessoa,
    substituido_por, tags_da_vizinhanca,
)

SAIDA_OK, SAIDA_DIVERGIU, SAIDA_RECUSADO = 0, 1, 2
TEMPLATES = AQUI.parent / "assets" / "templates"
TEMPLATE = {perfil.PESSOA: TEMPLATES / "perfil.md.tpl",
            perfil.CARGO: TEMPLATES / "perfil-do-cargo.md.tpl"}
RE_MARCADOR = re.compile(r"\{[A-Z_]+\}")
TAG_AREA, TAG_ESTUDO = "area/carreira", "concurso/estudo"


def renderizar(meta: dict, concurso: str, cargo: str, pessoa: str, tags: list[str],
               dia: date, dono: str = perfil.CARGO) -> str:
    """A nota do `dono` (a da pessoa ou a do cargo), em branco."""
    tpl = TEMPLATE[dono].read_text(encoding="utf-8")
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
    texto = texto.replace("{PERGUNTAS}", perfil.corpo_md(meta, cargo, dono).rstrip("\n"))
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

        pessoa_dir = pasta_da_pessoa(concurso.parent, pessoa)
        destinos = {perfil.PESSOA: pessoa_dir / ARQ_PERFIL,
                    perfil.CARGO: pasta_da_inscricao(concurso, a.cargo, pessoa) / ARQ_PERFIL_CARGO}
        saida["perfil"] = str(destinos[perfil.PESSOA].relative_to(concurso.parent))
        saida["perfil_do_cargo"] = str(destinos[perfil.CARGO].relative_to(concurso))
        saida["materias"] = [m["materia_id"] for m in materias]
        saida["discursiva"] = discursiva_presente(meta, a.cargo)
        irmas = sorted(p.name for p in (cargo_dir / PASTA_ESTUDO).iterdir()
                       if p.is_dir() and not p.name.startswith(".")) \
            if (cargo_dir / PASTA_ESTUDO).is_dir() else []
        saida["pessoas_no_cargo"] = irmas
        outras = [f"{i['concurso_dir'].name}/{i['cargo']}" for i in inscricoes(pessoa_dir)
                  if (i["concurso_dir"], i["cargo"]) != (concurso, a.cargo)]
        if outras:
            saida["avisos"].append(
                f"{pessoa} já está inscrita em {', '.join(outras)}: o check-in e o plano passam a "
                "juntar os cargos e repartir o tempo entre eles. Responda só as perguntas do "
                "cargo (perfil.py questionario --so cargo) e grave na inscrição nova "
                "(perfil.py preencher <pasta da pessoa> --inscricao CONCURSO/CARGO)")

        vizinhanca = tags_da_vizinhanca(cargo_dir)
        if not any(t.startswith("concurso/") for t in vizinhanca):
            saida["avisos"].append("nenhuma nota do cargo tem tag `concurso/…`: o perfil do cargo "
                                   f"fica só com {TAG_AREA} e {TAG_ESTUDO}")
        tags = {perfil.PESSOA: [TAG_AREA, TAG_ESTUDO], perfil.CARGO: [TAG_AREA, *vizinhanca, TAG_ESTUDO]}
        saida["tags"] = tags[perfil.CARGO]

        conteudos: dict[str, str] = {}
        saida["notas"] = {}
        for dono, destino in destinos.items():
            if destino.exists():
                saida["notas"][dono] = {"status": "PULADO",
                                        "motivo": "já existe e nunca é regerada; para mudar "
                                                  "respostas use perfil.py preencher"}
                continue
            conteudos[dono] = renderizar(meta, concurso.name, a.cargo, pessoa, tags[dono], dia, dono)
            saida["notas"][dono] = {"status": "A-FAZER"}

        if a.copiar_respostas_de and perfil.CARGO in conteudos:
            origem = Path(a.copiar_respostas_de).expanduser().resolve()
            try:
                brutas = perfil.respostas_brutas(origem.read_text(encoding="utf-8"))
            except OSError as e:
                raise ErroPlaneja("origem_ilegivel", str(e)) from e
            ids_novos = {m["materia_id"] for m in materias}
            campos_novos = {c.id for c in perfil.campos(saida["discursiva"], perfil.CARGO)}
            levar = {"campos": {k: v for k, v in brutas["campos"].items() if k in campos_novos},
                     "materias": {k: v for k, v in brutas["materias"].items() if k in ids_novos}}
            conteudos[perfil.CARGO], ops = perfil.planejar_preenchimento(
                conteudos[perfil.CARGO], levar, forcar=False)
            saida["copiado_de"] = caminho_legivel(origem)
            saida["respostas_copiadas"] = sum(1 for op in ops if op["status"] == "A-FAZER")
            ficaram = sorted(set(brutas["materias"]) - ids_novos)
            if ficaram:
                saida["avisos"].append("matérias do perfil de origem que este cargo não tem "
                                       f"(ficaram de fora): {', '.join(ficaram)}")

        if not conteudos:
            saida["status"] = "PULADO"
            saida["motivo"] = ("a pessoa já tem o perfil e o perfil deste cargo; para mudar "
                               "respostas use perfil.py preencher")
            print(json.dumps(saida, ensure_ascii=False, indent=2))
            return SAIDA_OK
        if perfil.CARGO in conteudos:
            leitura = perfil.ler(conteudos[perfil.CARGO])
            saida["pendencias"] = len(leitura["pendencias"])
        saida["status"] = "A-FAZER"
        if a.aplicar:
            for dono, conteudo in conteudos.items():
                gravar_atomico(destinos[dono], conteudo)
                saida["notas"][dono]["status"] = "FEITO"
            saida["aplicado"] = True
            saida["status"] = "FEITO"
        so = "" if perfil.PESSOA in conteudos else " --so cargo"
        saida["proximo_passo"] = (
            f"mandar o questionário: python3 {caminho_legivel(AQUI / 'perfil.py')} questionario "
            f"--concurso-dir {caminho_legivel(concurso)} --cargo {a.cargo}{so}")
    except ErroPlaneja as e:
        saida.update(e.como_json())
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        return SAIDA_RECUSADO

    divergiu = [f"{destinos[d].name}: o arquivo gravado não é o que a simulação previu"
                for d, c in conteudos.items()
                if saida["aplicado"] and destinos[d].read_text(encoding="utf-8") != c]
    if divergiu:
        saida["divergiu"] = divergiu
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return SAIDA_DIVERGIU if divergiu else SAIDA_OK


if __name__ == "__main__":
    sys.exit(main())

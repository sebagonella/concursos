#!/usr/bin/env python3
"""
diff_editais.py - Compara o conteudo programatico de duas versoes (previsto vs oficial).

Le os campos `materias[].topicos` de dois arquivos .meta.yml (ou JSON) e classifica
cada topico em: mantido, removido, novo ou alterado.

Uso:
    python diff_editais.py --v1 <meta-ou-pasta> --v2 <meta-ou-pasta> [--json]
        [--cargo CARGO] [--mapa-cargos V1=V2[,V2b] ...] [--equivalencias arquivo.json]

Saida: relatorio legivel (ou JSON com --json) das mudancas.

Quando a V1 e' PREVISTA, o resultado ganha a secao `previsto`: o que foi previsto,
MATERIA A MATERIA (confirmada ou nao, por nivel de confianca), as materias do edital
que nao estavam previstas, os pares suspeitos de equivalencia e as estimativas
(total de questoes, datas) conferidas contra o edital.

Cargo que mudou de nome entre as versoes: o diff por cargo so' casa cargo de MESMO
nome. Previsto de concurso inaugural nasce com cargo provisorio (`ESPECIALISTA`) e o
edital traz `ESPECIALISTA-AREA-1..4` — sem tratar isso, o relatorio dizia "0 mantidos,
tudo removido". Com UM cargo previsto sem par na V2, ele e' comparado com todos os
cargos da V2 (e o resultado diz que fez isso); nos outros casos, `--mapa-cargos`.

Heuristica de matching:
- Normaliza texto (lowercase, sem acento, sem pontuacao, espacos colapsados)
- IDENTICO: normalizacao igual -> mantido
- SIMILAR (>= LIMIAR de similaridade): -> alterado (mesmo tema, redacao mudou)
- SEM PAR no outro lado: novo (so na v2) ou removido (so na v1)
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from materia_id import propor_id, tokens_significativos  # noqa: E402

LIMIAR_SIMILAR = 0.72
# Par SUSPEITO de ser a mesma materia com nomes diferentes: nome parecido (Jaccard dos
# tokens) ou conteudo parecido (fracao dos tokens dos topicos da menor contida na
# maior). Moram aqui porque dois scripts perguntam a mesma coisa — o `compor_base.py`
# (entre editais de referencia) e este (previsto x oficial) — e limiar copiado deriva.
LIMIAR_NOME, LIMIAR_CONTEUDO, MINIMO_DE_TOKENS = 0.5, 0.5, 4


def normalizar(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in nfkd if not unicodedata.combining(c))
    texto = texto.lower()
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto


def carregar_topicos(path: Path) -> dict[str, list[str]]:
    """Retorna {materia: [topicos]}. Prefere .meta.json; YAML como fallback legado."""
    # Aceita a PASTA do concurso ou o arquivo de metadata direto: passar a pasta
    # e o natural para quem usa (é o que a skill tem em mãos) e antes estourava
    # IsADirectoryError.
    if path.is_dir():
        for cand in (".meta.json", ".meta.yml"):
            if (path / cand).exists():
                path = path / cand
                break
        else:
            sys.exit(f"ERRO: nem .meta.json nem .meta.yml em {path}")
    raw = path.read_text(encoding="utf-8")
    data = None
    # Tentar JSON primeiro (formato preferido desde v1.2)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Fallback: tentar PyYAML se disponivel (arquivos .meta.yml legados)
        try:
            import yaml
        except ImportError:
            sys.stderr.write(
                "AVISO: arquivo nao e JSON e PyYAML nao esta instalado. "
                "Prefira .meta.json ou instale: pip install pyyaml\n"
            )
            sys.exit(3)
        try:
            data = yaml.safe_load(raw)
        except yaml.YAMLError as e:  # item 10: YAML malformado nao pode subir cru
            sys.stderr.write(f"ERRO: YAML malformado em {path}: {e}\n")
            sys.exit(3)
    if not isinstance(data, dict):
        sys.stderr.write(f"ERRO: conteudo de {path} nao e um objeto/dict.\n")
        sys.exit(3)
    materias = {}
    for m in data.get("materias", []):
        nome = m.get("nome", "SEM_NOME")
        materias[nome] = m.get("topicos", [])
    return materias


CARGO_UNICO = "(cargo único)"


def carregar_por_cargo(path: Path) -> dict[str, dict[str, list[str]]]:
    """Retorna {cargo: {materia: [topicos]}} — a visão que a reconciliação exige.

    O item 8 diz que a reconciliação roda POR CARGO, e não rodava: `carregar_topicos`
    lê só `materias[]`, e `materias_por_cargo` não era conhecido em lugar nenhum deste
    script. Num concurso de 3 cargos como o SEDES, remover tópicos da matéria específica
    de 2 deles resultava em **0 removidos** — a mudança passava em silêncio.

    Três formatos convivem no vault e todos precisam ser lidos:
      - `materias[].cargos_ids`  -> schema novo, sem ambiguidade
      - `materias_por_cargo`     -> formato do SEDES; é a visão completa por cargo
      - `materias[]` sem nada    -> cargo único (ou meta incompleto, que o
                                    validate_output acusa como mapa órfão)
    """
    data = carregar_meta_completo(path)
    materias = [m for m in (data.get("materias") or []) if isinstance(m, dict)]
    por_cargo: dict[str, dict[str, list[str]]] = {}

    def por(cargo, m):
        por_cargo.setdefault(cargo, {})[m.get("nome", "SEM_NOME")] = m.get("topicos") or []

    com_ids = [m for m in materias if m.get("cargos_ids")]
    for m in com_ids:
        for c in m["cargos_ids"]:
            por(c, m)

    legado = data.get("materias_por_cargo") or {}
    for cargo, lista in legado.items():
        for m in lista or []:
            if isinstance(m, dict):
                por(cargo, m)

    # Matéria de `materias[]` que não apareceu em nenhum cargo não pode sumir do
    # diff só porque o formato antigo não dizia de quem ela é.
    if legado:
        ja_vistas = {n for mats in por_cargo.values() for n in mats}
        for m in materias:
            if m.get("cargos_ids") or m.get("nome", "SEM_NOME") in ja_vistas:
                continue
            for cargo in por_cargo:
                por(cargo, m)
    elif not com_ids:
        for m in materias:
            por(CARGO_UNICO, m)

    return por_cargo or {CARGO_UNICO: {}}


def carregar_materias(path: Path) -> list[dict]:
    """Uma entrada por materia, com os cargos a que ela pertence e o que o meta diz
    dela (`materia_id`, `confianca`, `tipo`).

    E' a visao que a comparacao MATERIA A MATERIA precisa; a de `carregar_por_cargo`
    (cargo -> materia -> topicos) perde o `materia_id` e a `confianca`. Parte dela
    para que os tres formatos de meta sejam lidos de um jeito so'. Materia de mesmo
    nome com topicos diferentes em cargos diferentes vira duas entradas.
    """
    data = carregar_meta_completo(path)
    bruto_de: dict[tuple, dict] = {}
    for m in data.get("materias") or []:
        if isinstance(m, dict):
            for c in (m.get("cargos_ids") or [None]):
                bruto_de.setdefault((m.get("nome", "SEM_NOME"), c), m)
    for cargo, lista in (data.get("materias_por_cargo") or {}).items():
        for m in lista or []:
            if isinstance(m, dict):
                bruto_de.setdefault((m.get("nome", "SEM_NOME"), cargo), m)

    entradas: dict[tuple, dict] = {}
    for cargo, mats in carregar_por_cargo(path).items():
        for nome, topicos in mats.items():
            bruto = bruto_de.get((nome, cargo)) or bruto_de.get((nome, None)) or {}
            chave = (nome, tuple(normalizar(t) for t in topicos))
            e = entradas.setdefault(chave, {
                "nome": nome,
                "materia_id": bruto.get("materia_id") or propor_id(nome),
                "topicos": list(topicos), "cargos": [],
                "confianca": bruto.get("confianca"), "tipo": bruto.get("tipo")})
            if cargo not in e["cargos"]:
                e["cargos"].append(cargo)
    return list(entradas.values())


def similaridade(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def contencao_tokens(a: str, b: str) -> float:
    """Fracao de tokens do menor conjunto contidos no maior.
    Captura casos de 'tema expandido' (ex: 'SWOT e BSC' dentro de
    'SWOT, BSC e mapa estrategico'), onde o SequenceMatcher pontua baixo
    por causa do tamanho, mas o tema e o mesmo."""
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    menor = ta if len(ta) <= len(tb) else tb
    inter = ta & tb
    return len(inter) / len(menor)


def sao_o_mesmo_tema(a: str, b: str, limiar: float) -> tuple[bool, float]:
    """Combina similaridade de sequencia com contencao de tokens.
    Retorna (eh_alterado, score_reportado)."""
    s = similaridade(a, b)
    if s >= limiar:
        return True, s
    # sinal secundario: forte contencao + alguma similaridade textual
    c = contencao_tokens(a, b)
    if c >= 0.80 and s >= 0.45:
        return True, round(max(s, c), 2)
    return False, s


def tokens_de_conteudo(topicos) -> set:
    """Tokens dos topicos, sem os numeros de item ("1", "2.3") que todo edital tem."""
    toks = set()
    for t in topicos:
        toks.update(x for x in tokens_significativos(t) if not x.isdigit())
    return toks


def par_suspeito(nome_a: set, conteudo_a: set, nome_b: set, conteudo_b: set) -> dict | None:
    """As duas materias PODEM ser a mesma disciplina? Devolve o motivo e as notas, ou None.

    Nunca funde: decidir que "Informatica" e "Nocoes de TI" sao a mesma coisa e' juizo
    de quem le, que responde num arquivo de equivalencias. Compara por palavra inteira
    — letra a letra propunha "Hidrologia ~ Toxicologia" e "Lingua Portuguesa ~ Lingua
    Inglesa" no primeiro ensaio real.
    """
    uniao = nome_a | nome_b
    nome = len(nome_a & nome_b) / len(uniao) if uniao else 0.0
    menor = min(len(conteudo_a), len(conteudo_b))
    conteudo = len(conteudo_a & conteudo_b) / menor if menor >= MINIMO_DE_TOKENS else 0.0
    if nome >= LIMIAR_NOME or conteudo >= LIMIAR_CONTEUDO:
        return {"motivo": "nome" if nome >= LIMIAR_NOME else "conteudo",
                "nome": round(nome, 2), "conteudo": round(conteudo, 2)}
    return None


def carregar_meta_completo(path: Path) -> dict:
    """Carrega o meta inteiro (nao so materias) para o diff estrutural."""
    # Aceita a PASTA do concurso ou o arquivo de metadata direto: passar a pasta
    # e o natural para quem usa (é o que a skill tem em mãos) e antes estourava
    # IsADirectoryError.
    if path.is_dir():
        for cand in (".meta.json", ".meta.yml"):
            if (path / cand).exists():
                path = path / cand
                break
        else:
            sys.exit(f"ERRO: nem .meta.json nem .meta.yml em {path}")
    raw = path.read_text(encoding="utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:
            import yaml
            return yaml.safe_load(raw) or {}
        except Exception:
            return {}


def _get(d, *ks, default=None):
    for k in ks:
        if not isinstance(d, dict):
            return default
        d = d.get(k, {})
    return d if d != {} else default


def _primeiro(meta: dict, caminhos: list[tuple]):
    """Primeiro caminho que existir. Os campos de vagas/salario nao moram sempre
    no mesmo lugar: o schema novo os poe na raiz, e o `.meta.json` do SEDES os tem
    em `cargo.vagas_imediatas` / `cargo.remuneracao`. Olhando so a raiz, o diff
    estrutural ficava CEGO justamente para vagas e salario — que sao, junto com as
    datas, o que retificacao costuma mexer (B.4). Verificado: mudar
    `cargo.vagas_imediatas` de 133 para 150 no SEDES nao produzia mudanca nenhuma.
    """
    for c in caminhos:
        v = _get(meta, *c)
        if v is not None:
            return v
    return None


def _por_cargo_estrutural(meta: dict) -> dict[str, dict]:
    """{sigla: {vagas/salario}} a partir de `cargos_validados` ou `cargos_multi`."""
    out = {}
    for lista in (meta.get("cargos_validados"), meta.get("cargos_multi")):
        for c in lista or []:
            if not isinstance(c, dict):
                continue
            sigla = c.get("sigla") or c.get("slug")
            if not sigla:
                continue
            out.setdefault(sigla, {
                "Vagas (AC imediatas)": c.get("vagas_ac") or c.get("vagas_imediatas"),
                "Vagas totais": c.get("vagas_total"),
                "Salário": c.get("salario") or c.get("remuneracao"),
            })
    return out


def _presente_de(bloco):
    """`presente` de um bloco {discursiva,titulos,objetiva}, ou None se nao da' para saber.

    O que havia aqui era `bool(_get(m, "estrutura_prova", "discursiva"))` — e o
    schema exige a forma `{"presente": bool}`, entao o `bool()` avaliava o DICT:
    `{"presente": false}` e truthy. Resultado: retificacao que LIGA ou DESLIGA a
    discursiva devolvia zero mudancas, exatamente no campo que o B.4 diz ser o que
    retificacao mexe. Verificado: `presente False -> True` dava `[]`.

    As tres formas que convivem no vault:
      - bloco ausente/None  -> None (desconhecido; nao se afirma nada)
      - {"presente": bool}  -> o valor (a forma do schema)
      - dict sem `presente` -> True (legado: existir o bloco ja e' declarar que tem)
    """
    if bloco is None:
        return None
    if isinstance(bloco, dict):
        return bool(bloco.get("presente")) if "presente" in bloco else True
    return bool(bloco)


def _por_cargo_prova(meta: dict) -> dict:
    """Estrutura da prova POR CARGO, de `estrutura_prova_por_cargo`.

    O proprio schema diz que este campo "alimenta o diff estrutural da
    retificacao" — e o diff nunca o leu. No SEDES ele e' o unico lugar onde se
    sabe que titulos valem so' para o ASSISTENTE-SOCIAL e que a discursiva dele e'
    "estudo de caso" enquanto a dos outros dois e' "redacao": uma retificacao que
    tirasse os titulos de um cargo, ou trocasse o tipo da discursiva, passava em
    silencio.
    """
    out = {}
    pc = meta.get("estrutura_prova_por_cargo")
    if not isinstance(pc, dict):
        return out
    for sigla, bloco in pc.items():
        if not isinstance(bloco, dict):
            continue
        out[sigla] = {
            "Tem discursiva?": _presente_de(bloco.get("discursiva")),
            "Tipo da discursiva": _get(bloco, "discursiva", "tipo"),
            "Tem prova de títulos?": _presente_de(bloco.get("titulos")),
        }
    return out


def diff_estrutural(m1: dict, m2: dict) -> list[dict]:
    """Item 16: compara campos estruturais da prova entre as duas versoes."""
    campos = [
        ("Total de questões", ["estrutura_prova", "objetiva", "total_questoes"]),
        ("Data da prova", ["datas_chave", "prova_data"]),
        ("Tipo da discursiva", ["estrutura_prova", "discursiva", "tipo"]),
    ]
    alias = {
        "Vagas (AC imediatas)": [("vagas_ac",), ("cargo", "vagas_ac"),
                                 ("cargo", "vagas_imediatas")],
        "Vagas totais": [("vagas_total",), ("cargo", "vagas_total")],
        "Salário": [("salario",), ("cargo", "salario"), ("cargo", "remuneracao")],
    }

    mudancas = []
    for nome, caminho in campos:
        v1, v2 = _get(m1, *caminho), _get(m2, *caminho)
        if (v1 is not None or v2 is not None) and v1 != v2:
            mudancas.append({"campo": nome, "de": v1, "para": v2})

    # `titulos` entra junto: a Etapa 9b virou central na 1.8.0 e o validador confere
    # os dois lados, mas a retificacao que TIRA titulos de um cargo nao aparecia.
    for nome, chave in (("Tem discursiva?", "discursiva"),
                        ("Tem prova de títulos?", "titulos")):
        d1 = _presente_de(_get(m1, "estrutura_prova", chave))
        d2 = _presente_de(_get(m2, "estrutura_prova", chave))
        if (d1 is not None or d2 is not None) and d1 != d2:
            mudancas.append({"campo": nome, "de": d1, "para": d2})

    for nome, caminhos in alias.items():
        v1, v2 = _primeiro(m1, caminhos), _primeiro(m2, caminhos)
        if (v1 is not None or v2 is not None) and v1 != v2:
            mudancas.append({"campo": nome, "de": v1, "para": v2})

    # Multi-cargo: vagas e salario sao POR CARGO, e uma retificacao pode mexer em
    # um cargo so — o campo agregado nao mostra isso.
    pc1, pc2 = _por_cargo_estrutural(m1), _por_cargo_estrutural(m2)
    for sigla in sorted(set(pc1) | set(pc2)):
        for campo in ("Vagas (AC imediatas)", "Vagas totais", "Salário"):
            v1, v2 = pc1.get(sigla, {}).get(campo), pc2.get(sigla, {}).get(campo)
            if (v1 is not None or v2 is not None) and v1 != v2:
                mudancas.append({"campo": f"{campo} [{sigla}]", "de": v1, "para": v2})

    # Estrutura da prova por cargo: discursiva, tipo dela e titulos.
    ep1, ep2 = _por_cargo_prova(m1), _por_cargo_prova(m2)
    for sigla in sorted(set(ep1) | set(ep2)):
        for campo in ("Tem discursiva?", "Tipo da discursiva", "Tem prova de títulos?"):
            v1, v2 = ep1.get(sigla, {}).get(campo), ep2.get(sigla, {}).get(campo)
            if (v1 is not None or v2 is not None) and v1 != v2:
                mudancas.append({"campo": f"{campo} [{sigla}]", "de": v1, "para": v2})

    # Previsto de base composta ESTIMA o total de questoes e a discursiva pelas
    # referencias (`estrutura_prova.estimada`). Divergir do edital nao e' "mudanca":
    # e' estimativa que nao se confirmou — e o relatorio tem de dizer isso.
    if _get(m1, "estrutura_prova", "estimada"):
        for m in mudancas:
            if m["campo"] in CAMPOS_ESTIMADOS:
                m["estimativa"] = True
    return mudancas


CAMPOS_ESTIMADOS = ("Total de questões", "Tem discursiva?")
# Chave de `datas_previstas` -> chave de `datas_chave` (schema da Etapa 2). O previsto
# da ANPD, primeiro concurso inaugural, gravou `edital` e
# `prova_objetiva_e_discursivas`; chave igual a do schema casa sem precisar de alias.
ALIAS_DATAS = {"edital": "publicacao_edital", "prova": "prova_data",
               "prova_objetiva": "prova_data",
               "prova_objetiva_e_discursivas": "prova_data",
               "resultado": "resultado_final"}
ROTULO_DATAS = {"publicacao_edital": "publicação do edital",
                "inscricoes_inicio": "início das inscrições",
                "inscricoes_fim": "fim das inscrições", "prova_data": "prova",
                "resultado_final": "resultado final"}


def _data(v):
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        try:
            return date.fromisoformat(v)
        except ValueError:
            return None
    return None


def estimativas(m1: dict, m2: dict) -> list[dict]:
    """O que a V1 ESTIMOU, conferido contra o edital: confirmou, nao confirmou, ou o
    edital parseado nao traz o dado (`confirmada: None` — nao se afirma nada).

    O diff estrutural so' mostra o que divergiu; estimativa que ACERTOU tambem e'
    informacao (diz o quanto a base composta era boa) e nao aparecia em lugar nenhum.
    """
    out = []
    ep1 = m1.get("estrutura_prova") if isinstance(m1.get("estrutura_prova"), dict) else {}
    if ep1.get("estimada"):
        pares = [("Total de questões",
                  _get(m1, "estrutura_prova", "objetiva", "total_questoes"),
                  _get(m2, "estrutura_prova", "objetiva", "total_questoes")),
                 ("Tem discursiva?",
                  _presente_de(_get(m1, "estrutura_prova", "discursiva")),
                  _presente_de(_get(m2, "estrutura_prova", "discursiva")))]
        for campo, previsto, oficial in pares:
            if previsto is None:
                continue
            item = {"campo": campo, "previsto": previsto, "oficial": oficial,
                    "confirmada": None if oficial is None else previsto == oficial}
            if ep1.get("base_da_estimativa"):
                item["base"] = ep1["base_da_estimativa"]
            out.append(item)

    dp = m1.get("datas_previstas")
    dc = m2.get("datas_chave") if isinstance(m2.get("datas_chave"), dict) else {}
    for chave, previsto in (dp.items() if isinstance(dp, dict) else []):
        d1 = _data(previsto)
        if d1 is None:
            continue
        alvo = ALIAS_DATAS.get(chave, chave)
        d2 = _data(dc.get(alvo))
        item = {"campo": f"Data: {ROTULO_DATAS.get(alvo, chave)}", "previsto": previsto,
                "oficial": dc.get(alvo) if d2 else None,
                "confirmada": None if d2 is None else d1 == d2}
        if d2 is not None:
            item["diferenca_dias"] = (d2 - d1).days
        out.append(item)
    return out


def diff(v1: dict[str, list[str]], v2: dict[str, list[str]]) -> dict:
    # Achatar em (materia, topico, normalizado)
    def achatar(d):
        out = []
        for materia, topicos in d.items():
            for t in topicos:
                out.append({"materia": materia, "topico": t, "norm": normalizar(t)})
        return out

    flat1 = achatar(v1)
    flat2 = achatar(v2)
    norm1 = {x["norm"] for x in flat1}
    norm2 = {x["norm"] for x in flat2}

    mantidos, removidos, novos, alterados = [], [], [], []
    usados_v2 = set()

    # Mantidos: norm identico nos dois
    for x in flat1:
        if x["norm"] in norm2:
            mantidos.append(x)
            usados_v2.add(x["norm"])

    # Para os que nao casaram exato, tentar similaridade
    restantes_v1 = [x for x in flat1 if x["norm"] not in norm2]
    restantes_v2 = [x for x in flat2 if x["norm"] not in norm1]

    for x in restantes_v1:
        melhor, melhor_score, melhor_eh = None, 0.0, False
        for y in restantes_v2:
            if y["norm"] in usados_v2:
                continue
            eh, score = sao_o_mesmo_tema(x["norm"], y["norm"], LIMIAR_SIMILAR)
            if eh and score > melhor_score:
                melhor, melhor_score, melhor_eh = y, score, True
        if melhor and melhor_eh:
            alterados.append({"de": x, "para": melhor, "score": round(melhor_score, 2)})
            usados_v2.add(melhor["norm"])
        else:
            removidos.append(x)

    for y in restantes_v2:
        if y["norm"] not in usados_v2:
            novos.append(y)

    return {
        "mantidos": mantidos,
        "removidos": removidos,
        "novos": novos,
        "alterados": alterados,
        "resumo": {
            "n_mantidos": len(mantidos),
            "n_removidos": len(removidos),
            "n_novos": len(novos),
            "n_alterados": len(alterados),
        },
    }


def eh_previsto(meta: dict) -> bool:
    return str(meta.get("modo", "")).lower() == "previsto"


def resolver_mapa_cargos(pc1: dict, pc2: dict, previsto: bool,
                         informado: list[str] | None = None) -> dict:
    """De qual cargo da V1 sai a comparacao de cada cargo da V2 que nao tem o mesmo nome.

    Devolve {"mapa": {cargo_v1: [cargos_v2]}, "origem": ..., "erros": [...]}.

    - `informado` (`--mapa-cargos V1=V2[,V2b]`, `V1=*` para todos): manda sempre.
    - automatico, e so' num caso: V1 PREVISTA, com UM cargo, que nao existe na V2.
      E' o cargo provisorio do concurso inaugural. Com dois ou mais cargos previstos
      sem par, adivinhar quem virou quem e' juizo — fica com `--mapa-cargos`.
    """
    mapa: dict[str, list[str]] = {}
    erros = []
    for item in informado or []:
        c1, sep, resto = item.partition("=")
        c1 = c1.strip()
        alvos = [x.strip() for x in resto.split(",") if x.strip()]
        if not sep or not c1 or not alvos:
            erros.append(f"--mapa-cargos '{item}': use V1=V2[,V2b] ou V1=*")
            continue
        if c1 not in pc1:
            erros.append(f"--mapa-cargos: cargo '{c1}' nao existe na V1 "
                         f"(existem: {', '.join(sorted(pc1))})")
            continue
        if alvos == ["*"]:
            alvos = sorted(pc2)
        faltam = [a for a in alvos if a not in pc2]
        if faltam:
            erros.append(f"--mapa-cargos: {', '.join(faltam)} nao existe(m) na V2 "
                         f"(existem: {', '.join(sorted(pc2))})")
            continue
        for a in alvos:
            dono = next((k for k, v in mapa.items() if a in v and k != c1), None)
            if dono:
                erros.append(f"--mapa-cargos: '{a}' da V2 recebeu dois cargos da V1 "
                             f"('{dono}' e '{c1}')")
            elif a not in mapa.setdefault(c1, []):
                mapa[c1].append(a)
    if erros:
        return {"mapa": {}, "origem": None, "erros": erros}
    if mapa:
        return {"mapa": mapa, "origem": "informado", "erros": []}
    sem_par = [c for c in pc1 if c not in pc2]
    if previsto and len(pc1) == 1 and sem_par and any(pc1.values()) and any(pc2.values()):
        return {"mapa": {sem_par[0]: sorted(pc2)}, "origem": "automatico", "erros": []}
    return {"mapa": {}, "origem": None, "erros": []}


def diff_por_cargo(pc1: dict, pc2: dict, cargo_filtro: str | None = None,
                   mapa: dict[str, list[str]] | None = None) -> dict:
    """Roda o diff uma vez por cargo (item 8) e consolida.

    Cargo que existe num lado e não no outro é reportado — retificação que cria ou
    extingue cargo é justamente o tipo de mudança que não pode passar batida.

    `mapa` ({cargo_v1: [cargos_v2]}, de `resolver_mapa_cargos`) diz de qual cargo da
    V1 sai a comparacao quando o nome mudou. O cargo mapeado nao e' "removido" nem os
    destinos sao "novos"; cada destino leva `comparado_com`. Com um cargo da V1
    apontando para VARIOS da V2, os numeros por cargo sao ALTERNATIVOS (um por
    escolha de cargo) e a soma em `resumo` conta cada topico previsto uma vez por
    destino — `resumo["cargos_alternativos"]` avisa quantos sao.
    """
    mapa = mapa or {}
    origem_de = {c2: c1 for c1, c2s in mapa.items() for c2 in c2s}
    cargos = sorted((set(pc1) - set(mapa)) | set(pc2))
    if cargo_filtro:
        cargos = [c for c in cargos if c == cargo_filtro]
    por_cargo, totais = {}, {"n_mantidos": 0, "n_removidos": 0, "n_novos": 0,
                             "n_alterados": 0}
    for c in cargos:
        origem = origem_de.get(c, c)
        r = diff(pc1.get(origem, {}), pc2.get(c, {}))
        r["so_na_v1"] = c not in pc2
        r["so_na_v2"] = origem not in pc1
        if origem != c:
            r["comparado_com"] = origem
        por_cargo[c] = r
        for k in ("n_mantidos", "n_removidos", "n_novos", "n_alterados"):
            totais[k] += r["resumo"][k]
    alternativos = max((len(v) for v in mapa.values()), default=0)
    if alternativos > 1:
        totais["cargos_alternativos"] = alternativos
    return {
        "por_cargo": por_cargo,
        "cargos_removidos": sorted(set(pc1) - set(pc2) - set(mapa)),
        "cargos_novos": sorted(set(pc2) - set(pc1) - set(origem_de)),
        "resumo": totais,
    }


SEM_CONFIANCA = "sem_confianca"
MINIMO_PARA_MOVIDO = 2


def diff_previsto(mats1: list[dict], mats2: list[dict],
                  mapa: dict[str, list[str]] | None = None,
                  equivalencias: dict[str, list[str]] | None = None) -> dict:
    """O PREVISTO conferido contra o edital, MATERIA A MATERIA.

    O diff por cargo responde "o que muda para quem escolher o cargo X". Falta a
    pergunta que se faz no dia do edital: **o que eu previ se confirmou?** Para cada
    materia prevista: casou com alguma materia do edital (por `materia_id`, por
    equivalencia declarada ou por nome identico — nunca por semelhanca, que e' juizo)?
    Em quais cargos? Dos topicos, quantos ficaram, mudaram de redacao, foram parar em
    OUTRA materia (`movidos` — nao e' para parar de estudar) ou nao apareceram?

    Cada topico previsto e' contado UMA vez, no melhor desfecho entre os cargos.
    `mats*` vem de `carregar_materias`; `mapa`, de `resolver_mapa_cargos`.
    """
    mapa, equivalencias = mapa or {}, equivalencias or {}
    cargos_v2 = {c for e in mats2 for c in e["cargos"]}

    def canon(mid: str) -> str:
        for c, outros in equivalencias.items():
            if mid == c or mid in outros:
                return c
        return mid

    idx2 = [{"e": e, "norms": [normalizar(t) for t in e["topicos"]],
             "canon": canon(e["materia_id"]), "nome_norm": normalizar(e["nome"])}
            for e in mats2]
    usadas: set[int] = set()
    materias, pares_v1 = [], []

    for e1 in mats1:
        alvo = sorted({d for c in e1["cargos"]
                       for d in (mapa.get(c) or ([c] if c in cargos_v2 else []))})
        elegiveis = [i for i, x in enumerate(idx2) if set(x["e"]["cargos"]) & set(alvo)]
        c1, n1 = canon(e1["materia_id"]), normalizar(e1["nome"])
        casadas: dict[int, str] = {}
        for i in elegiveis:
            x = idx2[i]
            if x["e"]["materia_id"] == e1["materia_id"]:
                casadas[i] = "materia_id"
            elif x["canon"] == c1:
                casadas[i] = "equivalencia"
            elif x["nome_norm"] == n1:
                casadas[i] = "nome"
        usadas.update(casadas)

        r = diff({"_": e1["topicos"]}, {str(i): idx2[i]["e"]["topicos"] for i in casadas})

        def cargos_de(norm: str) -> list[str]:
            return sorted({c for i in casadas if norm in idx2[i]["norms"]
                           for c in idx2[i]["e"]["cargos"] if c in alvo})

        mantidos = [{"topico": x["topico"], "cargos": cargos_de(x["norm"])}
                    for x in r["mantidos"]]
        alterados = [{"de": x["de"]["topico"], "para": x["para"]["topico"],
                      "score": x["score"], "cargos": cargos_de(x["para"]["norm"])}
                     for x in r["alterados"]]
        novos, vistos = [], set()
        for x in r["novos"]:
            if x["norm"] not in vistos:
                vistos.add(x["norm"])
                novos.append({"topico": x["topico"], "cargos": cargos_de(x["norm"])})

        # Topico que saiu da materia mas esta' em OUTRA do edital nao e' "removido":
        # mandar parar de estudar o que so' mudou de lugar e' o pior erro deste relatorio.
        # So' para topico com pelo menos MINIMO_PARA_MOVIDO palavras proprias: fora da
        # materia nao ha' contexto, e "3.2.1 Conceito." (previsto, Direito
        # Administrativo) "reapareceu" em "3.1 Conceito." de Boas Praticas de
        # Fabricacao no ensaio com o edital da ANVISA.
        outros = [i for i in elegiveis if i not in casadas]
        movidos, nao_confirmados = [], []
        for x in r["removidos"]:
            melhor = (None, 0.0, None)
            rastreavel = len(tokens_de_conteudo([x["topico"]])) >= MINIMO_PARA_MOVIDO
            for i in outros if rastreavel else []:
                for norm, texto in zip(idx2[i]["norms"], idx2[i]["e"]["topicos"]):
                    if norm == x["norm"]:
                        eh, score = True, 1.0
                    else:
                        eh, score = sao_o_mesmo_tema(x["norm"], norm, LIMIAR_SIMILAR)
                    if eh and score > melhor[1]:
                        melhor = (i, score, texto)
            if melhor[0] is None:
                nao_confirmados.append(x["topico"])
            else:
                dest = idx2[melhor[0]]["e"]
                movidos.append({"topico": x["topico"], "para_materia": dest["nome"],
                                "para_topico": melhor[2], "score": round(melhor[1], 2),
                                "cargos": sorted(c for c in dest["cargos"] if c in alvo)})

        cargos = sorted({c for i in casadas for c in idx2[i]["e"]["cargos"] if c in alvo})
        materias.append({
            "materia": e1["nome"], "materia_id": e1["materia_id"],
            "confianca": e1.get("confianca"), "cargos_previstos": e1["cargos"],
            "confirmada": bool(casadas),
            "casou_com": [{"nome": idx2[i]["e"]["nome"],
                           "materia_id": idx2[i]["e"]["materia_id"], "via": via,
                           "cargos": idx2[i]["e"]["cargos"]} for i, via in casadas.items()],
            "cargos": cargos, "em_todos_os_cargos": bool(alvo) and cargos == alvo,
            "mantidos": mantidos, "alterados": alterados, "movidos": movidos,
            "nao_confirmados": nao_confirmados, "novos": novos,
            "resumo": {"n_topicos": len(e1["topicos"]), "n_mantidos": len(mantidos),
                       "n_alterados": len(alterados), "n_movidos": len(movidos),
                       "n_nao_confirmados": len(nao_confirmados), "n_novos": len(novos)},
        })
        pares_v1.append((e1, elegiveis))

    materias_novas = [{"nome": x["e"]["nome"], "materia_id": x["e"]["materia_id"],
                       "tipo": x["e"].get("tipo"), "cargos": x["e"]["cargos"],
                       "n_topicos": len(x["e"]["topicos"])}
                      for i, x in enumerate(idx2) if i not in usadas]

    # Pares suspeitos: materia prevista x materia do edital que NAO casou com nenhuma
    # prevista. Quem decide e' quem le; a resposta volta em `--equivalencias`.
    candidatas = []
    tok2 = {i: (set(tokens_significativos(x["e"]["nome"])), tokens_de_conteudo(x["e"]["topicos"]))
            for i, x in enumerate(idx2) if i not in usadas}
    for e1, elegiveis in pares_v1:
        nome1 = set(tokens_significativos(e1["nome"]))
        cont1 = tokens_de_conteudo(e1["topicos"])
        for i in elegiveis:
            if i in usadas:
                continue
            nota = par_suspeito(nome1, cont1, *tok2[i])
            if nota:
                candidatas.append({"a": e1["materia_id"], "b": idx2[i]["e"]["materia_id"],
                                   "nomes": [e1["nome"], idx2[i]["e"]["nome"]],
                                   "cargos": idx2[i]["e"]["cargos"], **nota})
    candidatas.sort(key=lambda p: -max(p["nome"], p["conteudo"]))

    por_confianca: dict[str, dict] = {}
    for m in materias:
        g = por_confianca.setdefault(m["confianca"] or SEM_CONFIANCA, {
            "materias": 0, "confirmadas": 0, "n_topicos": 0, "n_mantidos": 0,
            "n_alterados": 0, "n_movidos": 0, "n_nao_confirmados": 0})
        g["materias"] += 1
        g["confirmadas"] += m["confirmada"]
        for k in ("n_topicos", "n_mantidos", "n_alterados", "n_movidos", "n_nao_confirmados"):
            g[k] += m["resumo"][k]
    total = {k: sum(g[k] for g in por_confianca.values())
             for k in ("materias", "confirmadas", "n_topicos", "n_mantidos", "n_alterados",
                       "n_movidos", "n_nao_confirmados")}
    return {"materias": materias, "materias_novas": materias_novas,
            "candidatas_a_equivalencia": candidatas,
            "resumo": {"por_confianca": por_confianca, **total,
                       "n_materias_novas": len(materias_novas)}}


def carregar_equivalencias(arquivo: Path | None, v1: Path) -> dict:
    """{"mapa": {...}, "arquivo": str | None, "origem": ..., "aviso": str | None}.

    Sem `--equivalencias`, e com a V1 dada como PASTA do concurso, usa o
    `01-EDITAL/equivalencias.json` que a base composta deixou la' — o juizo ja' feito
    ao compor a base ("Informatica" = "Tecnologia da Informacao") vale tambem na hora
    de conferir o previsto. So' quando ha' exatamente um; e o resultado diz qual usou.
    """
    origem = "informado"
    if arquivo is None:
        achados = sorted(v1.glob("*/01-EDITAL/equivalencias.json")) if v1.is_dir() else []
        if len(achados) > 1:
            return {"mapa": {}, "arquivo": None, "origem": None,
                    "aviso": "mais de um equivalencias.json na pasta da V1; "
                             "escolha um com --equivalencias"}
        if not achados:
            return {"mapa": {}, "arquivo": None, "origem": None, "aviso": None}
        arquivo, origem = achados[0], "automatico"
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.stderr.write(f"ERRO: nao consegui ler as equivalencias em {arquivo}: {e}\n")
        sys.exit(3)
    if not isinstance(dados, dict) or not all(
            isinstance(v, list) and all(isinstance(x, str) for x in v) for v in dados.values()):
        sys.stderr.write(f"ERRO: {arquivo} nao e' {{\"<id canonico>\": [\"<id>\", ...]}}\n")
        sys.exit(3)
    return {"mapa": dados, "arquivo": str(arquivo), "origem": origem, "aviso": None}


def titulo_do_caso(meta1: dict, meta2: dict) -> str:
    """CASO A (previsto -> oficial) ou CASO B (oficial -> retificado).

    O cabeçalho era fixo em "Previsto (V1) vs Oficial (V2)", inclusive numa
    retificação — o B.5 manda ajustar e ninguém ajustava.
    """
    if eh_previsto(meta1):
        return "Reconciliacao: Previsto (V1) vs Oficial (V2)"
    return "Reconciliacao: Oficial vigente vs Retificado"


ROTULO_CONFIANCA = {"certo": "Certas", "provavel": "Prováveis",
                    "especulativo": "Especulativas", SEM_CONFIANCA: "Previstas"}


def comparar(v1: Path, v2: Path, cargo: str | None = None,
             mapa_cargos: list[str] | None = None,
             equivalencias: Path | None = None) -> dict:
    """O diff inteiro, como o `--json` o devolve. `{"erros": [...]}` se o mapa de
    cargos informado nao fecha com os metas."""
    meta1, meta2 = carregar_meta_completo(v1), carregar_meta_completo(v2)
    pc1, pc2 = carregar_por_cargo(v1), carregar_por_cargo(v2)
    previsto = eh_previsto(meta1)
    mc = resolver_mapa_cargos(pc1, pc2, previsto, mapa_cargos)
    if mc["erros"]:
        return {"erros": mc["erros"]}

    resultado = diff_por_cargo(pc1, pc2, cargo, mc["mapa"])
    resultado["mapa_cargos"] = {"mapa": mc["mapa"], "origem": mc["origem"]}
    resultado["estrutural"] = diff_estrutural(meta1, meta2)  # item 16
    resultado["previsto"] = None
    if previsto:
        mats1, mats2, mapa = carregar_materias(v1), carregar_materias(v2), mc["mapa"]
        if cargo:
            origem = next((c1 for c1, c2s in mapa.items() if cargo in c2s), cargo)
            mats1 = [dict(e, cargos=[origem]) for e in mats1 if origem in e["cargos"]]
            mats2 = [dict(e, cargos=[cargo]) for e in mats2 if cargo in e["cargos"]]
            mapa = {origem: [cargo]} if origem != cargo else {}
        eq = carregar_equivalencias(equivalencias, v1)
        pv = diff_previsto(mats1, mats2, mapa, eq["mapa"])
        pv["equivalencias"] = {"arquivo": eq["arquivo"], "origem": eq["origem"],
                               "n_grupos": len(eq["mapa"]), "aviso": eq["aviso"]}
        pv["estimativas"] = estimativas(meta1, meta2)
        resultado["previsto"] = pv
    return resultado


def _cargos_txt(cargos: list[str], todos: bool) -> str:
    return "todos os cargos" if todos else ", ".join(cargos)


def imprimir_previsto(pv: dict) -> None:
    r = pv["resumo"]
    print("--- 📋 O PREVISTO, MATERIA A MATERIA ---")
    eq = pv["equivalencias"]
    if eq["arquivo"]:
        print(f"Equivalencias: {eq['arquivo']} ({eq['n_grupos']} grupo(s); {eq['origem']})")
    if eq["aviso"]:
        print(f"⚠️  {eq['aviso']}")
    print(" · ".join(
        f"{ROTULO_CONFIANCA.get(k, k)}: {g['confirmadas']} de {g['materias']} confirmadas"
        for k, g in r["por_confianca"].items()))
    print(f"Topicos previstos: {r['n_topicos']} -> 🟢 {r['n_mantidos']} mantidos · "
          f"🔀 {r['n_alterados']} alterados · ↪ {r['n_movidos']} em outra materia · "
          f"🔴 {r['n_nao_confirmados']} nao confirmados\n")
    for m in pv["materias"]:
        rm = m["resumo"]
        selo = f"[{m['confianca']}] " if m["confianca"] else ""
        if m["confirmada"]:
            print(f"  ✅ {selo}{m['materia']} — {_cargos_txt(m['cargos'], m['em_todos_os_cargos'])}"
                  f"  🟢{rm['n_mantidos']} 🔀{rm['n_alterados']} ↪{rm['n_movidos']} "
                  f"🔴{rm['n_nao_confirmados']} 🆕{rm['n_novos']}")
            for c in m["casou_com"]:
                if c["via"] != "materia_id":
                    print(f"       casou com '{c['nome']}' ({c['via']})")
        else:
            print(f"  ❌ {selo}{m['materia']} — NAO esta' no edital"
                  f"  ({rm['n_topicos']} topico(s): ↪{rm['n_movidos']} 🔴{rm['n_nao_confirmados']})")
        for x in m["alterados"]:
            print(f"       🔀 '{x['de']}' -> '{x['para']}' ({x['score']})")
        for x in m["movidos"]:
            print(f"       ↪ '{x['topico']}' -> [{x['para_materia']}] '{x['para_topico']}'")
        for t in m["nao_confirmados"]:
            print(f"       🔴 {t}")
    print(f"\n🆕 Materias do edital que NAO estavam previstas: {r['n_materias_novas']}")
    for m in pv["materias_novas"]:
        print(f"  [{', '.join(m['cargos'])}] {m['nome']} ({m['n_topicos']} topico(s))")
    if pv["candidatas_a_equivalencia"]:
        print("\n❓ Pares suspeitos de ser a mesma materia (decida e passe em --equivalencias):")
        for c in pv["candidatas_a_equivalencia"]:
            print(f"  {c['a']} ~ {c['b']}  ('{c['nomes'][0]}' ~ '{c['nomes'][1]}'; "
                  f"{c['motivo']}: nome {c['nome']}, conteudo {c['conteudo']})")
    if pv["estimativas"]:
        print("\n🎯 Estimativas do previsto")
        sem_par = [e["campo"] for e in pv["estimativas"] if e["confirmada"] is None]
        for e in pv["estimativas"]:
            if e["confirmada"] is None:
                continue
            dias = e.get("diferenca_dias")
            extra = f" ({dias:+d} dias)" if dias else ""
            print(f"  {'✅' if e['confirmada'] else '❌'} {e['campo']}: "
                  f"previsto {e['previsto']}, oficial {e['oficial']}{extra}")
        if sem_par:
            print(f"  ❔ sem par no edital parseado (nada se afirma): {'; '.join(sem_par)}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Diff de conteudo programatico V1 vs V2")
    parser.add_argument("--v1", type=Path, required=True, help="meta da versao prevista")
    parser.add_argument("--v2", type=Path, required=True, help="meta da versao oficial")
    parser.add_argument("--cargo", default=None,
                        help="restringe o diff a um cargo (default: todos)")
    parser.add_argument("--mapa-cargos", action="append", default=[],
                        metavar="V1=V2[,V2b]",
                        help="cargo que mudou de nome: compara o cargo V1 com o(s) da V2 "
                             "(repetivel; V1=* para todos). Sem isto, UM cargo previsto "
                             "sem par e' comparado com todos, e o resultado avisa")
    parser.add_argument("--equivalencias", type=Path,
                        help='{"<materia_id canonico>": ["<materia_id>", ...]} — materias '
                             "de nome diferente que sao a mesma (so' com V1 prevista). "
                             "Padrao: o 01-EDITAL/equivalencias.json da pasta da V1")
    parser.add_argument("--json", action="store_true", help="Saida em JSON")
    args = parser.parse_args()

    resultado = comparar(args.v1, args.v2, args.cargo, args.mapa_cargos, args.equivalencias)
    if "erros" in resultado:
        for e in resultado["erros"]:
            sys.stderr.write(f"ERRO: {e}\n")
        sys.exit(2)

    if args.json:
        print(json.dumps(resultado, indent=2, ensure_ascii=False))
        return

    meta1 = carregar_meta_completo(args.v1)
    meta2 = carregar_meta_completo(args.v2)
    r = resultado["resumo"]
    print(f"=== {titulo_do_caso(meta1, meta2)} ===\n")
    for c1, c2s in resultado["mapa_cargos"]["mapa"].items():
        como = ("automatico: unico cargo previsto, sem par na V2"
                if resultado["mapa_cargos"]["origem"] == "automatico" else "--mapa-cargos")
        print(f"⚠️  Cargo '{c1}' da V1 comparado com: {', '.join(c2s)} ({como})")
    if r.get("cargos_alternativos"):
        # Somar aqui contaria cada topico previsto uma vez por cargo de destino.
        print(f"    Os numeros POR CARGO sao alternativos ({r['cargos_alternativos']} "
              "cargos, um por escolha): nao se somam.\n")
    else:
        if resultado["mapa_cargos"]["mapa"]:
            print()
        print(f"🟢 Mantidos:  {r['n_mantidos']}")
        print(f"🔴 Removidos: {r['n_removidos']}")
        print(f"🆕 Novos:     {r['n_novos']}")
        print(f"🔀 Alterados: {r['n_alterados']}\n")

    if resultado["previsto"]:
        imprimir_previsto(resultado["previsto"])

    if resultado["estrutural"]:
        print("--- 🏗️  MUDANCAS ESTRUTURAIS ---")
        for e in resultado["estrutural"]:
            nota = "  (era estimativa do previsto)" if e.get("estimativa") else ""
            print(f"  {e['campo']}: {e['de']} -> {e['para']}{nota}")
        print()
    for c in resultado["cargos_removidos"]:
        print(f"⚠️  CARGO REMOVIDO na nova versao: {c}")
    for c in resultado["cargos_novos"]:
        print(f"⚠️  CARGO NOVO na nova versao: {c}")
    if resultado["cargos_removidos"] or resultado["cargos_novos"]:
        print()

    for cargo, res in resultado["por_cargo"].items():
        rc = res["resumo"]
        if not (rc["n_removidos"] or rc["n_novos"] or rc["n_alterados"]):
            print(f"### {cargo}: sem mudancas ({rc['n_mantidos']} topicos mantidos)\n")
            continue
        de = f"  (comparado com '{res['comparado_com']}' da V1)" if res.get("comparado_com") else ""
        print(f"### {cargo}  "
              f"🟢{rc['n_mantidos']} 🔴{rc['n_removidos']} "
              f"🆕{rc['n_novos']} 🔀{rc['n_alterados']}{de}")
        if res["removidos"]:
            print("--- 🔴 REMOVIDOS (parar de estudar) ---")
            for x in res["removidos"]:
                print(f"  [{x['materia']}] {x['topico']}")
        if res["novos"]:
            print("--- 🆕 NOVOS (comecar a estudar) ---")
            for x in res["novos"]:
                print(f"  [{x['materia']}] {x['topico']}")
        if res["alterados"]:
            print("--- 🔀 ALTERADOS (revisar) ---")
            for x in res["alterados"]:
                print(f"  [{x['de']['materia']}] '{x['de']['topico']}'")
                print(f"     -> '{x['para']['topico']}' (similaridade {x['score']})")
        print()


if __name__ == "__main__":
    main()

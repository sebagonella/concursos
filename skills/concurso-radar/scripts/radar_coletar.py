#!/usr/bin/env python3
"""radar_coletar.py — metade determinística do radar: consulta as fontes e diz o que é novo.

Sem IA. Lê `{CONCURSO}/_COMUM/09-RADAR/radar.json`, consulta cada fonte, normaliza os
itens, descarta o que já foi visto e imprime UM JSON:

    {concurso, coletado_em, novos: [{id, fonte, origem, titulo, url, publicado_em,
     resumo_fonte}], fontes_ok, fontes_com_erro, ja_vistos, filtrados, adiados}

Sem item novo, o job para aqui: a IA não é chamada e o custo é zero.

Uso:
    radar_coletar.py --concurso-dir <pasta>              # coleta e guarda os pendentes
    radar_coletar.py --concurso-dir <pasta> --dry-run    # coleta e NÃO grava nada
    radar_coletar.py --concurso-dir <pasta> --pendentes  # o lote pendente, sem rede
    radar_coletar.py --concurso-dir <pasta> --confirmar <lote.json>   # marca como visto

O estado tem duas listas, e a diferença entre elas é o que impede notícia perdida:
**pendente** é o que foi coletado e ainda não foi gravado; **visto** só depois que o
gravador confirma (ou do `--confirmar`). Job que morre no meio deixa o item pendente, e
ele volta no lote seguinte mesmo que já tenha saído do feed.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import radar_fontes                                         # noqa: E402
from radar_comum import (                                   # noqa: E402
    ErroRadar, agora, carregar_config, carregar_estado, casa_algum, data_local_de, eh_http,
    id_de_url, ids_na_linha_do_tempo, ordem_do_lote, recusar_se_substituido, salvar_estado,
    truncar, url_limpa,
)

CAMPOS_DO_ITEM = ("id", "fonte", "origem", "titulo", "url", "publicado_em", "resumo_fonte")


def _item_publico(item: dict) -> dict:
    return {k: item.get(k) for k in CAMPOS_DO_ITEM}


def _lote(pendentes: dict, maximo: int) -> tuple[list[dict], int]:
    """Os `maximo` mais antigos. O resto fica pendente para a próxima execução: lote
    que estoura o orçamento da IA aborta antes de gravar, não confirma nada e volta
    igual no dia seguinte — um defeito que se repete sozinho."""
    ordenados = sorted(pendentes.values(), key=ordem_do_lote)
    return [_item_publico(i) for i in ordenados[:maximo]], max(0, len(ordenados) - maximo)


def _dir_do_concurso(caminho) -> Path:
    d = Path(caminho).expanduser()
    if not d.is_dir():
        raise ErroRadar("concurso_inexistente", f"pasta do concurso não existe: {d}")
    return d.resolve()


def coletar(concurso_dir, *, baixar_fn=radar_fontes.baixar, quando: datetime | None = None,
            dry_run: bool = False) -> dict:
    concurso_dir = _dir_do_concurso(concurso_dir)
    cfg = carregar_config(concurso_dir)
    recusar_se_substituido(concurso_dir)
    estado = carregar_estado(concurso_dir, cfg["concurso"])
    carimbo = (quando or agora()).isoformat()
    desde = date.fromisoformat(cfg["desde"]) if cfg["desde"] else None

    vistos = set(estado["vistos"]) | ids_na_linha_do_tempo(concurso_dir)
    pendentes = {k: v for k, v in estado["pendentes"].items() if k not in vistos}
    filtrados = {"fora_dos_termos": 0, "excluidos": 0, "antes_de_desde": 0,
                 "duplicados": 0, "sem_endereco_http": 0}
    ja_vistos = 0
    fontes_ok: list[str] = []
    fontes_com_erro: list[dict] = []
    desta_execucao: set[str] = set()

    for fonte in cfg["fontes"]:
        fid = fonte["id"]
        reg = estado["fontes"].setdefault(fid, {})
        codigo = detalhe = None
        brutos: list[dict] = []
        retrato = None
        try:
            brutos, retrato = radar_fontes.coletar_fonte(fonte, baixar_fn, reg.get("retrato"))
        except radar_fontes.ErroFonte as e:
            codigo, detalhe = e.codigo, e.detalhe
        except Exception as e:      # noqa: BLE001 - defeito num leitor não derruba as outras fontes
            codigo, detalhe = "erro_interno", f"{type(e).__name__}: {e}"

        if codigo:
            reg["erros_seguidos"] = int(reg.get("erros_seguidos") or 0) + 1
            reg["ultimo_erro"] = {"quando": carimbo, "erro": codigo, "detalhe": detalhe}
            # no JSON, não só no stderr: é o que o job e o agente leem
            fontes_com_erro.append({"fonte": fid, "tipo": fonte["tipo"], "erro": codigo,
                                    "detalhe": detalhe,
                                    "erros_seguidos": reg["erros_seguidos"]})
            continue

        reg["ultimo_ok"] = carimbo
        reg["erros_seguidos"] = 0
        if retrato is not None:
            reg["retrato"] = retrato
        fontes_ok.append(fid)

        for bruto in brutos:
            titulo = truncar(bruto.get("titulo") or "", 300)
            resumo = bruto.get("resumo") or ""
            url = url_limpa(bruto.get("url") or "")
            if not eh_http(url):            # `javascript:` num feed não vira link de nota
                filtrados["sem_endereco_http"] += 1
                continue
            if fonte["filtrar_termos"] and not casa_algum(cfg["termos"], titulo, resumo):
                filtrados["fora_dos_termos"] += 1
                continue
            if fonte["exigir_tambem"] and not casa_algum(fonte["exigir_tambem"], titulo, resumo):
                filtrados["fora_dos_termos"] += 1
                continue
            if cfg["termos_excluir"] and casa_algum(cfg["termos_excluir"], titulo, resumo):
                filtrados["excluidos"] += 1
                continue
            publicado = bruto.get("publicado_em")
            dia = data_local_de(publicado)
            if desde and dia and dia < desde:
                filtrados["antes_de_desde"] += 1
                continue
            iid = bruto.get("id") or id_de_url(url)
            if iid in vistos:
                ja_vistos += 1
                continue
            if iid in desta_execucao:       # a mesma matéria em dois feeds
                filtrados["duplicados"] += 1
                continue
            desta_execucao.add(iid)
            # pendente antigo não é reescrito: no PNCP, o texto "mudou de X para Y" foi
            # calculado contra o retrato da coleta em que a mudança apareceu
            pendentes.setdefault(iid, {
                "id": iid, "fonte": fid, "origem": fonte["origem"], "titulo": titulo,
                "url": url, "publicado_em": publicado, "resumo_fonte": truncar(resumo),
                "coletado_em": carimbo,
            })

    novos, adiados = _lote(pendentes, cfg["max_por_execucao"])
    if not dry_run:
        estado["pendentes"] = pendentes
        estado["ultima_execucao"] = carimbo
        salvar_estado(concurso_dir, estado)

    return {"concurso": cfg["concurso"], "coletado_em": carimbo, "dry_run": dry_run,
            "novos": novos, "adiados": adiados, "fontes_ok": fontes_ok,
            "fontes_com_erro": fontes_com_erro, "ja_vistos": ja_vistos,
            "filtrados": filtrados}


def pendentes_do_estado(concurso_dir) -> dict:
    """O lote que está esperando classificação, lido do estado — sem tocar a rede. É o
    que o agente headless lê: a coleta já foi feita pelo job antes de chamá-lo."""
    concurso_dir = _dir_do_concurso(concurso_dir)
    cfg = carregar_config(concurso_dir)
    estado = carregar_estado(concurso_dir, cfg["concurso"])
    vistos = set(estado["vistos"]) | ids_na_linha_do_tempo(concurso_dir)
    pendentes = {k: v for k, v in estado["pendentes"].items() if k not in vistos}
    novos, adiados = _lote(pendentes, cfg["max_por_execucao"])
    erros = [{"fonte": fid, "erro": (reg.get("ultimo_erro") or {}).get("erro"),
              "detalhe": (reg.get("ultimo_erro") or {}).get("detalhe"),
              "erros_seguidos": reg.get("erros_seguidos")}
             for fid, reg in sorted(estado["fontes"].items()) if reg.get("erros_seguidos")]
    return {"concurso": cfg["concurso"], "coletado_em": estado.get("ultima_execucao"),
            "dry_run": False, "do_estado": True, "novos": novos, "adiados": adiados,
            "fontes_ok": sorted(f for f, r in estado["fontes"].items()
                                if not r.get("erros_seguidos")),
            "fontes_com_erro": erros, "ja_vistos": len(vistos), "filtrados": {}}


def marcar_vistos(estado: dict, itens: list[dict], destino_por_id: dict[str, str],
                  carimbo: str) -> int:
    """Passa itens de pendente para visto. Quem chama salva o estado."""
    n = 0
    for it in itens:
        iid = it["id"]
        pend = estado["pendentes"].pop(iid, None) or {}
        if iid in estado["vistos"]:
            continue
        estado["vistos"][iid] = {
            "visto_em": carimbo, "destino": destino_por_id.get(iid, "confirmado-manual"),
            "fonte": pend.get("fonte") or it.get("fonte"),
            "titulo": pend.get("titulo") or it.get("titulo"),
            "url": pend.get("url") or it.get("url"),
        }
        n += 1
    return n


def confirmar(concurso_dir, arquivo_lote, *, quando: datetime | None = None) -> dict:
    """Marca como vistos os itens de um lote SEM gravá-los (descarte manual). Aceita a
    saída do coletor (`novos`) ou um lote classificado (`itens`)."""
    concurso_dir = _dir_do_concurso(concurso_dir)
    cfg = carregar_config(concurso_dir)
    recusar_se_substituido(concurso_dir)
    try:
        lote = json.loads(Path(arquivo_lote).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErroRadar("lote_ilegivel", f"{arquivo_lote}: {e}") from e
    dono = lote.get("concurso") if isinstance(lote, dict) else None
    if dono != cfg["concurso"]:
        raise ErroRadar("lote_de_outro_concurso",
                        f"o lote é de {dono!r}, a pasta é {cfg['concurso']!r}")
    itens = lote.get("novos") if "novos" in lote else lote.get("itens")
    if not isinstance(itens, list) or any(not isinstance(i, dict) or not isinstance(i.get("id"), str)
                                          for i in itens):
        raise ErroRadar("lote_invalido", "o lote precisa de `novos` ou `itens`, cada um com `id`")
    estado = carregar_estado(concurso_dir, cfg["concurso"])
    antes = len(estado["vistos"])
    marcar_vistos(estado, itens, {}, (quando or agora()).isoformat())
    salvar_estado(concurso_dir, estado)
    confirmados = len(estado["vistos"]) - antes
    return {"concurso": cfg["concurso"], "confirmados": confirmados,
            "ja_estavam_vistos": len(itens) - confirmados,
            "pendentes_restantes": len(estado["pendentes"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Coletor determinístico da concurso-radar.")
    ap.add_argument("--concurso-dir", required=True, help="pasta do concurso no vault")
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument("--dry-run", action="store_true", help="coleta sem gravar o estado")
    modo.add_argument("--pendentes", action="store_true",
                      help="imprime o lote pendente do estado, sem consultar as fontes")
    modo.add_argument("--confirmar", metavar="LOTE.json",
                      help="marca os itens do lote como vistos, sem gravá-los")
    args = ap.parse_args(argv)
    try:
        if args.pendentes:
            saida = pendentes_do_estado(args.concurso_dir)
        elif args.confirmar:
            saida = confirmar(args.concurso_dir, args.confirmar)
        else:
            saida = coletar(args.concurso_dir, dry_run=args.dry_run)
    except ErroRadar as e:
        # erro no JSON também: quem consome a saída não lê o stderr
        print(json.dumps(e.como_json(), ensure_ascii=False, indent=2))
        print(f"ERRO: {e}", file=sys.stderr)
        for p in e.problemas:
            print(f"  - {p}", file=sys.stderr)
        return 2
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    for f in saida.get("fontes_com_erro", []):
        print(f"AVISO: fonte {f['fonte']} com erro: {f['erro']} — {f.get('detalhe') or ''}",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

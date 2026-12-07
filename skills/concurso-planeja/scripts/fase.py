#!/usr/bin/env python3
"""fase.py — em que fase do estudo cai um dia, pela data da prova.

As faixas são as do cronograma da concurso-prep (`assets/config.yml`, `cronograma.fases`),
lidas de lá e nunca copiadas: o horizonte total — do primeiro plano da pessoa até a prova —
escolhe a faixa (mais de 180 dias: Fundação, Aprofundamento, Reta Final e Preparação Final;
de 90 a 180: três fases; …) e a distribuição dela divide esse horizonte.

O começo é o do PRIMEIRO plano da pessoa, não o de hoje: a fase anda com o tempo, e quem
começou há 200 dias não volta à Fundação porque faltam 100.

Sem data de prova (concurso previsto), não há fase — e o plano diz isso, em vez de
inventar uma. Sem o `config.yml` ou sem PyYAML, também não: é um aviso, nunca um erro.

Nesta versão a fase INFORMA (cabeçalho do plano, JSON e painel); ela ainda não muda o
ciclo. A reta final que troca estudo novo por questões depende do banco de questões da
concurso-simula.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "concurso-prep" / "assets" / "config.yml"


def carregar_faixas(config: Path = CONFIG) -> tuple[list[dict], str]:
    """(faixas da maior para a menor, aviso). Cada faixa: {nome, threshold_dias, fases,
    distribuicao}."""
    try:
        import yaml  # opcional: sem ele, não há fase
    except ImportError:
        return [], "sem PyYAML: a fase do estudo não é calculada"
    try:
        dados = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as e:
        return [], f"config.yml da concurso-prep não pôde ser lido ({e}): sem fase"
    bruto = ((dados.get("cronograma") or {}).get("fases") or {})
    faixas = []
    for nome, f in bruto.items():
        try:
            fases = [str(x) for x in f["fases"]]
            dist = [float(x) for x in f["distribuicao"]]
            limite = int(f["threshold_dias"])
        except (KeyError, TypeError, ValueError):
            return [], f"config.yml: a faixa {nome} não tem fases, distribuicao e threshold_dias"
        if len(fases) != len(dist) or abs(sum(dist) - 1) > 0.01:
            return [], f"config.yml: a faixa {nome} não fecha (fases × distribuição)"
        faixas.append({"nome": str(nome), "threshold_dias": limite, "fases": fases,
                       "distribuicao": dist})
    return sorted(faixas, key=lambda f: -f["threshold_dias"]), ""


def data_da_prova(meta: dict) -> date | None:
    bruto = str((meta.get("datas_chave") or {}).get("prova_data") or "")
    try:
        return date.fromisoformat(bruto[:10])
    except ValueError:
        return None


def fase_em(dia: date, comeco: date, prova: date, faixas: list[dict]) -> dict | None:
    """{nome, numero, de, inicio, fim, faixa} da fase que contém `dia`; None se `dia`
    já passou da prova ou se não há faixas."""
    if not faixas or dia >= prova:
        return None
    comeco = min(comeco, dia)
    horizonte = (prova - comeco).days
    faixa = next((f for f in faixas if horizonte > f["threshold_dias"]), faixas[-1])
    limites, acumulado = [], 0.0
    for parte in faixa["distribuicao"]:
        acumulado += parte
        limites.append(comeco + timedelta(days=round(horizonte * acumulado)))
    limites[-1] = prova
    inicio = comeco
    for i, (nome, fim) in enumerate(zip(faixa["fases"], limites), 1):
        if dia < fim or i == len(limites):
            return {"nome": nome, "numero": i, "de": len(limites), "inicio": inicio.isoformat(),
                    "fim": (fim - timedelta(days=1)).isoformat(), "faixa": faixa["nome"]}
        inicio = fim
    return None


def fase_do_periodo(meta: dict, comeco: date, inicio: date, fim: date,
                    config: Path = CONFIG) -> tuple[dict | None, list[str]]:
    """(fase do primeiro dia do período, avisos). A fase leva `muda_em` quando outra
    começa dentro do período."""
    prova = data_da_prova(meta)
    if prova is None:
        return None, []
    faixas, aviso = carregar_faixas(config)
    if aviso:
        return None, [aviso]
    f = fase_em(inicio, comeco, prova, faixas)
    if f is None:
        return None, [f"a prova ({prova:%d/%m/%Y}) é antes do período: sem fase"]
    f["prova"] = prova.isoformat()
    f["faltam_dias"] = (prova - inicio).days
    seguinte = date.fromisoformat(f["fim"]) + timedelta(days=1)
    if seguinte <= fim and seguinte < prova:
        g = fase_em(seguinte, comeco, prova, faixas)
        if g:
            f["muda_em"] = {"dia": seguinte.isoformat(), "nome": g["nome"]}
    return f, []

"""Gráficos da página de estudo: SVG gerado no build, sem biblioteca e sem script.

O site só desenha o que a concurso-planeja gravou no `00-PAINEL.json` (versão 2): o tempo
de cada dia e de cada período, e os simulados corrigidos. Nenhuma conta de progresso é
refeita aqui.

Regras (as mesmas do resto do site):
- todo valor é barra ou coluna, nunca pizza nem mapa de calor;
- cor só por variável de tema, via classe (o CSS do site pinta), nunca no SVG;
- cada gráfico leva os números numa tabela recolhida, para leitor de tela e conferência;
- vazio (há onde medir, nada feito) aparece com o eixo e o aviso; ausente não aparece.
"""
from __future__ import annotations

from html import escape


def esc(s) -> str:
    return escape(str(s), quote=True)


def horas(minutos: int | float | None) -> str:
    """240 → 4h; 90 → 1h30; 25 → 25min."""
    m = int(round(minutos or 0))
    if m < 60:
        return f"{m}min"
    h, r = divmod(m, 60)
    return f"{h}h{r:02d}" if r else f"{h}h"


def _dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" if iso and len(iso) >= 10 else str(iso or "")


def _tabela(cabecalho: list[str], linhas: list[list[str]]) -> str:
    th = "".join(f"<th>{esc(c)}</th>" for c in cabecalho)
    trs = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in ln) + "</tr>" for ln in linhas)
    return (f'<details class="grafico-numeros"><summary>Números</summary>'
            f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></details>")


def _legenda(series: list[tuple[str, str]], marca: str = "") -> str:
    itens = "".join(f'<span><i class="amostra {esc(c)}"></i>{esc(r)}</span>' for c, r in series)
    if marca:
        itens += f'<span><i class="amostra marca"></i>{esc(marca)}</span>'
    return f'<div class="grafico-legenda">{itens}</div>'


def colunas(titulo: str, grupos: list[tuple[str, list[float]]],
            series: list[tuple[str, str]], fmt=horas, marcas: list[float | None] | None = None,
            rotulo_marca: str = "", rotulos_topo: list[str] | None = None,
            maximo: float | None = None) -> str:
    """Colunas agrupadas: um grupo por rótulo do eixo x, uma coluna por série.

    `marcas`: um traço por grupo (o tempo declarado no check-in, por exemplo).
    `rotulos_topo`: texto acima do grupo (o percentual do simulado)."""
    n_s = len(series)
    larg_col, folga = 12, 2
    larg_grupo = max(44, n_s * (larg_col + folga) + 14)
    esq, topo, alt, base = 40, 16, 140, 22
    W = esq + len(grupos) * larg_grupo + 8
    H = topo + alt + base
    vals = [v for _, vs in grupos for v in vs] + [m for m in (marcas or []) if m is not None]
    teto = maximo or max(vals + [1])

    def y(v):
        return topo + alt - (alt * (v or 0) / teto)

    partes = []
    for frac in (0, .5, 1):
        yy = y(teto * frac)
        partes.append(f'<line class="grade-linha" x1="{esq}" x2="{W - 4}" y1="{yy:.1f}" y2="{yy:.1f}"/>'
                      f'<text class="g-eixo" x="{esq - 4}" y="{yy + 3:.1f}" text-anchor="end">'
                      f'{esc(fmt(teto * frac))}</text>')
    for i, (rot, vs) in enumerate(grupos):
        x0 = esq + i * larg_grupo + (larg_grupo - n_s * (larg_col + folga)) / 2
        for j, v in enumerate(vs):
            yy = y(v)
            partes.append(f'<rect class="{esc(series[j][0])}" x="{x0 + j * (larg_col + folga):.1f}" '
                          f'y="{yy:.1f}" width="{larg_col}" height="{topo + alt - yy:.1f}"/>')
        if marcas and marcas[i] is not None:
            ym = y(marcas[i])
            partes.append(f'<line class="marca" x1="{x0 - 3:.1f}" x2="{x0 + n_s * (larg_col + folga) + 1:.1f}" '
                          f'y1="{ym:.1f}" y2="{ym:.1f}"/>')
        meio = esq + i * larg_grupo + larg_grupo / 2
        if rotulos_topo:
            topo_v = max(vs + [0])
            partes.append(f'<text class="g-valor" x="{meio:.1f}" y="{y(topo_v) - 4:.1f}" '
                          f'text-anchor="middle">{esc(rotulos_topo[i])}</text>')
        partes.append(f'<text class="g-eixo" x="{meio:.1f}" y="{topo + alt + 15}" '
                      f'text-anchor="middle">{esc(rot)}</text>')
    svg = (f'<svg class="grafico-svg" role="img" aria-label="{esc(titulo)}" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}">{"".join(partes)}</svg>')
    return (f'{_legenda(series, rotulo_marca)}<div class="grafico-rolagem">{svg}</div>')


def barras(titulo: str, linhas: list[tuple[str, float]], classe: str, fmt=str) -> str:
    """Barras horizontais de contagem (as causas dos erros): o comprimento é a contagem,
    o número vai escrito ao lado."""
    larg_rot, larg, alt_l = 170, 220, 22
    teto = max([v for _, v in linhas] + [1])
    W, H = larg_rot + larg + 40, alt_l * len(linhas) + 6
    partes = []
    for i, (rot, v) in enumerate(linhas):
        yy = 3 + i * alt_l
        w = larg * (v or 0) / teto
        partes.append(f'<text class="g-eixo" x="{larg_rot - 6}" y="{yy + 14}" text-anchor="end">{esc(rot)}</text>'
                      f'<rect class="g-trilho" x="{larg_rot}" y="{yy + 4}" width="{larg}" height="12"/>'
                      f'<rect class="{esc(classe)}" x="{larg_rot}" y="{yy + 4}" width="{w:.1f}" height="12"/>'
                      f'<text class="g-valor" x="{larg_rot + larg + 6}" y="{yy + 14}">{esc(fmt(v))}</text>')
    svg = (f'<svg class="grafico-svg" role="img" aria-label="{esc(titulo)}" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}">{"".join(partes)}</svg>')
    return f'<div class="grafico-rolagem">{svg}</div>'


def _figura(titulo: str, explica: str, corpo: str, tabela: str, aviso: str = "") -> str:
    aviso_html = f'<p class="grafico-vazio">{esc(aviso)}</p>' if aviso else ""
    return (f'<figure class="grafico"><figcaption><strong>{esc(titulo)}</strong>'
            f'<span class="meta">{esc(explica)}</span></figcaption>{aviso_html}{corpo}{tabela}</figure>')


# --------------------------------------------------------------------------- #
# os gráficos da página da pessoa
# --------------------------------------------------------------------------- #
def tempo_por_dia(periodo: dict) -> str:
    dias = periodo.get("por_dia") or []
    if not dias:
        return ""
    grupos = [(_dm(d["data"]), [d.get("planejado_min") or 0, d.get("feito_min") or 0]) for d in dias]
    marcas = [d.get("declarado_min") for d in dias]
    tem_decl = any(m is not None for m in marcas)
    corpo = colunas("Tempo por dia: planejado e feito", grupos,
                    [("s-planejado", "planejado"), ("s-feito", "feito")],
                    marcas=marcas if tem_decl else None,
                    rotulo_marca="disponível (check-in)" if tem_decl else "")
    feito = sum(d.get("feito_min") or 0 for d in dias)
    tabela = _tabela(["dia", "disponível", "planejado", "feito"],
                     [[_dm(d["data"]),
                       "—" if d.get("declarado_min") is None else horas(d["declarado_min"]),
                       horas(d.get("planejado_min")), horas(d.get("feito_min"))] for d in dias])
    return _figura("Tempo por dia",
                   f'plano de {_dm(periodo.get("inicio"))} a {_dm(periodo.get("fim"))}; o feito '
                   "conta no dia para o qual o item foi planejado",
                   corpo, tabela, "" if feito else "Nada feito ainda neste período.")


def tempo_por_periodo(periodos: list[dict]) -> str:
    if len(periodos) < 2:            # com um só, os números já estão na barra da pessoa
        return ""
    grupos = [(_dm(p.get("inicio")), [p.get("declarado_min") or 0, p.get("planejado_min") or 0,
                                      p.get("feito_min") or 0]) for p in periodos]
    corpo = colunas("Tempo por período", grupos,
                    [("s-declarado", "disponível"), ("s-planejado", "planejado"), ("s-feito", "feito")])
    tabela = _tabela(["período", "disponível", "planejado", "feito", "itens feitos"],
                     [[f'{_dm(p.get("inicio"))} a {_dm(p.get("fim"))}',
                       "—" if p.get("declarado_min") is None else horas(p["declarado_min"]),
                       horas(p.get("planejado_min")), horas(p.get("feito_min")),
                       f'{p.get("itens_feitos", 0)} de {p.get("itens", 0)}'] for p in periodos])
    return _figura("Tempo por período", "um grupo por plano, pela data de início", corpo, tabela)


def nota_dos_simulados(sims: list[dict]) -> str:
    if not sims:
        return ""
    grupos = [(s["id"], [(s.get("total") or {}).get("percentual") or 0]) for s in sims]
    topo = [f'{(s.get("total") or {}).get("percentual") or 0:g}%' for s in sims]
    corpo = colunas("Nota dos simulados", grupos, [("s-nota", "percentual dos pontos")],
                    fmt=lambda v: f"{v:g}%", rotulos_topo=topo, maximo=100)
    sim_nao = {True: "sim", False: "não", None: "—"}
    tabela = _tabela(["simulado", "feito em", "pontos", "percentual", "acertos", "erros",
                      "brancos", "passaria"],
                     [[s["id"] + (" (indicativo)" if s.get("indicativo") else ""),
                       _dm(s.get("feito_em") or ""),
                       f'{(s.get("total") or {}).get("pontos")} de {(s.get("total") or {}).get("maximo")}',
                       f'{(s.get("total") or {}).get("percentual")}%',
                       (s.get("total") or {}).get("acertos"), (s.get("total") or {}).get("erros"),
                       (s.get("total") or {}).get("brancos"), sim_nao.get(s.get("passaria"), "—")]
                      for s in sims])
    return _figura("Nota dos simulados", "percentual dos pontos de cada simulado corrigido, "
                   "pela regra da banca", corpo, tabela)


# as causas da concurso-simula (`simulados.CAUSAS` da planeja)
CAUSAS_ROTULO = {"conteudo": "conteúdo", "interpretacao": "interpretação",
                 "distracao": "distração", "tempo": "tempo"}


def causas_dos_erros(sims: list[dict]) -> str:
    if not sims:
        return ""
    soma: dict[str, int] = {}
    sem = 0
    for s in sims:
        for c, n in (s.get("causas") or {}).items():
            soma[c] = soma.get(c, 0) + int(n or 0)
        sem += int(s.get("sem_causa") or 0)
    linhas = [(CAUSAS_ROTULO.get(c, c), n) for c, n in soma.items()]
    anotadas = sum(n for _, n in linhas)
    if not anotadas and not sem:
        return ""                       # nenhum erro nem branco: não há causa a mostrar
    if sem:
        linhas.append(("sem causa anotada", sem))
    corpo = barras("Causas dos erros e brancos", linhas, "s-causa")
    tabela = _tabela(["causa", "questões"], [[r, n] for r, n in linhas])
    return _figura("Causas dos erros e brancos",
                   "somadas em todos os simulados corrigidos; a causa é anotada pela pessoa "
                   "no resultado", corpo, tabela)

#!/usr/bin/env python3
"""Suíte da concurso-radar. Roda standalone (`python3 scripts/tests/test_smoke.py`) e
também com pytest.

Nenhum teste toca a rede. Os leitores são exercitados contra recortes da resposta REAL
de cada fonte (ver `fixtures/README.md`, que diz também quais fixtures não puderam ser
reais); a função de rede é trocada por um mapa URL -> resposta; e o `vault-run.sh` é
trocado por um stub que registra o argv, como o `test_deploy.sh` faz com o `ssh`.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True      # o repositório não aceita __pycache__

AQUI = Path(__file__).resolve().parent
SCRIPTS = AQUI.parent
SKILL = SCRIPTS.parent
FIX = AQUI / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import radar_coletar                                        # noqa: E402
import radar_comum                                          # noqa: E402
import radar_fontes                                         # noqa: E402
import radar_gravar                                         # noqa: E402
from radar_comum import ErroRadar                           # noqa: E402
from radar_fontes import ErroFonte, Resposta                # noqa: E402

BRT = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 5, 7, 0, 0, tzinfo=BRT)
CONCURSO = "ANPD_2027_PREVISTO"
TERMOS = ["ANPD", "Autoridade Nacional de Proteção de Dados",
          "Agência Nacional de Proteção de Dados"]

URL_GRAN = "https://blog.grancursosonline.com.br/?s=anpd&feed=rss2"
URL_TELETIME = "https://teletime.com.br/feed/"
URL_CONVERGENCIA = "https://convergenciadigital.com.br/feed/"
URL_GOVBR = ("https://www.gov.br/anpd/pt-br/@@search?SearchableText=concurso"
             "&sort_on=Date&sort_order=reverse")
URL_PNCP = "https://pncp.gov.br/api/pncp/v1/orgaos/44365866000171/contratos/2026/29"
URL_EDITAL = "https://cdn.cebraspe.org.br/concursos/ANPD_26/arquivos/ED_1_2026_ANPD_ABERTURA.pdf"

F_GRAN = {"id": "gran", "tipo": "rss", "url": URL_GRAN, "origem": "imprensa"}
F_TELETIME = {"id": "teletime", "tipo": "rss", "url": URL_TELETIME, "origem": "imprensa"}
F_CONVERGENCIA = {"id": "convergencia", "tipo": "rss", "url": URL_CONVERGENCIA,
                  "origem": "imprensa"}
F_GOVBR = {"id": "govbr", "tipo": "govbr_busca", "url": URL_GOVBR, "origem": "oficial",
           "filtrar_termos": False}
F_PNCP = {"id": "pncp", "tipo": "pncp_contrato", "url": URL_PNCP, "origem": "oficial"}
F_EDITAL = {"id": "edital", "tipo": "url_existe", "url": URL_EDITAL, "origem": "oficial",
            "titulo": "Edital de abertura publicado no site do Cebraspe", "tipo_esperado": "pdf"}

T_CONTRATADO = "Concurso ANPD 2026: Cebraspe contratado, edital iminente!"
T_ANDP = "Concurso ANDP: Cebraspe assume seleção de 50 vagas"


# --------------------------------------------------------------------------- #
# apoio
# --------------------------------------------------------------------------- #
def checar(cond, nome, detalhe=""):
    if not cond:
        raise AssertionError(nome + (f": {detalhe}" if detalhe != "" else ""))


def fx(nome: str) -> bytes:
    return (FIX / nome).read_bytes()


def espera_erro(tipo, codigo, fn, *a, **k):
    try:
        fn(*a, **k)
    except tipo as e:
        checar(e.codigo == codigo, f"erro nomeado {codigo}", e.codigo)
        return e
    raise AssertionError(f"esperava {tipo.__name__}({codigo}) e nada foi levantado")


def rede_falsa(mapa: dict):
    """`mapa`: URL -> bytes (200) | Resposta | Exception. Registra o que foi pedido."""
    chamadas = []

    def baixar(url, timeout=20.0, metodo="GET", ler_corpo=True):
        chamadas.append((metodo, url))
        r = mapa.get(url)
        if r is None:
            raise ErroFonte("rede", "URL fora do mapa do teste")
        if isinstance(r, list):          # uma resposta por chamada
            r = r.pop(0)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, bytes):
            return Resposta(200, "application/octet-stream", r, url)
        return r

    baixar.chamadas = chamadas
    return baixar


def concurso_tmp(d, fontes, **extra) -> Path:
    cdir = Path(d) / CONCURSO
    radar = cdir / "_COMUM" / "09-RADAR"
    radar.mkdir(parents=True)
    cfg = {"concurso": CONCURSO, "termos": TERMOS, "desde": "2026-11-01", "fontes": fontes}
    cfg.update(extra)
    (radar / "radar.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return cdir


def radar_de(cdir: Path) -> Path:
    return cdir / "_COMUM" / "09-RADAR"


def estado_de(cdir: Path) -> dict:
    return json.loads((radar_de(cdir) / ".radar-estado.json").read_text(encoding="utf-8"))


def coletar_gran(cdir, **k):
    return radar_coletar.coletar(cdir, baixar_fn=rede_falsa({URL_GRAN: fx("rss-gran-busca-anpd.xml")}),
                                 quando=AGORA, **k)


def classificado(novos, **julgamento) -> dict:
    base = {"classe": "banca", "relevancia": "alta", "confirmado_em_fonte_oficial": False,
            "resumo": "A imprensa especializada informa que a banca foi contratada."}
    base.update(julgamento)
    return {"concurso": CONCURSO, "itens": [{"id": n["id"], **base} for n in novos]}


def frontmatter(md: Path) -> dict:
    txt = md.read_text(encoding="utf-8")
    checar(txt.startswith("---\n"), "nota começa com frontmatter")
    bloco = txt[4: txt.index("\n---", 4)]
    campos, chave = {}, None
    for linha in bloco.split("\n"):
        if linha.startswith("  - ") and chave:
            campos.setdefault(chave, [])
            campos[chave].append(linha[4:])
        elif ":" in linha:
            chave, _, valor = linha.partition(":")
            campos[chave] = valor.strip() or []
    return campos


# --------------------------------------------------------------------------- #
# leitores — contra o recorte da resposta real
# --------------------------------------------------------------------------- #
def test_rss_gran_le_itens_reais():
    itens = radar_fontes.itens_rss(fx("rss-gran-busca-anpd.xml"))
    checar(len(itens) == 3, "três itens no recorte", len(itens))
    a = itens[0]
    checar(a["titulo"] == T_ANDP, "título como a fonte escreveu, erro de digitação incluso",
           a["titulo"])
    checar(a["url"] == "https://blog.grancursosonline.com.br/concurso-andp-cebraspe-assume-selecao/",
           "link do item", a["url"])
    checar(a["publicado_em"] == "2026-12-04T18:31:03+00:00", "pubDate vira ISO", a["publicado_em"])
    checar(a["resumo"].startswith("O Concurso ANDP teve a contratação do Cebraspe"),
           "resumo é o description, sem a tag da imagem", a["resumo"][:60])


def test_rss_das_cinco_fontes_de_exemplo():
    esperado = {"rss-gran-busca-anpd.xml": 3, "rss-estrategia.xml": 2,
                "rss-concursosnobrasil.xml": 2, "rss-teletime.xml": 2, "rss-convergencia.xml": 3}
    for arq, n in esperado.items():
        itens = radar_fontes.itens_rss(fx(arq))
        checar(len(itens) == n, f"{arq}: {n} itens", len(itens))
        for it in itens:
            checar(it["url"].startswith("https://") and it["titulo"], f"{arq}: título e link", it)
            checar(re.match(r"2026-12-0\dT", it["publicado_em"] or ""), f"{arq}: data lida",
                   it["publicado_em"])


def test_rss_nunca_le_o_corpo_integral():
    """`content:encoded` é a matéria inteira. O resumo vem do `description` — e quando
    ele falta fica vazio, em vez de cair para o corpo."""
    bruto = fx("rss-convergencia.xml")
    checar(b"<content:encoded>" in bruto, "o fixture tem content:encoded")
    for it in radar_fontes.itens_rss(bruto):
        checar("corpo integral" not in it["resumo"], "resumo não veio do content:encoded",
               it["resumo"])
    sem_desc = re.sub(rb"<description><!\[CDATA\[.*?\]\]></description>", b"", bruto, flags=re.S)
    checar(sem_desc != bruto, "o teste tirou os description")
    for it in radar_fontes.itens_rss(sem_desc):
        checar(it["resumo"] == "", "sem description o resumo é vazio", it["resumo"])


def test_alt_da_imagem_de_capa_nao_entra_no_resumo():
    """O `description` real do blog começa por `<img … alt="Concurso ANPD: editais
    previstos…">`. Texto de atributo não é texto da fonte: se contasse, uma imagem de
    capa reaproveitada faria casar matéria que não cita o órgão."""
    bruto = fx("rss-gran-busca-anpd.xml").decode("utf-8")
    descricao = re.findall(r"<description><!\[CDATA\[(.*?)\]\]></description>", bruto, re.S)[0]
    alt = "Concurso ANPD: editais previstos, publicados e em andamento."
    checar(f'alt="{alt}"' in descricao, "o description real traz o alt na imagem")
    resumo = radar_fontes.itens_rss(fx("rss-gran-busca-anpd.xml"))[0]["resumo"]
    checar("editais previstos" not in resumo and "<" not in resumo,
           "o resumo é só o texto, sem marcação nem atributo", resumo[:120])
    so_no_alt = descricao[: descricao.index(">") + 1] + "Texto que não cita o órgão."
    checar('alt="Concurso ANPD' in so_no_alt, "o recorte manteve a imagem")
    checar(not radar_comum.casa_algum(TERMOS, radar_comum.texto_de_html(so_no_alt)),
           "sigla só no alt não casa termo", radar_comum.texto_de_html(so_no_alt))


def test_atom_da_especificacao():
    itens = radar_fontes.itens_rss(fx("atom-rfc4287.xml"))
    checar(len(itens) == 1, "uma entrada", len(itens))
    checar(itens[0] == {"titulo": "Atom-Powered Robots Run Amok",
                        "url": "http://example.org/2003/12/13/atom03",
                        "publicado_em": "2003-12-13T18:30:02+00:00", "resumo": "Some text."},
           "campos do Atom", itens[0])


def test_html_no_lugar_do_xml_e_erro_nomeado():
    e = espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.itens_rss,
                    fx("govbr-manutencao.html"))
    checar("Estamos em manutenção" in e.detalhe, "o erro cita o título da página", e.detalhe)
    espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.itens_rss, b"<rss><channel>")
    espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.itens_rss, b"  ")
    espera_erro(ErroFonte, "xml_com_entidades", radar_fontes.itens_rss,
                b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel/></rss>')


def test_govbr_manutencao_real_e_erro_e_nao_lista_vazia():
    """A resposta real do gov.br na coleta do fixture: HTTP 200 com "Estamos em
    manutenção". Lida como "sem resultado", a fonte oficial ficaria muda."""
    e = espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.itens_govbr_busca,
                    fx("govbr-manutencao.html"), URL_GOVBR)
    checar("Estamos em manutenção" in e.detalhe, "o erro cita o título", e.detalhe)


def test_govbr_busca_do_template_do_plone():
    itens = radar_fontes.itens_govbr_busca(fx("govbr-busca-plone.html"),
                                           "https://www.gov.br/exemplo/pt-br/@@search?x=1")
    checar(len(itens) == 3, "três resultados", len(itens))
    checar(itens[0]["titulo"] == "Resultado de exemplo 1: comunicado sobre o concurso público",
           "título do resultado, não o do autor nem o da trilha", itens[0]["titulo"])
    checar(itens[0]["url"].endswith("/assuntos/noticias/resultado-de-exemplo-1"), "link do título",
           itens[0]["url"])
    checar(itens[0]["publicado_em"] == "2026-11-28", "publicado vence modificado",
           itens[0]["publicado_em"])
    checar(itens[0]["resumo"].startswith("Descrição de exemplo"), "descrição recortada")
    checar(itens[1]["url"] == "https://www.gov.br/exemplo/pt-br/acesso-a-informacao/"
           "resultado-de-exemplo-2.pdf/view", "link relativo resolvido", itens[1]["url"])
    checar(itens[1]["publicado_em"] == "2026-10-15", "sem publicado, vale modificado",
           itens[1]["publicado_em"])
    checar(itens[2]["publicado_em"] is None, "sem data visível fica sem data — não se inventa",
           itens[2]["publicado_em"])


def test_govbr_busca_sem_resultado_e_lista_vazia():
    checar(radar_fontes.itens_govbr_busca(fx("govbr-busca-vazia.html"), URL_GOVBR) == [],
           "página de busca legítima sem resultado não é erro")


def test_pncp_contrato_real():
    item, retrato = radar_fontes.item_pncp_contrato(fx("pncp-contrato.json"), F_PNCP)
    checar(item["url"] == URL_PNCP, "sem `pagina`, o link é a própria URL consultada", item["url"])
    checar("44365866000171-2-000029/2026" in item["titulo"], "título cita o nº de controle",
           item["titulo"])
    checar(item["publicado_em"] == "2026-12-02T14:50:57", "data de atualização", item["publicado_em"])
    checar("R$ 2.151.066,72" in item["resumo"] and "2029-12-01" in item["resumo"],
           "resumo traz valor e vigência", item["resumo"][:200])
    checar(retrato["numeroRetificacao"] == 0 and retrato["tipoContrato"] == "Contrato (termo inicial)",
           "retrato guardado", retrato)
    de_novo, _ = radar_fontes.item_pncp_contrato(fx("pncp-contrato.json"), F_PNCP)
    checar(de_novo["id"] == item["id"], "mesma resposta, mesmo id")


def test_pncp_id_muda_quando_o_conteudo_relevante_muda():
    original = json.loads(fx("pncp-contrato.json"))
    item, retrato = radar_fontes.item_pncp_contrato(fx("pncp-contrato.json"), F_PNCP)

    aditivo = dict(original, dataAtualizacaoGlobal="2027-03-10T09:00:00",
                   dataVigenciaFim="2030-06-01", valorGlobal=2400000.0)
    novo, _ = radar_fontes.item_pncp_contrato(json.dumps(aditivo).encode(), F_PNCP, retrato)
    checar(novo["id"] != item["id"], "aditivo muda o id")
    checar(novo["resumo"].startswith("Mudou desde a última coleta"), "resumo diz que mudou",
           novo["resumo"][:80])
    checar("dataVigenciaFim: 2029-12-01 → 2030-06-01" in novo["resumo"], "e diz o quê",
           novo["resumo"])
    checar("(atualizado)" in novo["titulo"], "título marca a atualização", novo["titulo"])

    cosmetico = dict(original, usuarioNome="Outro sistema", informacaoComplementar="x")
    igual, _ = radar_fontes.item_pncp_contrato(json.dumps(cosmetico).encode(), F_PNCP, retrato)
    checar(igual["id"] == item["id"], "campo irrelevante não vira item novo")


def test_pncp_resposta_que_nao_e_contrato_e_erro():
    espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.item_pncp_contrato,
                fx("govbr-manutencao.html"), F_PNCP)
    espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.item_pncp_contrato,
                b'{"status": 404, "message": "nao encontrado"}', F_PNCP)
    espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.item_pncp_contrato,
                b"nao e json", F_PNCP)


def test_url_existe_404_real_nao_e_item_nem_erro():
    cab = fx("cebraspe-head-404.txt").decode("utf-8")
    status = int(cab.split("\n", 1)[0].split()[1])
    tipo = re.search(r"^content-type:\s*(\S+)", cab, re.M | re.I).group(1)
    checar((status, tipo) == (404, "text/html"), "o fixture real é 404 text/html", (status, tipo))
    checar(radar_fontes.item_url_existe(Resposta(status, tipo), F_EDITAL) is None,
           "arquivo ainda não publicado")
    itens, _ = radar_fontes.coletar_fonte(F_EDITAL, rede_falsa({URL_EDITAL: Resposta(404, tipo)}))
    checar(itens == [], "nenhum item, nenhum erro")


def test_url_existe_200_vira_item_unico():
    rede = rede_falsa({URL_EDITAL: Resposta(200, "application/pdf", b"", URL_EDITAL,
                                            "Mon, 14 Dec 2026 12:00:00 GMT")})
    itens, _ = radar_fontes.coletar_fonte(F_EDITAL, rede)
    checar(rede.chamadas == [("HEAD", URL_EDITAL)], "sonda com HEAD, sem baixar o PDF", rede.chamadas)
    checar(len(itens) == 1 and itens[0]["titulo"] == F_EDITAL["titulo"], "um item", itens)
    checar(itens[0]["publicado_em"] is None, "a sonda não sabe quando saiu", itens[0])
    checar("Last-Modified: Mon, 14 Dec 2026" in itens[0]["resumo"], "mas repassa o Last-Modified",
           itens[0]["resumo"])
    outra, _ = radar_fontes.coletar_fonte(F_EDITAL, rede)
    checar(outra[0]["id"] == itens[0]["id"], "id estável: publicado uma vez só")


def test_url_existe_resposta_duvidosa_e_erro():
    """200 com HTML no lugar do PDF é página de erro; 403 é bloqueio. Nenhum dos dois é
    "ainda não saiu"."""
    espera_erro(ErroFonte, "conteudo_inesperado", radar_fontes.item_url_existe,
                Resposta(200, "text/html"), F_EDITAL)
    espera_erro(ErroFonte, "http_403", radar_fontes.item_url_existe,
                Resposta(403, "text/html"), F_EDITAL)
    rede = rede_falsa({URL_EDITAL: [Resposta(405, ""), Resposta(200, "application/pdf")]})
    itens, _ = radar_fontes.coletar_fonte(F_EDITAL, rede)
    checar([m for m, _ in rede.chamadas] == ["HEAD", "GET"] and len(itens) == 1,
           "servidor sem HEAD: tenta GET", rede.chamadas)


def test_baixar_recusa_esquema_e_resposta_gigante():
    arq = (FIX / "rss-teletime.xml").as_uri()
    antes = os.environ.pop("RADAR_PERMITIR_FILE", None)
    limite = radar_fontes.LIMITE_BYTES
    try:
        espera_erro(ErroFonte, "url_invalida", radar_fontes.baixar, "ftp://exemplo.invalid/x")
        espera_erro(ErroFonte, "url_invalida", radar_fontes.baixar, arq)
        os.environ["RADAR_PERMITIR_FILE"] = "1"
        r = radar_fontes.baixar(arq)
        checar(r.status == 200 and r.corpo == fx("rss-teletime.xml"), "lê pelo caminho real do urllib")
        radar_fontes.LIMITE_BYTES = 1000
        espera_erro(ErroFonte, "resposta_grande_demais", radar_fontes.baixar, arq)
        espera_erro(ErroFonte, "rede", radar_fontes.baixar, (FIX / "nao-existe.xml").as_uri())
    finally:
        radar_fontes.LIMITE_BYTES = limite
        os.environ.pop("RADAR_PERMITIR_FILE", None)
        if antes is not None:
            os.environ["RADAR_PERMITIR_FILE"] = antes


# --------------------------------------------------------------------------- #
# termos, URL e configuração
# --------------------------------------------------------------------------- #
def test_termo_sem_acento_sem_caixa_e_por_palavra_inteira():
    casa = radar_comum.casa_termo
    checar(casa("ANPD", "concurso da anpd sai em dezembro"), "sem caixa")
    checar(casa("ANPD", "Dados (ANPD), com sede"), "entre parênteses")
    checar(casa("ANPD", "o que falta à ANPD"), "no fim da frase")
    checar(not casa("ANPD", "o sistema ANPDx foi lançado"), "ANPD não casa ANPDx")
    checar(not casa("ANPD", "a sigla XANPD não existe"), "nem xANPD")
    checar(not casa("ANPD", "Concurso ANDP: Cebraspe"), "nem a sigla digitada errado")
    checar(casa("Agência Nacional de Proteção de Dados",
                "pela AGENCIA  NACIONAL DE PROTECAO DE\nDADOS."), "sem acento, espaço colapsado")
    checar(casa("Proteção", "protecao de dados") and casa("protecao", "Proteção"), "acento nos dois lados")
    checar(not casa("edital", "editalício"), "prefixo não é a palavra")
    checar(not casa("  ", "qualquer texto"), "termo vazio não casa tudo")


def test_id_ignora_rastreamento_e_forma_da_url():
    base = radar_comum.id_de_url("https://exemplo.com.br/noticia/edital-saiu/")
    for variante in ("https://exemplo.com.br/noticia/edital-saiu",
                     "http://EXEMPLO.com.br/noticia/edital-saiu/",
                     "https://exemplo.com.br/noticia/edital-saiu/?utm_source=x&utm_medium=y",
                     "https://exemplo.com.br/noticia/edital-saiu/?fbclid=abc#comentarios"):
        checar(radar_comum.id_de_url(variante) == base, "mesma matéria, mesmo id", variante)
    checar(radar_comum.id_de_url("https://exemplo.com.br/noticia/edital-saiu-2/") != base,
           "outra matéria, outro id")
    checar(radar_comum.id_de_url("https://exemplo.com.br/?p=1") !=
           radar_comum.id_de_url("https://exemplo.com.br/?p=2"), "parâmetro que identifica fica")
    checar(radar_comum.url_limpa("https://Exemplo.com.br/a/?s=anpd&utm_campaign=z#topo")
           == "https://exemplo.com.br/a/?s=anpd", "a URL da nota sai sem rastreamento")


def test_config_copiada_de_outro_concurso_falha_alto():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN], concurso="BB_2027_PREVISTO")
        e = espera_erro(ErroRadar, "config_invalida", radar_coletar.coletar, cdir,
                        baixar_fn=rede_falsa({}), quando=AGORA)
        checar(any("copiada de outro concurso" in p for p in e.problemas), "diz o motivo", e.problemas)


def test_config_com_chave_errada_ou_valor_fora_da_lista_e_erro():
    def problemas(cfg):
        return espera_erro(ErroRadar, "config_invalida", radar_comum.validar_config,
                           cfg, CONCURSO).problemas

    base = {"concurso": CONCURSO, "termos": TERMOS, "fontes": [dict(F_GRAN)]}
    checar(radar_comum.validar_config(base, CONCURSO)["fontes"][0]["filtrar_termos"] is True,
           "a base é válida, e rss filtra por termo")
    typo = dict(base, fontes=[dict(F_GRAN, exigir_tabem=["concurso"])])
    checar(any("exigir_tabem" in p for p in problemas(typo)), "chave digitada errado não some")
    checar(problemas(dict(base, fontes=[dict(F_GRAN, origem="blog")])), "origem fora da lista")
    checar(problemas(dict(base, fontes=[dict(F_GRAN, tipo="twitter")])), "tipo fora da lista")
    checar(problemas(dict(base, fontes=[dict(F_GRAN, url="file:///etc/passwd")])), "só http(s)")
    checar(problemas(dict(base, fontes=[dict(F_GRAN), dict(F_GRAN)])), "id repetido")
    checar(problemas(dict(base, termos=[])), "sem termos")
    checar(problemas(dict(base, desde="01/11/2026")), "desde fora do ISO")
    checar(problemas(dict(base, tags=["Concurso/ANPD"])), "tag com maiúscula")
    checar(radar_comum.validar_config(dict(base, _nota="livre"), CONCURSO), "comentário com _ passa")
    checar(any("UPPERCASE" in p for p in espera_erro(
        ErroRadar, "config_invalida", radar_comum.validar_config,
        dict(base, concurso="anpd_2027"), "anpd_2027").problemas), "slug minúsculo é barrado")


def test_exemplo_da_anpd_e_configuracao_valida():
    exemplo = json.loads((SKILL / "examples" / f"radar-{CONCURSO}.json").read_text(encoding="utf-8"))
    cfg = radar_comum.validar_config(exemplo, CONCURSO)
    checar({f["tipo"] for f in cfg["fontes"]} == set(radar_comum.TIPOS_FONTE),
           "o exemplo usa os quatro tipos de fonte", [f["tipo"] for f in cfg["fontes"]])
    urls = {f["url"] for f in cfg["fontes"]}
    for u in (URL_GRAN, URL_TELETIME, URL_CONVERGENCIA, URL_GOVBR, URL_PNCP, URL_EDITAL):
        checar(u in urls, "fonte citada no exemplo", u)
    por_id = {f["id"]: f for f in cfg["fontes"]}
    checar(por_id["teletime"]["exigir_tambem"], "imprensa de setor exige termo do concurso")
    checar(por_id["pncp-contrato-cebraspe"]["filtrar_termos"] is False,
           "fonte apontada a dedo não filtra por termo")


# --------------------------------------------------------------------------- #
# coletor — filtros, estado, robustez
# --------------------------------------------------------------------------- #
def test_coleta_filtra_por_termo_ordena_e_trunca():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        r = coletar_gran(cdir)
        checar([n["titulo"] for n in r["novos"]] == [T_CONTRATADO, T_ANDP],
               "dois candidatos, mais antigo primeiro", [n["titulo"] for n in r["novos"]])
        checar(r["filtrados"]["fora_dos_termos"] == 1, "o terceiro não cita o órgão", r["filtrados"])
        checar(r["concurso"] == CONCURSO and r["fontes_ok"] == ["gran"] and r["fontes_com_erro"] == [],
               "cabeçalho do lote", r)
        checar(set(r["novos"][0]) == set(radar_coletar.CAMPOS_DO_ITEM), "campos do contrato",
               sorted(r["novos"][0]))
        andp = r["novos"][1]
        checar(andp["origem"] == "imprensa" and andp["fonte"] == "gran", "origem e fonte", andp)
        checar(len(andp["resumo_fonte"]) <= 300 and andp["resumo_fonte"].endswith("…"),
               "resumo da fonte truncado em 300", len(andp["resumo_fonte"]))
        checar(re.fullmatch(r"[0-9a-f]{16}", andp["id"]), "id de 16 hex", andp["id"])


def test_desde_ignora_item_mais_antigo():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN], desde="2026-12-04")
        r = coletar_gran(cdir)
        checar([n["titulo"] for n in r["novos"]] == [T_ANDP], "só o do dia 4", r["novos"])
        checar(r["filtrados"]["antes_de_desde"] == 1, "o do dia 2 foi contado", r["filtrados"])


def test_exigir_tambem_segura_a_materia_que_so_cita_o_orgao():
    mapa = {URL_TELETIME: fx("rss-teletime.xml"), URL_CONVERGENCIA: fx("rss-convergencia.xml")}
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_TELETIME, F_CONVERGENCIA])
        solto = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA, dry_run=True)
        checar(len(solto["novos"]) == 3, "sem o filtro, multa, vazamento e decisão judicial entram",
               [n["titulo"] for n in solto["novos"]])
    exigir = ["concurso público", "edital", "Cebraspe", "vagas"]
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [dict(F_TELETIME, exigir_tambem=exigir),
                                dict(F_CONVERGENCIA, exigir_tambem=exigir)])
        r = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA, dry_run=True)
        checar(r["novos"] == [], "com o filtro, nenhuma acorda a IA", [n["titulo"] for n in r["novos"]])
        checar(r["filtrados"]["fora_dos_termos"] == 5, "as cinco contadas", r["filtrados"])
    # O filtro corta custo, não julga: a matéria real do Teletime fala em "regra de
    # concurso de infrações", e a palavra solta "concurso" a deixa passar. É por isso que
    # o exemplo da ANPD exige "concurso público" — e que quem decide é o agente.
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [dict(F_TELETIME, exigir_tambem=["concurso"])])
        r = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA, dry_run=True)
        checar([n["titulo"] for n in r["novos"]] == ["Multa 'por infração': o critério que falta à ANPD"]
               and "concurso de infrações" in r["novos"][0]["resumo_fonte"],
               "palavra solta deixa passar o homônimo", r["novos"])


def test_termos_excluir():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN], termos_excluir=["iminente"])
        r = coletar_gran(cdir, dry_run=True)
        checar([n["titulo"] for n in r["novos"]] == [T_ANDP] and r["filtrados"]["excluidos"] == 1,
               "termo de exclusão tira o item", r["filtrados"])


def test_dry_run_nao_grava_estado():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        r = coletar_gran(cdir, dry_run=True)
        checar(len(r["novos"]) == 2 and r["dry_run"] is True, "coleta normalmente", r["novos"])
        checar(sorted(p.name for p in radar_de(cdir).iterdir()) == ["radar.json"],
               "e não cria arquivo nenhum", sorted(p.name for p in radar_de(cdir).iterdir()))


def test_estado_so_marca_visto_depois_da_gravacao():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        r1 = coletar_gran(cdir)
        est = estado_de(cdir)
        checar(len(est["pendentes"]) == 2 and est["vistos"] == {},
               "coletado é pendente, não visto", (len(est["pendentes"]), est["vistos"]))
        checar(est["ultima_execucao"] == AGORA.isoformat(), "data da última execução", est)

        r2 = coletar_gran(cdir)         # o job morreu antes de gravar e rodou de novo
        checar([n["id"] for n in r2["novos"]] == [n["id"] for n in r1["novos"]] and r2["ja_vistos"] == 0,
               "a notícia volta: nada foi perdido", r2["novos"])

        radar_gravar.gravar(cdir, classificado(r1["novos"]), quando=AGORA)
        est = estado_de(cdir)
        checar(est["pendentes"] == {} and len(est["vistos"]) == 2, "gravou, virou visto", est["vistos"])

        r3 = coletar_gran(cdir)
        checar(r3["novos"] == [] and r3["ja_vistos"] == 2, "item visto não volta", r3)


def test_pendente_sobrevive_ao_item_sair_do_feed():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        r1 = coletar_gran(cdir)
        # dias depois, o feed já não traz mais aqueles itens
        r2 = radar_coletar.coletar(cdir, quando=AGORA,
                                   baixar_fn=rede_falsa({URL_GRAN: fx("rss-estrategia.xml")}))
        checar([n["id"] for n in r2["novos"]] == [n["id"] for n in r1["novos"]],
               "o que ficou pendente continua no lote", r2["novos"])
        p = radar_coletar.pendentes_do_estado(cdir)
        checar([n["id"] for n in p["novos"]] == [n["id"] for n in r1["novos"]] and p["do_estado"],
               "--pendentes devolve o mesmo lote sem tocar a rede", p["novos"])


def test_confirmar_marca_como_visto_sem_gravar():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        r1 = coletar_gran(cdir)
        lote = Path(d) / "lote.json"
        lote.write_text(json.dumps(r1, ensure_ascii=False), encoding="utf-8")
        c = radar_coletar.confirmar(cdir, lote, quando=AGORA)
        checar(c["confirmados"] == 2 and c["pendentes_restantes"] == 0, "dois confirmados", c)
        checar(coletar_gran(cdir)["novos"] == [], "não voltam")
        checar(not (radar_de(cdir) / "itens").exists(), "e nenhuma nota foi criada")
        checar(estado_de(cdir)["vistos"][r1["novos"][0]["id"]]["destino"] == "confirmado-manual",
               "o estado diz como o item saiu da fila")
        outro = Path(d) / "outro.json"
        outro.write_text(json.dumps(dict(r1, concurso="BB_2027_PREVISTO")), encoding="utf-8")
        espera_erro(ErroRadar, "lote_de_outro_concurso", radar_coletar.confirmar, cdir, outro)


def test_fonte_com_erro_nao_derruba_as_outras():
    mapa = {
        URL_GRAN: fx("rss-gran-busca-anpd.xml"),
        URL_GOVBR: Resposta(200, "text/html", fx("govbr-manutencao.html"), URL_GOVBR),
        URL_TELETIME: ErroFonte("timeout", "sem resposta em 20s"),
        URL_PNCP: Resposta(500, "text/html"),
        URL_CONVERGENCIA: ValueError("defeito num leitor"),
    }
    fontes = [F_GOVBR, F_TELETIME, F_PNCP, F_CONVERGENCIA, F_GRAN]     # a boa por último
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, fontes)
        r = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)
        checar(len(r["novos"]) == 2 and r["fontes_ok"] == ["gran"], "a fonte boa foi coletada", r)
        erros = {e["fonte"]: e["erro"] for e in r["fontes_com_erro"]}
        checar(erros == {"govbr": "conteudo_inesperado", "teletime": "timeout",
                         "pncp": "http_500", "convergencia": "erro_interno"},
               "cada falha no JSON, com nome", erros)
        est = estado_de(cdir)
        checar(est["fontes"]["govbr"]["ultimo_erro"]["erro"] == "conteudo_inesperado"
               and est["fontes"]["govbr"]["erros_seguidos"] == 1, "e no estado", est["fontes"]["govbr"])
        checar(est["fontes"]["gran"]["erros_seguidos"] == 0 and est["fontes"]["gran"]["ultimo_ok"],
               "a boa fica marcada como ok", est["fontes"]["gran"])
        r2 = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)
        seguidos = {e["fonte"]: e["erros_seguidos"] for e in r2["fontes_com_erro"]}
        checar(seguidos["govbr"] == 2, "falha repetida é contada", seguidos)


def test_limite_por_execucao_adia_sem_perder():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN], max_por_execucao=1)
        r1 = coletar_gran(cdir)
        checar([n["titulo"] for n in r1["novos"]] == [T_CONTRATADO] and r1["adiados"] == 1,
               "lote de um, o mais antigo; o outro fica adiado", r1)
        radar_gravar.gravar(cdir, classificado(r1["novos"]), quando=AGORA)
        r2 = coletar_gran(cdir)
        checar([n["titulo"] for n in r2["novos"]] == [T_ANDP] and r2["adiados"] == 0,
               "o adiado vem no lote seguinte", r2)


def test_mesma_materia_em_dois_feeds_conta_uma_vez():
    outra = "https://blog.grancursosonline.com.br/feed/"
    mapa = {URL_GRAN: fx("rss-gran-busca-anpd.xml"), outra: fx("rss-gran-busca-anpd.xml")}
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN, dict(F_GRAN, id="gran-geral", url=outra)])
        r = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)
        checar(len(r["novos"]) == 2 and r["filtrados"]["duplicados"] == 2, "sem duplicar", r)


def test_link_que_nao_e_http_nao_vira_item():
    feed = fx("rss-gran-busca-anpd.xml").replace(
        b"<link>https://blog.grancursosonline.com.br/concurso-andp-cebraspe-assume-selecao/</link>",
        b"<link>javascript:alert(1)</link>")
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        r = radar_coletar.coletar(cdir, baixar_fn=rede_falsa({URL_GRAN: feed}), quando=AGORA,
                                  dry_run=True)
        checar([n["titulo"] for n in r["novos"]] == [T_CONTRATADO]
               and r["filtrados"]["sem_endereco_http"] == 1, "endereço estranho fica fora", r)


def test_pncp_e_sonda_viram_item_uma_vez():
    mapa = {URL_PNCP: fx("pncp-contrato.json"), URL_EDITAL: Resposta(404, "text/html")}
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_PNCP, F_EDITAL])
        r1 = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)
        checar(len(r1["novos"]) == 1 and r1["novos"][0]["origem"] == "oficial"
               and r1["fontes_ok"] == ["pncp", "edital"],
               "o contrato entra sem depender dos termos; o edital ainda não existe", r1)
        radar_gravar.gravar(cdir, classificado(r1["novos"], confirmado_em_fonte_oficial=True),
                            quando=AGORA)

        mapa[URL_EDITAL] = Resposta(200, "application/pdf")
        r2 = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)
        checar([n["titulo"] for n in r2["novos"]] == [F_EDITAL["titulo"]] and r2["ja_vistos"] == 1,
               "contrato igual não volta; o edital publicado aparece", r2)

        aditivo = dict(json.loads(fx("pncp-contrato.json")), numeroRetificacao=1,
                       dataAtualizacaoGlobal="2027-01-10T10:00:00")
        mapa[URL_PNCP] = json.dumps(aditivo).encode()
        r3 = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)
        mudou = [n for n in r3["novos"] if n["fonte"] == "pncp"]
        checar(len(mudou) == 1 and "numeroRetificacao: 0 → 1" in mudou[0]["resumo_fonte"],
               "contrato alterado é item novo, e diz o que mudou", r3["novos"])


def test_cli_do_coletor_reporta_erro_no_json():
    with tempfile.TemporaryDirectory() as d:
        cdir = Path(d) / CONCURSO
        cdir.mkdir()
        saida, erros = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erros):
            rc = radar_coletar.main(["--concurso-dir", str(cdir), "--dry-run"])
        checar(rc == 2 and json.loads(saida.getvalue())["erro"] == "config_ausente",
               "sem radar.json: exit 2 e erro no stdout, em JSON", saida.getvalue())


# --------------------------------------------------------------------------- #
# gravador
# --------------------------------------------------------------------------- #
def test_gravador_cria_nota_e_linha():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        novos = coletar_gran(cdir)["novos"]
        lote = classificado(novos)
        lote["itens"][0].update(relevancia="alta", acao_sugerida="Conferir o contrato no PNCP.",
                                # eco com fato adulterado: o gravador não confia nele
                                titulo="TÍTULO TROCADO", url="https://errado.example/")
        lote["itens"][1].update(classe="vagas", relevancia="media",
                                confirmado_em_fonte_oficial=True)
        r = radar_gravar.gravar(cdir, lote, quando=AGORA)

        nome = "2026-12-02-concurso-anpd-2026-cebraspe-contratado-edital-iminente"
        checar(r["notas_criadas"] == [f"_COMUM/09-RADAR/itens/{nome}.md",
                                      "_COMUM/09-RADAR/itens/2026-12-04-concurso-andp-cebraspe-"
                                      "assume-selecao-de-50-vagas.md"],
               "uma nota por item, com data e slug", r["notas_criadas"])
        checar(r["linhas_acrescentadas"] == 2 and r["ja_existiam"] == [] and r["criticos"] == []
               and r["descartados_baixa"] == 0, "contagens", r)

        nota = radar_de(cdir) / "itens" / f"{nome}.md"
        fm = frontmatter(nota)
        for campo in ("title", "tipo", "concurso", "classe", "relevancia", "origem",
                      "confirmado_em_fonte_oficial", "fonte", "url", "publicado_em",
                      "coletado_em", "tags"):
            checar(campo in fm, f"frontmatter tem `{campo}`", sorted(fm))
        checar(fm["tipo"] == "noticia-concurso" and fm["concurso"] == CONCURSO
               and fm["classe"] == "banca" and fm["relevancia"] == "alta"
               and fm["origem"] == "imprensa" and fm["confirmado_em_fonte_oficial"] == "false"
               and fm["fonte"] == "gran", "valores do frontmatter", fm)
        checar(json.loads(fm["title"]) == T_CONTRATADO, "título vem do coletor, não do eco", fm["title"])
        checar(json.loads(fm["url"]) == novos[0]["url"], "URL também", fm["url"])
        checar(fm["publicado_em"] == "2026-12-02T19:15:08+00:00"
               and fm["coletado_em"] == AGORA.isoformat(), "datas", fm)
        checar(fm["tags"] == ["area/carreira", "concurso/anpd-2027-previsto", "concurso/radar",
                              "radar/banca"], "tags: contexto das vizinhas + concurso + radar", fm["tags"])
        corpo = nota.read_text(encoding="utf-8")
        checar("## Ação sugerida\n\nConferir o contrato no PNCP." in corpo, "ação sugerida no corpo")
        checar(f"[[{CONCURSO}/_COMUM/09-RADAR/00-LINHA-DO-TEMPO|" in corpo, "wikilink para a linha do tempo")
        checar("/home/" not in corpo and str(cdir) not in corpo, "nenhum caminho absoluto na nota")

        linhas = [l for l in (radar_de(cdir) / "00-LINHA-DO-TEMPO.md").read_text(
            encoding="utf-8").split("\n") if l.startswith("- ")]
        checar(len(linhas) == 2 and linhas[0].startswith("- 2026-12-02 · **banca** · alta · "
               "não confirmado em fonte oficial · ") and linhas[1].startswith(
               "- 2026-12-04 · **vagas** · media · confirmado em fonte oficial · "),
               "uma linha por item, em ordem de data", linhas)
        checar(f"[[{CONCURSO}/_COMUM/09-RADAR/itens/{nome}|{T_CONTRATADO}]]" in linhas[0],
               "linha aponta para a nota por wikilink", linhas[0])
        checar(linhas[0].endswith(f"<!-- radar:{novos[0]['id']} -->"), "marca do item no fim da linha")
        checar(sorted(p.name for p in cdir.iterdir()) == ["_COMUM"]
               and sorted(p.name for p in (cdir / "_COMUM").iterdir()) == ["09-RADAR"],
               "nada escrito fora de 09-RADAR")


def test_gravador_nao_sobrescreve_nota_nem_linha():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN], max_por_execucao=1)
        novos = coletar_gran(cdir)["novos"]
        pendentes = dict(estado_de(cdir)["pendentes"])
        lote = classificado(novos)
        r1 = radar_gravar.gravar(cdir, lote, quando=AGORA)
        nota = cdir / r1["notas_criadas"][0]
        lt = radar_de(cdir) / "00-LINHA-DO-TEMPO.md"

        # o usuário anota: na nota, numa linha existente e numa linha própria
        nota.write_text(nota.read_text(encoding="utf-8") + "\nMINHA ANOTAÇÃO NA NOTA\n", encoding="utf-8")
        lt.write_text(lt.read_text(encoding="utf-8").replace(" <!-- radar:", " — LI E CONFERI <!-- radar:")
                      + "- 2026-12-03 · anotação minha, sem marca\nfim sem quebra de linha",
                      encoding="utf-8")
        nota_antes, lt_antes = nota.read_bytes(), lt.read_bytes()

        # job que morreu depois de escrever e antes de confirmar: o item volta pendente
        est = estado_de(cdir)
        est["pendentes"], est["vistos"] = pendentes, {}
        radar_comum.salvar_estado(cdir, est)
        r2 = radar_gravar.gravar(cdir, lote, quando=AGORA + timedelta(days=1))
        checar(r2["notas_criadas"] == [] and r2["ja_existiam"] == r1["notas_criadas"]
               and r2["linhas_acrescentadas"] == 0, "pula o existente e reporta no JSON", r2)
        checar(nota.read_bytes() == nota_antes, "a nota anotada ficou intacta")
        checar(lt.read_bytes() == lt_antes, "a linha do tempo anotada ficou intacta")

        # item novo de verdade: só acrescenta no fim
        outros = coletar_gran(cdir)["novos"]
        r3 = radar_gravar.gravar(cdir, classificado(outros), quando=AGORA + timedelta(days=1))
        depois = lt.read_bytes()
        checar(r3["linhas_acrescentadas"] == 1 and depois.startswith(lt_antes + b"\n"),
               "linha nova entra depois de tudo o que já estava lá", depois[len(lt_antes) - 20:][:80])
        checar(depois.count(b"<!-- radar:") == 2 and b"LI E CONFERI" in depois, "nada reescrito")


def test_esquema_invalido_falha_alto_e_nada_e_gravado():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        novos = coletar_gran(cdir)["novos"]

        def recusa(trecho, **mudanca):
            lote = classificado(novos)
            lote["itens"][0].update(mudanca)
            e = espera_erro(ErroRadar, "lote_invalido", radar_gravar.gravar, cdir, lote, quando=AGORA)
            checar(any(trecho in p for p in e.problemas), f"problema cita {trecho!r}", e.problemas)

        recusa("`classe` 'boato'", classe="boato")
        recusa("`relevancia` 'altissima'", relevancia="altissima")
        recusa("true ou false", confirmado_em_fonte_oficial="sim")
        recusa("se contradiz", classe="rumor", confirmado_em_fonte_oficial=True)
        recusa("exige `resumo`", resumo="   ")
        recusa("chave(s) desconhecida(s)", acao_sugerda="conferir")
        recusa("não está pendente", id="0123456789abcdef")
        recusa("16 hex", id="nao-e-id")
        recusa("máx. 600", resumo="palavra " * 100)

        repetido = classificado(novos)
        repetido["itens"].append(dict(repetido["itens"][0]))
        espera_erro(ErroRadar, "lote_invalido", radar_gravar.gravar, cdir, repetido, quando=AGORA)
        espera_erro(ErroRadar, "lote_invalido", radar_gravar.gravar, cdir,
                    dict(classificado(novos), concurso="BB_2027_PREVISTO"), quando=AGORA)
        espera_erro(ErroRadar, "lote_invalido", radar_gravar.gravar, cdir, [], quando=AGORA)

        # um item ruim no lote invalida o lote todo: o item bom também não é gravado
        checar(sorted(p.name for p in radar_de(cdir).iterdir()) == [".radar-estado.json", "radar.json"],
               "nenhuma nota, nenhuma linha", sorted(p.name for p in radar_de(cdir).iterdir()))
        checar(len(estado_de(cdir)["pendentes"]) == 2, "e os itens continuam pendentes")

        arq = Path(d) / "ruim.json"
        arq.write_text(json.dumps(classificado(novos, classe="boato")), encoding="utf-8")
        saida, erros = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erros):
            rc = radar_gravar.main(["--concurso-dir", str(cdir), "--lote", str(arq)])
        checar(rc == 2 and json.loads(saida.getvalue())["erro"] == "lote_invalido"
               and "boato" in erros.getvalue(), "pela linha de comando: exit 2, erro no JSON e no stderr")


def test_baixa_e_descartada_e_marcada_como_vista():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        novos = coletar_gran(cdir)["novos"]
        lote = classificado(novos, classe="outro", relevancia="baixa", resumo="")
        r = radar_gravar.gravar(cdir, lote, quando=AGORA)
        checar(r["descartados_baixa"] == 2 and r["notas_criadas"] == []
               and r["linhas_acrescentadas"] == 0, "contada, e só", r)
        checar(not (radar_de(cdir) / "itens").exists()
               and not (radar_de(cdir) / "00-LINHA-DO-TEMPO.md").exists(), "sem nota e sem linha")
        est = estado_de(cdir)
        checar({v["destino"] for v in est["vistos"].values()} == {"descartado-baixa"}
               and all(v["url"] and v["titulo"] for v in est["vistos"].values()),
               "o estado guarda o que foi descartado, para auditoria", est["vistos"])
        checar(coletar_gran(cdir)["novos"] == [], "e não volta")


def test_evento_critico_e_destacado():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        novos = coletar_gran(cdir)["novos"]
        lote = classificado(novos)
        lote["itens"][0].update(classe="edital", relevancia="alta", confirmado_em_fonte_oficial=True,
                                acao_sugerida="Edital publicado — rodar a concurso-prep com --reconciliar.")
        lote["itens"][1].update(classe="irregularidade", relevancia="media")
        antes_ns = (radar_de(cdir) / "radar.json").stat().st_mtime_ns
        r = radar_gravar.gravar(cdir, lote, quando=AGORA)
        checar([c["classe"] for c in r["criticos"]] == ["edital"],
               "crítico = edital/retificação/irregularidade COM relevância alta", r["criticos"])
        checar(r["criticos"][0]["acao_sugerida"].startswith("Edital publicado")
               and r["criticos"][0]["nota"] == r["notas_criadas"][0], "com ação e nota", r["criticos"])

        lt = (radar_de(cdir) / "00-LINHA-DO-TEMPO.md").read_text(encoding="utf-8")
        checar(lt.count("**[CRÍTICO]**") == 1, "marcado na linha do tempo", lt[-400:])
        checar("> [!warning]" in (cdir / r["notas_criadas"][0]).read_text(encoding="utf-8"),
               "e na nota")

        ultimo = radar_gravar.ultimo_resultado(cdir, antes_ns)
        checar(ultimo == r, "o resultado fica gravado para o job ler")
        linha = radar_gravar.linha_de_log(ultimo)
        checar(linha.startswith(f"Radar {CONCURSO} — EVENTO CRÍTICO: edital: {T_CONTRATADO}")
               and "rodar a concurso-prep com --reconciliar" in linha, "linha do Log do Dia", linha)
        checar("\n" not in linha and "[" not in linha and "|" not in linha, "sem caractere que quebre o log")
        checar(radar_gravar.linha_de_log(dict(r, criticos=[])) == "", "sem crítico, sem linha")
        futuro = (radar_de(cdir) / ".radar-ultimo-resultado.json").stat().st_mtime_ns + 10**9
        espera_erro(ErroRadar, "resultado_antigo", radar_gravar.ultimo_resultado, cdir, futuro)


def test_resumo_transcrito_da_fonte_e_recusado():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        novos = coletar_gran(cdir)["novos"]
        copia = novos[0]["resumo_fonte"][:150]
        e = espera_erro(ErroRadar, "lote_invalido", radar_gravar.gravar, cdir,
                        classificado(novos, resumo=copia), quando=AGORA)
        checar(any("sem transcrever" in p for p in e.problemas), "o erro explica", e.problemas)


def test_texto_hostil_nao_vira_link_nem_tag():
    hostil = "Edital [[99-Status|clique]] {ORGAO_SIGLA} #urgente `x` | <b>saiu</b>\nsegunda linha"
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN], max_por_execucao=1)
        novos = coletar_gran(cdir)["novos"]
        est = estado_de(cdir)
        est["pendentes"][novos[0]["id"]]["titulo"] = hostil
        radar_comum.salvar_estado(cdir, est)
        r = radar_gravar.gravar(cdir, classificado(novos, resumo="Resumo com [[link]] e #tag."),
                                quando=AGORA)
        nota = cdir / r["notas_criadas"][0]
        corpo = nota.read_text(encoding="utf-8").split("\n---\n", 1)[1]
        lt = (radar_de(cdir) / "00-LINHA-DO-TEMPO.md").read_text(encoding="utf-8")
        linha = [l for l in lt.split("\n") if l.startswith("- ")][0]
        for texto in (corpo, linha):
            checar("[[99-Status" not in texto and "[[link]]" not in texto, "wikilink desarmado", texto[:200])
            checar(not re.search(r"(?<!\\)#(urgente|tag)", texto), "tag desarmada", texto[:200])
        checar(linha.count("[[") == 1 and linha.count("\n") == 0, "a linha continua sendo uma linha", linha)
        checar(json.loads(frontmatter(nota)["title"]) == "Edital ((99-Status|clique)) (ORGAO_SIGLA) "
               "#urgente `x` | <b>saiu</b> segunda linha",
               "no frontmatter o título só perde colchete e chave", frontmatter(nota)["title"])
        checar(_validador_da_prep_reclama(cdir) == [], "e o validador da concurso-prep não reclama",
               _validador_da_prep_reclama(cdir))


def _validador_da_prep_reclama(cdir: Path) -> list:
    """Os dois checks do `validate_output.py` da concurso-prep que varrem TODO `.md` da
    pasta do concurso — o código real, não uma cópia. Sem a skill vizinha (instalação
    com `--only`), devolve lista vazia."""
    import importlib.util
    arq = SKILL.parent / "concurso-prep" / "scripts" / "validate_output.py"
    if not arq.is_file():
        return []
    sys.path.insert(0, str(arq.parent))
    try:
        spec = importlib.util.spec_from_file_location("validate_output_da_prep", arq)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(arq.parent))
    return mod.check_placeholders(cdir) + mod.check_wikilinks(cdir)


def test_o_que_o_radar_grava_passa_no_validador_da_prep():
    """A concurso-prep valida a pasta inteira do concurso, e o radar escreve dentro
    dela: nota com link que não resolve ou com `{ALGO}` faria a reconciliação seguinte
    fechar com erro por causa de uma notícia."""
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN, F_PNCP])
        mapa = {URL_GRAN: fx("rss-gran-busca-anpd.xml"), URL_PNCP: fx("pncp-contrato.json")}
        novos = radar_coletar.coletar(cdir, baixar_fn=rede_falsa(mapa), quando=AGORA)["novos"]
        checar(len(novos) == 3, "dois do feed e o contrato", novos)
        lote = classificado(novos, classe="edital", acao_sugerida="Rodar a concurso-prep.")
        r = radar_gravar.gravar(cdir, lote, quando=AGORA)
        checar(len(r["notas_criadas"]) == 3 and len(r["criticos"]) == 3, "tudo gravado", r)
        checar(_validador_da_prep_reclama(cdir) == [], "nenhum placeholder, nenhum link quebrado",
               _validador_da_prep_reclama(cdir))


def test_dry_run_do_gravador_nao_escreve():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        novos = coletar_gran(cdir)["novos"]
        r = radar_gravar.gravar(cdir, classificado(novos), quando=AGORA, dry_run=True)
        checar(len(r["notas_criadas"]) == 2 and r["linhas_acrescentadas"] == 2 and r["dry_run"],
               "diz o que faria", r)
        checar(sorted(p.name for p in radar_de(cdir).iterdir()) == [".radar-estado.json", "radar.json"],
               "e não faz")
        checar(len(estado_de(cdir)["pendentes"]) == 2, "os itens seguem pendentes")


def test_item_sem_data_usa_a_da_coleta_e_avisa():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_EDITAL])
        rede = rede_falsa({URL_EDITAL: Resposta(200, "application/pdf")})
        novos = radar_coletar.coletar(cdir, baixar_fn=rede, quando=AGORA)["novos"]
        checar(len(novos) == 1 and novos[0]["publicado_em"] is None, "a sonda não tem data", novos)
        r = radar_gravar.gravar(cdir, classificado(novos, classe="edital",
                                                   confirmado_em_fonte_oficial=True), quando=AGORA)
        checar(r["notas_criadas"] == ["_COMUM/09-RADAR/itens/2026-12-05-edital-de-abertura-"
                                      "publicado-no-site-do-cebraspe.md"], "nome usa a data da coleta",
               r["notas_criadas"])
        lt = (radar_de(cdir) / "00-LINHA-DO-TEMPO.md").read_text(encoding="utf-8")
        checar("- 2026-12-05 (data da coleta) · **[CRÍTICO]** **edital**" in lt,
               "e a linha diz que a data é da coleta", lt[-300:])
        fm = frontmatter(cdir / r["notas_criadas"][0])
        checar(fm["publicado_em"] == [], "publicado_em fica vazio na nota", fm["publicado_em"])


def test_linha_do_tempo_vale_como_visto_sem_o_estado():
    """O estado é arquivo oculto e pode não acompanhar o vault entre máquinas; a linha do
    tempo acompanha. Noutra máquina o item já gravado não volta como novo."""
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        radar_gravar.gravar(cdir, classificado(coletar_gran(cdir)["novos"]), quando=AGORA)
        (radar_de(cdir) / ".radar-estado.json").unlink()
        r = coletar_gran(cdir)
        checar(r["novos"] == [] and r["ja_vistos"] == 2, "sem estado, a linha do tempo responde", r)


def test_estado_corrompido_ou_de_outro_concurso_falha_alto():
    with tempfile.TemporaryDirectory() as d:
        cdir = concurso_tmp(d, [F_GRAN])
        (radar_de(cdir) / ".radar-estado.json").write_text("{metade", encoding="utf-8")
        espera_erro(ErroRadar, "estado_corrompido", coletar_gran, cdir)
        (radar_de(cdir) / ".radar-estado.json").write_text(
            json.dumps({"concurso": "BB_2027_PREVISTO"}), encoding="utf-8")
        espera_erro(ErroRadar, "estado_de_outro_concurso", coletar_gran, cdir)


# --------------------------------------------------------------------------- #
# radar-headless.sh — com o vault-run.sh trocado por um stub
# --------------------------------------------------------------------------- #
HEADLESS = SCRIPTS / "radar-headless.sh"

STUB = '''#!/usr/bin/env python3
"""Stub do vault-run.sh: registra o argv; com STUB_AGE=1 faz o papel do agente."""
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(args, ensure_ascii=False) + "\\n")
if os.environ.get("STUB_AGE") == "1" and "--skill" in args and "--dry-run" not in args:
    scripts, cdir = os.environ["STUB_SCRIPTS"], os.environ["STUB_CONCURSO_DIR"]
    pend = json.loads(subprocess.run(
        [sys.executable, scripts + "/radar_coletar.py", "--concurso-dir", cdir, "--pendentes"],
        capture_output=True, text=True, check=True).stdout)
    novos = pend["novos"][:1] if os.environ.get("STUB_PARCIAL") == "1" else pend["novos"]
    lote = {"concurso": pend["concurso"], "itens": [
        {"id": i["id"], "classe": os.environ.get("STUB_CLASSE", "banca"), "relevancia": "alta",
         "confirmado_em_fonte_oficial": False, "resumo": "Resumo escrito pelo stub do teste.",
         "acao_sugerida": "Conferir no site da banca."} for i in novos]}
    arq = os.path.join(cdir, "_COMUM", "09-RADAR", ".radar-classificado.json")
    with open(arq, "w", encoding="utf-8") as f:
        json.dump(lote, f)
    sys.exit(subprocess.run([sys.executable, scripts + "/radar_gravar.py",
                             "--concurso-dir", cdir, "--lote", arq],
                            capture_output=True).returncode)
sys.exit(int(os.environ.get("STUB_RC", "0")))
'''


def rodar_headless(d, *args, fontes=None, **env_extra):
    """Roda o job com o runner stubado. Com `fontes` (mesmo `[]`), monta antes o concurso
    de teste com essa configuração; sem, usa a pasta `CONCURSOS` como o teste a deixou.
    Devolve (processo, chamadas_ao_runner, pasta_do_concurso)."""
    d = Path(d)
    base = d / "CONCURSOS"
    cdir = base / CONCURSO
    base.mkdir(exist_ok=True)
    if fontes is not None and not cdir.exists():
        concurso_tmp(base, fontes)
    stub, log = d / "vault-run-stub", d / "runner.log"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("RADAR_", "VAULT_", "STUB_", "VH_"))}
    env.update(HOME=str(d / "home"), RADAR_CONCURSOS_DIR=str(base), RADAR_VAULT_RUN=str(stub),
               RADAR_PERMITIR_FILE="1", STUB_LOG=str(log), STUB_SCRIPTS=str(SCRIPTS),
               STUB_CONCURSO_DIR=str(cdir), PYTHONDONTWRITEBYTECODE="1")
    env.update(env_extra)
    (d / "home").mkdir(exist_ok=True)
    p = subprocess.run(["bash", str(HEADLESS), *args], env=env, capture_output=True, text=True,
                       timeout=120)
    chamadas = [json.loads(l) for l in log.read_text(encoding="utf-8").split("\n") if l] \
        if log.exists() else []
    return p, chamadas, cdir


def valor(args: list, flag: str):
    return args[args.index(flag) + 1]


def fonte_local() -> dict:
    return dict(F_GRAN, url=(FIX / "rss-gran-busca-anpd.xml").as_uri())


def test_headless_sem_item_novo_nao_chama_o_runner():
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, _ = rodar_headless(d, "--dry-run", fontes=[])
        checar(p.returncode == 0, "termina bem", p.stderr)
        checar(chamadas == [], "sem item novo o runner (e a IA) não é chamado", chamadas)
        checar("sem item novo" in p.stdout and "IA não chamada" in p.stdout, "e diz isso", p.stdout)
    with tempfile.TemporaryDirectory() as d:        # fora do dry-run, a mesma coisa
        p, chamadas, cdir = rodar_headless(d, fontes=[])
        checar(p.returncode == 0 and chamadas == [], "idem sem --dry-run", (p.stderr, chamadas))


def test_headless_dry_run_com_item_novo_mostra_o_que_faria():
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, cdir = rodar_headless(d, "--dry-run", fontes=[fonte_local()])
        checar(p.returncode == 0, "termina bem", p.stderr + p.stdout)
        checar(len(chamadas) == 1 and chamadas[0][-1] == "--dry-run",
               "o runner é chamado só para validar os argumentos, em --dry-run", chamadas)
        a = chamadas[0]
        checar(valor(a, "--skill") == f"/concurso-radar {CONCURSO} --headless", "a skill", a)
        checar(valor(a, "--profile") == "vault-write" and valor(a, "--max-budget") == "0.50"
               and valor(a, "--timeout") == "600" and valor(a, "--projeto") == "14_concursos"
               and valor(a, "--slug") == "radar-anpd-2027-previsto", "flags do runner", a)
        checar("2 item(ns) novo(s)" in valor(a, "--log-acao")
               and valor(a, "--log-contexto") == "projeto/14_concursos,area/carreira", "log", a)
        prompt = valor(a, "--prompt")
        checar(str(SKILL / "SKILL.md") in prompt and "--pendentes" in prompt
               and "radar_gravar.py" in prompt, "o prompt aponta instruções, lote e gravador", prompt)
        checar("Cebraspe" not in prompt, "título de notícia não entra no prompt do job", prompt)
        checar(not (radar_de(cdir) / ".radar-estado.json").exists(), "dry-run não grava estado")


def test_headless_agente_que_nao_grava_e_falha():
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, cdir = rodar_headless(d, fontes=[fonte_local()])
        checar(p.returncode == 1 and "terminou sem gravar" in p.stderr,
               "runner que volta 0 sem o gravador ter rodado é falha, não sucesso", p.stderr)
        checar(len(chamadas) == 1, "uma chamada só", chamadas)
        checar(len(estado_de(cdir)["pendentes"]) == 2, "e os itens seguem pendentes")
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, cdir = rodar_headless(d, fontes=[fonte_local()], STUB_RC="7")
        checar(p.returncode == 1 and "o runner falhou" in p.stderr, "runner com erro também", p.stderr)
        checar(len(estado_de(cdir)["pendentes"]) == 2, "pendentes preservados")


def test_headless_grava_e_registra_evento_critico():
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, cdir = rodar_headless(d, fontes=[fonte_local()], STUB_AGE="1",
                                           STUB_CLASSE="edital", RADAR_MAX_BUDGET="0.25",
                                           RADAR_PROJETO="")
        checar(p.returncode == 0, "termina bem", p.stderr + p.stdout)
        checar(len(list((radar_de(cdir) / "itens").glob("*.md"))) == 2, "as notas foram gravadas")
        checar(len(chamadas) == 2, "segunda chamada ao runner para o Log do Dia", chamadas)
        a, b = chamadas
        checar(valor(a, "--max-budget") == "0.25" and valor(a, "--contexto") == "vault"
               and "--projeto" not in a, "teto e alvo vêm do ambiente", a)
        checar("--skill" not in b and "--prompt" not in b and "--ultimo-resultado" in valor(b, "--cmd"),
               "a segunda não chama IA: só --cmd", b)
        checar(valor(b, "--log-acao").startswith(f"Radar {CONCURSO} — EVENTO CRÍTICO: edital: "),
               "e leva o evento crítico no --log-acao", valor(b, "--log-acao"))
        checar("Conferir no site da banca" in valor(b, "--log-acao"), "com a ação sugerida")
        checar("lote gravado — 2 nota(s) criada(s), 2 linha(s) na linha do tempo" in p.stdout,
               "o journal traz as contagens do gravador", p.stdout)
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, _ = rodar_headless(d, fontes=[fonte_local()], STUB_AGE="1")
        checar(p.returncode == 0 and len(chamadas) == 1, "sem crítico, uma chamada só", chamadas)
        checar("sem classificar" not in p.stderr, "lote inteiro classificado não gera aviso", p.stderr)


def test_headless_item_que_o_agente_pulou_e_avisado():
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        p, _, cdir = rodar_headless(d, fontes=[fonte_local()], STUB_AGE="1", STUB_PARCIAL="1")
        checar(p.returncode == 0 and "1 nota(s) criada(s)" in p.stdout, "o que veio foi gravado",
               p.stdout + p.stderr)
        checar("sem classificar (1 pendente(s), 0 por teto)" in p.stderr,
               "e o item pulado aparece no journal", p.stderr)
        checar(len(estado_de(cdir)["pendentes"]) == 1, "ele continua pendente")
    with tempfile.TemporaryDirectory() as d:        # pendente por teto não é item pulado
        base = Path(d) / "CONCURSOS"
        base.mkdir()
        concurso_tmp(base, [fonte_local()], max_por_execucao=1)
        p, _, cdir = rodar_headless(d, STUB_AGE="1")
        checar(p.returncode == 0 and "1 adiado(s)" in p.stdout and "sem classificar" not in p.stderr,
               "adiado pelo teto não gera aviso", p.stdout + p.stderr)
        checar(len(estado_de(cdir)["pendentes"]) == 1, "e fica para a próxima execução")


def test_headless_nenhuma_fonte_respondendo_e_falha():
    """Sem rede, "sem item novo" seria mentira: o radar está cego, e o job diz isso."""
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        morta = dict(F_GRAN, url=(FIX / "nao-existe.xml").as_uri())
        p, chamadas, cdir = rodar_headless(d, fontes=[morta])
        checar(p.returncode == 1 and "nenhuma fonte respondeu" in p.stderr and chamadas == [],
               "todas as fontes com erro: falha do job, sem chamar IA", p.stderr + p.stdout)
        checar("gran: rede (1x seguidas)" in p.stderr, "com o nome do erro de cada fonte", p.stderr)
        checar(estado_de(cdir)["fontes"]["gran"]["erros_seguidos"] == 1, "e o estado conta a falha")
    with tempfile.TemporaryDirectory() as d:        # uma fonte ruim entre boas não é falha
        morta = dict(F_GRAN, id="morta", url=(FIX / "nao-existe.xml").as_uri())
        p, chamadas, _ = rodar_headless(d, "--dry-run", fontes=[morta, dict(
            F_GRAN, id="estrategia", url=(FIX / "rss-estrategia.xml").as_uri())])
        checar(p.returncode == 0 and "morta: rede" in p.stderr and chamadas == [],
               "aparece no journal e o job segue", p.stderr + p.stdout)


def test_headless_sem_concurso_configurado_nao_inventa_um():
    """`printf '%s\\n' "${vazio[@]}"` emite uma linha em branco; aqui o array vazio tem de
    ser array vazio, não um concurso de nome ""."""
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "CONCURSOS"
        (base / "SEM_RADAR_2026" / "_COMUM").mkdir(parents=True)
        p, chamadas, _ = rodar_headless(d)
        checar(p.returncode == 0 and "nada a fazer" in p.stdout and chamadas == [],
               "nenhum concurso com radar.json: sai sem fazer nada", p.stdout + p.stderr)
        p, _, _ = rodar_headless(d, "--concurso", "SEM_RADAR_2026")
        checar(p.returncode == 2 and "não tem _COMUM/09-RADAR/radar.json" in p.stderr,
               "pedir um concurso sem radar é erro", p.stderr)
        p, _, _ = rodar_headless(d, "--concurso")
        checar(p.returncode == 2, "flag sem valor é erro", p.stderr)


def test_headless_config_invalida_e_falha_do_job():
    if not shutil.which("bash"):
        return
    with tempfile.TemporaryDirectory() as d:
        p, chamadas, _ = rodar_headless(d, fontes=[dict(F_GRAN, tipo="twitter")])
        checar(p.returncode == 1 and "coletor falhou" in p.stderr and "config_invalida" in p.stderr
               and chamadas == [], "configuração errada aparece no journal e no exit", p.stderr)


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    testes = [(k, v) for k, v in sorted(globals().items())
              if k.startswith("test_") and callable(v)]
    falhas = 0
    for nome_teste, teste in testes:
        try:
            teste()
            print(f"  PASS  {nome_teste}")
        except Exception as exc:        # noqa: BLE001 - a suíte segue e conta
            falhas += 1
            print(f"  FAIL  {nome_teste}: {type(exc).__name__}: {exc}")
    print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram.")
    sys.exit(1 if falhas else 0)

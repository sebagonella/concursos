#!/usr/bin/env python3
"""
porta.py — a fronteira com o NotebookLM. É o único lugar que fala com o mundo.

Duas decisões que sustentam o resto:

**A fronteira é a CLI, não a API Python.** A `notebooklm-py` expõe as duas, mas a
API é `async` e mora em módulos com underscore, que o próprio projeto declara
instáveis; a CLI é a superfície pública, devolve JSON com `--json` e é a que foi
verificada em campo. Falar com ela por subprocess mantém esta skill **síncrona** —
como o resto do repositório, que não tem uma linha de `async` — e é o mesmo padrão
que o `fetch_lei.py` usa para o `pdftotext` e o `fix_notebooklm_packs.py` para o
gerador. Também torna a degradação trivial: sem o executável, não há o que importar.

**O vocabulário de estado é nosso.** `Resultado.estado` não repete os nomes da
biblioteca. É o que faz a fronteira sobreviver ao Google renomear coisas: quando
quebrar, quebra aqui, num arquivo só.

A `PortaFalsa` vive NESTE módulo, ao lado do Protocol, de propósito — dublê e
interface não podem divergir sem alguém ver. Não existe flag para usá-la em
produção: não se embarca um jeito de fingir sucesso.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

# estados que o executor entende — fechado de propósito
PENDENTE, PROCESSANDO, PRONTO, FALHOU, SEM_QUOTA = (
    "pendente", "processando", "pronto", "falhou", "sem-quota")

# Como cada recurso se chama na CLI (`notebooklm generate <sub>`). As chaves são as
# da tabela de recursos; `mapa_mental` não está aqui de propósito (`plano.MANUAIS`).
SUBCOMANDO = {"audio": "audio", "video": "video", "relatorio": "report",
              "cartoes": "flashcards", "teste": "quiz"}

# E como cada tipo volta na listagem: o `type_id` do `artifact list --json`
# (`art.kind.value`, de `ArtifactType` em `_types/artifacts.py` da 0.7.3). Tipo fora
# deste mapa — slides, infográfico, tabela — não é recurso do pacote e é ignorado.
TIPO_DA_CLI = {"audio": "audio", "video": "video", "report": "relatorio",
               "quiz": "teste", "flashcards": "cartoes", "mind_map": "mapa_mental"}

# A faixa da `notebooklm-py` contra a qual o ciclo foi verificado ponta a ponta:
# `[mínima, teto)`. É a MESMA do `requirements.txt`, e há teste que compara as duas —
# o `pip` lê uma, o aviso de versão lê a outra.
#
# Subiu de 0.7.x para 0.8.7 em 2026-12-06. O piso é a versão EXATA que rodou contra a
# conta (criar, subir fontes, pedir e coletar um relatório, conferir, compartilhar):
# as 0.8.0–0.8.6 nunca foram exercitadas aqui, e a 0.7.3 deixou de renovar a sessão
# depois que o produto mudou de endereço. O que foi e o que não foi executado está no
# `requirements.txt`.
FAIXA_VERIFICADA = ((0, 8, 7), (0, 9))

# O `code` com que a CLI marca recusa por quota (`cli/error_handler.py` e
# `cli/services/artifact_generation.py` da 0.7.3).
CODIGOS_DE_QUOTA = ("RATE_LIMITED",)

# Rede de segurança para quando o código mudar de nome: termos INTEIROS, no texto
# que veio da CLI. `\b` é o que importa — ver `eh_quota`.
TERMOS_DE_QUOTA = re.compile(
    r"\bquota\b"
    r"|\brate[\s_-]*limit"                      # rate limit, rate-limited, RATE_LIMITED
    r"|\btoo many requests\b"
    r"|\bresource[\s_]exhausted\b"
    r"|\blimit (?:reached|exceeded)\b"
    r"|\b(?:daily|usage) limit\b",
    re.I)


def eh_quota(codigo: str, mensagem: str) -> bool:
    """A recusa foi por quota? Só o que a CLI DISSE conta, e por termo inteiro.

    A versão anterior era `"quota" in msg or "rate" in msg or "limit" in msg`, sobre
    a mensagem do `ErroDaPorta` — que `_rodar` compõe com o nome do comando. E
    "`generate audio` falhou (rc=1)" contém `rate`: gene-RATE. Das 5 mensagens que
    `_rodar` levanta, 3 carregam o nome do comando (timeout, saída não-JSON, rc≠0), e
    para o `generate` as 3 viravam quota — exit 4, "retome amanhã", laço interrompido
    — fosse a causa rede, autenticação ou flag que a versão instalada não conhece.

    Por isso aqui só entram o `code` e o `message` do envelope de erro da CLI, nunca
    texto escrito por nós; e os termos casam inteiros, para `generate`, `separate` e
    `unlimited` não voltarem a ser quota.
    """
    if (codigo or "").upper() in CODIGOS_DE_QUOTA:
        return True
    return bool(TERMOS_DE_QUOTA.search(f"{codigo or ''} {mensagem or ''}"))


def aviso_de_versao(versao: str, executavel: str = "notebooklm") -> str:
    """`""` se a versão está na faixa verificada; senão, o aviso pronto para exibir.

    É AVISO, não bloqueio: a faixa pode só estar desatualizada em relação a uma
    versão que funciona, e a automação é camada opcional — travar aqui seria tornar
    obrigatório o que o resto da skill trata como frágil. Mas calar também não serve:
    a máquina de origem tem as duas — 0.3.4 no PATH, 0.7.3 na `.venv` —, a 0.3.x
    guarda a credencial em outro caminho, e o sintoma de pegar a errada é um
    `Auth not found` logo depois de um login que funcionou. Versão ilegível também
    avisa — não saber a versão não é o mesmo que ela estar certa.
    """
    minima, teto = FAIXA_VERIFICADA
    faixa = f">={'.'.join(map(str, minima))},<{'.'.join(map(str, teto))}"
    saida = ("Se houver outra instalação (a `.venv` do projeto), aponte para ela com "
             "--executavel. O modo manual do pacote não depende disto.")
    try:
        numeros = tuple(int(x) for x in (versao or "").split("."))
    except ValueError:
        numeros = ()
    if not numeros:
        return (f"não foi possível ler a versão de `{executavel}` (`--version` não "
                f"respondeu). A faixa verificada da notebooklm-py é {faixa}. {saida}")
    if minima <= numeros < teto:
        return ""
    return (f"`{executavel}` é a notebooklm-py {versao}, fora da faixa verificada "
            f"({faixa}). Fora dela a credencial pode estar em outro caminho (sintoma: "
            f"`Auth not found` depois de um login que funcionou) e as flags podem ser "
            f"outras. {saida}")


@dataclass(frozen=True)
class Resultado:
    estado: str
    task_id: str = ""
    detalhe: str = ""

    @property
    def acabou(self) -> bool:
        return self.estado in (PRONTO, FALHOU, SEM_QUOTA)


@dataclass(frozen=True)
class Artefato:
    """Um recurso que existe no notebook, como a listagem o devolve.

    `id` é o MESMO identificador que o `generate` devolve como `task_id` — a
    biblioteca diz isso com todas as letras (`GenerationStatus`, em
    `_types/artifacts.py`) —, e é ele que entra no endereço do recurso. `tipo` já
    vem na chave da tabela (`audio`, `relatorio`…), ou `""` para o que não é
    recurso do pacote.
    """
    id: str
    tipo: str
    estado: str
    titulo: str = ""
    criado_em: str = ""


class PortaNotebookLM(Protocol):
    """O que o executor precisa do mundo. Nada além disto.

    Não há `baixar` nem `publicar`: nada é baixado desde a 0.7.0, e compartilhar é
    com pessoas, nunca por link público.
    """

    def criar_notebook(self, titulo: str) -> str: ...
    def listar_fontes(self, nb: str) -> list: ...
    def subir_fonte(self, nb: str, caminho: Path) -> str: ...
    def gerar(self, nb: str, tipo: str, prompt: str, opcoes: dict) -> Resultado: ...
    def recursos(self, nb: str) -> list: ...
    def leitores(self, nb: str) -> list: ...
    def compartilhar(self, nb: str, conta: str) -> None: ...


# --------------------------------------------------------------------------- #
# dublê — para os testes, e só para eles
# --------------------------------------------------------------------------- #
@dataclass
class PortaFalsa:
    """Dublê determinístico, sem rede.

    `roteiro` programa a n-ésima resposta por tipo, para exercitar quota e falha:
        PortaFalsa(roteiro={"audio": ["pronto", "sem-quota"]})
    `artefatos` é o que já existe em cada notebook (`{nb: [Artefato, …]}`); toda
    geração disparada entra nele, já pronta. `acessos` é quem já tem acesso
    (`{nb: [conta, …]}`). `chamadas` guarda `(metodo, kwargs)` — é dele que os
    testes fazem as asserções.
    """
    roteiro: dict = field(default_factory=dict)
    fontes: dict = field(default_factory=dict)
    artefatos: dict = field(default_factory=dict)
    acessos: dict = field(default_factory=dict)
    chamadas: list = field(default_factory=list)
    _n: dict = field(default_factory=dict)
    _seq: int = 0

    def _reg(self, metodo, **kw):
        self.chamadas.append((metodo, kw))

    def criar_notebook(self, titulo: str) -> str:
        self._reg("criar_notebook", titulo=titulo)
        self._seq += 1
        return f"nb-{self._seq}"

    def listar_fontes(self, nb: str) -> list:
        self._reg("listar_fontes", nb=nb)
        return list(self.fontes.get(nb, []))

    def subir_fonte(self, nb: str, caminho: Path) -> str:
        self._reg("subir_fonte", nb=nb, caminho=Path(caminho).name)
        self.fontes.setdefault(nb, []).append(Path(caminho).name)
        return f"src-{len(self.fontes[nb])}"

    def gerar(self, nb: str, tipo: str, prompt: str, opcoes: dict) -> Resultado:
        self._reg("gerar", nb=nb, tipo=tipo, prompt=prompt, opcoes=dict(opcoes))
        i = self._n.get(tipo, 0)
        self._n[tipo] = i + 1
        fila = self.roteiro.get(tipo, [])
        estado = fila[i] if i < len(fila) else PRONTO
        if estado == SEM_QUOTA:
            return Resultado(SEM_QUOTA, "", "quota diária atingida")
        # o id da tarefa É o id do recurso — como na biblioteca
        ident = f"art-{tipo}-{i}"
        self.artefatos.setdefault(nb, []).append(Artefato(ident, tipo, PRONTO))
        return Resultado(PENDENTE, ident)

    def recursos(self, nb: str) -> list:
        """Toda geração disparada aparece pronta, além do que o teste pôs em `artefatos`."""
        self._reg("recursos", nb=nb)
        return list(self.artefatos.get(nb, []))

    def leitores(self, nb: str) -> list:
        self._reg("leitores", nb=nb)
        return list(self.acessos.get(nb, []))

    def compartilhar(self, nb: str, conta: str) -> None:
        self._reg("compartilhar", nb=nb, conta=conta)
        self.acessos.setdefault(nb, []).append(conta)


# --------------------------------------------------------------------------- #
# a porta de verdade
# --------------------------------------------------------------------------- #
class ErroDaPorta(RuntimeError):
    """Falha ao falar com o NotebookLM. Vira exit 1 — instalar não resolve.

    `codigo` e `do_servidor` são o `code` e o `message` do envelope de erro da CLI,
    quando houve um. Ficam SEPARADOS da mensagem da exceção porque esta é composta
    aqui, com o nome do comando — e classificar erro por texto que nós mesmos
    escrevemos foi como toda falha do `generate` virou quota (ver `eh_quota`).
    """

    def __init__(self, mensagem: str, *, codigo: str = "", do_servidor: str = ""):
        super().__init__(mensagem)
        self.codigo = codigo
        self.do_servidor = do_servidor


_CONTA = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def interrupcao(onde: str, erro: "ErroDaPorta") -> dict:
    """O erro que PAROU o comando, pronto para entrar no JSON de saída.

    Antes, `nlm_run.py` e `nlm_conferir.py` saíam com exit 1 e stdout VAZIO: quem
    chamava (a skill, um script, o site) recebia "saída que não é JSON" e ficava sem
    saber o que já tinha sido feito nos pacotes anteriores do mesmo laço — e sem o
    `code` da CLI, que é o que distingue sessão vencida (`AUTH_REQUIRED`) de rede.
    Foi assim que a primeira conferência real, com a sessão vencida, devolveu nada.

    O `codigo` só sai se tiver cara de código (o envelope é da CLI, mas o campo é
    texto livre); e a mensagem passa por um filtro de endereço de e-mail, porque a
    CLI cita a conta em alguns erros e conta não é dado de saída desta skill.
    """
    codigo = erro.codigo if re.fullmatch(r"[A-Z][A-Z0-9_]*", erro.codigo or "") else ""
    return {"em": onde, "codigo": codigo, "mensagem": _CONTA.sub("<conta>", str(erro))}


class PortaCLI:
    """Adaptador sobre o executável `notebooklm`."""

    def __init__(self, executavel: str = "notebooklm", timeout: int = 300,
                 idioma: str = "pt_BR"):
        self.exe = executavel
        self.timeout = timeout
        self.idioma = idioma

    # -- infraestrutura ----------------------------------------------------- #
    def _rodar(self, *args: str, timeout: int | None = None) -> dict:
        cmd = [self.exe, *args, "--json"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout or self.timeout)
        except FileNotFoundError as e:
            raise ErroDaPorta(f"executável `{self.exe}` não encontrado") from e
        except subprocess.TimeoutExpired as e:
            raise ErroDaPorta(f"`{args[0]}` expirou em {timeout or self.timeout}s") from e
        try:
            saida = json.loads(r.stdout or "{}")
        except json.JSONDecodeError:
            # nunca ecoar stdout inteiro: pode carregar cookie/URL assinada
            raise ErroDaPorta(
                f"`{' '.join(args[:2])}` devolveu saída não-JSON (rc={r.returncode})")
        if isinstance(saida, dict) and saida.get("error"):
            codigo, dito = str(saida.get("code") or ""), str(saida.get("message") or "")
            raise ErroDaPorta(f"{codigo or 'ERRO'}: {dito}", codigo=codigo, do_servidor=dito)
        if r.returncode != 0:
            raise ErroDaPorta(f"`{' '.join(args[:2])}` falhou (rc={r.returncode})")
        return saida

    @staticmethod
    def disponivel(executavel: str = "notebooklm") -> bool:
        return shutil.which(executavel) is not None or Path(executavel).is_file()

    @staticmethod
    def versao(executavel: str = "notebooklm") -> str:
        """A versão que o executável declara (`0.8.7`), ou `""` se não deu para ler.

        Não levanta: a checagem de versão é aviso, e um `--version` que falha não
        pode ser o que derruba o comando.
        """
        try:
            r = subprocess.run([executavel, "--version"], capture_output=True,
                               text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return ""
        m = re.search(r"\d+(?:\.\d+)+", f"{r.stdout or ''} {r.stderr or ''}")
        return m.group(0) if m else ""

    @staticmethod
    def achar_executavel(preferido: str = "notebooklm") -> str:
        """Prefere o `notebooklm` de uma venv do projeto ao do PATH.

        Vale a pena porque o erro que isso evita é confuso: com duas instalações
        (uma no `~/.local`, outra na venv), o PATH escolhe a errada, e as versões
        guardam a credencial em caminhos DIFERENTES — a 0.3.x em
        `$NOTEBOOKLM_HOME/storage_state.json`, a 0.7.x em `profiles/<nome>/`. O
        sintoma vira "Auth not found" logo depois de um login bem-sucedido.
        """
        if preferido != "notebooklm":
            return preferido
        for base in (Path.cwd(), *Path.cwd().parents):
            cand = base / ".venv" / "bin" / "notebooklm"
            if cand.is_file():
                return str(cand)
            if (base / ".git").is_dir():
                break
        return preferido

    # -- operações ---------------------------------------------------------- #
    def criar_notebook(self, titulo: str) -> str:
        d = self._rodar("create", titulo)
        nb = (d.get("notebook") or {}).get("id", "")
        if not nb:
            raise ErroDaPorta("criação não devolveu id de notebook")
        return nb

    def listar_fontes(self, nb: str) -> list:
        d = self._rodar("source", "list", "-n", nb)
        return [s.get("title", "") for s in d.get("sources", [])]

    def subir_fonte(self, nb: str, caminho: Path) -> str:
        # o título vem do NOME DO ARQUIVO, e é por isso que não se renomeia no
        # upload: os prompts do pacote ancoram na nota justamente pelo nome
        d = self._rodar("source", "add", "-n", nb, str(caminho), timeout=600)
        return (d.get("source") or {}).get("id", "")

    def _args_de_geracao(self, nb: str, tipo: str, prompt: str, opcoes: dict) -> list:
        """Os argumentos de `generate <sub>`, com o que CADA subcomando aceita.

        Conferido no `--help` de cada um, na 0.7.3 e de novo na 0.8.7. Até a 0.6.0
        havia uma lista só (`--no-wait --language` para tudo): servia a áudio, vídeo e
        relatório, e era erro de uso em `quiz` e `flashcards`, que na 0.7.x não tinham
        `--language`. A 0.8 passou a aceitá-lo nos dois; a skill segue sem mandar,
        porque gerar cartões e teste com ele nunca foi exercitado contra a conta.

            audio       [PROMPT] --format --length --language --no-wait
            video       [PROMPT] --format --language --no-wait
            report      [PROMPT] --format --append --language --no-wait
            quiz        [PROMPT] --quantity --difficulty --no-wait
            flashcards  [PROMPT] --quantity --difficulty --no-wait

        No relatório, o prompt posicional só vale para `--format custom`: nos outros
        formatos a biblioteca usa o prompt embutido e DESCARTA o posicional
        (`_report_config`, em `_artifact/payloads.py`), e com `briefing-doc` ainda
        troca o formato para `custom` em silêncio. O que acrescenta instrução a um
        formato pronto é `--append` — então é por ele que o prompt do pacote vai.

        Em cartões e teste, quantidade e dificuldade seguem o roteiro do pacote:
        Standard/Medium para revisão, More/Hard no nível detalhado. A duração do
        áudio também: Default na revisão, Longer no detalhado — mandar `long`
        sempre gerava, no nível `padrao`, um áudio mais longo do que o roteiro pede.
        """
        sub = SUBCOMANDO[tipo]
        idioma = ["--language", opcoes.get("idioma") or self.idioma]
        variante = opcoes.get("variante") or ""
        detalhado = opcoes.get("nivel") == "detalhado"
        if tipo == "audio":
            return ["generate", sub, prompt, "-n", nb, "--no-wait", *idioma,
                    "--format", variante or "deep-dive",
                    "--length", opcoes.get("duracao") or ("long" if detalhado else "default")]
        if tipo == "video":
            return ["generate", sub, prompt, "-n", nb, "--no-wait", *idioma,
                    "--format", variante or "explainer"]
        if tipo == "relatorio":
            if (variante or "custom") == "custom":
                return ["generate", sub, prompt, "-n", nb, "--no-wait", *idioma,
                        "--format", "custom"]
            return ["generate", sub, "-n", nb, "--no-wait", *idioma,
                    "--format", variante, "--append", prompt]
        return ["generate", sub, prompt, "-n", nb, "--no-wait",
                "--quantity", "more" if detalhado else "standard",
                "--difficulty", "hard" if detalhado else "medium"]

    def gerar(self, nb: str, tipo: str, prompt: str, opcoes: dict) -> Resultado:
        if tipo not in SUBCOMANDO:
            return Resultado(FALHOU, "", f"recurso sem subcomando: {tipo}")
        try:
            d = self._rodar(*self._args_de_geracao(nb, tipo, prompt, opcoes))
        except ErroDaPorta as e:
            if eh_quota(e.codigo, e.do_servidor):
                return Resultado(SEM_QUOTA, "", str(e))
            return Resultado(FALHOU, "", str(e))
        task = d.get("task_id", "")
        # task vazia = nenhuma tarefa nasceu. É como a quota se manifesta quando o
        # servidor recusa sem erro explícito — e o sinal sobrevive a mudança de
        # mensagem, ao contrário de casar string.
        if not task:
            return Resultado(SEM_QUOTA, "", d.get("status", "sem task_id"))
        return Resultado(PENDENTE, task)

    def recursos(self, nb: str) -> list:
        """UMA listagem por notebook, nunca uma consulta por tarefa. Só leitura.

        A CLI relista todos os artefatos a cada consulta; perguntar por tarefa
        multiplicaria chamadas sem ganhar nada.
        """
        d = self._rodar("artifact", "list", "-n", nb)
        achados = []
        for a in d.get("artifacts", []):
            bruto = (a.get("status") or "").lower()
            if bruto in ("completed", "complete", "ready", "done"):
                estado = PRONTO
            elif bruto in ("failed", "error", "cancelled"):
                estado = FALHOU
            elif bruto in ("running", "processing", "in_progress"):
                estado = PROCESSANDO
            else:
                estado = PENDENTE
            achados.append(Artefato(
                id=str(a.get("id") or ""),
                tipo=TIPO_DA_CLI.get(str(a.get("type_id") or "").lower(), ""),
                estado=estado, titulo=str(a.get("title") or ""),
                criado_em=str(a.get("created_at") or "")))
        return achados

    # -- compartilhamento com PESSOAS ---------------------------------------- #
    # As contas nunca saem daqui em texto, nem dentro de exceção. O `message` do
    # envelope de erro é do servidor e pode citar o e-mail, então estas duas
    # operações trocam o erro por um que só leva o `code`.
    def _rodar_sem_eco(self, *args: str) -> dict:
        try:
            return self._rodar(*args)
        except ErroDaPorta as e:
            codigo = e.codigo if re.fullmatch(r"[A-Z][A-Z0-9_]*", e.codigo or "") else ""
        # levantado FORA do `except`: assim o erro original — o que tem a mensagem do
        # servidor — não fica pendurado em `__context__`, onde um traceback o mostraria
        raise ErroDaPorta(f"`{' '.join(args[:2])}` falhou"
                          + (f" ({codigo})" if codigo else ""), codigo=codigo)

    def leitores(self, nb: str) -> list:
        """As contas que já têm acesso ao notebook. Só leitura.

        Existe para o compartilhamento ser idempotente: `share add` em quem já está
        lá é o mesmo RPC do `share update` (`_sharing.update_user`), e rebaixaria
        para leitor quem o dono promoveu a editor à mão.
        """
        d = self._rodar_sem_eco("share", "status", "-n", nb)
        return [str(u.get("email")) for u in d.get("shared_users", []) if u.get("email")]

    def compartilhar(self, nb: str, conta: str) -> None:
        """Dá acesso de LEITURA a uma conta. Sem link público e sem e-mail de aviso.

        `--no-notify` porque são dezenas de notebooks por matéria: com o aviso, cada
        conta receberia um e-mail por notebook.
        """
        self._rodar_sem_eco("share", "add", conta, "-n", nb,
                            "--permission", "viewer", "--no-notify")

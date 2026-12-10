/* site.js — interações mínimas do site de estudo.
   Sem dependências e sem rede: o site é só leitura (o progresso de verdade vive
   no vault). Nada é enviado nem marcado daqui, e a única coisa guardada no
   navegador é a escolha do tema. O quiz é prática rápida, não revisão espaçada. */

(function () {
  "use strict";

  /* ---------------- Quiz de flashcards ---------------- */
  function iniciarQuiz(raiz) {
    var dados = raiz.querySelector("script[type='application/json']");
    if (!dados) return;

    var cards;
    try {
      cards = JSON.parse(dados.textContent);
    } catch (e) {
      return;
    }
    if (!cards.length) return;

    var carta = raiz.querySelector(".carta");
    var frente = raiz.querySelector(".frente");
    var verso = raiz.querySelector(".verso");
    var posicao = raiz.querySelector(".posicao");
    var btnVirar = raiz.querySelector("[data-acao='virar']");
    var btnProxima = raiz.querySelector("[data-acao='proxima']");
    var btnEmbaralhar = raiz.querySelector("[data-acao='embaralhar']");

    var ordem = cards.map(function (_, i) { return i; });
    var atual = 0;

    function mostrar() {
      var c = cards[ordem[atual]];
      /* HTML montado no build por `md2html.so_enfase`: o texto do vault já vem
         escapado, e as únicas etiquetas são as de ênfase. */
      frente.innerHTML = c.f;
      verso.innerHTML = c.v;
      carta.classList.remove("virada");
      posicao.textContent = (atual + 1) + " / " + cards.length;
    }

    function virar() { carta.classList.toggle("virada"); }

    function proxima() {
      atual = (atual + 1) % cards.length;
      mostrar();
    }

    function embaralhar() {
      for (var i = ordem.length - 1; i > 0; i--) {
        var j = Math.floor(Math.random() * (i + 1));
        var t = ordem[i]; ordem[i] = ordem[j]; ordem[j] = t;
      }
      atual = 0;
      mostrar();
    }

    carta.addEventListener("click", virar);
    if (btnVirar) btnVirar.addEventListener("click", virar);
    if (btnProxima) btnProxima.addEventListener("click", proxima);
    if (btnEmbaralhar) btnEmbaralhar.addEventListener("click", embaralhar);

    /* Teclado: espaço/Enter viram, seta direita avança.
       O handler fica na CARTA, não na raiz do quiz. Na raiz ele capturava a tecla
       com o foco em qualquer lugar de dentro — inclusive nos botões "Virar",
       "Próximo" e "Embaralhar" —, e o `preventDefault()` impedia o botão focado de
       ser acionado: quem navegasse por Tab apertava Espaço em "Embaralhar" e o
       cartão virava. Seta direita segue valendo no quiz inteiro, que não conflita
       com botão nenhum. */
    carta.addEventListener("keydown", function (ev) {
      if (ev.key === " " || ev.key === "Enter") { ev.preventDefault(); virar(); }
    });
    raiz.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowRight") { ev.preventDefault(); proxima(); }
    });
    carta.setAttribute("tabindex", "0");
    /* A posição e o texto mudam sem recarregar a página: sem `aria-live`, quem usa
       leitor de tela vira o cartão e não ouve nada. */
    carta.setAttribute("aria-live", "polite");
    var pos = raiz.querySelector(".posicao");
    if (pos) pos.setAttribute("aria-live", "polite");

    mostrar();
  }

  /* ---------------- Tema claro / escuro ----------------
     Preferência de leitura (não é progresso de estudo — este continua vindo
     só do vault). Guarda a escolha e respeita o padrão do sistema. */
  var CHAVE_TEMA = "concursos:tema";

  function aplicarTema(tema) {
    document.documentElement.setAttribute("data-tema", tema);
    var btn = document.querySelector(".tema-troca");
    if (btn) {
      var escuro = tema === "escuro";
      btn.textContent = escuro ? "☀ Claro" : "☾ Escuro";
      btn.setAttribute("aria-label",
        escuro ? "Mudar para tema claro" : "Mudar para tema escuro");
    }
  }

  function temaInicial() {
    var salvo = null;
    try { salvo = localStorage.getItem(CHAVE_TEMA); } catch (e) { /* modo restrito */ }
    if (salvo === "claro" || salvo === "escuro") return salvo;
    return window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches ? "escuro" : "claro";
  }

  function iniciarTema() {
    aplicarTema(temaInicial());
    var btn = document.querySelector(".tema-troca");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var novo = document.documentElement.getAttribute("data-tema") === "escuro"
        ? "claro" : "escuro";
      aplicarTema(novo);
      try { localStorage.setItem(CHAVE_TEMA, novo); } catch (e) { /* ignora */ }
    });
  }

  /* ---------------- Seletor de aprofundamentos ----------------
     Um assunto pode ter vários aprofundamentos (fontes/níveis diferentes).
     As abas alternam qual está visível — corpo e lateral juntos. */
  /* Pega TODOS os seletores, não só o primeiro: a página de matéria tem o seletor
     de visão (Plano/Estudo) e a de assunto o de aprofundamento — e desde a aba de
     visão podem coexistir na mesma página. */
  function iniciarSeletorAprof() {
    document.querySelectorAll(".seletor-aprof").forEach(function (seletor) {
      var abas = seletor.querySelectorAll(".aba");

      /* O HTML já sai com o contrato ARIA; aqui ele é MANTIDO na troca. Sem isto,
         `aria-selected` congelaria no estado inicial e o leitor de tela anunciaria
         a aba errada como aberta — pior que não ter ARIA nenhum, porque afirma. */
      function marcar(ativa) {
        abas.forEach(function (b) {
          var e = b === ativa;
          b.classList.toggle("ativa", e);
          b.setAttribute("aria-selected", e ? "true" : "false");
          b.setAttribute("tabindex", e ? "0" : "-1");
        });
      }

      /* Setas andam dentro do grupo, Home/End vão às pontas — o que se espera de um
         tablist. Sem isso o roving tabindex prenderia o foco na aba ativa. */
      seletor.addEventListener("keydown", function (ev) {
        var i = Array.prototype.indexOf.call(abas, document.activeElement);
        if (i < 0) return;
        var j = null;
        if (ev.key === "ArrowRight" || ev.key === "ArrowDown") j = (i + 1) % abas.length;
        else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") j = (i - 1 + abas.length) % abas.length;
        else if (ev.key === "Home") j = 0;
        else if (ev.key === "End") j = abas.length - 1;
        if (j === null) return;
        ev.preventDefault();
        abas[j].focus();
        abas[j].click();
      });

      abas.forEach(function (aba) {
        aba.addEventListener("click", function () {
          var alvo = aba.getAttribute("data-alvo");
          var visao = aba.getAttribute("data-visao-alvo");
          var eixo = aba.getAttribute("data-eixo-alvo");
          marcar(aba);

          if (eixo) {
            /* O seletor de eixo vive DENTRO da visão Estudo. Alternar `.eixo`
               no documento inteiro seria o mesmo erro que a busca global de
               `.visao` cometeria ao existir um segundo eixo: um seletor
               desligaria o bloco do outro. Limita-se ao contêiner do seletor. */
            var caixa = seletor.parentElement || document;
            caixa.querySelectorAll(":scope > .eixo").forEach(function (bloco) {
              bloco.classList.toggle("ativo",
                bloco.getAttribute("data-eixo") === eixo);
            });
          } else if (visao) {
            document.querySelectorAll(".visao").forEach(function (bloco) {
              bloco.classList.toggle("ativo",
                bloco.getAttribute("data-visao") === visao);
            });
          } else {
            document.querySelectorAll(".aprof").forEach(function (bloco) {
              bloco.classList.toggle("ativo",
                bloco.getAttribute("data-aprof") === alvo);
            });
          }
        });
      });
    });
  }

  /* ---------------- Âncora dentro de aba fechada ----------------
     "ver prompt" leva da página do assunto ao cartão do prompt na página do
     pacote, que tem uma aba por aprofundamento. Âncora dentro de aba fechada não
     rola a lugar nenhum (o painel está com `display: none`), então a aba que
     contém o alvo é aberta antes. Roda DEPOIS de `iniciarSeletorAprof`, que é
     quem liga o clique das abas. Nada é guardado. */
  function iniciarAncoraEmAba() {
    var id = "";
    try { id = decodeURIComponent((window.location.hash || "").slice(1)); }
    catch (e) { return; }
    if (!id) return;
    var alvo = document.getElementById(id);
    var painel = alvo && alvo.closest(".aprof");
    if (!painel || painel.classList.contains("ativo")) return;
    var chave = painel.getAttribute("data-aprof");
    var abas = document.querySelectorAll(".seletor-aprof .aba[data-alvo]");
    for (var i = 0; i < abas.length; i++) {
      if (abas[i].getAttribute("data-alvo") === chave) { abas[i].click(); break; }
    }
    alvo.scrollIntoView();
  }

  /* ---------------- Copiar prompt ----------------
     O pacote NotebookLM existe para ser EXECUTADO: o prompt vai daqui para o campo
     "Customize" do Estúdio. Um toque, sem seleção manual. */
  function iniciarCopiar() {
    document.querySelectorAll("[data-copiar]").forEach(function (botao) {
      botao.addEventListener("click", function () {
        // `.prompt` é o cartão do prompt; `.copiavel` é qualquer outro trecho de
        // um toque — hoje o nome do notebook, que fica fora de um cartão. Sem os
        // dois seletores o botão do nome ficaria mudo, e nenhum assert de HTML
        // perceberia: o botão existe, só não faz nada.
        var cartao = botao.closest(".prompt, .copiavel");
        var pre = cartao && cartao.querySelector(".texto-prompt, .texto-copiavel");
        if (!pre) return;
        var texto = pre.textContent;
        var original = botao.textContent;

        function ok() {
          botao.textContent = "✓ Copiado";
          setTimeout(function () { botao.textContent = original; }, 2000);
        }
        function copiaManual() {
          // fallback para navegador sem clipboard API ou fora de contexto seguro
          var area = document.createElement("textarea");
          area.value = texto;
          area.setAttribute("readonly", "");
          area.style.position = "fixed";
          area.style.opacity = "0";
          document.body.appendChild(area);
          area.select();
          try { document.execCommand("copy"); ok(); } catch (e) {
            botao.textContent = "Selecione e copie";
            setTimeout(function () { botao.textContent = original; }, 2000);
          }
          document.body.removeChild(area);
        }

        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(texto).then(ok, copiaManual);
        } else {
          copiaManual();
        }
      });
    });
  }

  /* ---------------- detalhes do tópico (aba Plano) ----------------
     O <details> é nativo de propósito: abre sem JavaScript, imprime e é o que
     faz o Ctrl+F do Chrome saltar para dentro do tópico. Este punhado de linhas
     existe pelo que o nativo NÃO cobre: o Firefox não expande na busca da
     página, e quem manda imprimir quer o plano inteiro, não só os títulos.
     Nada é persistido — é preferência de leitura, e o progresso mora no vault. */
  function iniciarDetalhesDoPlano() {
    /* `.mais-topico` são as caixas do plano — as únicas que o botão "Expandir
       tudo" controla. Na impressão, porém, TODO <details> de conteúdo tem de
       abrir: a bússola e a aferição dependiam só do `@media print` do CSS, e o
       docstring do teste vizinho já dizia que forçar por CSS não é confiável entre
       navegadores — o conteúdo é escondido pelo slot do <details>, que `display`
       no filho não vence. A promessa "o @media print reabre" está escrita no
       SKILL.md, no CHANGELOG e no CLAUDE.md; aqui ela passa a ser cumprida pelo
       mecanismo que o projeto já confia. */
    var caixas = document.querySelectorAll(".mais-topico");
    var paraImprimir = document.querySelectorAll(
      ".mais-topico, details.bussola, details.afericao, details.lacunas");
    if (paraImprimir.length) iniciarReaberturaNaImpressao(paraImprimir);
    if (!caixas.length) return;

    var botao = document.querySelector("[data-expandir]");
    if (botao) {
      botao.addEventListener("click", function () {
        var abrir = botao.getAttribute("data-expandir") === "abrir";
        caixas.forEach(function (d) { d.open = abrir; });
        botao.setAttribute("data-expandir", abrir ? "fechar" : "abrir");
        botao.textContent = abrir ? "Recolher tudo" : "Expandir tudo";
      });
    }

  }

  /* Abre os <details> para imprimir e devolve o estado depois. Separado de
     `iniciarDetalhesDoPlano` porque vale para páginas que não têm plano nenhum —
     a página de matéria com bússola e sem aba Plano é o caso real. */
  function iniciarReaberturaNaImpressao(caixas) {
    var antes = [];
    window.addEventListener("beforeprint", function () {
      antes = [];
      caixas.forEach(function (d) { antes.push(d.open); d.open = true; });
    });
    window.addEventListener("afterprint", function () {
      caixas.forEach(function (d, i) { d.open = !!antes[i]; });
    });
  }

  /* ---------------- Meu estudo neste aparelho ----------------
     A página de uma pessoa pode ser guardada NESTE navegador: o link
     "Estudo" do cabeçalho vira "Meu estudo" e leva direto a ela. Nada sai do aparelho
     e nada vai ao vault; não é senha nem isolamento — é atalho. */
  var CHAVE_ESTUDO = "concursos:meu-estudo";
  var ROTA_VALIDA = /^[a-z0-9_-]+(\/[a-z0-9_-]+)*\/index\.html$/;

  function lerMeuEstudo() {
    var v = null;
    try { v = localStorage.getItem(CHAVE_ESTUDO); } catch (e) { /* modo restrito */ }
    return v && ROTA_VALIDA.test(v) ? v : null;
  }

  function iniciarMeuEstudo() {
    var meu = lerMeuEstudo();
    var link = document.querySelector(".topo-estudo");
    if (link && meu) {
      link.setAttribute("href", (link.getAttribute("data-prefixo") || "") + meu);
      link.textContent = "Meu estudo";
    }
    var btn = document.querySelector(".lembrar-estudo");
    if (!btn) return;
    var rota = btn.getAttribute("data-rota");
    function rotular() {
      btn.textContent = lerMeuEstudo() === rota
        ? "Esquecer neste aparelho" : "Abrir sempre aqui neste aparelho";
    }
    rotular();
    btn.hidden = false;
    btn.addEventListener("click", function () {
      try {
        if (lerMeuEstudo() === rota) localStorage.removeItem(CHAVE_ESTUDO);
        else localStorage.setItem(CHAVE_ESTUDO, rota);
      } catch (e) { /* ignora */ }
      rotular();
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    iniciarTema();
    iniciarMeuEstudo();
    iniciarSeletorAprof();
    iniciarAncoraEmAba();
    iniciarCopiar();
    iniciarDetalhesDoPlano();
    document.querySelectorAll(".quiz").forEach(iniciarQuiz);
  });
})();
